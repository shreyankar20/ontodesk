// Working with the graph: right-click menu, gathering neighbours, highlighting, selection.
'use strict';

/* ---------- right-click menu ---------- */
function hideCtx() { const m = $('#ctxMenu'); if (m && !m.hidden) { m.hidden = true; m.replaceChildren(); } }
function ctxItem(label, right, onClick, opts = {}) {
  const b = h('button', { type: 'button', role: 'menuitem', class: opts.primary ? 'primary' : null, disabled: opts.disabled || null, title: opts.title || null },
    h('span', { class: opts.mono ? 'rel-name' : null }, label), right ? h('span', { class: 'r' }, right) : null);
  b.addEventListener('click', e => { e.stopPropagation(); hideCtx(); onClick(); });
  return b;
}
function showCtx(id, pt) {
  if (!S) return;
  const m = $('#ctxMenu'), sid = String(id), items = [];
  if (sid.startsWith('more:')) {
    const rest = sid.slice(5), i = rest.indexOf(GSEP), x = rest.slice(0, i), key = rest.slice(i + 1);
    const hidden = groupStatus(x).find(g => g.key === key);
    const left = hidden ? hidden.total - hidden.shown : 0;
    items.push(h('div', { class: 'hd' }, displayName(x) + ' · ' + groupLabel(x, key)),
      ctxItem(`Show next ${Math.min(getLimit(), left)}`, `${left.toLocaleString()} hidden`, () => revealGroup(x, key), { primary: true }),
      ctxItem('Show all remaining', left > 300 ? 'may be slow' : null, () => { if (S.mode === 'explore') afterExpand(x, expandGroup(x, key, Infinity)); }));
  } else {
    const n = info(id);
    selectNode(id, { keepTab: true });  // right-click: keep SPARQL/Quality open if the user is there
    items.push(h('div', { class: 'hd', title: n.display }, n.display));
    if (S.mode === 'explore') {
      const groups = groupStatus(id);
      const hidden = groups.reduce((s, g) => s + g.total - g.shown, 0);
      items.push(ctxItem(S.exp.has(id) ? 'Expand more' : 'Expand', hidden ? `${Math.min(hidden, getLimit() * groups.filter(g => g.shown < g.total).length).toLocaleString()} of ${hidden.toLocaleString()} hidden` : 'nothing hidden',
        () => expandNode(id), { primary: true, disabled: !hidden }));
      if (groups.length) {
        items.push(h('div', { class: 'sub' }, 'Expand one relation'));
        for (const g of groups) {
          const left = g.total - g.shown;
          items.push(ctxItem(g.label, left ? `${g.shown}/${g.total} · +${Math.min(getLimit(), left)}` : `${g.shown}/${g.total} shown`,
            () => revealGroup(id, g.key), { mono: true, disabled: !left }));
        }
      }
      if (S.exp.has(id)) items.push(h('div', { class: 'sep' }), ctxItem('Collapse', 'hide what was expanded', () => collapseNode(id)));
    } else {
      items.push(ctxItem('Expand step by step', 'switch to schema view', () => setMode('explore'), { primary: true, title: 'Everything is drawn right now; schema view lets you expand nodes a batch at a time' }));
    }
    items.push(h('div', { class: 'sep' }),
      ctxItem('Center in graph', null, () => network.focus(id, { scale: Math.max(1, network.getScale()), animation: glide(400) })),
      ctxItem('Show in source', null, async () => { try { const d = await getDetail(id); showInSource(id, d.definedIn, { scroll: true }); } catch (_) { /* ignore */ } }));
  }
  m.replaceChildren(...items);
  m.hidden = false;
  const pane = m.parentElement.getBoundingClientRect();
  const w = m.offsetWidth, hgt = m.offsetHeight;
  m.style.left = Math.max(6, Math.min(pt.x + 4, pane.width - w - 6)) + 'px';
  m.style.top = Math.max(6, Math.min(pt.y + 4, pane.height - hgt - 6)) + 'px';
  const first = m.querySelector('button:not(:disabled)');
  if (first) first.focus({ preventScroll: true });
}

