import os
import sys
import threading

from PyQt6.QtCore import QAbstractTableModel, QModelIndex, QObject, Qt, QThread, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QAbstractItemView, QApplication, QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFrame,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow, QMessageBox, QProgressBar,
    QPushButton, QRadioButton, QScrollArea, QSpinBox, QSplitter, QTableView, QTableWidget,
    QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from benchmark import run_benchmark
from scraper import COLUMNS, FLOAT_COLS, INT_COLS, BookScraper, load_csv, normalize_source, save_csv
from searching import NUM_OPS, SEARCH_ALGORITHMS, TEXT_OPS, apply_filter
from sorting_simple import ALGORITHMS, Cancelled, NotSortableError, sort_records

NUMERIC = INT_COLS | FLOAT_COLS
CSV_FILE = "books.csv"
HEADERS = {"key": "Key", "title": "Title", "author": "Author", "year": "First published",
           "editions": "Editions", "languages": "Languages", "rating": "Rating",
           "ratings_count": "Ratings", "want_to_read": "Want to read",
           "currently_reading": "Reading now", "have_read": "Have read"}
WIDTHS = {"key": 100, "title": 330, "author": 190, "year": 120, "editions": 80, "languages": 90,
          "rating": 70, "ratings_count": 80, "want_to_read": 110, "currently_reading": 100, "have_read": 90}

LIGHT = dict(bg="#F4F6FA", card="#FFFFFF", border="#E1E5EE", text="#1B2330", muted="#667085",
             accent="#4F46E5", accent_h="#4338CA", alt="#F8FAFC", head="#EEF1F8", inp="#FFFFFF", danger="#DC2626")
DARK = dict(bg="#0F131A", card="#171C26", border="#2A3140", text="#E6E9F0", muted="#8A94A6",
            accent="#6366F1", accent_h="#818CF8", alt="#1B2130", head="#1E2533", inp="#1E2533", danger="#F87171")
QSS = """
QWidget { background: %(bg)s; color: %(text)s; font-family: "Segoe UI", "Inter", sans-serif; font-size: 13px; }
QFrame#card, QFrame#cond { background: %(card)s; border: 1px solid %(border)s; border-radius: 10px; }
QFrame#card QLabel, QFrame#cond QLabel, QFrame#card QCheckBox, QFrame#cond QCheckBox { background: transparent; }
QLabel { background: transparent; }
QLabel#muted { color: %(muted)s; }
QLabel#section { font-weight: 600; font-size: 11px; color: %(muted)s; }
QLabel#metricValue { font-size: 20px; font-weight: 700; }
QLineEdit, QComboBox, QSpinBox { background: %(inp)s; border: 1px solid %(border)s; border-radius: 6px; padding: 4px 8px; min-height: 22px; }
QLineEdit:focus, QComboBox:focus, QSpinBox:focus { border: 1px solid %(accent)s; }
QComboBox QAbstractItemView { background: %(card)s; selection-background-color: %(accent)s; selection-color: white; border: 1px solid %(border)s; }
QPushButton { background: %(card)s; border: 1px solid %(border)s; border-radius: 6px; padding: 6px 14px; }
QPushButton:hover { border-color: %(accent)s; }
QPushButton:disabled { color: %(muted)s; background: %(bg)s; }
QPushButton#primary { background: %(accent)s; color: white; border: none; font-weight: 600; }
QPushButton#primary:hover { background: %(accent_h)s; }
QPushButton#primary:disabled { background: %(border)s; color: %(muted)s; }
QPushButton#danger { color: %(danger)s; }
QPushButton#icon { padding: 4px; color: %(muted)s; }
QTableView, QTableWidget { background: %(card)s; alternate-background-color: %(alt)s; border: 1px solid %(border)s; border-radius: 8px; gridline-color: transparent; selection-background-color: %(accent)s; selection-color: white; }
QHeaderView::section { background: %(head)s; color: %(muted)s; border: none; border-bottom: 1px solid %(border)s; padding: 7px 8px; font-weight: 600; }
QProgressBar { background: %(border)s; border: none; border-radius: 7px; text-align: center; min-height: 14px; max-height: 14px; font-size: 11px; }
QProgressBar::chunk { background: %(accent)s; border-radius: 7px; }
QTabWidget::pane { border: none; }
QTabBar::tab { background: transparent; padding: 8px 16px; color: %(muted)s; border-bottom: 2px solid transparent; }
QTabBar::tab:selected { color: %(accent)s; border-bottom: 2px solid %(accent)s; font-weight: 600; }
QStatusBar { background: %(card)s; border-top: 1px solid %(border)s; }
QScrollArea { border: none; }
QScrollBar:vertical { background: transparent; width: 10px; }
QScrollBar::handle:vertical { background: %(border)s; border-radius: 5px; min-height: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
QScrollBar:horizontal { background: transparent; height: 10px; }
QScrollBar::handle:horizontal { background: %(border)s; border-radius: 5px; min-width: 30px; }
"""


