#!/usr/bin/env bash
# Run from Cloud Shell after selecting the free-trial research project.
set -euo pipefail
project=${1:?Usage: gcp-provision.sh PROJECT_ID [ZONE]}
zone=${2:-asia-southeast2-a}
region=${zone%-*}
network=laravel-bench-vpc
subnet=laravel-bench-subnet

# Use the research project's quota rather than the CLI's shared quota for billing checks.
gcloud services enable compute.googleapis.com iap.googleapis.com cloudbilling.googleapis.com --project="$project" --quiet
gcloud billing projects describe "$project" --billing-project="$project" --format='value(billingEnabled)' | grep -qi '^true$'
gcloud compute machine-types describe n2-standard-4 --zone="$zone" --project="$project" >/dev/null

gcloud compute networks create "$network" --subnet-mode=custom --project="$project"
gcloud compute networks subnets create "$subnet" --network="$network" --range=10.77.0.0/24 --region="$region" --project="$project"
gcloud compute firewall-rules create laravel-bench-iap-ssh --network="$network" --direction=INGRESS \
  --allow=tcp:22 --source-ranges=35.235.240.0/20 --target-tags=laravel-bench-ssh --project="$project"
gcloud compute firewall-rules create laravel-bench-private-traffic --network="$network" --direction=INGRESS \
  --allow=tcp:22,tcp:18080 --source-ranges=10.77.0.11/32 --target-tags=laravel-bench-host --project="$project"

common=(--project="$project" --zone="$zone" --machine-type=n2-standard-4 --subnet="$subnet"
  --image-family=ubuntu-2404-lts-amd64 --image-project=ubuntu-os-cloud --boot-disk-type=pd-balanced
  --no-service-account --no-scopes --provisioning-model=STANDARD --maintenance-policy=MIGRATE
  --metadata=block-project-ssh-keys=TRUE,enable-oslogin=FALSE --labels=purpose=laravel-benchmark)

gcloud compute instances create laravel-bench-host "${common[@]}" --private-network-ip=10.77.0.10 \
  --boot-disk-size=100GB --tags=laravel-bench-ssh,laravel-bench-host
gcloud compute instances create laravel-bench-client "${common[@]}" --private-network-ip=10.77.0.11 \
  --boot-disk-size=50GB --tags=laravel-bench-ssh

gcloud compute instances list --project="$project" --filter='labels.purpose=laravel-benchmark' \
  --format='table(name,zone.basename(),machineType.basename(),networkInterfaces[0].networkIP,status)'
