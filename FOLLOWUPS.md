# Supplementary execution protocol

All examples are opt-in. Run from the repository root on the dedicated four-vCPU Linux generator, after the original baseline. Do not use Python -O. Confirm the server and session name in each script. A new session using an existing name can confuse file-based skip logic. Inspect prior outputs before retrying. Stop at the first failed guard. These scripts were not run against cloud services during packaging.

|Driver|Input and expected design|
|---|---|
|followups/preflight.py|Recovered six checks after A, before freeze. 800 and 3,200 RPS, Rust ping and balanced Go/Rust. Uses a separate result directory.|
|followups/lightweight.py|Recovered k6 JS transform for the four flagged B conditions. 3 checks each. The historical check blocked a formal repeat. This script can proceed to 108 runs if its gate passes in a new environment.|
|followups/rates.py vu2|Reconstructed driver. Baseline C ordering filtered to all 1,600/3,200 rates plus W3/W4 at 800. Coefficient 0.30 s. 360 runs.|
|followups/recycling.py|Recovered diagnostic order. PHP only, ping and balanced 1,600 RPS. Three limits × 12 repetitions × two workloads.|
|followups/php_cpu.py|Recovered randomization and CPU intervention after D. Fixed 500 reads and 500 writes, 300 VUs, 1 or 2 guest vCPUs.|
|followups/rates.py ext|Reconstructed driver. 8 calibration checks in recorded order and 96 at 4,800 RPS on Go and Rust. The historical formal plan is included.|

Use python3 followups/NAME.py --execute for the four named helpers. rates.py prints a dry plan without --execute. To launch a real follow-up use python3 followups/rates.py vu2 --execute or python3 followups/rates.py ext --execute. Every supplementary launcher requires --execute. Without this argument no measurements run. The scripts use the existing campaign lock. Use separate sessions in the order shown for checks that require a frozen campaign. The PHP recycling plan does not require re-running the doubled-VU study for the offline analysis. The original orchestration wrappers that selected the doubled-VU subset and extension were not completely preserved. Their reconstruction does not guarantee identical process ordering or historical timing. The added 4,800 gate halts if the measurement is incomplete, starts fall below 99%, the memory guard fires, any iteration is dropped or peak generator use reaches 320 process percent on four vCPUs.

### Source versus measurements

plans/main.json is generated from the bench matrix. The three plan files for the two follow-up sessions are independent of the workload application. plan order for the doubled allocation is reconstructed from the frozen design. For the PHP worker-recycling contrasts the original order is balanced over the six permutations twice per workload. The PHP CPU experiment shuffles six first-vCPU assignments of each level. Main workload membership, doubled budget membership and the 4,800 formal membership were checked against exported measurement keys. This export includes no historical Git commit IDs.

After each successful campaign, export only complete attempts. Example: python3 export_runs.py results/cloud-study-001 new-main.csv --schema main-936. Run it again with --schema pilot or smoke only after selecting the corresponding stages. The script never overwrites an existing destination. Check the coverage, version, spare VUs and generator health for the new study. Do not replace the historical reference files to make new timing values pass.