# ===================================================================== plumbing
class Task(QThread):
    """Runs fn(task) off the GUI thread, so sorting 15k rows never freezes the window.
    fn may call task.progress.emit(i, text) and may check task.cancel."""
    done = pyqtSignal(object)
    failed = pyqtSignal(str, str)           # kind ("words" | "value" | "cancel" | "other"), message
    progress = pyqtSignal(int, str)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn
        self.cancel = threading.Event()

    def run(self):
        try:
            self.done.emit(self.fn(self))
        except NotSortableError as e:
            self.failed.emit("words", str(e))
        except ValueError as e:
            self.failed.emit("value", str(e))
        except Cancelled:
            self.failed.emit("cancel", "Cancelled.")
        except Exception as e:
            self.failed.emit("other", f"{type(e).__name__}: {e}")


class Bridge(QObject):
    """Lets the scraper thread talk to the GUI thread (signals are thread-safe, widgets are not)."""
    progress = pyqtSignal(int, int)
    finished = pyqtSignal()


class BookModel(QAbstractTableModel):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.columns = list(COLUMNS)

    def rowCount(self, parent=QModelIndex()):
        return len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return len(self.columns)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return HEADERS[self.columns[section]]
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        col = self.columns[index.column()]
        v = self.rows[index.row()][col]
        if role == Qt.ItemDataRole.DisplayRole:
            if col == "rating":
                return f"{v:.2f}" if v else "—"
            if col in INT_COLS:
                return ("%d" % v if col == "year" else f"{v:,}") if v else "—"
            return v
        if role == Qt.ItemDataRole.TextAlignmentRole and col in NUMERIC:
            return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        if role == Qt.ItemDataRole.ToolTipRole and col in ("title", "author"):
            return v
        return None

    def set_rows(self, rows):
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def append_rows(self, new):
        self.beginInsertRows(QModelIndex(), len(self.rows), len(self.rows) + len(new) - 1)
        self.rows.extend(new)
        self.endInsertRows()

    def set_columns(self, columns):
        self.beginResetModel()
        self.columns = list(columns)
        self.endResetModel()


