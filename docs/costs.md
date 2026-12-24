# What it costs to finish and run: all 50 states, one year

An estimate, made December 2026, for running the full site: every state, prices refreshed once a month, with modest traffic, served through Cloudflare's free plan in front of the Cloud Run service ([cdn.md](cdn.md)). The same numbers are shown on the project's page at usefulailab.org, and the one-year funding goal comes from them.

It covers running costs, plus the one-time cost of finishing the build with AI coding help. **It does not include anyone's time.**

## Result

| Item | Per month | One year |
| --- | --- | --- |
| Monthly price update (cloud machine for about 2 days) | $7 | $84 |
| Storage (site files, working data, backups) | $3 | $36 |
| Refilling the CDN after each update | $8 | $96 |
| Serving visitors through the CDN (Cloudflare free plan) | $0 | $0 |
| **Running total** | **$18** | **$216** |
| First full national run (once) | | $20 |
| AI matching everyday words to billing codes (once) | | $20 |
| AI coding help while building the rest: Claude Pro plan for 2 months (once) | | $40 |
| Subtotal | | $296 |
| Margin for error (25%) | | $74 |
| **Estimated total** | | **$370** |
| **Funding goal, one year (rounded up)** | | **$400** |

## While in beta (until funded)

Prices are refreshed **4 times a year** (January, April, July, October), on the owner's Mac rather than the cloud machine. That costs about **$15 a year**: storage about $11, CDN refills about $3, upload requests under $1. The table above is the funded plan, with monthly refreshes; switch to it once the project is funded. The reminder is the `price-update` item in `refresh.yml`.

## Building the rest (one time)

Measured from git history and the Claude Code session logs for this repo:

| | So far | Still to build (estimate) |
| --- | --- | --- |
| Time | about 50 active hours over 10 working days, Sep 23 to Oct 20, 2026; 67 commits, about 18,000 lines | about 100 hours over 2 months, part-time |
| AI tokens | about 1.05 billion, 98% of them cached re-reads of the code and conversation (Claude Sonnet 5 and 5.5) | about 2 billion |
| Value at pay-as-you-go API prices | about $175–200 | about $400 |
| Actual cost | covered by a Claude Pro plan ($20 a month) | the Pro plan for 2 months, $40 |

**What's left to build:**
- All 50 states, and reviewing each state's quality flags.
- Wait-time and quality signals: finding public sources, adding them to the pipeline, and showing them next to prices.
- Searching in everyday words, in English and Spanish.
- Testing with 10–15 people.
- The public CDN setup, and getting ready for launch.

That's roughly twice the work done so far, at about the same pace (about 5 hours a working day).

**How the tokens were counted:** each logged response's token usage, counted once per response. Priced at Claude Sonnet 5.5 rates ($2 per million input tokens, $10 per million output, $2.50–4 per million for cache writes, $0.10 per million for cache reads).

Pro plan limits can stretch the calendar time, not the cost. If the work hits the limits often, the Max plan costs $100 a month.

## Assumptions and working

**Scale.** The early version covers 5 states (Illinois, Ohio, Florida, California, Pennsylvania), about 30% of the US population. Measured in December 2026: site files 7.9 GB (6.6 GB of price packs, 1.5 GB of base map), working data 6.3 GB. Scaled to the whole country, and in line with `pipeline estimate`: about 30 GB of site files and 55 GB of working data. A full run downloads about 2 TB of hospital files.

**Monthly price update: $7.** One run a month on the pipeline VM ([pipeline-vm.md](pipeline-vm.md)), assumed to take 2 days:
- e2-standard-8 Spot at about $0.08 an hour × 48 hours = $3.84
- 400 GB balanced disk at $0.10 per GB-month, for 48 of 730 hours = $2.63
- Downloads from hospitals and traffic to buckets in the same region are free.

If a full run takes longer, or Spot machines keep being stopped, a standard machine costs about $0.27 an hour, roughly 3× as much. That is the biggest unknown here.

**Storage: $3.** About 140 GB in Standard storage at $0.020 per GB-month:
- 30 GB of site files
- 25 GB for the previous build's packs, kept for pages still open on it
- 55 GB of working data
- about 30 GB of overwritten versions, which are kept for 14 days

The bucket operations from `push` add only pennies.

**Refilling the CDN: $8.** Most price packs change every month and are published under new names, so Cloudflare fetches the new files from Cloud Run. Google bills that at internet egress rates, about $0.12/GB; Cloud Run's own charges for these requests fall inside its free allowance. The estimate assumes 30–100 GB a month (each file about once, more where Cloudflare drops rarely used files and fetches them again), about $8 in the middle. It could be close to $0: Google's free tier may cover the first 100 GB a month, and traffic to Cloudflare may get Google's lower CDN Interconnect rate (about $0.04/GB). Neither is confirmed for Cloud Run.

**Serving visitors: $0.** "Modest traffic" here means 50,000 visits a month. One visit loads about 10 MB of map tiles and pieces of price files, so 500 GB a month in total. Cloudflare's free plan doesn't charge for traffic, wherever visitors are.
- More visitors barely change the cost: the refill depends on how much data changes each month, not on how many people visit.
- The page and small index files are re-checked with Cloud Run every 60 seconds. With Cloudflare's Smart Tiered Caching (free) that is under 0.5 million requests a month at any traffic, inside Cloud Run's free allowance. Without it, millions of visits a month could cost about $40–60 a month.

**First full national run: $20.** The first run downloads and parses every hospital in all 50 states from scratch. Assumed to take about 5 days on the same machine. Later runs re-read only files that changed.

**Matching everyday words to billing codes: $20, once.** The planned search turns phrases like "having a baby" into billing codes. That matching is worked out ahead of time, during a build, not on every search: about 2,000 common phrases at a few thousand tokens each with a capable Claude model, then kept. New phrases are added in later monthly runs for pennies.

**Margin for error: $89.** 25% on the subtotal. It covers the estimate being off (everything is scaled up from 5 states, and nobody has timed a full national run yet), as well as re-runs after a failed quality check, busy months and price changes.

## Not included

- **The domain (usefulailab.org):** about $11 a year, shared by every project on the site.
- **People's time:** building, reviewing quality flags, and answering corrections.
- **Wait-time and quality data:** planned from public sources and built in the same monthly run, so very little extra cost is expected. If a source charges for its data, this estimate changes.
- **Live AI in search:** calling an AI model on every search would be a new cost per visitor. The plan avoids that by working matches out ahead of time (above).

## Prices used

- Google Cloud (us-central1): Spot e2-standard-8, balanced persistent disk, Standard storage, internet egress.
- Cloudflare: free plan (no charge for traffic; caches files up to 512 MB).
- Cloud Run: free monthly allowance (2 million requests, 180,000 vCPU-seconds).
- Anthropic: Claude Pro plan at $20 a month; Claude Sonnet 5.5 API prices for the token values and the one-time matching.

Check them again before quoting these numbers anywhere. They change.
