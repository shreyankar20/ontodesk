// Shared basics: vocabulary for display, small helpers, Turtle highlighting, the page state and lookups.
'use strict';

/* ---------- vocabulary (display only; classification happens on the server) ---------- */
const NS = {
  rdf:'http://www.w3.org/1999/02/22-rdf-syntax-ns#', rdfs:'http://www.w3.org/2000/01/rdf-schema#',
  owl:'http://www.w3.org/2002/07/owl#', xsd:'http://www.w3.org/2001/XMLSchema#',
  skos:'http://www.w3.org/2004/02/skos/core#', dct:'http://purl.org/dc/terms/', dc:'http://purl.org/dc/elements/1.1/'
};
const q = c => { const i = c.indexOf(':'); return NS[c.slice(0, i)] + c.slice(i + 1); };
const RDF_TYPE = q('rdf:type'), SUBCLASS = q('rdfs:subClassOf'), EQCLASS = q('owl:equivalentClass');
const RDF_FIRST = q('rdf:first');
// Bridge for add-on scripts (static/editor.js): shared helpers plus hook lists the page calls.
const OntoDesk = window.OntoDesk = { hooks: { literal: [], details: [], relation: [], view: [], close: [], quality: [], stage: [] }, current: null };
// one shared collator: localeCompare(…, options) builds a new collator per call, which made sorting
// 50k names take seconds
const COLL = new Intl.Collator(undefined, { numeric: true });
// sort by a computed name, computing each name once
const sortByName = (arr, nameOf) => arr.map(x => [nameOf(x), x]).sort((a, b) => COLL.compare(a[0], b[0])).map(p => p[1]);
const DOMAIN = q('rdfs:domain'), RANGE = q('rdfs:range'), INVERSE = q('owl:inverseOf'), SUBPROP = q('rdfs:subPropertyOf');
const DEFINED_BY = q('rdfs:isDefinedBy'), SKOS_DEF = q('skos:definition');
const OWL_THING = q('owl:Thing'), OBJ_PROP = q('owl:ObjectProperty'), DATA_PROP = q('owl:DatatypeProperty'), ANNOT_PROP = q('owl:AnnotationProperty');
const PROP_TYPE_NAMES = {};
for (const [c, nm] of Object.entries({
  'rdf:Property':'RDF property', 'owl:ObjectProperty':'Object property', 'owl:DatatypeProperty':'Datatype property',
  'owl:AnnotationProperty':'Annotation property', 'owl:FunctionalProperty':'Functional', 'owl:InverseFunctionalProperty':'Inverse functional',
  'owl:TransitiveProperty':'Transitive', 'owl:SymmetricProperty':'Symmetric', 'owl:AsymmetricProperty':'Asymmetric',
  'owl:ReflexiveProperty':'Reflexive', 'owl:IrreflexiveProperty':'Irreflexive'
})) PROP_TYPE_NAMES[q(c)] = nm;
const SKOS_LIT_NAMES = {
  prefLabel:'Preferred label', altLabel:'Alternative label', hiddenLabel:'Hidden label', definition:'Definition',
  scopeNote:'Scope note', note:'Note', example:'Example', editorialNote:'Editorial note', changeNote:'Change note',
  historyNote:'History note', notation:'Notation'
};
const SKOS_LIT = Object.keys(SKOS_LIT_NAMES).map(l => NS.skos + l);
const SKOS_REL_NAMES = {
  broader:'Broader', narrower:'Narrower', related:'Related', broaderTransitive:'Broader (transitive)',
  narrowerTransitive:'Narrower (transitive)', exactMatch:'Exact match', closeMatch:'Close match', broadMatch:'Broad match',
  narrowMatch:'Narrow match', relatedMatch:'Related match', inScheme:'In scheme', hasTopConcept:'Has top concept',
  topConceptOf:'Top concept of', member:'Member'
};
const SKOS_REL = new Set(Object.keys(SKOS_REL_NAMES).map(l => NS.skos + l));
const ANNOT_NAMES = {
  [q('rdfs:label')]:'Label', [q('rdfs:comment')]:'Comment', [q('dct:title')]:'Title', [q('dct:description')]:'Description',
  [q('dct:created')]:'Created', [q('dct:modified')]:'Modified', [q('dct:source')]:'Source', [q('dct:creator')]:'Creator',
  [q('dct:publisher')]:'Publisher', [q('dct:license')]:'License', [q('dc:title')]:'Title', [q('dc:description')]:'Description',
  [q('dc:creator')]:'Creator', [q('owl:versionInfo')]:'Version', [q('owl:deprecated')]:'Deprecated'
};
const ANNOT_RES = new Set([q('rdfs:seeAlso'), DEFINED_BY, q('owl:imports'), q('dct:source'), q('dct:license')]);