class MetricCard(QFrame):
    def __init__(self, caption):
        super().__init__()
        self.setObjectName("card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(0)
        self.value = QLabel("—")
        self.value.setObjectName("metricValue")
        cap = QLabel(caption)
        cap.setObjectName("muted")
        lay.addWidget(self.value)
        lay.addWidget(cap)

    def set(self, text):
        self.value.setText(text)


def section(text):
    lb = QLabel(text.upper())
    lb.setObjectName("section")
    return lb


def fill_columns(combo, columns, keep=None, prefer="title"):
    """(Re)fill a column combo box, keeping the previous choice when it still exists."""
    keep = keep if keep in columns else (prefer if prefer in columns else None)
    combo.blockSignals(True)
    combo.clear()
    for c in columns:
        combo.addItem(HEADERS[c], c)
    combo.setCurrentIndex(columns.index(keep) if keep else 0)
    combo.blockSignals(False)


# ===================================================================== Sort tab
class LevelRow(QWidget):
    removed = pyqtSignal(object)

    def __init__(self, first, columns):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        badge = QLabel("Sort by" if first else "Then by")
        badge.setObjectName("muted")
        badge.setFixedWidth(52)
        self.col = QComboBox()
        fill_columns(self.col, columns)
        lay.addWidget(badge)
        lay.addWidget(self.col, 1)
        if not first:
            b = QPushButton("✕")
            b.setObjectName("icon")
            b.setFixedWidth(30)
            b.clicked.connect(lambda: self.removed.emit(self))
            lay.addWidget(b)

    def set_columns(self, columns):
        fill_columns(self.col, columns, self.col.currentData())


class SortPanel(QWidget):
    run = pyqtSignal()

    def __init__(self, columns):
        super().__init__()
        self.columns = list(columns)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 12, 0, 0)
        v.setSpacing(8)
        v.addWidget(section("Sort columns (multi-level)"))
        self.rows_box = QVBoxLayout()
        self.rows_box.setSpacing(6)
        v.addLayout(self.rows_box)
        self.levels_ui = []
        self.add_level()
        add = QPushButton("+ Add level")
        add.clicked.connect(self.add_level)
        v.addWidget(add, 0, Qt.AlignmentFlag.AlignLeft)
        self.desc = QCheckBox("Descending (applies to all selected columns)")
        v.addWidget(self.desc)

        v.addWidget(section("Algorithm"))
        self.algo = QComboBox()
        for name, (_, cx, stable, numeric_only) in ALGORITHMS.items():
            tag = "  ·  numbers only" if numeric_only else ""
            self.algo.addItem(f"{name}  ·  {cx}  ·  {'stable' if stable else 'unstable'}{tag}", name)
        self.algo.setCurrentIndex(3)
        v.addWidget(self.algo)

        v.addWidget(section("Sort scope"))
        sc = QHBoxLayout()
        self.r_full = QRadioButton("Full dataset")
        self.r_filt = QRadioButton("Filtered results only")
        self.r_full.setChecked(True)
        grp = QButtonGroup(self)
        grp.addButton(self.r_full)
        grp.addButton(self.r_filt)
        sc.addWidget(self.r_full)
        sc.addWidget(self.r_filt)
        v.addLayout(sc)

        self.btn = QPushButton("Sort")
        self.btn.setObjectName("primary")
        self.btn.clicked.connect(lambda: self.run.emit())
        v.addWidget(self.btn)

        v.addWidget(section("Last sort"))
        m = QHBoxLayout()
        self.m_time, self.m_cmp, self.m_swp = MetricCard("time (ms)"), MetricCard("comparisons"), MetricCard("swaps / moves")
        for w in (self.m_time, self.m_cmp, self.m_swp):
            m.addWidget(w)
        v.addLayout(m)
        self.info = QLabel("")
        self.info.setObjectName("muted")
        self.info.setWordWrap(True)
        v.addWidget(self.info)
        v.addStretch(1)

    def add_level(self):
        row = LevelRow(not self.levels_ui, self.columns)
        row.removed.connect(self.remove_level)
        self.levels_ui.append(row)
        self.rows_box.addWidget(row)

    def remove_level(self, row):
        self.levels_ui.remove(row)
        row.setParent(None)
        row.deleteLater()

    def set_columns(self, columns):
        self.columns = list(columns)
        for r in self.levels_ui:
            r.set_columns(columns)

    def selected_columns(self):
        cols = []
        for r in self.levels_ui:                     # drop duplicates, keep order
            if r.col.currentData() not in cols:
                cols.append(r.col.currentData())
        return cols

    def set_primary(self, col, descending):
        r = self.levels_ui[0]
        r.col.setCurrentIndex(self.columns.index(col))
        self.desc.setChecked(descending)

    def algo_name(self):
        return self.algo.currentData()

    def scope(self):
        return "full" if self.r_full.isChecked() else "filtered"

    def show_stats(self, st):
        self.m_time.set(f"{st['ms']:,.2f}")
        self.m_cmp.set(f"{st['comparisons']:,}")
        self.m_swp.set(f"{st['swaps']:,}")
        self.info.setText(f"{st['algo']} on {st['n']:,} rows · {st['complexity']} · "
                          f"{'stable' if st['stable'] else 'not stable'}")


# ===================================================================== Search & Filter tab
class CondRow(QFrame):
    removed = pyqtSignal(object)
    applied = pyqtSignal()

    def __init__(self, first, columns):
        super().__init__()
        self.setObjectName("cond")
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 8, 10, 8)
        v.setSpacing(6)
        top = QHBoxLayout()
        if first:
            self.conn = None
            lb = QLabel("WHERE")
            lb.setObjectName("muted")
            lb.setFixedWidth(58)
            top.addWidget(lb)
        else:
            self.conn = QComboBox()
            self.conn.addItems(["AND", "OR"])
            self.conn.setFixedWidth(64)
            top.addWidget(self.conn)
        self.neg = QCheckBox("NOT")
        self.col = QComboBox()
        fill_columns(self.col, columns)
        self.op = QComboBox()
        top.addWidget(self.neg)
        top.addWidget(self.col, 1)
        top.addWidget(self.op, 1)
        v.addLayout(top)
        bottom = QHBoxLayout()
        self.val = QLineEdit()
        self.val.setPlaceholderText("value…")
        self.val.returnPressed.connect(lambda: self.applied.emit())
        bottom.addWidget(self.val, 1)
        if not first:
            b = QPushButton("✕")
            b.setObjectName("icon")
            b.setFixedWidth(30)
            b.clicked.connect(lambda: self.removed.emit(self))
            bottom.addWidget(b)
        v.addLayout(bottom)
        self.col.currentIndexChanged.connect(self.refresh_ops)
        self.refresh_ops()

    def refresh_ops(self):
        self.op.clear()
        self.op.addItems(NUM_OPS if self.col.currentData() in NUMERIC else TEXT_OPS)

    def set_columns(self, columns):
        fill_columns(self.col, columns, self.col.currentData())
        self.refresh_ops()

    def value(self):
        return {"connector": self.conn.currentText() if self.conn else "AND",
                "negate": self.neg.isChecked(), "column": self.col.currentData(),
                "op": self.op.currentText(), "value": self.val.text()}


