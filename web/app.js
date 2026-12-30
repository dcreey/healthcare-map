// Medical Cost Map — static front end. Reads the nationwide JSON the pipeline publishes to
// data/. Price data lives in pack files per 3-digit ZIP prefix (see the pack-reading helpers
// below the map section), read by byte range, so only hospitals near what's on screen or
// near an entered ZIP are ever fetched.
"use strict";

const DATA = "data/";
const PACK = "pack/";

const STRINGS = {
  en: {
    title: "Medical Cost Map",
    docTitle: "Medical Cost Map: compare hospital prices near you",
    searchLabel: "What do you need?",
    searchPlaceholder: "Try “having a baby” or “mammogram”",
    searchButton: "Search",
    pickNote: "Prices show up once you pick a procedure: start typing above and choose one from the list, or",
    pickPrompt: "Choose a procedure from the list as you type, or",
    browseList: "browse the list of procedures hospitals are required to publish prices for",
    readyNote: (label) => `Selected: ${label}. Enter a ZIP code or choose a state below, set any other options, then press Search.`,
    stateLabel: "State", stateChoose: "Choose…",
    regionNeeded: "Enter a ZIP code or choose a state so we know where to look.",
    filteringOut: (n, why) => `Filtering out ${n} ${n === 1 ? "hospital" : "hospitals"} from the list: ${why}.`,
    whyFar: (d) => `are more than ${d} miles away`, whyNone: "publish no price for this", whyHidden: "are hidden by your other filters",
    insuranceLabel: "Insurance",
    zipLabel: "Near ZIP",
    distanceLabel: "Within",
    intro: "Search for a medical service to compare what hospitals in the area charge. Every price comes from files hospitals are required by law to publish.",
    lower: "Lower", middle: "Middle", higher: "Higher",
    disclaimer: "Prices are what hospitals say they charge or have agreed with insurers. They are not your bill: what you pay depends on your deductible, copay or coinsurance, and doctors may bill separately.",
    typical: "Typical insurer rate",
    cash: "No insurance (cash price)",
    anyPlan: (p) => `Any ${p} plan`,
    products: { commercial: "Employer or individual plan", medicare_advantage: "Medicare Advantage", medicaid: "Medicaid", marketplace: "Marketplace (ACA)", medicare: "Medicare", workers_comp: "Workers' comp" },
    code: "Billing code",
    hospitalsCount: (n) => `${n} hospital${n === 1 ? "" : "s"}`,
    mostRates: (lo, hi) => `Most prices here are ${lo}–${hi}`,
    typicalIs: (m) => `Middle price: ${m}`,
    withPrice: (n, t) => `${n} of ${t} hospitals publish a price for this`,
    noResults: "No hospital in this area publishes a price for this with the current filters.",
    miles: (d) => `${d.toFixed(d < 10 ? 1 : 0)} mi`,
    zipUnknown: "ZIP not found in this area",
    headline: { typical: "Typical insurer rate", cash: "Cash price (no insurance)", plan: "Rate for this plan" },
    rangeAcross: (lo, hi, n) => `Insurers pay ${lo}–${hi} here (middle 80% of ${n} rates)`,
    pricesAcross: (n, lo, hi) => `${n} different list prices for this code, ${lo}–${hi}`,
    listPrice: "Hospital list price (rarely paid)",
    cashPrice: "Cash price (no insurance)",
    medicarePaid: (y) => `Medicare paid this hospital, on average (${y})`,
    medicareNational: (y) => `Medicare average, all U.S. hospitals (${y})`,
    perDiem: (n) => `${n} insurer rate${n === 1 ? " is" : "s are"} per day and not shown in the range.`,
    notPublished: "Not published",
    allInsurers: "Rates by insurer",
    outOfState: "Out of state or unlisted plan", notListed: "not listed by this hospital",
    cashInline: (v) => `cash ${v}`, insurerInline: (v) => `insurer ${v}`,
    typicalPlan: "The typical insurer rate",
    vsCashSummary: (plan, b, t) => `${plan} beats cash at ${b} of ${t} hospitals here`,
    vsCashRegion: (pct, n) => ` · across all hospitals in our data: ${pct}% of ${n} hospitals`,
    faqLegend: "✅ the plan you picked usually beats the cash price · ⚖️ about the same as cash · ⚠️ cash is often as cheap or cheaper. Based on all hospitals in our data.",
    flagBetter: "Better than cash", flagSame: "About the same as cash", flagWorse: "Costs more than cash",
    flagSameNote: (d) => `This price is within about 5% of this hospital's cash price (${d} apart), so the two are about the same. If you haven't met your deductible, ask the hospital for its cash (self-pay) price and compare. Once your deductible is met, insurance usually costs you less than either number.`,
    flagBetterNote: (d) => `This price is ${d} lower than this hospital's cash price, so using this plan beats paying cash. Your own bill still depends on your deductible and coinsurance.`,
    flagWorseNote: (d) => `This price is ${d} higher than this hospital's cash price. If you're uninsured or haven't met your deductible, paying cash could cost you less, so ask the hospital for its cash (self-pay) price. Once your deductible is met, insurance usually costs you less than either number.`,
    notListedFloor: "not listed by this hospital; could be equal to or greater than ",
    floorOnly: "could be equal to or greater than ",
    hospitalCalls: "The hospital calls it",
    roles: { facility: "Hospital (facility) charge", professional: "Doctor's fee" },
    rolesShort: { facility: "Hospital fee", professional: "Doctor's fee" },
    totalSmall: "hospital + doctor",
    missingFee: { facility: "Hospital fee: not published in this hospital's file", professional: "Doctor's fee: not in this hospital's file (doctors often bill separately)" },
    hospitalLabel: "Hospital",
    outsideRadius: (n, q, mi) => `${n} more hospital${n === 1 ? "" : "s"} matching “${q}” ${n === 1 ? "is" : "are"} farther than ${mi} miles from this ZIP.`,
    showFarther: "Show with no distance limit",
    hospitalPlaceholder: "Filter by hospital name or city",
    noHospitalMatch: (q) => `No hospital matching “${q}” in this view.`,
    groupNone: "Doesn't publish a price for this service",
    partialTotal: "partial total",
    howTotal: "How this total is built",
    addonsTitle: "Add to the total", addToTotal: "Add these to the total",
    addonsHint: "These are usually billed separately. Tick any to add their price to every hospital's total.",
    estimateLabel: "Estimate missing fees",
    estimatedSmall: (keys) => (keys.includes("facility") ? "incl. est. hospital fee" : "incl. est. doctor's fee"), totalAddons: "with add-ons",
    estimatedDoctor: (n) => `${n} include an estimated doctor's fee`,
    estimatedFacility: (n) => `${n} include an estimated hospital fee`,
    estNote: "The doctor's fee in this total is our estimate: this hospital doesn't publish one.",
    estNoteFacility: "The hospital fee in this total is our estimate: this hospital's file has no comparable hospital price for this service.",
    notInFile: "not in this hospital's file", estShort: "est.",
    missingList: (names) => `missing: ${names}`,
    missingAddon: (n) => `${n}: not in this hospital's file`,
    legendPartial: "Partial price: a fee is missing",
    legendSite: "Dark ring: a clinic, emergency department or other site that shares its hospital's prices",
    kindLabel: "Facility types", kindSuggested: "suggested for this search", kindNone: "none", kindMore: (first, n) => `${first} + ${n} more`,
    kinds: { hospital: "Hospitals", emergency: "Emergency departments", urgent: "Urgent care", clinic: "Clinics", diagnostic: "Imaging & labs", surgery: "Surgery centers", behavioral: "Behavioral health", rehab: "Rehabilitation", other: "Other sites" },
    kindTags: { emergency: "Emergency dept.", urgent: "Urgent care", clinic: "Clinic", diagnostic: "Imaging/lab", surgery: "Surgery center", behavioral: "Behavioral health", rehab: "Rehab", other: "Other" },
    siteNote: (parent) => `Shares its prices with ${parent}: one price file covers both, so the figures are the same.`,
    alsoCovers: "The same price file also covers:",
    cmsListedAs: (n) => `CMS lists this hospital as ${n}.`,
    approxPin: "The pin is placed by ZIP code, so the exact spot may be off.",
    billShowing: "Showing",
    variantShowing: "Version",
    variantAll: "All lines pooled",
    variantNoteAll: "Some hospitals list this code on separate lines for different versions of the service. The price shown pools every line; pick a version to see only the hospitals that list it separately.",
    variantNoteOne: (v) => `Only hospitals that list "${v}" on its own line are shown (their price for that line).`,
    variantWords: { "with contrast": "with contrast", "without contrast": "without contrast", "with and without contrast": "with and without contrast", "both sides": "both sides", "one side": "one side", complete: "complete", limited: "limited", screening: "screening", diagnostic: "diagnostic" },
    billChoice: { facility: "Hospital fee", professional: "Doctor's fee" },
    cashIsListNote: "This hospital's file lists the same amount for its cash price and its list price on nearly every line, so we show it as the list price only, not as a separate cash price.",
    cashSelfPayNote: "Cash price taken from the hospital's \"Self Pay\" line (its file has no cash column).",
    settingBilledAs: "Billed as",
    settingChoice: { outpatient: "Outpatient", inpatient: "Inpatient" },
    kindAbout: "About these places",
    kindHints: {
      hospital: "Hospitals, including other campuses of the same system",
      emergency: "Emergency departments that a hospital's price file lists",
      urgent: "Urgent and walk-in care that a hospital's price file lists. Most urgent care centers aren't listed.",
      clinic: "Clinics that a hospital's price file lists. Most clinics aren't, so this is far from all of them.",
      diagnostic: "Imaging and lab sites that a hospital's price file lists",
      surgery: "Surgery centers that a hospital's price file lists",
      behavioral: "Behavioral health units and hospitals that a price file lists",
      rehab: "Rehabilitation units and hospitals",
      other: "Dialysis, infusion, hospice, home care and similar sites that a price file lists",
    },
    sitesHeading: "About the places on the map",
    sitesCounts: (n, parts) => `Right now: ${n} places beyond the hospitals themselves (${parts}).`,
    sitesBody: [
      "Every price comes from a hospital's price file. A file covers one license, and its header lists the places that license covers: other hospital campuses, emergency departments, behavioral health and rehab units, and sometimes clinics. We show each as its own pin, with the same prices as the hospital's file.",
      "We don't have most clinics. Independent doctors' offices and clinics don't have to publish prices, and hospital files rarely list every office. Only places a file names appear here, so a map with few clinics doesn't mean there are few.",
      "We only show the kinds of place that make sense for what you searched (nobody has a baby at a clinic). The Show buttons switch any kind on or off, and typing a name in the Hospital box finds a place of any kind.",
      "Clinics and urgent care don't charge a hospital fee, so for them we show only the doctor's fee. A site's prices are its hospital file's: a clinic or other site may bill differently.",
      "We work out what kind of place each one is from its name, so a few are probably labelled wrongly (the card says when we guessed). Pins marked approximate are placed by ZIP code, not street address.",
      "A hospital's name is the one in its own price file when that differs from CMS's list. The card shows CMS's name too.",
    ],
    siteSource: (parent) => `Listed as a place covered by ${parent}'s price file.`,
    siteGuess: "We worked out what kind of place this is from its name, so it may be labelled wrongly.",
    reportMistake: "Report a mistake",
    reportGeneral: "Spot a mistake? Report it",
    qaLink: "Data quality & coverage",
    qa: {
      title: "Data quality & coverage",
      intro: "Hospitals publish their own price transparency files with minimal federal validation. Our automated QA checks every file on every build, filters obvious source-file corruption, and flags unusual files here so you know what you're looking at.",
      updated: (d) => `Last checked ${d}.`,
      statCovered: (pct) => `Hospitals with prices (${pct}%)`,
      statCleaned: "Corrupted rows filtered out",
      statMissing: "Missing or blocked files",
      checksHeading: "What our automated checks found",
      colCheck: "Check", colHospitals: "Hospitals", colStatus: "Handling",
      handled: "Auto-cleaned", flagged: "Flagged",
      statesToggle: "Coverage by state",
      colState: "State", colCovered: "With prices", colMissing: "Missing",
      docsText: "Full issue register, hand-audit log, and open-source pipeline code:",
      docsRegister: "Data quality register (GitHub)",
      docsSummary: "Full QA summary (GitHub)",
      unavailable: "Quality summary is not available for this build yet.",
      cardHeading: "Data quality note for this hospital's file",
      cardMore: "See nationwide data quality & coverage",
      flagNotes: {
        ANCHOR_OUTLIER: "Some prices in this hospital's file are unusually far from nearby hospitals — its file may list whole-visit rates on individual codes or unusual fee schedules. Double-check with the hospital.",
        SPREAD_OUTLIER: "Some benchmark codes in this hospital's file show an unusually wide spread between plans (top rates more than 50× the typical rate).",
        NO_LIST_PRICE: "This hospital's file omits standard list prices on more than half of rows, so some automated checks could not run.",
        STALE_DATA: "This hospital's latest price file could not be downloaded; prices shown are from an earlier copy.",
        ZERO_ROWS: "A price file was found, but it was blocked, unreadable, or contained no standard public billing codes.",
        NO_SOURCE: "We could not find a working price file for this hospital yet.",
      },
      checkNames: {
        RULE_MULTIPLIER: "Multipliers, DRG weights, or percentages entered in the dollar column",
        RULE_ABSURD: "Dollar rates >100× list price or ≥$1M on a CPT code",
        RULE_SENTINEL: "99999999+ placeholder medians",
        RULE_NOTHING_PRICED: "Rows with no usable dollar rate after filtering",
        CASH_IS_LIST: "Cash column repeats list price (shown as list price only)",
        NO_LIST_PRICE: "List price missing on >50% of rows",
        ANCHOR_OUTLIER: "Benchmark prices ≥5× from state peers on 2+ codes",
        SPREAD_OUTLIER: "Top insurer rate >50× typical rate on a benchmark code",
        STALE_DATA: "Using earlier copy after download failure",
        FALLBACK_USED: "Read alternate file format after primary failed",
        CMS_SCHEMA_INVALID: "Failed CMS's official schema validator",
        ZERO_ROWS: "Price file unreadable, blocked, or no public billing codes",
        NO_SOURCE: "No price file found yet",
        NEEDS_MANUAL_FILE: "Missing or blocked file needing a manual link",
      },
    },
    sitePriceCaveat: "These are the hospital file's prices. A clinic or other site may bill differently.",
    dataMetaSites: (n) => ` Plus ${n} other places those files cover.`,
    combinedTitle: "Hospital fee + doctor's fee",
    noFacilityNote: (kind) => `No hospital fee here: a ${kind.toLowerCase()} doesn't charge one, so only the doctor's fee is shown.`,
    doctorOnlySmall: "doctor's fee only",
    partialNote: (missing) => `Only part of the total: ${missing} isn't in this hospital's file, so your total will be higher.`,
    missingShort: { facility: "the hospital fee", professional: "the doctor's fee" },
    caseLabel: "Show",
    caseBest: "Best case", caseTypical: "Typical", caseWorst: "Worst case",
    caseNote: { best: "Showing best case: the 10th percentile of what insurers paid.", worst: "Showing worst case: the 90th percentile of what insurers paid." },
    caseLine: (lo, mid, hi) => `Best case ${lo} · Typical ${mid} · Worst case ${hi}`,
    noSpread: "This hospital didn't report a range, so all three cases show the typical figure.",
    barTitle: (lo, mid, hi) => `Best ${lo} · Typical ${mid} · Worst ${hi}`,
    estimatedNote: (n, t) => `${n === t ? "All" : `${n} of ${t}`} of this hospital's insurer rates here are the median amount the insurer actually paid over the past year. The hospital's file lists these as a percentage of charges rather than a fixed dollar price.`,
    noDollarRate: "This hospital doesn't publish a dollar rate for this selection. Its cash and list prices are below.",
    groupPartial: "Only part of the total is published",
    groupUnpriced: "No price published for this selection (cash or list price shown when available)",
    cashShort: "cash price", listShort: "list price",
    noCashInline: "no cash price",
    cashEstInline: "estimated from this hospital's other cash prices",
    cashEstNote: (pct, n) => `Estimated cash price: this hospital doesn't list one for this procedure, but it lists cash prices for ${n} other outpatient procedures, at a median ${pct}% of the typical insurer rate. We applied that share here. It is usually within about 25%, but it isn't a price the hospital published.`,
    cashInpatientNote: "No cash price published. Hospitals rarely list one for an inpatient stay, and we don't estimate it.",
    settingTag: { inpatient: "inpatient stay", outpatient: "outpatient" },
    settingLine: { inpatient: "Inpatient: an overnight hospital stay, billed as one package.", outpatient: "Outpatient: you go home the same day." },
    settingSummary: {
      inpatient: "Inpatient: this is billed as a hospital stay (you stay overnight).",
      outpatient: "Outpatient: this is billed as a procedure where you go home the same day.",
      mixed: "Some hospitals bill this as an inpatient stay and others as an outpatient procedure; each row says which.",
    },
    fullTotals: (n) => `${n} publish both the hospital and doctor fees`,
    settings: { inpatient: "hospital stay", outpatient: "outpatient", both: "" },
    notIncluded: "May be billed separately",
    notYourBill: "This is not what you'll pay. With insurance, your share depends on your plan's deductible, copay and coinsurance. Without insurance, ask the hospital about its financial assistance program, you may qualify for a discount or free care.",
    source: (d) => `From the hospital's price file, published ${d}.`,
    sourceLink: "Price file",
    dataMeta: (n, states, a, b) => `Data from ${n} hospital price files (${states}) published ${a} to ${b}. Medicare data: CMS.`,
    coverageBadge: (states) => (states ? `Data for ${states}` : "U.S. hospital price data"),
    coverageNote: (states, all) => (all
      ? "Includes hospital price data across all 50 states and D.C., from files hospitals are required by law to publish. Search by procedure and ZIP or state, or explore the map."
      : states
        ? `Currently includes hospital price data for ${states}. More states are on the way — search or scroll the map to explore.`
        : "Search or scroll the map to explore published hospital prices."),
    outOfCoverage: (states) => (states
      ? `This ZIP is outside the states currently in our data (${states}).`
      : "This ZIP is outside the states currently in our data."),
    examples: ["Having a baby", "Mammogram", "Brain MRI", "Colonoscopy", "Knee replacement", "Emergency room visit"],
    codeResult: "code",
    qualityOverall: "CMS overall rating",
    qualityExperience: "Patient experience rating",
    qualitySafety: "Safety vs. national rate",
    qualityHipKnee: "Hip/knee complications vs. national rate",
    stars: (n) => `${n} of 5 stars`,
    compare: { better: "Better", same: "No different", worse: "Worse" },
    qualitySource: "Quality data: CMS Care Compare.",
    sortLabel: "Sort by", sortPrice: "Price", sortDistance: "Distance", sortRating: "CMS rating", sortExperience: "Customer rating",
    bestValue: "Best overall",
    bestValueHint: "Best rating among hospitals priced at or below the middle of the range, with no below-average safety flags.",
    listCms: "CMS", listExperience: "Patients",
    noMatches: (q) => `No results for “${q}”.`,
    noCodeSignal: (c) => `No hospital in our data publishes a price for code ${c}.`,
    categoryLabel: "Type of service (CMS classification)",
    autoLabelNote: "This plain-language title was written by us automatically and may be imperfect. The billing code is exact.",
    whatsCovered: "Browse procedures",
    faqTitle: "Procedures you can search",
    faqIntro: "We only have prices for care most hospitals bill about the same way, using files they're required by law to publish. If it's not on this list, we don't have it yet.",
    explainThis: "(explain this)",
    explain: {
      typical: "The middle negotiated rate this hospital reported for commercial plans (employer or individual coverage) on this code. If it has none on file, this falls back to the middle of every negotiated rate we found, any insurer. To estimate what you'd owe: check your insurance card or plan documents for your coinsurance percentage. Before your deductible is met, insurance rules require you to be billed close to this negotiated rate in full, not the list price. Once your deductible is met, you'd typically owe this rate times your coinsurance percentage instead (20% coinsurance ≈ this rate × 0.2). If your plan doesn't show a coinsurance percentage, assume the full amount until your deductible is met. If your insurer decides this service isn't a covered benefit, this rate doesn't apply at all — you'd typically be billed a separate, often much higher rate that usually doesn't count toward your deductible or out-of-pocket maximum either.",
      cash: "The hospital's published self-pay price — what it charges someone with no insurance. Some hospitals offer a bigger discount or a payment plan if you ask, which won't show up here.",
      cashEstimate: "The hospital doesn't list a cash price for this procedure, so we estimated one. Hospitals that list cash prices for many outpatient procedures usually price them at a steady share of what insurers pay. We took this hospital's own median share across its other outpatient procedures and applied it to this procedure's typical insurer rate. In testing against prices hospitals did publish, this was within about 25% for 88% of procedures. It is an estimate, not a published price, and we only do it for outpatient procedures at hospitals whose shares are consistent.",
      list: "The hospital's full chargemaster price before any discount. Almost nobody pays this: insurers negotiate it down, and even cash-pay patients are usually offered a lower rate on request.",
      medicare: "What Medicare actually paid this hospital on average for this diagnosis, from CMS claims data. A public benchmark for comparison, not a rate you'd be charged.",
      range: "The middle 80% (10th to 90th percentile) of every negotiated rate this hospital reported for this code, pooled across every line, insurer and plan. The same code is often priced very differently plan to plan, and a hospital can list one code on several lines (for example a different scope, side, or department), so the range can be wide.",
      variants: "A billing code can cover related services that hospitals price on separate lines: with or without contrast, one side or both, a complete or limited exam, screening or diagnostic. We read these from each hospital's own wording on the line, so a hospital with only one line for the code is not split. The pooled figure mixes every line; a version shows just the lines described that way.",
      lines: "This hospital's price file lists this code on several lines at different list prices. A billing code can cover related services (one side or both, with or without contrast, a different department or price schedule) that the code alone cannot tell apart, so the typical figure and range above pool all of those lines. Ask the hospital which line applies to your care.",
      insurers: "If your insurer and plan are listed below, that's the specific negotiated rate reported for you — more precise than the typical rate above. A plan not listed here isn't free — it just isn't priced in this hospital's file, or we couldn't match its payer name to an insurer. To estimate what you'd owe: check your insurance card or plan documents for your coinsurance percentage. Before your deductible is met, insurance rules require you to be billed close to the negotiated rate in full, not the list price. Once your deductible is met, you'd typically owe that rate times your coinsurance percentage instead (20% coinsurance ≈ rate × 0.2). If your plan doesn't show a coinsurance percentage, assume the full amount until your deductible is met. If your insurer decides this service isn't a covered benefit, the negotiated rate doesn't apply at all — you'd typically be billed a separate, often much higher rate that usually doesn't count toward your deductible or out-of-pocket maximum either.",
      estimate: (all) => { const i = all.professional || {}; return `Most hospitals' price files don't include the doctor's fee, because doctors usually bill separately. To give a combined total anyway, we estimate it, and mark every estimate. How: (1) we find where this hospital's fee falls among the ${i.nSource ?? "nearby"} hospitals in this area that publish one, from cheapest to priciest. (2) We take the doctor's fee at the matching spot among the ${i.nPublished ?? "nearby"} hospitals that do publish a doctor's fee. (3) Pricier hospitals don't reliably have pricier doctors: where both are published (${i.nBoth ?? 0} hospitals here) the link is weak (correlation ${(i.rho ?? 0).toFixed(2)}, where 1 is perfect), so we pull the estimate toward the middle by that same amount. The best and worst cases use the 25th and 75th percentile of published doctor's fees, so the range is wide on purpose. This is a guess, not this hospital's real fee. Untick "Estimate missing fees" to see only published numbers.`; },
      estimateFacility: (all) => { const i = all.facility || {}; return `Some hospitals publish a doctor's fee for this service but no comparable hospital price: often small hospitals that bill by line item rather than by case. To give a combined total anyway, we estimate the hospital fee, and mark every estimate. How: (1) we find where this hospital's doctor's fee falls among the ${i.nSource ?? "nearby"} hospitals in this area that publish one. (2) We take the hospital fee at the matching spot among the ${i.nPublished ?? "nearby"} hospitals that do publish one. (3) The two move together only weakly (correlation ${(i.rho ?? 0).toFixed(2)} across ${i.nBoth ?? 0} hospitals that publish both), so we pull the estimate toward the middle by that same amount. Hospital fees also differ by hospital size, which this doesn't capture, so the range (25th to 75th percentile of published hospital fees) is wide. This is a guess, not this hospital's real price. Untick "Estimate missing fees" to see only published numbers.`; },
      cashVsPlan: "How often the plan's price is lower than the hospital's cash price. \"Here\" counts the hospitals currently in your list; the overall figure counts every hospital we have for this procedure. For care billed in pieces it looks at the main (hospital) bill. ✅ means the plan usually beats cash (70% of hospitals or more); ⚠️ means cash is often as cheap or cheaper (under 55%); ⚖️ means the two are about the same or it's mixed (in between). Plans differ a lot: Medicare Advantage and Medicaid usually beat cash, while some networks and repricers (for example MultiPlan or First Health) usually don't. This compares prices, not what you'd pay: your deductible and coinsurance still apply.",
      cases: "Some hospitals' price files include what insurers actually paid over the past year: a median plus the 10th and 90th percentiles. Best case is the 10th percentile (insurers paid less than that in about 1 of 10 cases) and worst case is the 90th (they paid more in about 1 of 10). We take the middle across a hospital's plans, the same way as the typical figure. Where a hospital reports no range, all three show the typical figure. This is history, not a guarantee: your price depends on your plan, your care and extras billed separately. For services billed in pieces, the pieces' ranges are added, which is only a rough guide.",
      combined: "Some care is billed in more than one piece, such as a hospital fee and a separate doctor's fee. Each hospital publishes those pieces in its own price file. We add together the pieces a hospital publishes, using whatever the Insurance selector is set to (the typical insurer rate, the cash price, or your plan's rate), so the total follows your selection. Some hospitals' files leave out one piece, often the doctor's fee because doctors bill separately. Those are shown as \"hospital fee only\" or \"doctor's fee only\", listed after the complete totals and left uncolored, so they never look cheaper than a hospital that includes both. Extras like anesthesia or newborn care may be billed on top. A total is not your bill: your deductible, copay and coinsurance still apply.",
      nonContracted: "What this hospital lists for members of plans it has no contract with, usually its full list price. It is not a negotiated rate, so it isn't in the typical rate or the range. It may apply if your plan is from another state, or simply isn't one this hospital lists (for example an out-of-state plan with no local agreement). If you picked an insurer above, this is that insurer's figure when the hospital lists one; otherwise it is the middle of what the hospital lists for unlisted plans. When a hospital lists no figure for unlisted plans, we show the highest price it does list (its top negotiated, list or cash price): what an unlisted plan is billed could be equal to that or greater. For care billed in pieces the pieces are added, and a + means a piece wasn't listed. Your plan's own out-of-network and out-of-state rules decide what you actually owe, so check your explanation of benefits.",
      cmsRating: "CMS's official Overall Hospital Quality Star Rating (1–5 stars), from its Care Compare \"Hospital General Information\" data. It rolls up dozens of measures — mortality, safety, readmissions, patient experience, and timely, effective care — into one score. Not every hospital gets a rating; some don't report enough measures to be scored.",
      experienceRating: "CMS's HCAHPS Patient Survey Star Rating (1–5 stars), from a standardized survey of discharged patients. It summarizes how patients rated things like communication with doctors and nurses, staff responsiveness, pain management, and cleanliness and quietness — not clinical outcomes.",
    },
  },
  es: {
    title: "Mapa de Costos Médicos",
    docTitle: "Mapa de Costos Médicos: compare precios de hospitales cerca de usted",
    searchLabel: "¿Qué necesita?",
    searchPlaceholder: "Pruebe “tener un bebé” o “mamografía”",
    searchButton: "Buscar",
    pickNote: "Los precios aparecen cuando elige un procedimiento: empiece a escribir arriba y elija uno de la lista, o",
    pickPrompt: "Elija un procedimiento de la lista mientras escribe, o",
    browseList: "explore la lista de procedimientos cuyos precios los hospitales deben publicar",
    readyNote: (label) => `Seleccionado: ${label}. Ingrese un código postal o elija un estado abajo, ajuste otras opciones y luego presione Buscar.`,
    stateLabel: "Estado", stateChoose: "Elegir…",
    regionNeeded: "Ingrese un código postal o elija un estado para saber dónde buscar.",
    filteringOut: (n, why) => `Se excluyen ${n} ${n === 1 ? "hospital" : "hospitales"} de la lista: ${why}.`,
    whyFar: (d) => `están a más de ${d} millas`, whyNone: "no publican un precio para esto", whyHidden: "están ocultos por sus otros filtros",
    insuranceLabel: "Seguro",
    zipLabel: "Código postal",
    distanceLabel: "A menos de",
    intro: "Busque un servicio médico para comparar lo que cobran los hospitales de la zona. Cada precio viene de archivos que los hospitales deben publicar por ley.",
    lower: "Más bajo", middle: "Medio", higher: "Más alto",
    disclaimer: "Los precios son lo que los hospitales dicen que cobran o han acordado con las aseguradoras. No son su factura: lo que usted paga depende de su deducible, copago o coseguro, y los médicos pueden cobrar aparte.",
    typical: "Tarifa típica de seguro",
    cash: "Sin seguro (precio en efectivo)",
    anyPlan: (p) => `Cualquier plan de ${p}`,
    products: { commercial: "Plan del empleador o individual", medicare_advantage: "Medicare Advantage", medicaid: "Medicaid", marketplace: "Mercado de seguros (ACA)", medicare: "Medicare", workers_comp: "Compensación laboral" },
    code: "Código de facturación",
    hospitalsCount: (n) => `${n} hospital${n === 1 ? "" : "es"}`,
    mostRates: (lo, hi) => `La mayoría de los precios aquí son de ${lo} a ${hi}`,
    typicalIs: (m) => `Precio medio: ${m}`,
    withPrice: (n, t) => `${n} de ${t} hospitales publican un precio para esto`,
    noResults: "Ningún hospital de esta zona publica un precio para esto con los filtros actuales.",
    miles: (d) => `${d.toFixed(d < 10 ? 1 : 0)} mi`,
    zipUnknown: "Código postal fuera de esta zona",
    headline: { typical: "Tarifa típica de seguro", cash: "Precio en efectivo (sin seguro)", plan: "Tarifa para este plan" },
    rangeAcross: (lo, hi, n) => `Las aseguradoras pagan de ${lo} a ${hi} aquí (el 80% central de ${n} tarifas)`,
    pricesAcross: (n, lo, hi) => `${n} precios de lista distintos para este código, ${lo}–${hi}`,
    listPrice: "Precio de lista del hospital (casi nunca se paga)",
    cashPrice: "Precio en efectivo (sin seguro)",
    medicarePaid: (y) => `Medicare pagó a este hospital, en promedio (${y})`,
    medicareNational: (y) => `Promedio de Medicare, todos los hospitales de EE. UU. (${y})`,
    perDiem: (n) => `${n} tarifa${n === 1 ? " es" : "s son"} por día y no se incluye${n === 1 ? "" : "n"} en el rango.`,
    notPublished: "No publicado",
    allInsurers: "Tarifas por aseguradora",
    outOfState: "Plan de otro estado o no listado", notListed: "no listado por este hospital",
    cashInline: (v) => `efectivo ${v}`, insurerInline: (v) => `seguro ${v}`,
    typicalPlan: "La tarifa típica de seguro",
    vsCashSummary: (plan, b, t) => `${plan} es mejor que el efectivo en ${b} de ${t} hospitales aquí`,
    vsCashRegion: (pct, n) => ` · en todos los hospitales de nuestros datos: ${pct}% de ${n} hospitales`,
    faqLegend: "✅ el plan que eligió suele ser mejor que el precio en efectivo · ⚖️ casi igual que en efectivo · ⚠️ el efectivo suele costar igual o menos. Basado en todos los hospitales de nuestros datos.",
    flagBetter: "Mejor que en efectivo", flagSame: "Casi igual que en efectivo", flagWorse: "Cuesta más que en efectivo",
    flagSameNote: (d) => `Este precio está a menos de un 5% del precio en efectivo de este hospital (${d} de diferencia), así que son casi iguales. Si aún no alcanza su deducible, pida al hospital su precio en efectivo (autopago) y compare. Una vez alcanzado su deducible, el seguro suele costarle menos que cualquiera de las dos cifras.`,
    flagBetterNote: (d) => `Este precio es ${d} menor que el precio en efectivo de este hospital, así que usar este plan es mejor que pagar en efectivo. Su factura real aún depende de su deducible y coseguro.`,
    flagWorseNote: (d) => `Este precio es ${d} mayor que el precio en efectivo de este hospital. Si no tiene seguro o aún no alcanza su deducible, pagar en efectivo podría costarle menos, así que pida al hospital su precio en efectivo (autopago). Una vez alcanzado su deducible, el seguro suele costarle menos que cualquiera de las dos cifras.`,
    notListedFloor: "no listado por este hospital; podría ser igual o mayor que ",
    floorOnly: "podría ser igual o mayor que ",
    hospitalCalls: "El hospital lo llama",
    roles: { facility: "Cargo del hospital", professional: "Honorarios del médico" },
    rolesShort: { facility: "Tarifa del hospital", professional: "Honorarios del médico" },
    totalSmall: "hospital + médico",
    missingFee: { facility: "Tarifa del hospital: no aparece en el archivo de este hospital", professional: "Honorarios del médico: no aparecen en el archivo de este hospital (los médicos suelen cobrar aparte)" },
    hospitalLabel: "Hospital",
    outsideRadius: (n, q, mi) => `${n} hospital${n === 1 ? "" : "es"} más que coincide${n === 1 ? "" : "n"} con “${q}” ${n === 1 ? "está" : "están"} a más de ${mi} millas de este código postal.`,
    showFarther: "Mostrar sin límite de distancia",
    hospitalPlaceholder: "Filtrar por nombre de hospital o ciudad",
    noHospitalMatch: (q) => `Ningún hospital coincide con “${q}” en esta vista.`,
    groupNone: "No publica un precio para este servicio",
    partialTotal: "total parcial",
    howTotal: "Cómo se calcula este total",
    addonsTitle: "Agregar al total", addToTotal: "Agregar esto al total",
    addonsHint: "Esto suele facturarse aparte. Marque lo que quiera para sumar su precio al total de cada hospital.",
    estimateLabel: "Estimar las tarifas que faltan",
    estimatedSmall: (keys) => (keys.includes("facility") ? "incl. tarifa del hospital estimada" : "incl. honorarios estimados"), totalAddons: "con extras",
    estimatedDoctor: (n) => `${n} incluyen honorarios médicos estimados`,
    estimatedFacility: (n) => `${n} incluyen una tarifa del hospital estimada`,
    estNote: "Los honorarios médicos de este total son una estimación nuestra: este hospital no publica ninguno.",
    estNoteFacility: "La tarifa del hospital de este total es una estimación nuestra: el archivo de este hospital no tiene un precio comparable del hospital para este servicio.",
    notInFile: "no aparece en el archivo de este hospital", estShort: "est.",
    missingList: (names) => `falta: ${names}`,
    missingAddon: (n) => `${n}: no aparece en el archivo de este hospital`,
    legendPartial: "Precio parcial: falta una tarifa",
    legendSite: "Anillo oscuro: una clínica, sala de emergencias u otro sitio que comparte los precios de su hospital",
    kindLabel: "Tipos de centro", kindSuggested: "sugerido para esta búsqueda", kindNone: "ninguno", kindMore: (first, n) => `${first} + ${n} más`,
    kinds: { hospital: "Hospitales", emergency: "Servicios de emergencia", urgent: "Atención urgente", clinic: "Clínicas", diagnostic: "Imágenes y laboratorios", surgery: "Centros de cirugía", behavioral: "Salud conductual", rehab: "Rehabilitación", other: "Otros sitios" },
    kindTags: { emergency: "Emergencias", urgent: "Atención urgente", clinic: "Clínica", diagnostic: "Imágenes/lab.", surgery: "Centro de cirugía", behavioral: "Salud conductual", rehab: "Rehab", other: "Otro" },
    siteNote: (parent) => `Comparte sus precios con ${parent}: un mismo archivo de precios cubre ambos, por lo que las cifras son iguales.`,
    alsoCovers: "El mismo archivo de precios también cubre:",
    cmsListedAs: (n) => `CMS registra este hospital como ${n}.`,
    approxPin: "El marcador se ubica por código postal, por lo que el lugar exacto puede variar.",
    billShowing: "Mostrando",
    variantShowing: "Versión",
    variantAll: "Todas las líneas juntas",
    variantNoteAll: "Algunos hospitales listan este código en líneas separadas para distintas versiones del servicio. El precio mostrado reúne todas las líneas; elija una versión para ver solo los hospitales que la listan por separado.",
    variantNoteOne: (v) => `Solo se muestran los hospitales que listan "${v}" en su propia línea (su precio para esa línea).`,
    variantWords: { "with contrast": "con contraste", "without contrast": "sin contraste", "with and without contrast": "con y sin contraste", "both sides": "ambos lados", "one side": "un lado", complete: "completo", limited: "limitado", screening: "de detección", diagnostic: "diagnóstico" },
    billChoice: { facility: "Tarifa del hospital", professional: "Tarifa del médico" },
    cashIsListNote: "El archivo de este hospital indica el mismo monto como precio en efectivo y como precio de lista en casi todas las líneas, así que lo mostramos solo como precio de lista, no como un precio en efectivo aparte.",
    cashSelfPayNote: "Precio en efectivo tomado de la línea \"Self Pay\" del hospital (su archivo no tiene columna de efectivo).",
    settingBilledAs: "Facturado como",
    settingChoice: { outpatient: "Ambulatorio", inpatient: "Hospitalizado" },
    kindAbout: "Sobre estos lugares",
    kindHints: {
      hospital: "Hospitales, incluidos otros campus del mismo sistema",
      emergency: "Servicios de emergencia que figuran en el archivo de precios de un hospital",
      urgent: "Atención urgente y sin cita que figura en el archivo de un hospital. La mayoría de los centros de atención urgente no figuran.",
      clinic: "Clínicas que figuran en el archivo de un hospital. La mayoría no figura, así que esto está lejos de ser todas.",
      diagnostic: "Sitios de imágenes y laboratorio que figuran en el archivo de un hospital",
      surgery: "Centros de cirugía que figuran en el archivo de un hospital",
      behavioral: "Unidades y hospitales de salud conductual que figuran en un archivo de precios",
      rehab: "Unidades y hospitales de rehabilitación",
      other: "Diálisis, infusión, cuidados paliativos, atención domiciliaria y sitios similares que figuran en un archivo de precios",
    },
    sitesHeading: "Sobre los lugares del mapa",
    sitesCounts: (n, parts) => `Ahora mismo: ${n} lugares además de los hospitales (${parts}).`,
    sitesBody: [
      "Todos los precios vienen del archivo de precios de un hospital. Un archivo cubre una licencia, y su encabezado enumera los lugares que esa licencia cubre: otros campus del hospital, servicios de emergencia, unidades de salud conductual y rehabilitación, y a veces clínicas. Mostramos cada uno como un marcador propio, con los mismos precios que el archivo del hospital.",
      "No tenemos la mayoría de las clínicas. Los consultorios y clínicas independientes no están obligados a publicar precios, y los archivos de los hospitales rara vez enumeran todos los consultorios. Solo aparecen los lugares que un archivo nombra, así que un mapa con pocas clínicas no significa que haya pocas.",
      "Solo mostramos los tipos de lugar que tienen sentido para lo que buscó (nadie tiene un bebé en una clínica). Los botones Mostrar activan o desactivan cualquier tipo, y escribir un nombre en el cuadro de Hospital encuentra un lugar de cualquier tipo.",
      "Las clínicas y la atención urgente no cobran tarifa de hospital, por lo que solo mostramos la tarifa del médico. Los precios de un sitio son los del archivo de su hospital: una clínica u otro sitio puede facturar distinto.",
      "Deducimos qué tipo de lugar es cada uno por su nombre, así que algunos probablemente estén mal clasificados (la ficha indica cuándo lo adivinamos). Los marcadores aproximados se ubican por código postal, no por dirección.",
      "El nombre de un hospital es el de su propio archivo de precios cuando difiere de la lista de CMS. La ficha también muestra el nombre de CMS.",
    ],
    siteSource: (parent) => `Figura como un lugar cubierto por el archivo de precios de ${parent}.`,
    siteGuess: "Deducimos qué tipo de lugar es por su nombre, así que puede estar mal clasificado.",
    reportMistake: "Informar de un error",
    reportGeneral: "¿Ve un error? Infórmenos",
    qaLink: "Calidad y cobertura de datos",
    qa: {
      title: "Calidad y cobertura de datos",
      intro: "Los hospitales publican sus propios archivos de transparencia de precios con muy poca validación federal. Nuestro control automatizado revisa cada archivo en cada actualización, filtra errores obvios de origen y marca archivos inusuales para que sepa qué está viendo.",
      updated: (d) => `Última revisión: ${d}.`,
      statCovered: (pct) => `Hospitales con precios (${pct}%)`,
      statCleaned: "Filas corruptas filtradas",
      statMissing: "Archivos faltantes o bloqueados",
      checksHeading: "Lo que encontraron nuestras revisiones",
      colCheck: "Revisión", colHospitals: "Hospitales", colStatus: "Tratamiento",
      handled: "Corregido", flagged: "Marcado",
      statesToggle: "Cobertura por estado",
      colState: "Estado", colCovered: "Con precios", colMissing: "Faltantes",
      docsText: "Registro completo de problemas, auditoría manual y código abierto:",
      docsRegister: "Registro de calidad de datos (GitHub)",
      docsSummary: "Resumen completo de QA (GitHub)",
      unavailable: "El resumen de calidad aún no está disponible para esta versión.",
      cardHeading: "Nota de calidad de datos del archivo de este hospital",
      cardMore: "Ver calidad y cobertura nacional",
      flagNotes: {
        ANCHOR_OUTLIER: "Algunos precios en el archivo de este hospital están muy lejos de hospitales cercanos; puede listar tarifas de visita completa en códigos individuales o tablas inusuales. Confirme con el hospital.",
        SPREAD_OUTLIER: "Algunos códigos de referencia en el archivo de este hospital muestran una diferencia inusualmente amplia entre planes (tarifas máximas más de 50× la típica).",
        NO_LIST_PRICE: "El archivo de este hospital omite el precio de lista en más de la mitad de las filas, por lo que algunas comprobaciones automáticas no pudieron ejecutarse.",
        STALE_DATA: "No se pudo descargar el archivo más reciente de este hospital; los precios mostrados son de una copia anterior.",
        ZERO_ROWS: "Se encontró un archivo de precios, pero estaba bloqueado, no se pudo leer o no contenía códigos públicos estándar.",
        NO_SOURCE: "Todavía no encontramos un archivo de precios funcional para este hospital.",
      },
      checkNames: {
        RULE_MULTIPLIER: "Multiplicadores, pesos DRG o porcentajes en la columna de dólares",
        RULE_ABSURD: "Tarifas >100× el precio de lista o ≥$1M en un código CPT",
        RULE_SENTINEL: "Medianas marcador 99999999+",
        RULE_NOTHING_PRICED: "Filas sin tarifa útil tras filtrar",
        CASH_IS_LIST: "La columna de efectivo repite el precio de lista (solo se muestra lista)",
        NO_LIST_PRICE: "Falta el precio de lista en >50% de las filas",
        ANCHOR_OUTLIER: "Precios de referencia ≥5× respecto al estado en 2+ códigos",
        SPREAD_OUTLIER: "Tarifa máxima >50× la tarifa típica en un código de referencia",
        STALE_DATA: "Usando copia anterior tras fallo de descarga",
        FALLBACK_USED: "Se leyó el formato alternativo tras fallar el principal",
        CMS_SCHEMA_INVALID: "No pasó el validador oficial de esquema de CMS",
        ZERO_ROWS: "Archivo ilegible, bloqueado o sin códigos públicos",
        NO_SOURCE: "Aún sin archivo de precios encontrado",
        NEEDS_MANUAL_FILE: "Archivo faltante o bloqueado que requiere enlace manual",
      },
    },
    sitePriceCaveat: "Estos son los precios del archivo del hospital. Una clínica u otro sitio puede facturar distinto.",
    dataMetaSites: (n) => ` Más otros ${n} lugares que esos archivos cubren.`,
    combinedTitle: "Tarifa del hospital + tarifa del médico",
    noFacilityNote: (kind) => `Aquí no hay tarifa de hospital: ${kind.toLowerCase()} no la cobra, por lo que solo se muestra la tarifa del médico.`,
    doctorOnlySmall: "solo tarifa del médico",
    partialNote: (missing) => `Solo una parte del total: ${missing} no está en el archivo de este hospital, así que su total será mayor.`,
    missingShort: { facility: "la tarifa del hospital", professional: "los honorarios del médico" },
    caseLabel: "Mostrar",
    caseBest: "Mejor caso", caseTypical: "Típico", caseWorst: "Peor caso",
    caseNote: { best: "Mostrando el mejor caso: el percentil 10 de lo que pagaron las aseguradoras.", worst: "Mostrando el peor caso: el percentil 90 de lo que pagaron las aseguradoras." },
    caseLine: (lo, mid, hi) => `Mejor caso ${lo} · Típico ${mid} · Peor caso ${hi}`,
    noSpread: "Este hospital no reportó un rango, así que los tres casos muestran la cifra típica.",
    barTitle: (lo, mid, hi) => `Mejor ${lo} · Típico ${mid} · Peor ${hi}`,
    estimatedNote: (n, t) => `${n === t ? "Todas" : `${n} de ${t}`} las tarifas de seguros de este hospital aquí son la mediana de lo que la aseguradora realmente pagó en el último año. El archivo del hospital las indica como un porcentaje de los cargos, no como un precio fijo en dólares.`,
    noDollarRate: "Este hospital no publica una tarifa en dólares para esta selección. Abajo se muestran sus precios en efectivo y de lista.",
    groupPartial: "Solo se publica una parte del total",
    groupUnpriced: "Sin precio publicado para esta selección (se muestra el precio en efectivo o de lista si existe)",
    cashShort: "precio en efectivo", listShort: "precio de lista",
    noCashInline: "sin precio efectivo",
    cashEstInline: "estimado con los otros precios en efectivo de este hospital",
    cashEstNote: (pct, n) => `Precio en efectivo estimado: este hospital no publica uno para este procedimiento, pero sí publica precios en efectivo de ${n} otros procedimientos ambulatorios, a una mediana del ${pct}% de la tarifa típica de las aseguradoras. Aplicamos esa proporción aquí. Suele estar dentro de un 25%, pero no es un precio que el hospital haya publicado.`,
    cashInpatientNote: "No se publica un precio en efectivo. Los hospitales rara vez lo publican para una hospitalización, y no lo estimamos.",
    settingTag: { inpatient: "hospitalización", outpatient: "ambulatorio" },
    settingLine: { inpatient: "Hospitalización: una estadía de una o más noches, facturada como un paquete.", outpatient: "Ambulatorio: usted regresa a casa el mismo día." },
    settingSummary: {
      inpatient: "Hospitalización: se factura como una estadía en el hospital (pasa la noche).",
      outpatient: "Ambulatorio: se factura como un procedimiento después del cual regresa a casa el mismo día.",
      mixed: "Algunos hospitales lo facturan como hospitalización y otros como procedimiento ambulatorio; cada fila indica cuál.",
    },
    fullTotals: (n) => `${n} publican la tarifa del hospital y los honorarios del médico`,
    settings: { inpatient: "hospitalización", outpatient: "ambulatorio", both: "" },
    notIncluded: "Se puede cobrar aparte",
    notYourBill: "Esto no es lo que usted pagará. Con seguro, su parte depende del deducible, copago y coseguro de su plan. Sin seguro, pregunte al hospital por su programa de asistencia financiera; podría calificar para un descuento o atención gratuita.",
    source: (d) => `Del archivo de precios del hospital, publicado el ${d}.`,
    sourceLink: "Archivo de precios",
    dataMeta: (n, states, a, b) => `Datos de ${n} archivos de precios de hospitales (${states}) publicados entre ${a} y ${b}. Datos de Medicare: CMS.`,
    coverageBadge: (states) => (states ? `Datos de ${states}` : "Datos de precios de hospitales de EE. UU."),
    coverageNote: (states, all) => (all
      ? "Incluye datos de precios de hospitales de los 50 estados y D.C., tomados de archivos que los hospitales deben publicar por ley. Busque por procedimiento y código postal o estado, o explore el mapa."
      : states
        ? `Actualmente incluye datos de precios de hospitales de ${states}. Más estados vienen en camino — busque o desplace el mapa para explorar.`
        : "Busque o desplace el mapa para explorar precios publicados por hospitales."),
    outOfCoverage: (states) => (states
      ? `Este código postal está fuera de los estados actualmente en nuestros datos (${states}).`
      : "Este código postal está fuera de los estados actualmente en nuestros datos."),
    examples: ["Tener un bebé", "Mamografía", "Resonancia del cerebro", "Colonoscopia", "Reemplazo de rodilla", "Sala de emergencias"],
    codeResult: "código",
    qualityOverall: "Calificación general de CMS",
    qualityExperience: "Calificación de experiencia del paciente",
    qualitySafety: "Seguridad frente al promedio nacional",
    qualityHipKnee: "Complicaciones de cadera/rodilla frente al promedio nacional",
    stars: (n) => `${n} de 5 estrellas`,
    compare: { better: "Mejor", same: "Sin diferencia", worse: "Peor" },
    qualitySource: "Datos de calidad: CMS Care Compare.",
    sortLabel: "Ordenar por", sortPrice: "Precio", sortDistance: "Distancia", sortRating: "Calificación de CMS", sortExperience: "Calificación de pacientes",
    bestValue: "Mejor en general",
    bestValueHint: "Mejor calificación entre hospitales con precio en la mitad más baja del rango, sin alertas de seguridad por debajo del promedio.",
    listCms: "CMS", listExperience: "Pacientes",
    noMatches: (q) => `Sin resultados para “${q}”.`,
    noCodeSignal: (c) => `Ningún hospital de nuestros datos publica un precio para el código ${c}.`,
    categoryLabel: "Tipo de servicio (clasificación de CMS)",
    autoLabelNote: "Este título en lenguaje sencillo lo escribimos automáticamente y puede no ser exacto. El código de facturación sí es exacto.",
    whatsCovered: "Ver procedimientos",
    faqTitle: "Procedimientos que puede buscar",
    faqIntro: "Solo tenemos precios para atención que la mayoría de los hospitales factura de forma similar, usando archivos que deben publicar por ley. Si no aparece en esta lista, todavía no lo tenemos.",
    explainThis: "(explicar esto)",
    explain: {
      typical: "La tarifa negociada media que este hospital reportó para planes comerciales (seguro del empleador o individual) en este código. Si no tiene ninguna registrada, se usa la media de todas las tarifas negociadas que encontramos, de cualquier aseguradora. Para estimar lo que pagaría: revise su tarjeta de seguro o los documentos de su plan para conocer su porcentaje de coseguro. Antes de alcanzar su deducible, las reglas del seguro exigen que se le facture casi esta tarifa negociada completa, no el precio de lista. Una vez alcanzado su deducible, normalmente pagaría esta tarifa multiplicada por su porcentaje de coseguro (un coseguro del 20% ≈ esta tarifa × 0.2). Si su plan no muestra un porcentaje de coseguro, asuma el monto completo hasta alcanzar su deducible. Si su aseguradora decide que este servicio no está cubierto, esta tarifa no aplica en absoluto — normalmente le facturarían una tarifa aparte, a menudo mucho más alta, que tampoco suele contar para su deducible ni para su máximo de gastos de bolsillo.",
      cash: "El precio de autopago que el hospital publica — lo que cobra a alguien sin seguro. Algunos hospitales ofrecen un descuento mayor o un plan de pago si lo solicita, y eso no aparece aquí.",
      cashEstimate: "El hospital no publica un precio en efectivo para este procedimiento, así que lo estimamos. Los hospitales que publican precios en efectivo de muchos procedimientos ambulatorios suelen fijarlos en una proporción estable de lo que pagan las aseguradoras. Tomamos la proporción mediana de este hospital en sus otros procedimientos ambulatorios y la aplicamos a la tarifa típica de las aseguradoras de este procedimiento. En pruebas con precios que los hospitales sí publicaron, quedó dentro de un 25% en el 88% de los procedimientos. Es una estimación, no un precio publicado, y solo la hacemos para procedimientos ambulatorios en hospitales con proporciones consistentes.",
      list: "El precio de lista completo del hospital antes de cualquier descuento. Casi nadie paga esto: las aseguradoras lo negocian a la baja, y hasta a los pacientes que pagan en efectivo se les suele ofrecer una tarifa menor si la piden.",
      medicare: "Lo que Medicare realmente le pagó a este hospital en promedio por este diagnóstico, según datos de reclamos de CMS. Un punto de referencia público para comparar, no una tarifa que le cobrarían a usted.",
      range: "El 80% central (percentil 10 al 90) de todas las tarifas negociadas que este hospital reportó para este código, reunidas de todas las líneas, aseguradoras y planes. El mismo código suele tener precios muy distintos según el plan, y un hospital puede listar un código en varias líneas (otro alcance, lado o departamento), así que el rango puede ser amplio.",
      variants: "Un código de facturación puede cubrir servicios relacionados que los hospitales cobran en líneas separadas: con o sin contraste, un lado o ambos, un examen completo o limitado, de detección o diagnóstico. Lo leemos de la descripción de cada hospital en la línea, así que un hospital con una sola línea para el código no se divide. La cifra reunida mezcla todas las líneas; una versión muestra solo las líneas descritas así.",
      lines: "El archivo de precios de este hospital lista este código en varias líneas con precios de lista distintos. Un código de facturación puede cubrir servicios relacionados (un lado o ambos, con o sin contraste, otro departamento o lista de precios) que el código por sí solo no distingue, así que la cifra típica y el rango de arriba reúnen todas esas líneas. Pregunte al hospital qué línea corresponde a su atención.",
      insurers: "Si su aseguradora y plan aparecen abajo, esa es la tarifa negociada específica reportada para usted — más precisa que la tarifa típica de arriba. Un plan que no aparece aquí no es gratis — simplemente no tiene precio en el archivo de este hospital, o no pudimos identificar su aseguradora. Para estimar lo que pagaría: revise su tarjeta de seguro o los documentos de su plan para conocer su porcentaje de coseguro. Antes de alcanzar su deducible, las reglas del seguro exigen que se le facture casi la tarifa negociada completa, no el precio de lista. Una vez alcanzado su deducible, normalmente pagaría esa tarifa multiplicada por su porcentaje de coseguro (un coseguro del 20% ≈ tarifa × 0.2). Si su plan no muestra un porcentaje de coseguro, asuma el monto completo hasta alcanzar su deducible. Si su aseguradora decide que este servicio no está cubierto, la tarifa negociada no aplica en absoluto — normalmente le facturarían una tarifa aparte, a menudo mucho más alta, que tampoco suele contar para su deducible ni para su máximo de gastos de bolsillo.",
      estimate: (all) => { const i = all.professional || {}; return `La mayoría de los archivos de precios no incluyen los honorarios del médico, porque los médicos suelen cobrar aparte. Para dar un total combinado de todos modos, los estimamos y marcamos cada estimación. Cómo: (1) vemos dónde queda la tarifa de este hospital entre los ${i.nSource ?? "cercanos"} hospitales de esta zona que la publican, del más barato al más caro. (2) Tomamos los honorarios del médico en el lugar equivalente entre los ${i.nPublished ?? "cercanos"} hospitales que sí publican honorarios. (3) Los hospitales más caros no siempre tienen médicos más caros: donde se publican ambos (${i.nBoth ?? 0} hospitales aquí) la relación es débil (correlación ${(i.rho ?? 0).toFixed(2)}, donde 1 es perfecta), así que acercamos la estimación al centro en esa misma medida. Los mejores y peores casos usan los percentiles 25 y 75 de los honorarios publicados, por eso el rango es amplio a propósito. Es una suposición, no los honorarios reales de este hospital. Desmarque "Estimar las tarifas que faltan" para ver solo números publicados.`; },
      estimateFacility: (all) => { const i = all.facility || {}; return `Algunos hospitales publican los honorarios del médico para este servicio pero no un precio comparable del hospital: a menudo hospitales pequeños que facturan por partida y no por caso. Para dar un total combinado de todos modos, estimamos la tarifa del hospital y marcamos cada estimación. Cómo: (1) vemos dónde queda el honorario del médico de este hospital entre los ${i.nSource ?? "cercanos"} hospitales de esta zona que lo publican. (2) Tomamos la tarifa del hospital en el lugar equivalente entre los ${i.nPublished ?? "cercanos"} hospitales que sí la publican. (3) Ambas se mueven juntas solo débilmente (correlación ${(i.rho ?? 0).toFixed(2)} entre ${i.nBoth ?? 0} hospitales que publican ambas), así que acercamos la estimación al centro en esa misma medida. Las tarifas de hospital también varían según su tamaño, lo cual esto no captura, por eso el rango (percentiles 25 a 75 de las tarifas publicadas) es amplio. Es una suposición, no el precio real de este hospital. Desmarque "Estimar las tarifas que faltan" para ver solo números publicados.`; },
      cashVsPlan: "Con qué frecuencia el precio del plan es menor que el precio en efectivo del hospital. \"Aquí\" cuenta los hospitales de su lista actual; la cifra general cuenta todos los hospitales que tenemos para este procedimiento. En atención facturada en piezas se mira la factura principal (la del hospital). ✅ significa que el plan suele ser mejor que el efectivo (70% de los hospitales o más); ⚠️ significa que el efectivo suele costar igual o menos (menos de 55%); ⚖️ significa que ambos son casi iguales o que es mixto (entre ambos). Los planes difieren mucho: Medicare Advantage y Medicaid suelen ser mejores que el efectivo, mientras que algunas redes y reprecificadores (por ejemplo MultiPlan o First Health) normalmente no. Esto compara precios, no lo que usted pagaría: su deducible y coseguro siguen aplicando.",
      cases: "Algunos archivos de precios incluyen lo que las aseguradoras realmente pagaron en el último año: una mediana más los percentiles 10 y 90. El mejor caso es el percentil 10 (las aseguradoras pagaron menos que eso en aproximadamente 1 de cada 10 casos) y el peor caso es el 90 (pagaron más en aproximadamente 1 de cada 10). Tomamos el valor central entre los planes del hospital, igual que la cifra típica. Donde un hospital no reporta un rango, los tres muestran la cifra típica. Es historia, no una garantía: su precio depende de su plan, su atención y extras que se facturan aparte. En servicios facturados en piezas, se suman los rangos de las piezas, lo cual es solo una guía aproximada.",
      combined: "Parte de la atención se factura en más de una pieza, como la tarifa del hospital y los honorarios del médico por separado. Cada hospital publica esas piezas en su propio archivo de precios. Sumamos las piezas que publica el hospital, según lo que elija en el selector de seguro (la tarifa típica de seguro, el precio en efectivo o la tarifa de su plan), así que el total sigue su selección. Algunos archivos omiten una pieza, a menudo los honorarios del médico porque los médicos cobran aparte. Esos casos se muestran como \"solo tarifa del hospital\" o \"solo honorarios del médico\", después de los totales completos y sin color, para que nunca parezcan más baratos que un hospital que incluye ambas piezas. Pueden cobrarse aparte extras como la anestesia o el cuidado del recién nacido. Un total no es su factura: su deducible, copago y coseguro siguen aplicando.",
      nonContracted: "Lo que este hospital anota para los miembros de planes con los que no tiene contrato, normalmente su precio de lista completo. No es una tarifa negociada, por eso no cuenta en la tarifa típica ni en el rango. Puede aplicar si su plan es de otro estado, o simplemente no es uno que este hospital liste (por ejemplo un plan de otro estado sin acuerdo local). Si eligió una aseguradora arriba, esta es la cifra de esa aseguradora cuando el hospital la lista; si no, es el valor central de lo que el hospital lista para planes no listados. Cuando un hospital no lista ninguna cifra para planes no listados, mostramos el precio más alto que sí lista (su tarifa negociada, de lista o en efectivo más alta): lo que se factura a un plan no listado podría ser igual o mayor. En la atención facturada en piezas se suman las piezas, y un + significa que una pieza no estaba listada. Las reglas de su plan para atención fuera de la red y fuera del estado determinan lo que realmente debe, así que revise su explicación de beneficios.",
      cmsRating: "La calificación oficial de CMS en estrellas para la calidad general del hospital (1 a 5 estrellas), de los datos \"Hospital General Information\" de Care Compare. Combina docenas de medidas — mortalidad, seguridad, reingresos, experiencia del paciente y atención oportuna y eficaz — en una sola puntuación. No todos los hospitales reciben una calificación; algunos no reportan suficientes medidas para ser calificados.",
      experienceRating: "La calificación en estrellas de la encuesta HCAHPS de CMS (1 a 5 estrellas), de una encuesta estandarizada a pacientes dados de alta. Resume cómo calificaron los pacientes aspectos como la comunicación con médicos y enfermeras, la capacidad de respuesta del personal, el manejo del dolor y la limpieza y tranquilidad — no resultados clínicos.",
    },
  },
};

