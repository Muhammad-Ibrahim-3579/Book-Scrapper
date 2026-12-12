# Book Explorer - CS200 Data Structures & Algorithms, Project 1

Scrapes 15,000+ books from Open Library (page by page), shows them in a PyQt6 table and lets you
sort, search and filter them with hand-written algorithms that count comparisons and swaps.

## Run
```
pip install -r requirements.txt
python main.py                      # opens the app (loads books.csv if it is in this folder)
python scraper_requests.py          # optional: scrape from the command line (Ctrl+C stops and saves)
python test_sorting_simple.py       # tests: also test_searching.py, test_benchmark.py
```
In the app: **Start** scrapes (or resumes) into `books.csv`; **Pause / Resume / Stop** control it and the
progress bar shows records scraped. You can paste any Open Library search URL into the box (bonus).
**Load CSV** skips scraping.

## Files
| File | Purpose |
|---|---|
| `main.py` | PyQt6 window and wiring only (no algorithm code) |
| `scraper_requests.py` | `requests` + BeautifulSoup scraper: parser, pause/resume/stop, resume point, autosave |
| `scraper_selenium.py` | same scraper using Selenium (browser) - alternative fetch method |
| `sorting_simple.py` | 12 sorting algorithms, comparison/swap counters written inside each |
| `searching.py` | linear, binary, jump, hash search + AND / OR / NOT composite filters |
| `benchmark.py` | runs every sort on the same sample and returns a comparison table |
| `test_*.py` | tests (algorithms vs Python's `sorted()`, hand-counted counters, filters, benchmark) |
| `make_zip.py` | builds the submission zip |

## Entity and attributes
Books from Open Library. Attributes: key, title, author, first published year, editions, rating,
ratings count, want to read (plus languages / currently reading / have read, which are hidden
automatically when the scraped pages contain no data for them).

## Sorting
Bubble, Selection, Insertion, Merge, Hybrid Merge (merge + insertion for runs of 16 or fewer), Quick,
Heap, Shell, Comb work on **numbers and words**. Counting, Radix and Bucket are **numbers only**: choosing
them on a text column shows "Words are not sorted". Every sort shows time (ms), comparisons and
swaps/moves; each algorithm is labelled with its time complexity and whether it is stable.
- *Comparison* = one key comparison. *Swap* = one exchange; algorithms that move elements (insertion,
  shell, merge, counting, radix, bucket) count each move as one swap. Counting and Radix never compare
  two elements, so they report 0 comparisons.
- **Multi-level sort:** add levels in the Sort tab. Descending applies to all selected columns.
- **Sort scope:** full dataset or only the currently filtered results.
- **Benchmark tab:** runs all 12 algorithms on one random sample (default 3,000 rows because the
  O(n^2) sorts are slow on 15,000) and ranks them; numbers-only sorts are greyed on text columns.
- Sorting/searching run in a worker thread with a Cancel button, so the window never freezes.

## Searching and filtering
- Per-column search with a chosen algorithm: linear (any operator), binary (equals + number
  comparisons, on a sorted copy), jump and hash (exact match). Index-based searches report the cost of
  building the index separately. Unsupported combinations fall back to linear and say so.
- String operators: contains, starts with, ends with, equals (case-insensitive). Number operators: =, >, >=, <, <=.
- Composite filters: any number of conditions joined with AND / OR, each with an optional NOT.
  AND binds tighter than OR (`A OR B AND C` = `A OR (B AND C)`).

## Scraping notes
Pages are fetched one by one (about 20 books per page) with a 1 s delay and an identifying User-Agent.
Each raw page is cached (`html_cache/`, not part of the submission) so the parser can be changed and
re-run without downloading again: `python scraper_requests.py --fresh`.
If the server answers 403 / 429 / 503 the scraper waits and retries, then stops with a message.
