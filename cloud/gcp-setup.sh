#!/usr/bin/env bash
# Run after gcloud authentication. Provisions dedicated VMs and verifies the benchmark.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
project=${1:?Usage: gcp-setup.sh PROJECT_ID [ZONE] [--existing]}
zone=${2:-asia-southeast2-a}
mode=${3:-}
session=cloud-study-001
host=laravel-bench-host
client=laravel-bench-client
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT

if [[ "$mode" != --existing ]]; then
  bash "$root/cloud/gcp-provision.sh" "$project" "$zone"
fi
# Confirm the two VMs are the dedicated research resources before installing software.
for name in "$host" "$client"; do
  gcloud compute instances describe "$name" --project="$project" --zone="$zone" --format=json > "$scratch/$name.json"
done
python3 - "$scratch" <<'PY'
import json, pathlib, sys
root = pathlib.Path(sys.argv[1])
for name, address in [('laravel-bench-host', '10.77.0.10'), ('laravel-bench-client', '10.77.0.11')]:
    obj = json.loads((root / (name + '.json')).read_text())
    assert obj['labels']['purpose'] == 'laravel-benchmark', obj['name']
    assert obj['machineType'].endswith('/n2-standard-4'), obj['name']
    assert obj['networkInterfaces'][0]['networkIP'] == address, obj['name']
    assert obj['networkInterfaces'][0]['network'].endswith('/laravel-bench-vpc'), obj['name']
    assert obj['status'] == 'RUNNING', obj['name']
PY

# Local CLI key stays within its own configuration directory.
keydir=${CLOUDSDK_CONFIG:-$HOME/.config/gcloud}/laravel-benchmark-ssh
mkdir -p "$keydir"
chmod 700 "$keydir"
keyfile="$keydir/id_ed25519"
if [[ ! -f "$keyfile" ]]; then
  ssh-keygen -q -t ed25519 -N '' -f "$keyfile"
fi
common=(--project="$project" --zone="$zone" --tunnel-through-iap --ssh-key-file="$keyfile" --quiet)
ssh_vm() {
  local vm=$1
  shift
  gcloud compute ssh "bench@$vm" "${common[@]}" --ssh-flag=-T "$@"
}

# Wait for both guests to accept IAP SSH and for the first boot to finish.
for name in "$host" "$client"; do
  connected=false
  for attempt in {1..12}; do
    if ssh_vm "$name" --command='true' </dev/null; then connected=true; break; fi
    sleep 10
  done
  if [[ "$connected" != true ]]; then
    echo "SSH initialization failed for $name" >&2
    exit 1
  fi
done
ssh_vm "$host" --command='bash -s' < "$root/cloud/gcp-bootstrap-host.sh"
ssh_vm "$client" --command='bash -s' < "$root/cloud/gcp-bootstrap-client.sh"

# Use the target host's Ed25519 key over the IAP-authenticated connection.
ssh_vm "$host" --command='cat /etc/ssh/ssh_host_ed25519_key.pub' > "$scratch/host.pub"
ssh_vm "$client" --command='umask 077; mkdir -p ~/.ssh; test -f ~/.ssh/id_ed25519 || ssh-keygen -q -t ed25519 -N "" -f ~/.ssh/id_ed25519; ssh-keygen -y -f ~/.ssh/id_ed25519' > "$scratch/client.pub"
python3 - "$scratch" <<'PY'
import pathlib, re, sys
root = pathlib.Path(sys.argv[1])
for filename in ('host.pub', 'client.pub'):
    text = (root / filename).read_text().strip()
    if not re.fullmatch(r'ssh-ed25519 [A-Za-z0-9+/=]+(?: [^\n]*)?', text):
        raise SystemExit(f'Unexpected SSH public key output ({filename})')
    (root / filename).write_text(' '.join(text.split()[:2]) + '\n')
PY

# Keep existing IAP administrator key metadata and append only the public client key.
gcloud compute instances describe "$host" --project="$project" --zone="$zone" --format=json > "$scratch/host-metadata.json"
python3 - "$scratch" <<'PY'
import json, pathlib, sys
root = pathlib.Path(sys.argv[1])
items = json.loads((root / 'host-metadata.json').read_text()).get('metadata', {}).get('items', [])
keys = next((x['value'] for x in items if x['key'] == 'ssh-keys'), '').splitlines()
client_key = 'bench:' + (root / 'client.pub').read_text().strip() + ' laravel-benchmark-client'
if client_key not in keys:
    keys.append(client_key)
(root / 'ssh-metadata.txt').write_text('\n'.join(keys) + '\n')
PY
gcloud compute instances add-metadata "$host" --project="$project" --zone="$zone" \
  --metadata-from-file="ssh-keys=$scratch/ssh-metadata.txt" --quiet

# Pin the host key in the client rather than disabling host-key verification.
{ printf '10.77.0.10 '; cat "$scratch/host.pub"; } | ssh_vm "$client" --command='umask 077; mkdir -p ~/.ssh; read -r entry; touch ~/.ssh/known_hosts; if ! grep -Fxq "$entry" ~/.ssh/known_hosts; then printf "%s\n" "$entry" >> ~/.ssh/known_hosts; fi'
ssh_vm "$client" --command='for i in $(seq 1 8); do if ssh -o BatchMode=yes -o ConnectTimeout=5 bench@10.77.0.10 "docker version && docker compose version"; then exit 0; fi; sleep 5; done; exit 1'

# Upload a clean repository; existing campaign source and results are preserved.
tar -czf "$scratch/laravel-benchmark.tar.gz" --exclude='laravel-benchmark/results' --exclude='*/__pycache__' -C "$(dirname "$root")" "$(basename "$root")"
gcloud compute scp "$scratch/laravel-benchmark.tar.gz" "bench@$client:~/laravel-benchmark.tar.gz" "${common[@]}"
ssh_vm "$client" --command='set -eu; if [ -e ~/laravel-benchmark ]; then echo "Repository already exists; preserve the previous campaign before redeploying." >&2; exit 1; fi; tar -xzf ~/laravel-benchmark.tar.gz -C ~; rm ~/laravel-benchmark.tar.gz'

# Record the precise cloud resource configuration locally, including CPU platform and disk IDs.
mkdir -p "$root/results/$session"
cp "$scratch/$host.json" "$root/results/$session/gcp-host-instance.json"
cp "$scratch/$client.json" "$root/results/$session/gcp-client-instance.json"
# The workload campaign itself is started only after verify succeeds, as a separate command.
ssh_vm "$client" --command="set -eu; cd ~/laravel-benchmark; python3 -m unittest discover -s tests -v; python3 scripts/bench.py --config config/gcp.json --session $session prepare; python3 scripts/bench.py --config config/gcp.json --session $session verify"
gcloud compute scp --recurse "bench@$client:~/laravel-benchmark/results/$session" "$scratch/verified-results" "${common[@]}"
cp -R "$scratch/verified-results/." "$root/results/$session/"
printf '\nBENCHMARK VERIFIED. Pilot can now start with session %s on %s.\n' "$session" "$client"
