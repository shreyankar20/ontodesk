// The Inspector: everything known about the selected term.
'use strict';

/* ---------- inspector ---------- */
function swatchFor(n) {
  const shape = n.kind === 'class' ? 'hex' : n.kind === 'property' ? 'dia' : n.kind === 'ontology' ? 'star' : 'dot';
  return h('span', { class: 'sw ' + shape + (n.external ? ' ext' : ''), style: `background:${colorOf(n)}` });
}
const kindBadge = n => h('span', { class: 'badge' }, swatchFor(n), KIND_LABEL[n.kind] || n.kind);
function nodeChip(k, opts = {}) {
  const n = info(k);
  if (n.kind === 'meta') return h('span', { class: 'chip static', title: k }, h('span', { class: 't' }, n.display));
  // anonymous class expressions read as "hasBank some Bank" rather than a blank-node id
  return h('button', { class: 'chip' + (n.expr ? ' expr' : ''), type: 'button', title: (n.expr ? n.expr + '\n' + n.display : (n.label ? n.label + '\n' : '') + k), onclick: () => selectNode(k, { focus: true, keepTab: !!opts.keepTab }) },
    swatchFor(n), h('span', { class: 't' }, n.expr || n.display));
}
function litNode(l) {
  const el = h('span', { class: 'lit' }, l.v,
    l.lang ? h('span', { class: 'tag' }, '@' + l.lang) : null,
    !l.lang && l.dt && l.dt !== q('xsd:string') ? h('span', { class: 'tag' }, displayName(l.dt)) : null);
  if (l.p) OntoDesk.hooks.literal.forEach(fn => fn(l, el));   // the editor adds its edit / remove controls here
  return el;
}
// Sections fold when their heading is clicked; which ones are folded is remembered in this browser.
const FOLD_KEY = 'ontodesk.foldedSections';
function foldedSections() { try { return new Set(JSON.parse(localStorage.getItem(FOLD_KEY) || '[]')); } catch (_) { return new Set(); } }
// opts.key: stable name of the section (default: its title). opts.empty: the section has nothing to show yet;
// it is then only visible when something (the editor) puts an action into its heading.
function sectionBox(title, count, kids, opts = {}) {
  const key = opts.key || title;
  const body = h('div', { class: 'sec-body' }, kids);
  const toggle = h('button', { class: 'sec-t', type: 'button', title: 'Show or hide this section' },
    h('span', { class: 'car', 'aria-hidden': 'true' }), title, count != null ? h('span', { class: 'cnt' }, '· ' + count) : null);
  const sec = h('section', { class: 'd-sec' + (opts.empty ? ' sec-empty' : ''), 'data-sec': key }, h('h3', {}, toggle, h('span', { class: 'sec-actions' })), body);
  const paint = folded => { sec.classList.toggle('folded', folded); toggle.setAttribute('aria-expanded', String(!folded)); };
  paint(foldedSections().has(key));
  toggle.addEventListener('click', () => {
    const set = foldedSections(), folded = !sec.classList.contains('folded');
    if (folded) set.add(key); else set.delete(key);
    try { localStorage.setItem(FOLD_KEY, JSON.stringify([...set])); } catch (_) { /* folding still works for this visit */ }
    paint(folded);
  });
  return sec;
}
function section(title, count, ...content) {
  const kids = content.flat(Infinity).filter(Boolean);
  // an empty fragment, not null: Element.append(null) would print the text "null"
  if (!kids.length) return document.createDocumentFragment();
  return sectionBox(title, count, kids);
}
const kv = (label, sub, ...value) => h('div', { class: 'kv' }, h('div', { class: 'k' }, label, sub ? h('small', {}, sub) : null), h('div', { class: 'v' }, value));
function capChips(keys, max = 30, opts = {}) {
  const wrap = h('div', { class: 'chips' });
  // reveal in batches: appending tens of thousands of chips at once would freeze the tab
  const STEP = 200;
  let shown = 0;
  const reveal = n => {
    keys.slice(shown, shown + n).forEach(k => wrap.append(opts.make ? opts.make(k) : nodeChip(k, opts)));
    shown = Math.min(keys.length, shown + n);
    if (shown < keys.length) {
      const rest = keys.length - shown;
      const more = h('button', { class: 'more', type: 'button', onclick: () => { more.remove(); reveal(STEP); } },
        rest > STEP ? `+${STEP} more (${rest.toLocaleString()} left)` : `show all ${keys.length.toLocaleString()}`);
      wrap.append(more);
    }
  };
  reveal(max);
  return wrap;
}
function copyBtn(text) {
  const b = h('button', { class: 'icon-btn', type: 'button', title: 'Copy full IRI' }, 'Copy IRI');
  b.addEventListener('click', () => {
    const done = () => { b.textContent = 'Copied'; setTimeout(() => { b.textContent = 'Copy IRI'; }, 1200); };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(done, () => toast(text));
    else toast(text);
  });
  return b;
}
const litsOf = (d, p) => d.lits.filter(l => l.p === p);
const OWL_DEPRECATED = q('owl:deprecated'), NAMED_IND = q('owl:NamedIndividual');
const isDeprecated = d => !!d.lits && d.lits.some(l => l.p === OWL_DEPRECATED && /^(true|1)$/i.test(String(l.v).trim()));
// Punning: a class that is also typed as an individual, either explicitly (owl:NamedIndividual)
// or by being rdf:type of a user-defined class (e.g. `:Seller a owl:Class, :PartyRole`).
const isPunnedClass = d => d.kind === 'class' && !!d.types &&
  d.types.some(t => t === NAMED_IND || (!t.startsWith('http://www.w3.org/') && info(t).kind === 'class'));
