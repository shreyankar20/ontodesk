// Stats, legend and search; wiring of the controls; start-up.
'use strict';

/* ---------- stats, legend, search ---------- */
function renderStats(g) {
  const k = S.stats.kinds;
  $('#stats').replaceChildren(
    h('span', { class: 'file' }, S.files.map(f => f.name).join(' + ')),
    h('span', {}, h('b', {}, S.stats.triples.toLocaleString()), ' triples'),
    h('span', {}, h('b', {}, (k.class || 0).toLocaleString()), ' classes'),
    h('span', {}, h('b', {}, (k.individual || 0).toLocaleString()), ' individuals'),
    h('span', {}, h('b', {}, (k.property || 0).toLocaleString()), ' properties'),
    h('span', {}, h('b', {}, g.nodes.length.toLocaleString()), ' nodes · ', h('b', {}, g.edges.length.toLocaleString()), ' edges drawn'));
}
function edgeSample(dash, color) {
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  svg.setAttribute('width', '26'); svg.setAttribute('height', '8'); svg.setAttribute('aria-hidden', 'true');
  const line = document.createElementNS(ns, 'line');
  for (const [a, v] of Object.entries({ x1: 1, y1: 4, x2: 25, y2: 4, stroke: color, 'stroke-width': 1.6 })) line.setAttribute(a, v);
  if (dash) line.setAttribute('stroke-dasharray', dash);
  svg.append(line);
  return svg;
}
// Individuals are one colour. This switch gives each class of individuals its own colour instead.
function byTypeSwitch() {
  const cb = h('input', { type: 'checkbox', id: 'colorByType' });
  cb.checked = COLOR_BY_TYPE;
  cb.addEventListener('change', () => {
    COLOR_BY_TYPE = cb.checked;
    try { localStorage.setItem('ontodesk.colorByType', COLOR_BY_TYPE ? '1' : '0'); } catch (_) { /* no storage */ }
    const sel = S.selected;
    renderGraph(true); S.selected = sel; reapplySelection(); renderLegend();
    if (sel && sel.type === 'node') selectNode(sel.key, { keepTab: true, fromSource: true });
  });
  return h('label', { class: 'lg-row click lg-switch', for: 'colorByType', title: 'Off: every individual has the same colour. On: individuals are coloured by the class they belong to.' }, cb, h('span', { class: 'nm' }, 'A colour per type'));
}
function renderLegend() {
  const k = S.stats.kinds;
  const kindRow = (kind, shape, color, label) => {
    if (!k[kind]) return null;
    const cb = h('input', { type: 'checkbox', id: 'k-' + kind, 'aria-label': 'Show ' + label });
    cb.checked = S.kinds[kind] !== false;
    cb.addEventListener('change', () => {
      S.kinds[kind] = cb.checked; S.token++;
      // the selected term stays selected, unless its kind is the one that was just hidden
      const sel = S.selected, keep = sel && sel.type === 'node' && S.nodes.has(sel.key) && S.kinds[S.nodes.get(sel.key).kind] !== false;
      if (!keep) { S.selected = null; clearSourceHighlight(); }
      renderGraph(true);
      if (keep && nodesDS.get(sel.key)) highlightSelection(sel); else if (keep) S.selected = null;
      renderOverview();
    });
    return h('label', { class: 'lg-row click', for: 'k-' + kind }, cb, h('span', { class: 'sw ' + shape, style: `background:${color}` }), h('span', { class: 'nm' }, label), h('span', { class: 'ct' }, k[kind].toLocaleString()));
  };
  // members per type are only needed on click: compute then, not one full scan per type up front
  const typeKeys = t => [...S.nodes.values()].filter(n => n.kind === 'individual' && n.primaryType === t).map(n => n.id);
  const typeRows = S.typeCounts.map(t => {
    const color = !COLOR_BY_TYPE ? C.individual : t.type ? S.typeColor.get(t.type) : C.untyped;
    return h('div', { class: 'lg-row click', role: 'button', tabindex: '0', title: 'Highlight all ' + t.display, onclick: () => highlightGroup(typeKeys(t.type), t.display + ' individuals') },
      h('span', { class: 'sw dot', style: `background:${color}` }), h('span', { class: 'nm mono' }, t.display), h('span', { class: 'ct' }, t.count.toLocaleString()));
  });
  $('#legend').replaceChildren(h('details', { open: true },
    h('summary', {}, 'Legend'),
    h('div', { class: 'lg-body' },
      h('div', {}, h('h4', {}, 'Node kinds · toggle visibility'),
        kindRow('class', 'hex', C.class, 'Class'),
        kindRow('individual', 'dot', C.individual, 'Individual'),
        kindRow('property', 'dia', C.prop, 'Property'),
        kindRow('ontology', 'star', C.ont, 'Ontology'),
        kindRow('blank', 'dot', C.blank, 'Blank node'),
        h('div', { class: 'lg-row' }, h('span', { class: 'sw ext' }), h('span', { class: 'nm' }, 'Dashed outline: external, only referenced')),
        OntoDesk.hasData && OntoDesk.hasData() ? h('div', { class: 'lg-row' }, h('span', { class: 'sw dot data' }), h('span', { class: 'nm' }, 'Dashed circle: instance from a data source')) : null),
      typeRows.length ? h('div', {}, h('h4', {}, 'Individuals by type · click to highlight'), byTypeSwitch(), typeRows) : null,
      OntoDesk.legendExtra ? OntoDesk.legendExtra() : null,
      h('div', {}, h('h4', {}, 'Edges'),
        h('div', { class: 'lg-row' }, edgeSample(null, T.edge), h('span', { class: 'nm' }, 'Relation between resources')),
        h('div', { class: 'lg-row' }, edgeSample('6 4', C.class), h('span', { class: 'nm' }, 'subClassOf / subPropertyOf')),
        h('div', { class: 'lg-row' }, edgeSample('3 3', C.prop), h('span', { class: 'nm' }, 'domain / range')),
        h('div', { class: 'lg-row' }, edgeSample('2 4', T.edge), h('span', { class: 'nm' }, 'rdf:type (when switched on)'))))));
  $('#legend').hidden = false;
}
let searchIndex = [], searchActive = -1, searchHits = [];
function buildSearchIndex() {
  searchIndex = [];
  for (const n of S.nodes.values()) {
    if (n.kind === 'blank') continue;
    searchIndex.push({ key: n.id, dn: n.display, lbl: n.label || '', hay: (n.display + ' ' + (n.label || '') + ' ' + n.id).toLowerCase(), local: n.local.toLowerCase() });
  }
  $('#search').disabled = false;
}
function runSearch() {
  const box = $('#searchResults'), qs = $('#search').value.trim().toLowerCase();
  if (!qs || !S) { box.hidden = true; searchHits = []; return; }
  searchHits = searchIndex.filter(x => x.hay.includes(qs))
    .sort((a, b) => (b.local.startsWith(qs) - a.local.startsWith(qs)) || a.dn.length - b.dn.length).slice(0, 14);
  box.replaceChildren(...(searchHits.length ? searchHits.map((x, i) => {
    const n = S.nodes.get(x.key);
    return h('button', { type: 'button', class: i === searchActive ? 'active' : '', onclick: () => pickSearch(i) },
      h('span', { class: 'r-main' }, swatchFor(n), x.dn), h('span', { class: 'r-sub' }, x.lbl || KIND_LABEL[n.kind] || n.kind));
  }) : [h('div', { class: 'hint', style: 'padding:8px 10px' }, 'No matches')]));
  box.hidden = false;
}
function pickSearch(i) {
  const x = searchHits[i]; if (!x) return;
  $('#searchResults').hidden = true; $('#search').blur();
  selectNode(x.key, { focus: true });
}

