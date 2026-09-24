# Medical Cost Map — Project Context

Sep 23, 2026 · @Someone

## Summary

A free website that shows what medical care costs on a map, from region to city down to a single hospital. People search in everyday words ("having a baby," "mammogram") and see prices at a glance. It uses only public data: prices hospitals and insurers are required to publish, plus public CMS and Medicare datasets. The goal is that anyone, of any income or background, understands it immediately.

## Problem

Medical prices are now public, but ordinary people still can't use them. Federal rules require hospitals (since 2021) and insurers (since 2022) to publish their prices in machine-readable files ([PayerPrice](https://payerprice.com/resource-hub/price-transparency-tools)). Those files are huge, code-based and inconsistent.

- **Mostly industry uses it.** Health systems and insurers use the data in contract negotiations far more than patients use it to shop ([NPR, Feb 2026](https://www.npr.org/2026/02/10/nx-s1-5704792/health-care-price-transparency-data)).
- **Prices vary wildly.** One insurer's rates for a complex knee or hip replacement in Dallas ranged from $19,599 to $102,369 across hospitals ([Congressional Research Service](https://www.congress.gov/crs-product/R48570)).
- **Compliance is uneven.** About 65% of the 100 largest US hospitals were found clearly noncompliant, though compliance is rising ([Hilltop Institute](https://hilltopinstitute.org/our-work/price-transparency/)).
- **Everything is in codes.** People think in "having a baby," not CPT or DRG codes.

## Who it's for

Everyone who pays for care, at every income level, with no account or medical knowledge needed.

| Person | What they need |
| --- | --- |
| Uninsured or low-income | Cash prices, the cheapest nearby option, and a pointer to hospital financial assistance and Medicaid |
| Insured, middle income | Their insurer's rate at each hospital, and which hospitals are cheaper for the same service |
| Higher income | Quick comparison of options and a sense of what is fair |
| Journalists, researchers, advocates | Regional patterns at a glance, and open data to reuse |

The site should work on an older phone with a slow connection, in plain English and Spanish.

## Core experience

One search box, one map, one answer card. A person types what they need, and the map shows prices by region, then city, then hospital as they zoom in.

```mermaid
flowchart LR
  A[Type a need<br/>"having a baby"] --> B[Pick a match<br/>vaginal or C-section]
  B --> C[Optional: insurer<br/>or no insurance]
  C --> D[Map: region to city<br/>to hospital]
  D --> E[Hospital card<br/>price range + details]
```

- **Map:** regions shaded from cheaper to pricier, so patterns show at a glance. Zooming reveals cities, then hospital pins with a typical price.
- **Filters:** insurer (or cash price), and distance from a zip code.
- **Hospital card:** the price range, cash price if published, what is included, what may be billed separately (doctor, anesthesia, newborn care), and the date the data was published.
- **Plain language throughout:** "Most rates here are $8,000–$12,000," not raw codes or statistics.

## Data sources

All data is public and legally required to be published. No crowdsourced bills in this version.

| Source | What it contains | Notes |
| --- | --- | --- |
| Hospital price transparency files (2021 rule) | Gross charges, rates negotiated with each insurer, discounted cash prices, min and max charges | Posted on each hospital's website; quality and format vary ([Hilltop](https://hilltopinstitute.org/our-work/price-transparency/)) |
| Hospital shoppable-services displays | Consumer-friendly prices for at least 300 common services | Good starting list of what people shop for ([AHA](https://www.aha.org/fact-sheets/2026-06-05-fact-sheet-hospital-price-transparency-current-landscape-and-better-path-forward)) |
| Insurer Transparency in Coverage files (2022 rule) | In-network rates and out-of-network allowed amounts | Very large files; cross-checks hospital data |
| CMS / Medicare public datasets | Medicare payment rates, hospital directory data | Benchmark for "fair" prices; hospital names and locations for the map |
| File aggregators, e.g. hospitalpricingfiles.org | Links to hospital files | Saves finding each file manually |

CMS is currently asking for input on making hospital price data more standardized and comparable, so formats may change ([CMS](https://www.cms.gov/priorities/key-initiatives/hospital-price-transparency)).

## Plain-language search

An LLM translates everyday words into billing codes, but never produces a price. Every number on the site comes from published data.

- **Mapped in advance:** a one-time job maps the common shoppable services to plain names, synonyms and Spanish terms ("having a baby," "giving birth," "tener un bebé" → the delivery codes). Stored as a lookup table, so most searches cost nothing to run.
- **LLM only for unusual searches:** it picks the closest mapped service, or asks one clarifying question (vaginal birth or planned C-section?).
- **Bundles, not single codes:** childbirth or a surgery is several codes and often several bills. Group them into one "service" and show what the hospital price does and does not cover.
- **Human review:** each mapping is checked once by a person before it goes live, since a wrong mapping shows wrong prices.

## Competitive landscape

Consumer price search already exists, most notably Turquoise Health's free tool. The opening is a regional, at-a-glance map that is fully open and simpler to read.

| Player | What it does | Gap this project could fill |
| --- | --- | --- |
| [Turquoise Health (patients)](https://turquoise.health/patients) | Search a procedure, add insurance, see nearby provider prices; no signup; beta with limited services | Search-first, not a regional map; data is a commercial product |
| [Turquoise Consumer Pricing API](https://turquoise.health/api/docs/) | Personalized estimates for AI assistants and care apps | Could be a data partner later rather than a competitor |
| [CMS conversational AI pledge](https://www.cms.gov/health-tech-ecosystem/early-adopters/conversational-ai-assistants) | Anthropic, Google, OpenAI, Microsoft AI, UnitedHealth Group, Zocdoc and others pledged patient-facing AI assistants | Price answers will likely appear inside chat apps; a map view is different |
| Insurer cost tools | Required personalized estimates for members | Only covers one insurer; no cross-hospital view |
| FAIR Health consumer tools | Estimated cost ranges by area | Not hospital-level negotiated rates |
| [ClearHealthCosts](https://clearhealthcosts.com/terms-of-use/) | Crowdsourced prices plus curated data, journalism-led | Data is CC BY-NC-ND, so it can't be reused without permission |
| B2B platforms (Trilliant, PayerPrice) | Rate intelligence for hospitals and insurers | Not built for patients |

## Principles

- **Public data only.** Every price traces back to a published file, with its source and date shown.
- **Numbers from data, never from AI.** The LLM translates words; it does not estimate prices.
- **Free and no login** to search or read anything.
- **Minimal cost to run.** Pre-built static pages on free hosting, data processed in batches, AI used only for unusual searches.
- **Accessible by default.** Mobile-first, lightweight pages, plain language, English and Spanish, screen-reader friendly (WCAG).
- **Open.** Publish the cleaned dataset under an open license so others can reuse it.

## Risks and open questions

- **Messy, incomplete data.** Some hospitals publish little or inconsistent data. Show gaps honestly rather than guessing.
- **Published rates are not what people pay.** A negotiated rate is not the patient's bill after deductibles and coinsurance. The site must say so clearly.
- **Separate bills.** Doctor, anesthesia and newborn fees may not appear in hospital files.
- **Crowded, fast-moving space.** Turquoise and large AI companies are working on consumer price answers now.
- **Changing formats.** CMS rules and file formats are still evolving.
- **Processing cost.** Insurer files are very large; full coverage may be expensive to process.

Open questions:

- [ ] Show negotiated rates by insurer, or only cash prices and overall ranges at first?
- [ ] Build our own data pipeline, or license cleaned data?
- [ ] Which region to launch in first?

## MVP scope and next steps

Start with one metro and a handful of services, and make that one map excellent before expanding.

- **Region:** one metro area, e.g. Chicago.
- **Services:** 5–10 common shoppable services, e.g. vaginal birth, C-section, screening mammogram, MRI, colonoscopy.
- **Data:** hospital price files for that metro only, plus Medicare rates as a benchmark.
- **Features:** plain-language search, map from region to hospital, hospital cards, English and Spanish.

Next steps:

- [ ] Collect hospital price files for the launch metro and check their quality
- [ ] Map the chosen services to codes and plain-language names
- [ ] Sketch the map and hospital card on mobile
- [ ] Show a prototype to 10–15 people and watch whether they understand it at a glance
- [ ] **Zoom-level aggregation on the map.** Zoomed out, show area-level price bands (min/median/max, color-coded) instead of individual pins; only reveal per-hospital pins past a zoom threshold. Needs pre-aggregated buckets at build time (site is static, no live query) — likely a grid or H3 bucketing pass in `pipeline/build.py`, plus a MapLibre layer switch by zoom in `web/app.js`. Tabled 2026-09-23 pending other feedback.

## Sources

- [PayerPrice: price transparency tools](https://payerprice.com/resource-hub/price-transparency-tools)
- [NPR: hospitals are posting prices, mostly industry uses them](https://www.npr.org/2026/02/10/nx-s1-5704792/health-care-price-transparency-data)
- [Congressional Research Service: price transparency data challenges](https://www.congress.gov/crs-product/R48570)
- [Hilltop Institute: price transparency research](https://hilltopinstitute.org/our-work/price-transparency/)
- [AHA: hospital price transparency fact sheet](https://www.aha.org/fact-sheets/2026-06-05-fact-sheet-hospital-price-transparency-current-landscape-and-better-path-forward)
- [CMS: hospital price transparency](https://www.cms.gov/priorities/key-initiatives/hospital-price-transparency)
- [Turquoise Health for patients](https://turquoise.health/patients)
- [Turquoise Consumer Pricing API docs](https://turquoise.health/api/docs/)
- [CMS conversational AI assistants pledge](https://www.cms.gov/health-tech-ecosystem/early-adopters/conversational-ai-assistants)
- [ClearHealthCosts terms of use](https://clearhealthcosts.com/terms-of-use/)
