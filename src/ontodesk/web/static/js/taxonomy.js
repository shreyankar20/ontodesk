/* The Taxonomy stage: the terms of the vocabulary arranged from broad to narrow. Each term has at most one broader
   term. The tree is built by dragging, by "Move…", or by taking the app's proposals. */
(function () {
'use strict';

function startTaxonomy() {
  const R = window.OntoDesk;
  const put = (el, ...kids) => el.replaceChildren(...kids.flat().filter(k => k != null && k !== false));
  const page = $('#taxPage');
  const allowed = () => !R.guardEdit || R.guardEdit();
  const send = (path, body) => api(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const count = (n, one, many) => `${Number(n).toLocaleString()} ${n === 1 ? one : many || one + 's'}`;
  const STATUS = { draft: 'Draft', reviewed: 'Reviewed', approved: 'Approved' };
  let data = null;                  // what the server says: roots, loose, counts
  let byIri = new Map();            // every term on the page, with its node (or null when it is not placed)
  let parentOf = new Map();
  const shut = new Set();           // trees that are folded; a tree is open until someone folds it
  let sel = null;                   // the term picked
  let q = '';
  let dragging = null;
  const tsearch = $('#tsearch');

  const walk = (nodes, parent, out) => { for (const n of nodes) { out.push(n); byIri.set(n.iri, n); parentOf.set(n.iri, parent); walk(n.children, n, out); } return out; };
  const under = (n, iri) => n.children.some(c => c.iri === iri || under(c, iri));      // iri stands somewhere below n

  async function show() {
    try { data = await api('/api/taxonomy'); }
    catch (e) { put(page, h('p', { class: 'err' }, e.message)); return; }
    byIri = new Map(); parentOf = new Map();
    walk(data.roots, null, []);
    for (const t of data.loose) { byIri.set(t.iri, { ...t, children: [], count: 0, loose: true }); parentOf.set(t.iri, null); }
    if (sel && !byIri.has(sel)) sel = null;
    for (let p = sel && parentOf.get(sel); p; p = parentOf.get(p.iri)) shut.delete(p.iri);      // the way to the term picked stands open
    paint();
    const cur = sel && page.querySelector(`[data-iri="${CSS.escape(sel)}"]`);
    if (cur) cur.scrollIntoView({ block: 'nearest' });
    if (R.refreshShell) R.refreshShell();
  }
  R.taxonomyStage = show;
  R.taxonomyOpen = iri => { sel = iri; tsearch.value = ''; q = ''; if (R.stageNow() === 'tax') show(); else R.stage('tax'); };      // from a term elsewhere to its place here

  // ---------- moving ----------
  async function move(iris, broader, done) {
    if (!allowed()) return;
    try {
      const r = await send('/api/taxonomy/move', { iris, broader });
      if (r.refused.length) toast(`${r.refused[0].label} stays: ${r.refused[0].why}.`, true);
      else if (r.moved) toast(done || (broader ? `Placed under ${byIri.get(broader).label}.` : 'Moved to the top.'));
      if (broader) shut.delete(broader);
      await show();
    } catch (e) { toast(e.message, true); }
  }

  // a window to pick the broader term: a field to type in, and the terms that fit
  const dlg = h('dialog', { class: 'ontodesk tx-dlg' });
  document.body.append(dlg);
  function pick(term) {
    const all = [...byIri.values()].filter(t => t.iri !== term.iri && !under(term, t.iri)).sort((a, b) => a.label.localeCompare(b.label));
    const find = h('input', { type: 'search', placeholder: 'Type a name', autocomplete: 'off', 'aria-label': 'Find the broader term' });
    const list = h('div', { class: 'tx-pick', role: 'listbox' });
    const draw = () => {
      const want = find.value.trim().toLowerCase();
      const hits = all.filter(t => !want || t.label.toLowerCase().includes(want)).slice(0, 60);
      put(list, hits.length ? hits.map(t => h('button', { type: 'button', role: 'option', class: 'tx-opt', onclick: () => { dlg.close(); move([term.iri], t.iri); } },
        h('strong', {}, t.label), h('span', {}, t.definition || 'No definition'))) : h('p', { class: 'dt-empty' }, 'No term with that name.'));
    };
    find.addEventListener('input', draw);
    find.addEventListener('keydown', e => { if (e.key === 'Enter') { const first = list.querySelector('.tx-opt'); if (first) first.click(); } });
    put(dlg, h('div', { class: 'body' }, h('h2', {}, `Place ${term.label} under…`), h('p', { class: 'chg-note' }, 'Pick the broader term. A term cannot go under one of its own narrower terms, so those are not listed.'), find, list,
      h('div', { class: 'foot' }, parentOf.get(term.iri) ? h('button', { class: 'btn left', type: 'button', onclick: () => { dlg.close(); move([term.iri], null); } }, 'Move to the top') : null,
        h('button', { class: 'btn', type: 'button', onclick: () => dlg.close() }, 'Cancel'))));
    draw();
    if (!dlg.open) dlg.showModal();
    find.focus();
  }

  // ---------- proposals ----------
  async function proposals() {
    let got;
    try { got = (await api('/api/taxonomy/proposals')).proposals; } catch (e) { toast(e.message, true); return; }
    const items = got.map(p => ({ p, on: true }));
    const err = h('div', { class: 'err', role: 'alert' }), note = h('span', { class: 'dt-muted' });
    const take = h('button', { class: 'btn primary', type: 'button' }, 'Place');
    const tell = () => { const n = items.filter(i => i.on).length; note.textContent = n ? `${count(n, 'term')} ticked` : 'Nothing ticked'; take.disabled = !n; take.textContent = n ? `Place ${count(n, 'term')}` : 'Place'; };
    const KIND = { document: ['A document says so', 'When these terms were read from a document, it said what each is a kind of.'], name: ['The name says so', 'The name of the term ends or opens with the name of another term.'] };
    const row = i => {
      const tick = h('input', { type: 'checkbox', 'aria-label': `Place ${i.p.childLabel} under ${i.p.parentLabel}` }); tick.checked = i.on;
      tick.addEventListener('change', () => { i.on = tick.checked; tell(); });
      const no = h('button', { class: 'btn link', type: 'button', title: 'Do not propose this again', onclick: async () => {
        if (!allowed()) return;
        try { await send('/api/taxonomy/dismiss', { pairs: [{ child: i.p.child, parent: i.p.parent }] }); items.splice(items.indexOf(i), 1); draw(); } catch (e) { err.textContent = e.message; }
      } }, 'Not this');
      return h('label', { class: 'tx-prop' }, tick, h('span', { class: 'tx-pair' }, h('strong', {}, i.p.childLabel), h('span', { class: 'tx-arrow', 'aria-hidden': 'true' }, 'under'), h('strong', {}, i.p.parentLabel)), h('span', { class: 'tx-why' }, i.p.why), no);
    };
    const listEl = h('div', { class: 'tx-props' });
    const draw = () => {
      put(listEl, items.length ? ['document', 'name'].flatMap(k => { const mine = items.filter(i => i.p.kind === k); return mine.length ? [h('div', { class: 'as-group' }, h('strong', {}, `${KIND[k][0]} (${mine.length})`), h('span', {}, KIND[k][1])), ...mine.map(row)] : []; })
        : h('p', { class: 'dt-empty' }, 'No proposals. Terms get one when a document says what they are a kind of, or when their name ends with the name of another term.'));
      tell();
    };
    take.addEventListener('click', async () => {
      if (!allowed()) return;
      take.disabled = true; err.textContent = '';
      try {
        const r = await send('/api/taxonomy/accept', { pairs: items.filter(i => i.on).map(i => ({ child: i.p.child, parent: i.p.parent })) });
        dlg.close();
        toast(`Placed ${count(r.moved, 'term')}` + (r.refused.length ? `; ${count(r.refused.length, 'term')} left as they are.` : '.'));
        await show();
      } catch (e) { err.textContent = e.message; take.disabled = false; }
    });
    const all = on => h('button', { class: 'btn link', type: 'button', onclick: () => { items.forEach(i => { i.on = on; }); draw(); } }, on ? 'all' : 'none');
    put(dlg, h('div', { class: 'body' }, h('h2', {}, 'Where terms could belong'),
      h('p', { class: 'chg-note' }, `${count(items.length, 'proposal')}. Nothing is placed until you say so. Untick what is wrong; "Not this" stops a proposal from coming back.`),
      items.length ? h('p', { class: 'as-picks' }, 'Tick: ', all(true), all(false)) : null, listEl, err,
      h('div', { class: 'foot' }, h('span', { class: 'left' }, note), h('button', { class: 'btn', type: 'button', onclick: () => dlg.close() }, 'Close'), take)));
    draw();
    if (!dlg.open) dlg.showModal();
  }

  // ---------- the page ----------
  const dot = status => h('i', { class: 'tx-dot ' + status, title: STATUS[status] || status });
  const match = t => !q || t.label.toLowerCase().includes(q) || (t.alt || []).some(a => a.toLowerCase().includes(q));
  const holds = n => match(n) || n.children.some(holds);        // the term or something below it fits the search

  function dragProps(t) {
    return { draggable: 'true',
      ondragstart: e => { dragging = t.iri; e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', t.label); e.currentTarget.classList.add('drag'); page.classList.add('tx-dragging'); },
      ondragend: e => { dragging = null; e.currentTarget.classList.remove('drag'); page.classList.remove('tx-dragging'); page.querySelectorAll('.over').forEach(x => x.classList.remove('over')); } };
  }
  const canDrop = target => dragging && dragging !== target && !(byIri.get(dragging) && under(byIri.get(dragging), target));
  function dropProps(target) {         // target: the term to drop under, or null for the top
    return {
      ondragover: e => { if (target === null ? dragging && parentOf.get(dragging) : canDrop(target)) { e.preventDefault(); e.dataTransfer.dropEffect = 'move'; e.currentTarget.classList.add('over'); } },
      ondragleave: e => e.currentTarget.classList.remove('over'),
      ondrop: e => { e.preventDefault(); e.currentTarget.classList.remove('over'); const what = dragging; dragging = null; if (what && what !== target) move([what], target); } };
  }

  function rowOf(n, depth) {
    const has = n.children.length > 0, open = q ? true : !shut.has(n.iri);
    const fold = has ? h('button', { class: 'tx-fold', type: 'button', 'aria-expanded': String(open), 'aria-label': (open ? 'Fold ' : 'Open ') + n.label,
      onclick: e => { e.stopPropagation(); if (open) shut.add(n.iri); else shut.delete(n.iri); paint(); } }, open ? '▾' : '▸') : h('span', { class: 'tx-fold none' });
    const row = h('div', { class: 'tx-row' + (sel === n.iri ? ' sel' : '') + (q && match(n) ? ' hit' : ''), role: 'treeitem', tabindex: sel === n.iri ? '0' : '-1', 'data-iri': n.iri, 'aria-level': String(depth + 1),
      style: `--d:${depth}`, onclick: () => { sel = n.iri; paint(); }, ...dragProps(n), ...dropProps(n.iri) },
      fold, dot(n.status), h('span', { class: 'tx-name' }, n.label), has ? h('span', { class: 'tx-n', title: `${count(n.count, 'narrower term')} in all` }, String(n.count)) : null,
      h('span', { class: 'tx-acts' }, h('button', { class: 'btn link', type: 'button', onclick: e => { e.stopPropagation(); pick(n); } }, 'Move…')));
    return [row, ...(has && open ? n.children.filter(c => !q || holds(c)).flatMap(c => rowOf(c, depth + 1)) : [])];
  }

  function detail() {
    const t = sel && byIri.get(sel);
    if (!t) return h('div', { class: 'tx-card tx-detail none' }, h('p', { class: 'dt-muted' }, 'Pick a term to see what it means and where it stands.'));
    const up = parentOf.get(t.iri);
    const path = []; for (let p = up; p; p = parentOf.get(p.iri)) path.unshift(p.label);
    return h('div', { class: 'tx-card tx-detail' },
      h('div', { class: 'tx-dhead' }, dot(t.status), h('span', { class: 'vd-kind' }, STATUS[t.status] || t.status), h('span', { class: 'spacer' }),
        h('button', { class: 'btn link', type: 'button', onclick: () => { R.stage('vocab'); const v = $('#vsearch'); v.value = t.label; v.dispatchEvent(new Event('input')); } }, 'Open in Vocabulary')),
      h('h2', {}, t.label),
      h('p', { class: t.definition ? 'tx-def' : 'tx-def none' }, t.definition || 'No definition yet.'),
      h('div', { class: 'tx-where' }, h('span', { class: 'vd-label' }, 'Stands under'), h('span', {}, path.length ? path.join(' › ') : t.loose ? 'Not placed yet' : 'Nothing: it is the top of a tree')),
      t.children.length ? h('div', { class: 'tx-where' }, h('span', { class: 'vd-label' }, 'Narrower terms'), h('span', {}, t.children.slice(0, 12).map(c => c.label).join(', ') + (t.children.length > 12 ? ` and ${t.children.length - 12} more` : ''))) : null,
      h('div', { class: 'tx-dacts' }, h('button', { class: 'btn primary', type: 'button', onclick: () => pick(t) }, up ? 'Move…' : 'Place under…'),
        up ? h('button', { class: 'btn', type: 'button', onclick: () => move([t.iri], null) }, 'Move to the top') : null));
  }

  function paint() {
    if (!data) return;
    if (!data.total) {
      put(page, h('div', { class: 'vocab tx' }, h('div', { class: 'v0-head' }, h('h1', {}, 'Taxonomy'), h('p', {}, 'The terms of the vocabulary, arranged from broad to narrow.')),
        h('div', { class: 'tx-card tx-none' }, h('strong', {}, 'There are no terms yet.'), h('p', {}, 'The taxonomy arranges the terms of the vocabulary. Add or import terms first.'),
          h('button', { class: 'btn primary', type: 'button', onclick: () => R.stage('vocab') }, 'Open Vocabulary'))));
      return;
    }
    const roots = data.roots.filter(r => !q || holds(r)), loose = data.loose.filter(match);
    const everyOpen = !data.roots.some(function shutIn(n) { return (n.children.length && shut.has(n.iri)) || n.children.some(shutIn); });
    const head = h('div', { class: 'vt-head' },
      h('div', {}, R.wordsSwitch ? R.wordsSwitch('tax', data.total, data.placed) : null, h('h1', {}, 'Taxonomy'),
        h('p', {}, `${count(data.placed, 'term')} of ${data.total.toLocaleString()} placed` + (data.trees ? ` in ${count(data.trees, 'tree')}` : '') + (data.deepest > 1 ? `, ${data.deepest} levels deep` : '') + '. One broader term per term.')),
      h('div', { class: 'vc-acts' },
        h('button', { class: 'btn', type: 'button', title: 'Terms become classes, and the tree their hierarchy', onclick: () => R.vocabToOntology && R.vocabToOntology() }, 'Add to ontology…'),
        h('button', { class: 'btn', type: 'button', title: 'Take every term out, and with the terms the trees', onclick: () => R.vocabClear && R.vocabClear() }, 'Clear all…'),
        h('button', { class: 'btn', type: 'button', title: 'The terms with their trees: one file holds both', onclick: () => R.vocabExport && R.vocabExport() }, 'Export…'),
        data.roots.length ? h('button', { class: 'btn', type: 'button', onclick: () => { if (everyOpen) [...byIri.values()].forEach(n => { if (n.children.length) shut.add(n.iri); }); else shut.clear(); paint(); } }, everyOpen ? 'Fold all' : 'Open all') : null,
        h('button', { class: 'btn' + (data.proposals ? ' primary' : ''), type: 'button', onclick: proposals }, data.proposals ? `Proposals · ${data.proposals}` : 'Proposals')));
    // the heading of the card is where a term is dropped to move it to the top: nothing appears or shifts while dragging
    const treeCard = h('div', { class: 'tx-card tx-tree' },
      h('div', { class: 'tx-chead tx-topzone', ...dropProps(null) }, h('strong', {}, 'Trees'), h('span', {}, q ? `${count(roots.length, 'tree')} with a match` : count(data.trees, 'tree')),
        h('span', { class: 'tx-tophint', 'aria-hidden': 'true' }, 'Drop here to move it to the top')),
      roots.length ? h('div', { class: 'tx-rows', role: 'tree', 'aria-label': 'Taxonomy' }, roots.flatMap(r => rowOf(r, 0)))
        : q ? h('p', { class: 'dt-empty' }, 'No term in a tree has that name.')
          : h('div', { class: 'tx-start' },
            data.proposals ? h('button', { class: 'v0-card main', type: 'button', onclick: proposals }, h('span', { class: 'v0-ico', 'aria-hidden': 'true' }, '✓'), h('strong', {}, `Start from ${count(data.proposals, 'proposal')}`),
              h('span', {}, 'The app found where terms could belong, from what documents said and from their names. Tick what is right.')) : null,
            h('div', { class: 'v0-card', role: 'note' }, h('span', { class: 'v0-ico', 'aria-hidden': 'true' }, '↳'), h('strong', {}, 'Build it by hand'),
              h('span', {}, 'Drag a term from the list on the right onto another term, or pick a term and press "Place under…". The first term you place something under becomes the top of a tree.'))));
    // dropping on a term here places under it, and so starts a tree; dropping on the heading takes a term out of its tree
    const looseCard = h('div', { class: 'tx-card tx-loose' },
      h('div', { class: 'tx-chead tx-topzone', ...dropProps(null) }, h('strong', {}, 'Not placed yet'), h('span', {}, q ? `${loose.length} of ${data.loose.length}` : String(data.loose.length)),
        h('span', { class: 'tx-tophint', 'aria-hidden': 'true' }, 'Drop here to take it out')),
      loose.length ? h('div', { class: 'tx-lrows' }, loose.slice(0, 400).map(t => h('div', { class: 'tx-lrow' + (sel === t.iri ? ' sel' : ''), tabindex: '0', 'data-iri': t.iri, onclick: () => { sel = t.iri; paint(); },
        ...dragProps(t), ...dropProps(t.iri) }, dot(t.status), h('span', { class: 'tx-name' }, t.label),
        h('button', { class: 'btn link', type: 'button', onclick: e => { e.stopPropagation(); pick(byIri.get(t.iri)); } }, 'Place…'))),
        loose.length > 400 ? h('p', { class: 'dt-muted tx-more' }, `${(loose.length - 400).toLocaleString()} more: search to narrow the list.`) : null)
        : h('p', { class: 'dt-empty' }, data.loose.length ? 'None with that name.' : 'Every term has its place.'));
    put(page, h('div', { class: 'vocab tx' }, head, h('div', { class: 'tx-split' }, treeCard, h('div', { class: 'tx-side' }, detail(), looseCard))));
    const cur = page.querySelector('.tx-row.sel, .tx-lrow.sel');
    if (cur && document.activeElement === document.body) cur.focus({ preventScroll: true });
  }

  // keys in the tree: up and down between terms, right opens, left folds or goes to the broader term, Enter moves
  page.addEventListener('keydown', e => {
    const row = e.target.closest && e.target.closest('.tx-row');
    if (!row || e.target !== row) return;
    const rows = [...page.querySelectorAll('.tx-row')], at = rows.indexOf(row), n = byIri.get(row.dataset.iri);
    const go = to => { if (to) { sel = to.dataset.iri; paint(); const el = page.querySelector(`.tx-row[data-iri="${CSS.escape(sel)}"]`); if (el) el.focus(); } };
    if (e.key === 'ArrowDown') { e.preventDefault(); go(rows[at + 1]); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); go(rows[at - 1]); }
    else if (e.key === 'ArrowRight' && n.children.length) { e.preventDefault(); if (shut.has(n.iri)) { shut.delete(n.iri); paint(); go(page.querySelector(`.tx-row[data-iri="${CSS.escape(n.iri)}"]`)); } else go(rows[at + 1]); }
    else if (e.key === 'ArrowLeft') { e.preventDefault(); if (n.children.length && !shut.has(n.iri)) { shut.add(n.iri); paint(); go(page.querySelector(`.tx-row[data-iri="${CSS.escape(n.iri)}"]`)); } else { const p = parentOf.get(n.iri); if (p) go(page.querySelector(`.tx-row[data-iri="${CSS.escape(p.iri)}"]`)); } }
    else if (e.key === 'Enter') { e.preventDefault(); pick(n); }
  });

  // the search field of the top bar belongs to the stage
  tsearch.addEventListener('input', () => { q = tsearch.value.trim().toLowerCase(); paint(); });
  tsearch.addEventListener('keydown', e => { if (e.key === 'Escape') { tsearch.value = ''; tsearch.dispatchEvent(new Event('input')); tsearch.blur(); } });
  (R.hooks.stage = R.hooks.stage || []).push(name => {
    $('#tsearchBox').hidden = name !== 'tax';
    if (name === 'tax') { $('#searchBox').hidden = true; show(); }
  });
  document.addEventListener('keydown', e => {
    if (e.key === '/' && R.stageNow && R.stageNow() === 'tax' && !/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName) && !document.querySelector('dialog[open]')) { e.preventDefault(); tsearch.focus(); }
  });
  if (R.stageNow && R.stageNow() === 'tax') { $('#tsearchBox').hidden = false; $('#searchBox').hidden = true; show(); }
}

if (window.OntoDesk && window.OntoDesk.ready) startTaxonomy(); else document.addEventListener('ontodesk-ready', startTaxonomy, { once: true });
})();
