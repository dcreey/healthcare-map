# Public site: medical-costs.usefulailab.org through Bunny CDN

The public site is the site bucket (`healthcare-mapping-prod-site`) served through a [bunny.net](https://bunny.net) pull zone. The Cloud Run service stays as it is, for private previews.

Visitors → Bunny CDN (caches at the edge) → `https://storage.googleapis.com/healthcare-mapping-prod-site/...`

## Why Bunny

The lowest cost we found that isn't Cloudflare, with no monthly fee:

| Option | Fixed cost | Per GB served |
| --- | --- | --- |
| **Bunny CDN, Standard network** | none (prepaid credit) | $0.01 North America and Europe, $0.03 Asia, $0.045 South America |
| Google Cloud CDN | ~$18/month for the load balancer | ~$0.08 |
| Firebase Hosting → Cloud Run | none | first 10 GB free, then $0.15 |
| Serving straight from the bucket | none | ~$0.12 (Cloud Storage internet egress) |

Bunny also fully supports HTTP range requests, which the map depends on (the base map pieces `basemap/usa-*.bin` and the `pack/*.bin` price files are read in small ranges).

Google only bills when Bunny fetches a file it doesn't have yet (a cache fill), at Cloud Storage's internet egress rate. Packs are named by content hash and cached for a year, so each one is fetched about once per Bunny region.

## One-time setup

### 1. Make the site bucket readable

Bunny reads the bucket anonymously. In `infra/terraform`, create a `terraform.tfvars` containing `site_public = true`, then plan and apply (see [infrastructure.md](infrastructure.md)). This gives `allUsers` read access to the **site bucket only**; raw, staged and models stay private.

Review [data-licensing.md](data-licensing.md) first. This step makes the published data public.

Anyone who learns the bucket name can also download straight from Google, which skips the CDN and is billed at Google's rate. The $50 budget alert covers this.

### 2. Create the pull zone (bunny.net dashboard)

1. **CDN → Add Pull Zone**
   - Name: `medical-costs` (gives `medical-costs.b-cdn.net`)
   - Origin URL: `https://storage.googleapis.com/healthcare-mapping-prod-site`
   - Tier: **Standard**
   - Pricing zones: all on. To keep costs down you can turn off the expensive zones (Middle East & Africa, South America); visitors there are then served from the nearest enabled zone.
2. **Origin**
   - **Forward Host Header: off.** Google needs `Host: storage.googleapis.com`; with it on, every request fails.
3. **Caching → General**
   - Cache expiration time: **Respect origin Cache-Control**. `pipeline push` sets it per file (see `pipeline/storage.py`).
   - **Smart Cache: off.** It never caches JSON, which is most of the data.
   - Browser cache expiration: **match server cache expiration**.
   - Turn on **Optimize for large object delivery** (labelled "Optimize for video delivery" in some places). It caches the base map pieces and the price packs in chunks, so a range request doesn't pull a whole file.
4. **Caching → Compression:** make sure gzip/Brotli compression is on. The bucket stores files uncompressed, and the JSON shrinks by about 80%.
5. **Edge rules**
   - **Home page.**
     - Action: *Change Origin URL* to `https://storage.googleapis.com/healthcare-mapping-prod-site/index.html`
     - Condition: *Request URL* matches `https://medical-costs.usefulailab.org/` and `https://medical-costs.b-cdn.net/`
     - The bucket has no "index page" setting, so without this rule `/` returns an error.
     - If `/` still errors after the step 7 checks, use a *Redirect* to `/index.html` instead.
   - No cache-time rules are needed: `push` sets every file's caching (see "After each `pipeline push`").
6. **Hostnames:**
   - Add `medical-costs.usefulailab.org`.
   - After the DNS record below resolves, click **Activate SSL** (free certificate) and turn on **Force SSL**.

### 3. DNS (Porkbun)

| Type | Host | Answer |
| --- | --- | --- |
| CNAME | `medical-costs` | `medical-costs.b-cdn.net` |

### 4. Check it

```sh
curl -sI https://medical-costs.usefulailab.org/ | head -5                    # 200, text/html
curl -sI https://medical-costs.usefulailab.org/data/index.json | grep -i -E 'cache-control|cdn-cache'
curl -s -r 0-99 -o /dev/null -w '%{http_code}\n' https://medical-costs.usefulailab.org/basemap/$(curl -s https://medical-costs.usefulailab.org/basemap/usa.json | jq -r '.parts[0]')   # 206
```

Run the second command twice. The second response should show `CDN-Cache: HIT`.

## After each `pipeline push`

**Purge the CDN cache.** A purge is free (in Bunny: **Purge Cache** on the pull zone).

`push` sets two kinds of caching (`MAX_FILE`, `FOREVER` and `LONG` in `pipeline/storage.py`; `web/_config/nginx.conf` sets the same for the Cloud Run service):

| Files | Cache-Control | Edge | Browser |
| --- | --- | --- | --- |
| Content-named: `pack/`, `basemap/tiles/` | `public, max-age=31536000, immutable` | 1 year | 1 year |
| Everything else: page, app, `data/`, `manifest/`, `basemap/usa.json`, map fonts and icons | `public, max-age=300, s-maxage=31536000` | 1 year, until purged | 5 minutes |

So the CDN keeps everything until you purge it, and visitors see a new release at most 5 minutes after the purge. Content-named files never need purging: a new build has new names, and the previous build's packs and base map pieces stay for pages still open on it.

## Costs

Cache fills are billed by Google at Cloud Storage's internet egress rate; edge traffic is billed by Bunny at $0.01/GB in North America and Europe. Example: 1,000 visitors a month, each loading ~20 MB of map tiles and prices, is 20 GB, which is **about $0.20 a month** from Bunny, plus a few GB of cache fills from Google. Bunny is prepaid: add credit and it is drawn down.
