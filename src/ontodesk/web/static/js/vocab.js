/* The Vocabulary stage: the words an organisation uses. Terms with a definition, other names, a source and a
   status; kept in vocabulary.ttl in the workspace. Import from a spreadsheet, a SKOS file or glossary text, and
   find the same term under two names. */
(function () {
'use strict';

function startVocab() {
  const R = window.OntoDesk;
  const put = (el, ...kids) => el.replaceChildren(...kids.flat().filter(k => k != null && k !== false));      // nothing for null, never the word
  const page = $('#vocabPage');
  const allowed = () => !R.guardEdit || R.guardEdit();
  const send = (path, method, body) => api(path, { method, headers: { 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined });
  const count = (n, one, many) => `${Number(n).toLocaleString()} ${n === 1 ? one : many || one + 's'}`;
  const STATES = [['draft', 'Draft'], ['reviewed', 'Reviewed'], ['approved', 'Approved']];
  const text = (value, attrs = {}) => h('input', { type: 'text', autocomplete: 'off', value: value == null ? '' : String(value), ...attrs });
  const field = (label, control, hint) => h('label', { class: 'vc-field' }, h('span', {}, label), control, hint ? h('span', { class: 'vc-hint' }, hint) : null);
  let data = null, sel = null, adding = false, q = '', only = '', picks = new Set();
  // what the list shows: a source, flags (no definition, suggested, possible duplicate), the order, the page
  let src = '', flags = new Set(), sort = { by: 'label', dir: 1 }, pageNo = 0, perPage = 50;
  try { perPage = [50, 100, 200].includes(+localStorage.getItem('ontodesk.vocab.per')) ? +localStorage.getItem('ontodesk.vocab.per') : 50; } catch (_) { /* no storage: the default */ }
  const FLAGS = [['nodef', 'No definition', t => !t.definition.trim()], ['suggested', 'Suggested', t => t.suggested], ['dup', 'Possible duplicate', t => t.duplicate]];
  const RANK = { draft: 0, reviewed: 1, approved: 2 };

  async function load() {
    data = await api('/api/vocab');
    if (sel && !data.terms.some(t => t.iri === sel)) sel = null;
    picks = new Set([...picks].filter(i => data.terms.some(t => t.iri === i)));
    if (R.refreshShell) R.refreshShell();
    if (typeof refreshFiles === 'function') refreshFiles();          // vocabulary.ttl is a file of the workspace like any other
  }
  async function show() {
    try { await load(); } catch (err) { put(page, h('div', { class: 'home-head' }, h('h1', {}, 'Vocabulary')), h('p', { class: 'err' }, err.message)); return; }
    paint();
  }
  R.vocabStage = show;

  // ---------- the search field of the top bar: in this stage it searches the vocabulary ----------
  const vsearch = $('#vsearch');
  let listPainter = null, closeDetail = () => {}, autoTick = null;      // autoTick: the row ticked because it was opened, not by hand
  vsearch.addEventListener('input', () => { q = vsearch.value.trim().toLowerCase(); pageNo = 0; if (listPainter && data && data.terms.length) listPainter(); });
  vsearch.addEventListener('keydown', e => { if (e.key === 'Escape') { vsearch.value = ''; vsearch.dispatchEvent(new Event('input')); vsearch.blur(); } else if (e.key === 'ArrowDown' || e.key === 'Enter') { const r = page.querySelector('.vc-row[data-iri]'); if (r) { e.preventDefault(); r.focus(); r.click(); } } });
  (R.hooks.stage = R.hooks.stage || []).push(name => { $('#vsearchBox').hidden = name !== 'vocab'; $('#searchBox').hidden = name === 'vocab'; });

  // ---------- the page ----------
  const matches = () => data.terms.filter(t => (!only || t.status === only) && (!src || t.source === src) && FLAGS.every(([k, , test]) => !flags.has(k) || test(t))
    && (!q || [t.label, t.definition, t.source, ...t.alt].some(x => x.toLowerCase().includes(q))));
  const ordered = rows => {
    const key = { label: t => t.label.toLowerCase(), definition: t => (t.definition ? '1' : '0') + t.label.toLowerCase(), source: t => (t.source || '￿').toLowerCase(), status: t => RANK[t.status] }[sort.by];
    return [...rows].sort((x, y) => { const a = key(x), b2 = key(y); return (a < b2 ? -1 : a > b2 ? 1 : x.label.toLowerCase() < y.label.toLowerCase() ? -1 : 1) * sort.dir; });
  };
  async function markStatus(iris, s) {
    if (!allowed()) return;
    try {
      const r = await send('/api/vocab/status', 'POST', { iris, status: s });
      const why = {}; for (const x of r.refused || []) why[x.why] = (why[x.why] || 0) + 1;
      const left = Object.entries(why).map(([w, n]) => `${n} (${/definition/.test(w) ? 'no definition' : 'possible duplicate'})`).join(', ');
      toast((r.changed ? `${count(r.changed, 'term')} ${s}.` : `None marked ${s}.`) + (left ? ` Skipped ${left}.` : ''), !r.changed);
      picks.clear(); await show();
    } catch (err) { toast(err.message, true); }
  }
  function paint() {
    const terms = data.terms;
    if (!terms.length && !adding) { paintEmpty(); return; }
    listPainter = () => paintList();
    const chip = (k, label, n) => h('button', { type: 'button', class: 'vt-tab' + (only === k ? ' on' : ''), 'aria-pressed': String(only === k), onclick: () => { only = k; pageNo = 0; paint(); } }, label, h('span', {}, String(n)));
    const flag = ([k, label, test]) => { const n = terms.filter(test).length; return n || flags.has(k) ? h('button', { type: 'button', class: 'vc-chip flag' + (flags.has(k) ? ' on' : ''), 'aria-pressed': String(flags.has(k)), onclick: () => { if (flags.has(k)) flags.delete(k); else flags.add(k); pageNo = 0; paint(); } }, label, h('span', {}, String(n))) : null; };
    const srcSel = data.sources.length > 1 || src ? h('select', { class: 'vc-src', 'aria-label': 'Source' }, h('option', { value: '' }, 'All sources'), data.sources.map(s => h('option', { value: s }, s))) : null;
    if (srcSel) { srcSel.value = src; srcSel.addEventListener('change', () => { src = srcSel.value; pageNo = 0; paint(); }); }
    const listEl = h('div', { class: 'vc-list', role: 'table', 'aria-label': 'Terms' }), bulk = h('div', { class: 'vc-bulk' }), detail = h('div', { class: 'vc-detail' }), pager = h('div', { class: 'vc-pager' });
    const split = h('div', { class: 'vc-split' + (sel || adding ? ' open' : '') });
    closeDetail = () => {
      if (autoTick && picks.size === 1 && picks.has(autoTick)) picks.delete(autoTick);
      autoTick = null; sel = null; adding = false; split.classList.remove('open');
      for (const r of listEl.querySelectorAll('.vc-row[data-iri]')) { r.classList.remove('sel'); r.querySelector('input[type=checkbox]').checked = picks.has(r.dataset.iri); }
      paintBulk();
    };
    let shown = [];                                  // the rows of this page, in order
    function select(iri, focus) {
      sel = iri; adding = false;
      // the open term is the ticked one, unless several are ticked by hand
      if (autoTick && autoTick !== iri && picks.size === 1 && picks.has(autoTick)) picks.delete(autoTick);
      if (iri && picks.size === 0) { picks.add(iri); autoTick = iri; }
      for (const r of listEl.querySelectorAll('.vc-row[data-iri]')) { r.classList.toggle('sel', r.dataset.iri === iri); r.querySelector('input[type=checkbox]').checked = picks.has(r.dataset.iri); }
      paintBulk();
      split.classList.toggle('open', !!iri);
      paintDetail(detail);
      if (focus) { const r = listEl.querySelector(`.vc-row[data-iri="${CSS.escape(iri)}"]`); if (r) r.focus(); }
    }
    function editDefinition(t, cell) {
      // the definition is changed where it stands: Enter saves, Escape leaves it
      if (!allowed() || cell.querySelector('textarea')) return;
      const box = h('textarea', { rows: '3', spellcheck: 'true', 'aria-label': 'Definition of ' + t.label }, t.definition);
      let done = false;
      const end = async save => {
        if (done) return; done = true;
        if (save && box.value.trim() !== t.definition) {
          try { const got = await send('/api/vocab/terms', 'PUT', { iri: t.iri, definition: box.value.trim() }); if (got.moved) toast(`${got.label} is ${got.status} again.`); await show(); return; }
          catch (err) { toast(err.message, true); }
        }
        paintList();
      };
      box.addEventListener('click', e => e.stopPropagation());
      box.addEventListener('keydown', e => { e.stopPropagation(); if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); end(true); } else if (e.key === 'Escape') end(false); });
      box.addEventListener('blur', () => end(true));
      put(cell, box); box.focus(); box.setSelectionRange(box.value.length, box.value.length);
    }
    function paintList() {
      const all = ordered(matches());
      const pages = Math.max(1, Math.ceil(all.length / perPage));
      pageNo = Math.min(pageNo, pages - 1);
      shown = all.slice(pageNo * perPage, (pageNo + 1) * perPage);
      const head = (by, label) => h('button', { type: 'button', class: 'vc-th' + (sort.by === by ? ' on' : ''), title: 'Sort by ' + label.toLowerCase(), 'aria-sort': sort.by === by ? (sort.dir > 0 ? 'ascending' : 'descending') : 'none',
        onclick: () => { sort = { by, dir: sort.by === by ? -sort.dir : 1 }; pageNo = 0; paintList(); } }, label, sort.by === by ? h('span', { 'aria-hidden': 'true' }, sort.dir > 0 ? '▲' : '▼') : null);
      const allTick = h('input', { type: 'checkbox', 'aria-label': 'Select every term on this page', title: 'Select every term on this page' });
      allTick.checked = shown.length > 0 && shown.every(t => picks.has(t.iri));
      allTick.indeterminate = !allTick.checked && shown.some(t => picks.has(t.iri));
      allTick.addEventListener('change', () => { for (const t of shown) { if (allTick.checked) picks.add(t.iri); else picks.delete(t.iri); } paintList(); paintBulk(all); });
      const rows = shown.map((t, i) => {
        const tick = h('input', { type: 'checkbox', 'aria-label': 'Select ' + t.label }); tick.checked = picks.has(t.iri);
        tick.addEventListener('click', e => e.stopPropagation());
        tick.addEventListener('change', () => { if (tick.checked) picks.add(t.iri); else picks.delete(t.iri); paintBulk(all); if (picks.size === 1 && tick.checked) select(t.iri); allTick.checked = shown.every(x => picks.has(x.iri)); allTick.indeterminate = !allTick.checked && shown.some(x => picks.has(x.iri)); });
        const def = h('div', { class: 'vc-def' + (t.definition ? '' : ' none'), title: t.definition ? t.definition + '\n\nDouble-click to change it' : 'Double-click to write a definition' }, t.definition || 'No definition yet');
        def.addEventListener('dblclick', e => { e.stopPropagation(); editDefinition(t, def); });
        return h('div', { class: 'vc-row' + (t.iri === sel && !adding ? ' sel' : ''), role: 'row', tabindex: '0', 'data-iri': t.iri, onclick: () => select(t.iri),
          onkeydown: e => {
            if (e.target !== e.currentTarget) return;
            if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); const n = shown[i + (e.key === 'ArrowDown' ? 1 : -1)]; if (n) select(n.iri, true); }
            else if (e.key === 'Enter') { e.preventDefault(); select(t.iri); const f = detail.querySelector('textarea'); if (f) f.focus(); }
            else if (e.key === ' ') { e.preventDefault(); tick.checked = !tick.checked; tick.dispatchEvent(new Event('change')); }
            else if (e.key === 'F2') { e.preventDefault(); editDefinition(t, def); }
          } },
          tick, h('div', { class: 'vc-main' }, h('strong', { title: t.label }, t.label),
            t.suggested ? h('span', { class: 'vc-sug', title: 'Suggested; not reviewed yet' }, 'suggested') : null, t.duplicate ? h('span', { class: 'vc-sug dup', title: 'May be the same as another term: see Find duplicates' }, 'duplicate?') : null),
          def, h('div', { class: 'vc-alt', title: t.alt.join(', ') }, t.alt.join(', ')), h('div', { class: 'vc-source', title: t.source }, t.source), h('span', { class: 'vc-status ' + t.status, title: t.note || null }, t.status));
      });
      put(listEl, h('div', { class: 'vc-row vc-headrow', role: 'row' }, allTick, head('label', 'Name'), head('definition', 'Definition'), h('span', { class: 'vc-th plain' }, 'Also called'), head('source', 'Source'), head('status', 'Status')),
        ...(rows.length ? rows : [h('p', { class: 'dt-empty' }, terms.length ? 'No term matches. Change the search or the filters.' : 'No terms yet.')]));
      const from = all.length ? pageNo * perPage + 1 : 0, to = Math.min(all.length, (pageNo + 1) * perPage);
      const per = h('select', { 'aria-label': 'Terms per page' }, [50, 100, 200].map(n => h('option', { value: String(n) }, `${n} per page`)));
      per.value = String(perPage);
      per.addEventListener('change', () => { perPage = +per.value; pageNo = 0; try { localStorage.setItem('ontodesk.vocab.per', String(perPage)); } catch (_) { /* not kept */ } paintList(); });
      const go = (label, to2, off) => h('button', { class: 'btn', type: 'button', disabled: off ? '' : null, onclick: () => { pageNo = to2; paintList(); listEl.scrollIntoView({ block: 'nearest' }); } }, label);
      put(pager, h('span', {}, all.length === terms.length ? `${from.toLocaleString()}–${to.toLocaleString()} of ${count(all.length, 'term')}` : `${from.toLocaleString()}–${to.toLocaleString()} of ${all.length.toLocaleString()} that match (${terms.length.toLocaleString()} in all)`),
        h('span', { class: 'vc-sp' }), pages > 1 ? go('First', 0, pageNo === 0) : null, pages > 1 ? go('Previous', pageNo - 1, pageNo === 0) : null,
        pages > 1 ? h('span', { class: 'vc-pageno' }, `Page ${pageNo + 1} of ${pages}`) : null, pages > 1 ? go('Next', pageNo + 1, pageNo >= pages - 1) : null, pages > 1 ? go('Last', pages - 1, pageNo >= pages - 1) : null, per);
      paintBulk(all);
    }
    function paintBulk(all) {
      const n = picks.size;
      bulk.hidden = n < 2;
      if (n < 2) return;
      all = all || ordered(matches());
      const iris = [...picks];
      const mark = ([s, label]) => h('button', { class: 'btn', type: 'button', onclick: () => markStatus(iris, s) }, label);
      const more = all.length > n && shown.length && shown.every(t => picks.has(t.iri)) && all.some(t => !picks.has(t.iri))
        ? h('button', { class: 'more', type: 'button', onclick: () => { for (const t of all) picks.add(t.iri); paintList(); } }, `Select all ${all.length.toLocaleString()} that match`) : null;
      put(bulk, h('strong', {}, count(n, 'term') + ' selected'), more, h('span', { class: 'vc-mark' }, 'Mark: ', ...STATES.map(mark)),
        n >= 2 ? h('button', { class: 'btn', type: 'button', onclick: () => openMerge(iris) }, 'Merge…') : null,
        armed('Delete', `Delete ${count(n, 'term')}?`, async () => { await send('/api/vocab/remove', 'POST', { iris }); toast(`Deleted ${count(n, 'term')}.`); picks.clear(); await show(); }),
        h('button', { class: 'more', type: 'button', onclick: () => { picks.clear(); paintList(); } }, 'Clear'));
    }
    paintList();
    paintDetail(detail);
    const c = data.counts;
    split.append(h('div', { class: 'vc-card' }, bulk, listEl, pager), detail);
    const btn = (label, cls, run, title) => h('button', { class: 'btn' + (cls ? ' ' + cls : ''), type: 'button', title: title || null, onclick: run }, label);
    put(page, h('div', { class: 'vocab words vt' },
      h('div', { class: 'vt-head' },
        h('div', {}, h('h1', {}, 'Vocabulary'), h('p', {}, `${count(terms.length, 'term')}` + (data.undefined ? ` · ${data.undefined} without a definition` : '') + ' · kept in ', h('code', {}, data.file))),
        h('div', { class: 'vt-acts' }, btn('Find duplicates', '', openDuplicates), btn('Export…', '', () => openExport(matches())), btn('Import…', '', openImport), btn('+ Term', 'primary', () => { adding = true; sel = null; paint(); }))),
      h('div', { class: 'vt-tools' },
        h('div', { class: 'vt-tabs', role: 'group', 'aria-label': 'Show terms by status' }, chip('', 'All', terms.length), ...STATES.map(([k, l]) => chip(k, l, c[k]))),
        h('span', { class: 'vc-sp' }),
        h('div', { class: 'vc-chips' }, ...FLAGS.map(flag), srcSel,
          only || src || flags.size || q ? h('button', { class: 'more', type: 'button', onclick: () => { only = ''; src = ''; flags.clear(); q = ''; vsearch.value = ''; pageNo = 0; paint(); } }, 'Show all') : null)),
      split,
      h('p', { class: 'vc-keys' }, '/ search · ↑ ↓ move · Space tick · Enter open · F2 or double-click: edit the definition')));
  }
  function openMerge(iris) {
    // several terms that are one: which one stays; the others' names become its other names
    const chosen = data.terms.filter(t => iris.includes(t.iri));
    let keep = (chosen.find(t => t.definition) || chosen[0]).iri;
    const err = h('div', { class: 'err', role: 'alert' });
    const go = h('button', { class: 'btn primary', type: 'button' }, `Merge ${count(chosen.length, 'term')} into one`);
    go.addEventListener('click', async () => {
      if (!allowed()) return;
      go.disabled = true;
      try { const got = await send('/api/vocab/merge', 'POST', { keep, drop: chosen.filter(t => t.iri !== keep).map(t => t.iri) }); dlg.close(); toast(`Merged into ${got.label}.`); picks.clear(); sel = keep; await show(); }
      catch (e) { err.textContent = e.message; go.disabled = false; }
    });
    put(dlg, h('div', { class: 'body' }, h('h2', {}, 'Merge terms'),
      h('p', { class: 'chg-note' }, 'Choose the term that stays. The names of the others become its other names; a definition is taken over where the one that stays has none.'),
      h('div', { class: 'vc-dups' }, chosen.map(t => { const r = h('input', { type: 'radio', name: 'vc-merge-keep' }); r.checked = t.iri === keep; r.addEventListener('change', () => { keep = t.iri; });
        return h('label', { class: 'vc-prow' }, r, h('strong', {}, t.label), h('span', {}, t.definition || 'no definition'), h('em', {}, t.status)); })),
      err, foot(go)));
    if (!dlg.open) dlg.showModal();
  }
  function paintEmpty() {
    const ns = text(data.namespace, { spellcheck: 'false', 'aria-label': 'Address for terms' });
    const keep = () => { data.namespace = ns.value.trim() || data.namespace; };
    const svg = d => { const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); s.setAttribute('viewBox', '0 0 24 24'); s.setAttribute('width', '26'); s.setAttribute('height', '26'); s.setAttribute('fill', 'none'); s.setAttribute('stroke', 'currentColor'); s.setAttribute('stroke-width', '1.7'); s.setAttribute('stroke-linecap', 'round'); s.setAttribute('stroke-linejoin', 'round'); s.setAttribute('aria-hidden', 'true'); s.innerHTML = d; return s; };
    const card = (icon, title, line, run, main) => h('button', { class: 'v0-card' + (main ? ' main' : ''), type: 'button', onclick: run }, h('span', { class: 'v0-ico' }, svg(icon)), h('strong', {}, title), h('span', {}, line));
    put(page, h('div', { class: 'vocab words v0' },
      h('div', { class: 'v0-head' }, h('h1', {}, 'Vocabulary'), h('p', {}, 'The words your organisation uses, each with a definition.')),
      h('div', { class: 'v0-cards' },
        card('<path d="M12 15V4M8 8l4-4 4 4"/><path d="M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3"/>', 'Import from a file', 'PDF, Word, PowerPoint, Excel, CSV or SKOS. You see every term before it is added.', () => { keep(); openImport(); }, true),
        card('<path d="M12 5v14M5 12h14"/>', 'Add a term by hand', 'Start with one term and its definition.', () => { keep(); adding = true; paint(); })),
      h('details', { class: 'v0-adv' }, h('summary', {}, 'Address for terms: ', h('code', {}, data.namespace)),
        ns, h('span', { class: 'vc-hint' }, 'Every term gets a web address under this one. It is fixed with the first term.'))));
  }
  function armed(label, question, run) {
    const b = h('button', { class: 'btn vc-del', type: 'button' }, label);
    let timer = null;
    b.addEventListener('click', async () => {
      if (!allowed()) return;
      if (!b.classList.contains('armed')) { b.classList.add('armed'); b.textContent = question; timer = setTimeout(() => { b.classList.remove('armed'); b.textContent = label; }, 4000); return; }
      clearTimeout(timer); b.disabled = true;
      try { await run(); } catch (err) { toast(err.message, true); b.disabled = false; b.classList.remove('armed'); b.textContent = label; }
    });
    return b;
  }

  // ---------- one term ----------
  function paintDetail(el) {
    const t = adding ? { label: '', definition: '', alt: [], source: '', status: 'draft' } : data.terms.find(x => x.iri === sel);
    if (!t) { put(el); return; }
    const shut = h('button', { class: 'vc-x', type: 'button', title: 'Close', 'aria-label': 'Close the term', onclick: () => closeDetail() }, '×');
    const f = { label: text(t.label, { placeholder: 'For example: Overdue fee' }), definition: h('textarea', { rows: '5', spellcheck: 'true', placeholder: 'What it means, in a sentence or two' }, t.definition),
      alt: text(t.alt.join(', '), { placeholder: 'Other names' }), source: text(t.source, { placeholder: 'A policy, a system, a person' }) };
    let status = t.status;
    const at = RANK[t.status];
    const steps = h('ol', { class: 'vd-steps', 'aria-label': 'Where this term stands' }, STATES.map(([k, l], i) =>
      h('li', { class: i < at ? 'done' : i === at ? 'now' : '', 'aria-current': i === at ? 'step' : null }, h('span', { class: 'vd-dot', 'aria-hidden': 'true' }, i < at ? '✓' : String(i + 1)), h('span', {}, l))));
    const move = (k, label, cls) => h('button', { class: 'btn' + (cls ? ' ' + cls : ''), type: 'button', onclick: () => { status = k; run(); } }, label);
    const noDef = !t.definition.trim();
    const next = t.status === 'draft' ? [move('reviewed', 'Mark as reviewed', 'primary')]
      : t.status === 'reviewed' ? [move('approved', 'Approve', 'primary'), move('draft', 'Back to draft', 'link')]
        : [move('reviewed', 'Reopen for review', '')];
    const err = h('div', { class: 'err', role: 'alert' });
    const save = h('button', { class: 'btn primary', type: 'button' }, adding ? 'Add term' : 'Save');
    const run = async () => {
      if (!allowed()) return;
      err.textContent = ''; save.disabled = true;
      const body = { label: f.label.value, definition: f.definition.value, alt: f.alt.value.split(/[;,\n]/).map(x => x.trim()).filter(Boolean), source: f.source.value, status };
      try {
        const got = adding ? await send('/api/vocab/terms', 'POST', { ...body, namespace: data.namespace }) : await send('/api/vocab/terms', 'PUT', { ...body, iri: t.iri });
        toast(adding ? `Added ${got.label}.` : got.moved ? `Saved. ${got.label} is ${got.status} again.` : got.status !== t.status ? `${got.label} is ${got.status}.` : `Saved ${got.label}.`);
        sel = got.iri; adding = false; await show();
      } catch (e) { err.textContent = e.message; save.disabled = false; status = t.status; }
    };
    save.addEventListener('click', run);
    for (const k of ['label', 'alt', 'source']) f[k].addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); run(); } });
    // Save wakes up when something was changed
    const was = { label: t.label, definition: t.definition, alt: t.alt.join(', '), source: t.source };
    const dirty = () => Object.keys(was).some(k => f[k].value.trim() !== was[k].trim());
    const undo = h('button', { class: 'btn', type: 'button', onclick: () => { for (const k in was) f[k].value = was[k]; wake(); } }, 'Discard');
    const rest = h('span', { class: 'vd-rest' }, 'No unsaved changes');
    const wake = () => { if (adding) return; const d = dirty(); save.hidden = !d; undo.hidden = !d; rest.hidden = d; };
    save.textContent = adding ? 'Add term' : 'Save changes';
    for (const k in f) f[k].addEventListener('input', wake);
    wake();
    const copy = h('button', { class: 'btn link', type: 'button', title: 'Copy the address of this term', onclick: async () => { try { await navigator.clipboard.writeText(t.iri); toast('Copied the address.'); } catch (_) { toast(t.iri); } } }, 'Copy');
    const tags = [t.suggested ? h('span', { class: 'vc-sug', title: 'Suggested; not reviewed yet' }, 'suggested') : null, t.duplicate ? h('span', { class: 'vc-sug dup', title: 'May be the same as another term: see Find duplicates' }, 'duplicate?') : null].filter(Boolean);
    put(el,
      h('div', { class: 'vd-top' },
        h('div', { class: 'vd-line' }, adding ? h('span', { class: 'vd-kind' }, 'New term') : h('span', { class: 'vc-status ' + t.status }, t.status), ...tags, h('span', { class: 'vc-sp' }), shut),
        h('h2', {}, adding ? 'New term' : t.label),
        adding ? null : h('div', { class: 'vd-iri' }, h('code', { title: t.iri }, t.iri), copy)),
      h('div', { class: 'vd-body' },
        adding ? null : h('div', { class: 'vd-status' }, steps,
          h('div', { class: 'vd-next' }, ...next),
          h('span', { class: 'vc-hint' }, t.status === 'draft' && noDef ? 'Needs a definition before it can be reviewed.' : t.note ? t.note + '.' : '')),
        field('Name', f.label), field('Definition', f.definition), field('Also called', f.alt, 'Separate names with commas.'), field('Source', f.source), err),
      h('div', { class: 'vd-foot' }, save,
        adding ? h('button', { class: 'btn', type: 'button', onclick: () => closeDetail() }, 'Cancel') : undo, adding ? null : rest, h('span', { class: 'vc-sp' }),
        adding ? null : armed('Delete', 'Delete this term?', async () => { await send('/api/vocab/remove', 'POST', { iris: [t.iri] }); toast(`Deleted ${t.label}.`); picks.delete(t.iri); sel = null; await show(); })));
    if (adding) setTimeout(() => f.label.focus(), 0);
  }

  // ---------- bringing terms in ----------
  const dlg = h('dialog', { class: 'ontodesk wide vc-dlg' });
  document.body.append(dlg);
  dlg.addEventListener('cancel', e => { e.preventDefault(); dlg.close(); });
  const foot = (...buttons) => h('div', { class: 'foot' }, h('button', { class: 'btn', type: 'button', onclick: () => dlg.close() }, 'Close'), ...buttons);
  function openImport() {
    const file = h('input', { type: 'file', hidden: '', multiple: '', accept: '.csv,.tsv,.xlsx,.xlsm,.ttl,.txt,.md,.pdf,.docx,.pptx,.html,.htm' });
    dlg.dataset.view = 'import';
    const pasted = h('textarea', { rows: '5', spellcheck: 'false', 'aria-label': 'Text to read', placeholder: 'Overdue fee: a charge for returning an item late.\nReservation – asking for an item that is out on loan.' });
    const err = h('div', { class: 'err', role: 'alert' });
    const A = R.assistant, on = !!(A && A.ready());
    let how = on ? 'assistant' : 'plain';
    // the file: dropped here or chosen; its name shows once it is there
    const drop = h('div', { class: 'vi-drop', tabindex: '0', role: 'button', 'aria-label': 'Choose a file' });
    const paintDrop = () => {
      const fs = [...file.files], size = fs.reduce((n, f) => n + f.size, 0);
      put(drop, fs.length ? [h('strong', {}, fs.length === 1 ? fs[0].name : `${fs.length} files`), h('span', {}, (fs.length > 1 ? fs.slice(0, 4).map(f => f.name).join(', ') + (fs.length > 4 ? `, and ${fs.length - 4} more` : '') + ' · ' : '') + `${Math.max(1, Math.round(size / 1024)).toLocaleString()} KB`),
        h('button', { class: 'btn link', type: 'button', onclick: e => { e.stopPropagation(); file.value = ''; paintDrop(); } }, 'Remove')]
        : [h('strong', {}, 'Drop files here, or click to choose'), h('span', {}, 'PDF, Word, PowerPoint · Excel, CSV · SKOS (Turtle) · text. Several at once are read in the background.')]);
      drop.classList.toggle('has', fs.length > 0);
    };
    drop.addEventListener('click', () => file.click());
    drop.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); file.click(); } });
    drop.addEventListener('dragover', e => { e.preventDefault(); drop.classList.add('over'); });
    drop.addEventListener('dragleave', () => drop.classList.remove('over'));
    drop.addEventListener('drop', e => { e.preventDefault(); drop.classList.remove('over'); if (e.dataTransfer.files.length) { file.files = e.dataTransfer.files; paintDrop(); } });
    file.addEventListener('change', paintDrop);
    paintDrop();
    const paste = h('details', { class: 'vi-paste' }, h('summary', {}, 'Or paste text'), pasted, h('span', { class: 'vc-hint' }, 'One term a line: “Term: what it means”.'));
    // how to read it: on this computer only, or with the model as well
    const card = (k, title, line, off) => h('button', { type: 'button', role: 'radio', class: 'as-card vi-how' + (how === k ? ' on' : ''), 'aria-checked': String(how === k),
      onclick: () => { if (off) { dlg.close(); A.open(); return; } how = k; put(hows, cards()); } },
      h('span', { class: 'as-radio', 'aria-hidden': 'true' }), h('span', { class: 'as-cardtext' }, h('strong', {}, title), h('span', {}, line)));
    const model = on && A.state() ? A.state().settings.model : '';
    const cards = () => [card('plain', 'On this computer', 'Rules and grammar, no model. Fast. Finds terms and the definitions the file gives itself.'),
      card('assistant', 'With the assistant', on ? `The same, then ${model} judges the rest and writes the missing definitions. Slower.` : 'The assistant is off. Click to set it up.', !on)];
    const hows = h('div', { class: 'vi-hows', role: 'radiogroup', 'aria-label': 'How to read the file' }, cards());
    const read = h('button', { class: 'btn primary', type: 'button' }, 'Read');
    read.addEventListener('click', async () => {
      const fs = [...file.files], f = fs[0], txt = pasted.value.trim();
      if (!f && !txt) { err.textContent = 'Choose a file or paste some text.'; return; }
      const readable = x => /\.(pdf|docx|pptx|html?|txt|md|csv|tsv|xlsx|xlsm)$/i.test(x.name);
      if (fs.length > 1 && !fs.every(readable)) { err.textContent = 'Several files at once can be documents and sheets. Read a SKOS file by itself.'; return; }
      err.textContent = ''; read.disabled = true;
      try {
        const sheet = !!f && /\.(csv|tsv|xlsx|xlsm)$/i.test(f.name);
        if (fs.length === 1 && sheet) {
          // one sheet: a glossary is shown column by column, to say which holds what; any other sheet is read like a document
          const fd = new FormData(); fd.append('file', f);
          const got = await api('/api/vocab/import/read', { method: 'POST', body: fd });
          if (got.kind === 'reimport' || got.looks === 'glossary') { got.from = f.name; got.file = f; preview(got); return; }      // a workbook of this app come back, or a glossary
        }
        if (f && (/\.(pdf|docx|pptx|html?)$/i.test(f.name) || sheet) || fs.length > 1) {
          // documents are read in the background, one after the other; the chip in the top bar shows how far it is
          if (!allowed()) { read.disabled = false; return; }
          const fd = new FormData();
          for (const x of fs) fd.append('files', x);
          await api(`/api/readings?plain=${how === 'assistant' ? 'false' : 'true'}`, { method: 'POST', body: fd });
          dlg.close();
          toast(fs.length === 1 ? `Reading ${f.name} in the background.` : `Reading ${fs.length} files in the background.`);
          wasRunning = true; await refreshReadings();
          return;
        }
        if (how === 'assistant') {
          if (!allowed()) { read.disabled = false; return; }
          if (f) { const fd = new FormData(); fd.append('file', f); await api('/api/assistant/terms/read', { method: 'POST', body: fd }); }
          else await send('/api/assistant/terms/text', 'POST', { text: txt });
          watchReading(); return;
        }
        let got;
        if (f) { const fd = new FormData(); fd.append('file', f); got = await api('/api/vocab/import/read', { method: 'POST', body: fd }); got.from = f.name; got.file = f; }
        else got = await send('/api/vocab/import/text', 'POST', { text: txt });
        preview(got);
      } catch (e) { err.textContent = e.message; read.disabled = false; }
    });
    put(dlg, h('div', { class: 'body' }, h('h2', {}, 'Import terms'),
      h('p', { class: 'chg-note' }, 'Nothing is added until you have seen it.'),
      file, drop, paste,
      h('div', { class: 'vi-label' }, 'How to read it'), hows,
      err, foot(read)));
    if (!dlg.open) dlg.showModal();
  }
  function preview(got) {
    if (got.kind === 'reimport') { reimport(got); return; }      // a workbook this app exported, come back
    const source = text(got.from ? got.from.replace(/\.[^.]+$/, '') : '', { placeholder: 'Optional: where these terms come from' });
    const err = h('div', { class: 'err', role: 'alert' }), list = h('div', { class: 'vc-prev' }), note = h('span', { class: 'dt-muted' });
    const add = h('button', { class: 'btn primary', type: 'button' }, 'Add');
    let terms = [];                                  // what would be added, each with a tick
    const have = new Set(data.terms.map(t => t.label.toLowerCase()));
    function fill() {
      put(list, ...terms.slice(0, 300).map(t => {
        const tick = h('input', { type: 'checkbox' }); tick.checked = t.on; tick.disabled = t.there;
        tick.addEventListener('change', () => { t.on = tick.checked; tell(); });
        return h('label', { class: 'vc-prow' + (t.there ? ' there' : '') }, tick, h('strong', {}, t.label), h('span', {}, t.there ? 'already in the vocabulary' : t.definition || 'no definition'), t.alt && String(t.alt).length ? h('em', {}, 'also: ' + [].concat(t.alt).join(', ')) : null);
      }), ...(terms.length > 300 ? [h('p', { class: 'dt-muted' }, `and ${terms.length - 300} more`)] : []));
      tell();
    }
    const tell = () => { const n = terms.filter(t => t.on).length, there = terms.filter(t => t.there).length; note.textContent = `${count(n, 'term')} to add` + (there ? `, ${there} already there` : ''); add.disabled = !n; add.textContent = n ? `Add ${count(n, 'term')}` : 'Add'; };
    const setTerms = rows => { const seen = new Set(); terms = rows.filter(t => t.label && !seen.has(t.label.toLowerCase()) && seen.add(t.label.toLowerCase())).map(t => ({ ...t, there: have.has(t.label.toLowerCase()), on: !have.has(t.label.toLowerCase()) })); fill(); };
    let pickers = null;
    if (got.kind === 'table') {
      // which column holds what: each choice shows how many different values the column has, and the first rows show under it
      const facts = got.facts || {};
      const opt = [['', '(none)'], ...got.columns.map(c => [c, facts[c] ? `${c}  ·  ${facts[c].distinct} different` : c])];
      const sel2 = k => { const s = h('select', {}, opt.map(([v, l]) => h('option', { value: v }, l))); s.value = got.guess[k] || ''; s.addEventListener('change', build); return s; };
      const cols = { label: sel2('label'), definition: sel2('definition'), alt: sel2('alt'), source: sel2('source') };
      const heads = h('input', { type: 'checkbox' });
      heads.checked = got.looks === 'records';        // a table of records: its terms are what the columns are called
      heads.addEventListener('change', build);
      const said = h('p', { class: 'vc-said' });
      const table = h('div', { class: 'vc-sheet' });
      function build() {
        const byHead = heads.checked;
        for (const k in cols) cols[k].disabled = byHead;
        if (byHead) setTerms(got.columns.map(c => ({ label: c.trim(), definition: '', alt: '', source: '' })));
        else setTerms(got.rows.map(r => ({ label: (r[cols.label.value] || '').trim(), definition: cols.definition.value ? r[cols.definition.value] : '', alt: cols.alt.value ? r[cols.alt.value] : '', source: cols.source.value ? r[cols.source.value] : '' })));
        const f = facts[cols.label.value];
        said.textContent = byHead ? `${count(got.columns.length, 'column')}: each column name becomes a term, without a definition.`
          : f ? `${count(got.rows.length, 'row')}` + (got.total > got.rows.length ? ` (the first of ${got.total.toLocaleString()})` : '') + `, ${count(f.distinct, 'different name')} in “${cols.label.value}”.` + (f.distinct <= 1 && got.rows.length > 1 ? ' This column repeats one value: choose another column for the name.' : f.people ? ' This column holds people, not terms: choose another column.' : '') : 'Choose the column that holds the names.';
        said.classList.toggle('warn', !byHead && !!f && ((f.distinct <= 1 && got.rows.length > 1) || f.people));
        const role = Object.fromEntries(Object.entries(cols).filter(([, s]) => s.value).map(([k, s]) => [s.value, { label: 'name', definition: 'definition', alt: 'other names', source: 'source' }[k]]));
        put(table, h('table', {},
          h('thead', {}, h('tr', {}, got.columns.map(c => h('th', { class: byHead || role[c] ? 'used' : null }, c, !byHead && role[c] ? h('span', {}, role[c]) : null)))),
          h('tbody', {}, got.rows.slice(0, 4).map(r => h('tr', {}, got.columns.map(c => h('td', { title: r[c] }, r[c])))))));
      }
      const A = R.assistant, canAsk = A && A.ready();
      const records = got.looks === 'records' ? h('div', { class: 'vc-records' },
        h('strong', {}, 'This is a table of records, not a list of terms.'),
        h('span', {}, 'Its terms are most likely what its columns are called, so those are ticked below. For terms with definitions, and for the kinds of things its values stand for, let the assistant read it.'),
        h('button', { class: 'btn' + (canAsk ? ' primary' : ''), type: 'button', onclick: async () => {
          if (!canAsk) { dlg.close(); A.open(); return; }
          if (!got.file) { openImport(); return; }
          try { const fd = new FormData(); fd.append('file', got.file); await api('/api/assistant/terms/read', { method: 'POST', body: fd }); watchReading(); } catch (e) { err.textContent = e.message; }
        } }, canAsk ? 'Read with the assistant' : 'Switch on the assistant…')) : null;
      pickers = h('div', { class: 'vc-pickers' }, records,
        h('div', { class: 'vc-cols' }, field('Name is in', cols.label), field('Definition', cols.definition), field('Other names', cols.alt), field('Source', cols.source)),
        h('label', { class: 'vc-heads' }, heads, 'The terms are the column names of this sheet, not the values of a column'),
        h('div', { class: 'vc-field' }, h('span', {}, 'The first rows of the file'), table), said);
      build();
    } else setTerms(got.terms);
    add.addEventListener('click', async () => {
      if (!allowed()) return;
      add.disabled = true; err.textContent = '';
      try {
        const r = await send('/api/vocab/import', 'POST', { terms: terms.filter(t => t.on).map(({ label, definition, alt, source: s }) => ({ label, definition, alt, source: s })), namespace: data.namespace, source: source.value.trim() });
        dlg.close(); toast(`Added ${count(r.added, 'term')}` + (r.skipped ? `, ${r.skipped} were already there` : '') + '. They are drafts.');
        only = ''; await show();
      } catch (e) { err.textContent = e.message; add.disabled = false; }
    });
    put(dlg, h('div', { class: 'body' }, h('h2', {}, 'Import terms'),
      got.found ? h('p', { class: 'chg-note' }, `${got.found.glossary} glossary lines and ${got.found.phrases} phrases that look like terms. Phrases come without a definition; the assistant can draft them.`) : null,
      h('p', { class: 'chg-note' }, got.kind === 'table' ? `${count(got.rows.length, 'row')} and ${count(got.columns.length, 'column')} read. Say which column holds what; the app has made a guess.` : `${count(got.terms.length, 'term')} found.`),
      pickers, field('Source for terms that have none', source), list, err,
      h('div', { class: 'foot' }, h('span', { class: 'left' }, note), h('button', { class: 'btn', type: 'button', onclick: openImport }, 'Back'), h('button', { class: 'btn', type: 'button', onclick: () => dlg.close() }, 'Close'), add)));
  }

  // ---------- the assistant reads a file: how far it is, then the list to go through ----------
  let readTimer = null;
  async function watchReading() {
    clearInterval(readTimer);
    const draw = st => {
      const pct = Math.round(100 * (st.done || 0) / Math.max(1, st.total || 1));
      const what = st.plain ? ' Read on this computer; no model is asked.'
        : ` Model ${st.model}.` + (st.kind === 'table' ? ' It sees the column names and a few values of each, not the rows.'
          : st.asked ? ` The document defines ${count(st.defined || 0, 'term')} itself. The model is asked about ${count(st.asked, 'other phrase')}` + (st.whole ? '; the document is short, so it gets the text with them.' : ', each with a sentence or two, not the whole text.') : '');
      put(dlg, h('div', { class: 'body' }, h('h2', {}, st.plain ? 'Reading the file' : 'The assistant is reading'),
        h('p', { class: 'chg-note' }, `${st.file}: ${st.about}.` + what),
        h('div', { class: 'as-progress' }, h('span', { style: `width:${pct}%` })),
        h('p', { class: 'dt-muted' }, st.doing === 'Reading the file' ? 'Reading the file. Scanned pages and pictures take a few seconds each.' : `${st.doing || 'Working'} · ${count(st.found || 0, 'term')} so far`),
        h('div', { class: 'foot' }, h('button', { class: 'btn', type: 'button', onclick: async () => { try { await send('/api/assistant/terms/stop', 'POST'); } catch (_) { /* it ends by itself */ } } }, 'Stop'))));
    };
    const tick = async () => {
      let st;
      try { st = await api('/api/assistant/terms'); } catch (_) { return; }
      if (st.status === 'running') { draw(st); return; }
      clearInterval(readTimer);
      review(st);
    };
    if (!dlg.open) dlg.showModal();
    await tick();
    readTimer = setInterval(() => { if (!dlg.open) { clearInterval(readTimer); return; } tick(); }, 1500);
  }
  function review(st) {
    const KIND = { clash: ['Same name, another meaning', 'The vocabulary has this name with a different definition.'], same: ['Already there under another name', 'Add the new name to the existing term, or keep them apart.'],
      new: ['New', 'Not in the vocabulary yet.'], there: ['Already in the vocabulary', 'Nothing to do.'] };
    const items = st.terms.map(t => ({ t, on: (t.match.kind === 'new' || t.match.kind === 'same') && t.sure !== false, as: t.match.kind === 'same' ? 'alt' : 'add' }));
    const ORIGIN = { document: ['from the document', 'The document says this itself'], assistant: ['drafted', 'Written by the assistant from the sentences below. Check it.'] };
    const whereOf = e => [e.file || '', e.page ? 'p. ' + e.page : '', e.section || ''].filter(Boolean).join(' · ');
    let onlyFile = '';                               // a batch: the list can be narrowed to the terms of one file
    const source = text(st.batch || st.file === 'pasted.txt' ? '' : st.file.replace(/\.[^.]+$/, ''), { placeholder: 'Where these terms come from' });
    const err = h('div', { class: 'err', role: 'alert' }), note = h('span', { class: 'dt-muted' });
    const add = h('button', { class: 'btn primary', type: 'button' }, 'Add');
    const tell = () => { const n = items.filter(i => i.on && i.t.match.kind !== 'there' && (!onlyFile || (i.t.files || []).includes(onlyFile))).length; note.textContent = n ? `${count(n, 'term')} accepted` : 'Tick what you accept.'; add.disabled = !n; add.textContent = n ? `Add ${count(n, 'term')}` : 'Add'; };
    const row = i => {
      const t = i.t, kind = t.match.kind;
      const tick = h('input', { type: 'checkbox', 'aria-label': 'Accept ' + t.name }); tick.checked = i.on; tick.disabled = kind === 'there';
      tick.addEventListener('change', () => { i.on = tick.checked; tell(); });
      const name = text(t.name), def = h('textarea', { rows: '2', spellcheck: 'true', placeholder: st.plain ? 'No definition in the document. Write one, or let the assistant read the file.' : 'No definition: the sentences do not say what it is' }, t.definition), also = text(t.also.join(', '), { placeholder: 'other names' });
      const origin = t.definition && ORIGIN[t.origin] ? h('span', { class: 'ftag as-origin ' + t.origin, title: ORIGIN[t.origin][1] }, ORIGIN[t.origin][0]) : null;
      name.addEventListener('input', () => { t.name = name.value; });
      def.addEventListener('input', () => { t.definition = def.value; if (t.origin === 'document') { t.origin = ''; if (origin) origin.remove(); } });      // changed by hand: no longer the document's own words
      const others = (t.otherDefinitions || []).length ? h('div', { class: 'as-other' }, t.otherDefinitions.map(d => h('p', {}, h('b', {}, `${d.file} says: `), d.text,
        h('button', { class: 'btn link', type: 'button', onclick: () => { def.value = d.text; t.definition = d.text; t.origin = 'document'; } }, 'use this')))) : null;
      const ev = (t.evidence || []).length ? h('details', { class: 'as-ev' }, h('summary', {}, [`${count(t.count || t.evidence.length, 'use')} in ${(t.files || []).length > 1 ? count(t.files.length, 'file') : 'the file'}`, ...(t.why || []).filter(w => !/ times/.test(w)), t.broader ? `a kind of ${t.broader}` : ''].filter(Boolean).join(' · ')),
        ...t.evidence.map(e => h('p', {}, whereOf(e) ? h('span', {}, whereOf(e)) : null, e.text))) : null;
      also.addEventListener('input', () => { t.also = also.value.split(/[;,]/).map(x => x.trim()).filter(Boolean); });
      let how = null;
      if (kind === 'same') {
        how = h('select', { 'aria-label': 'What to do with ' + t.name }, h('option', { value: 'alt' }, `Add as another name of ${t.match.term}`), h('option', { value: 'add' }, 'Add as a term of its own'));
        how.addEventListener('change', () => { i.as = how.value; });
      } else if (kind === 'clash') {
        how = h('span', { class: 'as-clash' }, `${t.match.term} is defined as: ${t.match.definition}`);
        i.as = 'add';
      }
      return h('div', { class: 'as-item ' + kind }, tick,
        h('div', { class: 'as-what' }, h('div', { class: 'as-line' }, name, origin, t.unsure && !st.plain ? h('span', { class: 'ftag warn', title: 'The sentences do not say what this means' }, 'unsure') : null, t.match.why ? h('span', { class: 'dt-muted' }, t.match.why) : null),
          kind === 'there' ? h('span', { class: 'dt-muted' }, t.match.definition || 'in the vocabulary, without a definition') : def,
          kind === 'there' ? null : others,
          kind === 'there' ? null : h('div', { class: 'as-line' }, also, how),
          ev || (t.from ? h('span', { class: 'as-from', title: t.from }, 'seen in: ' + t.from) : null)));
    };
    const groups = ['clash', 'same', 'new', 'there'].map(k => [k, items.filter(i => i.t.match.kind === k)]).filter(([, list]) => list.length);
    const listEl = h('div', { class: 'as-list' });
    review.redraw = () => { put(listEl, ...groups.flatMap(([k, all]) => { const list = all.filter(i => !onlyFile || (i.t.files || []).includes(onlyFile)); return list.length ? [h('div', { class: 'as-group' }, h('strong', {}, `${KIND[k][0]} (${list.length})`), h('span', {}, KIND[k][1])), ...list.map(row)] : []; })); tell(); };
    add.addEventListener('click', async () => {
      if (!allowed()) return;
      err.textContent = ''; add.disabled = true;
      const chosen = items.filter(i => i.on && i.t.match.kind !== 'there' && (!onlyFile || (i.t.files || []).includes(onlyFile)));
      const taken = new Set(data.terms.map(x => x.label.toLowerCase()));
      const dup = chosen.find(i => i.as === 'add' && taken.has(i.t.name.trim().toLowerCase()));
      if (dup) { err.textContent = `${dup.t.name} is already a term. Give it another name, or untick it.`; add.disabled = false; return; }
      try {
        const item = i => (i.as === 'alt' ? { id: i.t.id, action: 'alt', iri: i.t.match.iri, name: i.t.name, also: i.t.also, files: i.t.files }
          : { id: i.t.id, action: 'add', name: i.t.name, definition: i.t.definition, also: i.t.also, origin: i.t.origin || '', page: i.t.page || null, files: i.t.files });
        const r = st.batch ? await send('/api/readings/apply', 'POST', { items: chosen.map(item) }) : await send('/api/assistant/terms/apply', 'POST', { source: source.value.trim(), items: chosen.map(item) });
        dlg.close();
        toast(`Added ${count(r.added, 'term')} as drafts` + (r.named ? `, ${count(r.named, 'new name')} on existing terms` : '') + (st.batch && r.left ? `. ${count(r.left, 'term')} still to review.` : '.'));
        if (st.batch) refreshReadings();
        only = ''; await show();
      } catch (e) { err.textContent = e.message; add.disabled = false; }
    });
    const sure = items.filter(i => i.t.sure !== false && i.t.match.kind !== 'there').length, defined = st.terms.filter(x => x.origin === 'document').length;
    const pick = (label, test) => h('button', { class: 'btn link', type: 'button', onclick: () => { items.forEach(i => { if (i.t.match.kind !== 'there') i.on = test(i); }); review.redraw(); } }, label);
    const picks2 = st.terms.length ? h('p', { class: 'as-picks' }, 'Tick: ', pick('all', () => true), pick('the likely ones', i => i.t.sure !== false), pick('only those the document defines', i => i.t.origin === 'document'), pick('none', () => false)) : null;
    const files = st.files || [];
    const byFile = st.batch && files.length > 1 ? h('select', { class: 'vc-src', 'aria-label': 'Show the terms of one file' }, h('option', { value: '' }, `All ${files.length} files`), files.map(f => h('option', { value: f }, f))) : null;
    if (byFile) byFile.addEventListener('change', () => { onlyFile = byFile.value; review.redraw(); });
    const several = st.batch && files.length > 1 ? st.terms.filter(x => (x.files || []).length > 1).length : 0;
    const forget = st.batch ? armed('Discard the list', 'Discard all of it?', async () => { await send('/api/readings', 'DELETE'); dlg.close(); toast('Discarded the list.'); refreshReadings(); }) : null;
    put(dlg, h('div', { class: 'body' }, h('h2', {}, st.batch ? 'Terms to review' : st.plain ? 'What the file holds' : 'What the assistant found'),
      h('p', { class: 'chg-note' }, `${count(st.terms.length, 'term')} in ${st.batch ? count(files.length, 'file') : st.file}` + (st.kind === 'text' ? `: ${defined} defined by the ${files.length > 1 ? 'documents themselves' : 'document itself'}` + (st.plain ? '' : `, ${st.terms.filter(x => x.origin === 'assistant').length} defined by the assistant`)
        + (several ? `, ${several} found in more than one file` : '') + (st.left_out ? `; the assistant left out ${count(st.left_out, 'phrase')} as not being terms` : '') + (st.skipped ? `; ${count(st.skipped, 'phrase')} went without the assistant, whose answer could not be read` : '') : '')
        + `. The likely ones are ticked (${sure}).` + (st.scanned || st.pictures ? ` Read as pictures: ${[st.scanned ? count(st.scanned, 'scanned page') : '', st.pictures ? count(st.pictures, 'piece') + ' from pictures' : ''].filter(Boolean).join(', ')}. Check their spelling.` : '')),
      (st.partly || []).length ? h('p', { class: 'as-partly' }, h('b', {}, 'Not everything was read. '), st.partly.map(x => `${x.file}: ${x.notes.join('; ')}`).join(' · ') + '.') : null,
      st.terms.length ? h('div', { class: 'as-picksrow' }, picks2, byFile) : null,
      st.status === 'failed' || (st.batch && st.error) ? h('p', { class: 'err' }, (st.plain ? 'Reading stopped: ' : 'The assistant stopped early: ') + st.error + (st.terms.length ? ' What it found until then is below.' : '')) : st.status === 'stopped' ? h('p', { class: 'dt-muted' }, 'Stopped. What was found until then is below.') : null,
      st.terms.length ? listEl : h('p', { class: 'dt-empty' }, 'No terms found.'),
      st.terms.length && !st.batch ? field('Source', source) : null, err,
      h('div', { class: 'foot' }, h('span', { class: 'left' }, note, forget), h('button', { class: 'btn', type: 'button', onclick: st.batch ? openReadings : openImport }, st.batch ? 'Files' : 'Back'), h('button', { class: 'btn', type: 'button', onclick: () => dlg.close() }, 'Close'), st.terms.length ? add : null)));
    review.redraw();
  }

  // ---------- the vocabulary as a file, and the same file taken back in ----------
  function openExport(shown) {
    dlg.dataset.view = 'export';
    const all = data.terms.length, ticked = picks.size;
    let what = ticked ? 'ticked' : shown.length < all ? 'shown' : 'all', kind = 'xlsx';
    const err = h('div', { class: 'err', role: 'alert' }), okay = h('p', { class: 'dt-ok' });
    const WHAT = [['all', `All ${count(all, 'term')}`], ['shown', `What the table shows now (${shown.length})`], ['ticked', `The ticked terms (${ticked})`]].filter(([k]) => k === 'all' || (k === 'shown' && shown.length < all) || (k === 'ticked' && ticked));
    const KINDS = [['xlsx', 'Excel workbook', 'Terms with the ontology term of the same name beside them, and a sheet of open items. It can be changed and imported again.'],
      ['csv', 'CSV', 'The same rows as plain text.'], ['ttl', 'SKOS (Turtle)', 'The vocabulary as it is kept, for other tools. Always all terms.']];
    const iris = () => (kind === 'ttl' || what === 'all' ? null : what === 'ticked' ? [...picks] : shown.map(x => x.iri));
    const seg = (items, get, set) => { const el = h('div', { class: 'vx-cards', role: 'radiogroup' }); const draw = () => put(el, items.map(([k, title, line]) =>
      h('button', { type: 'button', role: 'radio', class: 'as-card' + (get() === k ? ' on' : ''), 'aria-checked': String(get() === k), onclick: () => { set(k); draw(); } },
        h('span', { class: 'as-radio', 'aria-hidden': 'true' }), h('span', { class: 'as-cardtext' }, h('strong', {}, title), line ? h('span', {}, line) : null)))); draw(); return el; };
    const folder = text('', { placeholder: 'A folder on this computer', spellcheck: 'false' });
    try { folder.value = localStorage.getItem('ontodesk.vocab.folder') || ''; } catch (_) { /* nothing kept */ }
    const body = () => ({ kind, iris: iris() });
    const down = h('button', { class: 'btn primary', type: 'button' }, 'Download');
    down.addEventListener('click', async () => {
      err.textContent = ''; okay.textContent = ''; down.disabled = true;
      try {
        const res = await fetch('/api/vocab/export', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-OntoDesk': '1' }, body: JSON.stringify(body()) });
        if (!res.ok) { let m = res.statusText; try { m = (await res.json()).detail || m; } catch (_) { /* not JSON */ } throw new Error(m); }
        const name = (/filename="([^"]+)"/.exec(res.headers.get('content-disposition') || '') || [])[1] || 'vocabulary.' + kind;
        const url = URL.createObjectURL(await res.blob());
        const a = h('a', { href: url, download: name }); document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 2000);
        okay.textContent = `Downloaded ${name}.`;
      } catch (e) { err.textContent = e.message; }
      down.disabled = false;
    });
    const saveTo = async replace => {
      err.textContent = ''; okay.textContent = '';
      try {
        const r = await send('/api/vocab/export/save', 'POST', { ...body(), folder: folder.value.trim(), replace: !!replace });
        try { localStorage.setItem('ontodesk.vocab.folder', folder.value.trim()); } catch (_) { /* not kept */ }
        put(okay, 'Saved ', h('code', {}, r.path), '.');
      } catch (e) {
        if (e.code === 'exists') put(err, e.message + ' ', h('button', { class: 'btn link', type: 'button', onclick: () => saveTo(true) }, 'Replace it'));
        else err.textContent = e.message;
      }
    };
    const local = typeof LOCAL_FILES !== 'undefined' && LOCAL_FILES;
    put(dlg, h('div', { class: 'body' }, h('h2', {}, 'Export the vocabulary'),
      WHAT.length > 1 ? h('div', { class: 'vi-label' }, 'Which terms') : null, WHAT.length > 1 ? seg(WHAT, () => what, k => { what = k; }) : null,
      h('div', { class: 'vi-label' }, 'As'), seg(KINDS, () => kind, k => { kind = k; }),
      local ? h('div', { class: 'vx-save' }, field('Or save in a folder', folder),
        h('button', { class: 'btn', type: 'button', onclick: async () => { const pth = await R.pickPath({ folder: true, title: 'Folder to save in' }); if (pth) folder.value = pth; } }, 'Browse…'),
        h('button', { class: 'btn', type: 'button', onclick: () => saveTo(false) }, 'Save')) : null,
      err, okay, foot(down)));
    if (!dlg.open) dlg.showModal();
  }
  function reimport(got) {
    // what a workbook that came back would change: shown row by row, ticked by default, nothing applied until Apply
    dlg.dataset.view = 'reimport';
    const FIELD = { label: 'Name', definition: 'Definition', alt: 'Also called', source: 'Source', status: 'Status' };
    const rows = [...got.changed.map(c => ({ kind: 'changed', c, on: true })), ...got.new.map(c => ({ kind: 'new', c, on: true }))];
    const err = h('div', { class: 'err', role: 'alert' }), note = h('span', { class: 'dt-muted' });
    const go = h('button', { class: 'btn primary', type: 'button' }, 'Apply');
    const tell = () => { const n = rows.filter(r => r.on).length; note.textContent = n ? `${count(n, 'change')} ticked` : 'Tick what to apply.'; go.disabled = !n; go.textContent = n ? `Apply ${count(n, 'change')}` : 'Apply'; };
    const line = r => {
      const tick = h('input', { type: 'checkbox', 'aria-label': 'Apply the change to ' + r.c.label }); tick.checked = r.on;
      tick.addEventListener('change', () => { r.on = tick.checked; tell(); });
      return h('label', { class: 'vx-row' }, tick, h('div', { class: 'vx-what' }, h('strong', {}, r.kind === 'new' ? r.c.label : r.c.name),
        r.kind === 'new' ? h('span', {}, [r.c.definition || 'no definition', r.c.status !== 'draft' ? `as ${r.c.status}` : ''].filter(Boolean).join(' · '))
          : Object.entries(r.c.fields).map(([k, [was, now]]) => h('span', { class: 'vx-change' }, h('b', {}, FIELD[k] + ': '), was ? h('del', {}, was) : h('i', {}, 'empty'), ' → ', now ? h('ins', {}, now) : h('i', {}, 'empty')))));
    };
    go.addEventListener('click', async () => {
      if (!allowed()) return;
      go.disabled = true; err.textContent = '';
      try {
        const r = await send('/api/vocab/reimport', 'POST', { new: rows.filter(x => x.on && x.kind === 'new').map(x => x.c), changed: rows.filter(x => x.on && x.kind === 'changed').map(x => x.c) });
        await show();
        if (r.refused.length) {
          put(dlg, h('div', { class: 'body' }, h('h2', {}, 'Applied, with remarks'), h('p', { class: 'chg-note' }, `${count(r.updated, 'term')} changed, ${r.added} added. ${count(r.refused.length, 'row')} need a look:`),
            h('div', { class: 'vx-list' }, r.refused.map(x => h('p', { class: 'vx-prob' }, h('b', {}, x.name + ': '), x.why))), foot()));
        } else { dlg.close(); toast(`${count(r.updated, 'term')} changed, ${r.added} added.`); }
      } catch (e) { err.textContent = e.message; go.disabled = false; }
    });
    const changed = rows.filter(r => r.kind === 'changed'), fresh = rows.filter(r => r.kind === 'new');
    const fileName = got.from || (typeof got.file === 'string' ? got.file : 'The workbook');
    put(dlg, h('div', { class: 'body' }, h('h2', {}, 'Changes in the workbook'),
      h('p', { class: 'chg-note' }, rows.length ? `${fileName}: ${count(changed.length, 'term')} changed, ${fresh.length} new, ${got.same} as they are.` : `${fileName}: nothing differs from the vocabulary.`),
      got.problems.length ? h('div', { class: 'vx-list probs' }, got.problems.map(x => h('p', { class: 'vx-prob' }, x))) : null,
      rows.length ? h('div', { class: 'vx-list' }, changed.length ? h('div', { class: 'as-group' }, h('strong', {}, `Changed (${changed.length})`)) : null, ...changed.map(line),
        fresh.length ? h('div', { class: 'as-group' }, h('strong', {}, `New (${fresh.length})`)) : null, ...fresh.map(line)) : null,
      err, h('div', { class: 'foot' }, h('span', { class: 'left' }, note), h('button', { class: 'btn', type: 'button', onclick: openImport }, 'Back'), h('button', { class: 'btn', type: 'button', onclick: () => dlg.close() }, 'Close'), rows.length ? go : null)));
    tell();
    if (!dlg.open) dlg.showModal();
  }

  // ---------- several files read in the background ----------
  const chip = $('#readChip');
  let reading = null, readPoll = null, wasRunning = false;
  const STATE = { waiting: 'Waiting', reading: 'Reading', read: 'Done', failed: 'Failed' };
  function paintChip() {
    const s = reading;
    const show2 = !!s && (s.files.length > 0 || s.toReview > 0) && s.status !== 'none';
    chip.hidden = !show2;
    if (!show2) return;
    const run = s.running, done = s.files.filter(f => f.state === 'read' || f.state === 'failed').length;
    chip.classList.toggle('run', !!run);
    chip.classList.toggle('ready', !run && s.toReview > 0);
    chip.classList.toggle('bad', !run && (s.status === 'failed' || s.status === 'interrupted'));
    chip.style.setProperty('--pct', s.percent + '%');
    put(chip, h('span', { class: 'rc-ring', 'aria-hidden': 'true' }),
      run ? `Reading ${Math.min(done + 1, s.files.length)} of ${s.files.length} · ${s.percent}%` : s.toReview ? `${count(s.toReview, 'term')} to review`
        : s.status === 'interrupted' || s.status === 'stopped' ? 'Reading stopped' : s.status === 'failed' ? 'Reading failed' : 'Files read');
    chip.title = run ? (s.doing || 'Reading files in the background') : 'The files that were read, and the terms found in them';
  }
  async function refreshReadings() {
    try { reading = await api('/api/readings'); } catch (_) { return reading; }
    paintChip();
    if (reading.running && !readPoll) readPoll = setInterval(refreshReadings, 2000);
    if (!reading.running && readPoll) { clearInterval(readPoll); readPoll = null; }
    if (wasRunning && !reading.running) {
      // it has just finished: said once; and where the user is on this page with nothing open, the list opens by itself
      const failed = reading.files.filter(f => f.state === 'failed').length;
      toast(reading.toReview ? `${count(reading.files.length - failed, 'file')} read: ${count(reading.toReview, 'term')} to review.` + (failed ? ` ${count(failed, 'file')} could not be read.` : '') : 'The files are read. No terms were found.', !reading.toReview);
      if (reading.toReview && R.stageNow && R.stageNow() === 'vocab' && !document.querySelector('dialog[open]')) reviewBatch();
      else if (dlg.open && dlg.dataset.view === 'readings') openReadings();
    } else if (dlg.open && dlg.dataset.view === 'readings') openReadings();
    wasRunning = !!reading.running;
    return reading;
  }
  R.readingsRefresh = refreshReadings;
  async function reviewBatch() {
    let got;
    try { got = await api('/api/readings/result'); } catch (e) { toast(e.message, true); return; }
    if (!data) { try { await load(); } catch (_) { /* the list still shows */ } }
    dlg.dataset.view = 'review';
    if (!dlg.open) dlg.showModal();
    review({ batch: true, file: '', kind: 'text', plain: got.plain, terms: got.terms, status: 'done', left_out: got.leftOut, skipped: got.skipped, scanned: got.scanned, pictures: got.pictures, files: got.files, error: got.error, partly: got.partly || [] });
  }
  function openReadings() {
    const s = reading;
    if (!s) return;
    dlg.dataset.view = 'readings';
    const rows = s.files.map(f => h('div', { class: 'rd-row ' + f.state },
      h('span', { class: 'rd-name', title: f.name }, f.name),
      h('span', { class: 'rd-what', title: (f.notes || []).join('\n') || null }, f.state === 'read' ? [count(f.terms || 0, 'term'), f.pages ? count(f.pages, 'page') : '', f.scanned ? `${f.scanned} scanned` : '', (f.notes || []).length ? 'not all of it read: ' + f.notes.join('; ') : ''].filter(Boolean).join(' · ') : f.state === 'failed' ? f.error : f.state === 'reading' ? (s.doing || 'Reading') : ''),
      h('span', { class: 'rd-state' }, STATE[f.state] || f.state),
      f.state === 'waiting' ? h('button', { class: 'btn link', type: 'button', onclick: async () => { try { reading = await send('/api/readings/files/' + f.id, 'DELETE'); paintChip(); openReadings(); } catch (e) { toast(e.message, true); } } }, 'Remove') : h('span', {})));
    const act = (label, path, method, cls) => h('button', { class: 'btn' + (cls ? ' ' + cls : ''), type: 'button', onclick: async () => { try { reading = await send(path, method); } catch (e) { toast(e.message, true); } await refreshReadings(); openReadings(); } }, label);
    const waiting = s.files.some(f => f.state === 'waiting');
    put(dlg, h('div', { class: 'body' }, h('h2', {}, s.running ? 'Reading files' : 'Files read'),
      h('p', { class: 'chg-note' }, s.running ? `${s.percent}% done. You can close this and keep working; the reading goes on.` + (s.model ? ` Model ${s.model}.` : ' No model is asked.')
        : s.toReview ? `${count(s.toReview, 'term')} wait to be reviewed.` : 'Nothing waits to be reviewed.'),
      s.running ? h('div', { class: 'as-progress' }, h('span', { style: `width:${s.percent}%` })) : null,
      s.running && s.asked ? h('p', { class: 'dt-muted' }, `Asking the model: ${s.answered || 0} of ${s.asked} phrases answered.`) : null,
      s.error && !s.running ? h('p', { class: 'err' }, s.error) : null,
      h('div', { class: 'rd-list' }, rows),
      h('div', { class: 'foot' }, h('span', { class: 'left' }, s.running ? act('Stop', '/api/readings/stop', 'POST') : waiting ? act('Read the rest', '/api/readings/resume', 'POST') : null,
        !s.running ? armed('Discard', 'Discard files and list?', async () => { await send('/api/readings', 'DELETE'); dlg.close(); await refreshReadings(); }) : null),
        h('button', { class: 'btn', type: 'button', onclick: openImport }, 'Add files…'),
        h('button', { class: 'btn', type: 'button', onclick: () => dlg.close() }, 'Close'),
        s.toReview ? h('button', { class: 'btn primary', type: 'button', onclick: reviewBatch }, `Review ${count(s.toReview, 'term')}`) : null)));
    if (!dlg.open) dlg.showModal();
  }
  chip.addEventListener('click', () => { if (reading && !reading.running && reading.toReview && reading.status === 'done') reviewBatch(); else openReadings(); });
  refreshReadings();

  // ---------- the same term under two names ----------
  async function openDuplicates() {
    put(dlg, h('div', { class: 'body' }, h('h2', {}, 'Find duplicates'), h('p', { class: 'chg-note' }, 'Looking…')));
    if (!dlg.open) dlg.showModal();
    let groups;
    try { ({ groups } = await api('/api/vocab/duplicates')); } catch (err) { put(dlg, h('div', { class: 'body' }, h('h2', {}, 'Find duplicates'), h('p', { class: 'err' }, err.message), foot())); return; }
    const cards = groups.map(g => {
      let keep = (g.terms.find(t => t.definition) || g.terms[0]).iri;
      const card = h('div', { class: 'vc-dup' });
      const merge = h('button', { class: 'btn primary', type: 'button' }, 'Merge into the chosen one');
      merge.addEventListener('click', async () => {
        if (!allowed()) return;
        merge.disabled = true;
        try { const got = await send('/api/vocab/merge', 'POST', { keep, drop: g.terms.filter(t => t.iri !== keep).map(t => t.iri) }); put(card, h('span', { class: 'dt-ok' }, `Merged into ${got.label}. The other names are kept as “also called”.`)); await load(); paint(); }
        catch (err) { toast(err.message, true); merge.disabled = false; }
      });
      card.append(h('div', { class: 'vc-why' }, 'Looks like one term: ' + g.why),
        ...g.terms.map(t => { const r = h('input', { type: 'radio', name: 'keep-' + g.terms[0].iri }); r.checked = t.iri === keep; r.addEventListener('change', () => { keep = t.iri; });
          return h('label', { class: 'vc-prow' }, r, h('strong', {}, t.label), h('span', {}, t.definition || 'no definition'), h('em', {}, t.status)); }),
        h('div', { class: 'vc-acts' }, merge, h('button', { class: 'btn', type: 'button', onclick: () => card.remove() }, 'Not the same')));
      return card;
    });
    put(dlg, h('div', { class: 'body' }, h('h2', {}, 'Find duplicates'),
      h('p', { class: 'chg-note' }, groups.length ? 'Choose the term to keep in each group. The others become its other names.' : 'No two terms look like the same term.'),
      h('div', { class: 'vc-dups' }, cards), foot()));
  }

  R.hooks.stage.push(stage => { if (stage === 'vocab') show(); });
  if (R.stageNow && R.stageNow() === 'vocab') show();
}

if (window.OntoDesk && window.OntoDesk.ready) startVocab(); else document.addEventListener('ontodesk-ready', startVocab, { once: true });
})();
