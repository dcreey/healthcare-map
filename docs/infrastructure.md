# Infrastructure

Everything runs in the GCP project **`healthcare-mapping-prod`** (region `us-central1`). All resources are managed by Terraform in [`infra/terraform`](../infra/terraform), except the Terraform state bucket, which has to exist before Terraform can run.

**Rule: don't create or change resources in the console or with `gcloud`.** Change the Terraform and apply it. The only exception is the one-time bootstrap below.

## Tools

`mise install` installs pinned versions of Terraform and the Google Cloud SDK (see `mise.toml`). Run them through mise, e.g. `mise exec -- terraform ...`.

Authenticate once per machine:

```sh
mise exec -- gcloud auth login
mise exec -- gcloud config set project healthcare-mapping-prod
```

That one login is enough. The pipeline syncs through the `gcloud` CLI, and `infra/terraform/tf` runs Terraform with a short-lived token from it (`GOOGLE_OAUTH_ACCESS_TOKEN`), so no application-default credentials or key files are needed.

## Bootstrap (one time, by hand)

The state bucket is versioned so every state change can be recovered.

```sh
mise exec -- gcloud storage buckets create gs://healthcare-mapping-prod-tfstate \
  --project=healthcare-mapping-prod --location=us-central1 \
  --uniform-bucket-level-access --public-access-prevention
mise exec -- gcloud storage buckets update gs://healthcare-mapping-prod-tfstate --versioning
```

## Apply

```sh
cd infra/terraform
./tf init
./tf plan -out=tfplan
./tf apply tfplan
```

Always review the plan before applying. State lives in `gs://healthcare-mapping-prod-tfstate/terraform/state`.

## What Terraform manages

| Resource | Purpose |
| --- | --- |
| `healthcare-mapping-prod-raw` | Price files as downloaded, only when the pipeline runs with `--keep-raw`. Deleted after 30 days, no soft delete; they can always be re-fetched. |
| `healthcare-mapping-prod-staged` | The pipeline's working Parquet, mirroring `data/staged/`: one folder per region config (`chicago/`, `illinois/`, ...) each with `hospitals.parquet`, `mrf_index.parquet`, `charges/`, `rates/` (the open dataset), plus `_national/` (data shared by every region, e.g. the Medicare benchmark). Versioned: the 3 newest overwritten versions are kept for 14 days so a bad run can be rolled back. |
| `healthcare-mapping-prod-site` | Static output for the website, unioned nationwide across every ingested region and published under `data/`: `data/index.json`, `codes.json`, `hospitals.json`, `zip3.json`, and the prices as packs: `pack/{cpt,hcpcs,core}/{zip3}-{part}-{hash}.bin` (at most ~64 MB each, read by byte range so the browser only fetches hospitals near what it's looking at), `pack/meta/` and `manifest/packs.json` (see `pipeline/pack.py`). About 3,000 files nationwide, instead of ~17M loose shards. Private until `site_public = true`. |
| `healthcare-mapping-prod-models` | Large artifacts that don't belong in git (reference datasets, models, archives). Versioned. |
| `pipeline@healthcare-mapping-prod.iam.gserviceaccount.com` | Identity for future scheduled runs; object admin on the four buckets. No keys are created. |
| Cloud Run service `web` | The website (public, behind Cloudflare): stock `nginx` image with the site bucket mounted read-only. No container build; publishing is `pipeline push`. Only `web_viewers` (default: dcreey@gmail.com) may invoke it. Its identity `web-site@` can only read the site bucket. |
| APIs | Storage, IAM, Cloud Resource Manager, Cloud Run |

The bucket names are mirrored in [`config/gcp.yaml`](../config/gcp.yaml), which the pipeline reads. Change Terraform first, then that file.

## Data flow

The pipeline runs locally and syncs with the buckets. `hospitals`/`discover`/`ingest`/`medicare` collect one region at a time (`--metro` selects a `config/metros/*.yaml` region config); `build`, `basemap`, `push` and `pull` operate on the whole staged tree, unioned across every region already collected:

```sh
mise exec -- uv run pipeline pull                             # fresh machine: restore staged data
mise exec -- uv run pipeline all --metro chicago               # incremental: only changed price files are fetched
mise exec -- uv run pipeline build basemap push                 # rebuild the unified national output and publish it
```

`push` and `pull` use `gcloud storage rsync`, so only changed files move. Staged data and the pack folders are mirrored, so files the pipeline deleted are deleted in the bucket too (packs keep one previous build for pages still running on it). Publish order is packs, shared data, manifest, then the web app. `prune` is a one-off that deletes the old loose `data/code` and `data/service` shards after the packed site is live; the staged bucket's versioning keeps the old copies for 14 days.

Measured for Illinois alone: first push 2 min 20 s (2.4 GB), an unchanged re-push about 20 s, and a `pull` into an empty folder 1 min 45 s.

## Large files

**No published site file may be over 128 MiB** (`MAX_FILE` in `pipeline/storage.py`; `push` refuses otherwise). CDNs only cache files up to a size (512 MB on Cloudflare's free plan), and a cache miss on a big file is slow and costly. Split anything bigger into content-named pieces, as `basemap.py` does. Caching is described in [cdn.md](cdn.md#after-each-pipeline-push).

Anything too big for git (reference datasets, models, archives) goes in `gs://healthcare-mapping-prod-models`, never in the repo. Record in the repo what each object is and how it was produced.

## Viewing the website

The Cloud Run service is public: https://web-a7g4ud6ura-uc.a.run.app

The site is `web/` (plain HTML/CSS/JS, no build step) at the site bucket's root, next to the `data/` and `basemap/` folders. After `pipeline push`, changes can take up to a minute to appear (the bucket mount caches file listings).

The base map is self-hosted: `pipeline basemap` extracts the current hospital coverage's bounding box (continental US once every state is ingested) from Protomaps' daily OpenStreetMap build into one PMTiles archive (about 125 MB per state at zoom 14, so several GB once nationwide — a storage cost only, since a visitor's browser only downloads the tiles it renders, with HTTP range requests) plus fonts and icons, all served from the site bucket. The archive is kept whole in `data/out/_basemap_full/` and published cut into 128 MB pieces, `basemap/tiles/usa-{hash}-{nn}.bin`, listed in `basemap/usa.json`; `web/app.js` maps each read onto the pieces. The pieces exist because CDNs only cache files up to a size (512 MB on Cloudflare's free plan), and the hash in their names changes with each build, so a cache never mixes pieces of two builds. `push` uploads the pieces before `usa.json`, and the previous build's pieces are kept for pages still open on it. No third-party tile service; refresh with `pipeline basemap --force` (monthly is plenty).

Before a public launch: review `docs/data-licensing.md`, then put Cloudflare in front (see [cdn.md](cdn.md)).

## Making the site public

The Cloud Run service is public (`web_public = true`); the site bucket stays private (`site_public = false`). The public address is https://medical-costs.usefulailab.org: Cloudflare in front of the Cloud Run service, through a Cloud Run domain mapping (`custom_domain`). The full setup is in [cdn.md](cdn.md).

## Costs

At Chicago scale everything is well under $1/month: about 2 GB staged + 0.4 GB site output in Standard storage. At US scale the estimate is ~55 GB staged + ~30 GB site output (see `pipeline estimate`), about $2/month storage plus egress when the site serves traffic.