function exploreButtons(d) {
  if (!S || S.mode !== 'explore' || !S.drawn.has(d.id)) return null;
  const hidden = groupStatus(d.id).reduce((s, g) => s + g.total - g.shown, 0);
  return [
    hidden ? h('button', { class: 'btn primary', type: 'button', onclick: () => expandNode(d.id) },
      `${S.exp.has(d.id) ? 'Expand more' : 'Expand'} · ${hidden.toLocaleString()} hidden`) : null,
    S.exp.has(d.id) ? h('button', { class: 'btn', type: 'button', onclick: () => collapseNode(d.id) }, 'Collapse') : null
  ];
}


// Selecting a node puts its neighbours on a ring around it and fits the view to the group, in every file alike.
// The neighbours are only borrowed: they go back to their place when the selection moves on, so the layout does
// not drift with every click. At most MAX are moved, which keeps a click quick in a large graph.
const GATHER_MAX = 90;
// The library's own call to move a node asks for a redraw of the whole graph for every node moved; thirty
// neighbours meant thirty redraws, which is what made a click drag in a large file. The place is set on the node
// itself and the graph is drawn once, by `quietDraw`.
function placeNode(id, x, y) {
  const n = network.body.nodes[id];
  if (n) { n.x = x; n.y = y; }
}
function restoreMovedNow(except = null) {
  if (!S || !S.moved || !network) return;
  const stay = except instanceof Set ? except : new Set(except == null ? [] : [String(except)]);
  const here = network.getPositions();
  for (const [id, p] of [...S.moved]) {
    if (stay.has(String(id))) continue;               // the node now selected stays under the pointer; it returns later
    if (here[id]) placeNode(id, p.x, p.y);
    S.moved.delete(id);
  }
}
function restoreMoved() { return moving(() => quietDraw(() => restoreMovedNow())); }
function gatherNeighbours(key, hub) { return moving(() => quietDraw(() => gatherNeighboursNow(key, hub))); }
function gatherNeighboursNow(key, hub = null) {
  if (!network || !nodesDS.get(key)) return false;
  // Stepping from a node (the hub) to one of its neighbours keeps the hub's other neighbours lit. They stay where
  // they were gathered, around the hub: sent home they could lie far across the graph, at the end of long lines.
  const stay = new Set([String(key)]);
  const withHub = hub != null && String(hub) !== String(key) && !!nodesDS.get(hub);
  if (withHub) { stay.add(String(hub)); for (const n of network.getConnectedNodes(hub)) stay.add(String(n)); }
  restoreMovedNow(stay);
  const ids = [...new Set(network.getConnectedNodes(key).map(String))].filter(id => !id.startsWith('lit:') && !stay.has(id));
  const hubAt = withHub ? network.getPositions([hub])[hub] : null;
  if (!ids.length) {
    if (!withHub) return false;
    network.fit({ nodes: [key, hub], minZoomLevel: 0.62, maxZoomLevel: 1.1, animation: glide(450) });
    return true;
  }
  const pos = network.getPositions([key, ...ids]);
  const c = pos[key];
  if (!c) return false;
  const dist = id => (pos[id] ? Math.hypot(pos[id].x - c.x, pos[id].y - c.y) : 0);
  const all = ids.filter(id => pos[id]).sort((a, b) => dist(a) - dist(b)).slice(0, GATHER_MAX);
  if (!all.length) return false;
  const byAngle = all.map(id => [Math.atan2(pos[id].y - c.y, pos[id].x - c.x), id]).sort((a, b) => a[0] - b[0]);
  // room for each name along the ring; two alternating radii keep neighbouring names apart
  if (!S.moved) S.moved = new Map();
  const n = byAngle.length;
  if (hubAt) {
    // beside a hub: the new neighbours fan out on the side away from it, clear of the hub's own ring
    const out = Math.atan2(c.y - hubAt.y, c.x - hubAt.x), arc = Math.min(Math.PI * 1.15, Math.max(0.6, n * 0.34));
    const radius = Math.max(170, Math.min(430, (n * 52) / arc));
    byAngle.forEach(([, id], i) => {
      const a = n === 1 ? out : out - arc / 2 + (i / (n - 1)) * arc;
      const r = radius + (n < 6 ? 0 : (i % 2) * 64);
      if (!S.moved.has(id)) S.moved.set(id, { x: pos[id].x, y: pos[id].y });
      placeNode(id, c.x + Math.cos(a) * r, c.y + Math.sin(a) * r);
    });
    network.fit({ nodes: [key, hub, ...all], minZoomLevel: 0.5, maxZoomLevel: 1.1, animation: glide(450) });
    return true;
  }
  const radius = Math.max(190, Math.min(430, (n * 52) / (2 * Math.PI)));
  const step = (Math.PI * 2) / n;
  byAngle.forEach(([angle, id], i) => {
    // few nodes: keep the direction each came from; many: spread them evenly so they do not pile up
    const a = n < 6 ? angle : -Math.PI + i * step;
    const r = radius + (n < 6 ? 0 : (i % 2) * 64);
    if (!S.moved.has(id)) S.moved.set(id, { x: pos[id].x, y: pos[id].y });
    placeNode(id, c.x + Math.cos(a) * r, c.y + Math.sin(a) * r);
  });
  network.fit({ nodes: [key, ...all], minZoomLevel: 0.62, maxZoomLevel: 1.1, animation: glide(450) });
  return true;
}

