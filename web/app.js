// Medical Cost Map — static front end. Reads the JSON the pipeline publishes to {metro}/.
"use strict";

// The area comes from the URL (#m=illinois), then the last one used, then the first built.
let METRO = new URLSearchParams(location.hash.slice(1)).get("m") || localGet("metro") || "chicago";
let DATA = `${METRO}/`;

const STRINGS = {
  en: {
    title: "Medical Cost Map",
    searchLabel: "What do you need?",
    searchPlaceholder: "Try “having a baby” or “mammogram”",
    insuranceLabel: "Insurance",
    zipLabel: "Near ZIP",
    distanceLabel: "Within",
    intro: "Search for a medical service to compare what hospitals in the area charge. Every price comes from files hospitals are required by law to publish.",
    lower: "Lower", middle: "Middle", higher: "Higher", noPrice: "No price",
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
    hospitalCalls: "The hospital calls it",
    roles: { facility: "Hospital (facility) charge", professional: "Doctor's fee" },
    rolesShort: { facility: "Hospital charge", professional: "Doctor's fee" },
    settings: { inpatient: "hospital stay", outpatient: "outpatient", both: "" },
    notIncluded: "May be billed separately",
    notYourBill: "This is not what you'll pay. With insurance, your share depends on your plan's deductible, copay and coinsurance. Without insurance, ask the hospital about its financial assistance program, you may qualify for a discount or free care.",
    source: (d) => `From the hospital's price file, published ${d}.`,
    sourceLink: "Price file",
    dataMeta: (n, a, b) => `Data from ${n} hospital price files published ${a} to ${b}. Medicare data: CMS.`,
    examples: ["Having a baby", "Mammogram", "Brain MRI", "Colonoscopy", "Knee replacement", "Emergency room visit"],
    codeResult: "code",
  },
  es: {
    title: "Mapa de Costos Médicos",
    searchLabel: "¿Qué necesita?",
    searchPlaceholder: "Pruebe “tener un bebé” o “mamografía”",
    insuranceLabel: "Seguro",
    zipLabel: "Código postal",
    distanceLabel: "A menos de",
    intro: "Busque un servicio médico para comparar lo que cobran los hospitales de la zona. Cada precio viene de archivos que los hospitales deben publicar por ley.",
    lower: "Más bajo", middle: "Medio", higher: "Más alto", noPrice: "Sin precio",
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
    hospitalCalls: "El hospital lo llama",
    roles: { facility: "Cargo del hospital", professional: "Honorarios del médico" },
    rolesShort: { facility: "Cargo del hospital", professional: "Honorarios del médico" },
    settings: { inpatient: "hospitalización", outpatient: "ambulatorio", both: "" },
    notIncluded: "Se puede cobrar aparte",
    notYourBill: "Esto no es lo que usted pagará. Con seguro, su parte depende del deducible, copago y coseguro de su plan. Sin seguro, pregunte al hospital por su programa de asistencia financiera; podría calificar para un descuento o atención gratuita.",
    source: (d) => `Del archivo de precios del hospital, publicado el ${d}.`,
    sourceLink: "Archivo de precios",
    dataMeta: (n, a, b) => `Datos de ${n} archivos de precios de hospitales publicados entre ${a} y ${b}. Datos de Medicare: CMS.`,
    examples: ["Tener un bebé", "Mamografía", "Resonancia del cerebro", "Colonoscopia", "Reemplazo de rodilla", "Sala de emergencias"],
    codeResult: "código",
  },
};

const state = {
  lang: localGet("lang") || ((navigator.language || "en").startsWith("es") ? "es" : "en"),
  services: [], codes: null, hospitals: [], byCcn: new Map(), zips: null, meta: null,
  item: null,          // the selected service or code, in service shape
  insurance: "typical",
  comp: 0,             // which bill (component) the list and map compare
  zip: "", distance: 25,
  map: null, mapReady: null, lastRows: [], activeCcn: null,
};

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
/** The hospital's record for the bill being compared. Only one kind of bill is ranked at a
 *  time: a doctor's fee is never compared with another hospital's facility charge. */
