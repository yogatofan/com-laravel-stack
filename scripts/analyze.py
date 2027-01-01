#!/usr/bin/env python3
"""Generate run-level, grouped, SLO capacity and paired-effect CSV reports."""
import argparse
import csv
import itertools
import json
import math
from pathlib import Path
import random
import statistics

from metrics import THRESHOLDS, passes_slo

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return json.loads(path.read_text())


def csv_write(path, rows):
    if not rows:
        path.write_text("")
        return
    keys = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=keys)
        writer.writeheader()
        writer.writerows(rows)


def quantile(values, proportion):
    values = sorted(values)
    index = (len(values) - 1) * proportion
    lower = int(index)
    return values[lower] + (values[min(lower + 1, len(values) - 1)] - values[lower]) * (index - lower)


def bootstrap_median(values, seed=20261223, draws=5000):
    if len(values) < 2:
        return (None, None)
    rng = random.Random(seed)
    estimates = [statistics.median(rng.choices(values, k=len(values))) for _ in range(draws)]
    return quantile(estimates, .025), quantile(estimates, .975)


def collect(session):
    rows, invalid = [], []
    for run_dir in sorted(session.glob("runs/*/*")):
        attempts = sorted(run_dir.glob("attempt-*/status.json"))
        first_complete = None
        for status_path in attempts:
            status = read(status_path)
            if status["state"] == "complete" and first_complete is None:
                first_complete = status_path.parent
            elif status["state"] != "complete":
                invalid.append({**read(status_path.parent / "run.json"), **status})
        if first_complete is not None:
            row = read(first_complete / "metrics.json")
            row["attempt"] = first_complete.name
            before = first_complete / "pg-before.json"
            after = first_complete / "pg-after.json"
            if before.exists() and after.exists():
                old = {str(q["queryid"]): q for q in read(before).get("queries", [])}
                for action, pattern in (("read", "select id, name, email"), ("write", "insert into users")):
                    calls, elapsed = 0, 0.0
                    for q in read(after).get("queries", []):
                        if pattern in " ".join(q["query"].lower().split()):
                            previous = old.get(str(q["queryid"]), {})
                            calls += q["calls"] - previous.get("calls", 0)
                            elapsed += q["total_exec_time"] - previous.get("total_exec_time", 0)
                    row[f"pg_{action}_calls"] = calls
                    row[f"pg_{action}_mean_exec_ms"] = elapsed / calls if calls > 0 else None
            rows.append(row)
    return rows, invalid


METRICS = ["success_rps", "failure_fraction", "goodput_200_rps", "attainment_200",
           "read_success_p95_ms", "read_success_p99_ms", "write_success_p95_ms", "write_success_p99_ms",
           "ping_success_p95_ms", "ping_success_p99_ms", "app_cpu_ms_per_success",
           "total_cpu_ms_per_success", "app_memory_mean_mib", "app_memory_peak_sampled_mib",
           "db_cpu_mean_cores", "pg_read_mean_exec_ms", "pg_write_mean_exec_ms"]


def group_rows(rows, *fields):
    groups = {}
    for row in rows:
        key = tuple(row[field] for field in fields)
        groups.setdefault(key, []).append(row)
    return groups


def descriptive(rows):
    result = []
    for (stage, cell, stack), group in sorted(group_rows(rows, "stage", "cell", "stack").items()):
        for name in METRICS:
            values = [float(r[name]) for r in group if r.get(name) is not None and math.isfinite(float(r[name]))]
            if not values:
                continue
            low, high = bootstrap_median(values)
            result.append({
                "stage": stage, "cell": cell, "stack": stack, "metric": name, "n": len(values),
                "flagged_runs": sum(bool(r.get("client_review_required")) for r in group),
                "mean": statistics.mean(values), "median": statistics.median(values),
                "sd": statistics.stdev(values) if len(values) > 1 else None,
                "q1": quantile(values, .25), "q3": quantile(values, .75),
                "median_ci95_low": low, "median_ci95_high": high,
            })
    return result


