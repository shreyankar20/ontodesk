// The left panel: class and property trees, the individuals list, and the right panel's tabs.
'use strict';

/* ---------- ontology browser: class / property trees, individuals list ---------- */
const BR_ROW_CAP = 3000;
function brText(id) {
  const n = S.nodes.get(id);
  if (!n) return localName(id);
  return $('#optLabelMode').value === 'label' ? (n.label || n.local) : n.local;
}
const propFlavor = n => (n.types.includes(DATA_PROP) ? 'data' : n.types.includes(ANNOT_PROP) && !n.types.includes(OBJ_PROP) ? 'annot' : 'object');
function buildHierarchy(memberIds, edgePred) {
  const members = new Set(memberIds), kids = new Map(), parents = new Map();
  for (const e of S.edges) {
    if (e.pred !== edgePred || e.from === e.to) continue;
    if (!members.has(e.from) || !members.has(e.to)) continue;
    if (!kids.has(e.to)) kids.set(e.to, []);
    kids.get(e.to).push(e.from);
    if (!parents.has(e.from)) parents.set(e.from, []);
    parents.get(e.from).push(e.to);
  }
  const roots = memberIds.filter(id => !parents.has(id));
  // Members only reachable through a cycle (e.g. A ⊑ B ⊑ A with no other parent) have a parent but
  // no root above them; promote one member per such group to a root so they still show up.
  const reached = new Set(), stack = [...roots];
  while (stack.length) { const x = stack.pop(); if (reached.has(x)) continue; reached.add(x); (kids.get(x) || []).forEach(k => stack.push(k)); }
  for (const id of [...memberIds].sort()) {
    if (reached.has(id)) continue;
    roots.push(id);
    const st = [id];
    while (st.length) { const x = st.pop(); if (reached.has(x)) continue; reached.add(x); (kids.get(x) || []).forEach(k => st.push(k)); }
  }
  return { roots, kids, parents };
}
function buildTrees() {
  const classes = [...S.nodes.values()].filter(n => n.kind === 'class').map(n => n.id);
  const ch = buildHierarchy(classes, SUBCLASS);
  // classes declared directly under owl:Thing sit at the root alongside parentless ones
  const classRoots = [...new Set([...ch.roots.filter(id => id !== OWL_THING), ...(ch.kids.get(OWL_THING) || [])])];
  const props = [...S.nodes.values()].filter(n => n.kind === 'property');
  const byFlavor = f => props.filter(n => propFlavor(n) === f).map(n => n.id);
  const op = buildHierarchy(byFlavor('object'), SUBPROP);
  const dp = buildHierarchy(byFlavor('data'), SUBPROP);
  const ap = buildHierarchy(byFlavor('annot'), SUBPROP);
  S.instCount = new Map();
  for (const e of S.edges) if (e.isType) S.instCount.set(e.to, (S.instCount.get(e.to) || 0) + 1);
  S.tree = {
    classes: { groups: [{ label: 'owl:Thing', roots: classRoots, h: ch }], count: classes.length, noun: 'classes' },
    objprops: { groups: [{ label: 'owl:topObjectProperty', roots: op.roots, h: op }], count: byFlavor('object').length, noun: 'object properties' },
    dataprops: { groups: [{ label: 'owl:topDataProperty', roots: dp.roots, h: dp }, ...(ap.roots.length ? [{ label: 'annotation properties', roots: ap.roots, h: ap }] : [])],
      count: byFlavor('data').length + byFlavor('annot').length, noun: 'data / annotation properties' }
  };
  S.brOpen = new Set(['g:0', 'g:1']);
  if (classes.length <= 80) for (const id of ch.kids.keys()) S.brOpen.add(id);
  S.brSel = null;
}
function tabOf(id) {
  const n = S.nodes.get(id);
  if (!n) return null;
  if (n.kind === 'class') return 'classes';
  if (n.kind === 'property') return propFlavor(n) === 'object' ? 'objprops' : 'dataprops';
  if (n.kind === 'individual') return 'individuals';
  return null;
}
function treeRow(id, depth, hasKids, open, count) {
  const n = S.nodes.get(id);
  const tw = h('button', { class: 'tw' + (hasKids ? '' : ' leaf'), type: 'button', tabindex: '-1', 'aria-label': open ? 'Collapse' : 'Expand' }, hasKids ? (open ? '▾' : '▸') : '');
  return h('div', { class: 'tr-row' + (S.brSel === id ? ' sel' : ''), role: 'treeitem', tabindex: '0', 'data-id': id, 'data-open': id,
      'aria-expanded': hasKids ? String(open) : null, title: n ? [n.display, n.label, n.definition && trunc(n.definition, 160)].filter(Boolean).join('\n') : id,
      style: `padding-left:${6 + depth * 14}px` },
    tw, n ? swatchFor(n) : null, h('span', { class: 'tr-name' }, brText(id)),
    count ? h('span', { class: 'tr-count' }, count.toLocaleString()) : null);
}
function renderTreeTab(spec, filter) {
  const rows = [];
  let truncated = false;
  const match = id => brText(id).toLowerCase().includes(filter) || S.nodes.get(id).display.toLowerCase().includes(filter);
  const sortKids = ids => sortByName([...ids], brText);
  spec.groups.forEach((g, gi) => {
    const gid = 'g:' + gi;
    let keep = null;
    if (filter) {
      keep = new Set();
      const all = new Set(g.roots); for (const [p, ks] of g.h.kids) { all.add(p); ks.forEach(k => all.add(k)); }
      const addUp = (id, guard = 0) => { if (keep.has(id) || guard > 50) return; keep.add(id); (g.h.parents.get(id) || []).forEach(p => addUp(p, guard + 1)); };
      for (const id of all) if (S.nodes.has(id) && match(id)) addUp(id);
      if (!keep.size) return;
    }
    const groupOpen = filter ? true : S.brOpen.has(gid);
    rows.push(h('div', { class: 'tr-row virtual', 'data-open': gid, role: 'treeitem', 'aria-expanded': String(groupOpen), style: 'padding-left:6px' },
      h('button', { class: 'tw', type: 'button', tabindex: '-1' }, groupOpen ? '▾' : '▸'), h('span', { class: 'tr-name' }, g.label),
      g.roots.length ? null : h('span', { class: 'tr-count' }, 'empty')));
    if (!groupOpen) return;
    const path = new Set();
    const walk = (id, depth) => {
      if (rows.length >= BR_ROW_CAP) { truncated = true; return; }
      if (path.has(id) || (keep && !keep.has(id)) || !S.nodes.has(id)) return;
      const kids = sortKids(g.h.kids.get(id) || []).filter(k => !keep || keep.has(k));
      const open = filter ? true : S.brOpen.has(id);
      const n = S.nodes.get(id);
      rows.push(treeRow(id, depth, kids.length > 0, open, n.kind === 'class' ? S.instCount.get(id) : n.uses));
      if (open && kids.length) { path.add(id); kids.forEach(k => walk(k, depth + 1)); path.delete(id); }
    };
    sortKids(g.roots).forEach(r => walk(r, 1));
  });
  return { rows, truncated };
}
function renderIndividualsTab(filter) {
  const cls = $('#brClassFilter').value;
  let list = [...S.nodes.values()].filter(n => n.kind === 'individual');
  if (cls) list = list.filter(n => n.types.includes(cls));
  if (filter) list = list.filter(n => brText(n.id).toLowerCase().includes(filter) || n.display.toLowerCase().includes(filter));
  list = sortByName(list, n => brText(n.id));
  return { rows: list.slice(0, BR_ROW_CAP).map(n => treeRow(n.id, 0, false, false, null)), truncated: list.length > BR_ROW_CAP, total: list.length };
}
function renderBrowser() {
  const body = $('#brBody'), foot = $('#brFoot');
  if (!S) { body.replaceChildren(h('div', { class: 'br-empty' }, 'Open a file to browse its classes, properties and individuals.')); foot.textContent = ''; return; }
  const tab = S.brTab, filter = $('#brFilter').value.trim().toLowerCase();
  document.querySelectorAll('.br-tabs button').forEach(b => { const on = b.dataset.tab === tab; b.classList.toggle('active', on); b.setAttribute('aria-selected', String(on)); });
  $('#brClassFilter').hidden = tab !== 'individuals';
  const res = tab === 'individuals' ? renderIndividualsTab(filter) : renderTreeTab(S.tree[tab], filter);
  const scroll = body.scrollTop;
  body.replaceChildren(...(res.rows.length ? res.rows : [h('div', { class: 'br-empty' }, filter ? 'Nothing matches the filter.' : 'Nothing of this kind in the open file(s).')]));
  if (res.truncated) body.append(h('div', { class: 'br-empty' }, `Showing the first ${BR_ROW_CAP.toLocaleString()}. Type in the filter to narrow the list.`));
  body.scrollTop = scroll;
  if (tab === 'individuals') foot.textContent = `${res.total.toLocaleString()} individual${res.total === 1 ? '' : 's'}` + ($('#brClassFilter').value ? ' of ' + displayName($('#brClassFilter').value) : '');
  else foot.textContent = `${S.tree[tab].count.toLocaleString()} ${S.tree[tab].noun}` + (tab === 'classes' ? ` · numbers = instances` : ' · numbers = uses');
}
function populateClassFilter() {
  // count every type an individual has (the filter matches any of them), not only its primary type
  const counts = new Map();
  for (const n of S.nodes.values()) {
    if (n.kind !== 'individual') continue;
    for (const t of n.types) if (!t.startsWith('http://www.w3.org/2002/07/owl#')) counts.set(t, (counts.get(t) || 0) + 1);
  }
  const opts = [...counts].sort((a, b) => b[1] - a[1] || COLL.compare(displayName(a[0]), displayName(b[0])));
  $('#brClassFilter').replaceChildren(h('option', { value: '' }, 'All classes'),
    ...opts.map(([t, c]) => h('option', { value: t }, `${displayName(t)}  (${c.toLocaleString()})`)));
}
function syncBrowserSelection(id) {
  if (!S || !S.tree) return;
  S.brSel = id;
  const body = $('#brBody');
  body.querySelectorAll('.tr-row.sel').forEach(r => r.classList.remove('sel'));
  let row = body.querySelector(`.tr-row[data-id="${CSS.escape(id)}"]`);
  if (!row && tabOf(id) === S.brTab && S.brTab !== 'individuals') {
    // open the ancestors so the item becomes visible in the tree
    S.tree[S.brTab].groups.forEach((g, gi) => {
      if (!g.h.parents.has(id) && !g.roots.includes(id)) return;
      S.brOpen.add('g:' + gi);
      const up = (x, guard = 0) => (g.h.parents.get(x) || []).forEach(p => { if (guard < 50) { S.brOpen.add(p); up(p, guard + 1); } });
      up(id);
    });
    renderBrowser();
    row = body.querySelector(`.tr-row[data-id="${CSS.escape(id)}"]`);
  }
  if (row) { row.classList.add('sel'); row.scrollIntoView({ block: 'nearest' }); }
}
function setBrowserOpen(open) {
  $('#workspace').classList.toggle('no-browser', !open);
  $('#browserBtn').classList.toggle('on', open);
  $('#browserBtn').setAttribute('aria-pressed', String(open));
  try { localStorage.setItem('rdfv.browser', open ? '1' : '0'); } catch (_) { /* storage unavailable */ }
  if (network) setTimeout(() => network.redraw(), 0);
}

