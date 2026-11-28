// Languages for Strata Music. The app's text is written in English; this file swaps it for the chosen language.
//
//  - The first run picks the language the phone is set to (when we have it), otherwise English.
//  - Settings › Look & Feel › Language lets people choose another one (each language is written in itself).
//  - Translations live in lang/strings.tsv: one row per English sentence, one column per language.
//    A missing cell just shows the English, so the app never breaks. To add a language: add a column and an entry in LANGS.
//  - Sentences with changing parts use {0}, {1}… (or {n} for a count) in the English row, e.g. "{0} of {1}".
//    Counts of things ("3 songs") are rows like "{n} songs" whose cell has the forms separated by ¦ (one ¦ few ¦ many ¦ other).
//
// How it works: after the page draws, every piece of text, placeholder and label is looked up and replaced.
// The English original is remembered on the element, so switching language needs no restart (and music keeps playing).
import tsv from "./lang/strings.tsv?raw";

/** Each language written in itself. Order = order in the picker. */
export const LANGS = [
  { code: "en", name: "English" },
  { code: "es", name: "Español" },
  { code: "fr", name: "Français" },
  { code: "de", name: "Deutsch" },
  { code: "pt", name: "Português" },
  { code: "it", name: "Italiano" },
  { code: "ru", name: "Русский" },
  { code: "tr", name: "Türkçe" },
  { code: "ja", name: "日本語" },
  { code: "ko", name: "한국어" },
  { code: "zh", name: "中文（简体）" },
];

// ---- the table: { code: { english: translation } }
const exact = {};          // code → Map(english → text | forms[])
const templates = {};      // code → [{ re, keys, to }]
{
  const lines = tsv.split("\n").filter((l) => l.trim() && !l.startsWith("#"));
  const cols = lines.shift().split("\t").map((c) => c.trim());
  for (const code of cols.slice(1)) { exact[code] = new Map(); templates[code] = []; }
  const unesc = (s) => s.replace(/\\n/g, "\n");
  for (const line of lines) {
    const cells = line.split("\t");
    const en = unesc(cells[0]);
    cols.forEach((code, i) => {
      if (i === 0) return;
      const raw = cells[i];
      if (!raw || !raw.trim()) return;
      const val = raw.includes("¦") ? raw.split("¦").map((x) => unesc(x.trim())) : unesc(raw.trim());
      const hasHole = /\{(\d|n)\}/.test(en);
      if (!hasHole) { exact[code].set(en, val); return; }
      // a sentence with holes: build a matcher, e.g. "{0} of {1}" → /^(.+?) of (.+?)$/
      const order = [];
      const src = en.replace(/[.*+?^$()|[\]\\]/g, "\\$&").replace(/\{(\d|n)\}/g, (_, k) => { order.push(k); return k === "n" ? "(\\d[\\d,.]*)" : "(.+?)"; });
      templates[code].push({ re: new RegExp("^" + src + "$", "s"), order, to: val });
    });
  }
  for (const code of Object.keys(templates)) templates[code].sort((a, b) => b.re.source.length - a.re.source.length);   // the most specific first
}

let lang = "en";
const rules = () => { try { return new Intl.PluralRules(lang); } catch { return new Intl.PluralRules("en"); } };

/** pick the right form of a "¦" list for a number */
function pick(forms, n) {
  if (!Array.isArray(forms)) return forms;
  const cat = rules().select(Number(n));
  if (forms.length === 2) return cat === "one" ? forms[0] : forms[1];
  const i = { one: 0, few: 1, many: 2, other: 3 }[cat];
  return forms[i === undefined ? forms.length - 1 : Math.min(i, forms.length - 1)];
}
const fill = (text, vals) => text.replace(/\{(\d|n)\}/g, (_, k) => vals[k] ?? "");

/** Translate one piece of text. English (or anything we don't have) comes back as it was. */
export function t(s) {
  if (lang === "en" || typeof s !== "string" || !s) return s;
  const trimmed = s.trim();
  if (!trimmed) return s;
  const lead = s.slice(0, s.indexOf(trimmed[0])), tail = s.slice(s.lastIndexOf(trimmed[trimmed.length - 1]) + 1);
  const hit = exact[lang]?.get(trimmed);
  if (hit !== undefined) return lead + pick(hit, 1) + tail;
  for (const m of templates[lang] || []) {
    const r = m.re.exec(trimmed);
    if (!r) continue;
    const vals = {};
    m.order.forEach((k, i) => (vals[k] = /^\d[\d,.]*$/.test(r[i + 1]) ? r[i + 1] : t(r[i + 1])));      // (the parts are translated too)
    const n = vals.n ?? vals[0];
    return lead + fill(pick(m.to, n), vals) + tail;
  }
  if (trimmed.includes(" · ")) {       // "3 songs · 2 albums": each part on its own
    const parts = trimmed.split(" · "), done = parts.map((x) => t(x));
    if (done.some((x, i) => x !== parts[i])) return lead + done.join(" · ") + tail;
  }
  return s;
}

