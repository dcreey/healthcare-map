// Tests for the "Copy for AI" text builders in web/app.js (run: node --test tests/).
import { test } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const app = createRequire(import.meta.url)("../web/app.js");
const {
  STRINGS, AI_CHATS, AI_URL_MAX, AI_TEXT_MAX, aiMoney, aiTable, aiText, aiLinks,
  STATE_NAMES, DEFAULT_VIEW, defaultView, searchableStates, stateNames, zipToState, stateForZip, isOutOfCoverage,
  hospitalQaFlags,
} = app;

test("money is rounded like the page: whole dollars, cents under $10", () => {
  assert.equal(aiMoney(1234.56), "$1,235");
  assert.equal(aiMoney(9.5), "$9.50");
  assert.equal(aiMoney(0), "$0.00");
  assert.equal(aiMoney(25000), "$25,000");
  assert.equal(aiMoney(null), "—");
  assert.equal(aiMoney(NaN), "—");
});

test("table cells can't break the Markdown table", () => {
  const t = aiTable(["a", "b"], [["x | y", "two\nlines"], [null, 3]]);
  assert.equal(t, "| a | b |\n| --- | --- |\n| x / y | two lines |\n| — | 3 |");
});

const rows = (n) => Array.from({ length: n }, (_, i) => [i + 1, `Hospital number ${i + 1} with a long name`, "Chicago, IL", aiMoney(1000 + i)]);
const view = (n, limit) => ({
  lead: "Lead line. Page: https://example.test/#s=x",
  facts: ["A fact."],
  tables: [{ title: (k, total) => `Rows ${k} of ${total}:`, head: ["#", "Hospital", "City", "Price"], rows: rows(n), limit, more: "The rest are on the page." }],
  notes: ["Caveat.", "", "Question?"],
});

test("a small view is copied whole, with no 'rest' line", () => {
  const text = aiText(view(3, 25));
  assert.match(text, /^Lead line\./);
  assert.match(text, /Rows 3 of 3:/);
  assert.doesNotMatch(text, /The rest/);
  assert.match(text, /Question\?\n$/);
});

test("the row limit applies and says how many of how many", () => {
  const text = aiText(view(140, 25));
  assert.match(text, /Rows 25 of 140:/);
  assert.match(text, /\| 25 \| Hospital number 25 /);
  assert.doesNotMatch(text, /\| 26 \|/);
  assert.match(text, /The rest are on the page\./);
});

test("a view over the size cap drops rows from the end until it fits", () => {
  const text = aiText(view(2000, Infinity));
  assert.ok(text.length <= AI_TEXT_MAX, `${text.length} > ${AI_TEXT_MAX}`);
  const m = text.match(/Rows (\d+) of 2000:/);
  assert.ok(m && Number(m[1]) > 50 && Number(m[1]) < 2000);
  assert.match(text, /\| 1 \| Hospital number 1 /);       // the cheapest stay
  assert.match(text, /Question\?\n$/);                      // notes are never cut
  const small = aiText(view(2000, Infinity), 3000);
  assert.ok(small.length <= 3000);
});

test("text with no table that is still too long is cut hard, and says so", () => {
  const text = aiText({ lead: "x".repeat(500), facts: [], tables: [], notes: [] }, 200);
  assert.ok(text.length <= 200);
  assert.match(text, /\[cut to fit\]\n$/);
});

test("Ask links carry the data only while every link stays under the limit", () => {
  const short = "I've copied the data; I'll paste it next.";
  const small = aiLinks("Small data", short);
  assert.equal(small.length, AI_CHATS.length);
  for (const l of small) {
    assert.equal(l.copyFirst, false);
    assert.ok(l.href.endsWith(encodeURIComponent("Small data")));
  }
  assert.ok(small[0].href.startsWith("https://claude.ai/new?q="));
  // Just over the limit for the longest prefix: all links switch together.
  const longest = Math.max(...AI_CHATS.map((c) => c.url.length));
  const big = aiLinks("a".repeat(AI_URL_MAX - longest + 1), short);
  for (const l of big) {
    assert.equal(l.copyFirst, true);
    assert.ok(l.href.endsWith(encodeURIComponent(short)));
    assert.ok(l.href.length <= AI_URL_MAX);
  }
  // Encoding counts: 2,000 spaces are 6,000 characters in a link.
  assert.equal(aiLinks(" ".repeat(2000), short)[0].copyFirst, true);
  assert.equal(aiLinks("a".repeat(AI_URL_MAX - longest), short)[0].copyFirst, false);
});

