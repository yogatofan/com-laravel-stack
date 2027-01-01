"""Run from the repository root on a disposable generator. See FOLLOWUPS.md."""
import fcntl
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd() / "scripts"))
from bench import cell, checked_manifest, control, quiesce, run_one, write_json


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Enable protocol assertions')
    if sys.argv[1:] != ['--execute']:
        print('No load started. Review FOLLOWUPS.md and supply --execute on a prepared campaign only.')
        raise SystemExit(0)
    study = Path("results/cloud-study-001")
    preflight = study.parent / "cloud-study-001-preflight"
    configuration = dict(checked_manifest(study)["config"])
    configuration.update(php_workers=8, pilot_seconds=30, pilot_warmup_seconds=10)
    checks = []
    with (study.parent / ".campaign.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with quiesce(configuration, preflight):
            control(configuration, "start-db")
            for rate in (800, 3200):
                for stack, workload in (("rust", "ping"), ("go", "W3_balanced"), ("rust", "W3_balanced")):
                    label = f"preflight_{workload}_{rate}_{stack}"
                    mixed = workload != "ping"
                    run = cell(label, "A-preflight", workload, rate=rate, read=rate//2 if mixed else 0,
                               write=rate//2 if mixed else 0, cpus=configuration["app_cpus"], workers=8)
                    run.update(stack=stack, run_id=label, rep=1, position=1, block=label)
                    row = run_one(configuration, preflight, run)
                    target = rate * configuration["pilot_seconds"]
                    check = {key: row[key] for key in ("run_id", "stack", "workload", "rate", "started",
                            "successful", "dropped_iterations", "client_peak_cpu_pct", "client_peak_rss_mib",
                            "client_cpu_pressure", "client_memory_pressure", "slo_pass")}
                    check["target_iterations"] = target
                    check["passed"] = (
                        row["client_peak_cpu_pct"] is not None and row["client_peak_rss_mib"] is not None
                        and not row["client_cpu_pressure"] and not row["client_memory_pressure"]
                        and row["started"] >= target * 0.99 and row["dropped_iterations"] <= target * 0.001
                    )
                    checks.append(check)
                    print(json.dumps(check), flush=True)
                    write_json(study / "bc-preflight.json", {"checks": checks, "passed": len(checks) == 6 and all(x["passed"] for x in checks)})
    if not all(x["passed"] for x in checks):
        raise SystemExit("k6 preflight gate failed. See bc-preflight.json.")