class FilterPanel(QWidget):
    apply = pyqtSignal()
    clear = pyqtSignal()

    def __init__(self, columns):
        super().__init__()
        self.columns = list(columns)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 12, 0, 0)
        v.setSpacing(8)
        v.addWidget(section("Conditions  (AND binds tighter than OR)"))
        self.box = QVBoxLayout()
        self.box.setSpacing(6)
        v.addLayout(self.box)
        self.rows = []
        self.add_condition()
        add = QPushButton("+ Add condition")
        add.clicked.connect(self.add_condition)
        v.addWidget(add, 0, Qt.AlignmentFlag.AlignLeft)

        v.addWidget(section("Search algorithm"))
        self.algo = QComboBox()
        for name, (cx, supports) in SEARCH_ALGORITHMS.items():
            self.algo.addItem(f"{name}  ·  {cx}", name)
        self.hint = QLabel(SEARCH_ALGORITHMS["Linear Search"][1])
        self.hint.setObjectName("muted")
        self.hint.setWordWrap(True)
        self.algo.currentIndexChanged.connect(lambda: self.hint.setText(SEARCH_ALGORITHMS[self.algo.currentData()][1]))
        v.addWidget(self.algo)
        v.addWidget(self.hint)

        row = QHBoxLayout()
        a = QPushButton("Apply filter")
        a.setObjectName("primary")
        a.clicked.connect(lambda: self.apply.emit())
        c = QPushButton("Clear")
        c.clicked.connect(lambda: self.clear.emit())
        row.addWidget(a, 1)
        row.addWidget(c)
        v.addLayout(row)

        v.addWidget(section("Last search"))
        m = QHBoxLayout()
        self.m_time, self.m_cmp, self.m_hit = MetricCard("time (ms)"), MetricCard("comparisons"), MetricCard("matches")
        for w in (self.m_time, self.m_cmp, self.m_hit):
            m.addWidget(w)
        v.addLayout(m)
        self.info = QLabel("")
        self.info.setObjectName("muted")
        self.info.setWordWrap(True)
        v.addWidget(self.info)
        v.addStretch(1)

    def add_condition(self):
        r = CondRow(not self.rows, self.columns)
        r.removed.connect(self.remove_condition)
        r.applied.connect(lambda: self.apply.emit())
        self.rows.append(r)
        self.box.addWidget(r)

    def remove_condition(self, r):
        self.rows.remove(r)
        r.setParent(None)
        r.deleteLater()

    def set_columns(self, columns):
        self.columns = list(columns)
        for r in self.rows:
            r.set_columns(columns)

    def conditions(self):
        """Filled-in rows only (a lone empty row is kept so the error says what is missing)."""
        return [r.value() for r in self.rows if r.val.text().strip() or len(self.rows) == 1]

    def reset(self):
        for r in self.rows[1:]:
            r.setParent(None)
            r.deleteLater()
        self.rows = self.rows[:1]
        self.rows[0].val.clear()
        self.rows[0].neg.setChecked(False)

    def show_stats(self, st):
        self.m_time.set(f"{st['ms']:,.3f}")
        self.m_cmp.set(f"{st['comparisons']:,}")
        self.m_hit.set(f"{st['matches']:,}")
        prep = f" (+{st['prep_ms']:.2f} ms to build the index)" if st["prep_ms"] else ""
        self.info.setText(f"{st['algo']} over {st['n']:,} rows{prep}. {st['note']}")


