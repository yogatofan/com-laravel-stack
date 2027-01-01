"""Extract run-level metrics from native k6 summaries and cgroup samples."""
import json
import statistics

OPS = ("ping", "read", "write")
THRESHOLDS = (100, 200, 500)


def metric(summary, key, field="count", default=0):
    return summary.get("metrics", {}).get(key, {}).get("values", {}).get(field, default)


def summarize_k6(summary):
    duration = summary["duration"]
    result = {"duration_s": duration, "dropped_iterations": metric(summary, "dropped_iterations")}
    scheduled = valid = started = completed = 0
    timely = dict.fromkeys(THRESHOLDS, 0)
    for op in OPS:
        n_started = metric(summary, op + "_started")
        n_completed = metric(summary, op + "_completed")
        n_success = metric(summary, op + "_successful")
        n_target = summary["targetRates"].get(op, 0) * duration if summary["mode"] == "open" else n_started
        n_dropped = metric(summary, f"dropped_iterations{{scenario:{op}}}")
        # k6 may schedule a boundary event at the end of a scenario. Keep all starts in the denominator.
        n_scheduled = max(n_target, n_started + n_dropped)
        result.update({
            op + "_target_scheduled": n_target,
            op + "_scheduled": n_scheduled,
            op + "_dropped": n_dropped,
            op + "_started": n_started,
            op + "_completed": n_completed,
            op + "_successful": n_success,
            op + "_success_rps": n_success / duration,
            op + "_failure_fraction": max(0, n_scheduled - n_success) / n_scheduled if n_scheduled else None,
        })
        for scope in ("all", "success"):
            for stat, label in (("avg", "mean"), ("med", "p50"), ("p(95)", "p95"), ("p(99)", "p99"), ("max", "max")):
                result[f"{op}_{scope}_{label}_ms"] = metric(summary, f"{op}_latency_{scope}_ms", stat, None)
        for ms in THRESHOLDS:
            n_timely = metric(summary, f"{op}_timely_{ms}")
            timely[ms] += n_timely
            result[f"{op}_timely_{ms}"] = n_timely
            result[f"{op}_goodput_{ms}_rps"] = n_timely / duration
            result[f"{op}_attainment_{ms}"] = n_timely / n_scheduled if n_scheduled else None
        scheduled += n_scheduled
        valid += n_success
        started += n_started
        completed += n_completed

    result.update({
        "scheduled": scheduled, "started": started, "completed": completed, "successful": valid,
        "offered_rps": scheduled / duration, "success_rps": valid / duration,
        "failure_fraction": max(0, scheduled - valid) / scheduled if scheduled else None,
        "unsent": max(0, scheduled - started),
        "incomplete": max(0, started - completed),
        "http_requests": metric(summary, "http_reqs"),
        "window_start_epoch_ms": metric(summary, "measurement_start_epoch_ms", "min", None),
    })
    if result["window_start_epoch_ms"] is None:
        result["window_start_epoch_ms"] = metric(summary, "measurement_start_epoch_ms", "value", None)
    for ms in THRESHOLDS:
        result[f"goodput_{ms}_rps"] = timely[ms] / duration
        result[f"attainment_{ms}"] = timely[ms] / scheduled if scheduled else None
    return result


def passes_slo(row, conf, threshold=None):
    ms = threshold or conf["slo_latency_ms"]
    active = [op for op in OPS if row.get(op + "_scheduled", 0)]
    return bool(active) and all(
        row.get(f"{op}_attainment_{ms}") is not None
        and row[f"{op}_attainment_{ms}"] >= conf["slo_timely_fraction"]
        and row.get(op + "_failure_fraction") is not None
        and row[op + "_failure_fraction"] <= conf["slo_failure_fraction"]
        for op in active
    )


def load_jsonl(path):
    rows = []
    for line in path.read_text().splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def cpu_steal_pct(first, last):
    a, b = first.get("host_cpu", {}), last.get("host_cpu", {})
    if not a or not b:
        return None
    total = b["total_ticks"] - a["total_ticks"]
    steal = b["steal_ticks"] - a["steal_ticks"]
    return 100 * steal / total if total > 0 and 0 <= steal <= total else None


def resource_summary(samples, start_ms, end_ms, idle_start_ms, idle_end_ms, successful):
    """Use nearest bracketing samples, recording the actual counter interval."""
    result = {}
    if start_ms is None or end_ms is None:
        return result
    before = [sample for sample in samples if sample["epoch_ms"] <= start_ms]
    after = [sample for sample in samples if sample["epoch_ms"] >= end_ms]
    result["server_cpu_steal_pct"] = cpu_steal_pct(before[-1], after[0]) if before and after else None
    for service in ("app", "db"):
        valid = [sample for sample in samples if sample.get(service, {}).get("usage_usec") is not None]
        before = [sample for sample in valid if sample["epoch_ms"] <= start_ms]
        after = [sample for sample in valid if sample["epoch_ms"] >= end_ms]
        measured = [sample for sample in valid if start_ms <= sample["epoch_ms"] <= end_ms]
        idle = [sample[service].get("memory_bytes") for sample in valid
                if idle_start_ms <= sample["epoch_ms"] <= idle_end_ms]
        memory = [sample[service].get("memory_bytes") for sample in measured]
        memory = [n / 1048576 for n in memory if n is not None]
        idle = [n / 1048576 for n in idle if n is not None]
        result[f"{service}_memory_idle_mib"] = statistics.median(idle) if idle else None
        result[f"{service}_memory_mean_mib"] = statistics.mean(memory) if memory else None
        result[f"{service}_memory_peak_sampled_mib"] = max(memory) if memory else None
        result[f"{service}_resource_samples"] = len(measured)
        if not before or not after:
            result[f"{service}_resource_complete"] = False
            continue
        first, last = before[-1], after[0]
        a, b = first[service], last[service]
        interval_s = (last["epoch_ms"] - first["epoch_ms"]) / 1000
        usage_us = b["usage_usec"] - a["usage_usec"]
        if interval_s <= 0 or usage_us < 0:
            result[f"{service}_resource_complete"] = False
            continue
        result[f"{service}_resource_complete"] = True
        result[f"{service}_cpu_sample_interval_s"] = interval_s
        result[f"{service}_cpu_time_ms"] = usage_us / 1000
        result[f"{service}_cpu_mean_cores"] = usage_us / 1e6 / interval_s
        result[f"{service}_cpu_ms_per_success"] = usage_us / 1000 / successful if successful else None
        result[f"{service}_throttled_ms"] = (b.get("throttled_usec", 0) - a.get("throttled_usec", 0)) / 1000
        result[f"{service}_oom_kill_delta"] = b.get("memory_events", {}).get("oom_kill", 0) - a.get("memory_events", {}).get("oom_kill", 0)
    if result.get("app_cpu_time_ms") is not None and result.get("db_cpu_time_ms") is not None and successful:
        result["total_cpu_ms_per_success"] = (result["app_cpu_time_ms"] + result["db_cpu_time_ms"]) / successful
    return result
