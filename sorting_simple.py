

import math
import time
class NotSortableError(ValueError):
    """Raised when an algorithm cannot sort the selected column (e.g. words)."""

class Cancelled(Exception):
    """Raised inside a running sort when the GUI's Cancel button sets the cancel event."""



# Comparison sorts:
def bubbleSort(arr,key):
    a=arr[:]
    n=len(a)
    comparisons=swaps=0
    for i in range(n-1):
        swapped=False;
        
        for j in range(n-1-i):
            comparisons+=1
            if(key(a[j])>key(a[j+1])):
             a[j],a[j+1]=a[j+1],a[j]
             swaps+=1
             swapped=True;
        # if it is already swapped then break the loop
        if not swapped:
            break
    return a,comparisons,swaps


def selectionSort(arr,key):
    a=arr
    n=len(a)
    comparisons=swaps=0
    for i in range(n-1):
        smallest=i
        for j in range(i+1 , n ):
            comparisons+=1
            if(key(a[j])<key(a[smallest])):
                smallest=j
                
        if(smallest!=i):
                a[i],a[smallest]=a[smallest],a[i]
                swaps+=1
    return a , comparisons, swaps                

def insertion_sort(arr, key):
    a = arr[:]
    comparisons = swaps = 0
    for i in range(1, len(a)):
        current = a[i]
        j = i - 1
        while j >= 0:
            comparisons += 1
            if key(current) < key(a[j]):
                a[j + 1] = a[j]             
                swaps += 1
                j -= 1
            else:
                break
        a[j + 1] = current
    return a, comparisons, swaps


def _merge_core(arr, key, cutoff):
    """Merge sort; runs of <= cutoff elements are finished with insertion sort."""
    a = arr[:]
    aux = a[:]
    comparisons = swaps = 0

    def sort(lo, hi):                         # sorts a[lo:hi]
        nonlocal comparisons, swaps
        if hi - lo < 2:
            return
        if hi - lo <= cutoff:                 # hybrid part: small run -> insertion sort
            for i in range(lo + 1, hi):
                current, j = a[i], i - 1
                while j >= lo:
                    comparisons += 1
                    if key(current) < key(a[j]):
                        a[j + 1] = a[j]
                        swaps += 1
                        j -= 1
                    else:
                        break
                a[j + 1] = current
            return
        mid = (lo + hi) // 2
        sort(lo, mid)
        sort(mid, hi)
        aux[lo:hi] = a[lo:hi]
        i, j = lo, mid
        for k in range(lo, hi):               # merge the two sorted halves
            if i >= mid:
                a[k] = aux[j]
                j += 1
            elif j >= hi:
                a[k] = aux[i]
                i += 1
            else:
                comparisons += 1
                if key(aux[j]) < key(aux[i]):  # strict '<' keeps equal items in order (stable)
                    a[k] = aux[j]
                    j += 1
                else:
                    a[k] = aux[i]
                    i += 1
            swaps += 1

    sort(0, len(a))
    return a, comparisons, swaps


def merge_sort(arr, key):
    return _merge_core(arr, key, cutoff=1)


def hybrid_merge_sort(arr, key):
    return _merge_core(arr, key, cutoff=16)


def quick_sort(arr, key):
   
    a = arr[:]
    comparisons = swaps = 0
    stack = [(0, len(a) - 1)]
    while stack:
        lo, hi = stack.pop()
        while lo < hi:
            mid = (lo + hi) // 2
            comparisons += 1                 
            if key(a[mid]) < key(a[lo]):
                a[mid], a[lo] = a[lo], a[mid]
                swaps += 1
            comparisons += 1
            if key(a[hi]) < key(a[lo]):
                a[hi], a[lo] = a[lo], a[hi]
                swaps += 1
            comparisons += 1
            if key(a[hi]) < key(a[mid]):
                a[hi], a[mid] = a[mid], a[hi]
                swaps += 1
            pivot = key(a[mid])
            i, j = lo, hi
            while i <= j:
                while True:
                    comparisons += 1
                    if key(a[i]) < pivot:
                        i += 1
                    else:
                        break
                while True:
                    comparisons += 1
                    if pivot < key(a[j]):
                        j -= 1
                    else:
                        break
                if i <= j:
                    if i != j:
                        a[i], a[j] = a[j], a[i]
                        swaps += 1
                    i += 1
                    j -= 1
            if j - lo < hi - i:               # do the smaller side first
                stack.append((i, hi))
                hi = j
            else:
                stack.append((lo, j))
                lo = i
    return a, comparisons, swaps