# ===================================================================== Benchmark tab
class BenchPanel(QWidget):
    run = pyqtSignal()

    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 12, 0, 0)
        v.setSpacing(8)
        v.addWidget(section("Benchmark all sorting algorithms"))
        row = QHBoxLayout()
        self.n = QSpinBox()
        self.n.setRange(100, 200000)
        self.n.setValue(3000)
        self.n.setSingleStep(500)
        self.n.setSuffix(" rows")
        self.n.setToolTip("Random sample of the chosen scope. O(n²) sorts get slow on large samples.")
        self.btn = QPushButton("Run benchmark")
        self.btn.setObjectName("primary")
        self.btn.clicked.connect(lambda: self.run.emit())
        row.addWidget(QLabel("Sample:"))
        row.addWidget(self.n)
        row.addWidget(self.btn, 1)
        v.addLayout(row)
        self.info = QLabel("Uses the column(s), direction and scope chosen on the Sort tab. Every algorithm "
                           "sorts the same random sample. Click a header to rank.")
        self.info.setObjectName("muted")
        self.info.setWordWrap(True)
        v.addWidget(self.info)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Algorithm", "Complexity", "Stable", "Time (ms)", "Comparisons", "Swaps"])
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        v.addWidget(self.table, 1)

    def show_results(self, rows, label):
        t = self.table
        t.setSortingEnabled(False)
        t.setRowCount(len(rows))
        ok = [s for s in rows if not s["error"]]
        fastest = min(ok, key=lambda s: s["ms"])["algo"] if ok else None
        for i, s in enumerate(rows):
            if s["error"]:
                vals = [s["algo"], s["complexity"], "Yes" if s["stable"] else "No", "numbers only", "—", "—"]
            else:
                vals = [s["algo"], s["complexity"], "Yes" if s["stable"] else "No",
                        round(s["ms"], 2), s["comparisons"], s["swaps"]]
            for j, val in enumerate(vals):
                it = QTableWidgetItem()
                it.setData(Qt.ItemDataRole.DisplayRole, val)
                if j >= 3:
                    it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if s["error"]:
                    it.setForeground(QColor("#9CA3AF"))
                    it.setToolTip(s["error"])
                elif s["algo"] == fastest:
                    it.setBackground(QColor(34, 197, 94, 70))
                t.setItem(i, j, it)
        t.setSortingEnabled(True)
        t.sortByColumn(3, Qt.SortOrder.AscendingOrder)
        msg = f"{label}"
        if fastest:
            msg += f" · fastest: {fastest} (highlighted)"
        if any(s["error"] for s in rows):
            msg += " · greyed rows are numbers-only sorts: this column holds words, so they are not sorted"
        self.info.setText(msg + ". Counting/Radix show 0 comparisons because they never compare two elements.")


