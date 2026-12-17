# Running the pipeline on a cloud VM

A full run at US scale downloads about 2 TB of hospital files and writes tens of GB. From a laptop that is hours to days of
transfer. From a VM in `us-central1` (the buckets' region) the transfer to and from the buckets is free and fast, and downloads
from hospital sites are free either way. The VM is defined in `infra/terraform/pipeline_vm.tf` and is **off by default**.

## Cost

| Item | Rate | A 24-hour run |
|---|---|---|
| e2-standard-8 (8 vCPU, 32 GB) | about $0.27 an hour; Spot about $0.08 | $2 to $6.50 |
| 400 GB balanced disk | about $0.10 per GB-month, billed while the VM exists | about $1.30 |
| Bucket traffic in the same region | free | $0 |

Destroy the VM when the run ends. Left on, the machine and disk cost about $200 and $40 a month.

## A run

1. Create it (review the plan first, as in `docs/infrastructure.md`):
   ```sh
   cd infra/terraform
   ./tf plan -var pipeline_vm_enabled=true -out=tfplan && ./tf apply tfplan
   ```
2. Log in and fetch the code (the VM's service account already has access to the buckets):
   ```sh
   mise exec -- gcloud compute ssh pipeline --zone us-central1-a --tunnel-through-iap
   git clone git@github.com:dcreey/healthcare-map.git && cd healthcare-map && uv sync
   ```
3. Restore what earlier runs kept. Each state's parsed charges, file index and per-hospital caches come down; rates and ZIP3
   caches are rebuilt only for hospitals that changed:
   ```sh
   uv run python -m pipeline stage-pull --metro all
   ```
4. Run the pipeline. Several states in one command download in turn while the previous one parses:
   ```sh
   uv run python -m pipeline hospitals discover --metro all
   uv run python -m pipeline ingest --metro all
   uv run python -m pipeline quality sites build
   ```
   `build` runs QA at the end. A NEW flag stops publishing (`push` refuses) until it is reviewed and recorded.
5. Save the parsed data and publish:
   ```sh
   uv run python -m pipeline stage-push --metro all
   uv run python -m pipeline push
   ```
6. Destroy the VM:
   ```sh
   cd infra/terraform && ./tf plan -var pipeline_vm_enabled=false -out=tfplan && ./tf apply tfplan
   ```

## Splitting by state across machines

Each state's ingest writes only under `data/staged/{state}`. Run `hospitals discover ingest --metro <state>` and
`stage-push --metro <state>` on as many VMs as you like (set `pipeline_vm_enabled` and copy the resource per state, or
create several by hand and delete them after). The machine that builds runs `stage-pull --metro all`, then `build` and `push`.
`stage-push` syncs one state, so it never deletes another state's files from the bucket; plain `push` mirrors the whole staged
tree and is for the machine that holds every state.

## What the buckets keep

- `staged/{state}/charges/`: the parsed hospital files, sorted and compressed (about a third of their earlier size). The
  source of truth: a change to the build logic does not need the hospitals' files again.
- `staged/{state}/qa/`, the file index, hospital list, `staged/_qa/` and `staged/_build/code_hosp/`: small, and costly to
  recompute.
- Not kept: `rates` and the ZIP3 and service caches (rebuilt from the above; the build makes rates only for hospitals whose
  charges changed) and the raw downloads (deleted after parsing).