def heap_sort(arr, key):
    a = arr[:]
    comparisons = swaps = 0
    n = len(a)

    def sift_down(i, end):
        nonlocal comparisons, swaps
        while True:
            left = 2 * i + 1
            if left >= end:
                return
            biggest = left
            if left + 1 < end:
                comparisons += 1
                if key(a[left]) < key(a[left + 1]):
                    biggest = left + 1
            comparisons += 1
            if key(a[i]) < key(a[biggest]):
                a[i], a[biggest] = a[biggest], a[i]
                swaps += 1
                i = biggest
            else:
                return

    for i in range(n // 2 - 1, -1, -1):       # build a max-heap
        sift_down(i, n)
    for end in range(n - 1, 0, -1):           # move the max to the end, repair the heap
        a[0], a[end] = a[end], a[0]
        swaps += 1
        sift_down(0, end)
    return a, comparisons, swaps


def shell_sort(arr, key):
    a = arr[:]
    comparisons = swaps = 0
    gap = len(a) // 2
    while gap > 0:
        for i in range(gap, len(a)):
            current, j = a[i], i
            while j >= gap:
                comparisons += 1
                if key(current) < key(a[j - gap]):
                    a[j] = a[j - gap]
                    swaps += 1
                    j -= gap
                else:
                    break
            a[j] = current
        gap //= 2
    return a, comparisons, swaps


def comb_sort(arr, key):
    a = arr[:]
    comparisons = swaps = 0
    n = len(a)
    gap, done = n, False
    while gap > 1 or not done:
        gap = max(1, int(gap / 1.3))
        done = True
        for i in range(n - gap):
            comparisons += 1
            if key(a[i + gap]) < key(a[i]):
                a[i], a[i + gap] = a[i + gap], a[i]
                swaps += 1
                done = False
    return a, comparisons, swaps


# ============================================================ numbers-only sorts
def _number_keys(arr, key, name):
    keys = [key(x) for x in arr]
    for k in keys:
        if isinstance(k, str):
            raise NotSortableError(f"Words are not sorted: {name} works on numbers only.")
    return keys


def _whole_numbers(keys, name):
    for k in keys:
        if isinstance(k, float) and not k.is_integer():
            raise NotSortableError(f"{name} needs whole numbers but this column has decimals. "
                                   f"Use Bucket Sort or a comparison sort.")
    return [int(k) for k in keys]


def counting_sort(arr, key):
    comparisons = swaps = 0                   # never compares two elements -> 0 comparisons
    if not arr:
        return [], 0, 0
    keys = _whole_numbers(_number_keys(arr, key, "Counting Sort"), "Counting Sort")
    lo, hi = min(keys), max(keys)
    if hi - lo + 1 > 5_000_000:
        raise NotSortableError("Counting Sort: value range is too large for this column.")
    count = [0] * (hi - lo + 2)
    for k in keys:                            # 1) count each value
        count[k - lo + 1] += 1
    for i in range(1, len(count)):            # 2) prefix sums = where each value starts
        count[i] += count[i - 1]
    out = [None] * len(arr)
    for x, k in zip(arr, keys):               # 3) place left to right (keeps it stable)
        out[count[k - lo]] = x
        count[k - lo] += 1
        swaps += 1
    return out, comparisons, swaps


def radix_sort(arr, key):
    comparisons = swaps = 0                   # LSD radix, base 10
    if not arr:
        return [], 0, 0
    keys = _whole_numbers(_number_keys(arr, key, "Radix Sort"), "Radix Sort")
    lo = min(keys)
    pairs = [(k - lo, x) for k, x in zip(keys, arr)]     # shift so all keys are >= 0
    biggest = max(p[0] for p in pairs)
    exp = 1
    while biggest // exp > 0:                 # one pass per digit, least significant first
        buckets = [[] for _ in range(10)]
        for p in pairs:
            buckets[(p[0] // exp) % 10].append(p)
            swaps += 1
        pairs = [p for b in buckets for p in b]
        exp *= 10
    return [p[1] for p in pairs], comparisons, swaps


def bucket_sort(arr, key):
    comparisons = swaps = 0
    n = len(arr)
    if n < 2:
        return arr[:], 0, 0
    keys = _number_keys(arr, key, "Bucket Sort")
    lo, hi = min(keys), max(keys)
    if lo == hi:
        return arr[:], 0, 0
    nb = max(2, int(math.sqrt(n)))
    buckets = [[] for _ in range(nb)]
    for x, k in zip(arr, keys):               # spread items over buckets by value
        buckets[int((k - lo) / (hi - lo) * (nb - 1))].append(x)
        swaps += 1
    out = []
    for b in buckets:                         # sort each bucket, then join them in order
        if len(b) > 1:
            b, c, s = hybrid_merge_sort(b, key)
            comparisons += c
            swaps += s
        out.extend(b)
        swaps += len(b)
    return out, comparisons, swaps


# ============================================================ registry + wrapper
# name -> (function, complexity, stable?, numbers_only?)
ALGORITHMS = {
    "Bubble Sort":       (bubbleSort, "O(n^2)", True, False),
    "Selection Sort":    (selectionSort, "O(n^2)", False, False),
    "Insertion Sort":    (insertion_sort, "O(n^2)", True, False),
    "Merge Sort":        (merge_sort, "O(n log n)", True, False),
    "Hybrid Merge Sort": (hybrid_merge_sort, "O(n log n)", True, False),
    "Quick Sort":        (quick_sort, "O(n log n) avg, O(n^2) worst", False, False),
    "Heap Sort":         (heap_sort, "O(n log n)", False, False),
    "Shell Sort":        (shell_sort, "about O(n^1.5)", False, False),
    "Comb Sort":         (comb_sort, "O(n^2) worst, ~O(n log n) avg", False, False),
    "Counting Sort":     (counting_sort, "O(n + k)", True, True),
    "Radix Sort":        (radix_sort, "O(d * (n + b))", True, True),
    "Bucket Sort":       (bucket_sort, "O(n + k) avg, O(n^2) worst", True, True),
}


def make_key(cols, cancel=None):
    """Key for one or more columns; words compare case-insensitively.
    If a threading.Event is given, the key raises Cancelled once it is set (checked every
    16384 calls) - every algorithm calls key() on each comparison, so this stops any sort."""
    def norm(v):
        return v.lower() if isinstance(v, str) else v
    if len(cols) == 1:
        base = lambda r: norm(r[cols[0]])
    else:
        base = lambda r: tuple(norm(r[c]) for c in cols)  # multi-level: tuple comparison
    if cancel is None:
        return base
    calls = 0

    def checked(r):
        nonlocal calls
        calls += 1
        if not calls & 0x3FFF and cancel.is_set():
            raise Cancelled()
        return base(r)
    return checked


def sort_records(records, cols, descending, algo_name, cancel=None):
    """Returns (sorted_records, stats). descending applies to all selected columns
    (sorted ascending, then the list is reversed)."""
    func, complexity, stable, numbers_only = ALGORITHMS[algo_name]
    if numbers_only:
        for col in cols:                      # words are checked first, in every selected column
            if any(isinstance(r[col], str) for r in records):
                raise NotSortableError(
                    f"Words are not sorted: column '{col}' contains text, and {algo_name} "
                    f"works on numbers only. Pick a comparison sort (Merge, Quick, ...).")
        if len(cols) > 1:
            raise NotSortableError(f"{algo_name} sorts one numeric column at a time. "
                                   f"Use a comparison sort for multi-level sorting.")
    t0 = time.perf_counter()
    result, comparisons, swaps = func(records, make_key(cols, cancel))
    if descending:
        result.reverse()
    ms = (time.perf_counter() - t0) * 1000
    return result, {"algo": algo_name, "complexity": complexity, "stable": stable, "ms": ms,
                    "comparisons": comparisons, "swaps": swaps, "n": len(records)}







