#!/usr/bin/env python3
"""Orchestrator executed on a separate load generator. Only the named Compose project is managed."""
import argparse
import atexit
import contextlib
import datetime as dt
import fcntl
import hashlib
import io
import itertools
import json
import math
import os
from pathlib import Path
import random
import re
import shlex
import shutil
import statistics
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request

from metrics import cpu_steal_pct, load_jsonl, passes_slo, resource_summary, summarize_k6
from monitor import host_cpu_counters

ROOT = Path(__file__).resolve().parents[1]
STACKS = ("php", "go", "rust")
MIXES = {"W1_read": (100, 0), "W2_read_heavy": (80, 20),
         "W3_balanced": (50, 50), "W4_write": (0, 100)}
SSH_DIR = None
SSH_TARGETS = {}
SOURCE_DIRS = ("apps", "db", "k6", "scripts")


def utc():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n")
    temp.replace(path)


def read_json(path):
    return json.loads(path.read_text())


def source_files():
    yield ROOT / "compose.yaml"
    for part in SOURCE_DIRS:
        for path in sorted((ROOT / part).rglob("*")):
            if path.is_file() and not any(item in ("__pycache__", "target", "vendor", "node_modules", ".git") for item in path.parts):
                yield path


def binary_hash(name):
    path = shutil.which(name)
    if not path:
        raise RuntimeError(f"Missing required executable: {name}")
    with open(path, "rb") as binary:
        return hashlib.file_digest(binary, "sha256").hexdigest()


def source_hash():
    digest = hashlib.sha256()
    for path in source_files():
        digest.update(str(path.relative_to(ROOT)).encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
    return digest.hexdigest()


def close_ssh():
    if SSH_DIR is None:
        return
    for target, socket in SSH_TARGETS.items():
        subprocess.run(["ssh", "-S", socket, "-O", "exit", target], capture_output=True, check=False)
    shutil.rmtree(SSH_DIR, ignore_errors=True)


def remote_base(conf):
    global SSH_DIR
    if SSH_DIR is None:
        SSH_DIR = tempfile.mkdtemp(prefix="lwb-ssh-", dir="/tmp")
        atexit.register(close_ssh)
    target = conf["ssh_target"]
    key = hashlib.sha256(target.encode()).hexdigest()[:12]
    socket = str(Path(SSH_DIR) / key)
    SSH_TARGETS[target] = socket
    return ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
            "-o", "ControlMaster=auto", "-o", "ControlPersist=120s", "-o", f"ControlPath={socket}", target]


def ssh(conf, command, *, capture=True, check=True, **kw):
    return subprocess.run(remote_base(conf) + [command], check=check, text=True,
                          capture_output=capture, **kw)


def env_for(conf, workers=None, cpus=None):
    count = int(cpus or conf["app_cpus"])
    cores = conf["app_cpuset"].split(",")[:count]
    return {
        "BENCH_URL": conf["base_url"], "BENCH_PORT": str(conf["port"]), "BIND_IP": conf["bind_ip"],
        "APP_CPUS": str(count), "APP_CPUSET": ",".join(cores), "APP_MEMORY": conf["app_memory"],
        "DB_CPUS": str(conf["db_cpus"]), "DB_CPUSET": conf["db_cpuset"], "DB_MEMORY": conf["db_memory"],
        "DB_CONNECTIONS": str(conf["db_connections"]), "PHP_WORKERS": str(workers or conf["php_workers"]),
        "PHP_MAX_REQUESTS": str(conf["php_max_requests"]),
    }


def control_command(conf, *args, workers=None, cpus=None):
    variables = [f"{k}={v}" for k, v in env_for(conf, workers, cpus).items()]
    return "cd " + shlex.quote(conf["remote_dir"]) + " && " + shlex.join(["env", *variables, "bash", "scripts/server.sh", *map(str, args)])


def control(conf, *args, workers=None, cpus=None, capture=True, check=True):
    return ssh(conf, control_command(conf, *args, workers=workers, cpus=cpus), capture=capture, check=check)


