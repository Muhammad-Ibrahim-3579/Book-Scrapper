"""searching.py - search algorithms + composite filters (no Qt). Same style as sorting_simple.py.

    matches, stats = apply_filter(records, conditions, "Binary Search")

A condition is a dict:
    {"connector": "AND" | "OR",   # how it joins the PREVIOUS condition (ignored for the first)
     "negate": False,             # True = NOT
     "column": "year", "op": ">=", "value": "1990"}

TEXT operators   : contains, starts with, ends with, equals      (case-insensitive)
NUMBER operators : =, >, >=, <, <=
Precedence       : AND binds tighter than OR     ->   A OR B AND C  ==  A OR (B AND C)

Binary / Jump / Hash need an index (sorted copy or dictionary) built first. That cost is
reported separately as prep_ms; "ms" and "comparisons" describe the search itself.
If an algorithm cannot handle the filter, it falls back to linear search and says so.
"""
import math
import time

from sorting_simple import merge_sort            # your own sort builds the sorted copy

TEXT_OPS = ["contains", "starts with", "ends with", "equals"]
NUM_OPS = ["=", ">", ">=", "<", "<="]
SEARCH_ALGORITHMS = {                              # name -> (complexity, what it supports)
    "Linear Search": ("O(n)", "any operator"),
    "Binary Search": ("O(log n)", "equals + number comparisons (sorts a copy first)"),
    "Jump Search":   ("O(sqrt n)", "exact match only (sorts a copy first)"),
    "Hash Search":   ("O(1) average", "exact match only (builds a dictionary first)"),
}


# ---------------------------------------------------------------- predicates
def is_numeric_column(records, column):
    return all(isinstance(r[column], (int, float)) and not isinstance(r[column], bool)
               for r in records)


def make_predicate(column, op, value, numeric):
    """-> function(record) -> bool. Raises ValueError with a message the GUI can show."""
    if numeric:
        if op not in NUM_OPS:
            raise ValueError(f"Operator '{op}' is for text; column '{column}' holds numbers.")
        try:
            v = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"'{value}' is not a number (column: {column}).")
        tests = {"=": lambda x: x == v, ">": lambda x: x > v, ">=": lambda x: x >= v,
                 "<": lambda x: x < v, "<=": lambda x: x <= v}
        test = tests[op]
        return lambda r: test(r[column])
    if op not in TEXT_OPS:
        raise ValueError(f"Operator '{op}' is for numbers; column '{column}' holds text.")
    v = str(value).lower()
    tests = {"contains": lambda s: v in s, "starts with": lambda s: s.startswith(v),
             "ends with": lambda s: s.endswith(v), "equals": lambda s: s == v}
    test = tests[op]
    return lambda r: test(str(r[column]).lower())


def _search_value(value, numeric):
    return float(value) if numeric else str(value).lower()


def _column_key(column, numeric):
    return (lambda r: r[column]) if numeric else (lambda r: str(r[column]).lower())


# ---------------------------------------------------------------- linear search
def linear_search(records, pred):
    """Test every record. Returns (matches, comparisons)."""
    comparisons = 0
    matches = []
    for r in records:
        comparisons += 1
        if pred(r):
            matches.append(r)
    return matches, comparisons


def filter_linear(records, groups):
    """Composite filter. groups = list of OR-groups, each a list of (pred, negate)."""
    comparisons = 0
    matches = []
    for r in records:
        for group in groups:                      # OR between groups
            ok = True
            for pred, negate in group:            # AND inside a group
                comparisons += 1
                if pred(r) == negate:             # passes only if pred(r) != negate
                    ok = False
                    break
            if ok:
                matches.append(r)
                break
    return matches, comparisons


# ---------------------------------------------------------------- sorted-copy index
def build_sorted_index(records, column, numeric):
    """Sorted copy of (original_position, record) pairs plus the list of their keys."""
    key = _column_key(column, numeric)
    ordered, _, _ = merge_sort(list(enumerate(records)), lambda p: key(p[1]))
    return ordered, [key(p[1]) for p in ordered]


def lower_bound(keys, x):
    """First index whose key >= x. Returns (index, comparisons)."""
    lo, hi, comparisons = 0, len(keys), 0
    while lo < hi:
        mid = (lo + hi) // 2
        comparisons += 1
        if keys[mid] < x:
            lo = mid + 1
        else:
            hi = mid
    return lo, comparisons


def upper_bound(keys, x):
    """First index whose key > x. Returns (index, comparisons)."""
    lo, hi, comparisons = 0, len(keys), 0
    while lo < hi:
        mid = (lo + hi) // 2
        comparisons += 1
        if keys[mid] <= x:
            lo = mid + 1
        else:
            hi = mid
    return lo, comparisons


