#!/usr/bin/env bash
# Execute as the bench user on the dedicated Ubuntu 24.04 load-generator VM.
set -euo pipefail
sudo apt-get update
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y python3 tmux curl gpg openssh-client ca-certificates
curl -fsS https://dl.k6.io/key.gpg | sudo gpg --batch --yes --dearmor -o /usr/share/keyrings/k6-archive-keyring.gpg
printf 'deb [signed-by=/usr/share/keyrings/k6-archive-keyring.gpg] https://dl.k6.io/deb stable main\n' | sudo tee /etc/apt/sources.list.d/k6.list >/dev/null
sudo apt-get update
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y k6
k6 version