def resolve_topology(conf):
    conf = dict(conf)
    topology = ssh(conf, "lscpu -p=CPU,CORE,SOCKET").stdout
    representatives = {}
    for line in topology.splitlines():
        if not line or line.startswith("#"):
            continue
        cpu, core, socket = [int(x) for x in line.split(",")[:3]]
        representatives.setdefault((socket, core), []).append(cpu)
    core_by_cpu = {cpu: core for core, values in representatives.items() for cpu in values}
    needed = conf["app_cpus"] + conf["db_cpus"]
    mode = conf.get("cpu_topology", "physical_core")
    if mode == "physical_core":
        chosen = [min(cpus) for _, cpus in sorted(representatives.items())]
    elif mode == "guest_vcpu":
        # Keep guest-reported SMT siblings together when allocating CPU sets.
        # Guest topology cannot establish the physical placement on a cloud host.
        chosen = [cpu for _, cpus in sorted(representatives.items()) for cpu in sorted(cpus)]
    else:
        raise ValueError(f"Unknown CPU topology mode: {mode}")
    if len(chosen) < needed:
        raise RuntimeError(f"Need {needed} CPUs in {mode} mode, found {len(chosen)}. Adjust CPU counts.")
    if not conf["app_cpuset"]:
        conf["app_cpuset"] = ",".join(map(str, chosen[:conf["app_cpus"]]))
    if not conf["db_cpuset"]:
        conf["db_cpuset"] = ",".join(map(str, chosen[conf["app_cpus"]:needed]))
    app = list(map(int, conf["app_cpuset"].split(",")))
    db = list(map(int, conf["db_cpuset"].split(",")))
    if len(app) != conf["app_cpus"] or len(db) != conf["db_cpus"]:
        raise ValueError("CPU sets must list exactly app_cpus and db_cpus logical CPUs")
    if len(set(app + db)) != needed or not set(app + db) <= core_by_cpu.keys():
        raise ValueError("Application and database CPU sets must use distinct available logical CPUs")
    app_cores = {core_by_cpu[n] for n in app}
    db_cores = {core_by_cpu[n] for n in db}
    if mode == "physical_core" and (len(app_cores) != len(app) or len(db_cores) != len(db)):
        raise ValueError("Each assigned CPU must use a distinct physical core")
    if app_cores & db_cores:
        raise ValueError("Application and database must not share a reported core")
    return conf, topology


def deploy(conf):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for path in source_files():
            archive.add(path, arcname=str(path.relative_to(ROOT)))
    directory = shlex.quote(conf["remote_dir"])
    # Extract into a staging directory and replace only benchmark-owned project entries.
    # Keep earlier source in a backup so a changed file list cannot leave stale runtime code.
    entries = " ".join(shlex.quote(part) for part in ("compose.yaml", *SOURCE_DIRS))
    command = (
        f"set -eu; mkdir -p {directory}; cd {directory}; "
        "staging=$(mktemp -d .deploy.XXXXXX); backup=$(mktemp -d .previous.XXXXXX); "
        "tar -xzf - -C \"$staging\"; "
        f"for entry in {entries}; do "
        "if [ -e \"$entry\" ]; then mv \"$entry\" \"$backup/\"; fi; "
        "mv \"$staging/$entry\" .; done; rmdir \"$staging\""
    )
    subprocess.run(remote_base(conf) + [command], input=buffer.getvalue(), check=True)


def prepare(conf, session):
    fingerprint = source_hash()
    if (session / "prepared.json").exists():
        raise RuntimeError("Session already prepared. Use a new session for a rebuild.")
    conf, topology = resolve_topology(conf)
    session.mkdir(parents=True, exist_ok=True)
    deploy(conf)
    control(conf, "config")
    audit = control(conf, "audit").stdout
    (session / "server-audit.txt").write_text(audit)
    (session / "cpu-topology.csv").write_text(topology)
    client = subprocess.check_output(["k6", "version"], text=True)
    client_audit = client + "\n" + subprocess.check_output(["uname", "-a"], text=True)
    if sys.platform.startswith("linux"):
        for command in (["lscpu"], ["free", "-h"], ["df", "-h", str(ROOT)]):
            client_audit += "\n" + subprocess.check_output(command, text=True)
    (session / "client-audit.txt").write_text(client_audit)
    print(f"CPU sets app={conf['app_cpuset']} DB={conf['db_cpuset']}", flush=True)
    with (session / "build.log").open("w") as log:
        subprocess.run(remote_base(conf) + [control_command(conf, "build")], stdout=log,
                       stderr=subprocess.STDOUT, check=True)
    images = control(conf, "images").stdout
    if source_hash() != fingerprint:
        raise RuntimeError("Repository changed during preparation. Deploy and build again.")
    write_json(session / "prepared.json", {
        "config": conf, "source_hash": fingerprint, "images": images, "prepared_at": utc(),
        "k6_version": client.strip(), "k6_sha256": binary_hash("k6"),
    })
    print("Prepared. Run the pilot next.", flush=True)