// "Copy for AI" (see aiBox): the buttons, and the labels of the text people copy into an AI chat.
STRINGS.en.ai = {
  copy: "Copy for AI", copied: "Copied", copiedPaste: "Copied: paste it into the chat", copyFailed: "Couldn't copy: select the text below instead",
  ask: (n) => `Ask ${n}`,
  note: "Opens the AI's own site, where its terms apply. Nothing is sent until you send it there.",
  noteCopyFirst: "This is too long to fit in a link, so those buttons copy it first: paste it into the chat.",
  see: (n) => `See what's copied (${n.toLocaleString("en-US")} characters)`,
  short: (url) => `I'm looking at hospital prices on the Medical Cost Map (${url}). I've copied the data and will paste it in my next message. Please wait for it, then help me understand it.`,
  listLead: (what, code, where, plan, url) => `Medical Cost Map (medical-costs.usefulailab.org): hospital prices for "${what}"${code ? ` (${code})` : ""}${where ? `, ${where}` : ""}. Price shown: ${plan}. Page: ${url}`,
  cardLead: (what, code, hosp, url) => `Medical Cost Map (medical-costs.usefulailab.org): the price of "${what}"${code ? ` (${code})` : ""} at ${hosp}. Page: ${url}`,
  nearZip: (zip, d) => (d ? `within ${d} miles of ZIP ${zip}` : `near ZIP ${zip}, any distance`),
  inState: (s) => `in ${s}`,
  matching: (q) => `hospitals matching "${q}"`,
  listCounts: (t, p, u, n, multi) => `Hospitals in this search: ${t} publish ${multi ? "a complete price (every bill)" : "a price"}` +
    `${p ? `, ${p} a partial price (a bill missing)` : ""}${u ? `, ${u} list it with no dollar price under this filter` : ""}${n ? `, ${n} publish nothing for it` : ""}.`,
  listStats: (min, lo, med, hi, max, n, complete) => `Across the ${n} ${complete ? "" : "partial "}prices: lowest ${min}, middle (median) ${med}, highest ${max}; the middle half are ${lo}–${hi}.`,
  listTable: (n, total) => (n < total ? `The ${n} cheapest of ${total} hospitals listed with a price:` : `All ${total} hospitals listed with a price, cheapest first:`),
  fullList: (url) => `The rest are on the page: ${url}`,
  fullCard: (url) => `The rest are on the page: ${url}`,
  colRank: "#", colHospital: "Hospital", colCity: "City", colPrice: "Price", colIncludes: "Bills included", colCash: "Cash price", colInsurer: "Insurer",
  colMiles: "Miles", colCms: "CMS stars", colExperience: "Patient stars", colId: "CMS ID",
  colBill: "Bill", colCode: "Code", colRange: "Insurers pay (middle 80%, number of rates)", colMedicare: "Medicare paid, average", colPlanType: "Plan type", colRate: "Rate",
  estimated: "≈ marks a total that includes a fee we estimated, because the hospital's file leaves it out (doctors often bill separately).",
  partialCmp: "A + after a figure in the comparison column means the hospital publishes it for only some of the bills, so the full amount is higher.",
  cardAddress: (addr, ccn) => `Address: ${addr}. CMS ID ${ccn}.`,
  cardPrice: (plan, v, bills, partial) => `${plan}: ${v}${bills ? ` (${bills})` : ""}${partial ? "; a bill is missing from the hospital's file" : ""}.`,
  cardSpread: (lo, typ, hi) => `What insurers paid over the past year: best case ${lo}, typical ${typ}, worst case ${hi}.`,
  quality: (q) => `Quality (CMS Care Compare): ${q}.`,
  notPublished: "not published",
  national: "all U.S. hospitals",
  billsTable: "Bill by bill:",
  insurersTable: (bill, n, total) => `Rates by insurer${bill ? `, ${bill.toLowerCase()}` : ""} (${n < total ? `the ${n} lowest of ${total}` : `all ${total}`}, lowest first):`,
  sources: (dates) => `Source: each hospital's own price file, which federal law requires it to publish${dates ? ` (published ${dates})` : ""}; star ratings from CMS Care Compare.`,
  cardSource: (d, file) => `Source: the hospital's price file, published ${d}.${file ? ` File: ${file}` : ""}`,
  medicareSource: "Medicare figures: what Medicare paid, from CMS's public data (data.cms.gov).",
  caveat: "These are prices hospitals publish (list prices, cash prices and rates agreed with insurers), not anyone's bill: what a person pays depends on their deductible, copay or coinsurance, and doctors may bill separately.",
  typicalCaveat: "\"Typical insurer rate\" is the middle of the rates the hospital has agreed with insurers, not what one particular plan pays.",
  listQuestion: "Question: Which of these hospitals look like good value, and what should I ask before booking?",
  cardQuestion: "Question: Is this a reasonable price for this, and what should I ask the hospital before I go?",
  instruction: "Please answer from this data. If something isn't in it, say so rather than guessing.",
};
STRINGS.es.ai = {
  copy: "Copiar para IA", copied: "Copiado", copiedPaste: "Copiado: péguelo en el chat", copyFailed: "No se pudo copiar: seleccione el texto de abajo",
  ask: (n) => `Preguntar a ${n}`,
  note: "Abre el sitio de la IA, donde rigen sus condiciones. No se envía nada hasta que usted lo envíe allí.",
  noteCopyFirst: "Es demasiado largo para un enlace, así que esos botones lo copian primero: péguelo en el chat.",
  see: (n) => `Ver lo que se copia (${n.toLocaleString("es-US")} caracteres)`,
  short: (url) => `Estoy viendo precios de hospitales en el Mapa de Costos Médicos (${url}). Copié los datos y los pegaré en mi próximo mensaje. Espere a recibirlos y luego ayúdeme a entenderlos.`,
  listLead: (what, code, where, plan, url) => `Mapa de Costos Médicos (medical-costs.usefulailab.org): precios de hospitales para "${what}"${code ? ` (${code})` : ""}${where ? `, ${where}` : ""}. Precio mostrado: ${plan}. Página: ${url}`,
  cardLead: (what, code, hosp, url) => `Mapa de Costos Médicos (medical-costs.usefulailab.org): el precio de "${what}"${code ? ` (${code})` : ""} en ${hosp}. Página: ${url}`,
  nearZip: (zip, d) => (d ? `a menos de ${d} millas del código postal ${zip}` : `cerca del código postal ${zip}, a cualquier distancia`),
  inState: (s) => `en ${s}`,
  matching: (q) => `hospitales que coinciden con "${q}"`,
  listCounts: (t, p, u, n, multi) => `Hospitales en esta búsqueda: ${t} publican ${multi ? "un precio completo (todas las facturas)" : "un precio"}` +
    `${p ? `, ${p} un precio parcial (falta una factura)` : ""}${u ? `, ${u} lo listan sin precio en dólares con este filtro` : ""}${n ? `, ${n} no publican nada para esto` : ""}.`,
  listStats: (min, lo, med, hi, max, n, complete) => `Entre los ${n} precios${complete ? "" : " parciales"}: el más bajo ${min}, el del medio (mediana) ${med}, el más alto ${max}; la mitad central está entre ${lo} y ${hi}.`,
  listTable: (n, total) => (n < total ? `Los ${n} más baratos de ${total} hospitales con precio:` : `Los ${total} hospitales con precio, del más barato al más caro:`),
  fullList: (url) => `El resto está en la página: ${url}`,
  fullCard: (url) => `El resto está en la página: ${url}`,
  colRank: "#", colHospital: "Hospital", colCity: "Ciudad", colPrice: "Precio", colIncludes: "Facturas incluidas", colCash: "Precio en efectivo", colInsurer: "Aseguradora",
  colMiles: "Millas", colCms: "Estrellas CMS", colExperience: "Estrellas pacientes", colId: "ID de CMS",
  colBill: "Factura", colCode: "Código", colRange: "Pagan las aseguradoras (80% central, número de tarifas)", colMedicare: "Pagó Medicare, promedio", colPlanType: "Tipo de plan", colRate: "Tarifa",
  estimated: "≈ marca un total que incluye una tarifa que estimamos, porque el archivo del hospital no la incluye (los médicos suelen cobrar aparte).",
  partialCmp: "Un + después de una cifra en la columna de comparación significa que el hospital la publica solo para algunas de las facturas, así que el monto completo es mayor.",
  cardAddress: (addr, ccn) => `Dirección: ${addr}. ID de CMS ${ccn}.`,
  cardPrice: (plan, v, bills, partial) => `${plan}: ${v}${bills ? ` (${bills})` : ""}${partial ? "; falta una factura en el archivo del hospital" : ""}.`,
  cardSpread: (lo, typ, hi) => `Lo que pagaron las aseguradoras en el último año: mejor caso ${lo}, típico ${typ}, peor caso ${hi}.`,
  quality: (q) => `Calidad (CMS Care Compare): ${q}.`,
  notPublished: "no publicado",
  national: "todos los hospitales de EE. UU.",
  billsTable: "Factura por factura:",
  insurersTable: (bill, n, total) => `Tarifas por aseguradora${bill ? `, ${bill.toLowerCase()}` : ""} (${n < total ? `las ${n} más bajas de ${total}` : `las ${total}`}, de menor a mayor):`,
  sources: (dates) => `Fuente: el archivo de precios de cada hospital, que la ley federal le exige publicar${dates ? ` (publicado ${dates})` : ""}; estrellas de CMS Care Compare.`,
  cardSource: (d, file) => `Fuente: el archivo de precios del hospital, publicado ${d}.${file ? ` Archivo: ${file}` : ""}`,
  medicareSource: "Cifras de Medicare: lo que pagó Medicare, de los datos públicos de CMS (data.cms.gov).",
  caveat: "Son precios que publican los hospitales (precios de lista, en efectivo y tarifas acordadas con aseguradoras), no la factura de nadie: lo que paga una persona depende de su deducible, copago o coseguro, y los médicos pueden cobrar aparte.",
  typicalCaveat: "\"Tarifa típica de seguro\" es el valor central de las tarifas que el hospital acordó con las aseguradoras, no lo que paga un plan en particular.",
  listQuestion: "Pregunta: ¿Cuáles de estos hospitales parecen buena opción por su precio, y qué debo preguntar antes de reservar?",
  cardQuestion: "Pregunta: ¿Es un precio razonable para esto, y qué debo preguntar al hospital antes de ir?",
  instruction: "Responda con estos datos. Si algo no está en ellos, dígalo en lugar de adivinar.",
};

