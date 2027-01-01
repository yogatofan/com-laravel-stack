#!/usr/bin/env bash
# Execute as the bench user on the dedicated Ubuntu 24.04 server VM.
set -euo pipefail
sudo apt-get update
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y docker.io docker-compose-v2 python3
sudo systemctl enable --now docker
sudo usermod -aG docker "$USER"
printf 'Reconnect SSH before invoking docker without sudo.\n'
