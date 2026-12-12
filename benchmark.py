
import random

from sorting_simple import ALGORITHMS, NotSortableError, sort_records


def run_benchmark(records, cols, descending=False, sample_size=3000, progress=None, cancel=None):
   
    n = min(sample_size, len(records))
    sample = random.Random(1).sample(list(records), n)
    results = []
    for i, name in enumerate(ALGORITHMS):
        if progress:
            progress(i, f"Benchmark {i + 1}/{len(ALGORITHMS)}: {name}...")
        try:
            _, st = sort_records(sample, cols, descending, name, cancel)
            st["error"] = ""
        except NotSortableError as e:
            st = {"algo": name, "complexity": ALGORITHMS[name][1], "stable": ALGORITHMS[name][2],
                  "ms": None, "comparisons": None, "swaps": None, "n": n, "error": str(e)}
        results.append(st)
    return results