# ===================================================================== Main window
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Book Explorer — CS200 Project 1")
        self.resize(1500, 900)
        self.all, self.conds = [], []                 # all = full dataset, model.rows = what the table shows
        self.model = BookModel()
        self.scraper, self.scraper_url = None, None
        self.task, self.dark = None, False
        self.last_col, self.last_desc = None, False
        self.bridge = Bridge()
        self.bridge.progress.connect(self.on_scrape_progress)
        self.bridge.finished.connect(self.on_scrape_done)
        self.build_ui()
        self.apply_theme()
        self.set_scrape_state("idle")
        if os.path.exists(CSV_FILE):
            self.load_csv(CSV_FILE)

    # ---------------------------------------------------------------- layout
    def build_ui(self):
        root = QWidget()
        self.setCentralWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(14, 14, 14, 10)
        lay.setSpacing(12)

        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(14, 12, 14, 12)
        r1 = QHBoxLayout()
        self.query = QLineEdit()
        self.query.setPlaceholderText("Paste an Open Library search URL (bonus) or type a search term. Empty = English literature")
        self.target = QSpinBox()
        self.target.setRange(100, 200000)
        self.target.setValue(15000)
        self.target.setSingleStep(1000)
        self.target.setSuffix(" records")
        self.fresh = QCheckBox("Start fresh")
        self.fresh.setToolTip("Ignore the saved books.csv and begin a new scrape from page 1")
        self.b_start = QPushButton("▶  Start")
        self.b_start.setObjectName("primary")
        self.b_pause = QPushButton("⏸  Pause")
        self.b_resume = QPushButton("⏵  Resume")
        self.b_stop = QPushButton("⏹  Stop")
        self.b_stop.setObjectName("danger")
        self.b_load = QPushButton("Load CSV")
        self.b_save = QPushButton("Save CSV")
        self.b_theme = QPushButton("🌙")
        self.b_theme.setFixedWidth(40)
        self.b_start.clicked.connect(self.start_scrape)
        self.b_pause.clicked.connect(self.pause_scrape)
        self.b_resume.clicked.connect(self.resume_scrape)
        self.b_stop.clicked.connect(self.stop_scrape)
        self.b_load.clicked.connect(self.load_dialog)
        self.b_save.clicked.connect(self.save_dialog)
        self.b_theme.clicked.connect(self.toggle_theme)
        self.query.returnPressed.connect(self.start_scrape)
        r1.addWidget(self.query, 1)
        for w in (self.target, self.fresh, self.b_start, self.b_pause, self.b_resume, self.b_stop,
                  self.b_load, self.b_save, self.b_theme):
            r1.addWidget(w)
        cl.addLayout(r1)
        self.bar = QProgressBar()
        self.bar.setMaximum(self.target.value())
        self.bar.setFormat("%v / %m records  (%p%)")
        cl.addWidget(self.bar)
        lay.addWidget(card)

        split = QSplitter(Qt.Orientation.Horizontal)
        self.view = QTableView()
        self.view.setModel(self.model)
        self.view.setAlternatingRowColors(True)
        self.view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.view.setShowGrid(False)
        self.view.setWordWrap(False)
        self.view.verticalHeader().setVisible(False)
        self.view.verticalHeader().setDefaultSectionSize(30)
        h = self.view.horizontalHeader()
        h.setSectionsClickable(True)
        h.setSortIndicatorShown(True)
        h.setSortIndicatorClearable(True)
        h.setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        h.setStretchLastSection(True)
        h.sectionClicked.connect(self.on_header_click)
        self.apply_widths()
        split.addWidget(self.view)

        cols = self.model.columns
        self.sort_panel, self.filter_panel, self.bench_panel = SortPanel(cols), FilterPanel(cols), BenchPanel()
        self.sort_panel.run.connect(self.run_sort)
        self.filter_panel.apply.connect(self.apply_filter)
        self.filter_panel.clear.connect(self.clear_filter)
        self.bench_panel.run.connect(self.run_benchmark)
        self.tabs = QTabWidget()
        for panel, name in ((self.sort_panel, "Sort"), (self.filter_panel, "Search & Filter"), (self.bench_panel, "Benchmark")):
            sc = QScrollArea()
            sc.setWidgetResizable(True)
            sc.setWidget(panel)
            self.tabs.addTab(sc, name)
        self.tabs.setMinimumWidth(430)
        split.addWidget(self.tabs)
        split.setStretchFactor(0, 1)
        split.setSizes([1000, 470])
        lay.addWidget(split, 1)

        sb = self.statusBar()
        self.busy_bar = QProgressBar()
        self.busy_bar.setRange(0, 0)
        self.busy_bar.setFixedWidth(120)
        self.busy_label = QLabel("")
        self.busy_cancel = QPushButton("Cancel")
        self.busy_cancel.clicked.connect(lambda: self.task and self.task.cancel.set())
        self.busy_box = QWidget()
        bl = QHBoxLayout(self.busy_box)
        bl.setContentsMargins(0, 0, 0, 0)
        for w in (self.busy_label, self.busy_bar, self.busy_cancel):
            bl.addWidget(w)
        self.busy_box.hide()
        self.counts = QLabel("")
        sb.addWidget(self.busy_box)
        sb.addPermanentWidget(self.counts)
        self.update_counts()

    def apply_widths(self):
        for i, c in enumerate(self.model.columns):
            self.view.setColumnWidth(i, WIDTHS[c])

    def apply_theme(self):
        QApplication.instance().setStyleSheet(QSS % (DARK if self.dark else LIGHT))
        self.b_theme.setText("☀" if self.dark else "🌙")

    def toggle_theme(self):
        self.dark = not self.dark
        self.apply_theme()

    # ---------------------------------------------------------------- columns with no data
    def refresh_columns(self):
        """Hide columns where every scraped value is empty (0 / Unknown), so dead columns never
        appear in the table, sort lists or filters. Re-scrape after fixing the parser to get them back."""
        rows = self.all
        visible = [c for c in COLUMNS if not (rows and all(r[c] in (0, 0.0, "Unknown", "") for r in rows))]
        if visible != self.model.columns:
            self.model.set_columns(visible)
            self.apply_widths()
            self.sort_panel.set_columns(visible)
            self.filter_panel.set_columns(visible)
            hidden = [HEADERS[c] for c in COLUMNS if c not in visible]
            if hidden:
                self.statusBar().showMessage("Hidden (no data in the scraped pages): " + ", ".join(hidden), 10000)

    # ---------------------------------------------------------------- scraping
    def set_scrape_state(self, s):
        self.b_start.setEnabled(s == "idle")
        self.b_pause.setEnabled(s == "running")
        self.b_resume.setEnabled(s == "paused")
        self.b_stop.setEnabled(s in ("running", "paused"))
        self.b_load.setEnabled(s == "idle")
        self.query.setEnabled(s == "idle")
        self.target.setEnabled(s == "idle")
        self.fresh.setEnabled(s == "idle")

    def start_scrape(self):
        if not self.b_start.isEnabled() or self.busy():
            return
        url = normalize_source(self.query.text())
        fresh = self.fresh.isChecked() or bool(self.scraper_url and url != self.scraper_url)
        if self.scraper and self.scraper_url == url and not fresh:
            self.scraper.target = self.target.value()             # continue where it stopped
        else:
            if fresh and self.all and QMessageBox.question(
                    self, "New scrape", "This replaces the current dataset and books.csv. Continue?"
            ) != QMessageBox.StandardButton.Yes:
                return
            self.scraper = BookScraper(url, self.target.value(), CSV_FILE, fresh=fresh, cache_dir="html_cache",
                                       on_progress=self.bridge.progress.emit, on_done=self.bridge.finished.emit)
            self.scraper_url = url
            self.fresh.setChecked(False)
            self.all = list(self.scraper.records)                 # shows records saved by an earlier run
            self.conds = []
            self.filter_panel.reset()
            self.model.set_rows(list(self.all))
        self.bar.setMaximum(self.scraper.target)
        self.bar.setValue(min(len(self.all), self.scraper.target))
        self.scraper.start()
        self.set_scrape_state("running")
        self.statusBar().showMessage("Scraping…")
        self.update_counts()

    def pause_scrape(self):
        self.scraper.pause()
        self.set_scrape_state("paused")
        self.statusBar().showMessage("Paused (finishes the current page first).")

    def resume_scrape(self):
        self.scraper.resume()
        self.set_scrape_state("running")
        self.statusBar().showMessage("Resumed.")

    def stop_scrape(self):
        self.scraper.stop()
        self.set_scrape_state("stopping")                          # re-enabled when the thread ends

    def on_scrape_progress(self, n, target):
        new = self.scraper.records[len(self.all):n]
        if new:
            self.all.extend(new)
            if not self.conds:
                self.model.append_rows(new)
        self.bar.setMaximum(target)
        self.bar.setValue(min(len(self.all), target))
        self.update_counts()

    def on_scrape_done(self):
        self.set_scrape_state("idle")
        err = self.scraper.last_error if self.scraper else ""
        msg = f"Scraping finished: {len(self.all):,} records saved to {CSV_FILE}."
        self.statusBar().showMessage(f"{msg}  ⚠ {err}" if err else msg, 15000)
        self.refresh_columns()

    # ---------------------------------------------------------------- data helpers
    def update_counts(self):
        tag = "  ·  filter active" if self.conds else ""
        self.counts.setText(f"{len(self.model.rows):,} shown of {len(self.all):,} records{tag}   ")

    def load_dialog(self):
        p, _ = QFileDialog.getOpenFileName(self, "Load CSV", "", "CSV (*.csv)")
        if p:
            self.load_csv(p)

    def load_csv(self, path):
        try:
            rows = load_csv(path)
        except Exception as e:
            QMessageBox.warning(self, "Load failed", str(e))
            return
        self.scraper, self.scraper_url = None, None
        self.all, self.conds = rows, []
        self.filter_panel.reset()
        self.model.set_columns(list(COLUMNS))
        self.model.set_rows(list(rows))
        self.last_col = None
        self.view.horizontalHeader().setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        self.bar.setMaximum(max(len(rows), 1))
        self.bar.setValue(len(rows))
        self.refresh_columns()
        self.apply_widths()
        self.update_counts()
        self.statusBar().showMessage(f"Loaded {len(rows):,} records from {os.path.basename(path)}", 6000)

    def save_dialog(self):
        if not self.all:
            return
        p, _ = QFileDialog.getSaveFileName(self, "Save CSV", CSV_FILE, "CSV (*.csv)")
        if p:
            save_csv(self.all, p)
            self.statusBar().showMessage(f"Saved {len(self.all):,} records to {p}", 6000)

    # ---------------------------------------------------------------- background tasks
    def busy(self):
        return bool(self.task and self.task.isRunning())

    def start_task(self, label, fn, on_done):
        if self.busy():
            return
        t = Task(fn)
        t.done.connect(on_done)
        t.failed.connect(self.on_task_failed)
        t.progress.connect(lambda i, s: self.busy_label.setText(s))
        t.finished.connect(self.on_task_finished)
        self.task = t
        self.busy_label.setText(label)
        self.busy_box.show()
        self.tabs.setEnabled(False)
        t.start()

    def on_task_finished(self):
        self.busy_box.hide()
        self.tabs.setEnabled(True)

    def on_task_failed(self, kind, msg):
        if kind == "words":
            QMessageBox.warning(self, "Cannot sort this column", msg)
        elif kind == "value":
            QMessageBox.warning(self, "Invalid input", msg)
        self.statusBar().showMessage(msg, 8000)

    # ---------------------------------------------------------------- sorting
    def on_header_click(self, i):
        if self.busy() or not self.all:
            return
        col = self.model.columns[i]
        desc = (not self.last_desc) if self.last_col == col else False
        self.sort_panel.set_primary(col, desc)
        self.run_sort(only=[col])

    def run_sort(self, only=None):
        if self.busy() or not self.all:
            return
        cols = only if isinstance(only, list) else self.sort_panel.selected_columns()
        desc = self.sort_panel.desc.isChecked()
        algo, scope = self.sort_panel.algo_name(), self.sort_panel.scope()
        base = list(self.all) if scope == "full" else list(self.model.rows)
        conds = list(self.conds)

        def job(task):
            res, st = sort_records(base, cols, desc, algo, task.cancel)
            view = res
            if scope == "full" and conds:                       # keep the active filter after a full sort
                view, _ = apply_filter(res, conds, "Linear Search")
            return scope, res, view, st, cols, desc

        self.start_task(f"Sorting {len(base):,} rows with {algo}…", job, self.on_sort_done)

    def on_sort_done(self, result):
        scope, res, view, st, cols, desc = result
        if scope == "full":
            self.all = res
        self.model.set_rows(list(view))
        self.sort_panel.show_stats(st)
        self.last_col, self.last_desc = cols[0], desc
        if cols[0] in self.model.columns:
            self.view.horizontalHeader().setSortIndicator(
                self.model.columns.index(cols[0]),
                Qt.SortOrder.DescendingOrder if desc else Qt.SortOrder.AscendingOrder)
        self.update_counts()
        names = ", ".join(HEADERS[c] for c in cols)
        self.statusBar().showMessage(f"Sorted by {names} with {st['algo']} in {st['ms']:,.2f} ms "
                                     f"({st['comparisons']:,} comparisons, {st['swaps']:,} swaps)", 8000)

    # ---------------------------------------------------------------- benchmark
    def run_benchmark(self):
        if self.busy() or not self.all:
            return
        cols, desc = self.sort_panel.selected_columns(), self.sort_panel.desc.isChecked()
        base = list(self.all) if self.sort_panel.scope() == "full" else list(self.model.rows)
        size = self.bench_panel.n.value()
        label = f"{min(size, len(base)):,} rows by " + ", ".join(HEADERS[c] for c in cols)

        def job(task):
            return run_benchmark(base, cols, desc, size, lambda i, s: task.progress.emit(i, s), task.cancel)

        self.start_task("Benchmarking…", job, lambda rows: self.on_bench_done(rows, label))

    def on_bench_done(self, rows, label):
        self.bench_panel.show_results(rows, label)
        self.tabs.setCurrentIndex(2)
        self.statusBar().showMessage("Benchmark complete.", 6000)

    # ---------------------------------------------------------------- search & filter
    def apply_filter(self):
        if self.busy() or not self.all:
            return
        conds = self.filter_panel.conditions()
        algo = self.filter_panel.algo.currentData()
        base = list(self.all)

        def job(task):
            matches, st = apply_filter(base, conds, algo)       # raises ValueError on bad input
            return conds, matches, st

        self.start_task("Searching…", job, self.on_filter_done)

    def on_filter_done(self, result):
        conds, matches, st = result
        self.conds = conds
        self.model.set_rows(list(matches))
        self.filter_panel.show_stats(st)
        self.update_counts()
        self.statusBar().showMessage(f"{st['matches']:,} matches ({st['algo']}, {st['ms']:,.3f} ms, "
                                     f"{st['comparisons']:,} comparisons)", 8000)

    def clear_filter(self):
        if self.busy():
            return
        self.conds = []
        self.filter_panel.reset()
        self.model.set_rows(list(self.all))
        self.update_counts()

    def closeEvent(self, e):
        if self.scraper:
            self.scraper.stop()
        if self.task:
            self.task.cancel.set()
            self.task.wait(2000)
        super().closeEvent(e)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = MainWindow()
    w.show()
    sys.exit(app.exec())