// one colour and one shape per kind of node, so a class, an individual and a property can be told apart at a glance
const C = { class:'#E8B04A', individual:'#5B8FF9', prop:'#8793A6', ont:'#F0787F', blank:'#8E96A3', literal:'#7C8594', untyped:'#8A93A0', inferred:'#B07CFF' };
// Optional: individuals coloured by the class they belong to (the legend has the switch). Remembered in this browser.
let COLOR_BY_TYPE = false;
try { COLOR_BY_TYPE = localStorage.getItem('ontodesk.colorByType') === '1'; } catch (_) { /* no storage */ }
const PALETTE = ['#5B8FF9', '#F6903D', '#3CC9A7', '#B37FEB', '#5AD8E6', '#7C8CF8', '#9BD35B', '#F28CB1', '#2FB8A8', '#C99A6B', '#6FA8FF', '#EF6F6C'];
const KIND_LABEL = { class:'Class', individual:'Individual', property:'Property', ontology:'Ontology', blank:'Blank node', meta:'Vocabulary term' };

/* ---------- utils ---------- */
const $ = s => document.querySelector(s);
const escHtml = s => s.replace(/[&<>"]/g, c => ({ '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;' }[c]));
const escRe = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const trunc = (s, n) => (s.length > n ? s.slice(0, n - 1) + '…' : s);
function parseHex(hex) {
  let v = hex.trim().replace('#', '');
  if (v.length === 3) v = v.split('').map(c => c + c).join('');
  return [parseInt(v.slice(0, 2), 16), parseInt(v.slice(2, 4), 16), parseInt(v.slice(4, 6), 16)];
}
const rgba = (hex, a) => { const [r, g, b] = parseHex(hex); return `rgba(${r},${g},${b},${a})`; };
function shade(hex, f) {
  const [r, g, b] = parseHex(hex);
  const m = x => Math.round(f < 0 ? x * (1 + f) : x + (255 - x) * f);
  return '#' + [m(r), m(g), m(b)].map(x => x.toString(16).padStart(2, '0')).join('');
}
function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k === 'class') el.className = v;
    // onclick, onmousedown, …: a function is attached as a listener (as an attribute it would be dead text)
    else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? '' : v);
  }
  for (const c of kids.flat(Infinity)) {
    if (c == null || c === false) continue;
    el.append(c.nodeType ? c : document.createTextNode(String(c)));
  }
  return el;
}
function toast(msg, isErr) {
  const t = $('#toast');
  t.textContent = msg; t.className = 'toast' + (isErr ? ' err' : ''); t.hidden = false;
  clearTimeout(toast._t); toast._t = setTimeout(() => { t.hidden = true; }, isErr ? 10000 : 4200);
}
function readTheme() {
  const cs = getComputedStyle(document.documentElement);
  const g = n => cs.getPropertyValue(n).trim();
  return { canvas:g('--canvas'), ink:g('--ink'), muted:g('--muted'), edge:g('--edge'), glow:g('--glow'), surface:g('--surface') };
}
let T = readTheme();
const fmtDate = iso => { try { return new Date(iso).toLocaleString(undefined, { dateStyle:'medium', timeStyle:'short' }); } catch (_) { return iso; } };
const fmtSize = n => (n < 1024 ? n + ' B' : n < 1048576 ? (n / 1024).toFixed(0) + ' KB' : (n / 1048576).toFixed(1) + ' MB');

