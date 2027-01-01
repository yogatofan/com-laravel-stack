"""Sample Docker cgroup v2 counters on the Linux host without Docker stats polling."""
import argparse
import json
import pathlib
import subprocess
import time


def read_int(path):
    try:
        return int(path.read_text().strip())
    except (FileNotFoundError, ValueError):
        return None


def read_map(path):
    try:
        return dict((k, int(v)) for k, v in (line.split() for line in path.read_text().splitlines()))
    except FileNotFoundError:
        return {}


def cgroup_for(container):
    info = json.loads(subprocess.check_output(["docker", "inspect", container], text=True))[0]
    pid = info["State"]["Pid"]
    if pid <= 0:
        raise RuntimeError(f"Container {container} is not running")
    membership = pathlib.Path(f"/proc/{pid}/cgroup").read_text()
    for line in membership.splitlines():
        if line.startswith("0::"):
            path = pathlib.Path("/sys/fs/cgroup") / line.removeprefix("0::").lstrip("/")
            return path
    raise RuntimeError("cgroup v2 is required for this collector")


def sample(path):
    return {
        **read_map(path / "cpu.stat"),
        "memory_bytes": read_int(path / "memory.current"),
        "memory_peak_bytes": read_int(path / "memory.peak"),
        "memory_stat": {k: v for k, v in read_map(path / "memory.stat").items() if k in ("anon", "file", "inactive_file")},
        "memory_events": read_map(path / "memory.events"),
    }


def host_cpu_counters():
    # Linux /proc/stat includes guest time inside user/nice; avoid double counting it.
    fields = pathlib.Path("/proc/stat").read_text().splitlines()[0].split()
    ticks = [int(value) for value in fields[1:9]]
    return {"total_ticks": sum(ticks), "steal_ticks": ticks[7]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("app")
    parser.add_argument("db")
    parser.add_argument("--seconds", type=int, default=500)
    args = parser.parse_args()
    paths = {"app": cgroup_for(args.app), "db": cgroup_for(args.db)}
    started = time.monotonic()
    tick = 0
    while time.monotonic() - started < args.seconds:
        data = {"epoch_ms": time.time_ns() / 1e6, "host_cpu": host_cpu_counters(),
                **{key: sample(path) for key, path in paths.items()}}
        print(json.dumps(data, separators=(",", ":")), flush=True)
        tick += 1
        time.sleep(max(0, started + tick - time.monotonic()))


if __name__ == "__main__":
    try:
        main()
    except BrokenPipeError:
        pass