const KINDS = ["hospital", "emergency", "urgent", "clinic", "diagnostic", "surgery", "behavioral", "rehab", "other"];

const state = {
  lang: localGet("lang") || ((globalThis.navigator?.language || "en").startsWith("es") ? "es" : "en"),
  services: [], codes: null, hospitals: [], byCcn: new Map(), zips: null, meta: null,
  item: null,          // the selected service or code, in service shape
  insurance: "typical",
  zip: "", distance: 25, sort: "price", hospQuery: "",
  kinds: new Set(["hospital"]),  // which kinds of place to show; each service or code sets its own defaults (siteKinds)
  pending: null,        // a procedure picked in the search box, waiting for the Search button
  stateSel: "",         // the state being searched: chosen, or worked out from the ZIP
  openCcn: null,        // the hospital whose card is open: part of the shared link
  included: new Set(),  // add-on ids ticked for the current service (epidural, newborn care, ...)
  pendingInc: null,     // add-ons named in a shared link, applied when the service loads
  estimate: true,       // fill in a missing doctor's fee with an estimate
  estInfo: null,
  scenario: "typical",  // typical | best | worst: which point of the reported spread to compare
  map: null, mapReady: null, lastRows: [], activeCcn: null,
};

function starGlyphs(n) { return "★".repeat(n) + "☆".repeat(5 - n); }