function recordFor(item, ccn) {
  const comp = item.components[state.comp] || item.components[0];
  const rec = comp.byCcn.get(ccn);
  return rec ? { comp, rec } : null;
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
  const metros = await fetch("index/metros.json").then((r) => (r.ok ? r.json() : [])).catch(() => []);
  if (metros.length && !metros.some((m) => m.id === METRO)) { METRO = metros[0].id; DATA = `${METRO}/`; }
  buildMetroPicker(metros);
  const [index, hospitals, meta] = await Promise.all([getJSON("index.json"), getJSON("hospitals.json"), getJSON("meta.json")]);
  state.services = index.services.filter((s) => s.reviewed);
  state.hospitals = hospitals.filter((h) => h.lat != null);
  state.byCcn = new Map(state.hospitals.map((h) => [h.ccn, h]));
  state.meta = meta;
  bindUI();
  initMap();
  applyLang();
  buildInsuranceOptions();
  const params = new URLSearchParams(location.hash.slice(1));
  if (params.get("ins")) state.insurance = params.get("ins");
  if (params.get("zip")) { state.zip = params.get("zip"); $("zip").value = state.zip; await ensureZips(); }
  if (params.get("s")) await selectService(params.get("s"));
  else if (params.get("c")) { const [type, code] = params.get("c").split(":"); await selectCode(type, code); }
}

