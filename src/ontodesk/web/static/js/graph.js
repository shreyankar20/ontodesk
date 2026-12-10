// Building the graph on the canvas, and the schema view with expand / collapse.
'use strict';

/* ---------- graph construction ---------- */
function readOpts() {
  return { typeEdges: $('#optType').checked, labels: $('#optLabels').checked, physics: false, labelMode: $('#optLabelMode').value };
}
function computeGraph(opt) {
  const vis = k => S.kinds[k] !== false;
  const kindOf = k => (S.nodes.get(k) || {}).kind;
  const explore = S.mode === 'explore';
  const inView = id => !explore || S.visible.has(id);
  // in schema/explore view, an rdf:type edge is kept when it is the link that brought a node in (e.g. a class's instances)
  const edges = S.edges.filter(e => vis(kindOf(e.from)) && vis(kindOf(e.to)) && inView(e.from) && inView(e.to)
    && (!e.isType || opt.typeEdges || (explore && S.viaEdge.has(e.id))));
  const degree = new Map(), endpoints = new Set();
  for (const e of edges) {
    degree.set(e.from, (degree.get(e.from) || 0) + 1); degree.set(e.to, (degree.get(e.to) || 0) + 1);
    endpoints.add(e.from); endpoints.add(e.to);
  }
  const nodes = [];
  if (explore) {
    for (const id of S.visible) { const n = S.nodes.get(id); if (n && vis(n.kind)) nodes.push(id); }
  } else {
    for (const n of S.nodes.values()) {
      if (!vis(n.kind)) continue;
      if (n.kind === 'blank' ? endpoints.has(n.id) : (n.isSubject || endpoints.has(n.id))) nodes.push(n.id);
    }
  }
  return { nodes, edges, degree };
}
// How much drawing the graph on screen can afford. Every pan or zoom redraws all nodes and edges, so larger
// graphs give up the costly decorations (curves, dashes, label outlines) and hide edges while they move.
let DRAW = { hideEdges: false, straight: false, solid: false, plain: false, hover: true };
function drawBudget(nodes, edges) {
  return { hideEdges: edges > 150, straight: edges > 300, solid: edges > 900, plain: nodes > 700 || edges > 900, hover: edges <= 300 };
}
// With the layout frozen, the graph library redraws the whole graph at once after every single change: each
// batch of restyled items, and each node that is moved. Selecting a term makes dozens of such changes, which
// in a large graph froze the page for seconds. Changes made inside `fn` are drawn together, once.
// (The two events are the library's own switch for this; it has no public call for it.)
function quietDraw(fn) {
  const net = network;
  if (!net || !net.body || !net.body.emitter) return fn();
  net.body.emitter.emit('_blockRedraw');
  try { return fn(); }
  finally {
    // after the library's own deferred redraws for these changes have come and gone
    setTimeout(() => {
      if (net !== network) return;
      net.body.emitter.emit('_allowRedraw');
      net.redraw();
    }, 0);
  }
}
// Motion. The view glides to its target and moved nodes travel to their place, as long as the graph is drawn fast
// enough for that to be smooth. Every animated frame is timed: when frames come too slowly (a heavy graph, a slow
// computer), the move is finished at once and this view moves without animation from then on. So it never drags.
const SLOW_FRAME_MS = 45, MOVE_MS = 240;
let CAMERA = null;              // while the view glides: { last, slow, frames }
let MOTION = null;              // while nodes travel: { end() }
function motionOk() {
  return !!(S && !S.heavy && network && nodesDS && nodesDS.length <= 1500 && !(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches));
}
function tooSlow() {
  if (S) S.heavy = true;
  if (network && network.view && 'easingTime' in network.view) network.view.easingTime = 1;      // the library's own counter of a glide: at 1 it is over
  CAMERA = null;
  endMotion();
}
function glide(ms) {
  if (!motionOk()) return false;
  const duration = Math.min(ms || 280, 280);
  CAMERA = { last: 0, slow: 0, frames: 0 };
  return { duration, easingFunction: 'easeInOutCubic' };
}
// called for every frame the graph draws: times the frames of a glide
function watchFrame() {
  if (!CAMERA) return;
  // The library moves the view a fixed step per frame, so slow frames stretch a glide far beyond its time: that is
  // the dragging to prevent. The first frame is not counted (it follows the work of the click itself).
  const now = performance.now();
  if (++CAMERA.frames > 90) { CAMERA = null; return; }          // no glide lasts that long: the end was not reported
  if (CAMERA.last && now - CAMERA.last > SLOW_FRAME_MS && ++CAMERA.slow >= 2) { tooSlow(); return; }
  CAMERA.last = now;
}
function endMotion() { if (MOTION) MOTION.end(); }
// Run something that puts nodes in new places, and let them travel there instead of jumping. What `fn` does is
// unchanged and complete when it returns (the places are final for everything that reads them); only what is
// shown runs from the old places to the new ones.
function moving(fn) {
  endMotion();
  if (!motionOk()) return fn();
  const net = network, before = net.getPositions();
  const out = fn();
  if (net !== network) return out;
  const after = net.getPositions(), list = [];
  for (const id in after) {
    const a = after[id], b = before[id];
    if (b && (Math.abs(a.x - b.x) > 0.5 || Math.abs(a.y - b.y) > 0.5)) list.push({ id, fx: b.x, fy: b.y, tx: a.x, ty: a.y });
  }
  if (!list.length || list.length > 140) return out;
  const put = (id, x, y) => { const n = net.body.nodes[id]; if (n) { n.x = x; n.y = y; } };
  for (const m of list) put(m.id, m.fx, m.fy);
  const t0 = performance.now();
  let last = 0, slow = 0;
  const mine = MOTION = { end() { if (MOTION !== mine) return; MOTION = null; if (net !== network) return; for (const m of list) put(m.id, m.tx, m.ty); net.redraw(); } };
  const step = now => {
    if (MOTION !== mine || net !== network) return;
    if (last && now - last > SLOW_FRAME_MS && ++slow >= 2) { tooSlow(); return; }
    last = now;
    const k = Math.min(1, (now - t0) / MOVE_MS), e = k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2;
    for (const m of list) put(m.id, m.fx + (m.tx - m.fx) * e, m.fy + (m.ty - m.fy) * e);
    if (k >= 1) { MOTION = null; net.redraw(); return; }
    if (!CAMERA) net.redraw();                       // a gliding view draws every frame by itself
    requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
  return out;
}

// ---------- the layout is kept: a file opens in the shape it was left in ----------
let layoutTimer = null;
function keepLayoutSoon() { clearTimeout(layoutTimer); layoutTimer = setTimeout(keepLayout, 900); }
function keepLayout() {
  if (!S || !network || !nodesDS) return;
  endMotion();
  const here = network.getPositions(), positions = {};
  let n = 0;
  for (const id of S.drawn) {
    const p = (S.moved && S.moved.get(id)) || here[id];          // a neighbour borrowed onto a ring is kept at its own place
    if (p && Number.isFinite(p.x) && Number.isFinite(p.y)) { positions[id] = [Math.round(p.x * 10) / 10, Math.round(p.y * 10) / 10]; n++; }
  }
  if (!n || n > 6000) return;
  S.savedLayout = { ...(S.savedLayout || {}), ...positions };
  api('/api/layout', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ files: S.fileIds, positions }) }).catch(() => { /* not kept this time: the layout is computed again next time */ });
}
async function arrangeAgain() {
  if (!S) return;
  clearTimeout(layoutTimer);
  S.savedLayout = null;
  try { await api('/api/layout?files=' + S.fileIds.map(encodeURIComponent).join(','), { method: 'DELETE' }); } catch (_) { /* nothing was kept */ }
  S.token++; S.selected = null;
  renderGraph(false); renderOverview(); clearSourceHighlight();
}
// Expanding and collapsing change the graph without building it again: keep the canvas settings in step.
// (Dashes and label outlines are part of each item and follow at the next full redraw.)
function tuneDrawing() {
  if (!network || !edgesDS) return;
  const next = drawBudget(nodesDS.length, edgesDS.length);
  if (next.hideEdges === DRAW.hideEdges && next.straight === DRAW.straight && next.hover === DRAW.hover) return;
  DRAW = { ...DRAW, hideEdges: next.hideEdges, straight: next.straight, hover: next.hover };
  network.setOptions(canvasOptions());
}
function canvasOptions() {
  return {
    // hover: the pointer is tested against every node and edge on each mouse move; tooltips do not need it
    interaction: { hover: DRAW.hover, tooltipDelay: 180, hideEdgesOnDrag: DRAW.hideEdges, hideEdgesOnZoom: DRAW.hideEdges, keyboard: false },
    // a label is not drawn while it is too small on screen to be read (the library's own limit is 4px)
    nodes: { chosen: false, scaling: { label: { drawThreshold: DRAW.straight ? 7 : 5 } } },
    edges: { chosen: false, scaling: { label: { drawThreshold: DRAW.straight ? 8 : 5 } },
      smooth: DRAW.straight ? false : { enabled: true, type: 'continuous', roundness: 0.35 } },
  };
}
const MARK = { added: '#2EA043', changed: '#E3A008', unsaved: '#4C8DF6' };
const MARK_TEXT = { added: 'New in the current version of its file', changed: 'Changed in the current version of its file', unsaved: 'Has unsaved changes' };
let MARKS = new Map();          // node id -> 'added' | 'changed' | 'unsaved' (set by static/versions.js)
function setMarks(map) {
  MARKS = map || new Map();
  if (!S || !nodesDS) return;
  const opt = readOpts();
  for (const id of [...nodeBase.keys()]) {
    const n = S.nodes.get(id);
    if (n) nodeBase.set(id, makeNodeBase(n, S.fullDegree.get(id) || 0, opt));
  }
  if (!(S.selected && highlightSelection(S.selected))) resetStyles();
  renderLegend();
}
function makeNodeBase(n, deg, opt) {
  const col = colorOf(n);
  let shape = 'dot', size = 10 + Math.min(16, Math.sqrt(deg) * 2.2), fsize = 11;
  if (n.kind === 'class') { shape = 'hexagon'; size = 19 + Math.min(13, Math.sqrt(deg) * 1.9); fsize = 12.5; }
  else if (n.kind === 'property') { shape = 'diamond'; size = 8.5; fsize = 10; }
  else if (n.kind === 'ontology') { shape = 'star'; size = 20; fsize = 12.5; }
  else if (n.kind === 'blank') { size = 5; }
  // properties are many and secondary: a little quieter than classes and individuals
  const fill = n.kind === 'property' ? rgba(col, 0.78) : col;
  const color = { background: n.external ? rgba(col, 0.2) : fill, border: n.external ? col : T.canvas };
  // a ring in the mark's colour: new or changed in the file's current version, or with unsaved changes
  const mark = MARKS.get(n.id);
  if (mark) color.border = MARK[mark];
  color.highlight = { ...color }; color.hover = { ...color };
  return {
    id: n.id, label: nodeLabel(n, opt.labelMode), title: nodeTitle(n) + (mark ? '\n' + MARK_TEXT[mark] : ''), shape, size, color,
    borderWidth: mark ? 4 : n.external ? 1.4 : 1.2, shapeProperties: { borderDashes: n.external ? [4, 3] : false },
    font: { color: rgba(T.ink, 0.92), size: fsize, face: 'Inter, system-ui, sans-serif', strokeWidth: DRAW.plain ? 0 : 4, strokeColor: T.canvas },
    shadow: { enabled: false }
  };
}
function makeEdgeBase(e, opt) {
  const p = e.pred;
  let dashes = false, color = rgba(T.edge, 0.8), width = 1;
  let arrows = { to: { enabled: true, scaleFactor: 0.45 } };
  if (p === SUBCLASS || p === EQCLASS || p === SUBPROP) { dashes = [6, 4]; color = rgba(C.class, 0.6); width = 1.3; }
  else if (p === RDF_TYPE) { dashes = [2, 4]; color = rgba(T.edge, 0.6); }
  else if (p === DOMAIN || p === RANGE) { dashes = [3, 3]; color = rgba(C.prop, 0.6); }
  else if (p === INVERSE) { dashes = [1, 3]; arrows = { to: { enabled: false } }; }
  if (e.inversePred) arrows = { to: { enabled: true, scaleFactor: 0.5 }, from: { enabled: true, scaleFactor: 0.5 } };
  if (S.symmetric.has(p)) arrows = { to: { enabled: false } };
  if (DRAW.solid) dashes = false;       // the colour still tells the kinds of relation apart
  const lbl = localName(p) + (e.inversePred ? ' ⇄ ' + localName(e.inversePred) : '');
  return {
    id: e.id, from: e.from, to: e.to, pred: p, inversePred: e.inversePred, fullLabel: lbl,
    label: opt.labels ? lbl : '',
    title: `${displayName(e.from)}  —${displayName(p)}${e.inversePred ? ' / ' + displayName(e.inversePred) : ''}→  ${displayName(e.to)}`,
    arrows, dashes, width, color: { color, highlight: color, hover: color, inherit: false },
    // labels read left to right (not along the line) on a small patch of canvas colour
    font: { size: 9.5, color: T.muted, strokeWidth: 0, background: rgba(T.canvas, 0.86), align: 'horizontal', face: 'Inter, system-ui, sans-serif' },
    shadow: { enabled: false }
  };
}
function renderGraph(keepPositions) {
  const opt = readOpts();
  const g = computeGraph(opt);
  // relation names on every edge are only readable, and only affordable, in a small graph; the choice follows the
  // size of the graph until the user sets the checkbox themself
  if (S.firstRender || S.labelsAuto !== false) { $('#optLabels').checked = g.edges.length <= 400; opt.labels = $('#optLabels').checked; }
  const big = g.nodes.length > 700 || g.edges.length > 900;
  DRAW = drawBudget(g.nodes.length, g.edges.length);
  let positions = null, camera = null;
  // a redraw that keeps the nodes where they are also keeps what the user was looking at
  endMotion(); CAMERA = null;
  if (network) { if (keepPositions) { positions = network.getPositions(); camera = { position: network.getViewPosition(), scale: network.getScale() }; } network.destroy(); network = null; }
  // drawn afresh: the places kept from last time, when they cover most of what is drawn now (a few new terms are put
  // beside their neighbours below); otherwise the layout is computed
  let fromKept = false;
  if (!positions && S.savedLayout) {
    const known = g.nodes.filter(id => S.savedLayout[id]);
    if (known.length && known.length >= g.nodes.length * 0.6) {
      positions = {}; fromKept = true;
      for (const id of known) positions[id] = { x: S.savedLayout[id][0], y: S.savedLayout[id][1] };
    }
  }
  nodeBase.clear(); nodeCol.clear(); edgeBase.clear(); forgetStyles();
  S.sat = []; S.satE = [];
  if (!keepPositions) S.moved = new Map();          // a fresh layout: nothing is away from its place
  S.drawn = new Set(g.nodes);

  const nodeItems = g.nodes.map(id => {
    const n = S.nodes.get(id);
    const b = makeNodeBase(n, S.fullDegree.get(id) || 0, opt);
    nodeBase.set(id, b); nodeCol.set(id, colorOf(n));
    const item = { ...b };
    if (positions && positions[id]) { item.x = positions[id].x; item.y = positions[id].y; }
    return item;
  });
  // Re-drawing with kept positions (e.g. a legend kind switched back on): nodes that weren't drawn
  // before have no position, and with physics paused vis would scatter them over the centre of the
  // layout. Put each one near an already-placed neighbour instead (or around the layout's edge).
  if (positions) {
    const placed = Object.values(positions);
    let cx = 0, cy = 0, rad = 300;
    if (placed.length) {
      placed.forEach(p => { cx += p.x; cy += p.y; }); cx /= placed.length; cy /= placed.length;
      rad = placed.reduce((m, p) => Math.max(m, Math.hypot(p.x - cx, p.y - cy)), 300) + 120;
    }
    let spill = 0;
    for (const item of nodeItems) {
      if (item.x != null) continue;
      const nb = (S.adj.get(item.id) || []).map(a => positions[a.other]).find(Boolean);
      const ang = Math.random() * Math.PI * 2;
      if (nb) { const r = 60 + Math.random() * 60; item.x = nb.x + Math.cos(ang) * r; item.y = nb.y + Math.sin(ang) * r; }
      else { const a = spill * 0.38, rr = rad + (spill % 5) * 40; spill++; item.x = cx + Math.cos(a) * rr; item.y = cy + Math.sin(a) * rr; }
    }
  }
  const edgeItems = g.edges.map(e => { const b = makeEdgeBase(e, opt); edgeBase.set(e.id, b); return { ...b }; });
  for (const p of computePlaceholders()) {
    nodeItems.push(placeholderItem(p, positions && positions[p.id]));
    edgeItems.push(placeholderEdge(p));
  }
  nodesDS = new vis.DataSet(nodeItems);
  edgesDS = new vis.DataSet(edgeItems);
  const reuse = !!positions;
  network = new vis.Network($('#graph'), { nodes: nodesDS, edges: edgesDS }, {
    autoResize: true,
    layout: { improvedLayout: g.nodes.length < 250 },
    ...canvasOptions(),
    physics: {
      enabled: !reuse,          // only for the first layout; afterwards nodes stay where they are
      solver: 'forceAtlas2Based',
      forceAtlas2Based: { gravitationalConstant: -38, centralGravity: 0.006, springLength: 95, springConstant: 0.07, damping: 0.5, avoidOverlap: 0.35 },
      stabilization: { enabled: !reuse, iterations: big ? 160 : 320, updateInterval: 20, fit: true },
      maxVelocity: 45, minVelocity: 0.8
    }
  });
  if (!reuse) {
    $('#progress').hidden = false; $('#progressPct').textContent = '0%';
    network.on('stabilizationProgress', p => { $('#progressPct').textContent = Math.round((p.iterations / p.total) * 100) + '%'; });
    network.once('stabilizationIterationsDone', () => {
      $('#progress').hidden = true;
      // The force layout runs once, to place the nodes. After that nothing moves by itself: nodes stay put unless
      // the user drags one; the neighbours of a selected node are borrowed onto a ring around it and go back afterwards.
      network.setOptions({ physics: { enabled: false } });
      S.firstRender = false;
      keepLayoutSoon();
    });
    if (!g.nodes.length) $('#progress').hidden = true;
  } else {
    $('#progress').hidden = true; S.firstRender = false;
    if (camera) { network.moveTo({ ...camera, animation: false }); network.once('afterDrawing', () => network.moveTo({ ...camera, animation: false })); }
    else if (fromKept) { network.fit({ animation: false }); network.once('afterDrawing', () => network.fit({ animation: false })); if (g.nodes.some(id => !S.savedLayout[id])) keepLayoutSoon(); }
  }
  network.on('afterDrawing', watchFrame);
  network.on('animationFinished', () => { CAMERA = null; });
  network.on('dragStart', endMotion);
  network.on('dragEnd', p => { if (p.nodes && p.nodes.length) keepLayoutSoon(); });
  network.on('click', p => {
    if (p.nodes.length) {
      const id = String(p.nodes[0]);
      // an instance from the graph engine, drawn around its class: open it (it is not part of the file's graph)
      if (id.startsWith('lit:data:')) { if (OntoDesk.openDataNode) OntoDesk.openDataNode(id); return; }
      if (id.startsWith('lit:')) return;
      if (id.startsWith('more:')) { const rest = id.slice(5), i = rest.indexOf(GSEP); revealGroup(rest.slice(0, i), rest.slice(i + 1)); return; }
      selectNode(p.nodes[0]);
    } else if (p.edges.length) {
      if (!String(p.edges[0]).startsWith('pe:')) { showRTab('inspector'); selectEdge(p.edges[0]); }
    } else clearSelection();
  });
  network.on('oncontext', p => {
    if (p.event && p.event.preventDefault) p.event.preventDefault();
    const id = network.getNodeAt(p.pointer.DOM);
    if (id == null || String(id).startsWith('lit:')) { hideCtx(); return; }
    showCtx(id, p.pointer.DOM);
  });
  ['dragStart', 'zoom', 'click'].forEach(ev => network.on(ev, hideCtx));
  network.on('doubleClick', p => {
    if (!p.nodes.length) return;
    const id = String(p.nodes[0]);
    if (id.startsWith('lit:') || id.startsWith('more:')) return;
    if (S.mode === 'explore') expandNode(p.nodes[0]);
    else network.focus(p.nodes[0], { scale: Math.max(1, network.getScale()), animation: glide(400) });
  });
  renderStats(g);
  renderLegend();
  buildSearchIndex();
  updateModeButtons();
}

