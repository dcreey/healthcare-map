# Medical Cost Map — data pipeline

**Live: [medical-costs.usefulailab.org](https://medical-costs.usefulailab.org)** · Part of [Useful AI Lab](https://usefulailab.org/projects/medical-cost-map) · [Data quality & coverage](docs/qa-summary.md) · [Report a mistake](https://github.com/dcreey/healthcare-map/issues/new?template=mistake.yml)

Turns hospital price transparency files into a static, queryable dataset. See `CONTEXT.md` for the product.

```sh
mise install                                        # Python 3.13 + uv
mise exec -- uv run pipeline pull                   # restore staged data from GCS (fresh machine)
mise exec -- uv run pipeline all --metro chicago    # one region: hospitals, discover, ingest, medicare, then a national build
mise exec -- uv run pipeline push                   # upload staged data + site output to GCS (refused unless QA passed on this build)
mise exec -- uv run pipeline refresh                # the monthly run: every region, end to end, QA, then publish
mise exec -- uv run pipeline qa                     # error checks on the latest build (runs by itself after every ingest/build)
mise exec -- uv run pipeline estimate --metro chicago  # storage estimate per state / US
```

`hospitals`/`discover`/`ingest`/`medicare` collect one region (`--metro`, a `config/metros/*.yaml` config) at a time; `quality`/`build`/`basemap` run nationwide, over every region collected so far (`staged/*/`), so the site is always one unified dataset rather than a picker of separate regions.

The website is in `web/` (static; reads the JSON in `data/out/data/`). It's live at https://medical-costs.usefulailab.org (Cloudflare in front of Cloud Run; see `docs/cdn.md`).

Cloud resources (GCS buckets, Cloud Run, service accounts) are managed with Terraform; see [docs/infrastructure.md](docs/infrastructure.md). What we can publish (CPT codes are AMA-copyrighted) is in [docs/data-licensing.md](docs/data-licensing.md). Hospital data-quality findings and coverage metrics are documented in [docs/data-quality.md](docs/data-quality.md) and [docs/qa-summary.md](docs/qa-summary.md).

| Step | What it does | Output |
| --- | --- | --- |
| `hospitals` | CMS hospital list for the region, geocoded (Census, then OpenStreetMap) | `data/staged/{metro}/hospitals.parquet` |
| `discover` | Reads each domain's `cms-hpt.txt`, peeks at each price file's header, matches files to hospitals by address; then searches the web for the site of every hospital still without a file (`pipeline/locate.py`) and reads what it finds | `mrf_index.parquet`, `mrf_listing.parquet`, `config/located.yaml` |
| `ingest` | Downloads each file, parses CSV (tall/wide) or JSON to one schema, deletes the download; skips unchanged files | `charges/{file_id}.parquet` + `.meta.json` |
| `medicare` | What Medicare actually paid each hospital per inpatient DRG (CMS, public) | `data/staged/_national/medicare_inpatient.parquet` |
| `quality` | CMS Care Compare quality signals (HCAHPS patient experience, safety composite, hip/knee complications) | `data/staged/_national/quality.parquet` |
| `sites` | Reads the sites each price file's header says it covers (other campuses, emergency, urgent care, clinics, behavioral and rehab units...), geocodes them, and notes the name each hospital's own file uses | `data/staged/_national/sites.parquet` |
| `basemap` | Self-hosted map tiles nationwide (PMTiles extract of OpenStreetMap via Protomaps), fonts and icons | `data/out/_basemap/` |
| `build` | Unions every staged region (deduped by hospital and by source file), normalizes code types and payers, aggregates per code and per service, packs prices by 3-digit ZIP prefix | `rates/{file_id}.parquet` per region (open dataset), `data/out/{data,pack,manifest}` (static site) |

**Monthly refresh.** `pipeline refresh` runs everything for every region in `config/metros/`: CMS hospital list, discovery
(configured sites, then the web search for hospitals without a price file), ingest of the files that changed (twice, the
second pass retries failed downloads; a file that still fails keeps its last good rows, marked stale), Medicare, quality,
sites, build, QA, and, only if QA has no NEW flag, publish. It exits 1 and publishes nothing when QA finds something to
review (`data/qa/report.md`: fix the cause, or record the flag in `config/qa_known.yaml` with its DQ entry via
`pipeline qa --record-new`). Only one memory-heavy run goes at a time (`pipeline/resources.py`); memory is a share of RAM.
**Adding a state.** Copy a `config/metros/*.yaml`, set `id`, `counties`, `hospital_types`, and list any big health-system
domains you know (optional: hospitals without a listed site are searched for automatically), then run `pipeline refresh`.

Config lives in `config/`:
- `located.yaml`: websites and direct price-file links the web search found (written by `discover`, committed, safe to edit)
- `qa_known.yaml`: flags `pipeline qa` has seen and a person has reviewed, each with its DQ entry
- `metros/{metro}.yaml`: counties, hospital types, health-system domains, hospitals CMS's list omits (`extra_hospitals`), and manual fixes for hospitals' own data errors (each commented)
- `services.yaml`: plain-language services, the codes that count as the same service, and our own label for each code; `reviewed: true` only after a person checks it
- `site_kinds.yaml`: which kinds of site (clinic, emergency department...) make sense for each service or code, so the map only shows relevant ones by default
- `payers.yaml`: regex rules mapping raw payer/plan names to an insurer and product line

Static output: `data/out/data/` has `index.json` (services), `codes.json` (every priced code), `hospitals.json`, `zip3.json`, `qa.json` (nationwide coverage and per-hospital QA flags); `data/out/pack/` holds the prices, packed per 3-digit ZIP prefix into ~64 MB part files (`cpt`, `hcpcs`, `core`) that the browser reads by byte range, plus metadata files (description, category and where each code's slices are); `data/out/manifest/packs.json` lists the files that make up the current build (see `pipeline/pack.py`). The site only fetches hospitals near what's being searched, instead of one nationwide file. Every number is a published price or a median/min/max of published prices. Per-diem rates are counted but excluded from headline statistics.

Set `DATA_ROOT` to move data elsewhere (e.g. a mounted bucket).