test("every Copy-for-AI string exists in English and Spanish", () => {
  const en = Object.keys(STRINGS.en.ai).sort(), es = Object.keys(STRINGS.es.ai).sort();
  assert.deepEqual(es, en);
  for (const k of en) assert.equal(typeof STRINGS.es.ai[k], typeof STRINGS.en.ai[k], k);
});

test("the short prompt names the page and says the data comes next", () => {
  const s = STRINGS.en.ai.short("https://medical-costs.usefulailab.org/#s=mammogram");
  assert.match(s, /#s=mammogram/);
  assert.match(s, /paste it in my next message/);
});

test("STATE_NAMES covers all 50 states plus DC", () => {
  assert.equal(Object.keys(STATE_NAMES).length, 51);
  for (const st of ["AL", "AK", "CA", "DC", "DE", "HI", "IL", "MT", "NH", "RI", "VT", "WY"]) {
    assert.ok(STATE_NAMES[st], `missing ${st}`);
  }
});

test("searchableStates includes small states and DC with <30 hospitals", () => {
  const smallStates = ["DC", "DE", "RI", "VT", "AK", "HI", "NH", "CT", "WY"];
  const hospitals = smallStates.map((st, i) => ({ state: st, lat: 40 + i, lon: -80 - i }));
  const got = searchableStates(hospitals);
  assert.equal(got.length, smallStates.length);
  for (const st of smallStates) assert.ok(got.includes(st), `missing ${st}`);
  // Sorted by display name (Alaska before Connecticut before Delaware).
  assert.equal(got[0], "AK");
  assert.equal(got[got.length - 1], "WY");
});

test("defaultView uses contiguous US for >5 states and fits bounds for <=5 states", () => {
  const six = ["CA", "FL", "IL", "NY", "OH", "PA"].map((st, i) => ({ state: st, lat: 35 + i, lon: -100 + i * 5 }));
  assert.deepEqual(defaultView(six), DEFAULT_VIEW);
  const five = ["CA", "FL", "IL", "OH", "PA"].map((st, i) => ({ state: st, lat: 35 + i, lon: -100 + i * 5 }));
  assert.ok(defaultView(five).bounds);
  assert.deepEqual(defaultView([]), DEFAULT_VIEW);
});

test("stateNames summarizes >10 states and all 51 states in EN and ES", () => {
  const mk = (codes) => codes.map((st) => ({ state: st }));
  assert.equal(stateNames(mk(["IL", "OH"]), "en"), "Illinois and Ohio");
  assert.equal(stateNames(mk(["IL", "OH"]), "es"), "Illinois y Ohio");
  const twelve = Object.keys(STATE_NAMES).slice(0, 12);
  assert.equal(stateNames(mk(twelve), "en"), "12 states");
  assert.equal(stateNames(mk(twelve), "es"), "12 estados");
  const all51 = Object.keys(STATE_NAMES);
  assert.equal(stateNames(mk(all51), "en"), "all 50 states and D.C.");
  assert.equal(stateNames(mk(all51), "es"), "los 50 estados y D.C.");
});

test("stateForZip and isOutOfCoverage handle border ZIPs and remote rural covered states", () => {
  const all51 = Object.keys(STATE_NAMES).map((st) => ({ state: st, lat: 39.95, lon: -75.16 }));
  // Camden NJ is 2 miles from Philadelphia PA, yet must resolve to NJ.
  const zips = {
    "08102": [39.94, -75.12],    // Camden, NJ (border of PA)
    "99723": [71.29, -156.78],   // Utqiagvik, AK (remote rural AK, far from hospitals)
    "59221": [47.85, -104.04],   // Fairview, MT (remote rural MT)
    "00901": [18.46, -66.11],    // San Juan, PR (not in 50 states + DC)
    "75201": [32.78, -96.80],    // Dallas, TX
  };
  assert.equal(zipToState("06390"), "NY");
  assert.equal(zipToState("20170"), "VA");
  assert.equal(zipToState("20001"), "DC");
  assert.equal(zipToState("88501"), "TX");
  assert.equal(stateForZip("08102", all51, zips), "NJ");
  assert.equal(stateForZip("99723", all51, zips), "AK");
  assert.equal(stateForZip("59221", all51, zips), "MT");
  assert.equal(isOutOfCoverage("99723", all51, zips), false);
  assert.equal(isOutOfCoverage("59221", all51, zips), false);
  assert.equal(isOutOfCoverage("00901", all51, zips), true);
  // With a 5-state subset, TX is out of coverage while covered CA isn't.
  const five = [{ state: "IL", lat: 41.88, lon: -87.63 }, { state: "PA", lat: 39.95, lon: -75.16 }];
  assert.equal(stateForZip("75201", five, zips), "");
  assert.equal(isOutOfCoverage("75201", five, zips), true);
});

test("coverage copy has no hardcoded 5-state list in EN or ES", () => {
  for (const lang of ["en", "es"]) {
    const S = STRINGS[lang];
    assert.doesNotMatch(S.vsCashRegion(80, 100), /Illinois|Ohio|Florida|California|Pennsyl|Pensilv/i);
    assert.doesNotMatch(S.faqLegend, /Illinois|Ohio|Florida|California|Pennsyl|Pensilv/i);
    assert.doesNotMatch(S.explain.cashVsPlan, /Illinois|Ohio|Florida|California|Pennsyl|Pensilv/i);
    assert.doesNotMatch(S.coverageBadge("all 50 states and D.C."), /Illinois/i);
    assert.doesNotMatch(S.coverageNote("all 50 states and D.C.", true), /More states are on the way|Más estados vienen en camino/i);
    assert.match(S.outOfCoverage("12 states"), /12 states/);
  }
});

test("QA dialog strings exist in both English and Spanish and hospitalQaFlags filters cash_is_list", () => {
  const enKeys = Object.keys(STRINGS.en.qa).sort(), esKeys = Object.keys(STRINGS.es.qa).sort();
  assert.deepEqual(esKeys, enKeys);
  assert.deepEqual(Object.keys(STRINGS.es.qa.flagNotes).sort(), Object.keys(STRINGS.en.qa.flagNotes).sort());
  assert.deepEqual(Object.keys(STRINGS.es.qa.checkNames).sort(), Object.keys(STRINGS.en.qa.checkNames).sort());
  const qa = { hospitals: { "140001": ["CASH_IS_LIST", "ANCHOR_OUTLIER"], "999999": ["CASH_IS_LIST"] } };
  assert.deepEqual(hospitalQaFlags("140001", qa), ["ANCHOR_OUTLIER"]);
  assert.deepEqual(hospitalQaFlags("999999", qa), []);
  assert.deepEqual(hospitalQaFlags("000000", null), []);
});


test("money handles non-finite/missing values and sub-$10 rounding cleanly", () => {
  assert.equal(app.money(null), "—");
  assert.equal(app.money(undefined), "—");
  assert.equal(app.money(NaN), "—");
  assert.equal(app.money(Infinity), "—");
  assert.equal(app.money(-Infinity), "—");
  assert.equal(app.money(9.5), "$9.50");
  assert.equal(app.money(1234.56), "$1,235");
});

test("parseMapParam rejects missing or blank components instead of coercing to 0", () => {
  assert.deepEqual(app.parseMapParam("41.88,-87.63,10.5"), { center: [-87.63, 41.88], zoom: 10.5 });
  assert.equal(app.parseMapParam(""), null);
  assert.equal(app.parseMapParam("41.88,-87.63"), null);
  assert.equal(app.parseMapParam("41.88,-87.63,"), null);
  assert.equal(app.parseMapParam("41.88,,10"), null);
  assert.equal(app.parseMapParam("41.88,-87.63,Infinity"), null);
  assert.equal(app.parseMapParam("41.88,-87.63,10,extra"), null);
});

test("every entry shows its date", () => {
  const { date, aiSourceDates } = app;
  const formatted = date("2025-07-01");
  assert.match(formatted, /2025/);
  assert.equal(date(""), "");
  assert.equal(date(null), "");
  assert.equal(date("2025"), "2025");

  for (const lang of ["en", "es"]) {
    const S = STRINGS[lang];
    const withDate = S.source(formatted);
    assert.ok(withDate.includes(formatted));
    const withoutDate = S.source(date(null));
    assert.doesNotMatch(withoutDate, /published \.|publicado el \./);
    assert.match(withoutDate, /unknown|desconocida/i);

    const cardWithDate = S.ai.cardSource("2025-07-01", "https://example.test/mrf.json");
    assert.match(cardWithDate, /2025-07-01/);
    const cardNoDate = S.ai.cardSource(null, null);
    assert.doesNotMatch(cardNoDate, /published \?|publicado \?/);
    assert.match(cardNoDate, /unknown|desconocida/i);
  }

  assert.equal(aiSourceDates([{ source_date: "2025-07-01" }]), "2025-07-01");
  assert.equal(aiSourceDates([{ source_date: "2025-01-15" }, { source_date: "2025-07-01" }]), "2025-01-15 – 2025-07-01");
  assert.equal(aiSourceDates([{}, { source_date: "invalid" }]), null);
});