function localGet(k) { try { return localStorage.getItem(k); } catch { return null; } }
function localSet(k, v) { try { localStorage.setItem(k, v); } catch { /* private mode */ } }
const t = (k) => STRINGS[state.lang][k];
const $ = (id) => document.getElementById(id);
const fold = (s) => (s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
const name = (n) => (typeof n === "string" ? n : n?.[state.lang] || n?.en || "");

function money(v) {
  if (v == null) return "—";
  const digits = v < 10 ? 2 : 0;
  return new Intl.NumberFormat(state.lang === "es" ? "es-US" : "en-US", {
    style: "currency", currency: "USD", maximumFractionDigits: digits, minimumFractionDigits: digits,
  }).format(v);
}
function date(iso) {
  if (!iso) return "";
  if (!/^\d{4}-\d{2}-\d{2}$/.test(iso)) return iso;
  return new Date(iso + "T12:00:00").toLocaleDateString(state.lang === "es" ? "es-US" : "en-US", { year: "numeric", month: "short", day: "numeric" });
}
async function fetchJSON(url, opts) {
  const r = await fetch(url, opts);
  if (!r.ok) throw new Error(`${url}: ${r.status}`);
  return r.json();
}
const getJSON = (path) => fetchJSON(DATA + path);

// --- prices --------------------------------------------------------------------------

/** The headline number for one hospital's price record under the current insurance filter. */
function priceFor(rec) {
  const typ = typicalPrice(rec);
  if (typ == null || state.scenario === "typical") return typ;
  const r = spreadFor(rec);
  if (!r) return typ;
  return state.scenario === "best" ? Math.min(r[0], typ) : Math.max(r[1], typ);
}
/** [low, high] the hospital reports for the current insurance filter (10th/90th percentile of what
 *  insurers paid), or null when it reports no spread. */
function spreadFor(rec) {
  const ins = state.insurance;
  if (ins === "typical") return rec.products?.commercial != null ? rec.product_range?.commercial || null : (rec.neg_lo != null ? [rec.neg_lo, rec.neg_hi] : null);
  if (ins === "cash") return null;
  if (ins.startsWith("product:")) return rec.product_range?.[ins.slice(8)] || null;
  return rec.insurer_range?.[ins] || null;
}
function typicalPrice(rec) {
  if (!rec) return null;
  const ins = state.insurance;
  if (ins === "typical") return rec.products?.commercial ?? rec.neg_median ?? null;
  if (ins === "cash") return rec.cash ?? null;
  if (ins.startsWith("product:")) return rec.products?.[ins.slice(8)] ?? null;
  return rec.insurers?.[ins] ?? null;
}
const shortName = (comp) => STRINGS[state.lang].rolesShort[comp.role] || name(comp.name) || comp.role;
const missingName = (comp) => STRINGS[state.lang].missingShort[comp.role] || name(comp.name);
/** Rank of a value in a sorted list, 0 (lowest) to 1 (highest); ties share their midpoint. */
function percentRank(sorted, v) {
  let below = 0, equal = 0;
  for (const x of sorted) { if (x < v) below++; else if (x === v) equal++; }
  return (below + equal / 2) / sorted.length;
}
function spearman(a, b) {
  const rank = (v) => { const idx = v.map((x, i) => i).sort((i, j) => v[i] - v[j]); const r = new Array(v.length); let i = 0;
    while (i < idx.length) { let j = i; while (j + 1 < idx.length && v[idx[j + 1]] === v[idx[i]]) j++; for (let k = i; k <= j; k++) r[idx[k]] = (i + j) / 2; i = j + 1; } return r; };
  const ra = rank(a), rb = rank(b), n = a.length, ma = ra.reduce((x, y) => x + y, 0) / n, mb = rb.reduce((x, y) => x + y, 0) / n;
  let c = 0, va = 0, vb = 0;
  for (let i = 0; i < n; i++) { c += (ra[i] - ma) * (rb[i] - mb); va += (ra[i] - ma) ** 2; vb += (rb[i] - mb) ** 2; }
  return va && vb ? c / Math.sqrt(va * vb) : 0;
}
/** Fill a missing hospital fee or doctor's fee with an estimate. Where the hospital's published fee ranks
 *  among the same kind of fee elsewhere is mapped onto the same point of the other fee's published
 *  values, pulled toward the middle by how weakly the two actually move together (the measured rank
 *  correlation). Best/worst use the 25th/75th percentile of the published fees, so an estimate always
 *  carries a wide range. Only a published fee is ever used as the starting point. */
function estimateMissingFees(list) {
  state.estInfo = {};
  if (!list.length) return;
  // The comparison pool is every hospital whose prices are loaded nearby, not just those inside the
  // distance filter: a few dozen hospitals give a steadier rank and correlation than a handful.
  const pool = state.hospitals.filter((h) => !h.isSite).map((h) => partsFor(state.item, h.ccn));
  const at = (parts, key) => parts.findIndex((p) => p.key === key);
  for (const [target, source] of [["professional", "facility"], ["facility", "professional"]]) {
    const ti = at(list[0].parts, target), si = at(list[0].parts, source);
    if (ti < 0 || si < 0) continue;
    const S_ = pool.map((ps) => ps[si].typ).filter((v) => v != null).sort((a, b) => a - b);
    const published = pool.filter((ps) => ps[ti].typ != null);
    if (S_.length < 8 || published.length < 8) continue;
    const T = published.map((ps) => ps[ti].typ).sort((a, b) => a - b);
    const both = pool.filter((ps) => ps[si].typ != null && ps[ti].typ != null);
    const rho = both.length >= 8 ? Math.max(0, spearman(both.map((ps) => ps[si].typ), both.map((ps) => ps[ti].typ))) : 0;
    const p25 = quantile(T, 0.25), p75 = quantile(T, 0.75);
    let n = 0;
    for (const r of list) {
      const src = r.parts[si], dst = r.parts[ti];
      if (dst.typ != null || src.typ == null || src.est) continue;
      const typ = quantile(T, 0.5 + rho * (percentRank(S_, src.typ) - 0.5));
      const lo = Math.min(typ, p25), hi = Math.max(typ, p75);
      Object.assign(dst, { typ, lo, hi, est: true, price: state.scenario === "best" ? lo : state.scenario === "worst" ? hi : typ });
      n++;
    }
    state.estInfo[target] = { n, nSource: S_.length, nPublished: published.length, nBoth: both.length, rho };
  }
}
/** Where an outpatient bill has no cash price, estimate one from the hospital's own cash prices elsewhere: hospitals that
 *  list cash for many outpatient procedures price them at a steady share of what insurers pay (cash_ratio in
 *  hospitals.json: that share, how many procedures it rests on, how consistent it is; only published where it is
 *  consistent). Inpatient stays are never estimated: far too few hospitals list a cash price for them. */
function estimateMissingCash(list) {
  for (const r of list) {
    const ratio = state.byCcn.get(priceId(r.h))?.cash_ratio;
    if (!ratio) continue;
    for (const p of r.parts) {
      const rec = p.rec;
      if (p.cash != null || !rec || p.est || p.ins == null) continue;
      if (!["CPT", "HCPCS"].includes(rec.code_type) || rec.setting === "inpatient") continue;
      p.cash = p.ins * ratio[0];
      p.cashEst = { ratio: ratio[0], n: ratio[1] };
    }
  }
}
const FLAG_ICONS = { better: "✅", same: "⚖️", worse: "⚠️" };   // plan beats cash / about the same / costs more
const FLAG_BETTER_PCT = 70, FLAG_WORSE_PCT = 55;               // % of hospitals where the plan beats cash
const FLAG_SAME_TOLERANCE = 0.05;                              // a price within 5% of cash counts as the same
const flagKindForPct = (pct) => (pct >= FLAG_BETTER_PCT ? "better" : pct < FLAG_WORSE_PCT ? "worse" : "same");
/** The icon for a [hospitals, % beating cash, median rate/cash] stat: ✅, ⚖️ or ⚠️ ("" if too few hospitals). */
function flagIcon(stat) {
  if (!stat || stat[0] < 8) return "";
  return FLAG_ICONS[flagKindForPct(stat[1])];
}
const flagKindOf = (icon) => Object.keys(FLAG_ICONS).find((k) => FLAG_ICONS[k] === icon);
/** The comparison stat for the plan currently selected: the typical insurer rate, or one insurer. */
function planStat(svc) {
  const ins = state.insurance, c = svc?.cash_cmp;
  if (!c || ins === "cash" || ins.startsWith("product:")) return ins === "typical" ? c?.typical : null;
  return ins === "typical" ? c.typical : c[ins];
}
/** Every bill a hospital publishes for the selected item (hospital fee, doctor's fee, ...), each
 *  with its price under the current insurance filter. People pay the sum, so rows() adds the
 *  bills up, and flags a hospital whose file is missing one of them. */
/** Bills of the same role are alternatives (knee replacement has a hospital-stay and an outpatient
 *  hospital fee), never to be added together. Add-ons are each their own bill. */
const billKey = (comp) => (comp.role === "addon" ? `addon:${comp.id}` : comp.role);
function partFor(comp, ccn) {
  const rec = comp.byCcn.get(ccn) || null;
  const typ = rec ? typicalPrice(rec) : null, r = typ != null ? spreadFor(rec) : null;
  return { comp, rec, price: rec ? priceFor(rec) : null, typ, cash: rec?.cash ?? null, ins: rec ? (rec.products?.commercial ?? rec.neg_median ?? null) : null,
           lo: r ? Math.min(r[0], typ) : typ, hi: r ? Math.max(r[1], typ) : typ };
}
/** One part per bill: for alternatives, the first (catalog order, so hospital stay before outpatient) that
 *  the hospital prices under the current filter, else the first it publishes at all. */
function partsFor(item, ccn) {
  const groups = new Map();
  for (const comp of item.components) {
    const key = billKey(comp);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(comp);
  }
  const parts = [...groups].map(([key, comps]) => {
    const cands = comps.map((c) => partFor(c, ccn));
    const pick = cands.find((c) => c.price != null) || cands.find((c) => c.rec) || cands[0];
    return { ...pick, key, alternatives: comps.length > 1, cands };
  });
  // The catalog uses one CPT for both the outpatient hospital fee and the doctor's fee (knee: 27447). A
  // hospital that lists that code once is not publishing two prices: keep it as the hospital fee, and
  // treat the doctor's fee as missing rather than counting the same listing twice.
  const same = (a, b) => a.rec && b.rec && a.rec.code_type === b.rec.code_type && a.rec.code === b.rec.code && a.typ === b.typ && a.rec.n_rates === b.rec.n_rates;
  const doctor = parts.find((x) => x.key === "professional"), hospital = parts.find((x) => x.key === "facility");
  if (doctor && hospital && hospital.cands.some((c) => same(c, doctor))) {
    Object.assign(doctor, { rec: null, price: null, typ: null, lo: null, hi: null, cash: null, ins: null });
  }
  return parts;
}
const ZIP_STATE_RANGES = [
  [600, 799, "PR"], [800, 851, "VI"], [900, 999, "PR"],
  [1000, 2799, "MA"], [2800, 2999, "RI"], [3000, 3899, "NH"], [3900, 4999, "ME"],
  [5000, 5999, "VT"], [6000, 6999, "CT"], [7000, 8999, "NJ"],
  [10000, 14999, "NY"], [15000, 19699, "PA"], [19700, 19999, "DE"],
  [20000, 20099, "DC"], [20100, 20199, "VA"], [20200, 20599, "DC"], [20600, 21999, "MD"],
  [22000, 24699, "VA"], [24700, 26899, "WV"], [27000, 28999, "NC"], [29000, 29999, "SC"],
  [30000, 31999, "GA"], [32000, 34999, "FL"], [35000, 36999, "AL"], [37000, 38599, "TN"],
  [38600, 39799, "MS"], [39800, 39999, "GA"],
  [40000, 42799, "KY"], [43000, 45999, "OH"], [46000, 47999, "IN"], [48000, 49999, "MI"],
  [50000, 52899, "IA"], [53000, 54999, "WI"], [55000, 56799, "MN"], [56900, 56999, "DC"],
  [57000, 57799, "SD"], [58000, 58899, "ND"], [59000, 59999, "MT"],
  [60000, 62999, "IL"], [63000, 65899, "MO"], [66000, 67999, "KS"], [68000, 69399, "NE"],
  [70000, 71499, "LA"], [71600, 72999, "AR"], [73000, 74999, "OK"], [75000, 79999, "TX"],
  [80000, 81699, "CO"], [82000, 83199, "WY"], [83200, 83899, "ID"], [84000, 84799, "UT"],
  [85000, 86599, "AZ"], [87000, 88499, "NM"], [88500, 88599, "TX"], [88900, 89899, "NV"],
  [90000, 96199, "CA"], [96700, 96899, "HI"], [96910, 96932, "GU"], [96950, 96952, "MP"],
  [97000, 97999, "OR"], [98000, 99499, "WA"], [99500, 99999, "AK"],
];
/** 2-letter US state/DC/territory code for a 5-digit ZIP from USPS numeric ranges ("" if unknown/military). */
function zipToState(zip) {
  if (!/^\d{5}$/.test(zip)) return "";
  const n = Number(zip);
  if (n >= 501 && n <= 544) return "NY";
  if (n >= 5501 && n <= 5544) return "MA";
  if (n === 6390) return "NY";
  if (n >= 34001 && n <= 34099) return ""; // Armed Forces Americas
  if (n >= 73301 && n <= 73344) return "TX";
  if (n === 96799) return "AS";
  for (const [lo, hi, st] of ZIP_STATE_RANGES) {
    if (n >= lo && n <= hi) return st;
  }
  return "";
}
/** 2-letter state code for a ZIP, preferring state metadata in zips.json if present, else USPS ranges. */
function zipState(zip, zips = state.zips) {
  const entry = zips?.[zip];
  if (Array.isArray(entry) && typeof entry[2] === "string") return entry[2];
  return zipToState(zip);
}
/** The covered state a ZIP belongs to, or "" if the ZIP is unknown or its state isn't loaded. */
function stateForZip(zip, hospitals = state.hospitals, zips = state.zips) {
  if (!zip || (zips && !zips[zip])) return "";
  const st = zipState(zip, zips);
  if (!st) return "";
  return searchableStates(hospitals).includes(st) ? st : "";
}
/** Whether a valid ZIP is genuinely outside our covered states (not merely in a remote/rural
 *  part of a state we do cover, such as rural Alaska or Montana). */
function isOutOfCoverage(zip, hospitals = state.hospitals, zips = state.zips) {
  const origin = zip && zips?.[zip];
  if (!origin) return false;
  const st = zipState(zip, zips);
  if (st && searchableStates(hospitals).includes(st)) return false;
  return !hospitals.some((h) => haversineMiles(origin, [h.lat, h.lon]) <= 60);
}
/** Every state present in the loaded hospital data, sorted by display name. */
function searchableStates(hospitals = state.hospitals) {
  const states = new Set();
  for (const h of hospitals) if (!h.isSite && h.state) states.add(h.state);
  return [...states].sort((a, b) => (STATE_NAMES[a] || a).localeCompare(STATE_NAMES[b] || b));
}
function buildStateOptions() {
  const S = STRINGS[state.lang], sel = $("region");
  sel.innerHTML = "";
  const blank = document.createElement("option");
  blank.value = ""; blank.textContent = S.stateChoose;
  sel.appendChild(blank);
  for (const st of searchableStates()) {
    const o = document.createElement("option");
    o.value = st; o.textContent = STATE_NAMES[st] || st;
    sel.appendChild(o);
  }
  sel.value = state.stateSel;
}
/** Fit the map to a state's hospitals. */
function flyToState() {
  if (!state.map || !state.stateSel) return;
  const hs = state.hospitals.filter((h) => !h.isSite && h.state === state.stateSel);
  if (!hs.length) return;
  const lons = hs.map((h) => h.lon), lats = hs.map((h) => h.lat);
  state.map.fitBounds([[Math.min(...lons), Math.min(...lats)], [Math.max(...lons), Math.max(...lats)]], { padding: 40, maxZoom: 9, duration: 600 });
}
/** The id prices are keyed by: a site (campus, emergency department, unit) shares its hospital's price file. */
const priceId = (h) => h.priceCcn || h.ccn;
/** A clinic or urgent care site has no hospital (facility) fee: only the doctor's fee applies. */
const NO_FACILITY = new Set(["clinic", "urgent"]);
const billsFor = (h, parts) => (NO_FACILITY.has(h.kind) ? parts.filter((p) => p.key !== "facility") : parts);
/** Hospitals' own wording sometimes carries HTML entities ("D&amp;C"). */
const plainText = (t) => (/[&<]/.test(t || "") ? new DOMParser().parseFromString(t, "text/html").documentElement.textContent : t);
/** Kinds of place that make sense for what's selected: nobody has a baby at a clinic. */
const defaultKinds = () => new Set(["hospital"]);
const sameKinds = (a, b) => a.size === b.size && [...a].every((k) => b.has(k));
/** hospitals.json lists each hospital with the other places its price file covers. Make each place an entry
 *  of its own, sharing the hospital's prices, with a kind to filter by. Places on the very same spot as
 *  another (a psychiatric unit inside its hospital) are nudged apart so both can be clicked. */
function expandSites(hospitals) {
  const out = [], taken = new Map();
  const place = (h) => {
    const key = `${h.lat.toFixed(4)},${h.lon.toFixed(4)}`, n = taken.get(key) || 0;
    taken.set(key, n + 1);
    if (n) {
      const angle = (n * 70) * Math.PI / 180;
      h.lat += 0.0003 * n * Math.sin(angle); h.lon += 0.0004 * n * Math.cos(angle);
    }
    return h;
  };
  for (const h of hospitals) out.push(place({ ...h, kind: h.type === "Rehabilitation" ? "rehab" : "hospital" }));
  for (const h of hospitals) {
    for (const x of h.sites || []) {
      out.push(place({
        ccn: x.id, priceCcn: h.ccn, parentCcn: h.ccn, isSite: true, kind: x.kind === "campus" ? "hospital" : x.kind,
        name: x.name, address: x.address, city: x.city, state: x.state, zip: x.zip, lat: x.lat, lon: x.lon, approx: !!x.approx, guess: !!x.guess,
        type: h.type, price_files: h.price_files, source_date: h.source_date, has_insurer_rates: h.has_insurer_rates,
      }));
    }
  }
  return out;
}
/** With nothing typed in the Hospital box, a place shows if its kind is switched on. Typing a name finds it
 *  whatever its kind. Every word typed must appear in the name or city. */
function matchesHospital(h) {
  if (!state.hospQuery) return state.kinds.has(h.kind);
  const hay = fold(`${h.name} ${h.cms_name || ""} ${h.city}`);
  return fold(state.hospQuery).split(/\s+/).filter(Boolean).every((w) => hay.includes(w));
}
/** Hospitals matching the Hospital box that the ZIP + distance filter is hiding. */
function outsideRadiusMatches() {
  const origin = state.zip && state.zips?.[state.zip];
  if (!state.hospQuery || !origin || !state.distance) return [];
  return state.hospitals.filter((h) => matchesHospital(h) && haversineMiles(origin, [h.lat, h.lon]) > state.distance);
}
/** The highest price a hospital lists for a bill (negotiated, list or cash): a floor for what a plan it
 *  doesn't list could be billed. */
function highestListed(rec) {
  const v = [rec.neg_max, rec.max_rate, rec.gross, rec.cash].filter((x) => x != null && x > 0);
  return v.length ? Math.max(...v) : null;
}
/** What the hospital lists for plans it has no contract with. With an insurer picked, that insurer's
 *  figure when listed; otherwise the middle of what it lists for unlisted plans. */
function outOfNetworkFor(rec) {
  const m = rec.non_contracted;
  if (!m) return null;
  const ins = state.insurance;
  if (ins !== "typical" && ins !== "cash" && !ins.startsWith("product:") && m[ins.split("|")[0]] != null) return m[ins.split("|")[0]];
  return quantile(Object.values(m).sort((a, b) => a - b), 0.5);
}
/** Best cash/list price to show for a hospital with no price under the current filter. */
function fallbackFor(r) {
  for (const key of ["cash", "gross"]) {
    const p = r.parts.find((x) => x.rec?.[key] != null);
    if (p) return { key, value: p.rec[key] };
  }
  return null;
}
function quantile(sorted, q) {
  if (!sorted.length) return null;
  const pos = (sorted.length - 1) * q, lo = Math.floor(pos), hi = Math.ceil(pos);
  return sorted[lo] + (sorted[hi] - sorted[lo]) * (pos - lo);
}
function haversineMiles(a, b) {
  const R = 3958.8, rad = (d) => (d * Math.PI) / 180;
  const dLat = rad(b[0] - a[0]), dLon = rad(b[1] - a[1]);
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(rad(a[0])) * Math.cos(rad(b[0])) * Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(h));
}

// --- loading -------------------------------------------------------------------------

async function init() {
  const [index, hospitals, meta, zip3, manifest, qa] = await Promise.all([
    getJSON("index.json"), getJSON("hospitals.json"), getJSON("meta.json"), getJSON("zip3.json"),
    fetchJSON("manifest/packs.json", { cache: "no-cache" }),
    getJSON("qa.json").catch(() => null),
  ]);
  state.qa = qa;
  state.packs = manifest.packs;
  state.services = index.services.filter((s) => s.reviewed);
  state.hospitals = expandSites(hospitals.filter((h) => h.lat != null));
  state.byCcn = new Map(state.hospitals.map((h) => [h.ccn, h]));
  state.meta = meta;
  state.zip3 = Object.entries(zip3).map(([id, [lat, lon]]) => ({ id, lat, lon }));
  bindUI();
  const params = new URLSearchParams(location.hash.slice(1));
  if (params.get("state")) state.stateSel = params.get("state");
  buildStateOptions();
  const hasMapParam = !!parseMapParam(params.get("map"));
  initMap(parseMapParam(params.get("map")) || defaultView());
  applyLang();
  updateKindChips();
  buildInsuranceOptions();
  if (params.get("ins")) state.insurance = params.get("ins");
  if (params.get("inc")) state.pendingInc = params.get("inc").split(",");
  if (params.get("est") === "0") state.estimate = false;
  if (params.get("show") !== null) state.kinds = new Set(params.get("show").split(",").filter((k) => KINDS.includes(k)));
  updateKindChips();
  if (["distance", "rating", "experience"].includes(params.get("sort"))) { state.sort = params.get("sort"); $("sort").value = state.sort; }
  if (params.get("h")) { state.hospQuery = params.get("h"); $("hospital").value = state.hospQuery; }
  if (params.get("dist") !== null) { state.distance = Number(params.get("dist")) || 0; $("distance").value = state.distance || ""; }
  if (params.get("zip")) {
    state.zip = params.get("zip"); $("zip").value = state.zip;
    await ensureZips();
    if (!state.stateSel) state.stateSel = stateForZip(state.zip);
    $("region").value = state.stateSel;
    if (!hasMapParam) flyToZip();  // an explicit #map= shared link always wins
  }
  if ((params.get("s") || params.get("c")) && state.byCcn.has(params.get("card"))) state.openCcn = params.get("card");
  if (!params.get("s") && !params.get("c")) {
    const pick = (params.get("pick") || "").split(":");
    if (pick[0] === "s" && state.services.some((x) => x.id === pick[1])) {
      const svc = state.services.find((x) => x.id === pick[1]);
      state.pending = { kind: "service", id: svc.id, label: name(svc.name) };
    } else if (pick[0] === "c" && pick[1] && pick[2]) {
      const row = (await ensureCodes()).find(([t, c]) => t === pick[1] && c === pick[2]);
      if (row) state.pending = { kind: "code", type: row[0], code: row[1], label: row[2] || `${row[0]} ${row[1]}` };
    }
    if (state.pending) $("q").value = state.pending.label;
    else if (params.get("q")) $("q").value = params.get("q");
    updatePickNote();
  }
  if (params.get("s")) await selectService(params.get("s"));
  else if (params.get("c")) { const [type, code, setting, billing] = params.get("c").split(":"); await selectCode(type, code, setting, billing, params.get("v")); }
  if (state.openCcn && state.item) openCard(state.openCcn);
}

async function ensureCodes() {
  if (!state.codes) state.codes = await getJSON("codes.json");
  return state.codes;
}
async function ensureZips() {
  if (!state.zips) state.zips = await getJSON("zips.json");
  return state.zips;
}

function prepare(item) {
  for (const comp of item.components) comp.byCcn = new Map(comp.hospitals.map((h) => [h.ccn, h]));
  return item;
}

// --- Price packs ------------------------------------------------------------------------
//
// Price data is packed per 3-digit ZIP prefix: pack/{kind}/{zip3}-{part}-{hash}.bin holds one JSON
// slice per code (kind cpt/hcpcs, or core for MS-DRG, APR-DRG and the curated services). A code's or
// service's metadata (pack/meta/*) says where its slices are, z = {zip3: [part, offset, length]},
// so a slice is one byte-range request and no index is ever downloaded. File names carry a content
// hash, so they never change; the manifest (manifest/packs.json, not cached) maps ZIP3 to hashes.
// state.item._z / ._kind / ._loaded track which ZIP3s the current selection already has;
// loadNearbyShards() tops it up whenever the search center (a ZIP, or the map's view) changes.

const META_BUCKETS = 256;
/** FNV-1a (32-bit) of a UTF-8 key; pipeline/pack.py computes the same to place each metadata entry. */
function fnv1a(key) {
  let h = 0x811c9dc5;
  for (const b of new TextEncoder().encode(key)) h = Math.imul(h ^ b, 0x01000193) >>> 0;
  return h;
}
const kindOf = (type) => (type === "CPT" ? "cpt" : type === "HCPCS" ? "hcpcs" : "core");
const metaBuckets = new Map();
/** Metadata for "TYPE/code" or "svc/id": one small file holds ~1/256 of them, so it is cached whole. */
async function getMeta(key) {
  const b = (fnv1a(key) % META_BUCKETS).toString(16).padStart(2, "0");
  const hash = state.packs.meta[b];
  if (!metaBuckets.has(b)) {
    metaBuckets.set(b, fetchJSON(`${PACK}meta/${b}-${hash}.json`).catch((e) => { metaBuckets.delete(b); throw e; }));
  }
  const doc = (await metaBuckets.get(b))[key];
  if (!doc) throw new Error(`no data for ${key}`);
  return doc;
}
/** One slice of a pack: the JSON at [offset, offset+length) of a part file. */
async function readSlice(kind, zip3, [part, offset, length]) {
  const hash = state.packs[kind]?.[zip3]?.[part];
  if (!hash) return null;
  const r = await fetch(`${PACK}${kind}/${zip3}-${part}-${hash}.bin`, { headers: { Range: `bytes=${offset}-${offset + length - 1}` } });
  if (!r.ok) throw new Error(`${kind}/${zip3}: ${r.status}`);
  let buf = await r.arrayBuffer();
  if (r.status === 200) buf = buf.slice(offset, offset + length);  // a server that ignored Range sent the whole part
  if (buf.byteLength !== length) throw new Error(`${kind}/${zip3}: expected ${length} bytes, got ${buf.byteLength}`);
  return JSON.parse(new TextDecoder().decode(buf));
}
/** The slices of these ZIP3s for a code or service that has them (z comes from its metadata). */
async function readSlices(kind, z, zip3s) {
  return (await Promise.all(zip3s.filter((id) => z[id]).map((id) => readSlice(kind, id, z[id])))).filter(Boolean);
}

function searchCenter() {
  if (state.zip && state.zips?.[state.zip]) return state.zips[state.zip];
  if (state.map) { const c = state.map.getCenter(); return [c.lat, c.lng]; }
  return null;
}
// A circle wide enough to cover a tall, narrow state's top and bottom corners sweeps in a lot of
// ZIP3s to the east and west that were never actually on screen — and ZIP3s are dense enough in
// the Midwest/Northeast that even a bounds-matched candidate set can still run into the hundreds
// once the view spans more than one state. Capping by *count*, nearest-to-center first, bounds
// every auto-load to a fixed number of requests regardless of viewport shape or ZIP3 density.
// Zoom in, or search a ZIP, to see hospitals beyond this.
const MAX_AUTO_LOAD_SHARDS = 80;

/** ZIP3 centroids to auto-load: within the "within" distance filter when anchored to a ZIP, or
 *  within the visible map area (plus a little padding, so a ZIP3 spanning a wide rural area
 *  isn't missed just because its centroid sits a little outside the raw bounds) when browsing
 *  freely — capped to the nearest MAX_AUTO_LOAD_SHARDS to the center either way. */
function zip3sToLoad(center) {
  // A state search (no ZIP) needs prices for every ZIP3 the state's hospitals are in, wherever the map is.
  if (state.stateSel && !(state.zip && state.zips?.[state.zip])) {
    return [...new Set(state.hospitals.filter((h) => h.state === state.stateSel).map((h) => h.zip.slice(0, 3)))];
  }
  let candidates;
  if (state.zip && state.zips?.[state.zip]) {
    const r = (state.distance || 100) + 60;
    candidates = state.zip3.filter((z) => haversineMiles(center, [z.lat, z.lon]) <= r);
  } else if (state.map) {
    const b = state.map.getBounds();
    const padLat = 0.6, padLon = 0.6; // ~40 miles
    candidates = state.zip3.filter((z) =>
      z.lat >= b.getSouth() - padLat && z.lat <= b.getNorth() + padLat &&
      z.lon >= b.getWest() - padLon && z.lon <= b.getEast() + padLon);
  } else {
    candidates = [];
  }
  if (candidates.length > MAX_AUTO_LOAD_SHARDS) {
    candidates = candidates
      .map((z) => ({ z, d: haversineMiles(center, [z.lat, z.lon]) }))
      .sort((a, b) => a.d - b.d)
      .slice(0, MAX_AUTO_LOAD_SHARDS)
      .map((x) => x.z);
  }
  return candidates.map((z) => z.id);
}
/** Fetch any of these ZIP3 shards the item doesn't have yet and merge them in, by component
 *  index (every shard of one item shares the same component order). Returns whether anything
 *  new was fetched, so callers know whether a re-render is worthwhile. */
/** A code can be listed by one hospital for several settings (outpatient, inpatient, and "both": a charge the file says
 *  applies in either). They are different bills, never to be mixed: a code page shows one setting, and each hospital
 *  contributes exactly one record to it, that setting's own row if it has one, else its "both" row. */
const SETTINGS = ["outpatient", "inpatient"];
/** One record per hospital from a code's records, which can include several: a hospital's bill and a doctor's bill
 *  (`billing`), each listed for outpatient, inpatient or "both" (a charge the file says applies in either). They are
 *  different prices, so none are mixed: rank by whose bill it is (exactly this kind, then unlabeled unless `strictBilling`),
 *  then by setting (exactly this one, else "both"; or any, for a doctor's fee, which doesn't depend on it). */
function pickRecords(records, { setting, billing, strictBilling = false, anySetting = false, variant = "" }) {
  const best = new Map();
  for (const r of records) {
    if ((r.variant || "") !== variant) continue;   // the roll-up of every line, or one chosen version of the code
    let b;
    if (!billing || r.billing === billing) b = 0;
    else if (!r.billing && !strictBilling) b = 1;
    else continue;
    let st;
    if (anySetting) st = r.setting === setting ? 0 : 1;
    else if (r.setting === setting) st = 0;
    else if (r.setting === "both") st = 1;
    else continue;
    const rank = b * 2 + st, cur = best.get(r.ccn);
    if (!cur || rank < cur.rank) best.set(r.ccn, { rank, r });
  }
  return [...best.values()].map((x) => x.r);
}
/** A code page shows one bill kind: the hospital's (facility, plus unlabeled) or the doctor's (professional). */
const codePick = (item, setting, variant = item.variant || "") => pickRecords(item._all, { setting, billing: item.billing, strictBilling: item.billing === "professional", variant });
/** Versions of this code that hospitals list as separate lines (with or without contrast, one side or both, ...), for
 *  the bill and setting showing, with the number of hospitals that split it that way. */
function codeVariants(item) {
  const out = {};
  for (const r of item._all) {
    if (!r.variant || (item.billing === "professional") !== (r.billing === "professional")) continue;
    if (r.setting !== item.setting && r.setting !== "both") continue;
    (out[r.variant] ||= new Set()).add(r.ccn);
  }
  return Object.fromEntries(Object.entries(out).map(([k, v]) => [k, v.size]).sort((a, b) => b[1] - a[1]));
}
/** "with contrast · both sides" in the page's language. */
const variantText = (label) => label.split(" · ").map((x) => STRINGS[state.lang].variantWords[x] || x).join(" · ");
function codeBillingCounts(item) {
  const out = {}, facility = item._all.filter((r) => r.billing !== "professional"), professional = item._all.filter((r) => r.billing === "professional");
  if (facility.length) out.facility = new Set(facility.map((r) => r.ccn)).size;
  if (professional.length) out.professional = new Set(professional.map((r) => r.ccn)).size;
  return out;
}
/** The settings a code is listed in for the bill kind showing (with "both" counting toward each), by hospitals. */
function codeSettingCounts(item) {
  const out = {};
  for (const st of SETTINGS) {
    const rows = item._all.filter((r) => (item.billing === "professional" ? r.billing === "professional" : r.billing !== "professional"));
    if (rows.some((r) => r.setting === st)) out[st] = codePick(item, st).length;
  }
  return out;
}
function applyCodeSetting(item) {
  const bills = Object.keys(codeBillingCounts(item));
  if (!bills.includes(item.billing)) item.billing = bills.includes("facility") ? "facility" : bills[0] || "facility";
  const counts = codeSettingCounts(item), opts = Object.keys(counts);
  if (!opts.length) item.setting = "both";
  else if (!opts.includes(item.setting)) item.setting = opts.sort((a, b) => counts[b] - counts[a] || SETTINGS.indexOf(a) - SETTINGS.indexOf(b))[0];
  if (item.variant && !codeVariants(item)[item.variant]) item.variant = null;
  item.components[0].hospitals = codePick(item, item.setting);
  prepare(item);
}
async function loadZip3(item, zip3s) {
  const todo = zip3s.filter((z) => !item._loaded.has(z));
  if (!todo.length) return false;
  todo.forEach((z) => item._loaded.add(z));
  const docs = await readSlices(item._kind, item._z, todo);
  if (!docs.length) return false;
  // Service slices are {components: [{hospitals}]}; code slices have one bill: {hospitals}, in every setting.
  if (item.kind === "code") {
    for (const doc of docs) item._all.push(...doc.hospitals);
    applyCodeSetting(item);
    return true;
  }
  for (const doc of docs) doc.components.forEach((c, i) => item.components[i].hospitals.push(...c.hospitals));
  prepare(item);
  return true;
}
/** ZIP3s of the hospitals matching the Hospital box, so one far from the map's current view still
 *  has its prices loaded (otherwise it would wrongly look like it publishes nothing). */