// Object/datatype properties make a statement about the subject itself; annotation properties
// (and unknown external predicates) are just metadata, so they don't make a class-level claim.
const PROP_OBJ = q('owl:ObjectProperty'), PROP_DATA = q('owl:DatatypeProperty');
const isFactPredicate = p => { const t = info(p).types || []; return t.includes(PROP_OBJ) || t.includes(PROP_DATA); };
const classLevelNote = d => h('p', { class: 'd-note' },
  `These triples have the class itself as subject, so in OWL they describe ${d.display} as one thing (punning), not its instances. ` +
  `To say “every ${d.label || d.local} has …”, use the property’s rdfs:domain/rdfs:range or an owl:Restriction.`);
function headerBlock(n, key, tools) {
  return h('div', {},
    h('div', { class: 'd-kind' }, kindBadge(n),
      n.kind === 'individual' && n.primaryType ? h('span', { class: 'badge mono' }, displayName(n.primaryType)) : null,
      isDeprecated(n) ? h('span', { class: 'badge danger', title: 'Marked owl:deprecated true' }, 'deprecated') : null,
      isPunnedClass(n) ? h('span', { class: 'badge warn', title: 'Also typed as an individual (' + n.types.filter(t => t === NAMED_IND || info(t).kind === 'class').map(displayName).join(', ') + '): OWL punning, so statements about it can describe the class itself, not its instances' }, 'class used as individual') : null,
      n.external ? h('span', { class: 'badge' }, 'external · not defined in these files') : null,
      S.drawn.has(key) ? null : h('span', { class: 'badge' }, 'hidden in graph')),
    h('h2', { class: 'd-title' }, n.label || n.expr || n.local),
    h('div', { class: 'd-iri' }, h('code', {}, n.display), tools || key.startsWith('_:') ? null : copyBtn(key)),
    key.startsWith('_:') || n.display === '<' + key + '>' ? null : h('div', { class: 'd-full' }, key),
    tools || null);
}
function renderDetailsStub(key) {
  const el = $('#details');
  el.replaceChildren(headerBlock(info(key), key), h('p', { class: 'loading' }, 'Loading details…'));
  el.scrollTop = 0;
}
// What a relation means in plain words; the technical name is shown small beside it.
const REL_WORDS = {
  [q('rdf:type')]: 'is a',
  [q('rdfs:subClassOf')]: 'is a kind of',
  [q('owl:equivalentClass')]: 'is the same as',
  [q('owl:disjointWith')]: 'never overlaps with',
  [q('rdfs:domain')]: 'is used on',
  [q('rdfs:range')]: 'has values of',
  [q('owl:inverseOf')]: 'is the reverse of',
  [q('rdfs:subPropertyOf')]: 'is a special case of',
  [q('owl:equivalentProperty')]: 'is the same as',
  [q('rdfs:seeAlso')]: 'see also',
  [q('rdfs:isDefinedBy')]: 'is defined by'
};
// The same relations read from the other end: what other terms say about this one.
const USED_WORDS = {
  [q('rdfs:subClassOf')]: 'Kinds of this',
  [q('rdf:type')]: 'Instances',
  [q('rdfs:domain')]: 'Properties used on this',
  [q('rdfs:range')]: 'Properties whose values are this',
  [q('rdfs:subPropertyOf')]: 'Special cases of this',
  [q('owl:inverseOf')]: 'Reverse of',
  [q('owl:equivalentClass')]: 'Same as',
  [q('owl:equivalentProperty')]: 'Same as',
  [q('owl:disjointWith')]: 'Never overlaps with'
};
const LIST_SHOWN = 8;        // longer lists are cut here, with a "show all" link
function groupBy(list, key) {
  const g = new Map();
  for (const x of list) { if (!g.has(x[key])) g.set(x[key], []); g.get(x[key]).push(x); }
  return g;
}
// known relations first, in the order of `words`; the rest by size
function orderGroups(groups, words) {
  const known = Object.keys(words);
  return [...groups.entries()].sort((a, b) => {
    const ia = known.indexOf(a[0]), ib = known.indexOf(b[0]);
    if (ia >= 0 || ib >= 0) return (ia < 0 ? 999 : ia) - (ib < 0 ? 999 : ib);
    return b[1].length - a[1].length;
  });
}
// For a class: each property that starts from it (with what it points to), then each that points to it (with
// where it starts). One row per property: [this] → property → target, or source → property → [this].
function classRelationships(d) {
  const ends = (prop, pred) => S.edges.filter(e => e.from === prop && e.pred === pred).map(e => e.to);
  const here = () => h('span', { class: 'ship-here', title: d.display }, 'this class');
  const from = [...new Set(d.in.filter(x => x.p === DOMAIN).map(x => x.s))];
  const to = [...new Set(d.in.filter(x => x.p === RANGE).map(x => x.s))].filter(p => !from.includes(p));
  const byName = (a, b) => info(a).local.localeCompare(info(b).local);
  // a property holding a value points to a kind of value, which is not a term in the graph
  const holdsValue = p => ((S.nodes.get(p) || {}).types || []).some(t => t.endsWith('#DatatypeProperty'));
  const chips = (keys, p) => (keys.length ? keys.map(k => nodeChip(k)) : [h('span', { class: 'hint' }, p && holdsValue(p) ? 'a value' : 'not stated')]);
  // The property on a line of its own; under it one line for where it starts and one for what it points to.
  // Nothing depends on where the text wraps, so it reads the same in a narrow panel and with several classes.
  const row = (p, start, end) => h('div', { class: 'ship' },
    h('div', { class: 'ship-p' }, nodeChip(p)),
    h('div', { class: 'ship-ends' },
      h('span', { class: 'ship-k' }, 'from'), h('span', { class: 'ship-v' }, start),
      h('span', { class: 'ship-k' }, 'to'), h('span', { class: 'ship-v' }, end)));
  return [
    ...from.sort(byName).map(p => row(p, here(), chips(ends(p, RANGE), p))),
    ...to.sort(byName).map(p => row(p, chips(ends(p, DOMAIN)), here()))];
}
// a long list of rows: the first few, then a link that shows the rest
function capRows(rows, shown) {
  if (rows.length <= shown) return rows;
  const rest = h('div', { class: 'ship-rest', hidden: true }, rows.slice(shown));
  const more = h('button', { class: 'more', type: 'button' }, `show all ${rows.length}`);
  more.addEventListener('click', () => { rest.hidden = false; more.remove(); });
  return [...rows.slice(0, shown), rest, more];
}
function relHead(p, count, words) {
  const pi = info(p), known = pi.kind !== 'meta';
  const tech = h('span', { class: 'p' + (known ? ' link' : ''), title: [pi.display, pi.label, pi.definition].filter(Boolean).join('\n'),
    onclick: known ? () => selectNode(p, { focus: S.drawn.has(p) }) : null }, pi.display);
  return h('div', { class: 'rel-p' },
    words ? h('span', { class: 'w' }, words) : null, tech,
    !words && pi.label ? h('span', {}, '“' + pi.label + '”') : null,
    count > 1 ? h('span', { class: 'n' }, count) : null);
}
function renderDetails(d) {
  const el = $('#details');
  OntoDesk.current = d;
  const fileName = fid => (S.files.find(f => f.id === fid) || {}).name || fid;
  const blank = d.id.startsWith('_:');

  // 1. header, with everything you can do with the term in one row
  const tools = h('div', { class: 'd-tools' },
    blank ? null : copyBtn(d.id),
    d.definedIn.map(fid => h('button', { class: 'icon-btn', type: 'button', title: 'Jump to the lines of this term in the Turtle text',
      onclick: () => showInSource(d.id, [fid], { scroll: true, force: fid }) }, 'Show in source' + (S.files.length > 1 ? ' · ' + fileName(fid) : ''))),
    S.drawn.has(d.id) ? h('button', { class: 'icon-btn', type: 'button', title: 'Bring this node to the middle of the graph',
      onclick: () => network.focus(d.id, { scale: Math.max(1, network.getScale()), animation: glide(400) }) }, 'Center') : null,
    exploreButtons(d));
  el.replaceChildren(headerBlock(d, d.id, tools));
  if (!d.definedIn.length) el.append(h('p', { class: 'hint d-where' }, blank ? 'Anonymous node: the block it is written in could not be located.' : 'Not defined in the open file(s); only referenced.'));
  el.scrollTop = 0;

  // 2. definition
  el.append(section('Definition', null, litsOf(d, SKOS_DEF).map(l => {
    const row = h('p', { class: 'd-def' }, l.v, l.lang ? h('span', { class: 'tag' }, '@' + l.lang) : null);
    OntoDesk.hooks.literal.forEach(fn => fn(l, row));
    return row;
  })));

  // 3. values: labels, other text, data values
  const valueRows = [];
  const shownLit = new Set([SKOS_DEF]);
  for (const p of SKOS_LIT) {
    if (p === SKOS_DEF) continue;
    shownLit.add(p);
    for (const l of litsOf(d, p)) valueRows.push(kv(SKOS_LIT_NAMES[p.slice(NS.skos.length)], displayName(p), litNode(l)));
  }
  for (const l of d.lits) if (ANNOT_NAMES[l.p] && !shownLit.has(l.p)) valueRows.push(kv(ANNOT_NAMES[l.p], displayName(l.p), litNode(l)));
  Object.keys(ANNOT_NAMES).forEach(p => shownLit.add(p));
  let classLevel = false;
  for (const l of d.lits) {
    if (shownLit.has(l.p)) continue;
    const pi = info(l.p);
    valueRows.push(kv(pi.label || pi.local, pi.display, litNode(l)));
    if (d.kind === 'class' && isFactPredicate(l.p)) classLevel = true;
  }
  if (!blank) el.append(sectionBox('Values', valueRows.length || null,
    valueRows.length ? [classLevel ? classLevelNote(d) : null, valueRows] : [h('p', { class: 'hint' }, 'No labels or other values yet.')],
    { key: 'values', empty: !valueRows.length }));

  // 4. relations: what this term says about itself, one group per relation
  const outGroups = orderGroups(groupBy(d.out, 'p'), REL_WORDS);
  const relRows = outGroups.map(([p, xs]) => {
    const also = new Map();
    for (const x of xs) if (x.alsoAs) also.set(x.alsoAs, (also.get(x.alsoAs) || 0) + 1);
    return h('div', { class: 'rel' }, relHead(p, xs.length, REL_WORDS[p]),
      capChips(xs.map(x => x.o), LIST_SHOWN, { make: k => {
        const wrap = h('span', { class: 'rchip' }, nodeChip(k));
        OntoDesk.hooks.relation.forEach(fn => fn(d, p, k, wrap));
        return wrap;
      } }),
      [...also].map(([ap, n]) => h('div', { class: 'rel-note' },
        ap === p ? `${n === xs.length ? 'Also' : n + ' also'} written in reverse (symmetric property)`
                 : [`${n === xs.length ? 'Also' : n + ' also'} written from the other side as `, h('code', {}, displayName(ap)), ' (owl:inverseOf), shown once here'])));
  });
  const classFacts = d.kind === 'class' && d.out.some(x => !REL_WORDS[x.p] && isFactPredicate(x.p));
  // A class's relationships with other classes are written on the properties (their domain and range), not on
  // the class. They are shown here all the same, because this is where one looks for them.
  const ships = d.kind === 'class' ? classRelationships(d) : [];
  if (ships.length) relRows.push(h('div', { class: 'rel' },
    h('div', { class: 'rel-p' }, h('span', { class: 'w' }, 'Relationships with other classes'), h('span', { class: 'n' }, ships.length)),
    capRows(ships, LIST_SHOWN)));
  if (!blank || relRows.length) el.append(sectionBox('Relations', (d.out.length + ships.length) || null,
    relRows.length ? [classFacts ? classLevelNote(d) : null, relRows] : [h('p', { class: 'hint' }, 'No relations to other terms yet.')],
    { key: 'relations', empty: !relRows.length }));

  // 5. used by: what other terms say about this one (written in those terms, so not edited here)
  const usedRows = [];
  if (d.kind === 'property') {
    const uses = d.uses || 0, objUses = d.objectUses != null ? d.objectUses : uses, litUses = uses - objUses;
    // only triples with a resource as object are edges; literal values never are
    usedRows.push(kv('Used in', null, `${uses.toLocaleString()} statement${uses === 1 ? '' : 's'}`,
      litUses > 0 ? h('span', { class: 'hint' }, ` (${litUses === uses ? 'all' : litUses.toLocaleString()} with text or data values)`) : null,
      objUses ? h('button', { class: 'more', type: 'button', onclick: () => highlightPredicate(d.id) }, 'highlight edges') : null));
  }
  if (d.memberOf && d.memberOf.length) usedRows.push(h('div', { class: 'rel' },
    h('div', { class: 'rel-p' }, h('span', { class: 'w' }, 'Listed in'), h('span', { class: 'n' }, d.memberOf.length)), capChips(d.memberOf, LIST_SHOWN)));
  // list membership is shown as "Listed in"; an incoming statement that only mirrors an outgoing one is shown once, above
  // (for a class, the properties that start from it or point to it are in Relations, above)
  const incoming = d.in.filter(x => x.p !== RDF_FIRST && !x.mirror && !(ships.length && (x.p === DOMAIN || x.p === RANGE)));
  for (const [p, xs] of orderGroups(groupBy(incoming, 'p'), USED_WORDS)) {
    const keys = xs.map(x => x.s);
    const head = USED_WORDS[p]
      ? h('div', { class: 'rel-p' }, h('span', { class: 'w' }, USED_WORDS[p]), h('span', { class: 'p' }, displayName(p)),
          p === RDF_TYPE ? h('button', { class: 'more', type: 'button', onclick: () => highlightGroup(keys, 'instances of ' + d.display) }, 'highlight all') : null,
          h('span', { class: 'n' }, keys.length.toLocaleString()))
      : relHead(p, keys.length, null);
    usedRows.push(h('div', { class: 'rel' }, head, capChips(keys, LIST_SHOWN),
      xs[0].inverse ? h('div', { class: 'rel-note' }, 'Read the other way (owl:inverseOf): this term ', h('code', {}, displayName(xs[0].inverse)), ' each of these') : null));
  }
  if (usedRows.length) el.append(sectionBox('Used by', incoming.length || null, usedRows, { key: 'usedby' }));

  // 6. how much of it is drawn
  if (S.mode === 'explore' && S.drawn.has(d.id)) {
    const groups = groupStatus(d.id), limit = getLimit();
    el.append(section('In the graph', null, groups.map(g => kv(g.label, null,
      h('span', {}, `${g.shown.toLocaleString()} of ${g.total.toLocaleString()} shown`),
      g.shown < g.total ? h('button', { class: 'more', type: 'button', onclick: () => revealGroup(d.id, g.key) }, `+ show ${Math.min(limit, g.total - g.shown)}`) : null))));
  }
  OntoDesk.hooks.details.forEach(fn => fn(d, el));
}
function renderEdgeDetails(e) {
  const el = $('#details');
  el.replaceChildren(); el.scrollTop = 0;
  const pi = info(e.pred);
  el.append(h('div', {},
    h('div', { class: 'd-kind' }, h('span', { class: 'badge' }, 'Relation'), e.inversePred ? h('span', { class: 'badge' }, 'with inverse') : null),
    h('h2', { class: 'd-title' }, pi.label || pi.local),
    h('div', { class: 'd-iri' }, h('code', {}, pi.display), copyBtn(e.pred))));
  if (pi.definition) el.append(section('Definition', null, h('p', { class: 'd-def' }, pi.definition)));
  const rows = [kv('Subject', null, nodeChip(e.from)), kv('Predicate', null, nodeChip(e.pred)), kv('Object', null, nodeChip(e.to))];
  if (e.inversePred) rows.push(kv('Also asserted as', null, h('code', {}, `${displayName(e.to)} ${displayName(e.inversePred)} ${displayName(e.from)}`)));
  el.append(section('Triple', null, rows));
  el.append(h('p', { class: 'hint', style: 'margin-top:14px' }, 'The source pane shows the subject’s block, where this triple is asserted.'));
}
function renderOverview() {
  const el = $('#details');
  el.replaceChildren(); el.scrollTop = 0;
  if (!S) { el.append(h('p', { class: 'hint' }, 'Open a Turtle file to begin.')); return; }
  const k = S.stats.kinds;
  el.append(h('div', {},
    h('div', { class: 'd-kind' }, h('span', { class: 'badge' }, S.files.length > 1 ? `${S.files.length} files merged` : 'File')),
    h('h2', { class: 'd-title' }, S.files.map(f => f.name).join(' + ')),
    h('div', { class: 'ov-grid' },
      h('div', { class: 'ov-cell' }, h('b', {}, S.stats.triples.toLocaleString()), h('span', {}, 'triples')),
      h('div', { class: 'ov-cell' }, h('b', {}, (k.class || 0).toLocaleString()), h('span', {}, 'classes')),
      h('div', { class: 'ov-cell' }, h('b', {}, (k.individual || 0).toLocaleString()), h('span', {}, 'individuals')),
      h('div', { class: 'ov-cell' }, h('b', {}, (k.property || 0).toLocaleString()), h('span', {}, 'properties')))));
  for (const n of S.nodes.values()) {
    if (n.kind !== 'ontology') continue;
    el.append(section('Ontology', null, h('div', {}, nodeChip(n.id)),
      n.label ? kv('Title', null, n.label) : null,
      n.definition ? h('p', { class: 'd-def', style: 'margin-top:8px' }, n.definition) : null));
  }
  if (S.mode === 'explore') {
    el.append(h('p', { class: 'd-def', style: 'margin-top:18px' },
      `Schema view: only classes, properties and the ontology are drawn. Right-click a node (or double-click it, or use Expand in its inspector) to bring in up to ${getLimit()} neighbours per relation (change this with "Expand … per relation" in the toolbar). Dashed "+ more" boxes reveal the next batch; Collapse hides them again. "Show everything" draws the whole file.`));
  }
  el.append(h('p', { class: 'hint', style: 'margin-top:18px' },
    'Click a node to see its SKOS description, types and relations; its block in the Turtle source lights up. Click a source block to jump to its node. Press / to search, Esc to clear.'));
}
