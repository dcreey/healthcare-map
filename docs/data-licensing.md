# Data licensing

What we can publish, and why the site labels codes the way it does. This is a practical summary, not legal advice; get a lawyer's review before public launch.

## Summary

| Data | Owner | What we do |
| --- | --- | --- |
| Prices in hospital price files | Published by hospitals under federal law (45 CFR 180) | Publish. Prices are facts. |
| Medicare payment data on data.cms.gov | U.S. government, public domain | Publish (used as the Medicare benchmark). |
| MS-DRG codes and titles | CMS, public domain | Publish CMS titles. |
| HCPCS Level II codes and descriptions (letter + 4 digits, e.g. G0121) | CMS, public domain | Publish. |
| **CPT codes and descriptions** (5 digits, e.g. 70551) | **American Medical Association, copyrighted** | Site publishes **every CPT code any hospital prices** (code numbers, prices, and each hospital's own wording attributed to that hospital). **Never AMA descriptions as titles**: only catalog codes get a title, in our own words. Not risk-free; see "Remaining risk". |
| APR-DRG codes and titles | 3M / Solventum, proprietary | Same as CPT: every code published; titles only for catalog codes, in our words. |
| CMS Care Compare overall star rating, HCAHPS patient-experience star, PSI-90 safety composite, hip/knee complication rate | U.S. government (CMS Provider Data Catalog), public domain | Publish. Same footing as the Medicare benchmark; joined by CCN in `pipeline/quality.py`. |
| CMS Restructured BETOS Classification (RBCS): category, subcategory and family names per billing code (`config/rbcs.csv`, from data.cms.gov) | U.S. government (CMS); contains no CPT descriptions | Publish as each code's "type of service". It is a classification, not a description of the code. |
| **Leapfrog Hospital Safety Grade** | **The Leapfrog Group, a nonprofit — copyrighted** | **Not integrated.** Terms of use bar reposting, retransmitting or otherwise distributing the grade without a license; a multi-hospital site needs a paid license per facility. Same treatment as CPT: revisit if Leapfrog grants a license for a free public price-transparency site. |

## The CMS/AMA click-through license

Some CMS files (OPPS Addendum B with national outpatient rates, the Clinical Lab Fee Schedule, Physician Fee Schedule files) can only be downloaded after accepting the AMA's "End User Point and Click Agreement". It allows using the CPT content in those files only:

- internally, within your own organization;
- for use in Medicare, Medicaid or other CMS programs.

It prohibits giving copies to anyone else, "creating any modified or derivative work of CPT", and "any commercial use". A public website built from those files is outside what it allows, so **we don't accept it for this project and don't use those files.** Other uses need a license from the AMA directly.

Consequence: the Medicare benchmark currently covers inpatient stays (DRGs) only, from public data on data.cms.gov. Outpatient, lab and doctor-fee benchmarks need either an AMA license or a public source that doesn't carry CPT content.

## Why hospital descriptions aren't used as code titles

Hospital files often contain the AMA's own wording. For most CPT codes the most common hospital text is the AMA short descriptor ("Mri brain stem w/o dye", "Scr mammo bi incl cad"), so choosing the most common hospital description would republish AMA text as our title. Instead:

- `config/services.yaml` gives every catalog code a `label` in our own words. These are the titles the site shows.
- CPT and APR-DRG codes outside the catalog are published by number only, with no title of ours and no AMA title; the only wording is each hospital's own (`hospital_label`). This used to be catalog-only (`CATALOG_ONLY_TYPES` in `pipeline/build.py`); restoring that is a one-line change and a rebuild.
- Each hospital's price record carries `hospital_label`: that hospital's own description from its published file, shown as the hospital's wording.

The catalog covers all 70 services CMS requires every hospital to price (84 FR 65571, Table 3). We use CMS's list to decide which codes to cover but write the names and labels ourselves, because some of CMS's wording echoes the AMA's consumer-friendly descriptors. The catalog grows by adding services to `config/services.yaml`.

## Quality signals: why Leapfrog is out for now

CMS Care Compare's overall star rating, HCAHPS patient-experience star, and the two
complication-rate measures (PSI-90, hip/knee) are all U.S. government work on the Provider
Data Catalog — public domain, same as the Medicare benchmark. `pipeline/quality.py` pulls
them and `write_hospitals` in `pipeline/build.py` joins them onto each hospital by CCN.

The Leapfrog Hospital Safety Grade (A–F) is a well-known, trusted safety signal, but Leapfrog
is a nonprofit, not a government body, and its [terms of use](https://www.hospitalsafetygrade.org/terms-of-use)
prohibit reposting, retransmitting or otherwise distributing the grade to any party without a
license; a site covering multiple hospitals needs [a purchased license per facility](https://www.hospitalsafetygrade.org/Licensure/DataLicense).
This is the same shape of problem as AMA/CPT. Options if this becomes worth pursuing:

1. Skip it — CMS's own signals (above) already cover safety and patient experience.
2. Ask Leapfrog about a license for a free public price-transparency site.

## Remaining risk and options

The AMA asserts copyright over the CPT code set itself, not only the descriptions. Hospitals are legally required to publish CPT codes and many public price tools display them, but showing code numbers and hospitals' own labels is still not risk-free, and the open dataset (`rates/`) reproduces hospitals' published text as-is. Options, from least to most effort:

1. Launch as-is (code numbers + our labels + hospital-attributed text), and ask a lawyer to review first.
2. Ask the AMA (CPT Intellectual Property Services) about a license for a free public price-transparency site. A license would also allow standard descriptions and the gated CMS rate files.
3. Show CPT prices only through our named services and drop code-level pages for CPT. (A middle version of this is what we do now: code pages exist only for catalog codes.)