/* ---------- wiring ---------- */
$('#file').addEventListener('change', e => { uploadFiles(e.target.files); e.target.value = ''; });
$('#filesBtn').addEventListener('click', e => { e.stopPropagation(); toggleFilesPanel(); });
$('#filesPanel').addEventListener('click', e => e.stopPropagation());
document.addEventListener('click', () => { if (!$('#filesPanel').hidden) toggleFilesPanel(false); });
// one way in: from where the file lives when the app can see this computer's folders, else a copy through the browser
const openAnyFile = () => (LOCAL_FILES ? openLocalFile() : $('#file').click());
$('#openFile').addEventListener('click', openAnyFile);
$('#openFileStart').addEventListener('click', openAnyFile);
$('#wsBtn').addEventListener('click', e => { e.stopPropagation(); openWsMenu(); });
document.addEventListener('click', e => { if (!e.target.closest('#wsWrap')) closeWsMenu(); });
$('#viewSelected').addEventListener('click', () => {
  const ids = [...document.querySelectorAll('#filesList input[type=checkbox]:checked')].map(c => c.value);
  if (!ids.length) { toast('Tick at least one file.'); return; }
  viewFiles(ids);
});
$('#fitBtn').addEventListener('click', () => network && network.fit({ animation: glide(450) }));
try { const saved = localStorage.getItem('rdfv.expandLimit'); if (saved) $('#optLimit').value = saved; } catch (_) { /* storage unavailable */ }
$('#optLimit').addEventListener('change', () => {
  const v = getLimit();
  $('#optLimit').value = v;
  try { localStorage.setItem('rdfv.expandLimit', String(v)); } catch (_) { /* storage unavailable */ }
  if (S && S.mode === 'explore') { syncGraph(); if (S.selected && S.selected.type === 'node') refreshDetailsIf(S.selected.key); }
});
$('#modeBtn').addEventListener('click', () => { if (S) setMode(S.mode === 'explore' ? 'all' : 'explore'); });
$('#graph').addEventListener('contextmenu', e => e.preventDefault());
$('#ctxMenu').addEventListener('click', e => e.stopPropagation());
$('#ctxMenu').addEventListener('contextmenu', e => e.preventDefault());
document.addEventListener('pointerdown', e => { if (!e.target.closest('#ctxMenu')) hideCtx(); });
$('#resetBtn').addEventListener('click', () => { if (S) setMode('explore'); });
$('#arrangeBtn').addEventListener('click', arrangeAgain);
$('#optType').addEventListener('change', () => { if (S) { S.token++; S.selected = null; renderGraph(true); renderOverview(); clearSourceHighlight(); } });
$('#optLabels').addEventListener('change', () => {
  if (!S || !edgesDS) return;
  const on = $('#optLabels').checked;
  S.labelsAuto = false;      // the user's choice from here on
  edgesDS.update(edgesDS.get({ filter: e => edgeBase.has(e.id) }).map(e => ({ id: e.id, label: on ? edgeBase.get(e.id).fullLabel : '' })));
  reapplySelection();
});
$('#optLits').addEventListener('change', () => { if (S && S.selected && S.selected.type === 'node') selectNode(S.selected.key, { fromSource: true, nb: S.selected.nb, keepTab: true }); else removeSatellites(); });
$('#optLabelMode').addEventListener('change', () => {
  if (!S || !nodesDS) return;
  const mode = $('#optLabelMode').value, up = [];
  nodesDS.forEach(n => { const nd = S.nodes.get(n.id); if (!nd) return; const b = nodeBase.get(n.id); b.label = nodeLabel(nd, mode); up.push({ id: n.id, label: b.label }); });
  nodesDS.update(up);
  reapplySelection();       // nodes dimmed by a selection stay without a label
  renderBrowser();
  if (S.brSel) syncBrowserSelection(S.brSel);
});

