// The Quality tab: three parts with one look. Checks (findings about the files), Shapes (SHACL, on the files
// and on loaded data) and Reasoner. Each part has its own sub-tab with a count, or a tick when it is clean.
'use strict';

/* ---------- quality checks ---------- */
const SEV_ORDER = { error: 0, warning: 1, info: 2 };
const Q_TABS = [['checks', 'Checks'], ['shapes', 'Shapes'], ['reason', 'Reasoner']];
async function loadQuality() {
  if (!S) return;
  const view = S;
  S.qualityLoading = true;
  $('#qList').replaceChildren(h('p', { class: 'loading' }, 'Checking…'));
  { const ft = $('#qFiles'); if (ft) ft.hidden = true; }      // the tabs of the files come back with the answer
  try {
    const qd = await api('/api/quality?files=' + S.fileIds.join(','));
    if (S !== view) return;
    S.quality = qd;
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
  const dl = $('#qDownload');                      // every issue, also those past the first ones shown here
  dl.hidden = !(sm.error + sm.warning + sm.info);
  dl.href = '/api/quality/download?files=' + S.fileIds.join(',');
  dl.setAttribute('download', '');

  // the three parts, their sub-tabs and the count each shows
  const panes = Object.fromEntries(Q_TABS.map(([k]) => [k, h('div', { class: 'q-pane', role: 'tabpanel' })]));
  const marks = Object.fromEntries(Q_TABS.map(([k]) => [k, h('span', { class: 'q-mark' })]));
  const tabs = Object.fromEntries(Q_TABS.map(([k, label]) => [k, h('button', { type: 'button', role: 'tab', onclick: () => show(k) }, label, marks[k])]));
  const show = k => { S.qTab = k; for (const [t] of Q_TABS) { panes[t].hidden = t !== k; tabs[t].classList.toggle('on', t === k); tabs[t].setAttribute('aria-selected', String(t === k)); } };
  // a count in the colour of the worst finding; a tick when there is none; nothing when the part has not been looked at
  const mark = (k, n, sev) => { marks[k].textContent = n == null ? '' : n ? Number(n).toLocaleString() : '✓'; marks[k].className = 'q-mark ' + (n == null ? '' : n ? (sev || 'warning') : 'ok'); };

  // --- several files open: a tab per file; Checks and Shapes then show what belongs to the chosen file ---
  const groups = qd.byFile || [];
  const group = groups.length ? (groups.find(g => (g.id || '') === S.qFile) || groups[0]) : null;
  const total = g => g.summary.error + g.summary.warning;
  let fileTabs = $('#qFiles');
  if (!fileTabs) { fileTabs = h('div', { id: 'qFiles', class: 'cq-tabs q-files', role: 'tablist', 'aria-label': 'Open files' }); $('#qSummary').parentNode.before(fileTabs); }
  fileTabs.hidden = !group;
  fileTabs.replaceChildren(...groups.map(g => h('button', { type: 'button', role: 'tab', class: 'cq-tab' + (g === group ? ' on' : ''), 'aria-selected': String(g === group), onclick: () => { S.qFile = g.id || ''; renderQuality(); } },
    h('span', {}, g.id ? g.name : 'Other terms'),
    h('span', { class: 'cq-pill ' + (g.summary.error ? 'bad' : total(g) ? 'no' : 'ok'), title: `${g.summary.error} errors, ${g.summary.warning} warnings, ${g.summary.info} info` }, total(g) ? total(g).toLocaleString() : '✓'))));

  // --- Checks: what the app finds wrong in the files (SHACL has its own part) ---
  const mine = group ? group.checks : qd.checks;
  const failing = mine.filter(c => c.id !== 'shacl' && c.count).sort((a, b) => SEV_ORDER[a.severity] - SEV_ORDER[b.severity] || b.count - a.count);
  const passed = qd.checks.filter(c => c.id !== 'shacl' && !failing.some(f => f.id === c.id));
  const tally = { error: 0, warning: 0, info: 0 };
  failing.forEach(c => { tally[c.severity] += c.count; });
  panes.checks.append(
    group && !group.id ? h('p', { class: 'q-desc' }, 'Findings about terms that none of the open files defines.') : '',
    h('p', { class: 'q-line' }, ['error', 'warning', 'info'].map(k => h('span', { class: 'q-tally' }, h('span', { class: 'q-dot ' + k }), `${tally[k].toLocaleString()} ${k}${k !== 'info' && tally[k] !== 1 ? 's' : ''}`))),
    ...(failing.length ? failing.map(c => {
      const det = h('details', { class: 'q-check' },
        h('summary', {}, h('span', { class: 'q-dot ' + c.severity, title: c.severity }), h('span', { class: 'q-title' }, c.title), h('span', { class: 'ct' }, c.count.toLocaleString())),
        h('p', { class: 'q-desc' }, c.description),
        // the findings scroll inside their own box, so a long list does not push the other checks off the page
        h('div', { class: 'q-rows' }, c.items.map(it => qRow(it.severity || c.severity, qItemTerms(it), it.message))),
        c.count > c.items.length ? h('p', { class: 'q-desc q-more' }, `Showing the first ${c.items.length} of ${c.count.toLocaleString()}. Download has them all.`) : null);
      // one check open at a time: opening one closes the others, and brings it into view
      det.addEventListener('toggle', () => {
        if (!det.open) return;
        for (const other of det.parentNode.querySelectorAll('details.q-check[open]')) if (other !== det) other.open = false;
        det.scrollIntoView({ block: 'nearest' });
      });
      return det;
    }) : [h('p', { class: 'q-empty' }, 'No problems found.')]),
    passed.length ? h('details', { class: 'q-check q-passed' }, h('summary', {}, h('span', { class: 'q-dot ok' }), h('span', { class: 'q-title' }, `${passed.length} check${passed.length === 1 ? '' : 's'} passed`)),
      h('ul', {}, passed.map(c => h('li', {}, c.title)))) : '');
  mark('checks', tally.error + tally.warning, tally.error ? 'error' : 'warning');

  // --- Shapes: SHACL on the files; add-ons add the loaded data below ---
  const shacl = mine.find(c => c.id === 'shacl');
  const counts = { files: shacl ? shacl.count : 0, filesSev: shacl && shacl.items.some(i => (i.severity || shacl.severity) === 'error') ? 'error' : 'warning', loaded: 0, loadedSev: 'warning' };
  const markShapes = () => mark('shapes', qd.shapes ? counts.files + counts.loaded : null, counts.files && counts.filesSev === 'error' || counts.loaded && counts.loadedSev === 'error' ? 'error' : 'warning');
  const loaded = h('div', { class: 'q-group', hidden: true });
  if (!qd.shapes) panes.shapes.append(h('p', { class: 'q-empty' }, 'No shapes in the open files. Open a shapes .ttl together with your files to validate against it.'));
  else {
    panes.shapes.append(h('p', { class: 'q-line' }, `${qd.shapes} shape${qd.shapes === 1 ? '' : 's'} in the open files.`),
      h('div', { class: 'q-group' }, h('div', { class: 'q-gh' }, h('span', {}, group ? (group.id ? 'In ' + group.name : 'In terms no open file defines') : 'In the files'), h('span', { class: 'ct' }, shacl && shacl.count ? shacl.count.toLocaleString() : '✓')),
        qd.note ? h('div', { class: 'sq-err' }, qd.note) : null,
        shacl && shacl.count ? [h('div', { class: 'q-rows' }, shacl.items.map(it => qRow(it.severity || shacl.severity, qItemTerms(it), it.message))),
          shacl.count > shacl.items.length ? h('p', { class: 'q-desc q-more' }, `Showing the first ${shacl.items.length} of ${shacl.count.toLocaleString()}. Download has them all.`) : null]
          : (qd.note ? null : h('p', { class: 'q-empty' }, 'No term in the files breaks a shape.'))),
      loaded);
  }
  markShapes();

  // --- Reasoner: filled by its add-on; without it, said plainly ---
  panes.reason.append(h('p', { class: 'q-empty' }, 'The reasoner is not part of this installation.'));
  if (group) marks.reason.title = 'The reasoner works on all open files together';

  $('#qSummary').replaceChildren(...Q_TABS.map(([k]) => tabs[k]));
  $('#qList').replaceChildren(...Q_TABS.map(([k]) => panes[k]));
  show(Q_TABS.some(([k]) => k === S.qTab) ? S.qTab : 'checks');
  // add-ons fill their part: `loaded` is the place for findings on loaded data, setLoaded gives their count to the sub-tab
  const ui = { panes, mark, loaded, row: qRow, setLoaded: (n, sev) => { counts.loaded = n; counts.loadedSev = sev || 'warning'; markShapes(); } };
  OntoDesk.hooks.quality.forEach(fn => fn(qd, ui));
}