def binary_search(ordered, keys, op, x):
    """Positions of matching records. Returns (positions, comparisons)."""
    n = len(keys)
    lo, hi, comparisons = 0, n, 0
    if op in ("=", "equals"):
        lo, c1 = lower_bound(keys, x)
        hi, c2 = upper_bound(keys, x)
        comparisons = c1 + c2
    elif op == ">":
        lo, comparisons = upper_bound(keys, x)
    elif op == ">=":
        lo, comparisons = lower_bound(keys, x)
    elif op == "<":
        hi, comparisons = lower_bound(keys, x)
    elif op == "<=":
        hi, comparisons = upper_bound(keys, x)
    return [ordered[i][0] for i in range(lo, hi)], comparisons


def jump_search(ordered, keys, x):
    """Exact match. Jump ahead sqrt(n) at a time, then scan one block."""
    n = len(keys)
    step = max(1, int(math.sqrt(n)))
    comparisons = 0
    prev = 0
    while prev < n:                               # jump while the block's last key is < x
        comparisons += 1
        if keys[min(prev + step, n) - 1] >= x:
            break
        prev += step
    i = prev
    while i < n and i < prev + step:              # scan inside the block
        comparisons += 1
        if keys[i] >= x:
            break
        i += 1
    positions = []
    while i < n:                                  # collect every duplicate
        comparisons += 1
        if keys[i] != x:
            break
        positions.append(ordered[i][0])
        i += 1
    return positions, comparisons


# ---------------------------------------------------------------- hash index
def build_hash_index(records, column, numeric):
    key = _column_key(column, numeric)
    index = {}
    for pos, r in enumerate(records):
        index.setdefault(key(r), []).append(pos)
    return index


def hash_search(index, x):
    """One dictionary lookup = 1 comparison. Returns (positions, comparisons)."""
    return list(index.get(x, [])), 1


# ---------------------------------------------------------------- the one entry point
def _supports(algo, op, numeric):
    exact = op in ("=", "equals")
    if algo == "Binary Search":
        return numeric or exact
    return algo in ("Jump Search", "Hash Search") and exact


def apply_filter(records, conditions, algo="Linear Search"):
    """Filter records. Returns (matches in original order, stats). Raises ValueError for bad input."""
    t0 = time.perf_counter()
    stats = {"algo": "Linear Search", "ms": 0.0, "prep_ms": 0.0, "comparisons": 0,
             "matches": 0, "n": len(records), "note": ""}
    if not conditions:
        stats["matches"] = len(records)
        return list(records), stats
    if not records:                               # nothing to search: no matches, and the
        return [], stats                          # column type can't be detected anyway
    groups = []                                   # compile (and validate) every condition first
    numeric_of = {}
    for i, cd in enumerate(conditions):
        col = cd["column"]
        if col not in numeric_of:
            numeric_of[col] = is_numeric_column(records, col)
        if not str(cd["value"]).strip():
            raise ValueError("Enter a value for every condition.")
        pred = make_predicate(col, cd["op"], str(cd["value"]).strip(), numeric_of[col])
        if i == 0 or cd.get("connector") == "OR":
            groups.append([])
        groups[-1].append((pred, bool(cd.get("negate"))))

    cd = conditions[0]
    if len(conditions) == 1 and algo != "Linear Search" and _supports(algo, cd["op"], numeric_of[cd["column"]]):
        col, numeric = cd["column"], numeric_of[cd["column"]]
        x = _search_value(str(cd["value"]).strip(), numeric)
        p0 = time.perf_counter()                  # --- build the index (not part of the search time)
        if algo == "Hash Search":
            index = build_hash_index(records, col, numeric)
        else:
            ordered, keys = build_sorted_index(records, col, numeric)
        p1 = time.perf_counter()                  # --- the search itself
        if algo == "Hash Search":
            positions, comparisons = hash_search(index, x)
        elif algo == "Jump Search":
            positions, comparisons = jump_search(ordered, keys, x)
        else:
            positions, comparisons = binary_search(ordered, keys, cd["op"], x)
        found = set(positions)
        negate = bool(cd.get("negate"))
        matches = [r for i, r in enumerate(records) if (i in found) != negate]
        stats.update(algo=algo, prep_ms=(p1 - p0) * 1000, ms=(time.perf_counter() - p1) * 1000,
                     comparisons=comparisons)
    else:
        if algo != "Linear Search":
            stats["note"] = f"{algo} cannot handle this filter, so linear search was used."
        s0 = time.perf_counter()
        matches, comparisons = filter_linear(records, groups)
        stats.update(ms=(time.perf_counter() - s0) * 1000, comparisons=comparisons)
    stats["matches"] = len(matches)
    return matches, stats
