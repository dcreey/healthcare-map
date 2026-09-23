# Data licensing

What we can publish, and why the site labels codes the way it does. This is a practical summary, not legal advice; get a lawyer's review before public launch.

## Summary

| Data | Owner | What we do |
| --- | --- | --- |
| Prices in hospital price files | Published by hospitals under federal law (45 CFR 180) | Publish. Prices are facts. |
| Medicare payment data on data.cms.gov | U.S. government, public domain | Publish (used as the Medicare benchmark). |
| MS-DRG codes and titles | CMS, public domain | Publish CMS titles. |
| HCPCS Level II codes and descriptions (letter + 4 digits, e.g. G0121) | CMS, public domain | Publish. |
| **CPT codes and descriptions** (5 digits, e.g. 70551) | **American Medical Association, copyrighted** | Site publishes **only CPT codes in our service catalog**, under our own labels; **never AMA descriptions**. All other CPT prices stay in the private staged bucket, ready to publish if we get a license. |
| APR-DRG codes and titles | 3M / Solventum, proprietary | Same as CPT: catalog codes only, with our labels. |

## The CMS/AMA click-through license

Some CMS files (OPPS Addendum B with national outpatient rates, the Clinical Lab Fee Schedule, Physician Fee Schedule files) can only be downloaded after accepting the AMA's "End User Point and Click Agreement". It allows using the CPT content in those files only:

- internally, within your own organization;
- for use in Medicare, Medicaid or other CMS programs.

It prohibits giving copies to anyone else, "creating any modified or derivative work of CPT", and "any commercial use". A public website built from those files is outside what it allows, so **we don't accept it for this project and don't use those files.** Other uses need a license from the AMA directly.

Consequence: the Medicare benchmark currently covers inpatient stays (DRGs) only, from public data on data.cms.gov. Outpatient, lab and doctor-fee benchmarks need either an AMA license or a public source that doesn't carry CPT content.

## Why hospital descriptions aren't used as code titles

Hospital files often contain the AMA's own wording. For most CPT codes the most common hospital text is the AMA short descriptor ("Mri brain stem w/o dye", "Scr mammo bi incl cad"), so choosing the most common hospital description would republish AMA text as our title. Instead:

- `config/services.yaml` gives every catalog code a `label` in our own words. These are the titles the site shows.
- CPT and APR-DRG codes outside the catalog are not published on the site at all (`CATALOG_ONLY_TYPES` in `pipeline/build.py`). Their prices remain in `rates/` in the staged bucket; publishing them later is a one-line change and a rebuild.
- Each hospital's price record carries `hospital_label`: that hospital's own description from its published file, shown as the hospital's wording.

The catalog covers all 70 services CMS requires every hospital to price (84 FR 65571, Table 3). We use CMS's list to decide which codes to cover but write the names and labels ourselves, because some of CMS's wording echoes the AMA's consumer-friendly descriptors. The catalog grows by adding services to `config/services.yaml`.

## Remaining risk and options

The AMA asserts copyright over the CPT code set itself, not only the descriptions. Hospitals are legally required to publish CPT codes and many public price tools display them, but showing code numbers and hospitals' own labels is still not risk-free, and the open dataset (`rates/`) reproduces hospitals' published text as-is. Options, from least to most effort:

1. Launch as-is (code numbers + our labels + hospital-attributed text), and ask a lawyer to review first.
2. Ask the AMA (CPT Intellectual Property Services) about a license for a free public price-transparency site. A license would also allow standard descriptions and the gated CMS rate files.
3. Show CPT prices only through our named services and drop code-level pages for CPT. (A middle version of this is what we do now: code pages exist only for catalog codes.)
