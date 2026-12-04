/* The Vocabulary stage: the words an organisation uses. Terms with a definition, other names, a source and a
   status; kept in vocabulary.ttl in the workspace. Import from a spreadsheet, a SKOS file or glossary text, and
   find the same term under two names. */
(function () {
'use strict';

function startVocab() {
  const R = window.OntoDesk;
  const page = $('#vocabPage');
  const allowed = () => !R.guardEdit || R.guardEdit();
  const send = (path, method, body) => api(path, { method, headers: { 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined });
  const count = (n, one, many) => `${Number(n).toLocaleString()} ${n === 1 ? one : many || one + 's'}`;
  const STATES = [['draft', 'Draft'], ['reviewed', 'Reviewed'], ['approved', 'Approved']];
  const text = (value, attrs = {}) => h('input', { type: 'text', autocomplete: 'off', value: value == null ? '' : String(value), ...attrs });
  const field = (label, control, hint) => h('label', { class: 'vc-field' }, h('span', {}, label), control, hint ? h('span', { class: 'vc-hint' }, hint) : null);
  let data = null, sel = null, adding = false, q = '', only = '', picks = new Set();

  async function load() {
    data = await api('/api/vocab');
    if (sel && !data.terms.some(t => t.iri === sel)) sel = null;
    picks = new Set([...picks].filter(i => data.terms.some(t => t.iri === i)));
    if (R.refreshShell) R.refreshShell();
    if (typeof refreshFiles === 'function') refreshFiles();          // vocabulary.ttl is a file of the workspace like any other
  }
  async function show() {
    try { await load(); } catch (err) { page.replaceChildren(h('div', { class: 'home-head' }, h('h1', {}, 'Vocabulary')), h('p', { class: 'err' }, err.message)); return; }
    paint();
  }
  R.vocabStage = show;

  // ---------- the page ----------
  function paint() {
    const terms = data.terms;
    if (!terms.length && !adding) { paintEmpty(); return; }
    const shown = terms.filter(t => (!only || t.status === only) && (!q || [t.label, t.definition, ...t.alt].some(x => x.toLowerCase().includes(q))));
    const find = h('input', { type: 'search', class: 'vc-find', placeholder: 'Find a term', 'aria-label': 'Find a term', value: q });
    find.addEventListener('input', () => { q = find.value.trim().toLowerCase(); paintList(); });
    const chip = (k, label, n) => h('button', { type: 'button', class: 'vc-chip' + (only === k ? ' on' : ''), 'aria-pressed': String(only === k), onclick: () => { only = k; paint(); } }, label, h('span', {}, String(n)));
    const listEl = h('div', { class: 'vc-list', role: 'list' }), bulk = h('div', { class: 'vc-bulk' }), detail = h('div', { class: 'vc-detail' });
    function paintList() {
      const rows = terms.filter(t => (!only || t.status === only) && (!q || [t.label, t.definition, ...t.alt].some(x => x.toLowerCase().includes(q))));
      listEl.replaceChildren(...(rows.length ? rows.map(t => {
        const tick = h('input', { type: 'checkbox', 'aria-label': 'Select ' + t.label }); tick.checked = picks.has(t.iri);
        tick.addEventListener('click', e => e.stopPropagation());
        tick.addEventListener('change', () => { if (tick.checked) picks.add(t.iri); else picks.delete(t.iri); paintBulk(); });
        return h('div', { class: 'vc-row' + (t.iri === sel && !adding ? ' sel' : ''), role: 'listitem', tabindex: '0', onclick: () => { sel = t.iri; adding = false; paint(); },
          onkeydown: e => { if (e.key === 'Enter') { sel = t.iri; adding = false; paint(); } } },
          tick, h('div', { class: 'vc-main' }, h('strong', {}, t.label, t.suggested ? h('span', { class: 'vc-sug', title: 'Suggested by the assistant; not reviewed yet' }, 'suggested') : null), t.alt.length ? h('span', { class: 'vc-alt' }, 'also: ' + t.alt.join(', ')) : null),
          h('div', { class: 'vc-def' + (t.definition ? '' : ' none') }, t.definition || 'No definition yet'), h('span', { class: 'vc-status ' + t.status }, t.status));
      }) : [h('p', { class: 'dt-empty' }, 'No term matches.')]));
    }
    function paintBulk() {
      const n = picks.size;
      bulk.hidden = !n;
      if (!n) return;
      const mark = s => h('button', { class: 'btn', type: 'button', onclick: async () => { if (!allowed()) return; try { await send('/api/vocab/status', 'POST', { iris: [...picks], status: s }); toast(`Marked ${count(n, 'term')} ${s}.`); picks.clear(); await show(); } catch (err) { toast(err.message, true); } } }, 'Mark ' + s);
      bulk.replaceChildren(h('strong', {}, count(n, 'term') + ' selected'), mark('reviewed'), mark('approved'),
        armed('Delete', `Delete ${count(n, 'term')}?`, async () => { await send('/api/vocab/remove', 'POST', { iris: [...picks] }); toast(`Deleted ${count(n, 'term')}.`); picks.clear(); await show(); }),
        h('button', { class: 'more', type: 'button', onclick: () => { picks.clear(); paintList(); paintBulk(); } }, 'Clear'));
    }
    paintList(); paintBulk();
    paintDetail(detail);
    const c = data.counts;
    page.replaceChildren(h('div', { class: 'vocab words' },
      h('div', { class: 'home-head' }, h('h1', {}, 'Vocabulary'),
        h('p', {}, `${count(terms.length, 'term')}` + (data.undefined ? `, ${data.undefined} without a definition` : '') + '. Kept in ', h('code', {}, data.file), ' in the workspace.')),
      h('div', { class: 'vc-bar' }, h('button', { class: 'btn primary', type: 'button', onclick: () => { adding = true; sel = null; paint(); } }, '+ Term'),
        h('button', { class: 'btn', type: 'button', onclick: openImport }, 'Import…'), h('button', { class: 'btn', type: 'button', onclick: openDuplicates }, 'Find duplicates'), h('span', { class: 'vc-sp' }), find),
      h('div', { class: 'vc-chips', role: 'group', 'aria-label': 'Show terms by status' }, chip('', 'All', terms.length), ...STATES.map(([k, l]) => chip(k, l, c[k]))),
      bulk,
      h('div', { class: 'vc-split' }, listEl, detail)));
    void shown;
  }
  function paintEmpty() {
    const ns = text(data.namespace, { spellcheck: 'false' });
    page.replaceChildren(h('div', { class: 'vocab words soon' },
      h('h1', {}, 'Vocabulary'), h('p', { class: 'lead' }, 'The words your organisation uses, before anyone models them: each with a definition, other names, a source and a status.'),
      h('div', { class: 'vc-start' }, field('Address for terms', ns, 'Every term gets a web address under this one. It is fixed with the first term.'),
        h('div', { class: 'soon-acts' }, h('button', { class: 'btn primary', type: 'button', onclick: () => { data.namespace = ns.value.trim() || data.namespace; adding = true; paint(); } }, '+ First term'),
          h('button', { class: 'btn', type: 'button', onclick: () => { data.namespace = ns.value.trim() || data.namespace; openImport(); } }, 'Import from a spreadsheet, a SKOS file or text…')))));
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
    if (!t) { el.replaceChildren(h('p', { class: 'vc-pick' }, 'Pick a term to see and change it.')); return; }
    const f = { label: text(t.label, { placeholder: 'For example: Overdue fee' }), definition: h('textarea', { rows: '4', spellcheck: 'true', placeholder: 'What it means, in a sentence or two' }, t.definition),
      alt: text(t.alt.join(', '), { placeholder: 'Other names, separated by commas' }), source: text(t.source, { placeholder: 'Where it comes from: a policy, a system, a person' }) };
    let status = t.status;
    const seg = h('div', { class: 'vc-seg', role: 'group', 'aria-label': 'Status' }, STATES.map(([k, l]) => { const b = h('button', { type: 'button', 'aria-pressed': String(k === status), onclick: () => { status = k; [...seg.children].forEach(x => x.setAttribute('aria-pressed', String(x === b))); } }, l); return b; }));
    const err = h('div', { class: 'err', role: 'alert' });
    const save = h('button', { class: 'btn primary', type: 'button' }, adding ? 'Add term' : 'Save');
    const run = async () => {
      if (!allowed()) return;
      err.textContent = ''; save.disabled = true;
      const body = { label: f.label.value, definition: f.definition.value, alt: f.alt.value.split(/[;,\n]/).map(x => x.trim()).filter(Boolean), source: f.source.value, status };
      try {
        const got = adding ? await send('/api/vocab/terms', 'POST', { ...body, namespace: data.namespace }) : await send('/api/vocab/terms', 'PUT', { ...body, iri: t.iri });
        toast(adding ? `Added ${got.label}.` : `Saved ${got.label}.`);
        sel = got.iri; adding = false; await show();
      } catch (e) { err.textContent = e.message; save.disabled = false; }
    };
    save.addEventListener('click', run);
    for (const k of ['label', 'alt', 'source']) f[k].addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); run(); } });
    el.replaceChildren(h('h2', {}, adding ? 'New term' : t.label),
      adding ? null : h('div', { class: 'vc-iri', title: 'The address of this term' }, t.iri),
      field('Name', f.label), field('Definition', f.definition), field('Also called', f.alt), field('Source', f.source),
      h('div', { class: 'vc-field' }, h('span', {}, 'Status'), seg), err,
      h('div', { class: 'vc-acts' }, save,
        adding ? h('button', { class: 'btn', type: 'button', onclick: () => { adding = false; paint(); } }, 'Cancel')
          : armed('Delete', 'Delete this term?', async () => { await send('/api/vocab/remove', 'POST', { iris: [t.iri] }); toast(`Deleted ${t.label}.`); sel = null; await show(); })));
    if (adding) setTimeout(() => f.label.focus(), 0);
  }

  // ---------- bringing terms in ----------
  const dlg = h('dialog', { class: 'ontodesk wide vc-dlg' });
  document.body.append(dlg);
  dlg.addEventListener('cancel', e => { e.preventDefault(); dlg.close(); });
  const foot = (...buttons) => h('div', { class: 'foot' }, h('button', { class: 'btn', type: 'button', onclick: () => dlg.close() }, 'Close'), ...buttons);
  function openImport() {
    const file = h('input', { type: 'file', accept: '.csv,.tsv,.xlsx,.xlsm,.ttl,.txt,.md,.pdf,.docx,.pptx,.html,.htm' });
    const pasted = h('textarea', { rows: '7', spellcheck: 'false', placeholder: 'Overdue fee: a charge for returning an item late.\nReservation – asking for an item that is out on loan.' });
    const err = h('div', { class: 'err', role: 'alert' });
    const read = h('button', { class: 'btn primary', type: 'button' }, 'Read');
    read.addEventListener('click', async () => {
      err.textContent = ''; read.disabled = true;
      try {
        let got;
        if (file.files[0]) { const fd = new FormData(); fd.append('file', file.files[0]); got = await api('/api/vocab/import/read', { method: 'POST', body: fd }); got.from = file.files[0].name; got.file = file.files[0]; }
        else if (pasted.value.trim()) got = await send('/api/vocab/import/text', 'POST', { text: pasted.value });
        else { err.textContent = 'Choose a file or paste some text.'; read.disabled = false; return; }
        preview(got);
      } catch (e) { err.textContent = e.message; read.disabled = false; }
    });
    const A = R.assistant, on = A && A.ready();
    const ask = h('button', { class: 'btn' + (on ? ' primary' : ''), type: 'button', title: 'The assistant reads the file, names the terms it is about and drafts their definitions' }, 'Read with the assistant');
    ask.addEventListener('click', async () => {
      if (!allowed()) return;
      if (!on) { dlg.close(); A.open(); return; }
      err.textContent = ''; ask.disabled = true;
      try {
        if (file.files[0]) { const fd = new FormData(); fd.append('file', file.files[0]); await api('/api/assistant/terms/read', { method: 'POST', body: fd }); }
        else if (pasted.value.trim()) await send('/api/assistant/terms/text', 'POST', { text: pasted.value });
        else { err.textContent = 'Choose a file or paste some text.'; ask.disabled = false; return; }
        watchReading();
      } catch (e) { err.textContent = e.message; ask.disabled = false; }
    });
    if (on) read.classList.remove('primary');
    dlg.replaceChildren(h('div', { class: 'body' }, h('h2', {}, 'Import terms'),
      h('p', { class: 'chg-note' }, 'From a spreadsheet, a SKOS file, a document (PDF, Word, PowerPoint) or text. You see what would come in before anything is added.'),
      field('A file', file), field('Or paste text', pasted, 'A glossary line reads like “Term: what it means”.'),
      h('p', { class: 'vc-two' }, h('b', {}, 'Read'), ' takes the file as it is: columns of a sheet, glossary lines, phrases that look like terms. ',
        h('b', {}, 'Read with the assistant'), on ? ' names the terms a file is about and drafts their definitions.' : ' does more, but the assistant is off: the button opens its settings.'),
      err, foot(read, ask)));
    if (!dlg.open) dlg.showModal();
  }
  function preview(got) {
    const source = text(got.from ? got.from.replace(/\.[^.]+$/, '') : '', { placeholder: 'Optional: where these terms come from' });
    const err = h('div', { class: 'err', role: 'alert' }), list = h('div', { class: 'vc-prev' }), note = h('span', { class: 'dt-muted' });
    const add = h('button', { class: 'btn primary', type: 'button' }, 'Add');
    let terms = [];                                  // what would be added, each with a tick
    const have = new Set(data.terms.map(t => t.label.toLowerCase()));
    function fill() {
      list.replaceChildren(...terms.slice(0, 300).map(t => {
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
          : f ? `${count(got.rows.length, 'row')}, ${count(f.distinct, 'different name')} in “${cols.label.value}”.` + (f.distinct <= 1 && got.rows.length > 1 ? ' This column repeats one value: choose another column for the name.' : f.people ? ' This column holds people, not terms: choose another column.' : '') : 'Choose the column that holds the names.';
        said.classList.toggle('warn', !byHead && !!f && ((f.distinct <= 1 && got.rows.length > 1) || f.people));
        const role = Object.fromEntries(Object.entries(cols).filter(([, s]) => s.value).map(([k, s]) => [s.value, { label: 'name', definition: 'definition', alt: 'other names', source: 'source' }[k]]));
        table.replaceChildren(h('table', {},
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
    dlg.replaceChildren(h('div', { class: 'body' }, h('h2', {}, 'Import terms'),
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
      dlg.replaceChildren(h('div', { class: 'body' }, h('h2', {}, 'The assistant is reading'),
        h('p', { class: 'chg-note' }, `${st.file}: ${st.about}. Model ${st.model}.` + (st.kind === 'table' ? ' It sees the column names and a few values of each, not the rows.' : st.candidates ? ` ${st.candidates} phrases that look like terms were found by rules; the model defines them.` : '')),
        h('div', { class: 'as-progress' }, h('span', { style: `width:${pct}%` })),
        h('p', { class: 'dt-muted' }, `${st.doing || 'Working'} · ${count(st.found || 0, 'term')} so far`),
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
    const items = st.terms.map(t => ({ t, on: t.match.kind === 'new' || t.match.kind === 'same', as: t.match.kind === 'same' ? 'alt' : 'add' }));
    const source = text(st.file === 'pasted.txt' ? '' : st.file.replace(/\.[^.]+$/, ''), { placeholder: 'Where these terms come from' });
    const err = h('div', { class: 'err', role: 'alert' }), note = h('span', { class: 'dt-muted' });
    const add = h('button', { class: 'btn primary', type: 'button' }, 'Add');
    const tell = () => { const n = items.filter(i => i.on && i.t.match.kind !== 'there').length; note.textContent = n ? `${count(n, 'term')} accepted` : 'Tick what you accept.'; add.disabled = !n; add.textContent = n ? `Add ${count(n, 'term')}` : 'Add'; };
    const row = i => {
      const t = i.t, kind = t.match.kind;
      const tick = h('input', { type: 'checkbox', 'aria-label': 'Accept ' + t.name }); tick.checked = i.on; tick.disabled = kind === 'there';
      tick.addEventListener('change', () => { i.on = tick.checked; tell(); });
      const name = text(t.name), def = h('textarea', { rows: '2', spellcheck: 'true', placeholder: 'No definition: the assistant could not tell' }, t.definition), also = text(t.also.join(', '), { placeholder: 'other names' });
      name.addEventListener('input', () => { t.name = name.value; }); def.addEventListener('input', () => { t.definition = def.value; });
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
        h('div', { class: 'as-what' }, h('div', { class: 'as-line' }, name, t.unsure ? h('span', { class: 'ftag warn', title: 'The assistant could not tell what this means' }, 'unsure') : null, t.match.why ? h('span', { class: 'dt-muted' }, t.match.why) : null),
          kind === 'there' ? h('span', { class: 'dt-muted' }, t.match.definition || 'in the vocabulary, without a definition') : def,
          kind === 'there' ? null : h('div', { class: 'as-line' }, also, how),
          t.from ? h('span', { class: 'as-from', title: t.from }, 'seen in: ' + t.from) : null));
    };
    const groups = ['clash', 'same', 'new', 'there'].map(k => [k, items.filter(i => i.t.match.kind === k)]).filter(([, list]) => list.length);
    add.addEventListener('click', async () => {
      if (!allowed()) return;
      err.textContent = ''; add.disabled = true;
      const chosen = items.filter(i => i.on && i.t.match.kind !== 'there');
      const taken = new Set(data.terms.map(x => x.label.toLowerCase()));
      const dup = chosen.find(i => i.as === 'add' && taken.has(i.t.name.trim().toLowerCase()));
      if (dup) { err.textContent = `${dup.t.name} is already a term. Give it another name, or untick it.`; add.disabled = false; return; }
      try {
        const r = await send('/api/assistant/terms/apply', 'POST', { source: source.value.trim(), items: chosen.map(i => (i.as === 'alt' ? { action: 'alt', iri: i.t.match.iri, name: i.t.name, also: i.t.also } : { action: 'add', name: i.t.name, definition: i.t.definition, also: i.t.also })) });
        dlg.close();
        toast(`Added ${count(r.added, 'term')} as drafts` + (r.named ? `, ${count(r.named, 'new name')} on existing terms` : '') + '.');
        only = ''; await show();
      } catch (e) { err.textContent = e.message; add.disabled = false; }
    });
    dlg.replaceChildren(h('div', { class: 'body' }, h('h2', {}, 'What the assistant found'),
      h('p', { class: 'chg-note' }, `${count(st.terms.length, 'term')} in ${st.file}. Go through them: change what is wrong, untick what you do not want. Added terms are drafts, marked as suggested.`),
      st.status === 'failed' ? h('p', { class: 'err' }, `The assistant stopped early: ${st.error}` + (st.terms.length ? ' What it found until then is below.' : '')) : st.status === 'stopped' ? h('p', { class: 'dt-muted' }, 'Stopped. What was found until then is below.') : null,
      st.terms.length ? h('div', { class: 'as-list' }, groups.flatMap(([k, list]) => [h('div', { class: 'as-group' }, h('strong', {}, `${KIND[k][0]} (${list.length})`), h('span', {}, KIND[k][1])), ...list.map(row)])) : h('p', { class: 'dt-empty' }, 'No terms found.'),
      st.terms.length ? field('Source', source) : null, err,
      h('div', { class: 'foot' }, h('span', { class: 'left' }, note), h('button', { class: 'btn', type: 'button', onclick: openImport }, 'Back'), h('button', { class: 'btn', type: 'button', onclick: () => dlg.close() }, 'Close'), st.terms.length ? add : null)));
    tell();
  }

  // ---------- the same term under two names ----------
  async function openDuplicates() {
    dlg.replaceChildren(h('div', { class: 'body' }, h('h2', {}, 'Find duplicates'), h('p', { class: 'chg-note' }, 'Looking…')));
    if (!dlg.open) dlg.showModal();
    let groups;
    try { ({ groups } = await api('/api/vocab/duplicates')); } catch (err) { dlg.replaceChildren(h('div', { class: 'body' }, h('h2', {}, 'Find duplicates'), h('p', { class: 'err' }, err.message), foot())); return; }
    const cards = groups.map(g => {
      let keep = (g.terms.find(t => t.definition) || g.terms[0]).iri;
      const card = h('div', { class: 'vc-dup' });
      const merge = h('button', { class: 'btn primary', type: 'button' }, 'Merge into the chosen one');
      merge.addEventListener('click', async () => {
        if (!allowed()) return;
        merge.disabled = true;
        try { const got = await send('/api/vocab/merge', 'POST', { keep, drop: g.terms.filter(t => t.iri !== keep).map(t => t.iri) }); card.replaceChildren(h('span', { class: 'dt-ok' }, `Merged into ${got.label}. The other names are kept as “also called”.`)); await load(); paint(); }
        catch (err) { toast(err.message, true); merge.disabled = false; }
      });
      card.append(h('div', { class: 'vc-why' }, 'Looks like one term: ' + g.why),
        ...g.terms.map(t => { const r = h('input', { type: 'radio', name: 'keep-' + g.terms[0].iri }); r.checked = t.iri === keep; r.addEventListener('change', () => { keep = t.iri; });
          return h('label', { class: 'vc-prow' }, r, h('strong', {}, t.label), h('span', {}, t.definition || 'no definition'), h('em', {}, t.status)); }),
        h('div', { class: 'vc-acts' }, merge, h('button', { class: 'btn', type: 'button', onclick: () => card.remove() }, 'Not the same')));
      return card;
    });
    dlg.replaceChildren(h('div', { class: 'body' }, h('h2', {}, 'Find duplicates'),
      h('p', { class: 'chg-note' }, groups.length ? 'Choose the term to keep in each group. The others become its other names.' : 'No two terms look like the same term.'),
      h('div', { class: 'vc-dups' }, cards), foot()));
  }

  R.hooks.stage.push(stage => { if (stage === 'vocab') show(); });
  if (R.stageNow && R.stageNow() === 'vocab') show();
}

if (window.OntoDesk && window.OntoDesk.ready) startVocab(); else document.addEventListener('ontodesk-ready', startVocab, { once: true });
})();