function hospitalZip3s() {
  const open = state.openCcn && state.byCcn.get(state.openCcn);
  const zips = state.hospQuery ? state.hospitals.filter(matchesHospital).map((h) => h.zip.slice(0, 3)) : [];
  if (open) zips.push(open.zip.slice(0, 3));
  return [...new Set(zips)].slice(0, 40);
}
async function loadNearbyShards() {
  const item = state.item;
  const center = searchCenter();
  if (!item || !center) return false;
  const zip3s = [...new Set([...zip3sToLoad(center), ...hospitalZip3s()])];
  let changed = await loadZip3(item, zip3s);
  for (const a of item.addOns || []) if (state.included.has(a.id)) changed = (await loadAddOn(a, zip3s)) || changed;
  return changed;
}
/** An add-on is an ordinary code, so its prices come from that code's own ZIP3 slices. A code can have
 *  several records per hospital (one per setting); keep the one that carries a price. */
async function loadAddOn(a, zip3s) {
  const todo = zip3s.filter((z) => !a._loaded.has(z));
  if (!todo.length) return false;
  todo.forEach((z) => a._loaded.add(z));
  const docs = await readSlices(a._kind, a._z, todo);
  for (const doc of docs) a._all.push(...doc.hospitals);
  // One record per hospital, for the add-on's own setting (else a "both" row), never whichever happens to carry a price.
  a.byCcn = new Map(pickRecords(a._all, { setting: a.setting, billing: a.billing, anySetting: a.billing === "professional" }).map((h) => [h.ccn, h]));
  a.hospitals = [...a.byCcn.values()];
  return docs.length > 0;
}
function applyAddOns() {
  const item = state.item;
  item.components = [...item.baseComponents, ...item.addOns.filter((a) => state.included.has(a.id))];
}

async function selectService(id) {
  const meta = await getMeta(`svc/${id}`);
  const item = prepare({
    kind: "service", ...meta,
    components: meta.components.map((c) => ({ ...c, hospitals: [] })),
  });
  item._kind = "core";
  item._z = meta.z;
  item.siteKinds = meta.site_kinds;
  item._loaded = new Set();
  // Optional extras (epidural, newborn care, ...): bills of their own, added to the total only when ticked.
  item.baseComponents = item.components;
  item.addOns = (meta.add_ons || []).map((a) => ({
    id: a.id, name: a.name, role: "addon", setting: null, codes: a.codes, hospitals: [], byCcn: new Map(),
    setting: a.setting, billing: a.billing, _all: [], _kind: kindOf(a.codes[0].type), _z: a.z || {}, _loaded: new Set(),
  }));
  const wanted = state.pendingInc || [];
  state.included = new Set(wanted.filter((x) => item.addOns.some((a) => a.id === x)));
  state.pendingInc = null;
  item.components = [...item.baseComponents, ...item.addOns.filter((a) => state.included.has(a.id))];
  state.item = item;
  await loadNearbyShards();
  $("q").value = name(meta.name);
  afterSelect();
}
async function selectCode(type, code, setting, billing, variant) {
  state.included = new Set();
  const meta = await getMeta(`${type}/${code}`);
  const label = meta.description || `${type} ${code}`;
  const item = prepare({
    kind: "code", id: `${type}:${code}`, name: { en: label, es: label }, medicareNational: meta.medicare_national,
    autoLabel: meta.description_source === "auto",
    category: meta.category || null,
    components: [{ role: null, setting: null, codes: [{ type, code, label: meta.description }], hospitals: [] }],
  });
  item._kind = kindOf(type);
  item._all = [];
  item.setting = SETTINGS.includes(setting) ? setting : null;   // from a shared link; else the one most hospitals use
  item.variant = variant || null;   // a version of the code from a shared link, else every line pooled
  item.billing = ["facility", "professional"].includes(billing) ? billing : null;   // likewise: hospital fee unless the link says doctor's
  item._z = meta.z;
  item.siteKinds = meta.site_kinds;
  item._loaded = new Set();
  state.item = item;
  await loadNearbyShards();
  $("q").value = `${label} (${type} ${code})`;
  afterSelect();
}
function renderAddOns() {
  const list = $("addons-list");
  list.innerHTML = "";
  for (const a of state.item?.addOns || []) {
    const label = document.createElement("label");
    const box = document.createElement("input");
    box.type = "checkbox";
    box.checked = state.included.has(a.id);
    box.addEventListener("change", async () => {
      if (box.checked) state.included.add(a.id); else state.included.delete(a.id);
      applyAddOns();
      await loadNearbyShards();
      buildInsuranceOptions();
      render(); writeHash();
    });
    label.append(box, document.createTextNode(" " + name(a.name)));
    list.appendChild(label);
  }
}
function afterSelect() {
  renderAddOns();
  buildInsuranceOptions();
  render();
  writeHash();
}

// --- search --------------------------------------------------------------------------

async function suggest(query) {
  const q = fold(query.trim());
  if (q.length < 2) return [];
  const qWords = q.split(/\s+/).filter(Boolean);
  const out = [];
  for (const s of state.services) {
    const names = [s.name.en, s.name.es, ...(s.synonyms?.en || []), ...(s.synonyms?.es || [])].map(fold);
    let score = 0;
    for (const n of names) {
      const words = n.split(/\s+/);
      if (n === q) { score = Math.max(score, 100); continue; }
      if (n.startsWith(q)) { score = Math.max(score, 80); continue; }
      // Every query word matches some word in this name, in any order (so word order or
      // extra/missing words in the query, like "endoscopy nasal" or "nose scope", still find it).
      const hits = qWords.map((qw) => (words.includes(qw) ? 2 : words.some((w) => w.startsWith(qw)) ? 1 : 0));
      if (hits.every((h) => h > 0)) score = Math.max(score, 50 + hits.reduce((a, b) => a + b, 0));
      else if (n.includes(q)) score = Math.max(score, 40);
    }
    if (score) out.push({ kind: "service", id: s.id, label: name(s.name), hint: t("hospitalsCount")(s.hospitals), flag: flagIcon(planStat(s)), score });
  }
  const codes = await ensureCodes();
  const upper = query.trim().toUpperCase();
  // A billing code that one of our plain-language services rolls up sends the person to that
  // service (which compares every hospital's version of the bill), not to a bare code page.
  const covered = new Set();
  for (const s of state.services) {
    for (const key of s.codes || []) {
      const [type, code] = key.split(":");
      covered.add(key);
      if (type === "APR-DRG") covered.add(`${key}-1`);  // catalog "560" is published as "560-1"
      const score = code === upper ? 95 : code.startsWith(upper) ? 70 : 0;
      if (!score) continue;
      const hint = `${type} ${code}`;
      const prior = out.find((o) => o.kind === "service" && o.id === s.id);
      if (!prior) out.push({ kind: "service", id: s.id, label: name(s.name), hint, flag: flagIcon(planStat(s)), score });
      else if (score > prior.score) Object.assign(prior, { score, hint });
    }
  }
  for (const [type, code, label, n] of codes) {
    if (covered.has(`${type}:${code}`)) continue;
    let score = 0;
    if (code === upper) score = 95;
    else if (code.startsWith(upper)) score = 70;
    else if (label && q.length >= 3 && fold(label).includes(q)) score = 30;
    if (score) out.push({ kind: "code", type, code, label: label || `${type} ${code}`, hint: `${type} ${code}`, score });
  }
  return out.sort((a, b) => b.score - a.score || a.label.localeCompare(b.label)).slice(0, 8);
}

function showSuggestions(items, query = "") {
  const ul = $("suggestions"), input = $("q");
  ul.innerHTML = "";
  if (!items.length && fold(query.trim()).length >= 2) {
    const S = STRINGS[state.lang];
    const li = document.createElement("li");
    li.className = "empty";
    const msg = document.createElement("span");
    const typed = query.trim().toUpperCase();
    // Looks like a billing code (CPT 70486, HCPCS G0121, MS-DRG 807, APR-DRG 560-1): say we
    // have no price signal for it, rather than implying the search itself failed.
    msg.textContent = /^([A-Z]\d{4}|\d{3,5}(-\d)?)$/.test(typed) ? S.noCodeSignal(typed) : S.noMatches(query.trim());
    const link = document.createElement("button");
    link.type = "button";
    link.className = "link-btn";
    link.textContent = S.whatsCovered;
    link.addEventListener("mousedown", (e) => { e.preventDefault(); openFaq(); });
    li.append(msg, link);
    ul.appendChild(li);
    ul.hidden = false;
    input.setAttribute("aria-expanded", "true");
    ul._items = [];
    ul._active = -1;
    return;
  }
  items.forEach((it, i) => {
    const li = document.createElement("li");
    li.id = `sugg-${i}`;
    li.setAttribute("role", "option");
    li.innerHTML = `<span></span><span class="hint"></span>`;
    li.firstChild.textContent = it.label;
    li.lastChild.textContent = (it.flag ? it.flag + " " : "") + it.hint;
    if (it.flag) li.lastChild.title = STRINGS[state.lang]["flag" + { better: "Better", same: "Same", worse: "Worse" }[flagKindOf(it.flag)]];
    li.addEventListener("mousedown", (e) => { e.preventDefault(); choose(it); });
    ul.appendChild(li);
  });
  ul.hidden = !items.length;
  input.setAttribute("aria-expanded", String(!!items.length));
  ul._items = items;
  ul._active = -1;
}
function moveActive(delta) {
  const ul = $("suggestions");
  if (ul.hidden || !ul._items?.length) return;
  ul._active = (ul._active + delta + ul._items.length) % ul._items.length;
  [...ul.children].forEach((li, i) => li.setAttribute("aria-selected", String(i === ul._active)));
  $("q").setAttribute("aria-activedescendant", `sugg-${ul._active}`);
}
/** The Search button: run the procedure picked in the box, or else the best match for what was typed; with
 *  nothing to run, say plainly that a procedure has to be picked from the list or from "See what's covered". */
async function submitSearch() {
  const q = $("q"), ul = $("suggestions");
  const typed = q.value.trim();
  let target = state.pending;
  if (!target && typed) {
    const items = ul._items?.length ? ul._items : await suggest(q.value);
    target = items[Math.max(0, ul._active ?? 0)];
  }
  if (target) {
    // Where to look is required: a ZIP code or a state.
    if (!state.stateSel && !(state.zip && state.zips?.[state.zip])) { updateRegionNote(true); return; }
    await runSearch(target);
    return;
  }
  if (fold(typed).length >= 2) { showSuggestions([], q.value); return; }   // "No results for ...", with the link
  showPickPrompt();
}
/** Picking a procedure only chooses it: the ZIP, distance and other options can be set before Search is pressed. */
function choose(it) {
  showSuggestions([]);
  state.pending = it;
  $("q").value = it.label;
  updatePickNote();
  writeHash();
}
async function runSearch(it) {
  showSuggestions([]);
  state.pending = null;
  $("q").value = it.label;
  if (it.kind === "service") await selectService(it.id);
  else await selectCode(it.type, it.code);
  updatePickNote();
  scrollToResults();
}
/** Ask for a ZIP or state (when `show`), or clear that request once there is one. */
function updateRegionNote(show = false) {
  const note = $("region-note"), has = !!state.stateSel || !!(state.zip && state.zips?.[state.zip]);
  note.hidden = has || !show;
  note.textContent = note.hidden ? "" : STRINGS[state.lang].regionNeeded;
  for (const id of ["region", "zip"]) $(id).classList.toggle("needed", !has && show);
  if (!has && show) { $("region").scrollIntoView({ block: "center", behavior: "smooth" }); $("zip").focus(); }
}
/** A link that sits in the flow of a sentence and wraps with it (a <button> can't: it stays in one piece on its own line). */
function inlineLink(text, onClick, event = "click") {
  const a = document.createElement("a");
  a.href = "#";
  a.className = "inline-link";
  a.textContent = text;
  a.addEventListener(event, (e) => { e.preventDefault(); onClick(); });
  return a;
}
/** The note under the search box: what to do next. */
function updatePickNote() {
  const S = STRINGS[state.lang], note = $("pick-note");
  note.textContent = "";
  if (state.pending) {
    note.hidden = false;
    note.append(S.readyNote(state.pending.label));
    return;
  }
  note.hidden = !!state.item;
  const span = document.createElement("span");
  span.textContent = S.pickNote + " ";
  note.append(span, inlineLink(S.browseList, () => openFaq()));
}
/** On a phone the results sit below the search box and filters, off screen after a search: bring them into view.
 *  (On a wide screen the list is already beside the map.) */
function scrollToResults() {
  if (!matchMedia("(max-width: 800px)").matches || !state.item) return;
  document.activeElement?.blur?.();   // put the on-screen keyboard away
  $("summary").scrollIntoView({ behavior: "smooth", block: "start" });
}
function showPickPrompt() {
  const S = STRINGS[state.lang], ul = $("suggestions");
  ul.innerHTML = "";
  const li = document.createElement("li");
  li.className = "empty";
  li.append(S.pickPrompt + " ", inlineLink(S.browseList, () => openFaq(), "mousedown"));
  ul.appendChild(li);
  ul.hidden = false;
  $("q").setAttribute("aria-expanded", "true");
  ul._items = [];
  ul._active = -1;
}

function buildFaqList() {
  const S0 = STRINGS[state.lang];
  $("faq-legend").textContent = S0.faqLegend;
  $("faq-sites-title").textContent = S0.sitesHeading;
  const sitesBody = $("faq-sites-body");
  sitesBody.innerHTML = "";
  const extra = state.hospitals.filter((h) => h.isSite), by = new Map();
  for (const h of extra) by.set(h.kind, (by.get(h.kind) || 0) + 1);
  if (extra.length) {
    const parts = KINDS.filter((k) => by.has(k)).map((k) => `${by.get(k)} ${S0.kinds[k].toLowerCase()}`).join(", ");
    const p = document.createElement("p");
    p.className = "addr";
    p.textContent = S0.sitesCounts(extra.length, parts);
    sitesBody.append(p);
  }
  for (const text of S0.sitesBody) {
    const p = document.createElement("p");
    p.className = "addr";
    p.textContent = text;
    sitesBody.append(p);
  }
  const ul = $("faq-list");
  ul.innerHTML = "";
  const items = [...state.services].sort((a, b) => name(a.name).localeCompare(name(b.name), state.lang));
  for (const s of items) {
    const li = document.createElement("li");
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "faq-item";
    const icon = flagIcon(planStat(s));
    btn.textContent = (icon ? icon + " " : "") + name(s.name);
    // Only changes what's searched (the "s" param); zip, map view and insurance stay as they are.
    btn.addEventListener("click", () => { $("faq").close(); choose({ kind: "service", id: s.id, label: name(s.name) }); });
    li.appendChild(btn);
    ul.appendChild(li);
  }
}
function openFaq(section) {
  showSuggestions([]);
  buildFaqList();
  const box = $("faq-sites");
  box.open = section === "sites";
  $("faq").showModal();
  if (section === "sites") box.scrollIntoView({ block: "start" });
}

const QA_DOCS_URL = "https://github.com/dcreey/healthcare-map/blob/main/docs/data-quality.md";
const QA_SUMMARY_URL = "https://github.com/dcreey/healthcare-map/blob/main/docs/qa-summary.md";

/** Hospital-level QA flags to surface inside the hospital detail card (cash_is_list already has its own inline note). */
function hospitalQaFlags(ccn, qa = state.qa) {
  return (qa?.hospitals?.[ccn] || []).filter((f) => f !== "CASH_IS_LIST");
}

function openQa() {
  const Q = STRINGS[state.lang].qa, body = $("qa-body"), qa = state.qa;
  const num = (n) => Number(n || 0).toLocaleString(state.lang === "es" ? "es-US" : "en-US");
  body.innerHTML = "";
  const el = (tag, cls, text) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  };
  const h2 = el("h2", null, Q.title);
  h2.id = "qa-title";
  body.append(h2, el("p", "addr", Q.intro));
  if (!qa) {
    body.append(el("p", "source", Q.unavailable));
  } else {
    const t = qa.totals || {};
    const pct = t.hospitals ? (100 * t.with_prices / t.hospitals).toFixed(1) : "0.0";
    const cleaned = (t.rows_cleaned?.multiplier || 0) + (t.rows_cleaned?.absurd || 0) + (t.rows_cleaned?.sentinel || 0);
    if (qa.updated) body.append(el("p", "source", Q.updated(date(qa.updated))));
    const stats = el("div", "qa-stats");
    for (const [val, lbl] of [
      [`${num(t.with_prices)} / ${num(t.hospitals)}`, Q.statCovered(pct)],
      [num(cleaned), Q.statCleaned],
      [num((t.no_source || 0) + (t.zero_rows || 0)), Q.statMissing],
    ]) {
      const card = el("div", "qa-stat");
      card.append(el("b", null, val), el("span", null, lbl));
      stats.append(card);
    }
    body.append(stats);

    const checks = Object.entries(qa.checks || {}).filter(([k]) => k !== "NEEDS_MANUAL_FILE");
    if (checks.length) {
      body.append(el("h3", null, Q.checksHeading));
      const tbl = el("table", "qa-table");
      tbl.innerHTML = `<thead><tr><th></th><th class="num"></th><th></th></tr></thead><tbody></tbody>`;
      const ths = tbl.querySelectorAll("th");
      ths[0].textContent = Q.colCheck; ths[1].textContent = Q.colHospitals; ths[2].textContent = Q.colStatus;
      const tb = tbl.querySelector("tbody");
      for (const [code, info] of checks) {
        const tr = document.createElement("tr");
        const td0 = el("td", null, Q.checkNames[code] || code);
        if (info.dq) {
          td0.append(" ", Object.assign(document.createElement("a"), {
            href: `${QA_DOCS_URL}#${info.dq.toLowerCase()}`, target: "_blank", rel: "noopener", textContent: `(${info.dq})`,
          }));
        }
        tr.append(td0, el("td", "num", num(info.count)), el("td", null, info.handled ? Q.handled : Q.flagged));
        tb.append(tr);
      }
      body.append(tbl);
    }

    const states = Object.entries(qa.by_state || {});
    if (states.length) {
      const det = el("details", "faq-sites");
      det.append(el("summary", null, Q.statesToggle));
      const tbl = el("table", "qa-table");
      tbl.innerHTML = `<thead><tr><th></th><th class="num"></th><th class="num"></th></tr></thead><tbody></tbody>`;
      const ths = tbl.querySelectorAll("th");
      ths[0].textContent = Q.colState; ths[1].textContent = Q.colCovered; ths[2].textContent = Q.colMissing;
      const tb = tbl.querySelector("tbody");
      for (const [st, [tot, cov, miss]] of states) {
        const tr = document.createElement("tr");
        const spct = tot ? Math.round(100 * cov / tot) : 0;
        tr.append(el("td", null, STATE_NAMES[st] || st), el("td", "num", `${num(cov)} / ${num(tot)} (${spct}%)`), el("td", "num", num(miss)));
        tb.append(tr);
      }
      det.append(tbl);
      body.append(det);
    }
  }
  const links = el("p", "source", Q.docsText + " ");
  links.append(
    Object.assign(document.createElement("a"), { href: QA_SUMMARY_URL, target: "_blank", rel: "noopener", textContent: Q.docsSummary }),
    " · ",
    Object.assign(document.createElement("a"), { href: QA_DOCS_URL, target: "_blank", rel: "noopener", textContent: Q.docsRegister }),
  );
  body.append(links);
  $("qa-dialog").showModal();
}

// --- insurance filter ------------------------------------------------------------------

function buildInsuranceOptions() {
  const sel = $("insurance"), S = STRINGS[state.lang];
  // Every plan any hospital lists (from meta.json), so the list is complete before a procedure is searched;
  // whatever the selected procedure's hospitals add is included too.
  const keys = new Set(state.meta?.plans?.insurers || []), products = new Set(state.meta?.plans?.products || []);
  for (const comp of state.item?.components || []) {
    for (const h of comp.hospitals) {
      Object.keys(h.insurers || {}).forEach((k) => keys.add(k));
      Object.keys(h.products || {}).forEach((p) => products.add(p));
    }
  }
  sel.innerHTML = "";
  const add = (parent, value, label) => {
    const o = document.createElement("option");
    o.value = value; o.textContent = label; parent.appendChild(o);
  };
  add(sel, "typical", S.typical);
  add(sel, "cash", S.cash);
  const order = ["commercial", "marketplace", "medicare_advantage", "medicaid", "medicare", "workers_comp"];
  for (const p of order.filter((p) => products.has(p))) {
    const group = document.createElement("optgroup");
    group.label = S.products[p];
    add(group, `product:${p}`, S.anyPlan(S.products[p]));
    [...keys].filter((k) => k.endsWith(`|${p}`) && !k.startsWith("Other|")).sort()
      .forEach((k) => add(group, k, k.split("|")[0]));
    sel.appendChild(group);
  }
  if (![...sel.querySelectorAll("option")].some((o) => o.value === state.insurance)) state.insurance = "typical";
  sel.value = state.insurance;
}

// --- rendering -----------------------------------------------------------------------

function rows() {
  const origin = state.zip && state.zips?.[state.zip];
  const list = [];
  for (const h of state.hospitals) {
    if (!origin && state.stateSel && h.state !== state.stateSel) continue;   // a state search: that state's hospitals
    const dist = origin ? haversineMiles(origin, [h.lat, h.lon]) : null;
    if (dist != null && state.distance && dist > state.distance) continue;
    list.push({ h, dist, parts: state.item ? partsFor(state.item, priceId(h)) : [] });
  }
  state.estInfo = null;
  if (state.item && state.estimate) estimateMissingFees(list);
  if (state.item) estimateMissingCash(list);
  return list.map(({ h, dist, parts: allParts }) => {
    const parts = billsFor(h, allParts);
    const priced = parts.filter((p) => p.price != null);
    const price = priced.length ? priced.reduce((sum, p) => sum + p.price, 0) : null;
    // total: every bill priced. partial: some. unpriced: it publishes the service but no price
    // under this filter (e.g. insurer rates only as a percent of charges). none: publishes nothing.
    const kind = !parts.length ? "none"
      : priced.length === parts.length ? "total"
      : priced.length ? "partial"
      : parts.some((p) => p.rec) ? "unpriced" : "none";
    const sum = (key) => priced.reduce((t, p) => t + (p[key] ?? p.typ), 0);
    const range = priced.length ? { lo: sum("lo"), typ: sum("typ"), hi: sum("hi") } : null;
    // Beside the selected plan's price: the cash price, for an easy comparison (or, when Cash is the
    // selected plan, the typical insurer rate instead).
    const cmpKey = state.insurance === "cash" ? "ins" : "cash";
    const cmpParts = parts.filter((p) => p[cmpKey] != null);
    const cmp = cmpParts.length ? { key: cmpKey, value: cmpParts.reduce((t, p) => t + p[cmpKey], 0), partial: cmpParts.length < parts.length,
      est: cmpKey === "cash" && cmpParts.some((p) => p.cashEst) } : null;
    const facility = parts.find((p) => p.key === "facility" && p.rec) || parts.find((p) => !p.comp.role && p.rec);
    const setting = NO_FACILITY.has(h.kind) ? null : facility?.rec?.setting;
    // ✅ / ⚖️ / ⚠️: is the price shown cheaper than, about the same as, or dearer than cash? Only when
    // both are complete figures.
    const estimated = parts.some((p) => p.est);
    const estKeys = parts.filter((p) => p.est).map((p) => p.key);
    let flag = null;
    if (state.insurance !== "cash" && cmp && !cmp.partial && !cmp.est && price != null && !estimated) {
      const d = cmp.value - price, tol = Math.max(1, cmp.value * FLAG_SAME_TOLERANCE);
      flag = { kind: d > tol ? "better" : d < -tol ? "worse" : "same", delta: Math.abs(d) };
    }
    return { h, parts, price, kind, dist, range, cmp, flag, estimated, estKeys, setting };
  });
}

/** One button for the kinds of place to show; it opens a list of checkboxes, one per kind there is any of. The button says
 *  what's showing. (Hospitals only, unless you choose more.) */
function updateKindChips() {
  const S = STRINGS[state.lang], count = new Map();
  for (const h of state.hospitals) count.set(h.kind, (count.get(h.kind) || 0) + 1);
  const present = KINDS.filter((k) => count.has(k));
  $("kind-menu").hidden = present.length < 2;
  $("kind-label").textContent = S.kindLabel;
  const on = present.filter((k) => state.kinds.has(k));
  $("kind-summary").textContent = !on.length ? S.kindNone : on.length === 1 ? S.kinds[on[0]] : S.kindMore(S.kinds[on[0]], on.length - 1);
  const list = $("kind-list");
  // Rebuilt in place, so a box that is being clicked keeps its focus.
  if (list.children.length !== present.length) {
    list.innerHTML = "";
    for (const k of present) {
      const label = document.createElement("label");
      const box = document.createElement("input");
      box.type = "checkbox"; box.dataset.kind = k;
      box.addEventListener("change", () => {
        if (box.checked) state.kinds.add(k); else state.kinds.delete(k);
        render(); writeHash();
      });
      label.append(box, document.createElement("span"), document.createElement("span"));
      label.children[1].className = "name"; label.lastChild.className = "count";
      list.append(label);
    }
  }
  present.forEach((k, i) => {
    const label = list.children[i], hint = state.item?.siteKinds?.includes(k) && k !== "hospital";
    label.querySelector("input").checked = state.kinds.has(k);
    label.title = S.kindHints[k];
    label.querySelector(".name").textContent = S.kinds[k];
    label.querySelector(".name").replaceChildren(S.kinds[k], ...(hint ? [" ", Object.assign(document.createElement("span"), { className: "suggested", textContent: `(${S.kindSuggested})` })] : []));
    label.querySelector(".count").textContent = count.get(k);
  });
  $("kind-about").textContent = S.kindAbout;
}
function setKindMenu(open) {
  $("kind-pop").hidden = !open;
  $("kind-btn").setAttribute("aria-expanded", String(open));
}