def checked_manifest(session, frozen=False, remote=True):
    path = session / ("frozen.json" if frozen else "prepared.json")
    data = read_json(path)
    if data["source_hash"] != source_hash():
        raise RuntimeError("Source changed after preparation. Prepare a new session to preserve the artifact.")
    if remote and data["images"] != control(data["config"], "images").stdout:
        raise RuntimeError("Container image identity changed since preparation.")
    if remote and (data["k6_version"] != subprocess.check_output(["k6", "version"], text=True).strip() or data["k6_sha256"] != binary_hash("k6")):
        raise RuntimeError("k6 version changed since preparation. Prepare a new session.")
    return data


def cell(id_, stage, workload, *, mode="open", rate=0, read=0, write=0, closed_op="", cpus=2, workers=8, stack=None):
    return {"cell": id_, "stage": stage, "workload": workload, "mode": mode, "rate": rate,
            "read_rps": read, "write_rps": write, "ping_rps": rate if workload == "ping" and mode == "open" else 0, "closed_op": closed_op, "cpus": cpus,
            "workers": workers, "stack_only": stack}


def cells_for(stage, conf, choice_rates=None):
    rates = choice_rates or conf.get("main_rates", conf["pilot_rates"])
    cpu = conf["app_cpus"]
    workers = conf["php_workers"]
    if stage == "B":
        return [cell("B_" + op, stage, op, mode="closed", closed_op=op, cpus=cpu, workers=workers)
                for op in ("ping", "read", "write")]
    if stage in ("A-grid", "C", "Dcpu"):
        if stage == "A-grid":
            rates = conf["pilot_rates"]
        selected = {"W2_read_heavy": MIXES["W2_read_heavy"]} if stage == "Dcpu" else MIXES
        if stage == "Dcpu":
            cpu = 1
        return [cell(f"{stage}_{mix}_{rate}", stage, mix, rate=rate,
                     read=rate * share[0] // 100, write=rate * share[1] // 100, cpus=cpu, workers=workers)
                for mix, share in selected.items() for rate in rates]
    if stage == "A-calibrate":
        return [cell(f"A_calibrate_ping_{rate}", stage, "ping", rate=rate, cpus=cpu, workers=workers, stack="rust")
                for rate in conf["pilot_rates"]]
    if stage == "A-tune":
        return [cell(f"A_tune_w{w}_{rate}", stage, "W2_read_heavy", rate=rate,
                     read=rate * 80 // 100, write=rate * 20 // 100, cpus=cpu, workers=w, stack="php")
                for w in conf["php_worker_candidates"] for rate in conf["pilot_tuning_rates"]]
    if stage == "D":
        read = conf["interference_read_rps"]
        return [cell(f"D_r{read}_w{write}", stage, "fixed_read", rate=read + write, read=read,
                     write=write, cpus=cpu, workers=workers)
                for write in conf["interference_write_rps"]]
    raise ValueError(stage)


def matrix(stage, conf):
    cells = cells_for(stage, conf)
    repetitions = conf["repetitions"]
    seed = conf["random_seed"]
    orders = {}
    for c in cells:
        permutations = list(itertools.permutations(STACKS))
        rng = random.Random(f"{seed}:{c['cell']}")
        order = []
        for _ in range(math.ceil(repetitions / 6)):
            rng.shuffle(permutations)
            order.extend(permutations)
        orders[c["cell"]] = order
    result = []
    for rep in range(1, repetitions + 1):
        group = cells.copy()
        random.Random(f"{seed}:{stage}:{rep}").shuffle(group)
        for c in group:
            stacks = [c["stack_only"]] if c["stack_only"] else orders[c["cell"]][rep - 1]
            for position, stack in enumerate(stacks, 1):
                result.append({**c, "stack": stack, "rep": rep, "position": position,
                               "block": f"{c['cell']}_rep{rep:02d}",
                               "run_id": f"{c['cell']}_rep{rep:02d}_{stack}"})
    return result


def health(conf):
    url = conf["base_url"] + "/api/ping"
    for _ in range(50):
        try:
            with urllib.request.urlopen(url, timeout=2) as response:
                if response.status == 200 and json.load(response).get("status") == "ok":
                    return
        except (OSError, ValueError, urllib.error.URLError):
            pass
        time.sleep(1)
    raise RuntimeError(f"Application did not become ready at {url}")


def http_json(conf, path, body=None):
    request = urllib.request.Request(conf["base_url"] + path,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json", "Accept": "application/json", "Accept-Encoding": "identity"})
    with urllib.request.urlopen(request, timeout=10) as response:
        return response.status, json.load(response)


def contract(conf, session):
    result = {}
    expected = None
    control(conf, "start-db")
    for stack in STACKS:
        try:
            control(conf, "reset", conf["baseline_rows"])
            control(conf, "start", stack)
            health(conf)
            status, users = http_json(conf, "/api/users")
            if status != 200 or len(users) != 20 or [u["id"] for u in users] != list(range(conf["baseline_rows"], conf["baseline_rows"] - 20, -1)):
                raise RuntimeError(f"{stack}: read contract failed")
            if any(set(user) != {"id", "name", "email", "created_at"} for user in users):
                raise RuntimeError(f"{stack}: unexpected read schema")
            if expected is None:
                expected = users
            elif users != expected:
                raise RuntimeError(f"{stack}: read data differs from reference")
            status, new = http_json(conf, "/api/users", {"name": "Contract", "email": "contract-check@benchmark.test"})
            if status != 201 or new != {"id": conf["baseline_rows"] + 1}:
                raise RuntimeError(f"{stack}: insert contract failed: {status}, {new}")
            if control(conf, "verify-contract").stdout.strip() != "1":
                raise RuntimeError(f"{stack}: insert was not committed")
            _, after = http_json(conf, "/api/users")
            if after[0]["id"] != new["id"]:
                raise RuntimeError(f"{stack}: new record not visible")
            result[stack] = {"passed": True, "read_count": 20, "insert_id": new["id"]}
        finally:
            control(conf, "stop-apps", check=False)
    write_json(session / "contract.json", result)
    print("Contract passed for all three framework applications.", flush=True)


def clock_offset(conf):
    observations = []
    for _ in range(3):
        start = time.time_ns() / 1e6
        remote = float(control(conf, "clock").stdout.strip()) / 1e6
        end = time.time_ns() / 1e6
        observations.append((end - start, remote - (start + end) / 2))
    rtt, offset = min(observations)
    return {"rtt_ms": rtt, "server_minus_client_ms": offset}


def run_k6(conf, run, path, phase, duration):
    summary = path / (phase + "-k6.json")
    run_key = hashlib.sha256(run["run_id"].encode()).hexdigest()[:20]
    env = {
        **os.environ, "BASE_URL": conf["base_url"], "MODE": run["mode"],
        "DURATION_SECONDS": str(duration), "TIMEOUT_SECONDS": str(conf["timeout_seconds"]),
        "MAX_VUS_TOTAL": str(conf["max_vus_total"]), "VU_BUDGET_SECONDS": str(conf["vu_budget_seconds"]),
        "MIN_VUS_PER_ENDPOINT": str(conf["min_vus_per_endpoint"]),
        "READ_RPS": str(run["read_rps"]), "WRITE_RPS": str(run["write_rps"]), "PING_RPS": str(run.get("ping_rps", 0)),
        "CLOSED_OP": run["closed_op"], "CLOSED_VUS": str(conf["baseline_vus"]),
        "PHASE": phase, "RUN_KEY": run_key, "SUMMARY_PATH": str(summary.resolve()),
    }
    command = ["k6", "run", "--quiet", "--no-color", str(ROOT / "k6/benchmark.js")]
    client_samples = []
    previous_process = None
    with (path / (phase + "-k6.log")).open("w") as log:
        process = subprocess.Popen(command, env=env, stdout=log, stderr=subprocess.STDOUT)
        try:
            while process.poll() is None:
                try:
                    usage = subprocess.check_output(["ps", "-p", str(process.pid), "-o", "%cpu=,rss="], text=True).split()
                    if len(usage) == 2:
                        sample = {"epoch_ms": time.time_ns()/1e6, "cpu_pct": float(usage[0]),
                                  "rss_mib": int(usage[1])/1024, "host_load1": os.getloadavg()[0]}
                        if sys.platform.startswith("linux"):
                            fields = Path(f"/proc/{process.pid}/stat").read_text().rsplit(")", 1)[1].split()
                            process_ticks = int(fields[11]) + int(fields[12])
                            now = time.monotonic()
                            if previous_process:
                                delta_ticks = process_ticks - previous_process[0]
                                delta_seconds = now - previous_process[1]
                                sample["cpu_pct"] = 100 * delta_ticks / os.sysconf("SC_CLK_TCK") / delta_seconds
                            previous_process = (process_ticks, now)
                            sample["host_cpu"] = host_cpu_counters()
                        client_samples.append(sample)
                except (subprocess.CalledProcessError, ValueError, FileNotFoundError):
                    pass
                try:
                    process.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    pass
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait()
    write_json(path / (phase + "-client.json"), client_samples)
    if process.returncode or not summary.exists():
        raise RuntimeError(f"k6 failed ({process.returncode}), see {path / (phase + '-k6.log')}")
    return read_json(summary), client_samples


def completed(session, run):
    directory = session / "runs" / run["stage"] / run["run_id"]
    for path in directory.glob("attempt-*/status.json"):
        if read_json(path).get("state") == "complete":
            return True
    return False


def attempt_dir(session, run):
    parent = session / "runs" / run["stage"] / run["run_id"]
    parent.mkdir(parents=True, exist_ok=True)
    return parent / f"attempt-{len(list(parent.glob('attempt-*'))) + 1:03d}"


def run_one(conf, session, run):
    path = attempt_dir(session, run)
    path.mkdir()
    pilot = run["stage"].startswith("A-")
    warm_seconds = conf["pilot_warmup_seconds"] if pilot else conf["warmup_seconds"]
    measurement_seconds = conf["pilot_seconds"] if pilot else conf["measurement_seconds"]
    idle_seconds = 2 if pilot else conf["idle_seconds"]
    cooldown = 2 if pilot else conf["cooldown_seconds"]
    seed_rows = conf["baseline_rows"] if run["stage"] == "B" else conf["main_rows"]
    write_json(path / "run.json", {**run, "rows": seed_rows, "created_at": utc(),
                                  "warmup_seconds": warm_seconds, "measurement_seconds": measurement_seconds})
    write_json(path / "status.json", {"state": "running", "at": utc()})
    options = {"workers": run["workers"], "cpus": run["cpus"]}
    monitor = None
    try:
        control(conf, "reset", seed_rows, **options)
        control(conf, "start", run["stack"], **options)
        health(conf)
        limits = json.loads(control(conf, "limits", run["stack"], **options).stdout)
        write_json(path / "limits.json", limits)
        expected = env_for(conf, **options)
        for role, prefix in (("app", "APP"), ("db", "DB")):
            if limits[role]["CpusetCpus"] != expected[prefix + "_CPUSET"] or limits[role]["NanoCpus"] != int(expected[prefix + "_CPUS"]) * 1000000000:
                raise RuntimeError(f"Container {role} CPU limit does not match the plan: {limits[role]}")
            memory = re.fullmatch(r"(\d+)([kmg]?)", expected[prefix + "_MEMORY"].lower())
            if not memory:
                raise ValueError("Use integer Docker memory units, e.g. 4g or 512m")
            memory_bytes = int(memory.group(1)) * {"": 1, "k": 1024, "m": 1024**2, "g": 1024**3}[memory.group(2)]
            if limits[role]["Memory"] != memory_bytes or limits[role]["MemorySwap"] != memory_bytes:
                raise RuntimeError(f"Container {role} memory/swap limit does not match plan")
        clock = clock_offset(conf)
        write_json(path / "clock.json", clock)
        with (path / "resources.jsonl").open("w") as raw, (path / "monitor.log").open("w") as monitor_log:
            max_monitor_seconds = warm_seconds + measurement_seconds + idle_seconds + cooldown + 90
            monitor = subprocess.Popen(remote_base(conf) + [
                control_command(conf, "monitor", run["stack"], max_monitor_seconds, **options)],
                stdout=raw, stderr=monitor_log)
            idle_start = time.time_ns() / 1e6 + clock["server_minus_client_ms"]
            time.sleep(idle_seconds)
            if monitor.poll() is not None:
                raise RuntimeError("Resource monitor failed to start")
            idle_end = time.time_ns() / 1e6 + clock["server_minus_client_ms"]
            run_k6(conf, run, path, "warmup", warm_seconds)
            write_json(path / "pg-before.json", json.loads(control(conf, "pgstats", **options).stdout))
            summary, client_samples = run_k6(conf, run, path, "measure", measurement_seconds)
            client_finished_ms = time.time_ns() / 1e6
            measured = summarize_k6(summary)
            write_json(path / "pg-after.json", json.loads(control(conf, "pgstats", **options).stdout))
            time.sleep(max(2, cooldown))
        if monitor:
            monitor.terminate()
            monitor.wait(timeout=5)
            monitor = None
        samples = load_jsonl(path / "resources.jsonl")
        if not samples:
            raise RuntimeError("Resource monitor yielded zero samples")
        start = measured["window_start_epoch_ms"]
        if start is not None:
            start += clock["server_minus_client_ms"]
        # Include the request-drain window in CPU cost because k6 counts completed measurement-cohort requests.
        end = min(start + (measurement_seconds + conf["timeout_seconds"] + 1) * 1000,
                  client_finished_ms + clock["server_minus_client_ms"]) if start is not None else None
        resource = resource_summary(samples, start, end, idle_start, idle_end, measured["successful"])
        allocated = sum(s.get("preAllocatedVUs", s.get("vus", 0)) for s in summary["scenarios"].values())
        cpu_capacity = (os.cpu_count() or 8) * 100
        cpu_samples = [x["cpu_pct"] for x in client_samples]
        rss_samples = [x["rss_mib"] for x in client_samples]
        cpu_high = any(x >= cpu_capacity * .85 for x in cpu_samples)
        row = {**run, **measured, **resource, "seed_rows": seed_rows, "allocated_vus": allocated,
               "client_peak_cpu_pct": max(cpu_samples) if cpu_samples else None,
               "client_peak_rss_mib": max(rss_samples) if rss_samples else None,
               "client_cpu_steal_pct": cpu_steal_pct(client_samples[0], client_samples[-1]) if len(client_samples) > 1 else None,
               "client_cpu_pressure": cpu_high, "clock_rtt_ms": clock["rtt_ms"],
               "final_rows": int(control(conf, "row-count", **options).stdout.strip())}
        row["slo_pass"] = passes_slo(row, conf)
        memory_high = bool(rss_samples and max(rss_samples) >= conf.get("client_rss_warn_mib", 6144))
        row["client_memory_pressure"] = memory_high
        row["client_review_required"] = bool(cpu_high or memory_high or row["dropped_iterations"])
        if row["client_review_required"]:
            print(f"  Client capacity warning: {run['run_id']}", flush=True)
        write_json(path / "metrics.json", row)
        if run["stage"] == "A-smoke" and (
            row["successful"] != row["started"] or row["dropped_iterations"] or abs(row["started"] - 100) > 2
        ):
            raise RuntimeError(f"Smoke test incomplete for {run['stack']}: {row['successful']} of {row['started']} started")
        write_json(path / "status.json", {"state": "complete", "at": utc(), "client_review_required": row["client_review_required"]})
        print(f"{run['run_id']}: {row['success_rps']:.1f} req/s; SLO={row['slo_pass']}", flush=True)
        return row
    except BaseException as error:
        write_json(path / "status.json", {"state": "invalid", "at": utc(), "error": str(error)})
        try:
            (path / "server.log").write_text(control(conf, "logs", run["stack"], **options, check=False).stdout)
        except Exception:
            pass
        raise
    finally:
        if monitor and monitor.poll() is None:
            monitor.terminate()
            monitor.wait(timeout=5)
        control(conf, "stop-apps", **options, check=False)


@contextlib.contextmanager
def quiesce(conf, session):
    names = conf.get("quiesce_containers", [])
    if any(not re.fullmatch(r"[\w.-]+", name) or name.startswith("laravel-workload-bench-") for name in names):
        raise ValueError("quiesce_containers must be exact non-benchmark container names")
    running = set(ssh(conf, "docker ps --format '{{.Names}}'").stdout.splitlines())
    stops = [name for name in names if name in running]
    pending = session / "quiesced.json"
    if pending.exists():
        raise RuntimeError("Previous interrupted quiesce state exists. Run recover first.")
    write_json(pending, stops)
    try:
        for name in stops:
            ssh(conf, shlex.join(["docker", "stop", name]))
        yield
    finally:
        for name in stops:
            ssh(conf, shlex.join(["docker", "start", name]))
        pending.unlink(missing_ok=True)


def recover(conf, session):
    control(conf, "stop-apps", check=False)
    path = session / "quiesced.json"
    if path.exists():
        for name in read_json(path):
            ssh(conf, shlex.join(["docker", "start", name]))
        path.unlink()


def run_matrix(conf, session, stage, limit=None):
    planned = matrix(stage, conf)
    write_json(session / f"plan-{stage}.json", planned)
    count = 0
    for run in planned:
        if completed(session, run):
            continue
        if limit is not None and count >= limit:
            break
        run_one(conf, session, run)
        count += 1
    return all(completed(session, run) for run in planned)


def run_rows(session, stage):
    rows = []
    for parent in sorted((session / "runs" / stage).glob("*")):
        complete_paths = sorted(parent.glob("attempt-*/status.json"))
        for status in complete_paths:
            if read_json(status)["state"] == "complete":
                rows.append(read_json(status.parent / "metrics.json"))
                break
    return rows


def choose_workers(conf, session):
    rows = run_rows(session, "A-tune")
    scores = []
    for workers in conf["php_worker_candidates"]:
        selected = [r for r in rows if r["workers"] == workers and not r["client_review_required"]]
        if not selected:
            continue
        by_rate = []
        for rate in conf["pilot_tuning_rates"]:
            data = [r for r in selected if r["rate"] == rate]
            if data:
                by_rate.append(statistics.median(r["attainment_200"] for r in data))
        latencies = [r["read_success_p95_ms"] for r in selected if r["read_success_p95_ms"] is not None]
        if len(by_rate) == len(conf["pilot_tuning_rates"]):
            scores.append((statistics.mean(by_rate), -statistics.median(latencies) if latencies else -float("inf"), -workers))
    if not scores:
        raise RuntimeError("No valid complete worker calibration. Inspect A-tune results.")
    return -max(scores)[2]


def pilot(session, limit=None):
    data = checked_manifest(session)
    conf = dict(data["config"])
    with quiesce(conf, session):
        control(conf, "start-db")
        if not (session / "contract.json").exists():
            contract(conf, session)
        if not run_matrix(conf, session, "A-calibrate", limit):
            return
        if not run_matrix(conf, session, "A-tune", limit):
            return
        conf["php_workers"] = choose_workers(conf, session)
        write_json(session / "pilot-selection.json", {"php_workers": conf["php_workers"]})
        print(f"Selected PHP workers: {conf['php_workers']}", flush=True)
        if not run_matrix(conf, session, "A-grid", limit):
            return
    print("Stage A complete; review pilot CSV and freeze rates.", flush=True)


def freeze(session, rates=None, workers=None, max_vus_total=None, vu_budget_seconds=None):
    data = checked_manifest(session)
    conf = dict(data["config"])
    if not all(completed(session, run) for run in matrix("A-calibrate", conf)):
        raise RuntimeError("A-calibrate has incomplete runs.")
    if not all(completed(session, run) for run in matrix("A-tune", conf)):
        raise RuntimeError("A-tune has incomplete runs.")
    conf["php_workers"] = workers or read_json(session / "pilot-selection.json")["php_workers"]
    if not all(completed(session, run) for run in matrix("A-grid", conf)):
        raise RuntimeError("A-grid has incomplete runs.")
    conf["main_rates"] = rates or conf["pilot_rates"]
    if max_vus_total is not None:
        if max_vus_total < conf["min_vus_per_endpoint"] * 2:
            raise ValueError("VU budget is too low for a mixed workload")
        conf["max_vus_total"] = max_vus_total
    if vu_budget_seconds is not None:
        if vu_budget_seconds <= 0:
            raise ValueError("VU budget seconds must be positive")
        conf["vu_budget_seconds"] = vu_budget_seconds
    if sorted(set(conf["main_rates"])) != conf["main_rates"] or any(rate <= 0 or rate % 10 for rate in conf["main_rates"]):
        raise ValueError("Main rates must be unique ascending positive multiples of 10")
    frozen = {**data, "config": conf, "frozen_at": utc(), "pilot_completed": True}
    if (session / "frozen.json").exists():
        raise RuntimeError("Session already frozen. Keep this session immutable.")
    write_json(session / "frozen.json", frozen)
    print("Frozen main experiment configuration:", session / "frozen.json")


def main_run(session, phase, limit=None, read_rps=None, write_rps=None):
    conf = checked_manifest(session, frozen=True)["config"]
    stages = ("B", "C") if phase == "BC" else (phase,)
    if phase in ("D", "Dcpu") and not all(completed(session, run) for s in ("B", "C") for run in matrix(s, conf)):
        raise RuntimeError("Finish B and C before the extension.")
    if phase == "D":
        extension = session / "extension-D.json"
        proposed_read = read_rps if read_rps is not None else conf["interference_read_rps"]
        proposed_write = write_rps if write_rps is not None else conf["interference_write_rps"]
        if proposed_read <= 0 or not proposed_write or 0 not in proposed_write or any(w < 0 for w in proposed_write):
            raise ValueError("D requires a positive fixed read rate and write rates including zero")
        if len(set(proposed_write)) != len(proposed_write):
            raise ValueError("D write rates must be distinct")
        if extension.exists():
            selected = read_json(extension)
            if (read_rps is not None and proposed_read != selected["read_rps"]) or (write_rps is not None and proposed_write != selected["write_rps"]):
                raise RuntimeError("D rates already frozen for this session.")
        else:
            selected = {"read_rps": proposed_read, "write_rps": proposed_write, "selected_at": utc()}
            write_json(extension, selected)
        conf["interference_read_rps"] = selected["read_rps"]
        conf["interference_write_rps"] = selected["write_rps"]
    with quiesce(conf, session):
        control(conf, "start-db")
        for stage in stages:
            if not run_matrix(conf, session, stage, limit):
                break


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "config/homelab.json")
    parser.add_argument("--session", default="study-001")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("prepare")
    commands.add_parser("verify")
    prep = commands.add_parser("plan")
    prep.add_argument("--phase", choices=["A-calibrate", "A-tune", "A-grid", "B", "C", "BC", "D", "Dcpu"], default="BC")
    prep.add_argument("--out", type=Path)
    pil = commands.add_parser("pilot")
    pil.add_argument("--limit", type=int)
    frozen = commands.add_parser("freeze")
    frozen.add_argument("--rates", type=int, nargs="+")
    frozen.add_argument("--workers", type=int)
    frozen.add_argument("--max-vus-total", type=int)
    frozen.add_argument("--vu-budget-seconds", type=float)
    run = commands.add_parser("run")
    run.add_argument("--phase", choices=["B", "C", "BC", "D", "Dcpu"], default="BC")
    run.add_argument("--limit", type=int)
    run.add_argument("--read-rps", type=int, help="fixed read rate for D, saved at first D run")
    run.add_argument("--write-rps", type=int, nargs="+", help="write rates for D, must include zero")
    timing = commands.add_parser("build-times")
    timing.add_argument("--repetitions", type=int, default=12)
    commands.add_parser("stop")
    commands.add_parser("recover")
    args = parser.parse_args()
    lock_file = None
    if args.command != "plan":
        (ROOT / "results").mkdir(exist_ok=True)
        lock_file = (ROOT / "results" / ".campaign.lock").open("a")
        try:
            fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("Another benchmark operation is running on this load generator.")
    if not re.fullmatch(r"[a-zA-Z0-9._-]+", args.session) or args.session in (".", ".."):
        parser.error("Invalid session name")
    session = ROOT / "results" / args.session
    conf = read_json(args.config)
    if args.command == "plan":
        for file in ("frozen.json", "prepared.json"):
            if (session / file).exists():
                conf = read_json(session / file)["config"]
                break
        if args.phase == "D" and (session / "extension-D.json").exists():
            extension = read_json(session / "extension-D.json")
            conf["interference_read_rps"] = extension["read_rps"]
            conf["interference_write_rps"] = extension["write_rps"]
        stages = ("B", "C") if args.phase == "BC" else (args.phase,)
        planned = [run for stage in stages for run in matrix(stage, conf)]
        if args.out:
            write_json(args.out, planned)
        print(json.dumps({"total_runs": len(planned), "by_stage": {stage: len(matrix(stage, conf)) for stage in stages},
                          "repetitions": conf["repetitions"], "first_three": planned[:3]}, indent=2))
    elif args.command == "prepare":
        prepare(conf, session)
    elif args.command == "verify":
        conf = checked_manifest(session)["config"]
        with quiesce(conf, session):
            contract(conf, session)
            smoke = {**conf, "pilot_seconds": 5, "pilot_warmup_seconds": 3}
            for stack in STACKS:
                run = {**cell("smoke", "A-smoke", "W2_read_heavy", rate=20, read=16, write=4,
                               cpus=smoke["app_cpus"], workers=smoke["php_workers"]),
                       "stack": stack, "rep": 1, "position": 1, "block": "smoke", "run_id": "smoke_" + stack}
                if not completed(session, run):
                    run_one(smoke, session, run)
    elif args.command == "pilot":
        pilot(session, args.limit)
    elif args.command == "freeze":
        freeze(session, args.rates, args.workers, args.max_vus_total, args.vu_budget_seconds)
    elif args.command == "run":
        if args.phase != "D" and (args.read_rps is not None or args.write_rps is not None):
            parser.error("read/write rate overrides are only for D")
        main_run(session, args.phase, args.limit, args.read_rps, args.write_rps)
    elif args.command == "build-times":
        conf = checked_manifest(session, frozen=True)["config"]
        build_dir = session / "build-times"
        build_dir.mkdir(exist_ok=True)
        with quiesce(conf, session):
            control(conf, "stop-apps")
            for rep in range(1, args.repetitions + 1):
                order = list(STACKS)
                random.Random(f"build:{conf['random_seed']}:{rep}").shuffle(order)
                for stack in order:
                    record = build_dir / f"{stack}-{rep:02d}.json"
                    if record.exists() and read_json(record).get("state") == "complete":
                        continue
                    start = time.monotonic()
                    with (build_dir / f"{stack}-{rep:02d}.log").open("w") as log:
                        process = subprocess.run(remote_base(conf) + [control_command(conf, "build-time", stack)],
                                                 stdout=log, stderr=subprocess.STDOUT)
                    write_json(record, {"stack": stack, "rep": rep, "duration_s": time.monotonic() - start,
                                        "state": "complete" if process.returncode == 0 else "invalid", "at": utc()})
                    if process.returncode:
                        raise RuntimeError("Cold image build failed. See build-times log.")
    elif args.command in ("stop", "recover"):
        conf = read_json(session / "prepared.json")["config"]
        if args.command == "recover":
            recover(conf, session)
        else:
            control(conf, "stop")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, subprocess.CalledProcessError, OSError, ValueError) as error:
        print(f"Benchmark halted: {error}", file=sys.stderr)
        sys.exit(1)
