// Medical Cost Map — static front end. Reads the nationwide JSON the pipeline publishes to
// data/. Service and code price data is sharded by 3-digit ZIP prefix (see zip3.json / the
// shard-loading helpers below the map section), so only hospitals near what's on screen or
// near an entered ZIP are ever fetched.
"use strict";

const DATA = "data/";

const STRINGS = {
  en: {
    title: "Medical Cost Map",
    searchLabel: "What do you need?",
    searchPlaceholder: "Try “having a baby” or “mammogram”",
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
    rangeAcross: (lo, hi, n) => `Insurers pay ${lo}–${hi} here (${n} rates)`,
    listPrice: "Hospital list price (rarely paid)",
    cashPrice: "Cash price (no insurance)",
    medicarePaid: (y) => `Medicare paid this hospital, on average (${y})`,
    medicareNational: (y) => `Medicare average, all U.S. hospitals (${y})`,
    perDiem: (n) => `${n} insurer rate${n === 1 ? " is" : "s are"} per day and not shown in the range.`,
    notPublished: "Not published",
    allInsurers: "Rates by insurer",
    nonContracted: "If your plan has no contract here",
    hospitalCalls: "The hospital calls it",
    roles: { facility: "Hospital (facility) charge", professional: "Doctor's fee" },
    rolesShort: { facility: "Hospital fee", professional: "Doctor's fee" },
    totalSmall: "hospital + doctor",
    onlyFee: { facility: "hospital fee only", professional: "doctor's fee only" },
    missingFee: { facility: "Hospital fee: not published in this hospital's file", professional: "Doctor's fee: not in this hospital's file (doctors often bill separately)" },
    hospitalLabel: "Hospital",
    outsideRadius: (n, q, mi) => `${n} more hospital${n === 1 ? "" : "s"} matching “${q}” ${n === 1 ? "is" : "are"} farther than ${mi} miles from this ZIP.`,
    showFarther: "Show with no distance limit",
    hospitalPlaceholder: "Filter by hospital name or city",
    noHospitalMatch: (q) => `No hospital matching “${q}” in this view.`,
    groupNone: "Doesn't publish a price for this service",
    partialTotal: "partial total",
    howTotal: "How this total is built",
    estimatedNote: (n, t) => `${n === t ? "All" : `${n} of ${t}`} of this hospital's insurer rates here are the median amount the insurer actually paid over the past year. The hospital's file lists these as a percentage of charges rather than a fixed dollar price.`,
    noDollarRate: "This hospital doesn't publish a dollar rate for this selection. Its cash and list prices are below.",
    groupPartial: "Only part of the total is published",
    groupUnpriced: "No price published for this selection (cash or list price shown when available)",
    cashShort: "cash price", listShort: "list price",
    fullTotals: (n) => `${n} publish both the hospital and doctor fees`,
    settings: { inpatient: "hospital stay", outpatient: "outpatient", both: "" },
    notIncluded: "May be billed separately",
    notYourBill: "This is not what you'll pay. With insurance, your share depends on your plan's deductible, copay and coinsurance. Without insurance, ask the hospital about its financial assistance program, you may qualify for a discount or free care.",
    source: (d) => `From the hospital's price file, published ${d}.`,
    sourceLink: "Price file",
    dataMeta: (n, states, a, b) => `Data from ${n} hospital price files (${states}) published ${a} to ${b}. Medicare data: CMS.`,
    coverageBadge: "Illinois & Ohio data",
    coverageNote: "We currently have hospital price data for Illinois and Ohio only. More states are on the way — search or scroll the map to explore either one.",
    outOfCoverage: "This ZIP is outside Illinois and Ohio, the only states we have data for right now.",
    examples: ["Having a baby", "Mammogram", "Brain MRI", "Colonoscopy", "Knee replacement", "Emergency room visit"],
    codeResult: "code",
    qualityOverall: "CMS overall rating",
    qualityExperience: "Patient experience rating",
    qualitySafety: "Safety vs. national rate",
    qualityHipKnee: "Hip/knee complications vs. national rate",
    stars: (n) => `${n} of 5 stars`,
    compare: { better: "Better", same: "No different", worse: "Worse" },
    qualitySource: "Quality data: CMS Care Compare.",
    sortLabel: "Sort by", sortPrice: "Price", sortRating: "CMS rating", sortExperience: "Customer rating",
    bestValue: "Best overall",
    bestValueHint: "Best rating among hospitals priced at or below the middle of the range, with no below-average safety flags.",
    listCms: "CMS", listExperience: "Patients",
    noMatches: (q) => `No results for “${q}”.`,
    noCodeSignal: (c) => `No hospital in our data publishes a price for code ${c}.`,
    categoryLabel: "Type of service (CMS classification)",
    autoLabelNote: "This plain-language title was written by us automatically and may be imperfect. The billing code is exact.",
    whatsCovered: "See what's covered",
    faqTitle: "What's covered",
    faqIntro: "We only have prices for care most hospitals bill about the same way, using files they're required by law to publish. If it's not on this list, we don't have it yet.",
    explainThis: "(explain this)",
    explain: {
      typical: "The middle negotiated rate this hospital reported for commercial plans (employer or individual coverage) on this code. If it has none on file, this falls back to the middle of every negotiated rate we found, any insurer. To estimate what you'd owe: check your insurance card or plan documents for your coinsurance percentage. Before your deductible is met, insurance rules require you to be billed close to this negotiated rate in full, not the list price. Once your deductible is met, you'd typically owe this rate times your coinsurance percentage instead (20% coinsurance ≈ this rate × 0.2). If your plan doesn't show a coinsurance percentage, assume the full amount until your deductible is met. If your insurer decides this service isn't a covered benefit, this rate doesn't apply at all — you'd typically be billed a separate, often much higher rate that usually doesn't count toward your deductible or out-of-pocket maximum either.",
      cash: "The hospital's published self-pay price — what it charges someone with no insurance. Some hospitals offer a bigger discount or a payment plan if you ask, which won't show up here.",
      list: "The hospital's full chargemaster price before any discount. Almost nobody pays this: insurers negotiate it down, and even cash-pay patients are usually offered a lower rate on request.",
      medicare: "What Medicare actually paid this hospital on average for this diagnosis, from CMS claims data. A public benchmark for comparison, not a rate you'd be charged.",
      range: "The middle 50% of every negotiated rate this hospital reported for this code, across every insurer and plan. The same code is often priced very differently plan to plan.",
      insurers: "If your insurer and plan are listed below, that's the specific negotiated rate reported for you — more precise than the typical rate above. A plan not listed here isn't free — it just isn't priced in this hospital's file, or we couldn't match its payer name to an insurer. To estimate what you'd owe: check your insurance card or plan documents for your coinsurance percentage. Before your deductible is met, insurance rules require you to be billed close to the negotiated rate in full, not the list price. Once your deductible is met, you'd typically owe that rate times your coinsurance percentage instead (20% coinsurance ≈ rate × 0.2). If your plan doesn't show a coinsurance percentage, assume the full amount until your deductible is met. If your insurer decides this service isn't a covered benefit, the negotiated rate doesn't apply at all — you'd typically be billed a separate, often much higher rate that usually doesn't count toward your deductible or out-of-pocket maximum either.",
      combined: "Some care is billed in more than one piece, such as a hospital fee and a separate doctor's fee. Each hospital publishes those pieces in its own price file. We add together the pieces a hospital publishes, using whatever the Insurance selector is set to (the typical insurer rate, the cash price, or your plan's rate), so the total follows your selection. Some hospitals' files leave out one piece, often the doctor's fee because doctors bill separately. Those are shown as \"hospital fee only\" or \"doctor's fee only\", listed after the complete totals and left uncolored, so they never look cheaper than a hospital that includes both. Extras like anesthesia or newborn care may be billed on top. A total is not your bill: your deductible, copay and coinsurance still apply.",
      nonContracted: "What this hospital lists for these insurers' members when it has no contract with the plan, usually the full list price. This is not a negotiated rate, so it isn't counted in the typical rate or the range. It may apply if your plan is out of network, for example an out-of-state plan the hospital has no local agreement with, though your plan's own out-of-network rules still decide what you owe. Check your explanation of benefits.",
      cmsRating: "CMS's official Overall Hospital Quality Star Rating (1–5 stars), from its Care Compare \"Hospital General Information\" data. It rolls up dozens of measures — mortality, safety, readmissions, patient experience, and timely, effective care — into one score. Not every hospital gets a rating; some don't report enough measures to be scored.",
      experienceRating: "CMS's HCAHPS Patient Survey Star Rating (1–5 stars), from a standardized survey of discharged patients. It summarizes how patients rated things like communication with doctors and nurses, staff responsiveness, pain management, and cleanliness and quietness — not clinical outcomes.",
    },
  },
  es: {
    title: "Mapa de Costos Médicos",
    searchLabel: "¿Qué necesita?",
    searchPlaceholder: "Pruebe “tener un bebé” o “mamografía”",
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
    rangeAcross: (lo, hi, n) => `Las aseguradoras pagan de ${lo} a ${hi} aquí (${n} tarifas)`,
    listPrice: "Precio de lista del hospital (casi nunca se paga)",
    cashPrice: "Precio en efectivo (sin seguro)",
    medicarePaid: (y) => `Medicare pagó a este hospital, en promedio (${y})`,
    medicareNational: (y) => `Promedio de Medicare, todos los hospitales de EE. UU. (${y})`,
    perDiem: (n) => `${n} tarifa${n === 1 ? " es" : "s son"} por día y no se incluye${n === 1 ? "" : "n"} en el rango.`,
    notPublished: "No publicado",
    allInsurers: "Tarifas por aseguradora",
    nonContracted: "Si su plan no tiene contrato aquí",
    hospitalCalls: "El hospital lo llama",
    roles: { facility: "Cargo del hospital", professional: "Honorarios del médico" },
    rolesShort: { facility: "Tarifa del hospital", professional: "Honorarios del médico" },
    totalSmall: "hospital + médico",
    onlyFee: { facility: "solo tarifa del hospital", professional: "solo honorarios del médico" },
    missingFee: { facility: "Tarifa del hospital: no aparece en el archivo de este hospital", professional: "Honorarios del médico: no aparecen en el archivo de este hospital (los médicos suelen cobrar aparte)" },
    hospitalLabel: "Hospital",
    outsideRadius: (n, q, mi) => `${n} hospital${n === 1 ? "" : "es"} más que coincide${n === 1 ? "" : "n"} con “${q}” ${n === 1 ? "está" : "están"} a más de ${mi} millas de este código postal.`,
    showFarther: "Mostrar sin límite de distancia",
    hospitalPlaceholder: "Filtrar por nombre de hospital o ciudad",
    noHospitalMatch: (q) => `Ningún hospital coincide con “${q}” en esta vista.`,
    groupNone: "No publica un precio para este servicio",
    partialTotal: "total parcial",
    howTotal: "Cómo se calcula este total",
    estimatedNote: (n, t) => `${n === t ? "Todas" : `${n} de ${t}`} las tarifas de seguros de este hospital aquí son la mediana de lo que la aseguradora realmente pagó en el último año. El archivo del hospital las indica como un porcentaje de los cargos, no como un precio fijo en dólares.`,
    noDollarRate: "Este hospital no publica una tarifa en dólares para esta selección. Abajo se muestran sus precios en efectivo y de lista.",
    groupPartial: "Solo se publica una parte del total",
    groupUnpriced: "Sin precio publicado para esta selección (se muestra el precio en efectivo o de lista si existe)",
    cashShort: "precio en efectivo", listShort: "precio de lista",
    fullTotals: (n) => `${n} publican la tarifa del hospital y los honorarios del médico`,
    settings: { inpatient: "hospitalización", outpatient: "ambulatorio", both: "" },
    notIncluded: "Se puede cobrar aparte",
    notYourBill: "Esto no es lo que usted pagará. Con seguro, su parte depende del deducible, copago y coseguro de su plan. Sin seguro, pregunte al hospital por su programa de asistencia financiera; podría calificar para un descuento o atención gratuita.",
    source: (d) => `Del archivo de precios del hospital, publicado el ${d}.`,
    sourceLink: "Archivo de precios",
    dataMeta: (n, states, a, b) => `Datos de ${n} archivos de precios de hospitales (${states}) publicados entre ${a} y ${b}. Datos de Medicare: CMS.`,
    coverageBadge: "Datos de Illinois y Ohio",
    coverageNote: "Por ahora solo tenemos datos de precios de hospitales de Illinois y Ohio. Más estados vienen en camino — busque o desplace el mapa para explorar cualquiera de los dos.",
    outOfCoverage: "Este código postal está fuera de Illinois y Ohio, los únicos estados con datos por ahora.",
    examples: ["Tener un bebé", "Mamografía", "Resonancia del cerebro", "Colonoscopia", "Reemplazo de rodilla", "Sala de emergencias"],
    codeResult: "código",
    qualityOverall: "Calificación general de CMS",
    qualityExperience: "Calificación de experiencia del paciente",
    qualitySafety: "Seguridad frente al promedio nacional",
    qualityHipKnee: "Complicaciones de cadera/rodilla frente al promedio nacional",
    stars: (n) => `${n} de 5 estrellas`,
    compare: { better: "Mejor", same: "Sin diferencia", worse: "Peor" },
    qualitySource: "Datos de calidad: CMS Care Compare.",
    sortLabel: "Ordenar por", sortPrice: "Precio", sortRating: "Calificación de CMS", sortExperience: "Calificación de pacientes",
    bestValue: "Mejor en general",
    bestValueHint: "Mejor calificación entre hospitales con precio en la mitad más baja del rango, sin alertas de seguridad por debajo del promedio.",
    listCms: "CMS", listExperience: "Pacientes",
    noMatches: (q) => `Sin resultados para “${q}”.`,
    noCodeSignal: (c) => `Ningún hospital de nuestros datos publica un precio para el código ${c}.`,
    categoryLabel: "Tipo de servicio (clasificación de CMS)",
    autoLabelNote: "Este título en lenguaje sencillo lo escribimos automáticamente y puede no ser exacto. El código de facturación sí es exacto.",
    whatsCovered: "Ver qué incluye",
    faqTitle: "Qué incluye",
    faqIntro: "Solo tenemos precios para atención que la mayoría de los hospitales factura de forma similar, usando archivos que deben publicar por ley. Si no aparece en esta lista, todavía no lo tenemos.",
    explainThis: "(explicar esto)",
    explain: {
      typical: "La tarifa negociada media que este hospital reportó para planes comerciales (seguro del empleador o individual) en este código. Si no tiene ninguna registrada, se usa la media de todas las tarifas negociadas que encontramos, de cualquier aseguradora. Para estimar lo que pagaría: revise su tarjeta de seguro o los documentos de su plan para conocer su porcentaje de coseguro. Antes de alcanzar su deducible, las reglas del seguro exigen que se le facture casi esta tarifa negociada completa, no el precio de lista. Una vez alcanzado su deducible, normalmente pagaría esta tarifa multiplicada por su porcentaje de coseguro (un coseguro del 20% ≈ esta tarifa × 0.2). Si su plan no muestra un porcentaje de coseguro, asuma el monto completo hasta alcanzar su deducible. Si su aseguradora decide que este servicio no está cubierto, esta tarifa no aplica en absoluto — normalmente le facturarían una tarifa aparte, a menudo mucho más alta, que tampoco suele contar para su deducible ni para su máximo de gastos de bolsillo.",
      cash: "El precio de autopago que el hospital publica — lo que cobra a alguien sin seguro. Algunos hospitales ofrecen un descuento mayor o un plan de pago si lo solicita, y eso no aparece aquí.",
      list: "El precio de lista completo del hospital antes de cualquier descuento. Casi nadie paga esto: las aseguradoras lo negocian a la baja, y hasta a los pacientes que pagan en efectivo se les suele ofrecer una tarifa menor si la piden.",
      medicare: "Lo que Medicare realmente le pagó a este hospital en promedio por este diagnóstico, según datos de reclamos de CMS. Un punto de referencia público para comparar, no una tarifa que le cobrarían a usted.",
      range: "El 50% central de todas las tarifas negociadas que este hospital reportó para este código, entre todas las aseguradoras y planes. El mismo código suele tener precios muy distintos según el plan.",
      insurers: "Si su aseguradora y plan aparecen abajo, esa es la tarifa negociada específica reportada para usted — más precisa que la tarifa típica de arriba. Un plan que no aparece aquí no es gratis — simplemente no tiene precio en el archivo de este hospital, o no pudimos identificar su aseguradora. Para estimar lo que pagaría: revise su tarjeta de seguro o los documentos de su plan para conocer su porcentaje de coseguro. Antes de alcanzar su deducible, las reglas del seguro exigen que se le facture casi la tarifa negociada completa, no el precio de lista. Una vez alcanzado su deducible, normalmente pagaría esa tarifa multiplicada por su porcentaje de coseguro (un coseguro del 20% ≈ tarifa × 0.2). Si su plan no muestra un porcentaje de coseguro, asuma el monto completo hasta alcanzar su deducible. Si su aseguradora decide que este servicio no está cubierto, la tarifa negociada no aplica en absoluto — normalmente le facturarían una tarifa aparte, a menudo mucho más alta, que tampoco suele contar para su deducible ni para su máximo de gastos de bolsillo.",
      combined: "Parte de la atención se factura en más de una pieza, como la tarifa del hospital y los honorarios del médico por separado. Cada hospital publica esas piezas en su propio archivo de precios. Sumamos las piezas que publica el hospital, según lo que elija en el selector de seguro (la tarifa típica de seguro, el precio en efectivo o la tarifa de su plan), así que el total sigue su selección. Algunos archivos omiten una pieza, a menudo los honorarios del médico porque los médicos cobran aparte. Esos casos se muestran como \"solo tarifa del hospital\" o \"solo honorarios del médico\", después de los totales completos y sin color, para que nunca parezcan más baratos que un hospital que incluye ambas piezas. Pueden cobrarse aparte extras como la anestesia o el cuidado del recién nacido. Un total no es su factura: su deducible, copago y coseguro siguen aplicando.",
      nonContracted: "Lo que este hospital anota para los miembros de estas aseguradoras cuando no tiene contrato con el plan, normalmente el precio de lista completo. No es una tarifa negociada, por eso no cuenta en la tarifa típica ni en el rango. Puede aplicar si su plan está fuera de la red, por ejemplo un plan de otro estado con el que el hospital no tiene acuerdo local, aunque las reglas de su plan para atención fuera de la red determinan lo que debe. Revise su explicación de beneficios.",
      cmsRating: "La calificación oficial de CMS en estrellas para la calidad general del hospital (1 a 5 estrellas), de los datos \"Hospital General Information\" de Care Compare. Combina docenas de medidas — mortalidad, seguridad, reingresos, experiencia del paciente y atención oportuna y eficaz — en una sola puntuación. No todos los hospitales reciben una calificación; algunos no reportan suficientes medidas para ser calificados.",
      experienceRating: "La calificación en estrellas de la encuesta HCAHPS de CMS (1 a 5 estrellas), de una encuesta estandarizada a pacientes dados de alta. Resume cómo calificaron los pacientes aspectos como la comunicación con médicos y enfermeras, la capacidad de respuesta del personal, el manejo del dolor y la limpieza y tranquilidad — no resultados clínicos.",
    },
  },
};

