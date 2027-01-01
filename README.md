# Choosing Laravel Deployments Under Mixed Read–Write Workloads: Service Objectives and Resource Trade-Offs

## Reproduce the paper offline

Extract the companion Zenodo data ZIP. From this checkout, use Python 3.13 and replace the path below with the directory containing inputs.sha256.

```sh
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r replication/requirements.txt
python3 replication/reproduce.py /path/to/dataset
```

The full run writes derived/ in the dataset directory. It checks data hashes, the original source fingerprint, run plans and S7 evidence directly in this checkout. Use --analysis-only after the path to omit reference checks and S6/S7. No cloud deployment is required.

## License

[MIT](LICENSE) covers original benchmark and analysis contributions. Third-party files retain their original terms and notices, including the Laravel application licenses. See docs/UPSTREAM.md. The data archive carries its own terms.

For a campaign start, read docs/CONFIGURATION.md. The working tree covers PHP, Go and Rust, the PostgreSQL fixture, Docker Compose, k6 and cloud scripts.

## Verify without sending traffic

From the checkout root, use Python 3.11+ on Linux or macOS:

```sh
python3 -B -m unittest discover -s tests -v
python3 -B check_snapshot.py
python3 -B scripts/bench.py --config config/study.json plan --phase BC
python3 -B followups/rates.py ext
```

The last command prints a count only. The planning command writes JSON to standard output. None of the above commands provision resources. The snapshot check hashes the files selected by the original bench.source_files implementation and compares the study fingerprint with the frozen campaign. This is independent of a Git object ID. plans/main.json reproduces the planned B, C and D design. No cloud identity or stored results are required.

## Repeat the live workload on isolated infrastructure

Review [docs/CONFIGURATION.md](docs/CONFIGURATION.md) for the bootstrap directory name and profile selection.

Use dedicated disposable machines. Read docs/PROTOCOL.md, docs/GCP.md, docs/UPSTREAM.md and FOLLOWUPS.md first. These are active load tests. The controller resets the benchmark users table, replaces app containers and may change CPU placement. Cloud scripts incur provider charges if invoked. Review the project, billing, access, VM host names, security rules and shutdown procedure before provisioning. Never reuse a shared production database.

The study deployment used an application host and a separate four-vCPU generator, both running Linux. Run from the generator with Python 3.11+, k6, SSH and access to a Docker Compose host. config/study.json captures the frozen primary grid and cpusets. The addresses in the cloud example belong to its example subnet. Set the destination, SSH account, URL, bind IP, remote path and CPU sets to the new deployment. config/homelab.json is an alternative, not the study configuration. docs/ORIGINAL-README.md contains the original Indonesian instructions. If the cloud bootstrap creates its default session using config/gcp.json, start a fresh session with the correct topology before the pilot or copy the study profile to the cloud config BEFORE prepare. Never overwrite a finished session.

Example commands for the dedicated generator after infrastructure review. Use the session name below only in a fresh results directory, because the supplementary helpers use it.

```bash
set -euo pipefail
run() { python3 scripts/bench.py --config config/study.json --session cloud-study-001 "$@"; }
run prepare
run verify
run pilot
python3 followups/preflight.py --execute
run freeze --rates 100 400 800 1600 3200 --workers 8
run run --phase BC
run run --phase D --read-rps 500 --write-rps 0 125 500
python3 scripts/analyze.py --session cloud-study-001
```

Check the selected workers, the six preflight results and the stage outputs before advancing. Run B once with the main k6 script. The lightweight check does not replace B. No step here pushes code or uploads results to a journal. Provisioning scripts communicate with the cloud if explicitly started. Keep results, credentials and infrastructure metadata outside Git. Source fingerprints, observed versions and local image IDs are provenance, not guarantees that third-party container tags will never change.

## Provenance

The core (apps, db, k6, scripts and compose.yaml) matches the recorded source hash. The supplemental launchers and sanitized profiles sit outside that hash. Follow-up order for the two reconstructed launchers is documented in FOLLOWUPS.md. Retain existing upstream notices and dependency locks. docs/UPSTREAM.md lists the original Laravel sources. This is a research application, not a production deployment. The Compose database password and fixed application key are public synthetic test defaults. Use only with private disposable infrastructure. A new campaign will have different timing, cloud placement and possibly new base image layers.

## Quick links

- [Machine profile](docs/CONFIGURATION.md) and [protocol](docs/PROTOCOL.md)
- [Upstream apps, lock files and attributions](docs/UPSTREAM.md)
- [Sensitivity sessions](FOLLOWUPS.md) and [campaign verification](check_snapshot.py)

This is a study-specific source tree. results/ contains only a placeholder. No production secrets, cloud account or local campaign log is needed. In a newly extracted project use the explicit study profile. The main run is not the reference calculator. The statistical pipeline is in this repository under `replication/`. The [Zenodo dataset](https://doi.org/10.5281/zenodo.25866527) supplies the measurements and reference tables. After a rerun compare complete condition membership, flags and rates before interpreting the results.
