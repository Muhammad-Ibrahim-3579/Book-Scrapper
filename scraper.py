
import argparse
import csv
import gzip
import os
import re
import threading
import time
from urllib.parse import parse_qs, quote_plus, urlencode, urlparse, urlunparse

from bs4 import BeautifulSoup

BASE = "https://openlibrary.org"
DEFAULT_URL = BASE + '/search?q=subject_key%3A%22literature%22&mode=everything&language=eng'
USER_AGENT = "UET-DSA-Project1/1.0 (student coursework; contact: your-email@example.com)"

COLUMNS = ["key", "title", "author", "year", "editions", "languages", "rating",
           "ratings_count", "want_to_read", "currently_reading", "have_read"]
INT_COLS = {"year", "editions", "languages", "ratings_count",
            "want_to_read", "currently_reading", "have_read"}
FLOAT_COLS = {"rating"}
BLOCK_CODES = {403, 429, 503}     # server says "slow down / go away"
BLOCK_TEXT = ("just a moment", "too many requests", "access denied", "captcha", "rate limit")


def looks_blocked(status, html):
    """requests sees status codes; Selenium doesn't, so also check the page text."""
    return status in BLOCK_CODES or any(t in html[:5000].lower() for t in BLOCK_TEXT)

SAVE_EVERY = 5                    # autosave every N pages


def clean_record(raw):
    """Return a record with every COLUMN present and the right type."""
    rec = {}
    for c in COLUMNS:
        v = raw.get(c)
        try:
            if c in INT_COLS:
                rec[c] = int(float(v))
            elif c in FLOAT_COLS:
                rec[c] = float(v)
            else:
                rec[c] = str(v).strip() if v not in (None, "") else "Unknown"
        except (TypeError, ValueError):
            rec[c] = 0 if c in INT_COLS else 0.0 if c in FLOAT_COLS else "Unknown"
    return rec


# ---- URLs ---

def normalize_source(text):
    """Pasted search URL is used as-is; plain text becomes a search query."""
    text = (text or "").strip()
    if not text:
        return DEFAULT_URL
    if text.lower().startswith(("http://", "https://")):
        return text
    return f"{BASE}/search?q={quote_plus(text)}&mode=everything"


def build_url(url, page):
    u = urlparse(url)
    qs = parse_qs(u.query, keep_blank_values=True)
    qs["page"] = [str(page)]
    return urlunparse(u._replace(query=urlencode(qs, doseq=True)))


# ---- parser (Step 2) -------------------------------------------------------
def _num(pattern, text):
    m = re.search(pattern, text, re.I)
    return m.group(1).replace(",", "") if m else 0


def parse_page(html):
    """One search-results page -> list of clean book dicts (about 20)."""
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for li in soup.select("li.searchResultItem"):
        a = li.select_one("a.results") or li.select_one("h3 a")
        if not a or not a.get("href"):
            continue
        title = a.get_text(" ", strip=True)
        if not title:
            continue
        m = re.search(r"/works/(OL\w+)", a["href"])
        au = li.select_one('a[href^="/authors/"]')
        text = li.get_text(" ", strip=True)
        rm = re.search(r"(\d\.\d+|\d)\s*\(\s*([\d,]+)\s+ratings?\s*\)", text, re.I)
        out.append(clean_record({
            "key": m.group(1) if m else a["href"],
            "title": title,
            "author": au.get_text(strip=True) if au else "Unknown",
            "year": _num(r"First published in\s+(\d{4})", text),
            "editions": _num(r"([\d,]+)\s+editions?", text),
            "languages": _num(r"in\s+(\d+)\s+languages?", text),
            "rating": rm.group(1) if rm else 0,
            "ratings_count": rm.group(2).replace(",", "") if rm else 0,
            "want_to_read": _num(r"([\d,]+)\s+Want to read", text),
            "currently_reading": _num(r"([\d,]+)\s+Currently reading", text),
            "have_read": _num(r"([\d,]+)\s+(?:Have|Already) read", text),
        }))
    return out