def capacity(rows, conf):
    result = []
    expected = conf["repetitions"]
    for (stage, workload, stack, cpus), group in sorted(group_rows(
            [r for r in rows if r["stage"] in ("A-grid", "C", "Dcpu")],
            "stage", "workload", "stack", "cpus").items()):
        by_rate = group_rows(group, "rate")
        for threshold in THRESHOLDS:
            last_passing = None
            first_failed = None
            expected_rates = conf.get("main_rates", conf["pilot_rates"]) if stage != "A-grid" else conf["pilot_rates"]
            incomplete = set(rate[0] for rate in by_rate) != set(expected_rates)
            flagged = False
            for (rate,), tests in sorted(by_rate.items()):
                if len(tests) != expected:
                    incomplete = True
                n_pass = sum(passes_slo(row, conf, threshold) for row in tests)
                n_flagged = sum(bool(row.get("client_review_required")) for row in tests)
                flagged |= n_flagged > 0
                passed = len(tests) == expected and n_pass / expected >= conf["slo_run_pass_fraction"]
                result.append({"type": "rate", "stage": stage, "workload": workload, "stack": stack,
                               "cpus": cpus, "threshold_ms": threshold, "rate": rate, "n": len(tests),
                               "passed_runs": n_pass, "flagged_runs": n_flagged, "passed": passed})
                if not passed and first_failed is None:
                    first_failed = rate
                if passed and first_failed is None:
                    last_passing = rate
            bound = "bracketed" if last_passing is not None and first_failed is not None else (
                "right_censored" if last_passing is not None else "below_minimum")
            result.append({"type": "capacity", "stage": stage, "workload": workload, "stack": stack, "cpus": cpus,
                           "threshold_ms": threshold, "capacity_lower_rps": last_passing, "first_failed_rps": first_failed,
                           "bound": bound, "provisional": incomplete or flagged})
    return result


def paired_effects(rows):
    results = []
    for (stage, cell), group in sorted(group_rows(rows, "stage", "cell").items()):
        by_stack = {stack: {row["rep"]: row for row in group if row["stack"] == stack}
                    for stack in sorted({row["stack"] for row in group})}
        for a, b in itertools.combinations(by_stack, 2):
            reps = sorted(set(by_stack[a]) & set(by_stack[b]))
            for metric in METRICS:
                pairs = [(by_stack[a][rep], by_stack[b][rep]) for rep in reps]
                differences = [x[metric] - y[metric] for x, y in pairs
                               if x.get(metric) is not None and y.get(metric) is not None]
                ratios = [x[metric] / y[metric] for x, y in pairs
                          if x.get(metric) is not None and y.get(metric) is not None and y[metric] > 0]
                if not differences:
                    continue
                low, high = bootstrap_median(differences)
                results.append({"stage": stage, "cell": cell, "stack_a": a, "stack_b": b, "metric": metric,
                                "n_paired": len(differences), "median_a_minus_b": statistics.median(differences),
                                "ci95_low": low, "ci95_high": high, "median_a_over_b": statistics.median(ratios) if ratios else None,
                                "flagged_pairs": sum(bool(x.get("client_review_required") or y.get("client_review_required")) for x, y in pairs)})
    return results


def workload_effects(rows):
    """Compare read metrics with the read-only control within repetition rounds."""
    results = []
    for stage in ("C", "D"):
        selected = [row for row in rows if row["stage"] == stage and row["read_rps"] > 0]
        group_fields = ("stack", "rate") if stage == "C" else ("stack", "read_rps")
        for (stack, load), group in sorted(group_rows(selected, *group_fields).items()):
            baseline = {row["rep"]: row for row in group if row["write_rps"] == 0}
            variants = group_rows([row for row in group if row["write_rps"] > 0], "cell")
            for (condition,), members in sorted(variants.items()):
                by_rep = {row["rep"]: row for row in members}
                pairs = [(by_rep[rep], baseline[rep]) for rep in sorted(set(by_rep) & set(baseline))]
                for name in ("read_success_p95_ms", "read_success_p99_ms", "read_attainment_200", "read_goodput_200_rps"):
                    differences = [a[name] - b[name] for a, b in pairs if a.get(name) is not None and b.get(name) is not None]
                    if differences:
                        low, high = bootstrap_median(differences)
                        results.append({"stage": stage, "stack": stack, "fixed_load": load, "condition": condition,
                                        "metric": name, "n_paired_rounds": len(differences),
                                        "median_change_from_read_only": statistics.median(differences),
                                        "ci95_low": low, "ci95_high": high,
                                        "flagged_pairs": sum(bool(a.get("client_review_required") or b.get("client_review_required")) for a, b in pairs)})
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session", default="study-001")
    args = parser.parse_args()
    session = ROOT / "results" / args.session
    conf_path = session / "frozen.json"
    if not conf_path.exists():
        conf_path = session / "prepared.json"
    conf = read(conf_path)["config"]
    rows, invalid = collect(session)
    out = session / "analysis"
    out.mkdir(exist_ok=True)
    csv_write(out / "runs.csv", rows)
    csv_write(out / "invalid-attempts.csv", invalid)
    csv_write(out / "descriptive.csv", descriptive(rows))
    csv_write(out / "capacity.csv", capacity(rows, conf))
    csv_write(out / "paired-effects.csv", paired_effects(rows))
    csv_write(out / "workload-effects.csv", workload_effects(rows))
    csv_write(out / "build-times.csv", [read(path) for path in sorted((session / "build-times").glob("*.json"))])
    print(f"{len(rows)} complete runs, {len(invalid)} incomplete/invalid attempts; reports: {out}")


if __name__ == "__main__":
    main()