function buildMetroPicker(metros) {
  const sel = $("metro");
  sel.innerHTML = "";
  for (const m of metros.length ? metros : [{ id: METRO, name: METRO }]) {
    const o = document.createElement("option");
    o.value = m.id; o.textContent = m.name;
    sel.appendChild(o);
  }
  sel.value = METRO;
  sel.hidden = metros.length < 2;
  sel.addEventListener("change", () => {
    localSet("metro", sel.value);
    const p = new URLSearchParams(location.hash.slice(1));
    p.set("m", sel.value);
    location.hash = p.toString();
    location.reload();
  });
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

async function selectService(id) {
  const svc = await getJSON(`service/${id}.json`);
  state.item = prepare({ kind: "service", ...svc });
  $("q").value = name(svc.name);
  afterSelect();
}
async function selectCode(type, code) {
  const doc = await getJSON(`code/${type}/${code}.json`);
  const label = doc.description || `${type} ${code}`;
  state.item = prepare({
    kind: "code", id: `${type}:${code}`, name: { en: label, es: label }, medicareNational: doc.medicare_national,
    components: [{ role: null, setting: null, codes: [{ type, code, label: doc.description }], hospitals: doc.hospitals }],
  });
  $("q").value = `${label} (${type} ${code})`;
  afterSelect();
}
function afterSelect() {
  state.comp = 0;
  buildInsuranceOptions();
  render();
  writeHash();
}

// --- search --------------------------------------------------------------------------

async function suggest(query) {
  const q = fold(query.trim());
  if (q.length < 2) return [];
  const out = [];
  for (const s of state.services) {
    const names = [s.name.en, s.name.es, ...(s.synonyms?.en || []), ...(s.synonyms?.es || [])].map(fold);
    let score = 0;
    for (const n of names) {
      if (n === q) score = Math.max(score, 100);
      else if (n.startsWith(q)) score = Math.max(score, 80);
      else if (n.split(/\s+/).some((w) => w.startsWith(q))) score = Math.max(score, 60);
      else if (n.includes(q)) score = Math.max(score, 40);
    }
    if (score) out.push({ kind: "service", id: s.id, label: name(s.name), hint: t("hospitalsCount")(s.hospitals), score });
  }
  const codes = await ensureCodes();
  const upper = query.trim().toUpperCase();
  for (const [type, code, label, n] of codes) {
    let score = 0;
    if (code === upper) score = 95;
    else if (code.startsWith(upper)) score = 70;
    else if (label && q.length >= 3 && fold(label).includes(q)) score = 30;
    if (score) out.push({ kind: "code", type, code, label: label || `${type} ${code}`, hint: `${type} ${code}`, score });
  }
  return out.sort((a, b) => b.score - a.score || a.label.localeCompare(b.label)).slice(0, 8);
}

function showSuggestions(items) {
  const ul = $("suggestions"), input = $("q");
  ul.innerHTML = "";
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
    const found = state.item ? recordFor(state.item, h.ccn) : null;
    const price = found ? priceFor(found.rec) : null;
    const dist = origin ? haversineMiles(origin, [h.lat, h.lon]) : null;
    if (dist != null && state.distance && dist > state.distance) continue;
    out.push({ h, found, price, dist });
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

  const all = rows();
  const priced = all.filter((r) => r.price != null).sort((a, b) => a.price - b.price);
  const sorted = priced.map((r) => r.price);
  const lo = quantile(sorted, 0.25), hi = quantile(sorted, 0.75), med = quantile(sorted, 0.5);
  const cut1 = quantile(sorted, 1 / 3), cut2 = quantile(sorted, 2 / 3);
  for (const r of all) r.band = r.price == null ? "none" : r.price <= cut1 ? "low" : r.price <= cut2 ? "mid" : "high";

  const title = document.createElement("h2");
  title.textContent = name(state.item.name);
  summary.appendChild(title);
  if (state.item.components.length > 1) summary.appendChild(componentSwitch());
  if (priced.length) {
    const big = document.createElement("div");
    big.className = "big";
    big.textContent = priced.length > 1 ? S.mostRates(money(lo), money(hi)) : money(med);
    summary.appendChild(big);
    const p = document.createElement("p");
    p.textContent = `${S.typicalIs(money(med))} · ${S.withPrice(priced.length, all.length)}`;
    summary.appendChild(p);
  }
  if (state.zip && !state.zips?.[state.zip]) {
    const p = document.createElement("p");
    p.textContent = S.zipUnknown;
    summary.appendChild(p);
  }

  const ordered = state.zip && state.zips?.[state.zip]
    ? [...priced].sort((a, b) => a.dist - b.dist)
    : priced;
  if (!ordered.length) {
    const li = document.createElement("li");
    li.className = "empty";
    li.textContent = S.noResults;
    list.appendChild(li);
  }
  for (const r of ordered) {
    const li = document.createElement("li");
    const b = document.createElement("button");
    b.type = "button";
    b.innerHTML = `<i class="dot ${r.band}" aria-hidden="true"></i><span><span class="name"></span><br><span class="sub"></span></span><span class="price"></span>`;
    b.querySelector(".name").textContent = titleCase(r.h.name);
    b.querySelector(".sub").textContent = [titleCase(r.h.city), r.dist != null ? S.miles(r.dist) : null].filter(Boolean).join(" · ");
    b.querySelector(".price").textContent = money(r.price);
    b.addEventListener("click", () => openCard(r.h.ccn));
    li.appendChild(b);
    list.appendChild(li);
  }
  drawMarkers(all);
}

/** Buttons to choose which bill to compare, e.g. "Hospital charge" vs "Doctor's fee". */
function componentSwitch() {
  const S = STRINGS[state.lang];
  const wrap = document.createElement("div");
  wrap.className = "switch";
  wrap.setAttribute("role", "group");
  state.item.components.forEach((comp, i) => {
    const b = document.createElement("button");
    b.type = "button";
    const setting = S.settings[comp.setting] ? ` · ${S.settings[comp.setting]}` : "";
    b.textContent = (S.rolesShort[comp.role] || comp.role) + setting;
    b.setAttribute("aria-pressed", String(i === state.comp));
    b.addEventListener("click", () => { state.comp = i; render(); });
    wrap.appendChild(b);
  });
  return wrap;
}

function titleCase(s) {
  return (s || "").toLowerCase().replace(/\b([a-z])/g, (m) => m.toUpperCase())
    .replace(/\b(Of|And|For|The|At)\b/g, (m) => m.toLowerCase()).replace(/\bIi\b/, "II").replace(/\bUchicago\b/, "UChicago");
}

// --- card ----------------------------------------------------------------------------

function openCard(ccn) {
  const S = STRINGS[state.lang], h = state.byCcn.get(ccn), item = state.item;
  const found = recordFor(item, ccn);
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

  const head = el("div", "headline");
  const billLabel = found?.comp.role ? ` · ${S.rolesShort[found.comp.role]}` : "";
  head.append(el("div", "what", `${name(item.name)}${billLabel} · ${
    state.insurance === "typical" ? S.headline.typical : state.insurance === "cash" ? S.headline.cash : S.headline.plan + ": " + $("insurance").selectedOptions[0].textContent}`));
  head.append(el("div", "amount", found ? (priceFor(found.rec) == null ? S.notPublished : money(priceFor(found.rec))) : S.notPublished));
  if (found?.rec.neg_min != null && found.rec.n_rates > 1) {
    head.append(el("div", "range", S.rangeAcross(money(found.rec.neg_p25 ?? found.rec.neg_min), money(found.rec.neg_p75 ?? found.rec.neg_max), found.rec.n_rates)));
  }
  body.append(head);

  for (const comp of item.components) {
    const rec = comp.byCcn.get(ccn);
    if (!rec) continue;
    const wrap = el("div", item.components.length > 1 ? "component" : null);
    if (comp.role) {
      const setting = S.settings[comp.setting] ? ` (${S.settings[comp.setting]})` : "";
      wrap.append(el("h3", null, S.roles[comp.role] + setting));
    }
    const code = comp.codes.find((c) => c.type === rec.code_type && (c.code === rec.code || `${c.code}-1` === rec.code)) || comp.codes[0];
    wrap.append(el("div", "code", `${code.label ? code.label + " · " : ""}${rec.code_type || code.type} ${rec.code || code.code}`));
    if (rec.hospital_label) wrap.append(el("div", "code", `${S.hospitalCalls}: “${rec.hospital_label}”`));

    const table = el("table", "facts");
    const row = (label, value) => {
      if (value == null) return;
      const tr = document.createElement("tr");
      tr.append(el("th", null, label), el("td", null, value));
      table.append(tr);
    };
    row(S.headline.typical, money(rec.products?.commercial ?? rec.neg_median));
    row(S.cashPrice, rec.cash != null ? money(rec.cash) : S.notPublished);
    row(S.listPrice, rec.gross != null ? money(rec.gross) : null);
    if (rec.medicare) row(S.medicarePaid(rec.medicare.year), money(rec.medicare.avg_paid));
    else if (item.medicareNational) row(S.medicareNational(item.medicareNational.year), money(item.medicareNational.avg_paid));
    wrap.append(table);
    if (rec.n_per_diem) wrap.append(el("p", "source", S.perDiem(rec.n_per_diem)));

    const ins = Object.entries(rec.insurers || {}).filter(([k]) => !k.startsWith("Other|")).sort((a, b) => a[1] - b[1]);
    if (ins.length) {
      const det = el("details", "insurers");
      det.append(el("summary", null, S.allInsurers));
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
    body.append(wrap);
  }

  if (item.not_included?.length) {
    const note = el("div", "note");
    note.append(el("strong", null, S.notIncluded + ": "), document.createTextNode(item.not_included.join(", ")));
    body.append(note);
  }
  if (item.notes) body.append(el("div", "note", item.notes));
  body.append(el("div", "note", S.notYourBill));
  const src = el("p", "source", S.source(date(found?.rec.source_date || h.source_date)) + " ");
  if (h.price_files?.[0]) {
    const a = el("a", null, S.sourceLink);
    a.href = h.price_files[0]; a.rel = "noopener"; a.target = "_blank";
    src.append(a);
  }
  body.append(src);

  highlight(ccn);
  $("card").showModal();
}

// --- map -----------------------------------------------------------------------------
//
// Self-hosted base map: vector tiles in basemap/{metro}.pmtiles (read with HTTP range
// requests), fonts and icons in basemap/assets. Hospitals are one GeoJSON layer.

const BAND_COLORS = { low: "#1b9e77", mid: "#e6a117", high: "#d95f3b", none: "#9aa4b2" };

function initMap() {
  const protocol = new pmtiles.Protocol();
  maplibregl.addProtocol("pmtiles", protocol.tile);
  const base = new URL("basemap/", location.href).href;
  const dark = matchMedia("(prefers-color-scheme: dark)").matches;
  state.map = new maplibregl.Map({
    container: "map",
    bounds: state.meta.bounds.map(([lat, lon]) => [lon, lat]),
    fitBoundsOptions: { padding: 20 },
    attributionControl: { compact: true },
    style: {
      version: 8,
      glyphs: base + "assets/fonts/{fontstack}/{range}.pbf",
      sprite: base + `assets/sprites/v4/${dark ? "dark" : "light"}`,
      sources: {
        protomaps: {
          type: "vector",
          url: `pmtiles://${base}${METRO}.pmtiles`,
          attribution: '<a href="https://protomaps.com">Protomaps</a> © <a href="https://openstreetmap.org/copyright">OpenStreetMap</a>',
        },
      },
      layers: basemaps.layers("protomaps", basemaps.namedFlavor(dark ? "dark" : "light"), { lang: "en" }),
    },
  });
  state.map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-left");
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
  const items = rowsIn.length ? rowsIn : state.hospitals.map((h) => ({ h, price: null, band: "none" }));
  src.setData({
    type: "FeatureCollection",
    features: items.map((r) => ({
      type: "Feature",
      geometry: { type: "Point", coordinates: [r.h.lon, r.h.lat] },
      properties: {
        ccn: r.h.ccn, color: BAND_COLORS[r.band], priced: r.price != null, sort: r.price != null ? 1 : 0,
        active: r.h.ccn === state.activeCcn,
        label: `${titleCase(r.h.name)}${r.price != null ? " · " + money(r.price) : ""}`,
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
function highlight(ccn) {
  state.activeCcn = ccn;
  drawMarkers(state.lastRows || []);
}

// --- wiring ----------------------------------------------------------------------------

function writeHash() {
  const p = new URLSearchParams();
  p.set("m", METRO);
  if (state.item) p.set(state.item.kind === "service" ? "s" : "c", state.item.id);
  if (state.insurance !== "typical") p.set("ins", state.insurance);
  if (state.zip) p.set("zip", state.zip);
  history.replaceState(null, "", "#" + p.toString());
}

function applyLang() {
  const S = STRINGS[state.lang];
  document.documentElement.lang = state.lang;
  document.title = S.title;
  document.querySelectorAll("[data-i18n]").forEach((e) => { e.textContent = S[e.dataset.i18n]; });
  document.querySelectorAll("[data-i18n-placeholder]").forEach((e) => { e.placeholder = S[e.dataset.i18nPlaceholder]; });
  document.querySelectorAll(".lang button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.lang === state.lang)));
  $("area-name").textContent = state.meta?.name || "";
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
    $("data-meta").textContent = S.dataMeta(files, date(state.meta.data_dates.oldest), date(state.meta.data_dates.newest));
  }
  if (state.item) { $("q").value = state.item.kind === "service" ? name(state.item.name) : $("q").value; buildInsuranceOptions(); }
  render();
}

function bindUI() {
  const q = $("q");
  let timer;
  q.addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(async () => showSuggestions(await suggest(q.value)), 120);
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
      render(); writeHash();
    }
  });
  $("distance").addEventListener("change", (e) => { state.distance = Number(e.target.value) || 0; render(); });
  document.querySelectorAll(".lang button").forEach((b) => b.addEventListener("click", () => {
    state.lang = b.dataset.lang; localSet("lang", state.lang); applyLang();
  }));
  $("card-close").addEventListener("click", () => $("card").close());
  $("card").addEventListener("close", () => highlight(null));
  $("card").addEventListener("click", (e) => { if (e.target === $("card")) $("card").close(); });
}

init().catch((err) => {
  console.error(err);
  $("summary").textContent = "Could not load data. " + err.message;
});
