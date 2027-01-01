"""Table S5: paired medians, signed ranks, bootstrap intervals and Holm p-values."""
from common import read, write
from itertools import product
from random import Random
from statistics import median

def signed_rank(differences):
    """Two-sided exact P conditional on nonzero absolute ranks with midranks for ties."""
    magnitude = sorted(abs(value) for value in differences if value)
    scores = []
    for value in differences:
        if not value:
            continue
        first = magnitude.index(abs(value)) + 1
        last = len(magnitude) - magnitude[::-1].index(abs(value))
        scores.append((first + last) * (1 if value > 0 else -1))  # twice the rank
    threshold = abs(sum(scores))
    extreme = sum(abs(sum(v)) >= threshold for v in product(*[(x, -x) for x in scores]))
    return extreme / (2 ** len(scores))

def family():
    data = read("recycling")
    rng = Random(123)
    tests = []
    for name in ["ping", "W3_balanced"]:
        group = {(int(x["rep"]), int(x["php_max_requests"])): x for x in data if x["workload"] == name}
        levels = [500, 2000, 10000]
        assert len(group) == 36
        operations = ["ping"] if name == "ping" else ["read", "write"]
        metrics = ["success_rps", "app_memory_mean_mib", "app_memory_peak_sampled_mib"]
        metrics.extend(op + "_success_p" + q + "_ms" for op in operations for q in ["95", "99"])
        for metric in metrics:
            def values(limit):
                return [float(group[i, limit][metric]) for i in range(1, 13)]
            baseline = values(500)
            for limit in levels[1:]:
                sample = values(limit)
                change = [x-y for x,y in zip(sample, baseline, strict=True)]
                draws = sorted(median(rng.choices(change, k=12)) for _ in range(10000))
                tests.append(dict(workload=name,metric=metric,n=len(change),limit=limit,
                                  baseline=median(baseline),median=median(sample),delta=median(change),
                                  lo=draws[249],hi=draws[9749],p=signed_rank(change)))
    assert len(tests) == 24
    previous = 0
    for i, row in enumerate(sorted(tests, key=lambda x:x["p"])):
        previous = max(previous,min(1.0,row["p"]*(len(tests)-i)))
        row["holm"] = previous
    return tests

if __name__ == "__main__":
    rows = family()
    write("S5-recycling",rows)