function render() {
  const S = STRINGS[state.lang];
  const list = $("results"), summary = $("summary");
  $("intro").hidden = !!state.item;
  updatePickNote();
  $("legend").hidden = !state.item;
  const hasBoth = !!state.item?.components.some((c) => c.role === "professional") && !!state.item?.components.some((c) => c.role === "facility");
  $("estimate-row").hidden = !hasBoth;
  $("estimate").checked = state.estimate;
  $("addons").hidden = !state.item?.addOns?.length;
  updateKindChips();
  // Distance can only be sorted by once there is a ZIP to measure from.
  const hasZip = !!(state.zip && state.zips?.[state.zip]);
  $("sort").querySelector('option[value="distance"]').disabled = !hasZip;
  if (state.sort === "distance" && !hasZip) state.sort = "price";
  $("sort").value = state.sort;
  list.innerHTML = "";
  summary.innerHTML = "";
  $("ai-list").innerHTML = "";
  $("ai-list").hidden = true;
  if (!state.item) { drawMarkers([]); return; }

  // Prices, colours and the summary are judged against every hospital in range; the Hospital box
  // only narrows which of them the list and map show.
  const universe = rows();
  // Sites repeat their hospital's price, so statistics, colours and counts only look at hospitals' own rows.
  const real = (rs) => rs.filter((r) => !r.h.isSite);
  const all = universe.filter((r) => matchesHospital(r.h));
  const totals = universe.filter((r) => r.kind === "total").sort((a, b) => a.price - b.price);
  const partials = universe.filter((r) => r.kind === "partial").sort((a, b) => a.price - b.price);
  const unpriced = universe.filter((r) => r.kind === "unpriced");
  const inView = (rs) => rs.filter((r) => matchesHospital(r.h));
  // Rank and colour on complete totals (hospital + doctor) whenever any hospital has them, so a
  // hospital whose file omits the doctor's fee never looks cheap next to one that includes it.
  const basisKind = totals.length ? "total" : "partial";
  const priced = basisKind === "total" ? totals : partials;
  const sorted = real(priced).map((r) => r.price);
  const lo = quantile(sorted, 0.25), hi = quantile(sorted, 0.75), med = quantile(sorted, 0.5);
  const cut1 = quantile(sorted, 1 / 3), cut2 = quantile(sorted, 2 / 3);
  // One shared dollar axis for the range bars, so spreads are comparable between hospitals.
  const ranged = real(priced).filter((r) => r.range);
  state.axis = ranged.length ? { lo: Math.min(...ranged.map((r) => r.range.lo)), hi: Math.max(...ranged.map((r) => r.range.hi)) } : null;
  // Complete totals and partial prices are each coloured against their own kind (a hospital fee alone
  // is only comparable with other hospital fees), and partial ones are drawn hollow so they can't be
  // mistaken for a complete total. Hospitals with no price stay grey.
  const cuts = (rs) => { const v = rs.map((r) => r.price).sort((a, b) => a - b); return [quantile(v, 1 / 3), quantile(v, 2 / 3)]; };
  const [t1, t2] = cuts(real(totals)), [p1, p2] = cuts(real(partials));
  const bandOf = (price, c1, c2) => (price <= c1 ? "low" : price <= c2 ? "mid" : "high");
  for (const r of universe) {
    r.band = r.kind === "total" ? bandOf(r.price, t1, t2)
      : r.kind === "partial" ? (real(partials).length < 3 ? "mid" : bandOf(r.price, p1, p2)) : "none";
  }

  const title = document.createElement("h2");
  title.textContent = name(state.item.name);
  summary.appendChild(title);
  if (state.item.kind === "code" && state.item.category) {
    const cat = document.createElement("p");
    cat.textContent = `${S.categoryLabel}: ${state.item.category}`;
    summary.appendChild(cat);
  }
  // A code listed as both a hospital's bill and a doctor's bill, or for both an inpatient stay and an outpatient visit,
  // is several different prices: pick which one to see.
  if (state.item.kind === "code") {
    const bills = codeBillingCounts(state.item);
    if (Object.keys(bills).length > 1) {
      const row = document.createElement("div");
      row.className = "case-switch setting-switch";
      const label = document.createElement("span");
      label.textContent = S.billShowing;
      row.append(label);
      for (const k of Object.keys(bills)) {
        const b = document.createElement("button");
        b.type = "button";
        b.textContent = `${S.billChoice[k]} · ${bills[k]}`;
        b.setAttribute("aria-pressed", String(k === state.item.billing));
        b.addEventListener("click", () => { state.item.billing = k; applyCodeSetting(state.item); render(); writeHash(); });
        row.append(b);
      }
      summary.appendChild(row);
    }
    const versions = codeVariants(state.item);
    if (Object.keys(versions).length) {
      const row = document.createElement("div");
      row.className = "case-switch setting-switch";
      const label = document.createElement("span");
      label.textContent = S.variantShowing;
      row.append(label);
      const choices = [["", S.variantAll], ...Object.entries(versions).slice(0, 6).map(([k, n]) => [k, `${variantText(k)} · ${n}`])];
      for (const [k, text] of choices) {
        const b = document.createElement("button");
        b.type = "button";
        b.textContent = text;
        b.setAttribute("aria-pressed", String(k === (state.item.variant || "")));
        b.addEventListener("click", () => { state.item.variant = k || null; applyCodeSetting(state.item); render(); writeHash(); });
        row.append(b);
      }
      summary.appendChild(row);
      const note = document.createElement("p");
      note.className = "source";
      note.append(state.item.variant ? S.variantNoteOne(variantText(state.item.variant)) : S.variantNoteAll, " ", explainToggle("variants"));
      summary.appendChild(note);
    }
    const counts = codeSettingCounts(state.item), opts = Object.keys(counts);
    if (opts.length > 1) {
      const row = document.createElement("div");
      row.className = "case-switch setting-switch";
      const label = document.createElement("span");
      label.textContent = S.settingBilledAs;
      row.append(label);
      for (const st of opts) {
        const b = document.createElement("button");
        b.type = "button";
        b.textContent = `${S.settingChoice[st]} · ${counts[st]}`;
        b.setAttribute("aria-pressed", String(st === state.item.setting));
        b.addEventListener("click", () => { state.item.setting = st; applyCodeSetting(state.item); render(); writeHash(); });
        row.append(b);
      }
      summary.appendChild(row);
    }
  }
  {
    const settings = new Set(real(universe).map((r) => r.setting).filter((x) => x === "inpatient" || x === "outpatient"));
    const key = settings.size > 1 ? "mixed" : [...settings][0];
    if (key) {
      const note = document.createElement("p");
      note.textContent = S.settingSummary[key];
      summary.appendChild(note);
    }
  }
  if (state.item.autoLabel) {
    const note = document.createElement("p");
    note.textContent = S.autoLabelNote;
    summary.appendChild(note);
  }
  if (priced.length) {
    const big = document.createElement("div");
    big.className = "big";
    big.textContent = priced.length > 1 ? S.mostRates(money(lo), money(hi)) : money(med);
    summary.appendChild(big);
    const p = document.createElement("p");
    p.textContent = S.typicalIs(money(med));
    if (state.item.components.length > 1) {
      p.textContent += ` · ${S.fullTotals(real(totals).filter((r) => !r.estimated).length)}`;
      p.append(" ", explainToggle("combined"));
    }
    summary.appendChild(p);
  }
  // How this plan fares against cash across the hospitals in this list.
  if (state.insurance !== "cash" && !state.insurance.startsWith("product:")) {
    const better = real(universe).filter((r) => r.flag?.kind === "better").length, flagged = real(universe).filter((r) => r.flag).length;
    if (flagged >= 3) {
      const plan = state.insurance === "typical" ? S.typicalPlan : $("insurance").selectedOptions[0].textContent;
      const p = document.createElement("p");
      p.textContent = `${FLAG_ICONS[flagKindForPct(100 * better / flagged)]} ${S.vsCashSummary(plan, better, flagged)} `;
      p.append(explainToggle("cashVsPlan"));
      summary.appendChild(p);
    }
  }
  for (const [key, label, explain] of [["professional", S.estimatedDoctor, "estimate"], ["facility", S.estimatedFacility, "estimateFacility"]]) {
    if (!state.estInfo?.[key]?.n) continue;
    const p = document.createElement("p");
    p.textContent = label(real(universe).filter((r) => r.estKeys.includes(key)).length) + " ";
    p.append(explainToggle(explain));
    summary.appendChild(p);
  }
  if (state.scenario !== "typical") {
    const p = document.createElement("p");
    p.textContent = S.caseNote[state.scenario] + " ";
    p.append(explainToggle("cases"));
    summary.appendChild(p);
  }
  if (state.zip && !state.zips?.[state.zip]) {
    const p = document.createElement("p");
    p.textContent = S.zipUnknown;
    summary.appendChild(p);
  }
  // What the list leaves out and why, on a line of its own.
  {
    const own = real(universe), ids = new Set(own.map((r) => r.h.ccn));
    const inRegion = state.hospitals.filter((h) => !h.isSite && (!state.stateSel || h.state === state.stateSel));
    const far = inRegion.filter((h) => !ids.has(h.ccn)).length;
    const none = own.filter((r) => r.kind === "none" && !(state.hospQuery && matchesHospital(r.h))).length;
    const hidden = own.filter((r) => r.kind !== "none" && !matchesHospital(r.h)).length;
    const n = far + none + hidden;
    if (n) {
      const reasons = [far && `${far} ${S.whyFar(state.distance)}`, none && `${none} ${S.whyNone}`, hidden && `${hidden} ${S.whyHidden}`].filter(Boolean);
      const line = document.createElement("p");
      line.className = "filter-line";
      line.textContent = S.filteringOut(n, reasons.join(", "));
      summary.appendChild(line);
    }
  }

  const sortField = state.sort === "rating" ? "cms_star_rating" : state.sort === "experience" ? "hcahps_star" : null;
  const shown = inView(priced);
  const byQuality = sortField
    ? [...shown].sort((a, b) => (b.h[sortField] ?? -1) - (a.h[sortField] ?? -1) || a.price - b.price)
    : shown;
  // Price (the default) keeps `shown`'s order, cheapest first; Distance needs a ZIP to measure from.
  const byDistance = state.sort === "distance" && state.zip && state.zips?.[state.zip]
    ? [...shown].sort((a, b) => a.dist - b.dist || a.price - b.price)
    : byQuality;

  // Best value: the best-rated hospital among the cheaper half (price at or below the median),
  // with no below-average safety flag. A quality-per-dollar ratio still let rock-bottom-price,
  // barely-average hospitals beat a well-priced, clearly-better one, since price dominated the
  // ratio; capping the field to the affordable half first, then ranking by rating, does not.
  const medianPrice = quantile(real(priced).map((r) => r.price).sort((a, b) => a - b), 0.5);
  const scored = priced
    .filter((r) => !r.estimated && r.price <= medianPrice && r.h.psi90_compare !== "worse" && r.h.hipknee_compare !== "worse")
    .map((r) => {
      const stars = [r.h.cms_star_rating, r.h.hcahps_star].filter((v) => v != null);
      const quality = stars.length ? stars.reduce((a, b) => a + b, 0) / stars.length : null;
      return { r, quality };
    })
    .filter((x) => x.quality != null && x.quality >= 3);
  const bestValueCcn = basisKind === "total" && priced.length > 1 && scored.length
    ? scored.reduce((a, b) => (b.quality > a.quality || (b.quality === a.quality && b.r.price < a.r.price)) ? b : a).r.h.ccn
    : null;

  // Best value always leads the list, whatever the sort.
  const bestValueIdx = bestValueCcn ? byDistance.findIndex((r) => r.h.ccn === bestValueCcn) : -1;
  const ordered = bestValueIdx > 0
    ? [byDistance[bestValueIdx], ...byDistance.slice(0, bestValueIdx), ...byDistance.slice(bestValueIdx + 1)]
    : byDistance;

  const byDistOrName = (rs) => (state.zip && state.zips?.[state.zip]
    ? [...rs].sort((a, b) => a.dist - b.dist)
    : [...rs].sort((a, b) => a.h.name.localeCompare(b.h.name)));
  const sections = [
    { rows: ordered, heading: null },
    { rows: basisKind === "total" ? inView(partials) : [], heading: S.groupPartial },
    { rows: byDistOrName(inView(unpriced)), heading: S.groupUnpriced },
    // Only while looking for a specific hospital: say plainly that it publishes nothing here.
    { rows: state.hospQuery ? byDistOrName(all.filter((r) => r.kind === "none")) : [], heading: S.groupNone },
  ];
  const far = outsideRadiusMatches();
  if (far.length) {
    const li = document.createElement("li");
    li.className = "radius-note";
    li.append(document.createTextNode(S.outsideRadius(far.length, state.hospQuery, state.distance) + " "));
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "link-btn";
    btn.textContent = S.showFarther;
    btn.addEventListener("click", async () => {
      state.distance = 0; $("distance").value = "";
      await loadNearbyShards();
      render(); writeHash();
    });
    li.append(btn);
    list.appendChild(li);
  }
  if (!far.length && !sections.some((sec) => sec.rows.length)) {
    const outOfCoverage = isOutOfCoverage(state.zip);
    const li = document.createElement("li");
    li.className = "empty";
    li.textContent = state.hospQuery ? S.noHospitalMatch(state.hospQuery) : outOfCoverage ? S.outOfCoverage(stateNames()) : S.noResults;
    list.appendChild(li);
  }
  for (const sec of sections) {
    if (!sec.rows.length) continue;
    if (sec.heading) {
      const h3 = document.createElement("li");
      h3.className = "group-title";
      h3.textContent = sec.heading;
      list.appendChild(h3);
    }
    for (const r of sec.rows) list.appendChild(listItem(r, bestValueCcn));
  }
  // Copy for AI: only once something has a price (the text is the cheapest hospitals and the summary's numbers).
  if (sorted.length && inView(real(priced)).length) {
    $("ai-list").hidden = false;
    $("ai-list").append(aiBox(aiListView({ own: real(universe), priced: real(priced), basisKind,
      stats: { n: sorted.length, min: sorted[0], lo, med, hi, max: sorted.at(-1) } })));
  }
  drawMarkers(sections.flatMap((sec) => sec.rows));
}

/** What to show in a row's price column: the total, a partial price with what's missing, or the
 *  cash/list price for a hospital that publishes no price under the current filter. */
function priceCell(r) {
  const S = STRINGS[state.lang];
  if (r.kind === "total") {
    if (r.estimated) return { text: "≈" + money(r.price), small: null };  // the ≈ says it; the card explains the estimate
    return { text: money(r.price), small: r.parts.length > 2 ? S.totalAddons : NO_FACILITY.has(r.h.kind) ? S.doctorOnlySmall : null };
  }
  if (r.kind === "partial") {
    const gone = r.parts.filter((p) => p.price == null).map((p) => missingName(p.comp));
    return { text: money(r.price), small: S.missingList(gone.join(", ")) };
  }
  if (r.kind === "none") return { text: S.notPublished, small: null };
  const fb = fallbackFor(r);
  return fb ? { text: money(fb.value), small: fb.key === "cash" ? S.cashShort : S.listShort } : { text: S.notPublished, small: null };
}

/** A thin bar on a shared axis: the best-to-worst span the hospital reports, with a tick at typical. */
function rangeBar(range, axis, S) {
  const span = axis.hi - axis.lo || 1;
  const pct = (v) => Math.max(0, Math.min(100, ((v - axis.lo) / span) * 100));
  const bar = document.createElement("span");
  bar.className = "rangebar";
  bar.title = S.barTitle(money(range.lo), money(range.typ), money(range.hi));
  if (range.hi > range.lo) {
    const seg = document.createElement("i");
    seg.style.left = pct(range.lo) + "%";
    seg.style.width = Math.max(pct(range.hi) - pct(range.lo), 1.5) + "%";
    bar.append(seg);
  }
  const tick = document.createElement("b");
  tick.style.left = pct(range.typ) + "%";
  bar.append(tick);
  return bar;
}

/** The cash price under the price, and an icon saying whether that price beats it: ✅ better than cash,
 *  ⚖️ about the same, ⚠️ costs more than cash. The icon is a button that opens an explanation under the row. */
function cashFlag(r, S) {
  if (r.kind === "unpriced") return null;   // an unpriced hospital's cash price is already its price
  if (!r.cmp) {
    // Say so rather than leave a blank: no cash price is listed for this one (when Cash is the plan, the
    // price column itself already says "Not published").
    if (state.insurance === "cash") return null;
    const line = document.createElement("div");
    line.className = "cashline";
    line.textContent = S.noCashInline;
    return { line, note: null };
  }
  const line = document.createElement("div");
  line.className = "cashline";
  let note = null;
  if (r.flag) {
    const icon = document.createElement("button");
    icon.type = "button";
    icon.className = "flag";
    icon.textContent = FLAG_ICONS[r.flag.kind];
    icon.title = icon.ariaLabel = { better: S.flagBetter, same: S.flagSame, worse: S.flagWorse }[r.flag.kind];
    note = document.createElement("div");
    note.className = "flag-note";
    note.hidden = true;
    note.textContent = ({ better: S.flagBetterNote, same: S.flagSameNote, worse: S.flagWorseNote }[r.flag.kind])(money(r.flag.delta));
    icon.setAttribute("aria-expanded", "false");
    icon.addEventListener("click", () => { note.hidden = !note.hidden; icon.setAttribute("aria-expanded", String(!note.hidden)); });
    line.append(icon);
  }
  const text = document.createElement("span");
  const label = r.cmp.key === "cash" ? S.cashInline : S.insurerInline;
  text.textContent = label((r.cmp.est ? "≈" : "") + money(r.cmp.value) + (r.cmp.partial ? "+" : ""));
  if (r.cmp.est) text.title = S.cashEstInline;
  line.append(text);
  return { line, note };
}

function listItem(r, bestValueCcn) {
  const S = STRINGS[state.lang];
  const li = document.createElement("li");
  li.className = "row" + (r.kind === "unpriced" || r.kind === "none" ? " dim" : "");
  const open = () => openCard(r.h.ccn);
  const b = document.createElement("button");
  b.type = "button";
  b.className = "main-btn";
  b.innerHTML = `<i class="dot ${r.band}${r.kind === "partial" ? " partial" : ""}" aria-hidden="true"></i><span class="main"><span class="name"></span><br><span class="sub"></span><span class="ratings"></span></span>`;
  b.querySelector(".name").textContent = titleCase(r.h.name);
  if (r.h.kind !== "hospital" && S.kindTags[r.h.kind]) {
    const tag = document.createElement("span");
    tag.className = "kind-tag";
    tag.textContent = S.kindTags[r.h.kind] + (r.h.guess ? " ?" : "");
    tag.title = S.kindHints[r.h.kind] + (r.h.guess ? ` — ${S.siteGuess}` : "");
    b.querySelector(".name").after(tag);
  }
  const bits = [titleCase(r.h.city), r.dist != null ? S.miles(r.dist) : null, S.settingTag[r.setting] || null];
  b.querySelector(".sub").textContent = bits.filter(Boolean).join(" · ");
  const ratings = b.querySelector(".ratings");
  const addRating = (label, n) => {
    if (n == null) return;
    const span = document.createElement("span");
    span.textContent = `${label} ${starGlyphs(n)}`;
    span.title = S.stars(n);
    ratings.append(span);
  };
  addRating(S.listCms, r.h.cms_star_rating);
  addRating(S.listExperience, r.h.hcahps_star);
  if (r.kind === "total" && r.range && state.axis) b.querySelector(".main").append(rangeBar(r.range, state.axis, S));
  if (r.h.ccn === bestValueCcn) {
    const badge = document.createElement("span");
    badge.className = "best-value";
    badge.textContent = S.bestValue;
    badge.title = S.bestValueHint;
    b.querySelector(".name").after(badge);
  }
  b.addEventListener("click", open);
  li.appendChild(b);

  // Price column: the price (opens the card too), then the cash price with its icon.
  const side = document.createElement("div");
  side.className = "pricecol";
  const cell = priceCell(r);
  const priceBtn = document.createElement("button");
  priceBtn.type = "button";
  priceBtn.className = "price";
  priceBtn.textContent = cell.text;
  if (cell.small) {
    const small = document.createElement("small");
    small.textContent = cell.small;
    priceBtn.append(small);
  }
  priceBtn.addEventListener("click", open);
  side.append(priceBtn);
  const cash = r.kind === "none" ? null : cashFlag(r, S);
  if (cash) side.append(cash.line);
  li.appendChild(side);
  if (cash?.note) li.appendChild(cash.note);   // after the price column, so the note gets its own row
  return li;
}

/** A "(explain this)" toggle that reveals a short note. Safe inside a <summary>: it stops
 *  the click from also toggling the parent <details>. */
function explainToggle(key) {
  const S = STRINGS[state.lang];
  const wrap = document.createElement("span");
  wrap.className = "explain";
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "explain-btn";
  btn.textContent = S.explainThis;
  btn.setAttribute("aria-expanded", "false");
  const note = document.createElement("span");
  note.className = "explain-note";
  const text = S.explain[key];
  note.textContent = typeof text === "function" ? text(state.estInfo || {}) : text;
  note.hidden = true;
  btn.addEventListener("click", (e) => {
    e.preventDefault();
    e.stopPropagation();
    note.hidden = !note.hidden;
    btn.setAttribute("aria-expanded", String(!note.hidden));
  });
  wrap.append(btn, note);
  return wrap;
}

function titleCase(s) {
  if (/[a-z]/.test(s || "")) return s;  // already mixed case, e.g. a name from the hospital's own file
  return (s || "").toLowerCase().replace(/\b([a-z])/g, (m) => m.toUpperCase())
    .replace(/\b(Of|And|For|The|At)\b/g, (m) => m.toLowerCase()).replace(/\bIi\b/, "II").replace(/\bUchicago\b/, "UChicago");
}

// --- card ----------------------------------------------------------------------------

/** Close the hospital card and take it out of the shareable link. Everything that closes the card goes
 *  through here; the dialog's own close event (the Escape key) is only a backup. */
function closeCard() {
  if ($("card").open) $("card").close();
  if (state.openCcn) { state.openCcn = null; writeHash(); }
  highlight(null);
}

/** One section for a procedure billed in several parts (hospital fee + doctor's fee, plus any add-ons ticked):
 *  a row per kind of price giving the total with each part inline, and one list of insurer rates that
 *  adds the parts up. Estimated parts have no published rates, so they only appear in the typical row. */
function combinedSection(parts, item, pid, el, rangeNode) {
  const S = STRINGS[state.lang];
  const wrap = el("div", "component combined");
  wrap.append(el("h3", null, S.combinedTitle));
  const label = (p) => shortName(p.comp).toLowerCase();
  const published = parts.filter((p) => p.rec);
  for (const p of published) {
    const rec = p.rec;
    const code = p.comp.codes.find((c) => c.type === rec.code_type && (c.code === rec.code || `${c.code}-1` === rec.code)) || p.comp.codes[0];
    const setting = S.settings[p.comp.setting] ? ` (${S.settings[p.comp.setting]})` : "";
    wrap.append(el("div", "code", `${shortName(p.comp)}${setting}: ${code.label ? code.label + " · " : ""}${rec.code_type || code.type} ${rec.code || code.code}`));
    if (rec.hospital_label) wrap.append(el("div", "code", `${S.hospitalCalls}: “${plainText(rec.hospital_label)}”`));
    const r = rangeNode(rec);
    if (r) wrap.append(r);
  }
  // A value with the parts that make it up: "$5,900  $4,273 hospital fee + $1,627 doctor's fee".
  const cell = (values, missing = S.notInFile, estKey) => {   // values: [part, number|null][]
    const have = values.filter(([, v]) => v != null);
    if (!have.length) return null;
    const td = el("td", null);
    td.append(el("strong", null, money(have.reduce((t, [, v]) => t + v, 0))));
    const line = el("div", "breakdown");
    values.forEach(([p, v], i) => {
      if (i) line.append(" + ");
      line.append(v != null ? `${p.est || (estKey && p[estKey]) ? "≈" : ""}${money(v)} ${label(p)}` : `${missing.toLowerCase()} (${label(p)})`);
    });
    td.append(line);
    return td;
  };
  const table = el("table", "facts");
  const row = (title, values, explainKey, missing, estKey) => {
    const td = cell(values, missing, estKey);
    const tr = document.createElement("tr");
    const th = el("th", null, title);
    if (explainKey) th.append(explainToggle(explainKey));
    tr.append(th, td || el("td", null, S.notPublished));
    table.append(tr);
  };
  row(S.headline.typical, parts.map((p) => [p, p.typ]), "typical");
  const cashEsts = parts.filter((p) => p.cashEst);
  row(S.cashPrice, parts.map((p) => [p, p.rec ? p.cash : null]), cashEsts.length ? "cashEstimate" : "cash", S.notPublished, "cashEst");
  if (parts.some((p) => p.rec?.gross != null)) row(S.listPrice, parts.map((p) => [p, p.rec ? p.rec.gross ?? null : null]), "list", S.notPublished);
  for (const p of published) {
    if (p.rec.medicare) {
      const tr = document.createElement("tr");
      const th = el("th", null, `${S.medicarePaid(p.rec.medicare.year)} (${label(p)})`);
      th.append(explainToggle("medicare"));
      tr.append(th, el("td", null, money(p.rec.medicare.avg_paid)));
      table.append(tr);
    } else if (item.medicareNational && p.key === "facility") {
      const tr = document.createElement("tr");
      const th = el("th", null, `${S.medicareNational(item.medicareNational.year)} (${label(p)})`);
      th.append(explainToggle("medicare"));
      tr.append(th, el("td", null, money(item.medicareNational.avg_paid)));
      table.append(tr);
    }
  }
  wrap.append(table);
  const owner = state.byCcn.get(pid);
  if (owner?.cash_is_list && published.some((p) => p.rec.cash == null)) wrap.append(el("p", "source", S.cashIsListNote));
  if (published.some((p) => p.rec.cash_src === "self_pay")) wrap.append(el("p", "source", S.cashSelfPayNote));
  if (cashEsts.length) wrap.append(el("p", "source", S.cashEstNote(Math.round(100 * cashEsts[0].cashEst.ratio), cashEsts[0].cashEst.n)));
  if (published.some((p) => p.rec.cash == null && p.rec.setting === "inpatient" && ["MS-DRG", "APR-DRG"].includes(p.rec.code_type))) wrap.append(el("p", "source", S.cashInpatientNote));
  for (const p of published) {
    if (p.rec.n_estimated) wrap.append(el("p", "source", S.estimatedNote(p.rec.n_estimated, p.rec.n_rates)));
    if (p.rec.n_per_diem) wrap.append(el("p", "source", S.perDiem(p.rec.n_per_diem)));
  }

  // Insurer by insurer: each plan's hospital fee and doctor's fee added together.
  const keys = new Set();
  for (const p of published) for (const k of Object.keys(p.rec.insurers || {})) if (!k.startsWith("Other|")) keys.add(k);
  const ncParts = published.map((p) => ({ nc: outOfNetworkFor(p.rec), floor: highestListed(p.rec) }));
  const ncKnown = ncParts.filter((x) => x.nc != null || x.floor != null);
  if (keys.size || ncKnown.length) {
    const det = el("details", "insurers");
    const summary = el("summary", null, S.allInsurers);
    summary.append(explainToggle("insurers"));
    det.append(summary);
    const tbl = el("table", "facts");
    const entries = [...keys].map((k) => [k, parts.map((p) => [p, p.rec?.insurers?.[k] ?? null])])
      .sort((a, b) => a[1].reduce((t, [, v]) => t + (v ?? 0), 0) - b[1].reduce((t, [, v]) => t + (v ?? 0), 0));
    for (const [k, values] of entries) {
      const [insurer, product] = k.split("|");
      const tr = document.createElement("tr");
      tr.append(el("th", null, `${insurer} · ${S.products[product] || product}`), cell(values));
      tbl.append(tr);
    }
    const last = document.createElement("tr");
    const th = el("th", null, S.outOfState);
    th.append(explainToggle("nonContracted"));
    const complete = published.length === parts.length && ncParts.every((x) => x.nc != null);
    const total = ncKnown.reduce((t, x) => t + (x.nc ?? x.floor), 0);
    last.append(th, el("td", null, !ncKnown.length ? S.notListed : (complete ? "" : S.floorOnly) + money(total)));
    tbl.append(last);
    det.append(tbl);
    wrap.append(det);
  }
  return wrap;
}

