# Medical Cost Map — data pipeline

Turns hospital price transparency files into a static, queryable dataset. See `CONTEXT.md` for the product.

```sh
mise install                                        # Python 3.13 + uv
mise exec -- uv run pipeline pull                   # restore staged data from GCS (fresh machine)
mise exec -- uv run pipeline all --metro chicago    # one region: hospitals, discover, ingest, medicare, then a national build
mise exec -- uv run pipeline push                   # upload staged data + site output to GCS
mise exec -- uv run pipeline estimate --metro chicago  # storage estimate per state / US
```

`hospitals`/`discover`/`ingest`/`medicare` collect one region (`--metro`, a `config/metros/*.yaml` config) at a time; `quality`/`build`/`basemap` run nationwide, over every region collected so far (`staged/*/`), so the site is always one unified dataset rather than a picker of separate regions.

The website is in `web/` (static; reads the JSON in `data/out/data/`). A private version runs on Cloud Run: `mise exec -- gcloud run services proxy web --region us-central1 --port 8080`, then open http://localhost:8080.

Cloud resources (GCS buckets, Cloud Run, service accounts) are managed with Terraform; see [docs/infrastructure.md](docs/infrastructure.md). What we can publish (CPT codes are AMA-copyrighted) is in [docs/data-licensing.md](docs/data-licensing.md).

| Step | What it does | Output |
| --- | --- | --- |
| `hospitals` | CMS hospital list for the region, geocoded (Census, then OpenStreetMap) | `data/staged/{metro}/hospitals.parquet` |
| `discover` | Reads each domain's `cms-hpt.txt`, peeks at each price file's header, matches files to hospitals by address | `mrf_index.parquet`, `mrf_listing.parquet` |
| `ingest` | Downloads each file, parses CSV (tall/wide) or JSON to one schema, deletes the download; skips unchanged files | `charges/{file_id}.parquet` + `.meta.json` |
| `medicare` | What Medicare actually paid each hospital per inpatient DRG (CMS, public) | `data/staged/_national/medicare_inpatient.parquet` |
| `quality` | CMS Care Compare quality signals (HCAHPS patient experience, safety composite, hip/knee complications) | `data/staged/_national/quality.parquet` |
| `sites` | Reads the sites each price file's header says it covers (other campuses, emergency, urgent care, clinics, behavioral and rehab units...), geocodes them, and notes the name each hospital's own file uses | `data/staged/_national/sites.parquet` |
| `basemap` | Self-hosted map tiles nationwide (PMTiles extract of OpenStreetMap via Protomaps), fonts and icons | `data/out/_basemap/` |
| `build` | Unions every staged region (deduped by hospital and by source file), normalizes code types and payers, aggregates per code and per service, packs prices by 3-digit ZIP prefix | `rates/{file_id}.parquet` per region (open dataset), `data/out/{data,pack,manifest}` (static site) |

Config lives in `config/`:
- `metros/{metro}.yaml`: counties, hospital types, health-system domains, hospitals CMS's list omits (`extra_hospitals`), and manual fixes for hospitals' own data errors (each commented)
- `services.yaml`: plain-language services, the codes that count as the same service, and our own label for each code; `reviewed: true` only after a person checks it
- `site_kinds.yaml`: which kinds of site (clinic, emergency department...) make sense for each service or code, so the map only shows relevant ones by default
- `payers.yaml`: regex rules mapping raw payer/plan names to an insurer and product line

Static output: `data/out/data/` has `index.json` (services), `codes.json` (every priced code), `hospitals.json`, `zip3.json`; `data/out/pack/` holds the prices, packed per 3-digit ZIP prefix into ~64 MB part files (`cpt`, `hcpcs`, `core`) that the browser reads by byte range, plus metadata files (description, category and where each code's slices are); `data/out/manifest/packs.json` lists the files that make up the current build (see `pipeline/pack.py`). The site only fetches hospitals near what's being searched, instead of one nationwide file. Every number is a published price or a median/min/max of published prices. Per-diem rates are counted but excluded from headline statistics.

Set `DATA_ROOT` to move data elsewhere (e.g. a mounted bucket).