/* entity neighbourhood, capped by the expand limit (used by browser clicks) */
function computeNeighbourhood(id) {
  const N = getLimit(), warm = new Set(), hot = new Set(), keys = [];
  const shown = x => S.mode !== 'explore' || S.visible.has(x);
  for (const key of groupKeys(id)) {
    const entries = groupEntries(id, key).filter(en => kindVisible(en.other));
    if (!entries.length) continue;
    const ordered = [...entries.filter(en => shown(en.other)), ...entries.filter(en => !shown(en.other))];
    const seen = new Set();
    for (const en of ordered) {
      if (seen.size >= N) break;
      if (seen.has(en.other)) continue;
      seen.add(en.other); warm.add(en.other); hot.add(en.e.id);
    }
    keys.push(key);
  }
  const n = S.nodes.get(id);
  const limitTo = new Set(warm);
  let refCap = null;
  if (n && n.kind === 'property') {
    // the property's actual uses: N subject-object pairs joined by this property
    const uses = S.edges.filter(e => (e.pred === id || e.inversePred === id) && kindVisible(e.from) && kindVisible(e.to));
    const ordered = [...uses.filter(e => shown(e.from) && shown(e.to)), ...uses.filter(e => !(shown(e.from) && shown(e.to)))];
    for (const e of ordered.slice(0, N)) { warm.add(e.from); warm.add(e.to); hot.add(e.id); limitTo.add(e.from); limitTo.add(e.to); }
    if (!uses.length) refCap = N; // datatype/annotation property: its uses are literal values, so cap the source blocks instead
  }
  return { warm: [...warm], hotEdges: [...hot], keys, limitTo: refCap != null ? null : limitTo, refCap };
}
function revealNeighbourhood(id, nb) {
  if (!S.visible.has(id) && kindVisible(id)) { S.visible.add(id); S.manual.add(id); syncGraph(); }
  const added = S.addedBy.get(id) || new Set(), newly = [];
  for (const w of nb.warm) if (!S.visible.has(w) && kindVisible(w)) { S.visible.add(w); added.add(w); newly.push(w); }
  nb.hotEdges.forEach(eid => S.viaEdge.add(eid));
  S.addedBy.set(id, added);
  if (!S.exp.has(id)) S.exp.set(id, new Set());
  nb.keys.forEach(k => S.exp.get(id).add(k));
  syncGraph(ringAround(id, newly));
}
async function focusEntity(id) {
  if (!S || !S.nodes.has(id)) return;
  const nb = computeNeighbourhood(id);
  if (S.mode === 'explore') revealNeighbourhood(id, nb);
  await selectNode(id, { focus: true, nb });
}

/* ---------- right panel tabs ---------- */
let RTAB = 'inspector';
function showRTab(tab) {
  // big files: have the server prepare the query graph while the user is still typing
  if (tab === 'sparql' && S && !S.sparqlWarm) {
    S.sparqlWarm = true;
    fetch('/api/sparql/warm', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ files: S.fileIds }) }).catch(() => {});
  }
  document.querySelectorAll('.rp-tabs button').forEach(b => { const on = b.dataset.rtab === tab; b.classList.toggle('active', on); b.setAttribute('aria-selected', String(on)); });
  $('#details').hidden = tab !== 'inspector';
  $('#sparqlPane').hidden = tab !== 'sparql';
  $('#qualityPane').hidden = tab !== 'quality';
  RTAB = tab;
  if (tab === 'quality' && S && !S.quality && !S.qualityLoading) loadQuality();
}