// "Report a mistake" opens the issue form on GitHub, with what we know filled in.
const REPORT_URL = "https://github.com/dcreey/healthcare-map/issues/new?template=mistake.yml";
const reportUrl = (title, place) =>
  REPORT_URL + "&" + new URLSearchParams({ title: `Mistake: ${title}`, place, page: location.href }).toString();

function openCard(ccn) {
  const S = STRINGS[state.lang], h = state.byCcn.get(ccn), item = state.item;
  const pid = priceId(h);
  const parts = state.lastRows?.find((r) => r.h.ccn === ccn)?.parts || billsFor(h, partsFor(item, pid));
  const first = parts.find((p) => p.rec) || null;   // source date and range come from a published bill
  const multi = parts.length > 1;
  const priced = parts.filter((p) => p.price != null);
  const total = priced.length ? priced.reduce((sum, p) => sum + p.price, 0) : null;
  const body = $("card-body");
  body.innerHTML = "";
  const el = (tag, cls, text) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  };
  const h2 = el("h2", null, titleCase(h.name));
  h2.id = "card-title";
  body.append(h2, el("p", "addr", `${titleCase(h.address)}, ${titleCase(h.city)}, ${h.state} ${h.zip}`));
  if (h.isSite) {
    const parent = state.byCcn.get(h.parentCcn);
    const note = el("p", "site-note", S.siteNote(titleCase(parent.name)) + " ");
    const go = el("button", "link-btn", titleCase(parent.name));
    go.type = "button";
    go.addEventListener("click", () => openCard(parent.ccn));
    note.append(go);
    body.append(note);
    body.append(el("p", "source", S.siteSource(titleCase(parent.name))));
    if (h.guess) body.append(el("p", "source", S.siteGuess));
    if (h.kind !== "hospital") body.append(el("p", "source", S.sitePriceCaveat));
    if (h.approx) body.append(el("p", "source", S.approxPin));
    if (NO_FACILITY.has(h.kind) && item.components.some((c) => c.role === "facility")) {
      body.append(el("p", "site-note", S.noFacilityNote(S.kindTags[h.kind])));
    }
  } else {
    if (h.cms_name) body.append(el("p", "source", S.cmsListedAs(titleCase(h.cms_name))));
    const others = state.hospitals.filter((x) => x.parentCcn === h.ccn);
    if (others.length) {
      const p = el("p", "site-note", S.alsoCovers + " ");
      others.forEach((x, i) => {
        if (i) p.append(", ");
        const b = el("button", "link-btn", titleCase(x.name));
        b.type = "button";
        b.addEventListener("click", () => openCard(x.ccn));
        p.append(b);
      });
      body.append(p);
    }
  }

  const quality = el("ul", "quality");
  const qrow = (label, value, title, explainKey) => {
    if (value == null) return;
    const li = document.createElement("li");
    li.append(document.createTextNode(`${value} · ${label}`));
    if (title) li.title = title;
    if (explainKey) li.append(explainToggle(explainKey));
    quality.append(li);
  };
  if (h.cms_star_rating != null) qrow(S.qualityOverall, starGlyphs(h.cms_star_rating), S.stars(h.cms_star_rating), "cmsRating");
  if (h.hcahps_star != null) qrow(S.qualityExperience, starGlyphs(h.hcahps_star), S.stars(h.hcahps_star), "experienceRating");
  if (h.psi90_compare) qrow(S.qualitySafety, S.compare[h.psi90_compare]);
  if (h.hipknee_compare) qrow(S.qualityHipKnee, S.compare[h.hipknee_compare]);
  if (quality.children.length) body.append(quality, el("p", "source", S.qualitySource));

  // The same "typical / cash / plan" range line is used under a single bill's headline and, for
  // services with several bills, inside each bill's own section.
  const rangeNode = (rec) => {
    const wrap = el("div", "range-wrap");
    if (rec?.neg_min != null && rec.n_rates > 1) {
      const div = el("div", "range");
      div.append(
        document.createTextNode(S.rangeAcross(money(rec.neg_p10 ?? rec.neg_p25 ?? rec.neg_min), money(rec.neg_p90 ?? rec.neg_p75 ?? rec.neg_max), rec.n_rates)),
        explainToggle("range"),
      );
      wrap.append(div);
    }
    if (rec?.gross_levels > 1) {
      const div = el("div", "range");
      div.append(document.createTextNode(S.pricesAcross(rec.gross_levels, money(rec.gross_lo), money(rec.gross_hi))), explainToggle("lines"));
      wrap.append(div);
    }
    return wrap.children.length ? wrap : null;
  };

  const head = el("div", "headline");
  const billLabel = multi ? (priced.length === 0 ? "" : ` · ${priced.length === parts.length ? S.totalSmall : S.partialTotal}`)
    : first?.comp.role ? ` · ${shortName(first.comp)}` : "";
  head.append(el("div", "what", `${name(item.name)}${billLabel} · ${
    state.insurance === "typical" ? S.headline.typical : state.insurance === "cash" ? S.headline.cash : S.headline.plan + ": " + $("insurance").selectedOptions[0].textContent}${
    state.scenario === "typical" ? "" : " · " + (state.scenario === "best" ? S.caseBest : S.caseWorst)}`));
  head.append(el("div", "amount", total == null ? S.notPublished : money(total)));
  if (total != null) {
    const sum = (key) => priced.reduce((t, p) => t + (p[key] ?? p.typ), 0);
    const lo = sum("lo"), typ = sum("typ"), hi = sum("hi");
    if (hi > lo) {
      const line = el("div", "range", S.caseLine(money(lo), money(typ), money(hi)) + " ");
      line.append(explainToggle("cases"));
      head.append(line);
    } else if (state.scenario !== "typical") {
      head.append(el("div", "range", S.noSpread));
    }
  }
  if (priced.length && priced.length < parts.length) {
    const missing = parts.filter((p) => p.price == null).map((p) => missingName(p.comp)).join(" and ");
    head.append(el("div", "partial-note", S.partialNote(missing)));
  }
  for (const p of parts.filter((x) => x.est)) {
    const est = el("div", "partial-note", (p.key === "facility" ? S.estNoteFacility : S.estNote) + " ");
    est.append(explainToggle(p.key === "facility" ? "estimateFacility" : "estimate"));
    head.append(est);
  }
  if (multi) {
    // One line: the total is the sum of these, including any bill this hospital's file doesn't contain.
    const line = el("div", "inline-breakdown");
    line.append("= ");
    parts.forEach((p, i) => {
      if (i) line.append(" + ");
      const label = shortName(p.comp).toLowerCase() + (p.alternatives && S.settings[p.comp.setting] ? ` (${S.settings[p.comp.setting]})` : "");
      if (p.price != null) {
        line.append(el("strong", null, (p.est ? "≈" : "") + money(p.price)), ` ${label}${p.est ? ` (${S.estShort})` : ""}`);
      } else {
        line.append(el("span", "muted", `${label}: ${S.notInFile}`));
      }
    });
    head.append(line);
    const how = el("div", "range");
    how.append(document.createTextNode(S.howTotal + " "), explainToggle("combined"));
    head.append(how);
  } else if (first) {
    const r = rangeNode(first.rec);
    if (r) head.append(r);
  }
  if (total == null && first) head.append(el("div", "range", S.noDollarRate));
  const facilityPart = parts.find((p) => p.key === "facility" && p.rec) || parts.find((p) => !p.comp.role && p.rec);
  const billedAs = NO_FACILITY.has(h.kind) ? null : facilityPart?.rec?.setting;
  if (S.settingLine[billedAs]) head.append(el("div", "range setting-line", S.settingLine[billedAs]));
  body.append(head);

  if (multi) body.append(combinedSection(parts, item, pid, el, rangeNode));
  for (const comp of multi ? [] : item.components) {
    const rec = comp.byCcn.get(pid);
    if (!rec || (NO_FACILITY.has(h.kind) && comp.role === "facility")) continue;
    const wrap = el("div", multi ? "component" : null);
    if (comp.role) {
      const setting = S.settings[comp.setting] && !NO_FACILITY.has(h.kind) ? ` (${S.settings[comp.setting]})` : "";
      wrap.append(el("h3", null, (S.roles[comp.role] || name(comp.name)) + setting));
    }
    const code = comp.codes.find((c) => c.type === rec.code_type && (c.code === rec.code || `${c.code}-1` === rec.code)) || comp.codes[0];
    wrap.append(el("div", "code", `${code.label ? code.label + " · " : ""}${rec.code_type || code.type} ${rec.code || code.code}`));
    if (rec.hospital_label) wrap.append(el("div", "code", `${S.hospitalCalls}: “${plainText(rec.hospital_label)}”`));
    if (multi) { const r = rangeNode(rec); if (r) wrap.append(r); }

    const table = el("table", "facts");
    const row = (label, value, explainKey) => {
      if (value == null) return;
      const tr = document.createElement("tr");
      const th = el("th", null, label);
      if (explainKey) th.append(explainToggle(explainKey));
      tr.append(th, el("td", null, value));
      table.append(tr);
    };
    row(S.headline.typical, money(rec.products?.commercial ?? rec.neg_median), "typical");
    const part = parts.find((x) => x.rec === rec);
    row(S.cashPrice, rec.cash != null ? money(rec.cash) : part?.cashEst ? "≈" + money(part.cash) : S.notPublished, part?.cashEst ? "cashEstimate" : "cash");
    row(S.listPrice, rec.gross != null ? money(rec.gross) : null, "list");
    if (rec.medicare) row(S.medicarePaid(rec.medicare.year), money(rec.medicare.avg_paid), "medicare");
    else if (item.medicareNational) row(S.medicareNational(item.medicareNational.year), money(item.medicareNational.avg_paid), "medicare");
    wrap.append(table);
    const owner = state.byCcn.get(pid);
    if (rec.cash == null && owner?.cash_is_list) wrap.append(el("p", "source", S.cashIsListNote));
    else if (rec.cash_src === "self_pay") wrap.append(el("p", "source", S.cashSelfPayNote));
    else if (part?.cashEst) wrap.append(el("p", "source", S.cashEstNote(Math.round(100 * part.cashEst.ratio), part.cashEst.n)));
    else if (rec.cash == null && rec.setting === "inpatient" && ["MS-DRG", "APR-DRG"].includes(rec.code_type)) wrap.append(el("p", "source", S.cashInpatientNote));
    if (rec.n_estimated) wrap.append(el("p", "source", S.estimatedNote(rec.n_estimated, rec.n_rates)));
    if (rec.n_per_diem) wrap.append(el("p", "source", S.perDiem(rec.n_per_diem)));

    const ins = Object.entries(rec.insurers || {}).filter(([k]) => !k.startsWith("Other|")).sort((a, b) => a[1] - b[1]);
    // What the hospital lists for plans it has no contract with closes the list: it is the line for an
    // out-of-state or otherwise unlisted plan.
    const ncValue = outOfNetworkFor(rec);
    if (ins.length || ncValue != null) {
      const det = el("details", "insurers");
      const summary = el("summary", null, S.allInsurers);
      summary.append(explainToggle("insurers"));
      det.append(summary);
      const tbl = el("table", "facts");
      for (const [k, v] of ins) {
        const [insurer, product] = k.split("|");
        const tr = document.createElement("tr");
        tr.append(el("th", null, `${insurer} · ${S.products[product] || product}`), el("td", null, money(v)));
        tbl.append(tr);
      }
      const last = document.createElement("tr");
      const th = el("th", null, S.outOfState);
      th.append(explainToggle("nonContracted"));
      const floor = ncValue == null ? highestListed(rec) : null;
      last.append(th, el("td", null, ncValue != null ? money(ncValue) : floor != null ? S.floorOnly + money(floor) : S.notListed));
      tbl.append(last);
      det.append(tbl);
      wrap.append(det);
    }

    body.append(wrap);
  }

  if (item.not_included?.length) {
    const note = el("div", "note");
    note.append(el("strong", null, S.notIncluded + ": "), document.createTextNode(item.not_included.join(", ")));
    if (item.addOns?.length) {
      note.append(" ");
      const go = el("button", "link-btn", S.addToTotal);
      go.type = "button";
      go.addEventListener("click", () => {
        closeCard();
        const box = $("addons");
        box.open = true;
        box.scrollIntoView({ block: "center" });
        box.classList.add("flash");
        setTimeout(() => box.classList.remove("flash"), 1600);
      });
      note.append(go);
    }
    body.append(note);
  }
  if (item.notes) body.append(el("div", "note", item.notes));
  const qaFlags = hospitalQaFlags(pid);
  if (qaFlags.length) {
    const Q = S.qa;
    const box = el("div", "qa-notice");
    box.append(el("strong", null, Q.cardHeading));
    const ul = document.createElement("ul");
    for (const f of qaFlags) {
      if (Q.flagNotes[f]) ul.append(el("li", null, Q.flagNotes[f]));
    }
    if (ul.children.length) {
      box.append(ul);
      const more = el("button", "link-btn", Q.cardMore);
      more.type = "button";
      more.addEventListener("click", () => { closeCard(); openQa(); });
      box.append(more);
      body.append(box);
    }
  }
  body.append(el("div", "note", S.notYourBill));
  if (parts.some((p) => p.rec)) body.append(aiBox(aiCardView(h, parts)));
  const src = el("p", "source", S.source(date(first?.rec.source_date || h.source_date)) + " ");
  if (h.price_files?.[0]) {
    const a = el("a", null, S.sourceLink);
    a.href = h.price_files[0]; a.rel = "noopener"; a.target = "_blank";
    src.append(a);
  }
  body.append(src);
  const report = el("a", "report", S.reportMistake);
  report.rel = "noopener"; report.target = "_blank"; report.href = REPORT_URL;
  // Filled in on click, so the page link includes this card's address in the URL.
  report.addEventListener("click", () => {
    report.href = reportUrl(titleCase(h.name), `${titleCase(h.name)}, ${titleCase(h.address)}, ${titleCase(h.city)}, ${h.state} ${h.zip} (CMS ${h.ccn})`);
  });
  const reportP = el("p", "source");
  reportP.append(report);
  body.append(reportP);

  $("card").showModal();
  state.openCcn = ccn;
  writeHash();
  highlight(ccn);
}

// --- Copy for AI -----------------------------------------------------------------------
//
// A "Copy for AI" row under the list and in each hospital card: the numbers on screen as plain text, to paste into
// the AI chat of the person's choice, plus links that open Claude, ChatGPT, Grok or Perplexity with it. Built only
// from what the page has already loaded (no request, nothing sent anywhere by the site). The page has no personal
// inputs (no income, usage or copay), and the ZIP, procedure and insurer are already in the link by design, so
// there is no "include my numbers" choice. docs/ai-copy.md has the views and the limits.

// Link formats tested December 2026 (the lab site's AI_CHATS); Gemini and Copilot ignore prompts in links.
const AI_CHATS = [
  { name: "Claude", url: "https://claude.ai/new?q=" },
  { name: "ChatGPT", url: "https://chatgpt.com/?prompt=" },
  { name: "Grok", url: "https://grok.com/?q=" },
  { name: "Perplexity", url: "https://www.perplexity.ai/?q=" },
];
const AI_URL_MAX = 6000;     // an Ask link carries the data itself only up to this length; else it copies first
const AI_TEXT_MAX = 20000;   // the longest text copied: tables are cut to fit
const AI_LIST_ROWS = 25;     // hospitals copied from a list (the cheapest)
const AI_INSURER_ROWS = 40;  // rates by insurer copied per bill (the lowest)

/** Dollars as the copied text writes them, the same rounding as the page: whole dollars, cents under $10. */
function aiMoney(v) {
  if (v == null || !Number.isFinite(v)) return "—";
  const digits = Math.abs(v) < 10 ? 2 : 0;
  return "$" + v.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}
const aiCell = (v) => String(v ?? "").replace(/\|/g, "/").replace(/\s+/g, " ").trim() || "—";
/** A small Markdown table. */
function aiTable(head, rows) {
  return [head, head.map(() => "---"), ...rows].map((r) => `| ${r.map(aiCell).join(" | ")} |`).join("\n");
}

/** The copied text. view = { lead, facts: [lines], tables: [{ title(shown, total), head, rows, total?, limit?, more? }],
 *  notes: [lines] }. A table keeps its first rows (the caller orders them, cheapest first) up to its limit, and drops
 *  more from the end until the whole text fits in `max` characters; its title says how many of how many it shows. */
function aiText(view, max = AI_TEXT_MAX) {
  const tables = view.tables || [];
  const compose = (keep) => {
    const out = [view.lead, ""];
    if (view.facts?.length) out.push(...view.facts, "");
    tables.forEach((tb, i) => {
      if (!keep[i]) return;
      const total = tb.total ?? tb.rows.length;
      out.push(tb.title(keep[i], total), aiTable(tb.head, tb.rows.slice(0, keep[i])));
      if (keep[i] < total && tb.more) out.push(tb.more);
      out.push("");
    });
    if (view.notes?.length) out.push(...view.notes);
    return out.join("\n").replace(/\n{3,}/g, "\n\n").trim() + "\n";
  };
  const keep = tables.map((tb) => Math.min(tb.rows.length, tb.limit ?? Infinity));
  let text = compose(keep);
  while (text.length > max && keep.some((k) => k > 0)) {
    const i = keep.indexOf(Math.max(...keep));
    keep[i] = Math.max(0, keep[i] - Math.max(1, Math.ceil(keep[i] / 10)));
    text = compose(keep);
  }
  return text.length > max ? text.slice(0, max - 16) + "\n[cut to fit]\n" : text;
}

/** The Ask links. The data rides in the link only if every link stays under AI_URL_MAX characters; otherwise each link
 *  carries `short` (which says the data comes next) and clicking it copies the data first. */
function aiLinks(text, short) {
  const fits = AI_CHATS.every((c) => (c.url + encodeURIComponent(text)).length <= AI_URL_MAX);
  return AI_CHATS.map((c) => ({ name: c.name, href: c.url + encodeURIComponent(fits ? text : short), copyFirst: !fits }));
}

/** The page's own address for this view (the hash holds the search; see writeHash). */
function aiPageUrl(card) {
  const p = hashParams();
  p.delete("pick"); p.delete("q");
  p.delete("map");   // the ZIP or state places the map; a saved position can be stale by the time it's copied
  if (card) p.set("card", card); else p.delete("card");
  return `${location.origin}${location.pathname}#${p.toString()}`;
}
function aiPlanLabel() {
  const S = STRINGS[state.lang];
  const plan = state.insurance === "typical" ? S.headline.typical : state.insurance === "cash" ? S.headline.cash
    : `${S.headline.plan}: ${$("insurance").selectedOptions[0]?.textContent || state.insurance}`;
  return plan + (state.scenario === "typical" ? "" : ` (${state.scenario === "best" ? S.caseBest : S.caseWorst})`);
}
function aiWhere() {
  const A = STRINGS[state.lang].ai;
  const bits = [];
  if (state.zip && state.zips?.[state.zip]) bits.push(A.nearZip(state.zip, state.distance));
  else if (state.stateSel) bits.push(A.inState(STATE_NAMES[state.stateSel] || state.stateSel));
  if (state.hospQuery) bits.push(A.matching(state.hospQuery));
  return bits.join(", ");
}
function aiSourceDates(recs) {
  const ds = recs.map((r) => r?.source_date).filter((d) => /^\d{4}-\d{2}-\d{2}$/.test(d || "")).sort();
  return ds.length ? (ds[0] === ds.at(-1) ? ds[0] : `${ds[0]} – ${ds.at(-1)}`) : null;
}
/** "CPT 70551" for a code search (its id is "CPT:70551"), else null: a service's codes are in its bills. */
const aiCodeOf = (item) => (item.kind === "code" ? item.id.replace(":", " ") : null);
const aiStars = (n) => (n == null ? "—" : `${n}/5`);
const aiBillsName = (parts) => parts.filter((p) => p.price != null).map((p) => shortName(p.comp).toLowerCase() + (p.est ? ` (${STRINGS[state.lang].estShort})` : "")).join(" + ");

/** The list's text: the procedure across the hospitals listed (not the map's viewport, which depends on screen size;
 *  the list is what the link restores). Counts and statistics match the summary above the list; the table is the
 *  cheapest AI_LIST_ROWS of the hospitals listed with a price. */
function aiListView({ own, priced, basisKind, stats }) {
  const S = STRINGS[state.lang], A = S.ai, item = state.item;
  const url = aiPageUrl(null);
  const count = (k) => own.filter((r) => r.kind === k).length;
  const shown = priced.filter((r) => matchesHospital(r.h)).sort((a, b) => a.price - b.price);
  const multi = item.components.length > 1, zip = !!(state.zip && state.zips?.[state.zip]);
  const cmpHead = state.insurance === "cash" ? S.headline.typical : A.colCash;
  const head = [A.colRank, A.colHospital, A.colCity, A.colPrice, ...(multi ? [A.colIncludes] : []), cmpHead,
    ...(zip ? [A.colMiles] : []), A.colCms, A.colExperience, A.colId];
  const rows = shown.map((r, i) => [
    i + 1, titleCase(r.h.name), `${titleCase(r.h.city)}, ${r.h.state}`, (r.estimated ? "≈" : "") + aiMoney(r.price),
    ...(multi ? [aiBillsName(r.parts)] : []),
    r.cmp ? (r.cmp.est ? "≈" : "") + aiMoney(r.cmp.value) + (r.cmp.partial ? "+" : "") : "—",
    ...(zip ? [r.dist.toFixed(1)] : []), aiStars(r.h.cms_star_rating), aiStars(r.h.hcahps_star), r.h.ccn,
  ]);
  const facts = [
    A.listCounts(count("total"), count("partial"), count("unpriced"), count("none"), multi),
    ...(stats ? [A.listStats(aiMoney(stats.min), aiMoney(stats.lo), aiMoney(stats.med), aiMoney(stats.hi), aiMoney(stats.max), stats.n, basisKind === "total" || !multi)] : []),
  ];
  if (own.some((r) => r.estimated)) facts.push(A.estimated);
  if (shown.slice(0, AI_LIST_ROWS).some((r) => r.cmp?.partial)) facts.push(A.partialCmp);
  const notes = [
    A.sources(aiSourceDates(own.flatMap((r) => r.parts.map((p) => p.rec)))),
    A.caveat, ...(state.insurance === "typical" ? [A.typicalCaveat] : []),
    "", A.listQuestion, A.instruction,
  ];
  const view = {
    lead: A.listLead(name(item.name), aiCodeOf(item), aiWhere(), aiPlanLabel(), url),
    facts,
    tables: [{ title: (n, total) => A.listTable(n, total), head, rows, limit: AI_LIST_ROWS, more: A.fullList(url) }],
    notes,
  };
  return { text: aiText(view), short: A.short(url) };
}