/* browser panel wiring */
document.querySelectorAll('.br-tabs button').forEach(b => b.addEventListener('click', () => {
  if (!S) return;
  S.brTab = b.dataset.tab; $('#brFilter').value = '';
  $('#brBody').scrollTop = 0;
  renderBrowser();
  if (S.brSel) syncBrowserSelection(S.brSel);
}));
let brFilterTimer = null;
$('#brFilter').addEventListener('input', () => { clearTimeout(brFilterTimer); brFilterTimer = setTimeout(() => { if (S) { $('#brBody').scrollTop = 0; renderBrowser(); } }, 140); });
$('#brClassFilter').addEventListener('change', () => { if (S) { $('#brBody').scrollTop = 0; renderBrowser(); } });
$('#brBody').addEventListener('click', e => {
  if (!S) return;
  const row = e.target.closest('.tr-row'); if (!row) return;
  const toggleKey = row.dataset.open;
  if (e.target.closest('.tw') || row.classList.contains('virtual')) {
    if (!toggleKey || e.target.closest('.tw.leaf')) return;
    if (S.brOpen.has(toggleKey)) S.brOpen.delete(toggleKey); else S.brOpen.add(toggleKey);
    renderBrowser();
    return;
  }
  if (row.dataset.id) focusEntity(row.dataset.id);
});
$('#brBody').addEventListener('keydown', e => {
  const row = e.target.closest('.tr-row[data-id]'); if (!row) return;
  if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); focusEntity(row.dataset.id); }
  else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault();
    const rows = [...$('#brBody').querySelectorAll('.tr-row[data-id]')];
    const next = rows[rows.indexOf(row) + (e.key === 'ArrowDown' ? 1 : -1)];
    if (next) next.focus();
  } else if ((e.key === 'ArrowRight' || e.key === 'ArrowLeft') && row.getAttribute('aria-expanded') != null) {
    const open = e.key === 'ArrowRight';
    if (open !== S.brOpen.has(row.dataset.open)) { if (open) S.brOpen.add(row.dataset.open); else S.brOpen.delete(row.dataset.open); renderBrowser(); const again = $('#brBody').querySelector(`.tr-row[data-id="${CSS.escape(row.dataset.id)}"]`); if (again) again.focus(); }
  }
});
/* right panel: tabs, SPARQL, quality */
document.querySelectorAll('.rp-tabs button').forEach(b => b.addEventListener('click', () => showRTab(b.dataset.rtab)));
initSparql();
$('#sqRun').addEventListener('click', runSparql);
$('#sqText').addEventListener('keydown', e => {
  if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); runSparql(); }
  else if (e.key === 'Tab' && !e.shiftKey) {
    e.preventDefault();
    const t = e.target, a = t.selectionStart, z = t.selectionEnd;
    t.value = t.value.slice(0, a) + '  ' + t.value.slice(z); t.selectionStart = t.selectionEnd = a + 2;
  }
});
$('#sqExamples').addEventListener('change', e => {
  const i = e.target.value; e.target.value = '';
  if (i === '') return;
  const ex = SPARQL_EXAMPLES[+i];
  const text = ex[1] || selectedNodeQuery();
  if (!text) {
    const sel = S && S.selected && S.selected.type === 'node' ? S.selected.key : null;
    toast(sel && sel.startsWith('_:') ? 'Select a named node.' : 'Select a node first.');
    return;
  }
  $('#sqText').value = text; $('#sqText').focus();
});
$('#qRun').addEventListener('click', () => { if (S) { S.quality = null; loadQuality(); } });
$('#browserBtn').addEventListener('click', () => setBrowserOpen($('#workspace').classList.contains('no-browser')));
(() => {
  let open = window.innerWidth >= 1280;
  try { const v = localStorage.getItem('rdfv.browser'); if (v != null) open = v === '1'; } catch (_) { /* storage unavailable */ }
  setBrowserOpen(open);
})();
function reapplySelection() {
  if (!S || !S.selected) return;
  if (S.selected.type === 'node') selectNode(S.selected.key, { fromSource: true, nb: S.selected.nb, keepTab: true });
  else if (S.selected.type === 'edge') selectEdge(S.selected.id);
}
$('#source').addEventListener('click', e => {
  if (!S || !SRC.fid) return;
  const ch = e.target.closest('.chunk.stmt'); if (!ch) return;
  const c = sources.get(SRC.fid).chunks[+ch.dataset.c];
  // several statements on one line share a block: clicking again moves to the next subject
  const subs = [...new Set((c.subjects || []).filter(s => S.nodes.has(s)))];
  const cur = S.selected && S.selected.type === 'node' ? subs.indexOf(S.selected.key) : -1;
  const subj = subs.length ? subs[(cur + 1) % subs.length] : null;
  if (subj) selectNode(subj, { focus: S.drawn.has(subj), fromSource: true });
});
$('#srcFile').addEventListener('change', async e => {
  await showSourceFile(e.target.value);
  if (S && S.selected && S.selected.type === 'node') { const d = S.details.get(S.selected.key); if (d) showInSource(d.id, null, { scroll: true }); }
});
$('#srcPrev').addEventListener('click', () => stepSource(-1));
$('#srcNext').addEventListener('click', () => stepSource(1));