# ---- scraper base class (Step 3) -------------------------------------------
class BaseScraper:
    """Controls (start/pause/resume/stop), resume point, dedup, autosave.
    Subclasses only implement _open(), _fetch(url) -> (status, html), _close()."""

    def __init__(self, url=DEFAULT_URL, target=15000, out="books.csv",
                 on_progress=None, on_done=None, delay=1.0, fresh=False, cache_dir=None):
        self.url, self.target, self.out, self.delay = url, target, out, delay
        self.cache_dir = cache_dir                     # raw HTML of every page, gzipped
        if cache_dir:
            os.makedirs(cache_dir, exist_ok=True)
        self.on_progress = on_progress or (lambda n, t: None)
        self.on_done = on_done or (lambda: None)
        self.records, self.page, self.last_error = [], 1, ""
        if fresh:
            for p in (out, out + ".page"):
                if os.path.exists(p):
                    os.remove(p)
        elif os.path.exists(out):                      # resume an earlier run
            self.records = load_csv(out)
            try:
                self.page = int(open(out + ".page").read())
            except (OSError, ValueError):
                self.page = len(self.records) // 20 + 1
        self._seen = {r["key"] for r in self.records}
        self._running = threading.Event()              # set = running, clear = paused
        self._stop = threading.Event()
        self._thread = None

    # controls
    def alive(self):
        return bool(self._thread and self._thread.is_alive())

    def start(self):
        if self.alive():
            return
        self.last_error = ""
        self._stop.clear()
        self._running.set()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def pause(self):
        self._running.clear()

    def resume(self):
        self._running.set()

    def stop(self):
        self._stop.set()
        self._running.set()                            # unblock if paused

    def join(self):
        if self._thread:
            self._thread.join()

    def save(self):
        save_csv(self.records, self.out)
        with open(self.out + ".page", "w") as f:
            f.write(str(self.page))

    # worker
    def _cache_path(self, page):
        return os.path.join(self.cache_dir, f"page_{page:04d}.html.gz") if self.cache_dir else None

    def _run(self):
        fails, opened = 0, False
        try:
            while not self._stop.is_set() and len(self.records) < self.target:
                self._running.wait()
                if self._stop.is_set():
                    break
                path, cached = self._cache_path(self.page), False
                if path and os.path.exists(path):          # page already downloaded earlier
                    with gzip.open(path, "rt", encoding="utf-8") as f:
                        html = f.read()
                    status, cached = 200, True
                else:
                    try:
                        if not opened:                     # browser/session starts only if needed
                            self._open()
                            opened = True
                        status, html = self._fetch(build_url(self.url, self.page))
                    except Exception as e:
                        fails += 1
                        self.last_error = f"Fetch error: {e.__class__.__name__}"
                        if fails >= 5:
                            break
                        self._stop.wait(3)
                        continue
                    if looks_blocked(status, html):
                        # Rate-limited or challenged: back off politely, never evade.
                        fails += 1
                        self.last_error = f"Server refused/limited requests (HTTP {status}). Try later."
                        if fails >= 3:
                            break
                        self._stop.wait(30)
                        continue
                fails = 0
                books = parse_page(html)
                if not books:
                    if self.page == 1:
                        self.last_error = "Nothing parsed on page 1 - saved debug_page.html"
                        with open("debug_page.html", "w", encoding="utf-8") as f:
                            f.write(html)
                    break                                  # ran out of pages
                if path and not cached:                    # keep the raw page for later re-parsing
                    with gzip.open(path, "wt", encoding="utf-8") as f:
                        f.write(html)
                for b in books:
                    if b["key"] not in self._seen and len(self.records) < self.target:
                        self._seen.add(b["key"])
                        self.records.append(b)
                self.page += 1
                self.on_progress(len(self.records), self.target)
                if self.page % SAVE_EVERY == 0:
                    self.save()
                if not cached:
                    self._stop.wait(self.delay)            # no need to wait when reading from disk
        except Exception as e:
            self.last_error = f"{e.__class__.__name__}: {e}"
        finally:
            try:
                if opened:
                    self._close()
            finally:
                self.save()
                self.on_done()


def run_cli(scraper_cls, **extra):
    ap = argparse.ArgumentParser(description="Open Library book scraper")
    ap.add_argument("--url", default="", help="search URL or plain query (default: English literature)")
    ap.add_argument("--target", type=int, default=15000)
    ap.add_argument("--out", default="books.csv")
    ap.add_argument("--delay", type=float, default=1.0, help="seconds between pages")
    ap.add_argument("--fresh", action="store_true", help="rebuild books.csv from scratch (uses the HTML cache, so no re-download)")
    ap.add_argument("--cache", default="html_cache", help="folder for raw pages (default: html_cache)")
    ap.add_argument("--no-cache", action="store_true", help="do not keep raw pages")
    a = ap.parse_args()
    s = scraper_cls(normalize_source(a.url), a.target, a.out, delay=a.delay, fresh=a.fresh,
                    cache_dir=None if a.no_cache else a.cache, **extra)
    s.on_progress = lambda n, t: print(f"\r{n:,}/{t:,} records  (next page {s.page})", end="", flush=True)
    print(f"Scraping {s.url}\nHTML cache: {s.cache_dir or 'off'}\nResuming with {len(s.records):,} records. Ctrl+C stops and saves.")
    s.start()
    try:
        while s.alive():
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\nStopping...")
        s.stop()
        s.join()
    print(f"\nDone: {len(s.records):,} records saved to {a.out}" + (f"  [{s.last_error}]" if s.last_error else ""))


# ---- storage (csv module) --------------------------------------------------
def save_csv(records, path):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(records)


def load_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return [clean_record(r) for r in csv.DictReader(f)]


# ---- the only part that differs from the Selenium version ------------------
import requests  # noqa: E402


class BookScraper(BaseScraper):
    def _open(self):
        self.session = requests.Session()
        self.session.headers["User-Agent"] = USER_AGENT

    def _fetch(self, url):
        r = self.session.get(url, timeout=25)
        return r.status_code, r.text

    def _close(self):
        self.session.close()


if __name__ == "__main__":
    run_cli(BookScraper)