/* ---------- schema view: expand / collapse ---------- */
const EXPLORE_THRESHOLD = 150;
const GSEP = '\u0002';
function getLimit() { const v = parseInt($('#optLimit').value, 10); return Number.isFinite(v) ? Math.min(500, Math.max(1, v)) : 10; }
const kindVisible = id => { const n = S.nodes.get(id); return !!n && S.kinds[n.kind] !== false; };
function buildAdjacency() {
  S.adj = new Map(); S.fullDegree = new Map();
  const push = (k, v) => { let a = S.adj.get(k); if (!a) S.adj.set(k, a = []); a.push(v); };
  for (const e of S.edges) {
    push(e.from, { e, other: e.to, dir: 'out' });
    push(e.to, { e, other: e.from, dir: 'in' });
    if (!e.isType) { S.fullDegree.set(e.from, (S.fullDegree.get(e.from) || 0) + 1); S.fullDegree.set(e.to, (S.fullDegree.get(e.to) || 0) + 1); }
  }
  for (const [k, list] of S.adj) if (list.length > 1) S.adj.set(k, sortByName(list, a => displayName(a.other)));
}
function initExplore(quiet) {
  buildAdjacency();
  S.base = new Set([...S.nodes.values()].filter(n => n.kind === 'class' || n.kind === 'property' || n.kind === 'ontology').map(n => n.id));
  // instance data with (almost) no schema: start from the best-connected nodes instead of a blank canvas
  if (S.base.size < 5) {
    [...S.nodes.keys()].filter(id => S.nodes.get(id).kind !== 'blank')
      .sort((a, b) => (S.fullDegree.get(b) || 0) - (S.fullDegree.get(a) || 0))
      .slice(0, 40).forEach(id => S.base.add(id));
  }
  S.mode = 'all';
  const total = computeGraph(readOpts()).nodes.length;
  S.mode = total > EXPLORE_THRESHOLD ? 'explore' : 'all';
  resetExploreState();
  // said only where the graph is on screen: in another stage it would be about something the user is not looking at
  if (S.mode === 'explore' && !quiet && (!OntoDesk.stageNow || OntoDesk.stageNow() === 'onto')) toast(`Large file: showing classes and properties only. Right-click a node to expand it.`);
}
function resetExploreState() {
  S.visible = new Set(S.base); S.exp = new Map(); S.addedBy = new Map(); S.manual = new Set(); S.viaEdge = new Set();
}
function updateModeButtons() {
  const has = !!S;
  $('#modeBtn').disabled = !has;
  $('#resetBtn').disabled = !has || S.mode !== 'explore';
  $('#modeBtn').textContent = has && S.mode === 'all' ? 'Schema view' : 'Show everything';
  $('#modeBtn').title = has && S.mode === 'all' ? 'Start again from classes and properties only' : 'Draw every node in the file(s)';
}
function setMode(mode) {
  if (!S) return;
  if (mode === 'all' && S.nodes.size > 5000 &&
      !confirm(`Draw all ${S.nodes.size.toLocaleString()} nodes? This can make the page slow or unresponsive for a while.`)) return;
  S.mode = mode; resetExploreState(); S.token++; S.selected = null;
  renderGraph(false); renderOverview(); clearSourceHighlight();
}
const gkey = en => en.dir + '|' + en.e.pred;
const groupKeys = x => [...new Set((S.adj.get(x) || []).map(gkey))];
const groupEntries = (x, key) => (S.adj.get(x) || []).filter(en => gkey(en) === key && en.other !== x);
function groupLabel(x, key) {
  const i = key.indexOf('|'), dir = key.slice(0, i), pred = key.slice(i + 1);
  if (pred === RDF_TYPE) return dir === 'in' ? 'instances' : 'type';
  if (dir === 'out') return localName(pred);
  const en = groupEntries(x, key)[0];
  return en && en.e.inversePred ? localName(en.e.inversePred) : localName(pred) + ' (incoming)';
}
function groupStatus(x) {
  return groupKeys(x).map(key => {
    const ns = [...new Set(groupEntries(x, key).map(en => en.other))].filter(kindVisible);
    return { key, label: groupLabel(x, key), total: ns.length, shown: ns.filter(o => S.visible.has(o)).length };
  }).filter(g => g.total);
}
function expandGroup(x, key, limit = getLimit()) {
  if (!S.visible.has(x)) { S.visible.add(x); S.manual.add(x); }
  const taken = [], seen = new Set();
  for (const en of groupEntries(x, key)) {
    if (taken.length >= limit) break;
    if (S.visible.has(en.other) || !kindVisible(en.other) || seen.has(en.other)) continue;
    seen.add(en.other); taken.push(en.other); S.viaEdge.add(en.e.id);
  }
  if (!S.exp.has(x)) S.exp.set(x, new Set());
  S.exp.get(x).add(key);
  const added = S.addedBy.get(x) || new Set();
  for (const o of taken) { S.visible.add(o); added.add(o); }
  S.addedBy.set(x, added);
  return taken;
}
function ringAround(x, ids) {
  const out = {};
  if (!ids.length || !network) return out;
  const p = network.getPositions([x])[x];
  if (!p) return out;
  const r = 130 + Math.sqrt(ids.length) * 22, off = Math.random() * Math.PI * 2;
  ids.forEach((id, i) => { const a = off + (i / ids.length) * Math.PI * 2; out[id] = { x: p.x + Math.cos(a) * r, y: p.y + Math.sin(a) * r }; });
  return out;
}
function refreshDetailsIf(x) {
  if (S && S.selected && S.selected.type === 'node' && S.selected.key === x) { const d = S.details.get(x); if (d) renderDetails(d); }
}
function afterExpand(x, taken) {
  syncGraph(ringAround(x, taken));
  refreshDetailsIf(x);
  if (!taken.length) { toast('Nothing more to show around ' + displayName(x) + '.'); return; }
  const remaining = groupStatus(x).reduce((s, g) => s + g.total - g.shown, 0);
  toast(`Added ${taken.length} node${taken.length === 1 ? '' : 's'} around ${displayName(x)}`
    + (remaining ? `. ${remaining.toLocaleString()} more hidden.` : '.'));
}
function expandNode(x) {
  if (!S || S.mode !== 'explore') { toast('Everything is already drawn.'); return; }
  const taken = [];
  for (const key of groupKeys(x)) taken.push(...expandGroup(x, key));
  afterExpand(x, taken);
}
function revealGroup(x, key) { if (S && S.mode === 'explore') afterExpand(x, expandGroup(x, key)); }
function collapseNode(x) {
  if (!S || !S.exp.has(x)) return;
  const toRemove = new Set();
  const collect = y => {
    const added = S.addedBy.get(y) || new Set();
    S.exp.delete(y); S.addedBy.delete(y);
    for (const c of added) { if (c === x || toRemove.has(c)) continue; toRemove.add(c); if (S.exp.has(c)) collect(c); }
  };
  collect(x);
  const removed = [];
  for (const c of toRemove) {
    if (S.base.has(c) || S.manual.has(c)) continue;
    const anchored = (S.adj.get(c) || []).some(en => !en.e.isType && en.other !== x && S.visible.has(en.other) && !toRemove.has(en.other));
    if (!anchored) { S.visible.delete(c); removed.push(c); }
  }
  if (S.selected && S.selected.type === 'node' && removed.includes(S.selected.key)) { S.selected = null; removeSatellites(); restoreMoved(); renderOverview(); clearSourceHighlight(); }
  syncGraph();
  refreshDetailsIf(x);
  const kept = toRemove.size - removed.length;
  toast(`Collapsed ${displayName(x)}: hid ${removed.length} node${removed.length === 1 ? '' : 's'}`
    + (kept > 0 ? `; ${kept} stay, linked elsewhere.` : '.'));
}
function computePlaceholders() {
  if (!S || S.mode !== 'explore') return [];
  const out = [];
  for (const [x, keys] of S.exp) {
    if (!S.visible.has(x) || !kindVisible(x)) continue;
    for (const key of keys) {
      const hidden = new Set(groupEntries(x, key).map(en => en.other).filter(o => !S.visible.has(o) && kindVisible(o))).size;
      if (hidden) out.push({ id: 'more:' + x + GSEP + key, parent: x, key, hidden, label: `+${hidden.toLocaleString()} more · ${groupLabel(x, key)}` });
    }
  }
  return out;
}
const placeholderTitle = p => `${p.hidden.toLocaleString()} more hidden.\nClick to show the next ${Math.min(getLimit(), p.hidden)}.`;
function placeholderItem(p, pos) {
  const c = { background: T.surface, border: T.muted };
  const it = { id: p.id, label: p.label, title: placeholderTitle(p), shape: 'box', borderWidth: 1,
    margin: { top: 4, bottom: 4, left: 7, right: 7 }, shapeProperties: { borderDashes: [3, 3] },
    color: { ...c, highlight: c, hover: c }, font: { color: T.muted, size: 10, face: 'JetBrains Mono, monospace' } };
  if (pos) { it.x = pos.x; it.y = pos.y; }
  return it;
}
function placeholderEdge(p) {
  const c = rgba(T.edge, 0.7);
  return { id: 'pe:' + p.id, from: p.parent, to: p.id, dashes: [2, 4], width: 1, length: 110,
    color: { color: c, highlight: c, hover: c, inherit: false }, arrows: { to: { enabled: false } } };
}
function syncGraph(placements = {}) { return quietDraw(() => syncGraphNow(placements)); }
function syncGraphNow(placements = {}) {
  if (!S || !network) return;
  forgetStyles();           // nodes come and go here; the next highlight styles everything afresh
  const opt = readOpts();
  const g = computeGraph(opt);
  const ph = computePlaceholders();
  const wantN = new Set(g.nodes), wantPh = new Map(ph.map(p => [p.id, p])), wantE = new Set(g.edges.map(e => e.id));
  const rmE = edgesDS.getIds().filter(id => { const s = String(id); if (s.startsWith('le:')) return false; if (s.startsWith('pe:')) return !wantPh.has(s.slice(3)); return !wantE.has(id); });
  const rmN = nodesDS.getIds().filter(id => { const s = String(id); if (s.startsWith('lit:')) return false; if (s.startsWith('more:')) return !wantPh.has(id); return !wantN.has(id); });
  if (rmE.length) { edgesDS.remove(rmE); rmE.forEach(id => edgeBase.delete(id)); }
  if (rmN.length) { nodesDS.remove(rmN); rmN.forEach(id => { nodeBase.delete(id); nodeCol.delete(id); }); }
  const pos = network.getPositions();
  const addN = [];
  for (const id of g.nodes) {
    if (nodeBase.has(id)) continue;
    const n = S.nodes.get(id);
    const b = makeNodeBase(n, S.fullDegree.get(id) || 0, opt);
    nodeBase.set(id, b); nodeCol.set(id, colorOf(n));
    let p = placements[id];
    if (!p) {
      const nb = (S.adj.get(id) || []).find(en => pos[en.other]);
      if (nb) { const o = pos[nb.other]; p = { x: o.x + (Math.random() - 0.5) * 220, y: o.y + (Math.random() - 0.5) * 220 }; }
    }
    addN.push(p ? { ...b, x: p.x, y: p.y } : { ...b });
  }
  if (addN.length) { nodesDS.add(addN); keepLayoutSoon(); }
  const perParent = new Map();
  for (const p of ph) {
    const i = perParent.get(p.parent) || 0; perParent.set(p.parent, i + 1);
    if (nodesDS.get(p.id)) { nodesDS.update({ id: p.id, label: p.label, title: placeholderTitle(p) }); continue; }
    const pp = network.getPositions([p.parent])[p.parent];
    const a = 0.6 + i * 0.85;
    nodesDS.add(placeholderItem(p, pp ? { x: pp.x + Math.cos(a) * 120, y: pp.y + Math.sin(a) * 120 } : null));
    edgesDS.add(placeholderEdge(p));
  }
  const addE = [];
  for (const e of g.edges) { if (edgeBase.has(e.id)) continue; const b = makeEdgeBase(e, opt); edgeBase.set(e.id, b); addE.push({ ...b }); }
  if (addE.length) edgesDS.add(addE);
  tuneDrawing();
  S.drawn = new Set(g.nodes);
  renderStats(g);
  updateModeButtons();
  const sel = S.selected;
  if (highlightSelection(sel)) { /* node selection re-applied */ }
  else if (sel && sel.type === 'edge' && edgesDS.get(sel.id)) { const e = edgesDS.get(sel.id); applyHighlight([e.from, e.to], { neighbors: false, hotEdges: [sel.id] }); }
  else resetStyles();
}