const searchEl = $('#search');
searchEl.addEventListener('input', () => { searchActive = -1; runSearch(); });
searchEl.addEventListener('keydown', e => {
  if (e.key === 'ArrowDown') { e.preventDefault(); searchActive = Math.min(searchHits.length - 1, searchActive + 1); runSearch(); }
  else if (e.key === 'ArrowUp') { e.preventDefault(); searchActive = Math.max(0, searchActive - 1); runSearch(); }
  else if (e.key === 'Enter') { e.preventDefault(); pickSearch(searchActive < 0 ? 0 : searchActive); }
  else if (e.key === 'Escape') { $('#searchResults').hidden = true; searchEl.blur(); }
});
searchEl.addEventListener('blur', () => setTimeout(() => { $('#searchResults').hidden = true; }, 180));
searchEl.addEventListener('focus', () => { if (searchEl.value) runSearch(); });
document.addEventListener('keydown', e => {
  const typing = /INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName);
  if (e.key === '/' && !typing && !$('#vsearchBox').hidden) { e.preventDefault(); $('#vsearch').focus(); }
  else if (e.key === '/' && !typing && S) { e.preventDefault(); searchEl.focus(); }
  else if (e.key === 'Escape') {
    if (!$('#ctxMenu').hidden) { hideCtx(); return; }
    if (typing) return;
    if (!$('#filesPanel').hidden) toggleFilesPanel(false); else clearSelection();
  }
});

