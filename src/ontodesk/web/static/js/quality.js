// The Quality tab.
'use strict';

/* ---------- quality checks ---------- */
const SEV_ORDER = { error: 0, warning: 1, info: 2 };
async function loadQuality() {
  if (!S) return;
  const view = S;
  S.qualityLoading = true;
  $('#qList').replaceChildren(h('p', { class: 'loading' }, 'Checking…'));
  try {
    const qd = await api('/api/quality?files=' + S.fileIds.join(','));
    if (S !== view) return;
    S.quality = qd;
    renderQuality();
  } catch (err) {
    if (S === view) $('#qList').replaceChildren(h('div', { class: 'sq-err' }, err.message));
  } finally { if (S === view) S.qualityLoading = false; }
}
function renderQuality() {
  const qd = S.quality, sm = qd.summary, badge = $('#qBadge');
  const serious = sm.error + sm.warning;
  badge.hidden = false;
  badge.textContent = serious ? serious.toLocaleString() : '✓';
  badge.className = 'qbadge' + (sm.error ? ' err' : serious ? '' : ' ok');
  badge.title = `${sm.error} errors, ${sm.warning} warnings, ${sm.info} info`;
  $('#qSummary').replaceChildren(
    h('span', { class: 'sev error' }, sm.error.toLocaleString(), ' error', sm.error === 1 ? '' : 's'),
    h('span', { class: 'sev warning' }, sm.warning.toLocaleString(), ' warning', sm.warning === 1 ? '' : 's'),
    h('span', { class: 'sev info' }, sm.info.toLocaleString(), ' info'));
  const dl = $('#qDownload');                      // every issue, also those past the first ones shown here
  dl.hidden = !(sm.error + sm.warning + sm.info);
  dl.href = '/api/quality/download?files=' + S.fileIds.join(',');
  dl.setAttribute('download', '');
  const failing = qd.checks.filter(c => c.count).sort((a, b) => SEV_ORDER[a.severity] - SEV_ORDER[b.severity] || b.count - a.count);
  const passed = qd.checks.filter(c => !c.count);
  const blocks = failing.map((c, i) => {
    const det = h('details', { class: 'q-check ' + c.severity },
      h('summary', {}, h('span', { class: 'sev ' + c.severity }, c.severity), h('span', {}, c.title), h('span', { class: 'ct' }, c.count.toLocaleString())),
      h('p', { class: 'q-desc' }, c.description),
      c.items.map(it => h('div', { class: 'q-item' },
        h('div', { class: 'chips' },
          // nodesLabel: the item is about it.node, and it.nodes are related terms (e.g. "used by");
          // otherwise it.nodes are the group the item is about (duplicate labels, cycles)
          it.nodes && it.nodes.length && !it.nodesLabel ? capChips(it.nodes, 6, { keepTab: true })
            : (it.node ? nodeChip(it.node, { keepTab: true }) : h('code', { title: it.iri }, it.display)),
          it.nodesLabel && it.nodes && it.nodes.length ? [h('span', { class: 'hint' }, it.nodesLabel), capChips(it.nodes, 6, { keepTab: true })] : null,
          it.example ? h('span', { class: 'hint' }, 'e.g. used by') : null,
          it.example ? nodeChip(it.example, { keepTab: true }) : null,
          it.severity && it.severity !== c.severity ? h('span', { class: 'sev ' + it.severity }, it.severity) : null),
        h('div', { class: 'msg' }, it.message))),
      c.count > c.items.length ? h('p', { class: 'q-desc', style: 'padding-top:8px' }, `Showing the first ${c.items.length} of ${c.count.toLocaleString()}.`) : null);
    if (c.severity !== 'info' && i < 2) det.open = true;
    return det;
  });
  $('#qList').replaceChildren(...[
    qd.note ? h('div', { class: 'sq-err' }, qd.note) : null,
    ...(blocks.length ? blocks : [h('p', { class: 'hint' }, 'No problems found.')]),
    passed.length ? h('div', { class: 'q-passed' }, `Passed (${passed.length}):`, h('ul', {}, passed.map(c => h('li', {}, c.title)))) : null,
    h('p', { class: 'hint', style: 'margin-top:12px' }, qd.shapes
      ? `SHACL: validated against ${qd.shapes} shape${qd.shapes === 1 ? '' : 's'} found in the open files.`
      : 'SHACL: no shapes in the open files. Open a shapes .ttl and view it together with your data to validate against it.')].filter(Boolean));
}