/* ---------- glow / highlight ---------- */
// glow: a halo is the slowest thing to draw, so a large selection shows its members without one
function nodeStyle(id, level, glow = true) {
  const b = nodeBase.get(id), col = nodeCol.get(id);
  if (!b) return null;
  if (level === 3) {       // the selected node
    return { id, label: b.label, color: { background: b.color.background, border: T.ink, highlight: b.color.background, hover: b.color.background }, borderWidth: 3, size: b.size * 1.18,
      shadow: { enabled: true, color: rgba(T.glow, 0.7), size: 26, x: 0, y: 0 }, font: { ...b.font, size: b.font.size + 1.5, color: T.ink } };
  }
  if (level === 2) return { id, label: b.label, color: b.color, borderWidth: b.borderWidth, size: b.size, shadow: { enabled: glow, color: rgba(col, 0.55), size: 14, x: 0, y: 0 }, font: { ...b.font, color: T.ink } };
  if (level === 1) return { id, label: b.label, color: b.color, borderWidth: b.borderWidth, size: b.size, shadow: { enabled: glow, color: rgba(col, 0.35), size: 8, x: 0, y: 0 }, font: { ...b.font, color: T.ink } };
  if (level === 0.5) {
    // context: the node the user stepped out from and its other neighbours. Kept readable and easy to click,
    // without the halo of the selection, so the next sibling can be picked without going back.
    const f = { background: rgba(col, 0.62), border: T.canvas };
    return { id, label: b.label, color: { ...f, highlight: f, hover: { background: b.color.background, border: T.ink } }, borderWidth: b.borderWidth, size: b.size, shadow: { enabled: false },
      font: { ...b.font, color: rgba(T.ink, 0.72) } };
  }
  if (level === 0) {       // not part of the selection: a faint shape, no label, so the selected group reads cleanly
    const f = { background: rgba(col, 0.13), border: rgba(col, 0) };
    return { id, label: '', color: { ...f, highlight: f, hover: f }, borderWidth: b.borderWidth, size: b.size, shadow: { enabled: false }, font: { ...b.font } };
  }
  return { id, label: b.label, color: b.color, borderWidth: b.borderWidth, size: b.size, shadow: { enabled: false }, font: { ...b.font } };
}
// A highlighted edge keeps the colour of what it connects, so the kinds stay apart around a selected node:
// instances (type) in the colour of individuals, properties (domain, range) in the colour of properties,
// the class hierarchy in the colour of classes, and every other relation in the highlight colour.
function edgeKindColor(pred) {
  if (pred === RDF_TYPE) return C.individual;
  if (pred === DOMAIN || pred === RANGE || pred === SUBPROP || pred === INVERSE) return C.prop;
  if (pred === SUBCLASS || pred === EQCLASS) return C.class;
  return T.glow;
}
function edgeStyle(id, level) {
  const b = edgeBase.get(id);
  if (!b) return null;
  if (level === 1) {       // an edge of the selected node: brought out in the colour of its kind, its name shown
    const c = edgeKindColor(b.pred);
    return { id, color: { color: c, highlight: c, hover: c, inherit: false }, width: 2, label: b.fullLabel,
      font: { ...b.font, size: 10.5, color: T.ink, background: rgba(T.canvas, 0.92) }, shadow: { enabled: false } };
  }
  if (level === 0.5) {
    const f = rgba(T.edge, 0.65);
    return { id, color: { color: f, highlight: f, hover: f, inherit: false }, width: b.width, label: readOpts().labels ? b.fullLabel : '', shadow: { enabled: false },
      font: { ...b.font, color: rgba(T.ink, 0.6) } };
  }
  if (level === 0) {
    const f = rgba(T.edge, 0.1);
    return { id, color: { color: f, highlight: f, hover: f, inherit: false }, width: 1, label: '', shadow: { enabled: false }, font: { ...b.font } };
  }
  return { id, color: b.color, width: b.width, label: readOpts().labels ? b.fullLabel : '', shadow: { enabled: false }, font: { ...b.font } };
}
// What each node and edge was last drawn as. Going from one term to the next only touches the items whose
// look changes; restyling every item on every click is what makes a large graph stall.
const STYLED = { n: new Map(), e: new Map() };
function forgetStyles() { STYLED.n.clear(); STYLED.e.clear(); }
function applyHighlight(centers, opts = {}) { return quietDraw(() => applyHighlightNow(centers, opts)); }
function applyHighlightNow(centers, { neighbors = true, hotEdges = [], warmNodes = [], context = [], contextEdges = [], onlyChanged = false } = {}) {
  const hot = new Set(centers), warm = new Set(warmNodes), hotE = new Set(hotEdges);
  const ctx = new Set(context.map(String)), ctxE = new Set(contextEdges);
  if (neighbors) for (const id of centers) {
    if (!nodesDS.get(id)) continue;
    for (const e of network.getConnectedEdges(id)) hotE.add(e);
    for (const n of network.getConnectedNodes(id)) warm.add(n);
  }
  for (const eid of hotEdges) { const e = edgesDS.get(eid); if (e) { warm.add(e.from); warm.add(e.to); } }
  // A definition is written through unnamed nodes (a restriction, a list of classes): what hangs on them is part
  // of what the selected term says, so the chain is lit to its end and not only its first link.
  if (centers.length <= 25) {
    const blank = id => String(id).startsWith('_:');
    const queue = [...hot, ...warm].filter(blank);
    for (let budget = 150; queue.length && budget > 0; budget--) {
      const b = queue.pop();
      if (!nodesDS.get(b)) continue;
      for (const eid of network.getConnectedEdges(b)) {
        if (/^(le|pe):/.test(String(eid))) continue;
        const e = edgesDS.get(eid), other = e.from === b ? e.to : e.from;
        hotE.add(eid);
        if (!hot.has(other) && !warm.has(other)) { warm.add(other); if (blank(other)) queue.push(other); }
      }
    }
  }
  // inferred links (drawn by the reasoner): one that touches the selection lights the term at its other end too
  const inferred = [];
  edgesDS.forEach(e => {
    if (!String(e.id).startsWith('le:inf:')) return;
    const on = hot.has(e.from) || hot.has(e.to);
    if (on) { warm.add(e.from); warm.add(e.to); }
    const c = on ? C.inferred : rgba(C.inferred, 0.22);
    inferred.push({ id: e.id, color: { color: c, highlight: c, hover: c, inherit: false }, label: on ? 'subClassOf (inferred)' : '' });
  });
  const centerLevel = centers.length <= 25 ? 3 : 2;
  const glow = hot.size + warm.size <= 30;
  const nu = [];
  if (!onlyChanged) forgetStyles();
  nodesDS.forEach(n => {
    if (String(n.id).startsWith('lit:')) return;
    const level = hot.has(n.id) ? centerLevel : warm.has(n.id) ? 1 : ctx.has(String(n.id)) ? 0.5 : 0;
    const look = level + (glow ? 'g' : '');
    if (STYLED.n.get(n.id) === look) return;
    const s = nodeStyle(n.id, level, glow);
    if (s) { nu.push(s); STYLED.n.set(n.id, look); }
  });
  if (nu.length) nodesDS.update(nu);
  const eu = [];
  edgesDS.forEach(e => {
    if (String(e.id).startsWith('le:')) return;
    const level = hotE.has(e.id) ? 1 : ctxE.has(e.id) ? 0.5 : 0;
    if (STYLED.e.get(e.id) === level) return;
    const s = edgeStyle(e.id, level);
    if (s) { eu.push(s); STYLED.e.set(e.id, level); }
  });
  if (eu.length || inferred.length) edgesDS.update([...eu, ...inferred]);
}
function resetStyles() { return quietDraw(resetStylesNow); }
function resetStylesNow() {
  if (!nodesDS) return;
  forgetStyles();
  const nu = []; nodesDS.forEach(n => { const s = nodeStyle(n.id, -1); if (s) nu.push(s); }); nodesDS.update(nu);
  const eu = []; edgesDS.forEach(e => {
    if (String(e.id).startsWith('le:inf:')) { eu.push({ id: e.id, color: { color: C.inferred, highlight: C.inferred, hover: C.inferred, inherit: false }, label: 'subClassOf (inferred)' }); return; }
    const s = edgeStyle(e.id, -1); if (s) eu.push(s);
  }); edgesDS.update(eu);
}
function removeSatellites() { return quietDraw(removeSatellitesNow); }
function removeSatellitesNow() {
  if (!nodesDS || !S) return;
  if (S.satE.length) edgesDS.remove(S.satE);
  if (S.sat.length) nodesDS.remove(S.sat);
  S.sat = []; S.satE = [];
}
function addSatellites(d) { return quietDraw(() => addSatellitesNow(d)); }
function addSatellitesNow(d) {
  removeSatellitesNow();
  if (!$('#optLits').checked || !nodesDS.get(d.id) || !d.lits.length) return;
  const pos = network.getPositions([d.id])[d.id] || { x: 0, y: 0 };
  const items = d.lits.slice(0, 40);
  items.forEach((l, i) => {
    const a = (i / items.length) * Math.PI * 2 - Math.PI / 2;
    const id = 'lit:' + i, eid = 'le:' + i;
    nodesDS.add({ id, label: trunc(l.v.replace(/\s+/g, ' '), 38), title: l.v + (l.lang ? '  @' + l.lang : '') + (l.dt && !l.lang ? '  ^^' + displayName(l.dt) : ''),
      shape: 'box', x: pos.x + Math.cos(a) * 170, y: pos.y + Math.sin(a) * 170, margin: 6, borderWidth: 1, widthConstraint: { maximum: 190 },
      color: { background: T.surface, border: C.literal, highlight: { background: T.surface, border: C.literal }, hover: { background: T.surface, border: C.literal } },
      font: { color: T.ink, size: 10, face: 'JetBrains Mono, monospace' } });
    edgesDS.add({ id: eid, from: d.id, to: id, label: localName(l.p), dashes: [2, 3], length: 150,
      color: { color: C.literal, highlight: C.literal, hover: C.literal, inherit: false }, arrows: { to: { enabled: true, scaleFactor: 0.4 } },
      font: { size: 9, color: T.muted, strokeWidth: 3, strokeColor: T.canvas, face: 'JetBrains Mono, monospace' } });
    S.sat.push(id); S.satE.push(eid);
  });
}