let dragDepth = 0;
window.addEventListener('dragenter', e => { if (e.dataTransfer && [...e.dataTransfer.types].includes('Files')) { dragDepth++; document.body.classList.add('dragging'); } });
window.addEventListener('dragleave', () => { dragDepth = Math.max(0, dragDepth - 1); if (!dragDepth) document.body.classList.remove('dragging'); });
window.addEventListener('dragover', e => e.preventDefault());
window.addEventListener('drop', e => {
  e.preventDefault(); dragDepth = 0; document.body.classList.remove('dragging');
  const fl = e.dataTransfer && e.dataTransfer.files;
  if (fl && fl.length) uploadFiles(fl, true);
});

function splitter(handle, onMove) {
  handle.addEventListener('pointerdown', e => {
    e.preventDefault(); handle.setPointerCapture(e.pointerId);
    const move = ev => onMove(ev);
    const up = () => { handle.removeEventListener('pointermove', move); handle.removeEventListener('pointerup', up); if (network) network.redraw(); };
    handle.addEventListener('pointermove', move); handle.addEventListener('pointerup', up);
  });
}
splitter($('#vsplit'), ev => {
  $('#workspace').style.setProperty('--side-w', Math.min(window.innerWidth * 0.72, Math.max(300, window.innerWidth - ev.clientX)) + 'px');
  if (network) network.redraw();
});
splitter($('#bsplit'), ev => {
  const left = $('#workspace').getBoundingClientRect().left;
  $('#workspace').style.setProperty('--browser-w', Math.min(560, Math.max(200, ev.clientX - left)) + 'px');
  if (network) network.redraw();
});
splitter($('#hsplit'), ev => {
  const rect = $('#side').getBoundingClientRect();
  $('#side').style.setProperty('--details-h', Math.min(rect.height - 110, Math.max(110, ev.clientY - rect.top)) + 'px');
});

const mq = window.matchMedia('(prefers-color-scheme: dark)');
const onTheme = () => { T = readTheme(); if (S && network) { const sel = S.selected; renderGraph(true); S.selected = sel; reapplySelection(); } };
if (mq.addEventListener) mq.addEventListener('change', onTheme); else if (mq.addListener) mq.addListener(onTheme);

/* ---------- boot ---------- */
(async function boot() {
  if (location.protocol === 'file:') {
    toast('Open this viewer through the server: run "uv run app.py" in the ontodesk folder, then visit http://127.0.0.1:8000', true);
    return;
  }
  if (typeof vis === 'undefined') { toast('The graph library did not load. Check the connection and reload.', true); return; }
  await refreshFiles();
  await openFromHash();
})();
async function openFromHash() {
  const m = location.hash.match(/^#files=([0-9a-f,]+)$/);
  if (!m) return;
  const known = new Set(FILES.map(f => f.id));
  const ids = m[1].split(',').filter(id => known.has(id));
  if (ids.length && (!S || ids.join(',') !== S.fileIds.join(','))) await viewFiles(ids);
}
// editing #files=… in the address bar (or a pasted link in the same tab) opens those files
window.addEventListener('hashchange', async () => { await refreshFiles(); openFromHash(); });
Object.assign(OntoDesk, { flashSourceLine, api, h, $, toast, displayName, info, reloadView, refreshFiles, selectNode, section, kv, nodeChip, q,
  setMarks, highlightGroup, markColors: MARK,
  state: () => S, files: () => FILES, ready: true });
document.dispatchEvent(new Event('ontodesk-ready'));
