# Copy for AI

A small row on the page lets a person take what they are looking at to the AI chat they use and ask questions about it. It has a **Copy for AI** button, **Ask Claude / ChatGPT / Grok / Perplexity** links, and a "See what's copied" box showing the exact text. It is the lab's shared feature ("Take it to your AI"), limited here to views whose data is small. The map covers about a billion price rows, so a whole search can be far too big to copy.

The site sends nothing anywhere. The text is built in the browser from data the page has already loaded: no new request, no server, pipeline, CDN or Cloud Run change. The Ask links open the AI's own site, where its terms apply. The person still sends the message themselves.

## Which views get it

| View | Button | What's copied | Size |
| --- | --- | --- | --- |
| **One hospital, one procedure** (the hospital card) | yes (built) | The card's numbers, as the summary below lists them | about 2–6 KB |
| **One procedure across the listed hospitals** (the list under the search) | yes (built) | The summary's counts and statistics, then the 25 cheapest listed hospitals | about 4–7 KB |
| One hospital, every procedure ("hospital page") | no (proposal) | Needs data the page doesn't have | — |
| A procedure across a whole state or the country, uncapped | no | Too big: hundreds of hospitals, each with dozens of insurer rates | — |
| The procedure list, the FAQ, the map with nothing searched | no | No prices to copy | — |

### 1. One hospital, one procedure (built)

This is the card that opens when you click a hospital. The copied text contains:

- What the page shows: the procedure (our own label, plus the code number for a code search), the hospital, its address and CMS ID, and the page's link with `card=` so it reopens the card.
- The price shown under the current insurance choice, with the bills it adds up, the best/typical/worst-case spread, and which fees are estimated.
- Quality ratings (CMS Care Compare) and what the service doesn't include.
- One row per bill: the code, typical insurer rate, the middle-80% range and number of rates, cash price, list price, and Medicare's average payment.
- Rates by insurer for each bill, lowest first, **at most 40** (the page shows them all; a few hospitals list more than 100).
- The source date and the hospital's price-file link, then the caveats, a suggested question, and "say so rather than guessing".

### 2. One procedure across the listed hospitals (built)

This covers the hospitals in the list, which come from the ZIP and distance, or the state, plus the Hospital box. It does not use the map's visible area. The list is what the page's link restores exactly, while the visible area depends on screen size. The list is also already loaded and ranked, so copying it costs nothing. The copied text contains:

- The procedure, the area (`within 25 miles of ZIP 60614`, `in Illinois`, a hospital-name filter), the price shown (insurance choice, best/worst case), and the page link.
- Counts: how many publish a complete price, a partial one, no dollar price under this filter, or nothing. Then the lowest, middle (median), highest and middle-half prices, computed the same way as the summary above the list, so the numbers match.
- A table of the **25 cheapest** listed hospitals with a price: rank, name, city, price (≈ when a fee is estimated), the bills included (for services billed in pieces), cash price (or the insurer rate when Cash is selected), miles (with a ZIP), CMS and patient-experience stars, and CMS ID. The table's title gives the count shown and the total ("The 25 cheapest of 214…"), and the page link follows for the rest.
- Sources and their dates, caveats, a question, and the instruction.

Sites that share their hospital's price file (emergency departments, clinics) are left out of counts and the table, as they are in the summary, so nothing is counted twice.

### Size limits

| Limit | Value | Why |
| --- | --- | --- |
| Hospitals in a list | 25 (`AI_LIST_ROWS`) | The cheapest are what people ask about. The rest are one click away on the page. |
| Insurer rates per bill | 40 (`AI_INSURER_ROWS`) | Keeps a big hospital system's card readable. |
| Whole text | 20,000 characters (`AI_TEXT_MAX`) | Safe for any chat box. If a text is still longer, rows are dropped from the end of the biggest table until it fits. The title then says how many of how many are shown. |
| Data inside an Ask link | 6,000 characters of link (`AI_URL_MAX`) | Longer links get cut by some services. A longer text puts a short prompt in the link instead: "I've copied the data and will paste it in my next message". Clicking the link copies the data first, and the note under the buttons says so. |

Prices are rounded the way the page rounds them: whole dollars, with cents under $10.