/* ---------- selection ---------- */
async function getDetail(key) {
  if (S.details.has(key)) return S.details.get(key);
  const d = await api(`/api/node?files=${S.fileIds.join(',')}&iri=${encodeURIComponent(key)}`);
  for (const [k, v] of Object.entries(d.refs)) if (!S.nodes.has(k) && !S.refs.has(k)) S.refs.set(k, v);
  S.details.set(key, d);
  return d;
}
function highlightSelection(sel, onlyChanged = false) {
  if (!sel || sel.type !== 'node' || !nodesDS.get(sel.key)) return false;
  // the node this one was reached from, with its other neighbours, stays visible (see selectNode)
  const hub = sel.hub && nodesDS.get(sel.hub) ? { context: [sel.hub, ...network.getConnectedNodes(sel.hub)], contextEdges: network.getConnectedEdges(sel.hub) } : {};
  if (sel.nb) applyHighlight([sel.key], { neighbors: false, warmNodes: sel.nb.warm, hotEdges: sel.nb.hotEdges.filter(id => edgesDS.get(id)), ...hub, onlyChanged });
  else applyHighlight([sel.key], { ...hub, onlyChanged });
  return true;
}
async function selectNode(key, { focus = false, fromSource = false, nb = null, keepTab = false } = {}) {
  if (!S) return;
  if (!keepTab) showRTab('inspector');
  const token = ++S.token;
  if (S.mode === 'explore' && S.nodes.has(key) && !S.visible.has(key) && kindVisible(key)) {
    // bring a hidden node (search result, chip in the inspector) into the schema view
    S.visible.add(key); S.manual.add(key);
    syncGraph();
  }
  // Stepping from a node to one of its neighbours keeps that first node as the "hub": its other neighbours stay
  // visible, so the user can go from one to the next without returning to the hub first. Moving between two
  // neighbours of the hub keeps the same hub; selecting the hub itself, or an unrelated node, ends it.
  let hub = null;
  const prev = S.selected;
  if (nodesDS && nodesDS.get(key) && prev && prev.type === 'node') {
    const linked = (a, b) => !!nodesDS.get(a) && network.getConnectedNodes(a).some(n => String(n) === String(b));
    if (prev.hub && prev.hub !== key && linked(prev.hub, key)) hub = prev.hub;
    else if (prev.key !== key && linked(prev.key, key)) hub = prev.key;
  }
  S.selected = { type: 'node', key, nb, hub };
  const drawn = nodesDS && nodesDS.get(key);
  removeSatellites();
  if (drawn) {
    const gathered = gatherNeighbours(key, hub);  // neighbours on a ring around it, the view fitted to them
    highlightSelection(S.selected, true);
    if (!gathered && focus) {
      const around = nb ? nb.warm.filter(id => nodesDS.get(id)) : [];
      if (around.length) network.fit({ nodes: [key, ...around], maxZoomLevel: 1.15, animation: glide(500) });
      else network.focus(key, { scale: Math.max(network.getScale(), 0.85), animation: glide(450) });
    }
  } else { restoreMoved(); resetStyles(); }
  syncBrowserSelection(key);
  renderDetailsStub(key);
  let d;
  try { d = await getDetail(key); }
  catch (err) {
    if (S && token === S.token) {
      $('#details').replaceChildren(headerBlock(info(key), key),
        h('p', { class: 'hint' }, 'Could not load details: ' + err.message + (key.startsWith('_:') ? ' Blank nodes get new ids when the server restarts; reopen the file.' : '')));
    }
    return;
  }
  if (!S || token !== S.token) return;
  if (drawn) addSatellites(d);
  renderDetails(d);
  // Turtle: only reference blocks of the neighbours actually being shown, not every block that mentions the node
  let limitTo = null, refCap = null;
  if (nb && nb.limitTo) { limitTo = nb.limitTo; refCap = nb.refCap || null; }
  else if (drawn) limitTo = new Set(network.getConnectedNodes(key).map(String));
  else refCap = getLimit();
  await showInSource(key, d.definedIn, { scroll: !fromSource, token, limitTo, refCap });
}
async function selectEdge(eid) {
  const e = edgesDS.get(eid);
  if (!e || String(eid).startsWith('le:') || String(eid).startsWith('pe:')) return;
  const token = ++S.token;
  S.selected = { type: 'edge', id: eid };
  removeSatellites(); restoreMoved();
  applyHighlight([e.from, e.to], { neighbors: false, hotEdges: [eid] });
  renderEdgeDetails(e);
  try {
    const d = await getDetail(e.from);
    if (token === S.token) await showInSource(e.from, d.definedIn, { scroll: true, token });
  } catch (_) { /* source highlight is best-effort for edges */ }
}
function clearSelection() {
  if (!S) return;
  S.token++; S.selected = null;
  removeSatellites(); restoreMoved(); resetStyles();
  renderOverview();
  clearSourceHighlight();
}
function highlightGroup(keys, label) {
  const drawn = keys.filter(k => nodesDS.get(k));
  if (!drawn.length) {
    toast(S.mode === 'explore' ? 'Not on screen yet. Expand their class to bring them in.' : 'Not drawn at the moment.');
    return;
  }
  S.token++; removeSatellites(); restoreMoved();
  applyHighlight(drawn, { neighbors: drawn.length <= 25 });
  if (drawn.length > 1) network.fit({ nodes: drawn, animation: glide(450) });
  toast(`Highlighted ${drawn.length} ${label}. Click empty canvas to clear.`);
}
function highlightPredicate(p) {
  const ids = edgesDS.getIds({ filter: e => e.pred === p || e.inversePred === p });
  if (!ids.length) { toast('No drawn edge uses this property.'); return; }
  S.token++; removeSatellites();
  applyHighlight(nodesDS.get(p) ? [p] : [], { neighbors: false, hotEdges: ids });
  toast(`Highlighted ${ids.length} edge${ids.length === 1 ? '' : 's'} using ${displayName(p)}.`);
}
