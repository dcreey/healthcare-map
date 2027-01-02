# What it costs to run at scale and finish coverage: all 50 states, one year

An estimate, updated January 2027 (after the 2026-12-30 50-state launch: 3,529 of 4,514 hospitals live), for running the full site at scale with monthly price refreshes and filling in the remaining 985 missing or blocked hospitals, served through Cloudflare in front of Cloud Run ([cdn.md](cdn.md)). The same numbers are shown on the project's page at usefulailab.org, and the one-year funding goal comes from them.

It covers running costs at scale, plus the one-time AI coding help to track down the remaining missing hospitals. **It does not include anyone's time.**

## Result

| Item | Per month | One year |
| --- | --- | --- |
| Monthly price update across all 50 states (cloud machine for about 2 days) | $7 | $84 |
| Storing the site, price packs, and working data | $3 | $36 |
| Refilling the CDN after each monthly update | $8 | $96 |
| Serving high traffic at scale (CDN and Cloud Run headroom beyond free tiers) | $5 | $60 |
| **Running total** | **$23** | **$276** |
| Filling in the remaining 985 missing or blocked hospitals (Claude Pro plan, 2 months) | | $40 |
| Subtotal | | $316 |
| Margin for error (25%) | | $79 |
| **Estimated total** | | **$395** |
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
- Filling in the remaining 985 missing or blocked hospitals (independent rural hospitals, non-standard CSVs, and outreach for bot-blocked health systems).
- Wait-time and additional quality signals: finding public sources, adding them to the pipeline, and showing them next to prices.
- Testing with real patients in English and Spanish.
- Moving quarterly local updates to automated monthly cloud refreshes.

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

**Serving high traffic at scale: $5/month headroom.** Modest traffic (about 50,000 visits a month, ~500 GB) is free on Cloudflare's free plan with Smart Tiered Caching keeping Cloud Run under 0.5M requests/month. The $5/month allowance covers Cloud Run / egress overage if the site spikes sharply after press or social sharing.

**Filling in the remaining 985 missing or blocked hospitals: $40 (once).** Two months of Claude Pro to add parser support for non-standard hospital files, locate missing independent rural hospitals, and maintain per-system overrides.

**Margin for error: $79.** 25% on the subtotal for re-runs after failed quality checks, busy months, and price changes.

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