### What's not copied, and why

- **The hospital's own description of a code** (`hospital_label`). It is often the AMA's CPT wording (docs/data-licensing.md). The text uses our own label from `config/services.yaml` and the code number, as the page does in its titles.
- **Personal data.** The page has no personal inputs (no income, copay or usage), and the ZIP, procedure and insurer are already in the page's link by design. So there is no "Include my numbers" choice, and the Ask links can carry the text.
- **The base map and the full open dataset.** Neither fits, and neither is needed to answer questions about a view.

## Example: one hospital, one procedure

Vaginal birth near ZIP 60614, Humboldt Park Health card, typical insurer rate (local build, December 2026; 2,900 characters, so the Ask links carry it whole):

```text
Medical Cost Map (medical-costs.usefulailab.org): the price of "Vaginal birth" at Humboldt Park Health. Page: https://medical-costs.usefulailab.org/#s=vaginal-birth&zip=60614&card=140206

Address: 1044 N Francisco Ave, Chicago, IL 60622. CMS ID 140206.
Typical insurer rate: $7,806 (hospital fee + doctor's fee).
What insurers paid over the past year: best case $7,595, typical $7,806, worst case $7,806.
Quality (CMS Care Compare): CMS overall rating 1/5; Patient experience rating 1/5; Safety vs. national rate: No different.
May be billed separately: Anesthesia (epidural), Newborn care, Prenatal visits unless billed as 59400
Hospital fee: 4 insurer rates are per day and not shown in the range.

Bill by bill:
| Bill | Code | Typical insurer rate | Insurers pay (middle 80%, number of rates) | Cash price (no insurance) | Hospital list price (rarely paid) | Medicare paid, average |
| --- | --- | --- | --- | --- | --- | --- |
| Hospital fee | Vaginal birth hospital stay, no complications, MS-DRG 807 | $6,051 | $4,718–$6,354 (14) | $3,201 | $11,433 | — |
| Doctor's fee | Doctor's fee: vaginal delivery only, CPT 59409 | $1,755 | $1,457–$2,993 (17) | $822 | $2,935 | — |

Rates by insurer, hospital fee (all 9, lowest first):
| Insurer | Plan type | Rate |
| --- | --- | --- |
| Blue Cross Blue Shield | Medicare Advantage | $4,329 |
| Humana | Employer or individual plan | $5,628 |
| Aetna | Employer or individual plan | $6,051 |
… (6 more rows)

Rates by insurer, doctor's fee (all 9, lowest first):
… (9 rows)

Source: the hospital's price file, published 2026-09-29. File: https://apps.para-hcfs.com/PTT/FinalLinks/Reports.aspx?dbName=dbNorwegian&type=CDMWithoutLabel&fileType=CSV
Quality data: CMS Care Compare.
These are prices hospitals publish (list prices, cash prices and rates agreed with insurers), not anyone's bill: what a person pays depends on their deductible, copay or coinsurance, and doctors may bill separately.
"Typical insurer rate" is the middle of the rates the hospital has agreed with insurers, not what one particular plan pays.

Question: Is this a reasonable price for this, and what should I ask the hospital before I go?
Please answer from this data. If something isn't in it, say so rather than guessing.
```

(Rows marked … are shortened here only; the copied text has them all.)

## Example: one procedure across the listed hospitals

Vaginal birth within 25 miles of ZIP 60614, typical insurer rate (local build; 5,100 characters, so the Ask links carry the short "I'll paste it next" prompt and copy the data on click):