/** translate the strings of a plain object sent to the iPhone's own screens (not ids or values the app reads back) */
export function tr(o, keys = ["title", "subtitle", "detail", "footer", "label", "message", "ok", "zero", "text", "cancel"]) {
  if (lang === "en" || !o || typeof o !== "object") return o;
  if (Array.isArray(o)) return o.map((x) => tr(x, keys));
  const out = {};
  for (const [k, v] of Object.entries(o)) out[k] = keys.includes(k) && typeof v === "string" ? t(v) : (v && typeof v === "object" ? tr(v, keys) : v);
  return out;
}

// ---- the page: replace text in place and remember the English
const textRec = new WeakMap();   // text node → { en, tr }
const attrRec = new WeakMap();   // element → { attr: { en, tr } }
const ATTRS = ["placeholder", "aria-label", "title", "alt"];
// what people typed or downloaded (song names, artists, lyrics…) must never be "translated" by accident
const SKIP = ".row, .hero, .ah-txt, .titles, .gp-head, .lines, .lyr, textarea, input, script, style, svg";
let observer = null, busy = false;

function doText(node) {
  const p = node.parentElement;
  if (!p || p.closest(SKIP)) return;
  const rec = textRec.get(node), cur = node.nodeValue;
  const en = rec && rec.tr === cur ? rec.en : cur;      // our own translation still there → we know the English; else the app wrote new text: that is the English
  const out = t(en);
  if (out !== en) { textRec.set(node, { en, tr: out }); if (cur !== out) node.nodeValue = out; }
  else { if (rec) textRec.delete(node); if (cur !== en) node.nodeValue = en; }
}
function doAttrs(el) {
  for (const a of ATTRS) {
    if (!el.hasAttribute(a)) continue;
    const all = attrRec.get(el) || {}, rec = all[a], cur = el.getAttribute(a);
    const en = rec && rec.tr === cur ? rec.en : cur;
    const out = t(en);
    if (out !== en) { all[a] = { en, tr: out }; attrRec.set(el, all); if (cur !== out) el.setAttribute(a, out); }
    else { if (rec) delete all[a]; if (cur !== en) el.setAttribute(a, en); }
  }
}
function sweep(root) {
  if (!root) return;
  busy = true;
  try {
    if (root.nodeType === 3) doText(root);
    else if (root.nodeType === 1) {
      doAttrs(root);
      const w = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
      for (let n = w.nextNode(); n; n = w.nextNode()) (n.nodeType === 3 ? doText(n) : doAttrs(n));
    }
  } finally { busy = false; }
}
function watch() {
  if (observer) return;
  observer = new MutationObserver((list) => {
    if (busy) return;
    const seen = new Set();
    for (const m of list) {
      if (m.type === "childList") m.addedNodes.forEach((n) => { if (!seen.has(n)) { seen.add(n); sweep(n); } });
      else if (m.type === "characterData") { if (!seen.has(m.target)) { seen.add(m.target); busy = true; try { doText(m.target); } finally { busy = false; } } }
      else if (m.type === "attributes") { busy = true; try { doAttrs(m.target); } finally { busy = false; } }
    }
  });
  observer.observe(document.body, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ATTRS });
}

/** the phone's language, if we have it */
export function phoneLanguage() {
  const have = new Set(LANGS.map((l) => l.code));
  for (const tag of navigator.languages?.length ? navigator.languages : [navigator.language || "en"]) {
    const base = String(tag).toLowerCase().split("-")[0];
    if (have.has(base)) return base;
  }
  return "en";
}
export const currentLang = () => lang;
export const langName = (code = lang) => LANGS.find((l) => l.code === code)?.name || "English";

/** use a language (saved: the code, or "" for the phone's). Safe to call again to switch while the app is open. */
export function setLang(code) {
  const next = LANGS.some((l) => l.code === code) ? code : phoneLanguage();
  lang = next;
  document.documentElement.lang = next;
  document.documentElement.dir = "ltr";
  if (document.body) { watch(); sweep(document.body); }
  return next;
}
