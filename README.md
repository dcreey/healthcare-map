# Medical Cost Map — data pipeline

Turns hospital price transparency files into a static, queryable dataset. See `CONTEXT.md` for the product.

```sh
mise install                                        # Python 3.13 + uv
mise exec -- uv run pipeline pull                   # restore staged data from GCS (fresh machine)
mise exec -- uv run pipeline all --metro chicago    # hospitals, discover, ingest, medicare, build
mise exec -- uv run pipeline push                   # upload staged data + site output to GCS
mise exec -- uv run pipeline estimate               # storage estimate per state / US
```

The website is in `web/` (static; reads the JSON in `data/out/{metro}/`). A private version runs on Cloud Run: `mise exec -- gcloud run services proxy web --region us-central1 --port 8080`, then open http://localhost:8080.

Cloud resources (GCS buckets, Cloud Run, service accounts) are managed with Terraform; see [docs/infrastructure.md](docs/infrastructure.md). What we can publish (CPT codes are AMA-copyrighted) is in [docs/data-licensing.md](docs/data-licensing.md).

| Step | What it does | Output |
| --- | --- | --- |
| `hospitals` | CMS hospital list for the metro, geocoded (Census, then OpenStreetMap) | `data/staged/{metro}/hospitals.parquet` |
| `discover` | Reads each domain's `cms-hpt.txt`, peeks at each price file's header, matches files to hospitals by address | `mrf_index.parquet`, `mrf_listing.parquet` |
| `ingest` | Downloads each file, parses CSV (tall/wide) or JSON to one schema, deletes the download; skips unchanged files | `charges/{file_id}.parquet` + `.meta.json` |
| `medicare` | What Medicare actually paid each hospital per inpatient DRG (CMS, public) | `data/staged/_national/medicare_inpatient.parquet` |
| `basemap` | Self-hosted map tiles (PMTiles extract of OpenStreetMap via Protomaps), fonts and icons | `data/out/_basemap/` |
| `build` | Normalizes code types and payers, explodes codes, aggregates per code and per service | `rates/{file_id}.parquet` (open dataset), `data/out/{metro}/*.json` (static site) |

Config lives in `config/`:
- `metros/{metro}.yaml`: counties, hospital types, health-system domains, and manual fixes for hospitals' own data errors (each commented)
- `services.yaml`: plain-language services, the codes that count as the same service, and our own label for each code; `reviewed: true` only after a person checks it
- `payers.yaml`: regex rules mapping raw payer/plan names to an insurer and product line

Static output (`data/out/{metro}/`): `index.json` (services), `codes.json` (every priced code), `hospitals.json`, `code/{TYPE}/{code}.json`, `service/{id}.json`. Every number is a published price or a median/min/max of published prices. Per-diem rates are counted but excluded from headline statistics.

Set `DATA_ROOT` to move data elsewhere (e.g. a mounted bucket).
