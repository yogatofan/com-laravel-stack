# Google Cloud experiment environment

Use a new campaign on Google Cloud with a target VM and the native k6 load generator in the same availability zone. The configuration in `config/gcp.json` uses an isolated subnet, target private IP `10.77.0.10`, and client private IP `10.77.0.11`. The public IPs are for outbound software installation; SSH ingress uses IAP and the benchmark API accepts traffic from the client private address only.

## Provisioning

The Google Cloud free trial allows eight concurrent cores. The proposed layout uses two regular (non-Spot) `n2-standard-4` VMs, each with 4 vCPUs and 16 GiB of RAM, Ubuntu 24.04 LTS, and balanced persistent disks of 100 GB and 50 GB. Choose a zone with capacity and sufficient Compute Engine quota. For the Jakarta region the initial zone is `asia-southeast2-a`.

Upload the repository archive to Cloud Shell and extract it. From the extracted root, use an explicit personal research project ID with the confirmed free-trial billing account linked. The provisioning script creates a dedicated VPC, subnet, firewall rules and two VMs. If a command fails midway, inspect the existing resources before continuing; do not rerun the entire provisioning script over existing resources.

The complete provisioning, bootstrap, private SSH configuration, repository upload, prepare and verification workflow can be executed with `bash cloud/gcp-setup.sh PROJECT_ID asia-southeast2-a` from an authenticated Google Cloud CLI or Cloud Shell. It stops after verification. Pass `--existing` as the third argument to skip provisioning when both dedicated VMs already exist and the client has no deployed repository.

```bash
PROJECT_ID=$(gcloud config get-value project)
ZONE=asia-southeast2-a
bash cloud/gcp-provision.sh "$PROJECT_ID" "$ZONE"
```

Run the host and client bootstraps as the `bench` Unix user using SSH via IAP:

```bash
gcloud compute ssh bench@laravel-bench-host --zone="$ZONE" --project="$PROJECT_ID" \
  --tunnel-through-iap --command='bash -s' < cloud/gcp-bootstrap-host.sh
gcloud compute ssh bench@laravel-bench-client --zone="$ZONE" --project="$PROJECT_ID" \
  --tunnel-through-iap --command='bash -s' < cloud/gcp-bootstrap-client.sh
```

Generate an Ed25519 SSH key on the client (keep its private key there). Authorize the corresponding public key for `bench` on the host, and add the host's verified SSH public host key to the client's `known_hosts`. Check from the client with `ssh -o BatchMode=yes bench@10.77.0.10 'docker version && docker compose version'`. Confirm the new SSH session has Docker group membership.

Copy the repository to the client at `~/laravel-benchmark` using `gcloud compute scp --recurse --tunnel-through-iap`, then enter that VM using `gcloud compute ssh bench@laravel-bench-client --tunnel-through-iap` with the project's zone. The benchmark orchestrator will deploy the server source itself.

## Verify and run

```bash
cd ~/laravel-benchmark
python3 -m unittest discover -s tests -v
python3 scripts/bench.py --config config/gcp.json --session cloud-study-001 prepare
python3 scripts/bench.py --config config/gcp.json --session cloud-study-001 verify
```

Inspect `results/cloud-study-001/server-audit.txt`, `client-audit.txt`, `cpu-topology.csv`, `prepared.json` and `contract.json`. The guest vCPU topology determines two nonoverlapping sets of two logical CPUs; guest-reported sibling threads are allocated together. The cloud provider controls their physical placement. App and database each have a 2-vCPU, 4-GiB container allocation. Unlike the homelab profile, the VM has no extra reserved CPU for host administration. Record the VM image, region/zone, instance type, disk profile and actual k6 version. The client collects per-interval Linux process CPU consumption and both VMs record visible CPU steal counters. A zero steal counter alone cannot establish physical CPU isolation.

Start the pilot in a persistent session after the contract and smoke tests have passed:

```bash
tmux new -s laravel-pilot
cd ~/laravel-benchmark
python3 scripts/bench.py --config config/gcp.json --session cloud-study-001 pilot
```

Detach tmux using Ctrl+b followed by d. Reattach with `tmux attach -t laravel-pilot`. Do not change campaign source or VM sizes in the middle of the campaign. Review the pilot's capacity limits (including client CPU pressure, dropped iterations and steal counters), then freeze the final B/C parameters using the normal workflow in README. The initial pilot consists of 876 runs (12 repetitions). Keep separate session names and manifests for later homelab validation.

When the results are complete, copy the results folder to persistent local storage using IAP SCP before stopping the VMs. Stopped VMs can still incur disk and IP expenses. Track available credit and stop the dedicated research VMs when they are idle.