```text
Medical Cost Map (medical-costs.usefulailab.org): hospital prices for "Vaginal birth", within 25 miles of ZIP 60614. Price shown: Typical insurer rate. Page: https://medical-costs.usefulailab.org/#s=vaginal-birth&zip=60614

Hospitals in this search: 41 publish a complete price (every bill), 2 list it with no dollar price under this filter, 7 publish nothing for it.
Across the 41 prices: lowest $7,778, middle (median) $10,379, highest $15,734; the middle half are $9,060–$11,745.
≈ marks a total that includes a fee we estimated, because the hospital's file leaves it out (doctors often bill separately).
A + after a figure in the comparison column means the hospital publishes it for only some of the bills, so the full amount is higher.

The 25 cheapest of 40 hospitals listed with a price:
| # | Hospital | City | Price | Bills included | Cash price | Miles | CMS stars | Patient stars | CMS ID |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Ascension Alexian Brothers | Elk Grove Village, IL | ≈$7,778 | hospital fee + doctor's fee (est.) | — | 19.8 | 3/5 | 2/5 | 140258 |
| 2 | St Bernard Hospital | Chicago, IL | ≈$7,792 | hospital fee (est.) + doctor's fee | — | 10.0 | 1/5 | — | 140103 |
| 3 | Humboldt Park Health | Chicago, IL | $7,806 | hospital fee + doctor's fee | $4,023 | 3.1 | 1/5 | 1/5 | 140206 |
| 4 | Northwest Community Hospital 1 | Arlington Heights, IL | ≈$7,835 | hospital fee + doctor's fee (est.) | — | 20.3 | 4/5 | 2/5 | 140252 |
| 5 | Elmhurst Memorial Hospital | Elmhurst, IL | ≈$8,255 | hospital fee + doctor's fee (est.) | — | 15.4 | 3/5 | 3/5 | 140200 |
… (rows 6–25)
The rest are on the page: https://medical-costs.usefulailab.org/#s=vaginal-birth&zip=60614

Source: each hospital's own price file, which federal law requires it to publish (published 2025-01-01 – 2026-10-14); star ratings from CMS Care Compare.
These are prices hospitals publish (list prices, cash prices and rates agreed with insurers), not anyone's bill: what a person pays depends on their deductible, copay or coinsurance, and doctors may bill separately.
"Typical insurer rate" is the middle of the rates the hospital has agreed with insurers, not what one particular plan pays.

Question: Which of these hospitals look like good value, and what should I ask before booking?
Please answer from this data. If something isn't in it, say so rather than guessing.
```

The counts (41) and the statistics come from every hospital in range, the same as the summary on the page. The table (40) has only the hospitals the list shows. Here one hospital is hidden by the facility-type filter.

## Not built: needs pipeline or hosting changes

These stay as proposals. Each would need new published files or build steps, and the owner's go-ahead.

1. **A hospital summary across procedures** ("what does this hospital charge for the 70 shoppable services?"). The page loads prices one procedure at a time, by ZIP prefix, so it never has a hospital's whole list. It would need a small per-hospital file from `pipeline build`: one line per catalog service with typical, cash and the national median, about 5 KB per hospital. Copy for AI would then read that one file. That is a new request and a new published file, so `pack.py`, `storage.py` and the cache rules have to agree first.
2. **A state or national summary for a procedure** (for journalists and researchers): counts and percentiles by state or ZIP3 rather than per hospital. It needs a pre-aggregated table from `build` (the same bucketing that CONTEXT.md's zoom-level aggregation item would need). It is small once built, but it doesn't exist yet.
3. **A link to download the rows behind a view as CSV**, for people who want more than 25 hospitals in their AI tool. This is the open dataset's job (`rates/`). It should be a link to a published file, not something the page assembles.

Screenshots: `docs/screenshots/ai-copy-list.jpg` (the row under the summary, with "See what's copied" open) and `docs/screenshots/ai-copy-card.jpg` (the row in a hospital card, after Copy for AI). The local preview has no base map, so the map is blank.

## Code

- `web/app.js`, "Copy for AI" section: `aiText`, `aiLinks` and `aiMoney` are pure text builders. `aiListView` and `aiCardView` collect from what `render()` and `openCard()` already computed. `aiBox` is the row. The strings are in `STRINGS.en.ai` and `STRINGS.es.ai`.
- The page keeps its search in the URL **hash** (`#s=…&zip=…`), not query parameters (`writeHash`/`hashParams`). The copied link is the same address.
- The builders are in `app.js` rather than a new script because `push` stamps only `app.js` and `styles.css` with `?v=`, and an unstamped script could mismatch for a minute during a deploy.
- Tests: `node --test tests/ai_copy.test.mjs` covers rounding, the size cap, the row limit and the 6,000-character link rule, and checks that every string exists in English and Spanish. CI runs it in the "Page scripts parse" job.