/** One hospital's text, for the selected procedure: the card's numbers, bill by bill, with the rates by insurer. */
function aiCardView(h, parts) {
  const S = STRINGS[state.lang], A = S.ai, item = state.item;
  const url = aiPageUrl(h.ccn);
  const priced = parts.filter((p) => p.price != null);
  const total = priced.length ? priced.reduce((t, p) => t + p.price, 0) : null;
  const facts = [A.cardAddress(`${titleCase(h.address)}, ${titleCase(h.city)}, ${h.state} ${h.zip}`, h.ccn)];
  if (h.isSite) facts.push(S.siteNote(titleCase(state.byCcn.get(h.parentCcn)?.name || "")));
  facts.push(A.cardPrice(aiPlanLabel(), total == null ? A.notPublished : aiMoney(total),
    parts.length > 1 && priced.length ? aiBillsName(parts) : null, priced.length < parts.length && priced.length > 0));
  if (total != null) {
    const sum = (key) => priced.reduce((t, p) => t + (p[key] ?? p.typ), 0);
    if (sum("hi") > sum("lo")) facts.push(A.cardSpread(aiMoney(sum("lo")), aiMoney(sum("typ")), aiMoney(sum("hi"))));
  }
  if (parts.some((p) => p.est)) facts.push(A.estimated);
  const quality = [
    h.cms_star_rating != null && `${S.qualityOverall} ${aiStars(h.cms_star_rating)}`,
    h.hcahps_star != null && `${S.qualityExperience} ${aiStars(h.hcahps_star)}`,
    h.psi90_compare && `${S.qualitySafety}: ${S.compare[h.psi90_compare]}`,
    h.hipknee_compare && `${S.qualityHipKnee}: ${S.compare[h.hipknee_compare]}`,
  ].filter(Boolean);
  if (quality.length) facts.push(A.quality(quality.join("; ")));
  if (item.not_included?.length) facts.push(`${S.notIncluded}: ${item.not_included.join(", ")}`);

  const withRec = parts.filter((p) => p.rec);
  const billRows = withRec.map((p) => {
    const rec = p.rec, comp = p.comp;
    const code = comp.codes.find((c) => c.type === rec.code_type && (c.code === rec.code || `${c.code}-1` === rec.code)) || comp.codes[0];
    const medicare = rec.medicare ? `${aiMoney(rec.medicare.avg_paid)} (${rec.medicare.year})`
      : item.medicareNational ? `${aiMoney(item.medicareNational.avg_paid)} (${A.national}, ${item.medicareNational.year})` : "—";
    return [
      comp.role ? S.rolesShort[comp.role] || name(comp.name) : name(item.name),
      `${code?.label ? code.label + ", " : ""}${rec.code_type || code?.type || ""} ${rec.code || code?.code || ""}`,
      aiMoney(rec.products?.commercial ?? rec.neg_median),
      rec.neg_min != null && rec.n_rates > 1 ? `${aiMoney(rec.neg_p10 ?? rec.neg_p25 ?? rec.neg_min)}–${aiMoney(rec.neg_p90 ?? rec.neg_p75 ?? rec.neg_max)} (${rec.n_rates})` : "—",
      rec.cash != null ? aiMoney(rec.cash) : p.cashEst ? "≈" + aiMoney(p.cash) : "—",
      aiMoney(rec.gross), medicare,
    ];
  });
  for (const p of withRec) {
    const bill = parts.length > 1 ? `${shortName(p.comp)}: ` : "";
    if (p.rec.n_per_diem) facts.push(bill + S.perDiem(p.rec.n_per_diem));
    if (p.rec.n_estimated) facts.push(bill + S.estimatedNote(p.rec.n_estimated, p.rec.n_rates));
  }
  const tables = [{ title: () => A.billsTable, head: [A.colBill, A.colCode, S.headline.typical, A.colRange, S.cashPrice, S.listPrice, A.colMedicare], rows: billRows }];
  for (const p of withRec) {
    const ins = Object.entries(p.rec.insurers || {}).filter(([k]) => !k.startsWith("Other|")).sort((a, b) => a[1] - b[1]);
    if (!ins.length) continue;
    const bill = parts.length > 1 ? shortName(p.comp) : null;
    tables.push({
      title: (n, total) => A.insurersTable(bill, n, total), head: [A.colInsurer, A.colPlanType, A.colRate],
      rows: ins.map(([k, v]) => { const [insurer, product] = k.split("|"); return [insurer, S.products[product] || product, aiMoney(v)]; }),
      limit: AI_INSURER_ROWS, more: A.fullCard(url),
    });
  }
  const notes = [
    A.cardSource(aiSourceDates(withRec.map((p) => p.rec)) || h.source_date || "?", h.price_files?.[0] || null),
    ...(withRec.some((p) => p.rec.medicare) || item.medicareNational ? [A.medicareSource] : []),
    ...(quality.length ? [S.qualitySource] : []),
    A.caveat, ...(state.insurance === "typical" ? [A.typicalCaveat] : []),
    "", A.cardQuestion, A.instruction,
  ];
  const view = {
    lead: A.cardLead(name(item.name), aiCodeOf(item), titleCase(h.name), url),
    facts, tables, notes,
  };
  return { text: aiText(view), short: A.short(url) };
}

/** Copies text: the Clipboard API, else a hidden textarea and execCommand (older browsers, or no clipboard permission). */
async function copyText(text) {
  try { await navigator.clipboard.writeText(text); return true; } catch { /* fall back */ }
  const ta = document.createElement("textarea");
  ta.value = text; ta.setAttribute("readonly", ""); ta.className = "offscreen";
  document.body.append(ta); ta.select();
  let ok = false;
  try { ok = document.execCommand("copy"); } catch { /* not allowed */ }
  ta.remove();
  return ok;
}

/** The row itself: Copy for AI, the Ask links, a note, and "See what's copied" with the exact text. */
function aiBox({ text, short }) {
  const A = STRINGS[state.lang].ai;
  const box = document.createElement("div");
  box.className = "ai-copy";
  const row = document.createElement("div");
  row.className = "ai-row";
  const status = document.createElement("span");
  status.className = "ai-status";
  status.setAttribute("role", "status");
  status.setAttribute("aria-live", "polite");
  let timer;
  const say = (msg) => { status.textContent = msg; clearTimeout(timer); timer = setTimeout(() => { status.textContent = ""; }, 2000); };
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "ai-btn";
  btn.textContent = A.copy;
  btn.addEventListener("click", async () => say((await copyText(text)) ? A.copied : A.copyFailed));
  row.append(btn);
  const links = aiLinks(text, short);
  for (const l of links) {
    const a = document.createElement("a");
    a.href = l.href; a.target = "_blank"; a.rel = "noopener noreferrer";
    a.textContent = A.ask(l.name) + " ↗";
    if (l.copyFirst) a.addEventListener("click", async () => say((await copyText(text)) ? A.copiedPaste : A.copyFailed));
    row.append(a);
  }
  row.append(status);
  const note = document.createElement("p");
  note.className = "source ai-note";
  note.textContent = A.note + (links[0].copyFirst ? " " + A.noteCopyFirst : "");
  const det = document.createElement("details");
  det.className = "ai-see";
  const sum = document.createElement("summary");
  sum.textContent = A.see(text.length);
  const pre = document.createElement("pre");
  pre.textContent = text;
  det.append(sum, pre);
  box.append(row, note, det);
  return box;
}

// --- map -----------------------------------------------------------------------------
//
// Self-hosted base map: vector tiles in one PMTiles archive, published in pieces (see
// SplitSource), fonts and icons in basemap/assets. Hospitals are one GeoJSON layer.

/** Reads the base map archive's byte ranges from its pieces. The archive is cut into fixed-size
 *  pieces (basemap/usa.json lists them; see pipeline/basemap.py) because CDNs only cache files up
 *  to a size, so each read maps onto one piece, or two when it crosses a boundary, with HTTP
 *  range requests. Returns no ETag: each piece has its own, and pmtiles would read a different
 *  one as the archive changing. Piece names change with the archive, so caches can't mix builds.
 *  Falls back to the single basemap/usa.pmtiles of the earlier layout if usa.json has no pieces. */
class SplitSource {
  constructor(base) {
    this.base = base;
    this.key = base + "usa.pmtiles";
    this.manifest = fetch(base + "usa.json", { cache: "no-cache" })
      .then((r) => (r.ok ? r.json() : null))
      .catch(() => null);
  }
  getKey() { return this.key; }
  async getBytes(offset, length, signal) {
    const m = await this.manifest;
    if (!m?.parts) return (this.single ??= new pmtiles.FetchSource(this.key)).getBytes(offset, length, signal);
    const end = Math.min(offset + length, m.size);
    const out = new Uint8Array(Math.max(0, end - offset));
    const reads = [];
    for (let pos = offset; pos < end;) {
      const i = Math.floor(pos / m.chunk), start = pos - i * m.chunk;
      const n = Math.min(end - pos, m.chunk - start), at = pos - offset;
      reads.push(fetch(this.base + m.parts[i], { headers: { Range: `bytes=${start}-${start + n - 1}` }, signal })
        .then(async (r) => {
          if (!r.ok) throw new Error(`base map ${m.parts[i]}: HTTP ${r.status}`);
          const buf = new Uint8Array(await r.arrayBuffer());
          out.set(r.status === 206 ? buf : buf.subarray(start, start + n), at); // 200: the server ignored Range
        }));
      pos += n;
    }
    await Promise.all(reads);
    return { data: out.buffer };
  }
}

const BAND_COLORS = { low: "#1b9e77", mid: "#e6a117", high: "#d95f3b", none: "#9aa4b2" };
const DEFAULT_VIEW = { center: [-98.5, 39.8], zoom: 3.3 }; // whole US: fallback if there's no data yet

/** "lat,lon,zoom" from a shared link's #map= param, or null to fall back to the default view. */
function parseMapParam(v) {
  if (!v) return null;
  const [lat, lon, zoom] = v.split(",").map(Number);
  if ([lat, lon, zoom].some((n) => Number.isNaN(n))) return null;
  return { center: [lon, lat], zoom };
}
/** A fresh visit with no shared #map= link opens on the whole contiguous US when more than 5
 *  states are loaded. For smaller regional builds (≤5 states), it opens on Illinois if present,
 *  falling back to whatever's loaded, and to DEFAULT_VIEW if nothing's loaded yet. */
function defaultView(hospitals = state.hospitals) {
  if (!hospitals.length) return DEFAULT_VIEW;
  if (searchableStates(hospitals).length > 5) return DEFAULT_VIEW;
  const il = hospitals.filter((h) => h.state === "IL");
  const pool = il.length ? il : hospitals;
  const lons = pool.map((h) => h.lon), lats = pool.map((h) => h.lat);
  return { bounds: [[Math.min(...lons), Math.min(...lats)], [Math.max(...lons), Math.max(...lats)]] };
}
/** All 50 US states plus DC, for state labels in the dropdown, footer, and AI copy. */
const STATE_NAMES = {
  AK: "Alaska", AL: "Alabama", AR: "Arkansas", AZ: "Arizona", CA: "California",
  CO: "Colorado", CT: "Connecticut", DC: "District of Columbia", DE: "Delaware", FL: "Florida",
  GA: "Georgia", HI: "Hawaii", IA: "Iowa", ID: "Idaho", IL: "Illinois",
  IN: "Indiana", KS: "Kansas", KY: "Kentucky", LA: "Louisiana", MA: "Massachusetts",
  MD: "Maryland", ME: "Maine", MI: "Michigan", MN: "Minnesota", MO: "Missouri",
  MS: "Mississippi", MT: "Montana", NC: "North Carolina", ND: "North Dakota", NE: "Nebraska",
  NH: "New Hampshire", NJ: "New Jersey", NM: "New Mexico", NV: "Nevada", NY: "New York",
  OH: "Ohio", OK: "Oklahoma", OR: "Oregon", PA: "Pennsylvania", RI: "Rhode Island",
  SC: "South Carolina", SD: "South Dakota", TN: "Tennessee", TX: "Texas", UT: "Utah",
  VA: "Virginia", VT: "Vermont", WA: "Washington", WI: "Wisconsin", WV: "West Virginia",
  WY: "Wyoming",
};
/** Human-readable summary of the states present in the loaded hospitals: names up to 10 states,
 *  a compact count for 11–50, and "all 50 states and D.C." once all 51 are present. */
function stateNames(hospitals = state.hospitals, lang = state.lang) {
  const codes = searchableStates(hospitals);
  if (codes.length >= 51) return lang === "es" ? "los 50 estados y D.C." : "all 50 states and D.C.";
  if (codes.length > 10) return lang === "es" ? `${codes.length} estados` : `${codes.length} states`;
  const labels = codes.map((c) => STATE_NAMES[c] || c);
  if (labels.length <= 1) return labels.join("");
  const sep = lang === "es" ? " y " : " and ";
  return labels.slice(0, -1).join(", ") + sep + labels[labels.length - 1];
}
/** Fly the map to a ZIP the user typed, even before any service is picked — otherwise entering
 *  a ZIP with no results selected yet leaves the map wherever it happened to be. */
function flyToZip() {
  const origin = state.zip && state.zips?.[state.zip];
  if (origin && state.map) state.map.flyTo({ center: [origin[1], origin[0]], zoom: 10, duration: 600 });
}

function initMap(initialView) {
  const protocol = new pmtiles.Protocol();
  maplibregl.addProtocol("pmtiles", protocol.tile);
  const base = new URL("basemap/", location.href).href;
  const tiles = new SplitSource(base);
  protocol.add(new pmtiles.PMTiles(tiles));
  const dark = matchMedia("(prefers-color-scheme: dark)").matches;
  const view = initialView || DEFAULT_VIEW;
  state.map = new maplibregl.Map({
    container: "map",
    ...(view.bounds ? { bounds: view.bounds, fitBoundsOptions: { padding: 40, maxZoom: 9 } } : { center: view.center, zoom: view.zoom }),
    attributionControl: { compact: true },
    style: {
      version: 8,
      glyphs: base + "assets/fonts/{fontstack}/{range}.pbf",
      sprite: base + `assets/sprites/v4/${dark ? "dark" : "light"}`,
      sources: {
        protomaps: {
          type: "vector",
          url: `pmtiles://${tiles.getKey()}`,
          attribution: '<a href="https://protomaps.com">Protomaps</a> © <a href="https://openstreetmap.org/copyright">OpenStreetMap</a>',
        },
      },
      layers: basemaps.layers("protomaps", basemaps.namedFlavor(dark ? "dark" : "light"), { lang: "en" }),
    },
  });
  state.map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-left");
  // Panning/zooming near a service's results fetches any newly-visible ZIP3 shards, and keeps
  // the URL's map= param current so the address bar is always a shareable link to this view.
  let moveTimer;
  state.map.on("moveend", () => {
    clearTimeout(moveTimer);
    moveTimer = setTimeout(async () => { if (await loadNearbyShards()) render(); writeHash(); }, 300);
  });
  state.mapReady = new Promise((resolve) => state.map.on("load", resolve));
  state.mapReady.then(() => {
    state.map.addSource("hospitals", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
    state.map.addLayer({
      id: "hospitals", type: "circle", source: "hospitals",
      layout: { "circle-sort-key": ["get", "sort"] },
      paint: {
        "circle-color": ["get", "color"],
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 8, ["case", ["get", "priced"], 5, 3.5], 13, ["case", ["get", "priced"], 9, 6]],
        "circle-opacity": ["case", ["get", "partial"], 0.4, 1],
        "circle-stroke-color": ["case", ["get", "active"], "#1f5fbf", ["get", "partial"], ["get", "color"], ["get", "unit"], "#1b1b1b", "#ffffff"],
        "circle-stroke-width": ["case", ["get", "active"], 3, ["get", "partial"], 2.5, ["get", "unit"], 2.5, 1.5],
      },
    });
    const popup = new maplibregl.Popup({ closeButton: false, closeOnClick: false, offset: 10 });
    state.map.on("mousemove", "hospitals", (e) => {
      state.map.getCanvas().style.cursor = state.item ? "pointer" : "";
      const f = e.features[0];
      popup.setLngLat(f.geometry.coordinates).setText(f.properties.label).addTo(state.map);
    });
    state.map.on("mouseleave", "hospitals", () => { state.map.getCanvas().style.cursor = ""; popup.remove(); });
    state.map.on("click", "hospitals", (e) => { if (state.item) openCard(e.features[0].properties.ccn); });
    drawMarkers(state.lastRows || []);
  });
}

function drawMarkers(rowsIn) {
  state.lastRows = rowsIn;
  const src = state.map?.getSource?.("hospitals");
  if (!src) return;
  // No service picked yet: show every hospital as context. Once one is picked, the map shows
  // exactly the hospitals in the results list below it — nothing else, even if that's zero.
  const items = state.item ? rowsIn : state.hospitals.filter(matchesHospital).map((h) => ({ h, price: null, band: "none" }));
  src.setData({
    type: "FeatureCollection",
    features: items.map((r) => ({
      type: "Feature",
      geometry: { type: "Point", coordinates: [r.h.lon, r.h.lat] },
      properties: {
        ccn: r.h.ccn, color: BAND_COLORS[r.band], priced: r.price != null, sort: r.price != null ? 1 : 0, partial: r.kind === "partial",
        unit: !!r.h.isSite && r.h.kind !== "hospital",
        active: r.h.ccn === state.activeCcn,
        label: `${titleCase(r.h.name)}${r.price != null ? " · " + money(r.price) + (r.kind === "partial" ? "+" : "") : ""}`,
      },
    })),
  });
  const origin = state.zip && state.zips?.[state.zip];
  if (origin && state.item) {
    const pts = [origin, ...items.filter((r) => r.price != null).map((r) => [r.h.lat, r.h.lon])];
    const lats = pts.map((p) => p[0]), lons = pts.map((p) => p[1]);
    state.map.fitBounds([[Math.min(...lons), Math.min(...lats)], [Math.max(...lons), Math.max(...lats)]],
      { padding: 40, maxZoom: 13, duration: 0 });
  }
}
/** The open hospital card is a viewport-centered <dialog>, not scoped to the map pane, so it can
 *  sit right on top of a marker just centered under it. Find the largest strip of the map (above,
 *  below, left or right of the dialog) still visible, and aim there instead of dead-center. */
function offsetAwayFromCard() {
  const mapEl = $("map"), cardEl = $("card");
  if (!mapEl || !cardEl.open) return [0, 0];
  const m = mapEl.getBoundingClientRect(), c = cardEl.getBoundingClientRect();
  const ix0 = Math.max(m.left, c.left), ix1 = Math.min(m.right, c.right);
  const iy0 = Math.max(m.top, c.top), iy1 = Math.min(m.bottom, c.bottom);
  if (ix0 >= ix1 || iy0 >= iy1) return [0, 0]; // dialog doesn't overlap the map at all
  const bands = [
    [m.left, m.top, m.right, iy0],   // above the dialog
    [m.left, iy1, m.right, m.bottom], // below the dialog
    [m.left, m.top, ix0, m.bottom],   // left of the dialog
    [ix1, m.top, m.right, m.bottom],  // right of the dialog
  ].map(([x0, y0, x1, y1]) => ({ x0, y0, x1, y1, area: Math.max(0, x1 - x0) * Math.max(0, y1 - y0) }))
    .filter((b) => b.area > 0);
  if (!bands.length) return [0, 0];
  const best = bands.reduce((a, b) => (b.area > a.area ? b : a));
  const mapCx = (m.left + m.right) / 2, mapCy = (m.top + m.bottom) / 2;
  return [(best.x0 + best.x1) / 2 - mapCx, (best.y0 + best.y1) / 2 - mapCy];
}
function highlight(ccn) {
  state.activeCcn = ccn;
  drawMarkers(state.lastRows || []);
  const h = ccn && state.byCcn.get(ccn);
  if (h && state.map) {
    state.map.flyTo({
      center: [h.lon, h.lat], zoom: Math.max(state.map.getZoom(), 13), duration: 600,
      offset: offsetAwayFromCard(),
    });
  }
}

// --- wiring ----------------------------------------------------------------------------

/** Zoom the map to the hospitals matching the Hospital box. */
function fitToHospitalMatches() {
  if (!state.map || !state.hospQuery) return;
  const hs = state.hospitals.filter(matchesHospital);
  if (!hs.length) return;
  const lons = hs.map((h) => h.lon), lats = hs.map((h) => h.lat);
  state.map.fitBounds([[Math.min(...lons), Math.min(...lats)], [Math.max(...lons), Math.max(...lats)]],
    { padding: 60, maxZoom: 13, duration: 400 });
}

/** Everything the page is showing, as the URL hash keeps it (writeHash), so a reload or a shared link restores it. */
function hashParams() {
  const p = new URLSearchParams();
  if (state.item) {
    const it = state.item, code = it.kind === "code";
    const bills = code && Object.keys(codeBillingCounts(it)).length > 1, settings = code && Object.keys(codeSettingCounts(it)).length > 1;
    if (code && it.variant) p.set("v", it.variant);
    p.set(it.kind === "service" ? "s" : "c", bills ? `${it.id}:${settings ? it.setting : ""}:${it.billing}` : settings ? `${it.id}:${it.setting}` : it.id);
  }
  if (state.insurance !== "typical") p.set("ins", state.insurance);
  if (state.stateSel && !state.zip) p.set("state", state.stateSel);
  if (state.zip) p.set("zip", state.zip);
  if (state.zip && state.distance !== 25) p.set("dist", state.distance);
  if (state.hospQuery) p.set("h", state.hospQuery);
  if (state.sort !== "price") p.set("sort", state.sort);
  // A procedure picked (or text typed) but not searched yet is kept too, so a reload or a shared link keeps it.
  if (state.pending) p.set("pick", state.pending.kind === "service" ? `s:${state.pending.id}` : `c:${state.pending.type}:${state.pending.code}`);
  else if (!state.item && $("q").value.trim()) p.set("q", $("q").value.trim());
  if (state.openCcn) p.set("card", state.openCcn);
  if (!sameKinds(state.kinds, defaultKinds(state.item))) p.set("show", KINDS.filter((k) => state.kinds.has(k)).join(","));
  if (state.included.size) p.set("inc", [...state.included].join(","));
  if (!state.estimate) p.set("est", "0");
  if (state.map) {
    const c = state.map.getCenter();
    p.set("map", `${c.lat.toFixed(4)},${c.lng.toFixed(4)},${state.map.getZoom().toFixed(1)}`);
  }
  return p;
}
function writeHash() {
  history.replaceState(null, "", "#" + hashParams().toString());
}

function applyLang() {
  const S = STRINGS[state.lang];
  document.documentElement.lang = state.lang;
  document.title = S.docTitle || S.title;
  document.querySelectorAll("[data-i18n]").forEach((e) => {
    const v = S[e.dataset.i18n];
    if (typeof v === "string") e.textContent = v;
  });
  document.querySelectorAll("[data-i18n-placeholder]").forEach((e) => { e.placeholder = S[e.dataset.i18nPlaceholder]; });
  document.querySelectorAll(".lang button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.lang === state.lang)));
  updateKindChips();
  updatePickNote();
  buildStateOptions();
  const covered = stateNames();
  const allCovered = searchableStates().length >= 51;
  $("area-name").textContent = S.coverageBadge(covered);
  const covNote = document.querySelector(".coverage-note");
  if (covNote) covNote.textContent = S.coverageNote(covered, allCovered);
  const ex = $("examples");
  ex.innerHTML = "";
  for (const label of S.examples) {
    const b = document.createElement("button");
    b.type = "button"; b.textContent = label;
    b.addEventListener("click", async () => { const [first] = await suggest(label); if (first) choose(first); });
    ex.appendChild(b);
  }
  if (state.meta) {
    const files = new Set(state.hospitals.flatMap((h) => h.price_files || [])).size;
    const extra = state.hospitals.filter((h) => h.isSite).length;
    $("data-meta").textContent = S.dataMeta(files, stateNames(), date(state.meta.data_dates.oldest), date(state.meta.data_dates.newest))
      + (extra ? S.dataMetaSites(extra) : "");
  }
  if (state.item) renderAddOns();
  if (state.item) { $("q").value = state.item.kind === "service" ? name(state.item.name) : $("q").value; buildInsuranceOptions(); }
  render();
}

function bindUI() {
  const q = $("q");
  let timer, hashTimer;
  q.addEventListener("input", () => {
    if (state.pending && q.value !== state.pending.label) { state.pending = null; updatePickNote(); }
    clearTimeout(hashTimer);
    hashTimer = setTimeout(writeHash, 400);
    clearTimeout(timer);
    timer = setTimeout(async () => showSuggestions(await suggest(q.value), q.value), 120);
  });
  q.addEventListener("keydown", async (e) => {
    const ul = $("suggestions");
    if (e.key === "ArrowDown") { e.preventDefault(); moveActive(1); }
    else if (e.key === "ArrowUp") { e.preventDefault(); moveActive(-1); }
    else if (e.key === "Escape") showSuggestions([]);
    else if (e.key === "Enter") {
      e.preventDefault();
      // Enter on a highlighted suggestion picks it (like clicking it); otherwise it is the Search button.
      if (!ul.hidden && ul._active >= 0 && ul._items?.[ul._active]) choose(ul._items[ul._active]);
      else submitSearch();
    }
  });
  q.addEventListener("blur", () => setTimeout(() => showSuggestions([]), 150));
  $("search-form").addEventListener("submit", (e) => { e.preventDefault(); submitSearch(); });
  $("insurance").addEventListener("change", (e) => { state.insurance = e.target.value; render(); writeHash(); });
  $("zip").addEventListener("input", async (e) => {
    const v = e.target.value.replace(/\D/g, "").slice(0, 5);
    e.target.value = v;
    if (v.length === 5 || v.length === 0) {
      state.zip = v;
      if (v) await ensureZips();
      if (v) state.stateSel = stateForZip(v);
      $("region").value = state.stateSel;
      updateRegionNote();
      flyToZip();
      await loadNearbyShards();
      render(); writeHash();
    }
  });
  $("distance").addEventListener("change", async (e) => {
    state.distance = Number(e.target.value) || 0;
    await loadNearbyShards();
    render(); writeHash();
  });
  $("region").addEventListener("change", async (e) => {
    state.stateSel = e.target.value;
    // A ZIP in another state no longer applies.
    if (state.zip && stateForZip(state.zip) !== state.stateSel) { state.zip = ""; $("zip").value = ""; }
    updateRegionNote();
    flyToState();
    await loadNearbyShards();
    render(); writeHash();
  });
  $("sort").addEventListener("change", (e) => { state.sort = e.target.value; render(); writeHash(); });
  $("estimate").addEventListener("change", (e) => { state.estimate = e.target.checked; render(); writeHash(); });
  $("kind-about").addEventListener("click", () => { setKindMenu(false); openFaq("sites"); });
  $("kind-btn").addEventListener("click", () => setKindMenu($("kind-pop").hidden));
  // The list is temporary: it closes when you click elsewhere or press Escape.
  document.addEventListener("click", (e) => { if (!$("kind-pop").hidden && !$("kind-menu").contains(e.target)) setKindMenu(false); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("kind-pop").hidden) { setKindMenu(false); $("kind-btn").focus(); } });

  let hospTimer;
  $("hospital").addEventListener("input", (e) => {
    clearTimeout(hospTimer);
    hospTimer = setTimeout(async () => {
      state.hospQuery = e.target.value.trim();
      await loadNearbyShards();
      render(); writeHash();
      fitToHospitalMatches();
    }, 200);
  });
  document.querySelectorAll(".lang button").forEach((b) => b.addEventListener("click", () => {
    state.lang = b.dataset.lang; localSet("lang", state.lang); applyLang();
  }));
  $("card-close").addEventListener("click", closeCard);
  $("card").addEventListener("close", () => { if (state.openCcn) { state.openCcn = null; writeHash(); } highlight(null); });
  $("card").addEventListener("click", (e) => { if (e.target === $("card")) closeCard(); });
  $("faq-link").addEventListener("click", openFaq);
  $("faq-close").addEventListener("click", () => $("faq").close());
  $("faq").addEventListener("click", (e) => { if (e.target === $("faq")) $("faq").close(); });
  $("qa-link")?.addEventListener("click", openQa);
  $("qa-close")?.addEventListener("click", () => $("qa-dialog").close());
  $("qa-dialog")?.addEventListener("click", (e) => { if (e.target === $("qa-dialog")) $("qa-dialog").close(); });
}

if (typeof document !== "undefined") {
  init().catch((err) => {
    console.error(err);
    $("summary").textContent = "Could not load data. " + err.message;
  });
} else if (typeof module !== "undefined") {
  // Under Node, for tests/ai_copy.test.mjs: pure helpers that use no page.
  module.exports = {
    STRINGS, AI_CHATS, AI_URL_MAX, AI_TEXT_MAX, aiMoney, aiTable, aiText, aiLinks,
    STATE_NAMES, DEFAULT_VIEW, defaultView, searchableStates, stateNames, zipToState, stateForZip, isOutOfCoverage,
    hospitalQaFlags,
  };
}
