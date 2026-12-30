# Data quality: errors in hospitals' own price files

Hospital price files are written by the hospitals, with little validation. This document is the register of what
is wrong in them, how we found it, how much it affects us, and what the pipeline does about it. **Keep it
updated**: every new kind of error goes in as a new entry (next free `DQ-nn`), and the review process at the
bottom says how to find them cheaply.

Last updated: 2026-12-30. Live nationwide scorecard and per-state coverage are auto-generated in [docs/qa-summary.md](qa-summary.md) on every `pipeline qa` run and published to the site at `data/qa.json`.

Status key: **handled** = the build deals with it. **written** = the rule is in the code but has not run on a full
build yet. **open** = known, not yet dealt with. **source** = an error we can only report, not correct.

| ID | What is wrong | Where | Status |
|---|---|---|---|
| [DQ-01](#dq-01) | Cash price column just repeats the list price | 344+ hospitals nationwide (Pana, Vista East, ...) | handled |
| [DQ-02](#dq-02) | Doctor's (professional) row is the only "hospital" rate | Pana, and 9% of popular-code groups | handled |
| [DQ-03](#dq-03) | Facility and professional rows blended in one price | whole data set, all codes | handled |
| [DQ-04](#dq-04) | Rows with no billing class; doctor/hospital split only in the description or notes | about a third of rows; Wyandot, URMC (`| professional` in notes) | open |
| [DQ-05](#dq-05) | `999999999` or `$0.01` placeholder amounts in `median_amount`, or `>100×` gross medians | Evanston, Wyandot, Baystate (`$0.01`), Trinity Grand Haven (`$51,937` on `$108` visit) | handled (`IMPLAUSIBLE_MEDIAN`) |
| [DQ-06](#dq-06) | Medicare multipliers, DRG weights, or fractions in the dollar column (incl. `gross IS NULL`) | 1,500+ hospitals nationwide (Ohio State, Trinity Health, DMC/Tenet, Brookdale, ...) | handled (`IMPLAUSIBLE_DOLLAR`) |
| [DQ-07](#dq-07) | Absurd dollar rates (over 100× the list price, or ≥$1M on a CPT code) | 80+ hospitals (Mercy, Heywood `$2,468` on `$22` venipuncture, Hackensack, ...) | handled (`IMPLAUSIBLE_DOLLAR`) |
| [DQ-08](#dq-08) | Cash price only as a "Self Pay" payer row, no cash column | MacNeal and others | handled |
| [DQ-09](#dq-09) | Plan with no payer name | Northwest Health Porter (18,699 rows, plan "NODE ChampVA") | open |
| [DQ-10](#dq-10) | The same code listed twice with wildly different prices | Wyandot (`PR` vs `PBB` rows) | source |
| [DQ-11](#dq-11) | Duplicate rows | Vista East (x3), Evanston (x2), most files | handled |
| [DQ-12](#dq-12) | Cash price above list price | 16 hospitals, 66,949 rows | open |
| [DQ-13](#dq-13) | Dollar rate more than 5x the list price | 162 hospitals, 1.09M rows | open |
| [DQ-14](#dq-14) | Percent-of-charges rates with no dollar amount | millions of rows nationwide | open |
| [DQ-15](#dq-15) | Header lists places that are not hospitals, other states, repeated names | Blessing, St. John's, UH, ... | handled |
| [DQ-16](#dq-16) | Wrong address or ZIP in the file header | Valley West, Alton, Aurora Kenosha, Proctor, Springfield | handled |
| [DQ-17](#dq-17) | Files that fail to download or parse | PARA 403s, Akamai/Radware bot walls, Hudson 429s, non-standard CSVs | open (flagged on site) |
| [DQ-18](#dq-18) | Encoding and format variants | Ohio State (not UTF-8), `code | 1` headers, zipped CSV, CSV fallback | handled |
| [DQ-19](#dq-19) | HTML entities in the hospital's own wording | `D&amp;C` | handled |
| [DQ-20](#dq-20) | `setting` ("inpatient", "outpatient", "both") used loosely | 19% of rows say "both" | handled |
| [DQ-21](#dq-21) | One code on several chargemaster lines with different prices, blended into one | 214+ hospitals | mitigated (pooled range shown) |
| [DQ-22](#dq-22) | Encounter-level or case rates listed against a single item code | ~700 hospitals flagged on 2+ anchors or ≥20× on one | open (flagged on site) |
| [DQ-23](#dq-23) | List price missing on most rows | ~640 hospitals nationwide | open (flagged on site) |
| [DQ-24](#dq-24) | Hospitals with no price file found | ~870 of ~4,600 hospitals nationwide (see [qa-summary.md](qa-summary.md)) | open |
| [DQ-25](#dq-25) | Percentages (`53.56`, `100`) and DRG weights (`0.65`, `0.78`) in `negotiated_dollar` | Elmore, Dorminy, Jasper Memorial, Aurelia Osborn Fox, SUNY Downstate, Trinity Health | handled (`IMPLAUSIBLE_DOLLAR`) |
| [DQ-26](#dq-26) | 5-digit CPT/HCPCS codes in `DRG` columns truncated to 3-digit `MS-DRG`s | Otto Kaiser (`87118` → `MS-DRG 871`), Memorial (`450235`), and others | handled (`RATES_SQL`) |
| [DQ-27](#dq-27) | Non-MRF `.model.json` matched, `modifiers='NULL'/'NA'` QA drift, CPTs labeled `CDM` | UNC Health ×5 (`.model.json`), KU Health ×4 + Straith (`NULL`/`NA`), Exceptional ×5 (`CDM`) | handled / open |

## DQ-01
**Cash price column repeats the list price.** `standard_charge | discounted_cash` equals `standard_charge | gross` on
every row. Pana: all 10,063 rows. In total 38 of 266 hospitals (14%) with at least 30 comparable rows do this on 95% or
more of rows; the other 222 give a real discount (cash is below list on 87% of all rows, never above).
Evidence: Pana's raw row for CPT 27130 reads `gross 10283, discounted_cash 10283` (file: `370602326_Pana-Community-Hospital-Association_standardcharges.csv`, line 158).
Checked for a hidden real cash price: none of the 38 has a self-pay-style payer or plan row, and their payer-less rows
carry no dollar amounts.
Handling: `CASH_SAME_AS_LIST` in `pipeline/build.py` publishes these hospitals with a list price only (no cash price),
leaves them out of the cash comparison and the cash estimate, and the card explains why (`cash_is_list`).

## DQ-02
**A professional row is the only rate, and we showed it as the hospital fee.** Pana's one insurer rate for CPT 27130
($1,424.45, Humana Medicare Advantage, "Fee Schedule") has `billing_class = professional`, so it is a doctor's fee. We
had published it as the hospital's outpatient hip-replacement fee.
Scale: on 18 popular codes, 9% of (file, code, setting) groups hold both facility and professional rates and 7% hold
only professional ones.
Handling: see DQ-03. Pana's hospital fee is now absent (then estimated, and labelled as an estimate).

## DQ-03
**Facility and professional bills were averaged together.** `billing_class` was read from every file and never used.
Hip replacement, outpatient: facility rows median about $13,386 (2,855 rows), professional rows about $1,016 (10,470
rows). A hospital listing both got a blended median.
Handling: `billing` is part of the aggregation key. A hospital bill takes facility and unlabeled rows; a doctor's fee
takes professional rows first, and any other row only if its code is not some service's hospital bill (knee, hip and
prostate use the same CPT for both bills, so there only a professional row counts). See `billing_rule` in `build.py`.
Code pages have a Hospital fee / Doctor's fee switch.

## DQ-04
**No billing class.** About a third of rows (105.96M of 442M) have no `billing_class`. Some hospitals also label
doctor-type codes "facility" (births lose 38% of hospitals' doctor fees if those are excluded). Wyandot has no
billing_class column at all and tells the bills apart only in the description (`WMHC PR ...` is probably professional,
`WMHC PBB ...` the hospital's provider-based billing).
Status: open. Unlabeled rows are treated as hospital bills, and as a doctor's fee only where nothing can be blended.
Idea: classify from description cues (`PR`, `PRO`, `PHYS`, `PBB`, `FACILITY`) per hospital, once reviewed.

## DQ-05
**Placeholder amounts.** Evanston's wide-format CSV fills `estimated_amount|<payer>|<plan>` with `999999999` when the
item has no list price to apply a percentage to (163,934 cells; raw row: "Bone Anchor", Blue Cross 53.5%,
estimated_amount 999999999). We read the placeholder as a rate: published as the highest rate, and each counted as a
rate (HCPCS C1713 shows 208,272 "rates"). 18,268 rows across 326 codes. Wyandot has the same in 50,638 rows.
`pipeline qa` count (2026-10-16, CPT/HCPCS/DRG rows with a well-formed code, one file per hospital): 57,924 rows at 2 hospitals,
Evanston 9,134 (all priced nothing: no fallback median) and Wyandot 48,790 (85% of its rows). The 163,934 above counts
cells of every kind, including non-public codes.
Status: written (`SENTINEL_AMOUNT`: a run of nines of 99,999,999 or more is "no data").

## DQ-06
**Multipliers and fractions in the dollar column.** Ohio State's "fee schedule" rows put a multiplier of the Medicare
rate in `negotiated_dollar` (1.05, 1.08, 2.07; the note beside one says "214.80% of Medicare") next to real dollar
amounts ($216.93, $2,005.59). Other hospitals put a fraction of billed charges (0.62) there. `pipeline qa` count on public
codes (dollar under $10 on a list price over 20x): 1,468,217 rows at 165 hospitals, 148 of them with at least 100 rows; the
share is highest at Methodist Northlake (17.5%), Magruder (10.2%), Wood County (7.7%) and Ohio State (7.6%). (The earlier
2.56M rows at 239 hospitals counted every row between $0 and $1, any code.) On 20 popular codes, removing the sub-$10 rows moves the published median by more than
10% in about 1 in 60 hospital-code groups (Ohio State CT: $795 published, $922 without).
Status: written (`IMPLAUSIBLE_DOLLAR`: a dollar under $10 on an item listed at more than 20x that is not a price).

## DQ-07
**Absurd dollar rates.** Mercy Medical Center lists $1,791,901.44 (payer MMO, "Fee Schedule", "Per Service Unit Rate")
for CPT 0076T, listed at $2,228. About 13,000 rows at Mercy are $1M or more, across thousands of codes; 50,256 rows at
148 hospitals overall (some, such as transplants, may be real).
`pipeline qa` count on public codes: 22,790 rows at 61 hospitals. It also found Mercy's rows with *no* list price at all
($4,036,081 on a knee replacement and a delivery), which the 100x rule cannot see: a CPT code at $1M or more is now
implausible by itself (HCPCS exempt, a few gene therapies cost that). Status: built (`IMPLAUSIBLE_DOLLAR`).

## DQ-08
**Cash price only as a payer row.** MacNeal has no `discounted_cash` values; its "Self Pay" payer rows (246,666 rows,
median $125 against a $647 list price) are the only cash price. 11 hospitals have standalone Self Pay / Self-Pay rows;
at the other 10 they agree with the cash column. They had been feeding the "out-of-state or unlisted plan" line.
Handling: a payer named exactly "Self Pay" or "Uninsured" is the cash price where the cash column is empty
(`SELF_PAY_RE`, `cash_src = self_pay`), and no longer the out-of-network line.

## DQ-09
**Plan with no payer name.** Northwest Health Porter has 18,699 dollar-priced rows with a blank payer and plan "NODE
ChampVA". Not a cash price. Status: open (rows are kept; the insurer is classified from the plan text only).

## DQ-10
**The same code twice with different prices.** Wyandot lists CPT 27130 as `WMHC PR TOTAL HIP ARTHROPLASTY` (setting
Both, $6,757 gross, $5,878 insurer) and `WMHC PBB TOTAL HIP ARTHROPLASTY` (Outpatient, $405 gross, $353 insurer). A
$353 hospital price for a hip replacement is not believable. Status: source (we publish the PBB / Outpatient row).

## DQ-11
**Duplicate rows.** Vista East repeats each payer row three times, Evanston twice (one per setting block). Handling:
`select distinct` when the rates are built.

## DQ-12
**Cash above list price.** 66,949 rows at 16 hospitals. Not investigated. Status: open.

## DQ-13
**Dollar rate more than 5x the list price.** 1.09M rows at 162 hospitals. Probably mostly real (case rates and bundled
codes priced per procedure while the list price is per line), so only the 100x rule in DQ-07 applies. Status: open.

## DQ-14
**Percent-of-charges with no dollar amount.** Rates quoted only as a percentage of billed charges (and no
`median_amount`) price nothing today. The CMS definition is exact (percent x the item's list price), so these could be
computed. Status: open.

## DQ-15
**File headers list more than hospitals.** One file's `location_name` list can hold clinics, hospice, home care,
other-state offices (Blessing lists about 45, some in Missouri and Texas), the same name at a dozen addresses ("Blessing
Hospital", "St. John's Hospital"), and bed types ("(ACU)", "(SWG)", "Swing Bed Unit"). Handling: `pipeline/sites.py`
classifies each place, drops bed types, labels repeated names by street, and keeps only our states.

## DQ-16
**Wrong address or ZIP in the header.** Valley West (1302 vs CMS 1301 N Main), Alton Memorial (ZIP 62202, hospital is
in 62002), Aurora Medical Center Kenosha (ZIP 53027 vs 53142), Carle Proctor (61354 vs 61614), Springfield Memorial (PO
box ZIP 62781). Handling: `mrf_overrides` in `config/metros/*.yaml`, each commented. CMS's hospital names are also
stale after rebrands; the file's own name is used where it clearly refers to the same hospital (`sites.py`).

## DQ-17
**Files we cannot read.** Silver Cross (HTTP 403), Saint Anthony (non-standard column layout), Marianjoy (a 229 MB
download that hung once). Status: open; see `pipeline ingest` output for the current list.
Added 2026-10-19: 15 hospitals have a price file we cannot read: Geisinger x6 (Radware captcha page instead of the file), and Cottage x4, PIH x3, Enloe, Torrance Memorial (an "Access Denied" page at `/app/files/public/`; Contra Costa answers 403 from Akamai). They need hand-supplied files (`pipeline manual`). Sharon Regional (a file-name line above the header) and Heritage Valley Sewickley (dropped connection) parse after fixes.


## DQ-18
**Encoding and format variants.** Ohio State's CSV is not valid UTF-8 (byte 0xA0); headers are written `code | 1` as
well as `code|1`; some CSVs are zipped; some columns are `Standard_Charge|Gross` in mixed case; wide CSVs put one
column group per payer. Handling: the parsers normalise headers and decode leniently.

## DQ-19
**HTML entities in descriptions.** `VAGINAL DELIVERY ... D&amp;C`. Handling: decoded when shown (`plainText`).

## DQ-20
**`setting` is loose.** 19.1% of rows say `both` (a charge that applies in either setting); only 12 rows are blank. 26% of
hospital-code pairs have rows in more than one setting. Handling: setting is part of the key; an exact-setting row
beats a `both` row; services are split into hospital-stay and outpatient versions.

## DQ-21
**One code, several chargemaster lines, different prices.** A hospital can list the same CPT on more than one line
(a CDM line and a "LOCAL CASE-nnnn" bundle, or one per department), each with its own list price, cash price and
payer rates. Northwestern Memorial, CPT 45378 (colonoscopy): line `CASE-45378` has list $6,195.14, cash $4,336.60,
insurer median $2,828; line `PX-75000101` has list $3,607, cash $2,524.90, median $1,739. We publish list $6,195.14 and
cash $4,336.60 (one line) with a typical insurer rate of $2,338 (a blend of both). CPT 99283 (ER level 3) is the same
at Northwestern ($1,924 and $2,501.50 list). Scale, on 20 popular codes: 1,074 of 5,963 (file, code, setting) groups,
at 214 hospitals, have list prices more than 25% apart (median spread 2.8x); the line identity is lost after parsing
(only the description survives).
Why there are several lines (a chargemaster lists *charge codes*, many of which map to one CPT). From the hand checks and
a sweep of 1,074 multi-line groups on 20 popular codes:
- *Same payers, different price level.* 86% of groups have mostly the same payers on every line (1% share none); for one
  payer the rate differs by a median 2.1x between lines, and in 63% of groups the rate ratio tracks the list-price
  ratio (percent-of-charges contracts: the payer pays X% of that line's list price).
- *Doctor's component vs the procedure.* 29% of groups contain a line that looks professional (`- PC`, `PBB`, billing
  class professional; Graham's CT lines are $94 `- PC`, $481 and $2,517). Setting those aside resolves 279 of the 1,074.
- *Whole-visit bundle vs single procedure.* Northwestern's `CASE-45378` (notes "Re-evaluated ... Cases: 4651", derived
  from claim history) vs `PX-75000101` ("APC grouping ... No contract line matched"): same description, same revenue
  code 0750, list $6,195 vs $3,607.
- *Variants and departments* sharing one CPT (bilateral, supplies, a specific device, emergency vs clinic, campus).
- *Lines with no payment history* ("No services performed during 12-month lookback").
Descriptions are identical across lines in only 27% of groups; billing class differs in 16%, notes in 28%.

*What the remaining 426 groups (after setting professional lines aside) are.* In 341 the descriptions differ, but mostly in
wording (a department prefix, "Collection Venous Blood" vs "Nv Accumetrics Blood Collect") rather than in the service.
After reading each description for the five things a code can leave open (one side or both, with or without contrast,
complete or limited, screening or diagnostic, 2D or 3D), only 10 of 361 multi-price groups on the 20 codes split on any
of them (61 of 65 groups that name two such values are CPT 77067 mammograms). In 63 the description is identical and
only a price-schedule tag in the notes differs ("HB GLR PRICE" $280 vs "AH HB GLR OUTREACH PRICE" $37); in 21 nothing
visible differs. Splitting a code into variants by description therefore covers about 1 to 3% of groups.
*Nationwide sweep for other codes with the same detail* (all CPT/HCPCS, 8.5M distinct lines): 2,437 groups at 207 codes
split on contrast (68 codes: MRA/MRI, a few CT), side (109), screening vs diagnostic (28) or complete vs limited (13);
the biggest are MRA abdomen 74185, MRA chest 71555, MRA pelvis 72198, 73725, 72159, 77067, 93308. Most of the other
122k multi-price CPT groups are one code standing for many different laboratory tests (83516, 87798, 80307, 81479:
immunoassay, probe, drug screen, unlisted molecular), where the differing words are the analytes (hepatitis, IgG,
Mayo/ARUP/LabCorp send-out); supply and drug HCPCS differ by size and strength. Neither has a keyword that separates
them, so they stay pooled.
*Versions (2026-10-16).* For CPT codes outside 80000-89999, a dimension that a hospital's own lines disagree on
(`VARIANT_DIMS` in build.py: contrast, side, extent, purpose) gives that hospital an extra record per version
(`variant`, e.g. "with contrast"); the roll-up is always published too. The code page has a Version picker (hash
`v=`), hospitals that don't list the chosen version separately are not shown. Example, MRA abdomen 74185 outpatient:
pooled most prices $732-$1,830; with contrast only $1,613-$2,399.
*What we publish for the pooled figure.* The code's roll-up is pooled over every line and plan: the median, and the
10th to 90th percentile of what insurers pay (`neg_p10`, `neg_p90`), plus the lowest and highest list price and the
number of distinct list prices when a hospital has several (`gross_lo`, `gross_hi`, `gross_levels`). The card shows both
and says the lines may be different services. Step still open: keep the charge code, code type and revenue code at the
next full re-ingest, which would separate the 21 groups with nothing visible.
What we keep after parsing: description, notes, billing class, list price. What we drop and could keep (it is in the
raw rows): the internal charge code and its type (`CASE-`, `PX-`, `LOCAL`, `CDM`), the revenue code (department;
0960-0989 are professional fees, a machine-readable doctor-vs-hospital signal that does not depend on billing_class),
and drug units. Keeping them needs a re-ingest.
Status: open. Plan: (1) now, without re-ingest: set apart lines that are professional (description cues, billing class);
(2) merge the remaining lines per line first, then take the median of line medians (so a line with more rows does not
dominate), do the same for list and cash prices, and publish the low and high across lines ("N price levels, $a to $b");
(3) at the next re-ingest, keep `line_code`, `line_code_type` and `revenue_code` and classify each line (professional,
case-rate bundle, department) from them.

## DQ-22
**Encounter-level or case rates listed against a single item code.** Found by `pipeline qa`'s anchor comparison. OSF Saint
Francis and Saint Anthony list Humana "fee schedule" rows of $4,983 and $8,334 for CPT 99213 (an office visit; list price
$261) and about $2,500 for an EKG (93000, peers $40). Mount Carmel Saint Ann's lists an outpatient "case rate" of
$3,563 against a $95 metabolic panel (CPT 80053); Mount Carmel East shows $11,661 for a blood count (85025, peers $27).
Anderson Hospital's visit codes reach $50,000. The file puts a whole-encounter rate on whichever item code was billed.
51 hospitals are off by 5x or more on at least two of 29 anchor codes (or by 20x on one); 15 have a top rate over 50x
the typical on an anchor (mostly venipuncture, CPT 36415). Some are real (Stroger and Provident are 5 to 10x below peers
on many codes), so the check flags and a person decides. Status: open; `config/qa_known.yaml` lists them as reviewed-pending.
Added 2026-10-19: Patients' Hospital of Redding repeats one contracted case rate on every item line (8,068 rows, 17.3%, "Amount indicated represents the case rate contracted with payor"), so a blood typing shows $7,773. Sutter hospitals' outpatient prices for CT and robotic prostatectomy sit 5 to 8 times the California median; their lines are real negotiated charges, not parse errors (checked against raw rows). QA now compares each hospital with the median of its own state: one national median flagged whole regions.

## DQ-23
**List price missing on most rows.** 81 hospitals with at least 1,000 public-code rows have no standard charge on more than
half of them (OSF Saint Katharine 93%, SSM St. Mary's 90%, UChicago Medicine AdventHealth La Grange 94%); mostly percent-of-charges
or fee-schedule files that give a rate but no gross. The checks that compare a rate with the list price (DQ-06, DQ-07) cannot
run on those rows. Status: open.

## DQ-24
**Hospitals with no price file.** 283 of 345 hospitals in Illinois, Ohio and the Chicago metro have a working price-file link; 62 do
not (2026-10-16 count). Discovery works from a hand-seeded list of 135 hospital-system websites (`domains:` in
`config/metros/*.yaml`): fetch `/cms-hpt.txt`, read each listed file's header, match it to a CMS hospital by street address and ZIP,
else a strict name match. So a hospital is missed when:
- *Its website is not on the list* (about 56 of the 62; mostly independent and critical-access hospitals such as Memorial of
  Carthage, Herrin, Wooster Community, Knox Community). None of the 135 domains' files mentions them either (no file in any
  listing carries their name or ZIP).
- *The file is found but the match fails* (Mercy Health Kings Mills: file says ZIP 45050, CMS says 45040; Crystal Clinic
  Orthopaedic: the file lists a different site). The matcher needs the same ZIP; fix with a per-hospital override.
- *The domain was added after the last `discover` run* (Grand Lake Health System, Southwest General: their `cms-hpt.txt` is
  reachable now).
- *The domain has no `cms-hpt.txt`* (Humboldt Park Health and UI Health return 404; South Shore Hospital's site serves a page
  of 160 KB, not the file; Christ Hospital serves HTML) or the site blocks us.
- *The download fails* (5: Firelands x2 and Silver Cross answer 403 to a script; Saint Anthony's file has a non-standard layout; the
  rest drop the connection). Four more hospitals show earlier data because their latest download failed (QA flag `STALE_DATA`).
2026-10-19, Florida, California and Pennsylvania added (QA reviewed, all flags recorded in `config/qa_known.yaml`): price files
found for 176 of 182 Florida, 283 of 324 California and 132 of 153 Pennsylvania hospitals; 274 and 126 parse to prices in the two
newest states. What found most of them, beyond the seeded system domains: Kaiser's per-hospital file addresses
(`pipeline/sources.py`), TPAFS's 2022 link list (kept only where the file's own header names the hospital and it is under 18
months old), Overture places of any health category within 1.5 km, HIFLD Open's hospital websites, Wikidata's official-website
property, and DoltHub's 2021 chargemaster URLs. Still missing in California: 41 with no file, 9 whose file answers 403
(Cottage, PIH, Enloe, Torrance Memorial, Contra Costa; the sites share one access-denied front end).
Status: open.

## DQ-25
**Percentages and DRG weights in `negotiated_dollar`, including when `gross` is missing.** Found in the 50-state hand audit (2026-12-30):
- *Percentages in the dollar column:* Jasper Memorial (`111303`) puts `53.56` and `62.4` in `negotiated_dollar` with `methodology = 'percent of total billed charges'` and `negotiated_percentage = NULL` against a `$1,346.50` CT scan (`CPT 70486`). Elmore Community (`010097`) and Dorminy (`110073`) put `95` or `100` in `negotiated_dollar` on `MS-DRG 871` with notes `"100% OF MEDICARE DRG"` — hiding a valid `$16,060.80` `median_amount`. Aurelia Osborn Fox (`330085`) lists `$31.01` on a `$32,673` `MS-DRG 871`.
- *Multipliers when `gross IS NULL`:* Trinity Health (`160069` MercyOne Dubuque, `150076` St Joseph Plymouth) and DMC/Tenet Michigan (`230104` Harper University, `230277` Huron Valley-Sinai) omit `gross` while placing `$0.22–$9.72` multipliers or DRG weights in `negotiated_dollar` alongside `$11,000–$39,000` `cash`/`max` charges. The original `IMPLAUSIBLE_DOLLAR` only checked `gross`, letting ~1.89M rows across 347 flagged hospitals slip through.
Handling: `IMPLAUSIBLE_DOLLAR` in `pipeline/build.py` now compares `< $10` rates against `coalesce(gross, cash)` (and `< $5` against `max >= $500` when both are null), rejects `<= $100` percentages on non-HCPCS `percent of total billed charges` rows where `negotiated_percentage IS NULL` and list/cash > `15×`, rejects all inpatient `MS-DRG`/`APR-DRG` rates `<= $100`, and lowers the `> 100× gross` cap to `$2,000` on non-HCPCS rows with `gross >= $10` (catching `$2,468` on `$22` venipunctures without touching `$0.01`/`$1.00` placeholder list prices). `IMPLAUSIBLE_MEDIAN` applies parallel guards to `median_amount` (`<= $0.05` placeholders like Baystate's `$0.01`, DRGs `<= $100`, and non-HCPCS `> 100× gross` medians like Trinity Grand Haven's `$51,936.78` on `$108` CPT 99213).

## DQ-26
**5-digit CPT/HCPCS codes in `DRG` columns truncated to 3-digit `MS-DRG`s.** Found in the 50-state hand audit (2026-12-30): Otto Kaiser Memorial (`451364`), Memorial Hospital (`450235`), and several other hospitals place 5-digit CPT/HCPCS codes (e.g., `87118`, `A4649`, `82525`) inside a column labeled `DRG`. `RATES_SQL` previously ran `regexp_extract(raw_code, '([0-9]{1,3})', 1)`, silently truncating `87118` (a $49 microbiology culture) to `MS-DRG 871` (sepsis, ~$15,000).
Handling: `RATES_SQL` now requires `regexp_full_match(t.raw_code, '^\D*[0-9]{1,3}\D*$')` before normalizing an `MS-DRG` code; longer numeric strings are left intact and rejected by `WELL_FORMED_CODE`.

## DQ-27
**Discovery and QA-filter edge cases.** Found in the 50-state hand audit (2026-12-30):
- *Adobe AEM `.model.json` matched as MRF:* 5 UNC Health hospitals (`340041`, `340060`, `340061`, `340114`, `341311`) matched `standard-charges.model.json`. Fixed by adding `\.model\.json` to `_WEB_APP_DATA` in `pipeline/discover.py`.
- *`modifiers = 'NULL'` / `'NA'` drift:* University of Kansas Health System (`170040`, `170049`, `170109`, `170191`) writes literal `'NULL'` and Straith (`230071`) writes `'NA'` in `modifiers`. `build.py` already treated them as unmodified, but `qa.py` still filtered `modifiers = ''`, causing 5 false `ZERO_ROWS` flags. Fixed by sharing `build.UNMODIFIED_SQL`.
- *CPTs labeled as `CDM`:* 5 Exceptional Community Hospitals (`030152`, `030154`, `030155`, `030196`, `370247`) label 2,415 CPT/HCPCS codes as `code_type = 'CDM'`. Left as `ZERO_ROWS` (source error) rather than guessing `CDM` vs `CPT`.

## Verification log
Dated checks of our numbers against the hospitals' own files. Add a line whenever a file is checked by hand.

| Date | Hospital and file | Result |
|---|---|---|
| 2026-10-16 | Pana (CSV, 2.3 MB), CPT 27130 | Wrong: a professional row published as the hospital fee (DQ-02); cash equals list (DQ-01). Fixed. |
| 2026-10-16 | Vista East (CSV, 4.2 MB), CPT 70486 | Matches. Cash equals list (DQ-01). Insurer $115 to $649 (Medicare-based). |
| 2026-10-16 | Wyandot (CSV, 11 MB), CPT 27130 | Matches; source unreliable (DQ-10, DQ-05). |
| 2026-10-16 | Evanston (CSV, 161 MB), CPT 70486, C1713 | Matches for 70486; C1713 shows the 999999999 placeholder (DQ-05). |
| 2026-10-16 | Ohio State (CSV, 497 MB), CPT 70486 | Multipliers read as dollars (DQ-06). |
| 2026-10-16 | Mercy (CSV, 1.87M lines), CPT 0076T | Source error copied (DQ-07). |
| 2026-10-16 | Northwestern Memorial (JSON, 5.0 GB, 118,403 items), CPT 27447, 70486, 45378, 99283, MS-DRG 807 | List and cash match to the cent on all items. Insurer medians match within 1% where one line exists (27447: $19,972 raw vs $19,971.68; 70486: $1,862 vs $1,861.50; 807: $9,328 vs $9,391). Two-line codes are blended (DQ-21). Out-of-network lines are 100% of list price, which is what a non-contracted plan sees; they are excluded from the typical rate. CPT 59400 not in the file. |
| 2026-12-30 | Full 50-state QA audit (5,404 NEW flags across 13 checks): Otto Kaiser (`451364`), Baystate Franklin (`220016`), Elmore (`010097`), Dorminy (`110073`), Jasper Memorial (`111303`), MercyOne Dubuque (`160069`), Harper University (`230104`), Trinity Grand Haven (`230174`), Heywood (`220095`), KU Health (`170040`–`170191`), UNC Health (`340041`–`341311`), `prostate-removal#0` | Found and fixed DQ-25 (null-gross multipliers, percentages/DRG weights in `negotiated_dollar`, `$0.01` & `>100×` `median_amount`), DQ-26 (5-digit CPTs truncated to 3-digit MS-DRGs), and DQ-27 (`.model.json` + `modifiers='NULL'/'NA'` QA sync). Verified `prostate-removal#0` median shift ($11,836 → $7,082) was expected expansion from 6 states (CA-heavy) to all 50 states. Remaining reviewed source/blocked flags recorded in `config/qa_known.yaml` and surfaced in `docs/qa-summary.md` + `data/qa.json`. |

The Northwestern file is kept at `data/raw/northwestern/` (git-ignored) with the extracted rows in `spotcheck_raw_rows.json`.

---

## Reviewing new hospital files (the process)

Goal: catch errors like the ones above without reading files. Almost all checking is deterministic and costs no
model tokens; a person (or model) only looks at what is **new** and **flagged**, at about a screen per flag.

1. **Gate at ingest (deterministic).** For each file, store a small profile in `staged/{region}/qa/{file_id}.json`:
   rows parsed vs rows in the file, which of gross / cash / negotiated dollar / percentage / estimated / billing class /
   setting are populated (share of rows), duplicate share, encoding, and the number of codes.
2. **Value checks (deterministic, per file).** Counts and shares for: sentinels (runs of nines), dollar under $10 on an
   item listed at 20x that, dollar over 100x list price, negative amounts, cash equal to list price on 95% or more of
   rows (DQ-01), cash above list price, blank payer with a dollar amount, unlabeled billing class, `both` setting.
3. **Anchor comparison (deterministic).** For about 25 anchor codes (CPT 99213, 70486, 45378, 27447, 27130, 99283,
   59400; MS-DRG 470, 807, ...), compare each hospital's median with the distribution across hospitals; flag a hospital
   more than 5x from the median of medians, or outside the 1st to 99th percentile.
4. **Row samples (the human-review input).** While parsing each file, keep three rows next to what we parsed: one
   random, and two extremes (the lowest and the highest rate relative to the item's list price; the multiplier,
   sentinel and absurd-rate errors above were all extremes). The raw files are deleted after ingest, so this is where
   the raw cells are saved: `staged/{region}/qa/{file_id}.json`, picked with a seeded random choice (file id plus
   week) so a run can be reproduced. Two things then happen:
   - *Mechanical check, no tokens:* every parsed number must equal a raw cell; a mismatch is a mapping bug.
   - *Review, few tokens:* rows that pass all checks collapse to one exemplar per file layout plus a count. Rows with
     a flag, every row from a new or changed file, and a rotating 10% of unchanged hospitals print in full, one line
     each (about 60 tokens): raw cells, parsed fields, flags. Expect about 9k tokens for a first full pass over all
     hospitals (read in 2 to 3 batches), 2 to 3k for a typical later run, one line for a clean file.
   With about 1,000 sampled rows an error on 0.3% of rows shows up at least once with about 95% probability; a rare
   error at a single hospital is what the deterministic checks (steps 2 and 3) are for.
5. **New versus known.** Each flag has a fingerprint (check name, and for DQ entries the hospital). A flag matching an
   entry in `config/qa_known.yaml` (which cites its `DQ-nn`) is silent. Anything else prints as **NEW**.
6. **Review only NEW flags.** Each comes with the three most affected raw rows next to what we parsed, extracted by
   code and row number (no whole-file reads), about 300 tokens per flag. The reviewer decides: add a rule (and a DQ
   entry), record a known exception, or dismiss. A clean file costs one line.
7. **Golden fixtures.** About 20 (hospital, code, setting) cases live in `tests/golden/` as raw row to expected parsed
   fields, re-checked on every build (the Pana, Vista, Wyandot, Evanston, Ohio State and Mercy rows are the first
   six). Five new random cases are added each month (seeded), so coverage grows.
8. **Rebuild diff.** After every build, compare each service's hospital count and median with the previous manifest;
   investigate any service that loses more than 20% of its hospitals or whose median moves by more than 40%.
9. **Gate.** The build fails on a NEW error-class flag (sentinels, over-100x rates, zero rows parsed, negative amounts)
   until it is fixed or recorded.

Status of the process (2026-10-16): `python -m pipeline qa` builds steps 2, 3, 5, 7, 8 and 9 and a parsed-row version of
step 4 from what the pipeline already has (no download): per hospital, a rule report (`data/qa/hospitals.csv`), file
checks (zero rows parsed, negative amounts, no list price), anchor and spread comparison on the built packs, the golden
cases in `tests/golden/cases.yaml` (asserted on the built output, not raw cells), the diff against the previous build
(`data/qa/packs.prev.json`, kept by `Packer.finish`), three sampled rows per hospital (`data/qa/samples.txt`), and a gate: any
flag not in `config/qa_known.yaml` is NEW and exits 1. `--seed-known` records the current flags (first run); the first
run recorded 366. Not built: raw-cell versus parsed-cell checks and the file-layout exemplars, which need the raw rows kept at
ingest (step 4's raw samples), i.e. the full re-ingest decision. `qa` is not part of `all`; run it after `build`.
