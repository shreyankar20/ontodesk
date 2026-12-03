// The SPARQL tab.
'use strict';

/* ---------- SPARQL ---------- */
const SPARQL_EXAMPLES = [
  ['Classes with instance counts', 'SELECT ?class (COUNT(?instance) AS ?instances)\nWHERE {\n  ?class a owl:Class .\n  OPTIONAL { ?instance a ?class }\n}\nGROUP BY ?class\nORDER BY DESC(?instances)'],
  ['Object properties with domain and range', 'SELECT ?property ?domain ?range\nWHERE {\n  ?property a owl:ObjectProperty .\n  OPTIONAL { ?property rdfs:domain ?domain }\n  OPTIONAL { ?property rdfs:range ?range }\n}\nORDER BY ?property'],
  ['Classes and properties without a definition', 'SELECT ?term ?kind\nWHERE {\n  VALUES ?kind { owl:Class owl:ObjectProperty owl:DatatypeProperty }\n  ?term a ?kind .\n  FILTER NOT EXISTS { ?term skos:definition ?definition }\n}\nORDER BY ?kind ?term'],
  ['Search labels for a word', 'SELECT ?resource ?label\nWHERE {\n  ?resource rdfs:label ?label .\n  FILTER(CONTAINS(LCASE(STR(?label)), "company"))\n}\nORDER BY ?label\nLIMIT 100'],
  ['Pairs joined by an object property', 'SELECT ?subject ?property ?object\nWHERE {\n  ?property a owl:ObjectProperty .\n  ?subject ?property ?object .\n}\nLIMIT 100'],
  ['Triples per predicate', 'SELECT ?predicate (COUNT(*) AS ?triples)\nWHERE { ?s ?predicate ?o }\nGROUP BY ?predicate\nORDER BY DESC(?triples)'],
  ['Is this triple in the data? (ASK)', 'ASK { ?class a owl:Class }'],
  ['Everything about the selected node', null]
];
function initSparql() {
  $('#sqExamples').replaceChildren(h('option', { value: '' }, 'Example queries…'),
    ...SPARQL_EXAMPLES.map((ex, i) => h('option', { value: String(i) }, ex[0])));
  if (!$('#sqText').value) $('#sqText').value = SPARQL_EXAMPLES[0][1];
}
function selectedNodeQuery() {
  const key = S && S.selected && S.selected.type === 'node' ? S.selected.key : null;
  if (!key || key.startsWith('_:')) return null;
  return `SELECT ?direction ?property ?value\nWHERE {\n  { <${key}> ?property ?value . BIND("out" AS ?direction) }\n  UNION\n  { ?value ?property <${key}> . BIND("in" AS ?direction) }\n}\nORDER BY ?direction ?property\nLIMIT 500`;
}
let sqLast = null;
async function runSparql() {
  if (!S) { toast('Open a file first.'); return; }
  const query = $('#sqText').value.trim();
  if (!query) return;
  const limit = Math.min(10000, Math.max(1, parseInt($('#sqLimit').value, 10) || 1000));
  $('#sqLimit').value = limit;
  $('#sqResults').replaceChildren(h('p', { class: 'loading' }, 'Running…'));
  $('#sqRun').disabled = true;
  const view = S;  // results for a file the user has since closed must not appear
  try {
    // the open files, or the graph engine (the model together with the instance data loaded into it)
    const onData = $('#sqTarget').value === 'data';
    const res = await api(onData ? '/api/data/sparql' : '/api/sparql', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(onData ? { query, limit } : { files: S.fileIds, query, limit }) });
    if (S !== view) return;
    sqLast = res;
    renderSparqlResults(sqLast);
  } catch (err) {
    if (S !== view) return;
    sqLast = null;
    $('#sqResults').replaceChildren(h('div', { class: 'sq-err' }, err.message));
  } finally { $('#sqRun').disabled = false; }
}
function sqCell(c) {
  if (!c) return h('span', { class: 'nil' }, '—');
  if (c.t === 'lit') {
    return h('span', { class: 'lit' }, c.v,
      c.lang ? h('span', { class: 'tag' }, '@' + c.lang) : null,
      !c.lang && c.dt && c.dt !== 'xsd:string' ? h('span', { class: 'tag' }, c.dt) : null);
  }
  if (S.nodes.has(c.v)) return nodeChip(c.v, { keepTab: true });
  return h('code', { title: c.v }, c.d);
}
function sqResultKeys(res) {
  const keys = new Set();
  for (const row of res.rows || []) for (const c of row) if (c && c.t !== 'lit' && S.nodes.has(c.v)) keys.add(c.v);
  return [...keys];
}
function sqToCsv(res) {
  const esc = v => (/[",\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v);
  return [res.vars.map(esc).join(','), ...res.rows.map(r => r.map(c => esc(c ? c.v : '')).join(','))].join('\n');
}
function showKeysInGraph(keys, label) {
  if (!keys.length) { toast('No result values are nodes in the graph.'); return; }
  const capped = keys.slice(0, 300);
  if (S.mode === 'explore') {
    let changed = false;
    for (const k of capped) if (!S.visible.has(k) && kindVisible(k)) { S.visible.add(k); S.manual.add(k); changed = true; }
    if (changed) syncGraph();
  }
  highlightGroup(capped, label + (keys.length > capped.length ? ` (first ${capped.length} of ${keys.length})` : ''));
}
function renderSparqlResults(res) {
  const out = $('#sqResults');
  if (res.type === 'ask') {
    out.replaceChildren(h('div', { class: 'sq-bar' }, h('span', {}, 'ASK result · ', res.ms, ' ms')),
      h('div', { class: 'sq-ask', style: `color:var(${res.value ? '--good' : '--danger'})` }, res.value ? 'true' : 'false'));
    return;
  }
  const keys = sqResultKeys(res);
  const copy = h('button', { class: 'btn', type: 'button' }, 'Copy CSV');
  copy.addEventListener('click', () => {
    const csv = sqToCsv(res);
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(csv).then(() => toast('Copied ' + res.rows.length + ' rows as CSV.'), () => toast('Copy was blocked by the browser.', true));
    else toast('Copy is not available in this browser.', true);
  });
  const bar = h('div', { class: 'sq-bar' },
    h('span', {}, h('b', {}, res.rows.length.toLocaleString()), ` ${res.type === 'graph' ? 'triple' : 'row'}${res.rows.length === 1 ? '' : 's'}`,
      res.truncated ? ' (max rows reached)' : '', ` · ${res.ms} ms`),
    h('span', { class: 'spacer' }),
    keys.length ? h('button', { class: 'btn', type: 'button', onclick: () => showKeysInGraph(keys, 'nodes from the query results') }, `Show ${keys.length.toLocaleString()} in graph`) : null,
    res.rows.length ? copy : null);
  if (!res.rows.length) { out.replaceChildren(bar, h('p', { class: 'hint' }, 'No results.')); return; }
  const thead = h('thead', {}, h('tr', {}, h('th', {}, '#'), res.vars.map(v => h('th', {}, '?' + v))));
  const tbody = h('tbody', {});
  const shown = res.rows.slice(0, 2000);
  shown.forEach((row, i) => tbody.append(h('tr', {}, h('td', { class: 'num' }, i + 1), row.map(c => h('td', {}, sqCell(c))))));
  out.replaceChildren(...[bar, h('div', { class: 'sq-wrap' }, h('table', { class: 'sq' }, thead, tbody)),
    res.rows.length > shown.length ? h('p', { class: 'hint' }, `Showing the first ${shown.length.toLocaleString()} rows; Copy CSV includes all ${res.rows.length.toLocaleString()}.`) : null].filter(Boolean));
}