const state = {
  lang: localGet("lang") || ((navigator.language || "en").startsWith("es") ? "es" : "en"),
  services: [], codes: null, hospitals: [], byCcn: new Map(), zips: null, meta: null,
  item: null,          // the selected service or code, in service shape
  insurance: "typical",
  zip: "", distance: 25, sort: "price", hospQuery: "",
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
async function getJSON(path) {
  const r = await fetch(DATA + path);
  if (!r.ok) throw new Error(`${path}: ${r.status}`);
  return r.json();
}
/** Like getJSON, but a missing shard (no hospitals in that ZIP3 for this item) is not an error. */
async function getJSONOptional(path) {
  const r = await fetch(DATA + path);
  if (r.status === 404) return null;
  if (!r.ok) throw new Error(`${path}: ${r.status}`);
  return r.json();
}

// --- prices --------------------------------------------------------------------------

/** The headline number for one hospital's price record under the current insurance filter. */
function priceFor(rec) {
  if (!rec) return null;
  const ins = state.insurance;
  if (ins === "typical") return rec.products?.commercial ?? rec.neg_median ?? null;
  if (ins === "cash") return rec.cash ?? null;
  if (ins.startsWith("product:")) return rec.products?.[ins.slice(8)] ?? null;
  return rec.insurers?.[ins] ?? null;
}
/** Every bill a hospital publishes for the selected item (hospital fee, doctor's fee, ...), each
 *  with its price under the current insurance filter. People pay the sum, so rows() adds the
 *  bills up, and flags a hospital whose file is missing one of them. */
function partsFor(item, ccn) {
  return item.components.map((comp) => {
    const rec = comp.byCcn.get(ccn) || null;
    return { comp, rec, price: rec ? priceFor(rec) : null };
  });
}
/** Every word typed in the Hospital box must appear in the hospital's name or city. */
function matchesHospital(h) {
  if (!state.hospQuery) return true;
  const hay = fold(`${h.name} ${h.city}`);
  return fold(state.hospQuery).split(/\s+/).filter(Boolean).every((w) => hay.includes(w));
}
/** Hospitals matching the Hospital box that the ZIP + distance filter is hiding. */
function outsideRadiusMatches() {
  const origin = state.zip && state.zips?.[state.zip];
  if (!state.hospQuery || !origin || !state.distance) return [];
  return state.hospitals.filter((h) => matchesHospital(h) && haversineMiles(origin, [h.lat, h.lon]) > state.distance);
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
  const [index, hospitals, meta, zip3] = await Promise.all([
    getJSON("index.json"), getJSON("hospitals.json"), getJSON("meta.json"), getJSON("zip3.json"),
  ]);
  state.services = index.services.filter((s) => s.reviewed);
  state.hospitals = hospitals.filter((h) => h.lat != null);
  state.byCcn = new Map(state.hospitals.map((h) => [h.ccn, h]));
  state.meta = meta;
  state.zip3 = Object.entries(zip3).map(([id, [lat, lon]]) => ({ id, lat, lon }));
  bindUI();
  const params = new URLSearchParams(location.hash.slice(1));
  const hasMapParam = !!parseMapParam(params.get("map"));
  initMap(parseMapParam(params.get("map")) || defaultView());
  applyLang();
  buildInsuranceOptions();
  if (params.get("ins")) state.insurance = params.get("ins");
  if (params.get("h")) { state.hospQuery = params.get("h"); $("hospital").value = state.hospQuery; }
  if (params.get("dist") !== null) { state.distance = Number(params.get("dist")) || 0; $("distance").value = state.distance || ""; }
  if (params.get("zip")) {
    state.zip = params.get("zip"); $("zip").value = state.zip;
    await ensureZips();
    if (!hasMapParam) flyToZip();  // an explicit #map= shared link always wins
  }
  if (params.get("s")) await selectService(params.get("s"));
  else if (params.get("c")) { const [type, code] = params.get("c").split(":"); await selectCode(type, code); }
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

// --- ZIP3 shards -----------------------------------------------------------------------
//
// Service and code price data is split into one file per 3-digit ZIP prefix (~55k files
// total instead of a handful of huge nationwide ones), so a browser only ever fetches the
// hospitals actually near what it's searching. state.item._shardPrefix + ._loaded track
// which shards the current selection already has; loadNearbyShards() tops it up whenever
// the search center (a ZIP, or the map's current view) changes.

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
async function loadZip3(item, zip3s) {
  const todo = zip3s.filter((z) => !item._loaded.has(z));
  if (!todo.length) return false;
  todo.forEach((z) => item._loaded.add(z));
  const docs = (await Promise.all(todo.map((z) => getJSONOptional(`${item._shardPrefix}/${z}.json`)))).filter(Boolean);
  if (!docs.length) return false;
  // Service shards are {components: [{hospitals}]}; code shards have one bill: {hospitals}.
  for (const doc of docs) (doc.components || [{ hospitals: doc.hospitals }]).forEach((c, i) => item.components[i].hospitals.push(...c.hospitals));
  prepare(item);
  return true;
}
/** ZIP3s of the hospitals matching the Hospital box, so one far from the map's current view still
 *  has its prices loaded (otherwise it would wrongly look like it publishes nothing). */
function hospitalZip3s() {
  if (!state.hospQuery) return [];
  return [...new Set(state.hospitals.filter(matchesHospital).map((h) => h.zip.slice(0, 3)))].slice(0, 40);
}
async function loadNearbyShards() {
  const item = state.item;
  const center = searchCenter();
  if (!item || !center) return false;
  return loadZip3(item, [...new Set([...zip3sToLoad(center), ...hospitalZip3s()])]);
}

async function selectService(id) {
  const meta = await getJSON(`service/${id}/meta.json`);
  const item = prepare({
    kind: "service", ...meta,
    components: meta.components.map((c) => ({ ...c, hospitals: [] })),
  });
  item._shardPrefix = `service/${id}`;
  item._loaded = new Set();
  state.item = item;
  await loadNearbyShards();
  $("q").value = name(meta.name);
  afterSelect();
}
async function selectCode(type, code) {
  const meta = await getJSON(`code/${type}/${code}/meta.json`);
  const label = meta.description || `${type} ${code}`;
  const item = prepare({
    kind: "code", id: `${type}:${code}`, name: { en: label, es: label }, medicareNational: meta.medicare_national,
    autoLabel: meta.description_source === "auto",
    category: meta.category || null,
    components: [{ role: null, setting: null, codes: [{ type, code, label: meta.description }], hospitals: [] }],
  });
  item._shardPrefix = `code/${type}/${code}`;
  item._loaded = new Set();
  state.item = item;
  await loadNearbyShards();
  $("q").value = `${label} (${type} ${code})`;
  afterSelect();
}
function afterSelect() {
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
    if (score) out.push({ kind: "service", id: s.id, label: name(s.name), hint: t("hospitalsCount")(s.hospitals), score });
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
      if (!prior) out.push({ kind: "service", id: s.id, label: name(s.name), hint, score });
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
    li.lastChild.textContent = it.hint;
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
function choose(it) {
  showSuggestions([]);
  if (it.kind === "service") selectService(it.id);
  else selectCode(it.type, it.code);
}

function buildFaqList() {
  const ul = $("faq-list");
  ul.innerHTML = "";
  const items = [...state.services].sort((a, b) => name(a.name).localeCompare(name(b.name), state.lang));
  for (const s of items) {
    const li = document.createElement("li");
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "faq-item";
    btn.textContent = name(s.name);
    // Only changes what's searched (the "s" param); zip, map view and insurance stay as they are.
    btn.addEventListener("click", () => { $("faq").close(); selectService(s.id); });
    li.appendChild(btn);
    ul.appendChild(li);
  }
}
function openFaq() {
  showSuggestions([]);
  buildFaqList();
  $("faq").showModal();
}

// --- insurance filter ------------------------------------------------------------------

function buildInsuranceOptions() {
  const sel = $("insurance"), S = STRINGS[state.lang];
  const keys = new Set(), products = new Set();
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
  const out = [];
  for (const h of state.hospitals) {
    const dist = origin ? haversineMiles(origin, [h.lat, h.lon]) : null;
    if (dist != null && state.distance && dist > state.distance) continue;
    const parts = state.item ? partsFor(state.item, h.ccn) : [];
    const priced = parts.filter((p) => p.price != null);
    const price = priced.length ? priced.reduce((sum, p) => sum + p.price, 0) : null;
    // total: every bill priced. partial: some. unpriced: it publishes the service but no price
    // under this filter (e.g. insurer rates only as a percent of charges). none: publishes nothing.
    const kind = !parts.length ? "none"
      : priced.length === parts.length ? "total"
      : priced.length ? "partial"
      : parts.some((p) => p.rec) ? "unpriced" : "none";
    out.push({ h, parts, price, kind, dist });
  }
  return out;
}

function render() {
  const S = STRINGS[state.lang];
  const list = $("results"), summary = $("summary");
  $("intro").hidden = !!state.item;
  $("legend").hidden = !state.item;
  list.innerHTML = "";
  summary.innerHTML = "";
  if (!state.item) { drawMarkers([]); return; }

  // Prices, colours and the summary are judged against every hospital in range; the Hospital box
  // only narrows which of them the list and map show.
  const universe = rows();
  const all = universe.filter((r) => matchesHospital(r.h));
  const totals = universe.filter((r) => r.kind === "total").sort((a, b) => a.price - b.price);
  const partials = universe.filter((r) => r.kind === "partial").sort((a, b) => a.price - b.price);
  const unpriced = universe.filter((r) => r.kind === "unpriced");
  const inView = (rs) => rs.filter((r) => matchesHospital(r.h));
  // Rank and colour on complete totals (hospital + doctor) whenever any hospital has them, so a
  // hospital whose file omits the doctor's fee never looks cheap next to one that includes it.
  const basisKind = totals.length ? "total" : "partial";
  const priced = basisKind === "total" ? totals : partials;
  const sorted = priced.map((r) => r.price);
  const lo = quantile(sorted, 0.25), hi = quantile(sorted, 0.75), med = quantile(sorted, 0.5);
  const cut1 = quantile(sorted, 1 / 3), cut2 = quantile(sorted, 2 / 3);
  for (const r of universe) r.band = r.kind !== basisKind ? "none" : r.price <= cut1 ? "low" : r.price <= cut2 ? "mid" : "high";

  const title = document.createElement("h2");
  title.textContent = name(state.item.name);
  summary.appendChild(title);
  if (state.item.kind === "code" && state.item.category) {
    const cat = document.createElement("p");
    cat.textContent = `${S.categoryLabel}: ${state.item.category}`;
    summary.appendChild(cat);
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
    p.textContent = `${S.typicalIs(money(med))} · ${S.withPrice(totals.length + partials.length, universe.length)}`;
    if (state.item.components.length > 1) {
      p.textContent += ` · ${S.fullTotals(totals.length)}`;
      p.append(" ", explainToggle("combined"));
    }
    summary.appendChild(p);
  }
  if (state.zip && !state.zips?.[state.zip]) {
    const p = document.createElement("p");
    p.textContent = S.zipUnknown;
    summary.appendChild(p);
  }

  const sortField = state.sort === "rating" ? "cms_star_rating" : state.sort === "experience" ? "hcahps_star" : null;
  const shown = inView(priced);
  const byQuality = sortField
    ? [...shown].sort((a, b) => (b.h[sortField] ?? -1) - (a.h[sortField] ?? -1) || a.price - b.price)
    : shown;
  const byDistance = state.zip && state.zips?.[state.zip] && !sortField
    ? [...byQuality].sort((a, b) => a.dist - b.dist)
    : byQuality;

  // Best value: the best-rated hospital among the cheaper half (price at or below the median),
  // with no below-average safety flag. A quality-per-dollar ratio still let rock-bottom-price,
  // barely-average hospitals beat a well-priced, clearly-better one, since price dominated the
  // ratio; capping the field to the affordable half first, then ranking by rating, does not.
  const medianPrice = quantile(priced.map((r) => r.price).sort((a, b) => a - b), 0.5);
  const scored = priced
    .filter((r) => r.price <= medianPrice && r.h.psi90_compare !== "worse" && r.h.hipknee_compare !== "worse")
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
    const origin = state.zip && state.zips?.[state.zip];
    const outOfCoverage = origin && !state.hospitals.some((h) => haversineMiles(origin, [h.lat, h.lon]) <= 60);
    const li = document.createElement("li");
    li.className = "empty";
    li.textContent = state.hospQuery ? S.noHospitalMatch(state.hospQuery) : outOfCoverage ? S.outOfCoverage : S.noResults;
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
  drawMarkers(sections.flatMap((sec) => sec.rows));
}

/** What to show in a row's price column: the total, a partial price with what's missing, or the
 *  cash/list price for a hospital that publishes no price under the current filter. */
function priceCell(r) {
  const S = STRINGS[state.lang];
  if (r.kind === "total") return { text: money(r.price), small: r.parts.length > 1 ? S.totalSmall : null };
  if (r.kind === "partial") {
    const only = r.parts.find((p) => p.price != null);
    return { text: money(r.price), small: S.onlyFee[only.comp.role] || S.partialTotal };
  }
  if (r.kind === "none") return { text: S.notPublished, small: null };
  const fb = fallbackFor(r);
  return fb ? { text: money(fb.value), small: fb.key === "cash" ? S.cashShort : S.listShort } : { text: S.notPublished, small: null };
}

function listItem(r, bestValueCcn) {
  const S = STRINGS[state.lang];
  const li = document.createElement("li");
  if (r.kind === "unpriced" || r.kind === "none") li.className = "dim";
  const b = document.createElement("button");
  b.type = "button";
  b.innerHTML = `<i class="dot ${r.band}" aria-hidden="true"></i><span><span class="name"></span><br><span class="sub"></span><span class="ratings"></span></span><span class="price"></span>`;
  b.querySelector(".name").textContent = titleCase(r.h.name);
  const bits = [titleCase(r.h.city), r.dist != null ? S.miles(r.dist) : null];
  b.querySelector(".sub").textContent = bits.filter(Boolean).join(" · ");
  const ratings = b.querySelector(".ratings");
  const addRating = (label, n) => {
    if (n == null) return;
    if (ratings.childNodes.length) ratings.append(" · ");
    const span = document.createElement("span");
    span.textContent = `${label} ${starGlyphs(n)}`;
    span.title = S.stars(n);
    ratings.append(span);
  };
  addRating(S.listCms, r.h.cms_star_rating);
  addRating(S.listExperience, r.h.hcahps_star);
  const cell = priceCell(r), priceEl = b.querySelector(".price");
  priceEl.textContent = cell.text;
  if (cell.small) {
    const small = document.createElement("small");
    small.textContent = cell.small;
    priceEl.append(small);
  }
  if (r.h.ccn === bestValueCcn) {
    const badge = document.createElement("span");
    badge.className = "best-value";
    badge.textContent = S.bestValue;
    badge.title = S.bestValueHint;
    b.querySelector(".name").after(badge);
  }
  b.addEventListener("click", () => openCard(r.h.ccn));
  li.appendChild(b);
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
  note.textContent = S.explain[key];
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
  return (s || "").toLowerCase().replace(/\b([a-z])/g, (m) => m.toUpperCase())
    .replace(/\b(Of|And|For|The|At)\b/g, (m) => m.toLowerCase()).replace(/\bIi\b/, "II").replace(/\bUchicago\b/, "UChicago");
}

// --- card ----------------------------------------------------------------------------

function openCard(ccn) {
  const S = STRINGS[state.lang], h = state.byCcn.get(ccn), item = state.item;
  const parts = partsFor(item, ccn);
  const first = parts.find((p) => p.rec) || null;   // source date and range come from a published bill
  const multi = item.components.length > 1;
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
    if (rec?.neg_min == null || !(rec.n_rates > 1)) return null;
    const div = el("div", "range");
    div.append(
      document.createTextNode(S.rangeAcross(money(rec.neg_p25 ?? rec.neg_min), money(rec.neg_p75 ?? rec.neg_max), rec.n_rates)),
      explainToggle("range"),
    );
    return div;
  };

  const head = el("div", "headline");
  const billLabel = multi ? (priced.length === 0 ? "" : ` · ${priced.length === parts.length ? S.totalSmall : S.partialTotal}`)
    : first?.comp.role ? ` · ${S.rolesShort[first.comp.role]}` : "";
  head.append(el("div", "what", `${name(item.name)}${billLabel} · ${
    state.insurance === "typical" ? S.headline.typical : state.insurance === "cash" ? S.headline.cash : S.headline.plan + ": " + $("insurance").selectedOptions[0].textContent}`));
  head.append(el("div", "amount", total == null ? S.notPublished : money(total)));
  if (multi) {
    // What the total is made of, including any bill this hospital's file doesn't contain.
    const breakdown = el("ul", "breakdown");
    for (const p of parts) {
      breakdown.append(el("li", null, p.price != null ? `${S.rolesShort[p.comp.role] || p.comp.role}: ${money(p.price)}` : S.missingFee[p.comp.role] || S.notPublished));
    }
    head.append(breakdown);
    const how = el("div", "range");
    how.append(document.createTextNode(S.howTotal + " "), explainToggle("combined"));
    head.append(how);
  } else if (first) {
    const r = rangeNode(first.rec);
    if (r) head.append(r);
  }
  if (total == null && first) head.append(el("div", "range", S.noDollarRate));
  body.append(head);

  for (const comp of item.components) {
    const rec = comp.byCcn.get(ccn);
    if (!rec) continue;
    const wrap = el("div", multi ? "component" : null);
    if (comp.role) {
      const setting = S.settings[comp.setting] ? ` (${S.settings[comp.setting]})` : "";
      wrap.append(el("h3", null, S.roles[comp.role] + setting));
    }
    const code = comp.codes.find((c) => c.type === rec.code_type && (c.code === rec.code || `${c.code}-1` === rec.code)) || comp.codes[0];
    wrap.append(el("div", "code", `${code.label ? code.label + " · " : ""}${rec.code_type || code.type} ${rec.code || code.code}`));
    if (rec.hospital_label) wrap.append(el("div", "code", `${S.hospitalCalls}: “${rec.hospital_label}”`));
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
    row(S.cashPrice, rec.cash != null ? money(rec.cash) : S.notPublished, "cash");
    row(S.listPrice, rec.gross != null ? money(rec.gross) : null, "list");
    if (rec.medicare) row(S.medicarePaid(rec.medicare.year), money(rec.medicare.avg_paid), "medicare");
    else if (item.medicareNational) row(S.medicareNational(item.medicareNational.year), money(item.medicareNational.avg_paid), "medicare");
    wrap.append(table);
    if (rec.n_estimated) wrap.append(el("p", "source", S.estimatedNote(rec.n_estimated, rec.n_rates)));
    if (rec.n_per_diem) wrap.append(el("p", "source", S.perDiem(rec.n_per_diem)));

    const ins = Object.entries(rec.insurers || {}).filter(([k]) => !k.startsWith("Other|")).sort((a, b) => a[1] - b[1]);
    if (ins.length) {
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
      det.append(tbl);
      wrap.append(det);
    }

    // Rates the hospital lists for insurers it has no contract with: not a negotiated rate, so
    // kept out of the numbers above, but exactly what an out-of-network member may be billed.
    const nc = Object.entries(rec.non_contracted || {}).filter(([k]) => k !== "Other").sort((a, b) => a[1] - b[1]);
    if (nc.length) {
      const det = el("details", "insurers");
      const summary = el("summary", null, S.nonContracted);
      summary.append(explainToggle("nonContracted"));
      det.append(summary);
      const tbl = el("table", "facts");
      for (const [insurer, v] of nc) {
        const tr = document.createElement("tr");
        tr.append(el("th", null, insurer), el("td", null, money(v)));
        tbl.append(tr);
      }
      det.append(tbl);
      wrap.append(det);
    }
    body.append(wrap);
  }

  if (item.not_included?.length) {
    const note = el("div", "note");
    note.append(el("strong", null, S.notIncluded + ": "), document.createTextNode(item.not_included.join(", ")));
    body.append(note);
  }
  if (item.notes) body.append(el("div", "note", item.notes));
  body.append(el("div", "note", S.notYourBill));
  const src = el("p", "source", S.source(date(first?.rec.source_date || h.source_date)) + " ");
  if (h.price_files?.[0]) {
    const a = el("a", null, S.sourceLink);
    a.href = h.price_files[0]; a.rel = "noopener"; a.target = "_blank";
    src.append(a);
  }
  body.append(src);

  $("card").showModal();
  highlight(ccn);
}

// --- map -----------------------------------------------------------------------------
//
// Self-hosted base map: vector tiles in basemap/{metro}.pmtiles (read with HTTP range
// requests), fonts and icons in basemap/assets. Hospitals are one GeoJSON layer.

const BAND_COLORS = { low: "#1b9e77", mid: "#e6a117", high: "#d95f3b", none: "#9aa4b2" };
const DEFAULT_VIEW = { center: [-98.5, 39.8], zoom: 3.3 }; // whole US: fallback if there's no data yet

/** "lat,lon,zoom" from a shared link's #map= param, or null to fall back to the default view. */
function parseMapParam(v) {
  if (!v) return null;
  const [lat, lon, zoom] = v.split(",").map(Number);
  if ([lat, lon, zoom].some((n) => Number.isNaN(n))) return null;
  return { center: [lon, lat], zoom };
}
/** A fresh visit with no shared #map= link opens on Illinois specifically, not every state we
 *  have data for — Ohio is there to find by ZIP search or by panning/zooming the map, and a
 *  shared link can point anywhere with #map=. Falls back to whatever's loaded if Illinois ever
 *  isn't (e.g. a future default-state change), and to the whole US if nothing's loaded yet. */
function defaultView() {
  const il = state.hospitals.filter((h) => h.state === "IL");
  const pool = il.length ? il : state.hospitals;
  if (!pool.length) return DEFAULT_VIEW;
  const lons = pool.map((h) => h.lon), lats = pool.map((h) => h.lat);
  return { bounds: [[Math.min(...lons), Math.min(...lats)], [Math.max(...lons), Math.max(...lats)]] };
}
/** Friendly "Illinois and Ohio" style list of every state actually present in the loaded
 *  hospitals, for the footer credit — computed from data rather than hardcoded so it stays
 *  accurate if coverage changes (e.g. the Chicago metro's Indiana/Wisconsin border counties). */
const STATE_NAMES = { IL: "Illinois", OH: "Ohio", IN: "Indiana", WI: "Wisconsin" };
function stateNames() {
  const codes = [...new Set(state.hospitals.map((h) => h.state))].sort();
  const labels = codes.map((c) => STATE_NAMES[c] || c);
  if (labels.length <= 1) return labels.join("");
  const sep = state.lang === "es" ? " y " : " and ";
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
          url: `pmtiles://${base}usa.pmtiles`,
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
        "circle-stroke-color": ["case", ["get", "active"], "#1f5fbf", "#ffffff"],
        "circle-stroke-width": ["case", ["get", "active"], 3, 1.5],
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
        ccn: r.h.ccn, color: BAND_COLORS[r.band], priced: r.price != null, sort: r.price != null ? 1 : 0,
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

function writeHash() {
  const p = new URLSearchParams();
  if (state.item) p.set(state.item.kind === "service" ? "s" : "c", state.item.id);
  if (state.insurance !== "typical") p.set("ins", state.insurance);
  if (state.zip) p.set("zip", state.zip);
  if (state.zip && state.distance !== 25) p.set("dist", state.distance);
  if (state.hospQuery) p.set("h", state.hospQuery);
  if (state.map) {
    const c = state.map.getCenter();
    p.set("map", `${c.lat.toFixed(4)},${c.lng.toFixed(4)},${state.map.getZoom().toFixed(1)}`);
  }
  history.replaceState(null, "", "#" + p.toString());
}

function applyLang() {
  const S = STRINGS[state.lang];
  document.documentElement.lang = state.lang;
  document.title = S.title;
  document.querySelectorAll("[data-i18n]").forEach((e) => { e.textContent = S[e.dataset.i18n]; });
  document.querySelectorAll("[data-i18n-placeholder]").forEach((e) => { e.placeholder = S[e.dataset.i18nPlaceholder]; });
  document.querySelectorAll(".lang button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.lang === state.lang)));
  $("area-name").textContent = S.coverageBadge;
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
    $("data-meta").textContent = S.dataMeta(files, stateNames(), date(state.meta.data_dates.oldest), date(state.meta.data_dates.newest));
  }
  if (state.item) { $("q").value = state.item.kind === "service" ? name(state.item.name) : $("q").value; buildInsuranceOptions(); }
  render();
}

function bindUI() {
  const q = $("q");
  let timer;
  q.addEventListener("input", () => {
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
      const items = ul._items?.length ? ul._items : await suggest(q.value);
      const pick = items[Math.max(0, ul._active ?? 0)];
      if (pick) choose(pick);
      else showSuggestions([], q.value);
    }
  });
  q.addEventListener("blur", () => setTimeout(() => showSuggestions([]), 150));
  $("search-form").addEventListener("submit", (e) => e.preventDefault());
  $("insurance").addEventListener("change", (e) => { state.insurance = e.target.value; render(); writeHash(); });
  $("zip").addEventListener("input", async (e) => {
    const v = e.target.value.replace(/\D/g, "").slice(0, 5);
    e.target.value = v;
    if (v.length === 5 || v.length === 0) {
      state.zip = v;
      if (v) await ensureZips();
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
  $("sort").addEventListener("change", (e) => { state.sort = e.target.value; render(); });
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
  $("card-close").addEventListener("click", () => $("card").close());
  $("card").addEventListener("close", () => highlight(null));
  $("card").addEventListener("click", (e) => { if (e.target === $("card")) $("card").close(); });
  $("faq-link").addEventListener("click", openFaq);
  $("faq-close").addEventListener("click", () => $("faq").close());
  $("faq").addEventListener("click", (e) => { if (e.target === $("faq")) $("faq").close(); });
}

init().catch((err) => {
  console.error(err);
  $("summary").textContent = "Could not load data. " + err.message;
});