async function api(path, opts) {
  // the server only accepts changes that carry this header (so other web pages can't post edits)
  if (opts && opts.method && opts.method !== 'GET') opts = { ...opts, headers: { 'X-OntoDesk': '1', ...(opts.headers || {}) } };
  const res = await fetch(path, opts);
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`, data = null;
    try { data = await res.json(); if (data && data.detail) msg = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail); } catch (_) { /* not JSON */ }
    const err = new Error(msg);
    err.status = res.status; err.code = data && data.code; err.data = data;
    throw err;
  }
  return res.status === 204 ? null : res.json();
}

/* ---------- Turtle syntax highlighting (display only) ---------- */
const TOKEN_RE = /(#[^\n]*)|("""[\s\S]*?"""|'''[\s\S]*?'''|"(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*')|(<[^<>"\s]*>)|(@[A-Za-z]+(?:-[A-Za-z0-9]+)*|\^\^)|(_:[\w.\-]*\w)|((?:[A-Za-z][\w.\-]*)?:(?:[\w\-.:%]|\\.)*[\w\-:%]|(?:[A-Za-z][\w.\-]*)?:)|(\b(?:a|true|false)\b)|(-?\b\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\b)/g;
function highlightTtl(text) {
  let out = '', last = 0, m;
  TOKEN_RE.lastIndex = 0;
  while ((m = TOKEN_RE.exec(text))) {
    out += escHtml(text.slice(last, m.index));
    const cls = m[1] ? 'c' : m[2] ? 's' : m[3] ? 'i' : m[4] ? 'k' : m[5] ? 'n' : m[6] ? 'p' : m[7] ? 'k' : 'n';
    out += `<span class="t-${cls}">${escHtml(m[0])}</span>`;
    last = m.index + m[0].length;
    if (!m[0].length) TOKEN_RE.lastIndex++;
  }
  return out + escHtml(text.slice(last));
}

/* ---------- state ---------- */
let FILES = [];
let S = null;
let network = null, nodesDS = null, edgesDS = null;
const nodeBase = new Map(), nodeCol = new Map(), edgeBase = new Map();
const sources = new Map();
let SRC = { fid: null, chunkEls: [], hl: [], nav: [], navPos: -1 };

/* ---------- lookups ---------- */
function info(k) {
  return (S && (S.nodes.get(k) || S.refs.get(k) || S.preds.get(k))) || { id: k, kind: 'meta', display: k, local: k.replace(/^.*[#\/]/, '') || k };
}
const displayName = k => info(k).display;
const localName = k => info(k).local;
function colorOf(n) {
  switch (n.kind) {
    case 'class': return C.class;
    case 'property': return C.prop;
    case 'ontology': return C.ont;
    case 'blank': return C.blank;
    case 'individual': return COLOR_BY_TYPE ? (S.typeColor.get(n.primaryType) || C.untyped) : C.individual;
    default: return C.untyped;
  }
}
function nodeLabel(n, mode) {
  if (n.kind === 'blank') return '';
  return trunc(mode === 'label' ? (n.label || n.local) : n.local, 30);
}
function nodeTitle(n) {
  const lines = n.expr ? [n.expr, n.display] : [n.display];
  lines.push((KIND_LABEL[n.kind] || n.kind) + (n.kind === 'individual' && n.primaryType ? ' · ' + displayName(n.primaryType) : '') + (n.external ? ' · external' : ''));
  if (n.label) lines.push('“' + n.label + '”');
  if (n.definition) lines.push(trunc(n.definition, 220));
  return lines.join('\n');
}
