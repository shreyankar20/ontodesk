// The Check page. A tab per open file; on the left the checks with findings, Shapes (SHACL, on the files and on
// loaded data) and Reasoner, each with a count or a tick; on the right the chosen one in full.
'use strict';

/* ---------- quality checks ---------- */
// the Download link is shown in the line above the report, which is drawn anew each time: one element, kept
let Q_DOWNLOAD = null;
function qDownloadLink() { if (!Q_DOWNLOAD) Q_DOWNLOAD = document.getElementById('qDownload'); return Q_DOWNLOAD; }
const SEV_ORDER = { error: 0, warning: 1, info: 2 };
// what to do about the findings of each check
const Q_FIX = {
  'missing-definition': 'Open the term and add a definition.',
  'missing-label': 'Open the term and add a label.',
  'individual-no-definition': 'Add a definition where the individual stands for a business concept; leave the others.',
  'duplicate-labels': 'Rename one of them, or leave it when the same name is meant.',
  'undeclared-property': 'Declare it as an object, datatype or annotation property, or correct its name.',
  'undeclared-class': 'Declare the class, open the file that declares it, or correct its name.',
  untyped: 'Give the resource a type.',
  'multiple-domain-range': 'Keep one domain and one range, or name a common superclass.',
  'domain-violation': 'Change the type of the resource, or widen the domain of the property.',
  'range-violation': 'Correct the value, or change the range of the property.',
  'subclass-cycle': 'Remove one subClassOf link of the cycle, or say that the classes are equivalent.',
  'redundant-subclass': 'Remove the link.',
  'deprecated-in-use': 'Point what uses it to the replacement, or take the deprecation back.',
  'orphan-class': 'Give it a superclass or use it, or remove it.',
};
async function loadQuality() {
  if (!S) return;
  const view = S;
  S.qualityLoading = true;
  { const dl = qDownloadLink(), home = document.querySelector('#qualityPane .q-acts'); if (dl && home && dl.parentNode !== home) home.append(dl); }      // the Download link lives in the line above the report; it outlasts the report
  $('#qList').replaceChildren(h('p', { class: 'loading' }, 'Checking…'));
  try {
    const qd = await api('/api/quality?files=' + S.fileIds.join(','));
    if (S !== view) return;
    S.quality = qd; S.qualityAt = Date.now();
    renderQuality();
  } catch (err) {
    if (S === view) $('#qList').replaceChildren(h('div', { class: 'sq-err' }, err.message));
  } finally { if (S === view) S.qualityLoading = false; }
}
// one finding: a dot for how serious it is, the term(s) it is about, and what is wrong
function qRow(sev, terms, message) {
  return h('div', { class: 'q-item' }, h('span', { class: 'q-dot ' + sev, title: sev }), h('div', { class: 'q-what' }, h('div', { class: 'chips' }, terms), h('div', { class: 'msg' }, message)));
}
function qItemTerms(it) {
  // nodesLabel: the item is about it.node, and it.nodes are related terms (e.g. "used by");
  // otherwise it.nodes are the group the item is about (duplicate labels, cycles)
  return [it.nodes && it.nodes.length && !it.nodesLabel ? capChips(it.nodes, 6, { keepTab: true })
    : (it.node ? nodeChip(it.node, { keepTab: true }) : h('code', { title: it.iri }, it.display)),
  it.nodesLabel && it.nodes && it.nodes.length ? [h('span', { class: 'hint' }, it.nodesLabel), capChips(it.nodes, 6, { keepTab: true })] : null,
  it.example ? h('span', { class: 'hint' }, 'e.g. used by') : null,
  it.example ? nodeChip(it.example, { keepTab: true }) : null];
}
function renderQuality() {
  const qd = S.quality, sm = qd.summary, badge = $('#qBadge');
  const serious = sm.error + sm.warning;
  badge.hidden = false;
  badge.textContent = serious ? serious.toLocaleString() : '✓';
  badge.className = 'qbadge' + (sm.error ? ' err' : serious ? '' : ' ok');
  badge.title = `${sm.error} errors, ${sm.warning} warnings, ${sm.info} info`;
  const dl = qDownloadLink();                      // every issue, also those past the first ones shown here
  dl.hidden = !(sm.error + sm.warning + sm.info);
  dl.href = '/api/quality/download?files=' + S.fileIds.join(',');
  dl.setAttribute('download', '');

  // --- the files: a tab each when several are open; the report below is the chosen file's ---
  const groups = qd.byFile || [];
  const group = groups.length ? (groups.find(g => (g.id || '') === S.qFile) || groups[0]) : null;
  const serious_ = g => g.summary.error + g.summary.warning;
  const fileTabs = $('#qSummary');
  fileTabs.className = group ? 'cq-tabs q-files' : '';
  fileTabs.setAttribute('aria-label', 'Open files');
  fileTabs.replaceChildren(...groups.map(g => h('button', { type: 'button', role: 'tab', class: 'cq-tab' + (g === group ? ' on' : ''), 'aria-selected': String(g === group), onclick: () => { S.qFile = g.id || ''; S.qSel = null; renderQuality(); } },
    h('span', {}, g.id ? g.name : 'Not defined in an open file'),
    h('span', { class: 'cq-pill ' + (g.summary.error ? 'bad' : serious_(g) ? 'no' : g.summary.info ? 'info' : 'ok'), title: `${g.summary.error} errors, ${g.summary.warning} warnings, ${g.summary.info} info` }, serious_(g) ? serious_(g).toLocaleString() : g.summary.info ? g.summary.info.toLocaleString() : '✓'))));
  for (const b of fileTabs.children) { const g = groups[[...fileTabs.children].indexOf(b)]; if (g && !g.id) { b.classList.add('q-nofiletab'); b.title = 'Findings about terms that the open files use, but that none of them defines (for example a class that is referenced and never declared).'; } }
  const fileName = group ? (group.id ? group.name : 'terms that no open file defines') : S.files.map(f => f.name).join(', ');

  // --- what there is to show: the checks with findings, Shapes (SHACL), Reasoner; the rest passed ---
  const mine = group ? group.checks : qd.checks;
  const failing = mine.filter(c => c.id !== 'shacl' && c.count).sort((x, y) => SEV_ORDER[x.severity] - SEV_ORDER[y.severity] || y.count - x.count);
  const passed = qd.checks.filter(c => c.id !== 'shacl' && !failing.some(f => f.id === c.id));
  const tally = { error: 0, warning: 0, info: 0 };
  failing.forEach(c => { tally[c.severity] += c.count; });
  const shacl = mine.find(c => c.id === 'shacl');

  // the parts add-ons fill (Shapes on loaded data, Reasoner) stay in the page all the time; only one is shown
  const panes = { checks: h('div', { class: 'q-pane q-detail' }), shapes: h('div', { class: 'q-pane' }), reason: h('div', { class: 'q-pane' }) };
  const marks = { checks: h('span', {}), shapes: h('span', { class: 'cq-pill' }), reason: h('span', { class: 'cq-pill' }) };
  // a count in the colour of the worst finding; a tick when there is none; nothing when the part has not been looked at
  const mark = (k, n, sev) => { marks[k].textContent = n == null ? '' : n ? Number(n).toLocaleString() : '✓'; marks[k].className = 'cq-pill ' + (n == null ? 'un' : n ? (sev === 'error' ? 'bad' : 'no') : 'ok'); };
  const sevPill = { error: 'bad', warning: 'no', info: 'info' };
  const items = new Map();                         // what can be chosen on the left → its row
  const note = h('p', { class: 'dr-note', hidden: '' }, 'The reasoner works on all open files together.');
  // each part has its own button to run it anew: the checks, the shapes (the reasoner brings its own)
  const again = (label, title) => h('button', { class: 'btn q-again', type: 'button', title, onclick: () => $('#qRun').click() }, label);
  const show = key => {
    if (!items.has(key)) key = items.keys().next().value;
    S.qSel = key;
    for (const [k, el] of items) { el.classList.toggle('sel', k === key); if (k === key) el.setAttribute('aria-current', 'true'); else el.removeAttribute('aria-current'); }
    panes.shapes.hidden = key !== 'shapes'; panes.reason.hidden = key !== 'reason'; panes.checks.hidden = key === 'shapes' || key === 'reason';
    note.hidden = !(key === 'reason' && groups.length);
    if (panes.checks.hidden) return;
    const c = failing.find(x => 'c:' + x.id === key);
    if (!c) {                                      // nothing wrong in Checks
      panes.checks.replaceChildren(h('div', { class: 'q-clean' }, h('span', { class: 'q-dot ok' }), h('div', {}, h('h3', {}, 'No problems found'), h('p', {}, `${passed.length} check${passed.length === 1 ? '' : 's'} passed for ${fileName}.`)), h('span', { class: 'dr-sp' }), again('Check again', 'Run the checks again')),
        h('ul', { class: 'q-plist' }, passed.map(x => h('li', {}, x.title))));
      return;
    }
    const fix = Q_FIX[c.id];
    panes.checks.replaceChildren(
      h('div', { class: 'cq-rhead' }, h('span', { class: 'cq-pill ' + sevPill[c.severity] }, `${c.severity} · ${c.count.toLocaleString()} finding${c.count === 1 ? '' : 's'}`), h('span', { class: 'dr-sp' }), again('Check again', 'Run the checks again')),
      h('h3', { class: 'q-h' }, c.title),
      h('p', { class: 'q-why' }, c.description),
      fix ? h('p', { class: 'q-fix' }, h('b', {}, 'Fix: '), fix) : null,
      h('div', { class: 'q-rows' }, c.items.map(it => qRow(it.severity || c.severity, qItemTerms(it), it.message))),
      c.count > c.items.length ? h('p', { class: 'dr-note' }, `Showing the first ${c.items.length} of ${c.count.toLocaleString()}. Download has them all.`) : null);
  };
  const item = (key, cls, label, right) => { const el = h('button', { type: 'button', class: 'cq-item ' + cls, onclick: () => show(key) }, h('span', { class: 'cq-dot' }), h('span', { class: 'cq-text' }, label), right); items.set(key, el); return el; };
  const sevCls = { error: 'bad', warning: 'no', info: 'info' };
  const left = h('div', { class: 'cq-left q-left' },
    h('div', { class: 'cq-items' },
      h('div', { class: 'q-lab' }, 'Checks'),
      failing.length ? failing.map(c => item('c:' + c.id, sevCls[c.severity], c.title, h('span', { class: 'cq-pill ' + sevPill[c.severity] }, c.count.toLocaleString())))
        : item('c:', 'ok', 'No problems found', h('span', { class: 'cq-pill ok' }, '✓')),
      h('div', { class: 'q-lab' }, 'Shapes'),
      item('shapes', 'un', qd.shapes ? `${qd.shapes} shape${qd.shapes === 1 ? '' : 's'} (SHACL)` : 'No shapes in the open files', marks.shapes),
      h('div', { class: 'q-lab' }, 'Reasoner'),
      item('reason', 'un', 'Contradictions and what follows', marks.reason),
      passed.length && failing.length ? [h('div', { class: 'q-lab' }, 'Passed'),
        h('details', { class: 'q-passed2' }, h('summary', {}, h('span', { class: 'cq-dot' }), `${passed.length} check${passed.length === 1 ? '' : 's'} passed`), h('ul', { class: 'q-plist' }, passed.map(c => h('li', {}, c.title))))] : null));

  // --- Shapes: SHACL on the files; add-ons add the loaded data below ---
  const counts = { files: shacl ? shacl.count : 0, filesSev: shacl && shacl.items.some(i => (i.severity || shacl.severity) === 'error') ? 'error' : 'warning', loaded: 0, loadedSev: 'warning' };
  const markShapes = () => mark('shapes', qd.shapes ? counts.files + counts.loaded : null, counts.files && counts.filesSev === 'error' || counts.loaded && counts.loadedSev === 'error' ? 'error' : 'warning');
  const loaded = h('div', { class: 'q-group', hidden: true });
  const shapesHead = () => h('div', { class: 'cq-rhead' }, h('h3', { class: 'q-h' }, 'Shapes'), h('span', { class: 'dr-sp' }), again('Check shapes again', 'Validate against the shapes again'));
  if (!qd.shapes) panes.shapes.append(shapesHead(), h('p', { class: 'q-why' }, 'No shapes in the open files. Open a shapes .ttl together with your files to validate against it.'));
  else {
    panes.shapes.append(shapesHead(), h('p', { class: 'q-why' }, `${qd.shapes} shape${qd.shapes === 1 ? '' : 's'} in the open files. Listed: what breaks a shape.`),
      h('div', { class: 'q-group' }, h('div', { class: 'q-gh' }, h('span', {}, group ? (group.id ? 'In ' + group.name : 'In terms no open file defines') : 'In the files'), h('span', { class: 'ct' }, shacl && shacl.count ? shacl.count.toLocaleString() : '✓')),
        qd.note ? h('div', { class: 'sq-err' }, qd.note) : null,
        shacl && shacl.count ? [h('div', { class: 'q-rows' }, shacl.items.map(it => qRow(it.severity || shacl.severity, qItemTerms(it), it.message))),
          shacl.count > shacl.items.length ? h('p', { class: 'q-desc q-more' }, `Showing the first ${shacl.items.length} of ${shacl.count.toLocaleString()}. Download has them all.`) : null]
          : (qd.note ? null : h('p', { class: 'q-empty' }, 'No term breaks a shape.'))),
      loaded);
  }
  markShapes();

  // --- Reasoner: filled by its add-on; without it, said plainly ---
  panes.reason.append(h('h3', { class: 'q-h' }, 'Reasoner'), h('p', { class: 'q-why' }, 'The reasoner is not part of this installation.'));

  // --- the line above: where the file stands, and which file it is ---
  const n = tally.error + tally.warning;
  const when = S.qualityAt ? new Date(S.qualityAt).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '';
  const strip = h('section', { class: 'cq-bar' }, h('div', { class: 'cq-sum' },
    n ? [h('strong', { class: 'cq-big ' + (tally.error ? 'bad' : 'gap') }, n.toLocaleString()), h('span', {}, `problem${n === 1 ? '' : 's'}`)]
      : [h('strong', { class: 'cq-big ok' }, '✓'), h('span', {}, tally.info ? 'No errors or warnings' : 'Clean')],
    h('span', { class: 'dr-note' }, `· ${tally.error} error${tally.error === 1 ? '' : 's'} · ${tally.warning} warning${tally.warning === 1 ? '' : 's'} · ${tally.info} info${when ? ' · checked ' + when : ''}`),
    h('span', { class: 'cq-file' }, h('span', { class: 'dr-note' }, 'for'), h('code', {}, fileName),
      group && !group.id ? null : h('button', { class: 'btn link', type: 'button', title: 'Open another file in the Files panel', onclick: e => { e.stopPropagation(); toggleFilesPanel(true); } }, 'Other file…'))),
    h('span', { class: 'dr-sp' }), qDownloadLink());

  $('#qList').replaceChildren(strip, h('section', { class: 'cq-grid q-grid' }, left, h('div', { class: 'cq-right q-right' }, note, panes.checks, panes.shapes, panes.reason)));
  show(S.qSel);
  // add-ons fill their part: `loaded` is the place for findings on loaded data, setLoaded gives their count to the list
  const ui = { panes, mark, loaded, row: qRow, setLoaded: (m, sev) => { counts.loaded = m; counts.loadedSev = sev || 'warning'; markShapes(); } };
  OntoDesk.hooks.quality.forEach(fn => fn(qd, ui));
}
