// Tests for the "Copy for AI" text builders in web/app.js (run: node --test tests/).
import { test } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const app = createRequire(import.meta.url)("../web/app.js");
const { STRINGS, AI_CHATS, AI_URL_MAX, AI_TEXT_MAX, aiMoney, aiTable, aiText, aiLinks } = app;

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
