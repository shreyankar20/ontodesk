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
  let labelOf = new Map();             // the name of each term, to show what a term stands under
  const hasChild = new Set();          // terms that have narrower terms: they are placed too, as the top of a tree or inside one
  const placedIn = t => (t.broader || []).length > 0 || hasChild.has(t.iri);
  const FLAGS = [['nodef', 'No definition', t => !t.definition.trim()], ['suggested', 'Suggested', t => t.suggested], ['dup', 'Possible duplicate', t => t.duplicate], ['loose', 'Not in the tree', t => !placedIn(t)]];
  // Vocabulary and Taxonomy are two views of the same terms: a list and a tree. This switch stands at the top of both.
  const viewTabs = (now, terms, placed) => h('div', { class: 'ws-switch', role: 'tablist', 'aria-label': 'Two views of the same terms' },
    ...[['vocab', 'List', `${Number(terms).toLocaleString()} ${terms === 1 ? 'term' : 'terms'}`, 'M5 6h14M5 12h14M5 18h14'], ['tax', 'Tree', `${Number(placed).toLocaleString()} placed`, 'M6 5v14M6 9h6v0M6 15h10M12 9v0']].map(([k, label, n, d]) =>
      h('button', { type: 'button', role: 'tab', class: 'ws-tab' + (now === k ? ' on' : ''), 'aria-selected': String(now === k), title: k === 'vocab' ? 'The terms as a list: names, definitions, status' : 'The same terms as trees, from broad to narrow',
        onclick: () => { if (now !== k) R.stage(k); } },
        (() => { const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); svg.setAttribute('viewBox', '0 0 24 24'); svg.setAttribute('width', '15'); svg.setAttribute('height', '15'); svg.setAttribute('aria-hidden', 'true');
          const path = document.createElementNS('http://www.w3.org/2000/svg', 'path'); path.setAttribute('d', d); path.setAttribute('fill', 'none'); path.setAttribute('stroke', 'currentColor'); path.setAttribute('stroke-width', '1.8'); path.setAttribute('stroke-linecap', 'round'); svg.append(path); return svg; })(),
        h('strong', {}, label), h('span', {}, n))),
    h('span', { class: 'ws-note' }, 'Two views of the same terms'));

  // ---------- several vocabulary files: which one is being worked on ----------
  // A workspace can have several vocabulary files, each under the name the person gave it. They are ordinary files.
  // One is being worked on; this picker changes it or makes a new one. It stands at the top of Vocabulary and
  // Taxonomy, in the import window and in the write bar of a draft.
  let vfiles = { file: 'vocabulary.ttl', files: ['vocabulary.ttl'], none: false };
  R.vocabFilesLoad = async () => { try { vfiles = await api('/api/vocab/files'); } catch (_) { /* the list stays as it was */ } return vfiles; };
  R.vocabFiles = () => vfiles;
  R.vocabFilesLoad();                    // known from the start, for the write bar of a draft
  const ndlg = h('dialog', { class: 'ontodesk' });
  document.body.append(ndlg);
  // ask for the name of a new vocabulary file, make it, and work on it
  function newVocabFile(done, cancel) {
    const name = text('', { placeholder: 'For example: bindery-terms', spellcheck: 'false' });
    const err = h('div', { class: 'err', role: 'alert' });
    const ok = h('button', { class: 'btn primary', type: 'button' }, 'Create');
    let made = false;
    const go = async () => {
      if (!allowed()) return;
      err.textContent = ''; ok.disabled = true;
      try { const got = await send('/api/vocab/files', 'POST', { name: name.value }); vfiles = { file: got.file, files: got.files, none: !!got.none }; made = true; ndlg.close(); toast(`Made ${got.file}.`); if (typeof refreshFiles === 'function') refreshFiles(); if (done) done(got.file); }
      catch (e) { err.textContent = e.message; }
      ok.disabled = false;
    };
    ok.addEventListener('click', go);
    name.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); go(); } });
    put(ndlg, h('div', { class: 'body' }, h('h2', {}, 'New vocabulary file'), h('p', {}, 'An empty vocabulary under a name you choose. It is an ordinary file of the workspace.'),
      field('Name of the file', name, 'A plain name. ".ttl" is added.'), err,
      h('div', { class: 'foot' }, h('button', { class: 'btn', type: 'button', onclick: () => ndlg.close() }, 'Cancel'), ok)));
    ndlg.onclose = () => { if (!made && cancel) cancel(); };
    ndlg.showModal(); name.focus();
  }
  // the picker itself: the files there are, and "New vocabulary file…" at the end
  function vocabPicker(done, label) {
    const NEW = '\u0000new';
    const pick = h('select', { class: 'vf-pick', 'aria-label': 'Vocabulary file', title: 'The vocabulary file being worked on' },
      vfiles.files.map(n => h('option', { value: n }, n)), h('option', { value: NEW }, '+ New vocabulary file…'));
    pick.value = vfiles.file;
    pick.addEventListener('change', async () => {
      if (pick.value === NEW) { newVocabFile(done, () => { pick.value = vfiles.file; }); return; }
      try { const got = await send('/api/vocab/file', 'POST', { name: pick.value }); vfiles = { file: got.file, files: got.files, none: !!got.none }; if (done) done(got.file); }
      catch (e) { toast(e.message, true); pick.value = vfiles.file; }
    });
    return h('label', { class: 'vf' }, h('span', { class: 'vf-lab' }, label || 'Vocabulary file'), pick);
  }
  R.vocabPicker = vocabPicker;
  // from the Files panel: work on this vocabulary file and show it
  R.vocabOpen = async name => { try { const got = await send('/api/vocab/file', 'POST', { name }); vfiles = { file: got.file, files: got.files, none: !!got.none }; } catch (e) { toast(e.message, true); return; } sel = null; adding = false; picks.clear(); pageNo = 0; if (R.stageNow() === 'vocab') show(); else R.stage('vocab'); };
  // the vocabulary file itself: another name, or out of the workspace (into its trash)
  function renameVocabFile() {
    const name = text(vfiles.file.replace(/\.ttl$/i, ''), { spellcheck: 'false' });
    const err = h('div', { class: 'err', role: 'alert' });
    const ok = h('button', { class: 'btn primary', type: 'button' }, 'Rename');
    const go = async () => { if (!allowed()) return; err.textContent = ''; ok.disabled = true; try { const got = await send('/api/vocab/file', 'PUT', { name: name.value }); vfiles = { file: got.file, files: got.files, none: !!got.none }; ndlg.close(); toast(`The file is now ${got.file}.`); if (typeof refreshFiles === 'function') refreshFiles(); afterSwitch(); } catch (e) { err.textContent = e.message; } ok.disabled = false; };
    ok.addEventListener('click', go);
    name.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); go(); } });
    put(ndlg, h('div', { class: 'body' }, h('h2', {}, 'Rename the vocabulary file'), field('Name of the file', name, 'A plain name. ".ttl" is added.'), err,
      h('div', { class: 'foot' }, h('button', { class: 'btn', type: 'button', onclick: () => ndlg.close() }, 'Cancel'), ok)));
    ndlg.onclose = null; ndlg.showModal(); name.focus(); name.select();
  }
  function deleteVocabFile() {
    const err = h('div', { class: 'err', role: 'alert' });
    const ok = h('button', { class: 'btn vc-del armed', type: 'button' }, 'Delete the file');
    ok.addEventListener('click', async () => {
      if (!allowed()) return;
      err.textContent = ''; ok.disabled = true;
      try { const r = await fetch('/api/vocab/file', { method: 'DELETE', headers: { 'X-OntoDesk': '1' } }); const got = await r.json(); if (!r.ok) throw new Error(got.detail || r.statusText); vfiles = { file: got.file, files: got.files, none: !!got.none }; named = false; ndlg.close(); toast(`Removed ${got.removed}. It is in the trash of the workspace.`); if (typeof refreshFiles === 'function') refreshFiles(); afterSwitch(); }
      catch (e) { err.textContent = e.message; }
      ok.disabled = false;
    });
    put(ndlg, h('div', { class: 'body' }, h('h2', {}, `Delete ${vfiles.file}?`), h('p', {}, 'The file with all its terms and its tree leaves the workspace. It is moved to the trash folder of the workspace, not erased.'), err,
      h('div', { class: 'foot' }, h('button', { class: 'btn', type: 'button', onclick: () => ndlg.close() }, 'Cancel'), ok)));
    ndlg.onclose = null; ndlg.showModal();
  }
  const afterSwitch = () => { sel = null; adding = false; picks.clear(); pageNo = 0; const st = R.stageNow && R.stageNow(); if (st === 'tax' && R.taxonomyStage) R.taxonomyStage(); else show(); };
  // beside the picker, in plain sight: a new vocabulary file
  const newBtn = () => h('button', { class: 'btn vf-new', type: 'button', title: 'A new, empty vocabulary file under a name you choose', onclick: () => newVocabFile(afterSwitch) }, '+ New');
  R.wordsSwitch = (now, terms, placed) => h('div', { class: 'ws-row' }, vocabPicker(afterSwitch), newBtn(), viewTabs(now, terms, placed));
  R.vocabBar = () => (vfiles.none ? null : h('div', { class: 'ws-row' }, vocabPicker(afterSwitch), newBtn()));      // for the pages of a vocabulary without terms; nothing before a file is named
  const RANK = { draft: 0, reviewed: 1, approved: 2 };

  async function load() {
    data = await api('/api/vocab');
    vfiles = { file: data.file, files: data.files, none: !!data.none };
    labelOf = new Map(data.terms.map(t => [t.iri, t.label]));
    hasChild.clear(); for (const t of data.terms) for (const b of t.broader || []) hasChild.add(b);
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
            (() => { const up = (t.broader || []).map(i => labelOf.get(i)).filter(Boolean)[0]; return up ? h('button', { class: 'vc-under', type: 'button', title: `Stands under ${up} in the tree. Click to see it there.`, onclick: e => { e.stopPropagation(); if (R.taxonomyOpen) R.taxonomyOpen(t.iri); } }, '↳ ' + up) : null; })(),
            t.duplicate ? h('span', { class: 'vc-sug dup', title: 'May be the same as another term: see Find duplicates' }, 'duplicate?') : null),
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
    // the actions used now and then, behind one button, each with a line saying what it does
    const moreMenu = items => {
      const list = h('div', { class: 'vt-menu', role: 'menu', hidden: '' }, items.map(it => it ? h('button', { type: 'button', role: 'menuitem', class: it[3] || null, onclick: () => { list.hidden = true; it[2](); } }, h('strong', {}, it[0]), h('span', {}, it[1])) : h('div', { class: 'sep' })));
      const b = h('button', { class: 'btn', type: 'button', 'aria-haspopup': 'menu', 'aria-expanded': 'false' }, 'More ▾');
      const shut = e => { if (!wrap.contains(e.target)) { list.hidden = true; b.setAttribute('aria-expanded', 'false'); document.removeEventListener('click', shut, true); } };
      b.addEventListener('click', () => { list.hidden = !list.hidden; b.setAttribute('aria-expanded', String(!list.hidden)); if (!list.hidden) document.addEventListener('click', shut, true); });
      const wrap = h('div', { class: 'vt-more', onkeydown: e => { if (e.key === 'Escape') { list.hidden = true; b.focus(); } } }, b, list);
      return wrap;
    };
    const btn = (label, cls, run, title) => h('button', { class: 'btn' + (cls ? ' ' + cls : ''), type: 'button', title: title || null, onclick: run }, label);
    put(page, h('div', { class: 'vocab words vt' },
      h('div', { class: 'vt-head' },
        h('div', {}, R.wordsSwitch('vocab', terms.length, terms.filter(placedIn).length), h('h1', {}, 'Vocabulary'),
          h('p', {}, `${count(terms.length, 'term')}` + (data.undefined ? ` · ${data.undefined} without a definition` : '') + ' · kept in ', R.pathChip ? R.pathChip(data.where || data.file, { what: 'vocabulary' }) : h('code', {}, data.file))),
        h('div', { class: 'vt-acts' }, moreMenu([
          ['Find duplicates', 'Terms that may be the same, to merge.', openDuplicates],
          ['Clean up with the model…', 'Lists terms that are no real concept.', () => R.vocabCleanup && R.vocabCleanup()],
          ['Export…', 'The terms shown, as SKOS, Excel or CSV.', () => openExport(matches())],
          null,
          ['Clear all…', 'Removes every term. A copy is kept.', openClear, 'danger'],
          null,
          ['Rename this vocabulary file…', 'Another name for ' + vfiles.file + '.', renameVocabFile],
          ['Delete this vocabulary file…', 'The file goes to the trash of the workspace.', deleteVocabFile, 'danger']]),
          btn('Add to ontology…', '', openOntology), btn('Import…', '', openImport), btn('+ Term', 'primary', () => { adding = true; sel = null; paint(); }))),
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
  // No vocabulary file has a name from the person yet (none exists, or only an empty one under the app's first
  // name): the page asks for the name before anything else.
  const unnamed = () => !data.terms.length && (data.none || (data.file === 'vocabulary.ttl' && data.files.length <= 1));
  function paintName() {
    const name = text('', { placeholder: 'For example: bindery-terms', spellcheck: 'false', 'aria-label': 'Name of the vocabulary file' });
    const err = h('div', { class: 'err', role: 'alert' });
    const ok = h('button', { class: 'btn primary', type: 'button' }, 'Create the vocabulary');
    const go = async () => {
      if (!allowed()) return;
      err.textContent = ''; ok.disabled = true;
      try {
        // an empty file under the app's first name is given the name; otherwise a new file is made
        const got = data.exists ? await send('/api/vocab/file', 'PUT', { name: name.value }) : await send('/api/vocab/files', 'POST', { name: name.value });
        vfiles = { file: got.file, files: got.files, none: !!got.none }; named = true; toast(`Made ${got.file}.`); if (typeof refreshFiles === 'function') refreshFiles(); await show();
      } catch (e) { err.textContent = e.message; ok.disabled = false; }
    };
    ok.addEventListener('click', go);
    name.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); go(); } });
    put(page, h('div', { class: 'vocab words v0' },
      h('div', { class: 'v0-head' }, h('h1', {}, 'Vocabulary'), h('p', {}, 'The words your organisation uses, each with a definition.')),
      h('div', { class: 'v0-name' }, h('strong', {}, 'Name your vocabulary file'), h('p', {}, 'The terms are kept in a file of the workspace under this name. You can have several, and rename them later.'),
        h('div', { class: 'v0-namerow' }, name, h('span', { class: 'v0-ext' }, '.ttl'), ok), err)));
    setTimeout(() => name.focus(), 0);
  }
  let named = false;                   // the person has just named the file: the empty page that follows is the normal one
  function paintEmpty() {
    if (unnamed() && !named) { paintName(); return; }
    const ns = text(data.namespace, { spellcheck: 'false', 'aria-label': 'Address for terms' });
    const keep = () => { data.namespace = ns.value.trim() || data.namespace; };
    const svg = d => { const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); s.setAttribute('viewBox', '0 0 24 24'); s.setAttribute('width', '26'); s.setAttribute('height', '26'); s.setAttribute('fill', 'none'); s.setAttribute('stroke', 'currentColor'); s.setAttribute('stroke-width', '1.7'); s.setAttribute('stroke-linecap', 'round'); s.setAttribute('stroke-linejoin', 'round'); s.setAttribute('aria-hidden', 'true'); s.innerHTML = d; return s; };
    const card = (icon, title, line, run, main) => h('button', { class: 'v0-card' + (main ? ' main' : ''), type: 'button', onclick: run }, h('span', { class: 'v0-ico' }, svg(icon)), h('strong', {}, title), h('span', {}, line));
    put(page, h('div', { class: 'vocab words v0' },
      h('div', { class: 'v0-head' }, R.vocabBar(), h('h1', {}, 'Vocabulary'), h('p', {}, 'The words your organisation uses, each with a definition.')),
      h('div', { class: 'v0-cards' },
        card('<path d="M12 15V4M8 8l4-4 4 4"/><path d="M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3"/>', 'Import from a file', 'PDF, Word, PowerPoint, Excel, CSV or SKOS. You see every term before it is added.', () => { keep(); openImport(); }, true),
        card('<path d="M12 5v14M5 12h14"/>', 'Add a term by hand', 'Start with one term and its definition.', () => { keep(); adding = true; paint(); })),
      data.exists ? h('p', { class: 'v0-file' }, h('code', {}, data.file), h('button', { class: 'btn link', type: 'button', onclick: renameVocabFile }, 'Rename…'), h('button', { class: 'btn link', type: 'button', onclick: deleteVocabFile }, 'Delete…')) : null,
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
        field('Name', f.label), field('Definition', f.definition), field('Also called', f.alt, 'Separate names with commas.'), field('Source', f.source),
        adding ? null : (() => {      // where the term stands in the taxonomy, and the way there
          const up = (t.broader || []).map(i => (data.terms.find(x => x.iri === i) || {}).label).filter(Boolean)[0];
          return h('div', { class: 'vd-tax' }, h('span', { class: 'vd-label' }, 'Broader term'), h('span', { class: up ? '' : 'dt-muted' }, up || 'Not placed in the taxonomy'),
            h('button', { class: 'btn link', type: 'button', onclick: () => R.taxonomyOpen && R.taxonomyOpen(t.iri) }, up ? 'Show in Taxonomy' : 'Place it'));
        })(), err),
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
    const file = h('input', { type: 'file', hidden: '', multiple: '', accept: '.csv,.tsv,.xlsx,.xlsm,.ttl,.txt,.md,.pdf,.docx,.pptx,.html,.htm,.zip' });
    dlg.dataset.view = 'import';
    const pasted = h('textarea', { rows: '5', spellcheck: 'false', 'aria-label': 'Text to read', placeholder: 'Overdue fee: a charge for returning an item late.\nReservation – asking for an item that is out on loan.' });
    const err = h('div', { class: 'err', role: 'alert' });
    const A = R.assistant, on = !!(A && A.ready());
    let how = on ? 'assistant' : 'plain';
    // the file: dropped here or chosen; its name shows once it is there
    const drop = h('div', { class: 'vi-drop', tabindex: '0', role: 'button', 'aria-label': 'Choose a file' });
    // a zip of documents: what is in it is looked at as soon as it is chosen, and said before anything is read
    const isZip = x => /\.zip$/i.test(x.name);
    const looked = new Map();          // file -> what the archive holds, or why it cannot be opened
    const lookInto = async z => {
      if (looked.has(z)) return;
      looked.set(z, { busy: true });
      const fd = new FormData(); fd.append('file', z);
      try { looked.set(z, await api('/api/readings/look', { method: 'POST', body: fd })); } catch (e) { looked.set(z, { error: e.message }); }
      if ([...file.files].includes(z)) paintDrop();
    };
    const zipLine = z => {
      const got = looked.get(z);
      if (!got || got.busy) return h('span', { class: 'vi-zip' }, `${z.name}: looking inside…`);
      if (got.error) return h('span', { class: 'vi-zip bad' }, got.error);
      const left = got.leftOutCount ? h('details', { class: 'vi-left', onclick: e => e.stopPropagation() }, h('summary', {}, `${count(got.leftOutCount, 'file')} left out`),
        h('div', { class: 'vi-leftlist' }, got.leftOut.map(x => h('div', {}, h('code', {}, x.name), h('span', {}, x.why))), got.leftOutCount > got.leftOut.length ? h('div', {}, `and ${got.leftOutCount - got.leftOut.length} more`) : null)) : null;
      return h('span', { class: 'vi-zip' + (got.files ? '' : ' bad') }, h('strong', {}, z.name), got.files ? ` holds ${count(got.files, 'document')} to read` + (got.folders ? ` in ${count(got.folders, 'folder')}` : '') + '.' : ' holds nothing that can be read for terms.', left);
    };
    const paintDrop = () => {
      const fs = [...file.files], size = fs.reduce((n, f) => n + f.size, 0);
      const zips = fs.filter(isZip);
      zips.forEach(lookInto);
      put(drop, fs.length ? [h('strong', {}, fs.length === 1 ? fs[0].name : `${fs.length} files`), h('span', {}, (fs.length > 1 ? fs.slice(0, 4).map(f => f.name).join(', ') + (fs.length > 4 ? `, and ${fs.length - 4} more` : '') + ' · ' : '') + `${Math.max(1, Math.round(size / 1024)).toLocaleString()} KB`),
        h('button', { class: 'btn link', type: 'button', onclick: e => { e.stopPropagation(); file.value = ''; paintDrop(); } }, 'Remove'),
        zips.length ? h('div', { class: 'vi-zips' }, zips.map(zipLine)) : null]
        : [h('strong', {}, 'Drop files here, or click to choose'), h('span', {}, 'PDF, Word, PowerPoint · Excel, CSV · SKOS (Turtle) · text · a zip of documents. Several at once are read in the background.')]);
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
      const readable = x => /\.(pdf|docx|pptx|html?|txt|md|csv|tsv|xlsx|xlsm|zip)$/i.test(x.name);
      if (fs.length > 1 && !fs.every(readable)) { err.textContent = 'Several files at once can be documents, sheets and zips of them. Read a SKOS file by itself.'; return; }
      const zips = fs.filter(isZip);
      if (zips.length) {
        // an archive: wait for the look inside, and say so when there is nothing in it or too much
        await Promise.all(zips.map(lookInto));
        while (zips.some(z => (looked.get(z) || {}).busy)) await new Promise(r => setTimeout(r, 100));
        const broken = zips.find(z => looked.get(z).error);
        if (broken) { err.textContent = looked.get(broken).error; return; }
        const inZips = zips.reduce((n, z) => n + looked.get(z).files, 0), most = looked.get(zips[0]).most || 200;
        if (!inZips && fs.length === zips.length) { err.textContent = 'Nothing in there can be read for terms.'; return; }
        if (inZips + fs.length - zips.length > most) { err.textContent = `That makes ${(inZips + fs.length - zips.length).toLocaleString()} documents. At most ${most} are read in one go: hand them over in parts.`; return; }
      }
      err.textContent = ''; read.disabled = true;
      try {
        const sheet = !!f && /\.(csv|tsv|xlsx|xlsm)$/i.test(f.name);
        if (fs.length === 1 && sheet) {
          // one sheet: a glossary is shown column by column, to say which holds what; any other sheet is read like a document
          const fd = new FormData(); fd.append('file', f);
          const got = await api('/api/vocab/import/read', { method: 'POST', body: fd });
          if (got.kind === 'reimport' || got.looks === 'glossary') { got.from = f.name; got.file = f; preview(got); return; }      // a workbook of this app come back, or a glossary
        }
        if (f && (/\.(pdf|docx|pptx|html?)$/i.test(f.name) || sheet) || fs.length > 1 || zips.length) {
          // documents are read in the background, one after the other; the chip in the top bar shows how far it is
          if (!allowed()) { read.disabled = false; return; }
          const fd = new FormData();
          for (const x of fs) fd.append('files', x);
          await api(`/api/readings?plain=${how === 'assistant' ? 'false' : 'true'}`, { method: 'POST', body: fd });
          dlg.close();
          const n = fs.length - zips.length + zips.reduce((k, z) => k + looked.get(z).files, 0);
          toast(n === 1 && !zips.length ? `Reading ${f.name} in the background.` : `Reading ${count(n, 'file')} in the background.`);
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
    put(dlg, h('div', { class: 'body' }, h('h2', {}, 'Import terms'), h('div', { class: 'vi-into' }, vocabPicker(() => load().catch(() => {}), 'Terms go to')),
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
      new: ['New', 'Not in the vocabulary yet.'], there: ['Already in the vocabulary', 'Nothing to do.'], left: ['Left out by the assistant', 'It did not take these for terms. Tick one to bring it back.'] };
    const items = st.terms.map(t => ({ t, on: (t.match.kind === 'new' || t.match.kind === 'same') && t.sure !== false && !t.dropped, as: t.match.kind === 'same' ? 'alt' : 'add' }));
    const shown = st.terms.filter(x => !x.dropped);      // what the assistant left out is listed apart and not counted
    const ORIGIN = { document: ['from the document', 'The document says this itself'], assistant: ['drafted', 'Written by the assistant from the sentences below. Check it.'] };
    const whereOf = e => [e.file || '', e.page ? 'p. ' + e.page : '', e.section || ''].filter(Boolean).join(' · ');
    let onlyFile = '';                               // a batch: the list can be narrowed to the terms of one file
    const source = text(st.batch || st.file === 'pasted.txt' ? '' : st.file.replace(/\.[^.]+$/, ''), { placeholder: 'Where these terms come from' });
    const err = h('div', { class: 'err', role: 'alert' }), note = h('span', { class: 'dt-muted' });
    const add = h('button', { class: 'btn primary', type: 'button' }, 'Add');
    const tell = () => { const n = items.filter(i => i.on && i.t.match.kind !== 'there' && (!onlyFile || (i.t.files || []).includes(onlyFile))).length; note.textContent = n ? `${count(n, 'term')} accepted` : 'Tick what you accept.'; add.disabled = !n; add.textContent = n ? `Add ${count(n, 'term')}` : 'Add'; };
    // how strongly the app takes a phrase for a term, and how often it stands in the text
    const uses = t => t.count || (t.evidence || []).length || 0;
    const rank = t => {
      const sc = Number(t.score) || 0, level = sc >= 2.6 ? 3 : sc >= 1.15 ? 2 : sc > 0 ? 1 : 0, n = uses(t);
      if (!level && !n) return null;
      const word = ['', 'low', 'medium', 'high'][level];
      return h('span', { class: 'as-rank', title: (level ? `Relevance ${word} (${sc.toFixed(1)}): how often the phrase stands for itself, how unusual its words are, and where it stands (a definition, bold, a heading). ` : 'Named by the assistant; the app did not rank it. ')
        + `Stands ${n === 1 ? 'once' : n + ' times'} in the text.` },
        level ? h('span', { class: 'as-bars', 'aria-hidden': 'true' }, [1, 2, 3].map(k => h('i', { class: k <= level ? 'on' : '' }))) : null,
        level ? h('span', { class: 'as-score' }, sc.toFixed(1)) : null, h('span', { class: 'as-uses' }, `${n}×`));
    };
    let order = 'rank';               // within each group: by relevance, by how often it stands in the text, or by name
    const sorted = list => (order === 'rank' ? list : [...list].sort(order === 'uses' ? (a, b) => uses(b.t) - uses(a.t) || (b.t.score || 0) - (a.t.score || 0) : (a, b) => a.t.name.localeCompare(b.t.name)));
    const row = i => {
      const t = i.t, kind = t.match.kind;
      const tick = h('input', { type: 'checkbox', 'aria-label': 'Accept ' + t.name }); tick.checked = i.on; tick.disabled = kind === 'there';
      tick.addEventListener('change', () => { i.on = tick.checked; tell(); });
      const name = text(t.name), def = h('textarea', { rows: '2', spellcheck: 'true', placeholder: st.plain ? 'No definition in the document. Write one, or let the assistant read the file.' : 'No definition: the sentences do not say what it is' }, t.definition), also = text(t.also.join(', '), { placeholder: 'other names' });
      const origin = t.definition && ORIGIN[t.origin] ? h('span', { class: 'ftag as-origin ' + t.origin, title: ORIGIN[t.origin][1] }, ORIGIN[t.origin][0]) : null;
      const named = t.added ? h('span', { class: 'ftag as-origin assistant', title: 'The assistant named this term; the app had not found it. It stands in the document. Check it.' }, 'named by the assistant') : null;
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
        h('div', { class: 'as-what' }, h('div', { class: 'as-line' }, name, origin, named, t.unsure && !st.plain ? h('span', { class: 'ftag warn', title: 'The sentences do not say what this means' }, 'unsure') : null, t.match.why ? h('span', { class: 'dt-muted' }, t.match.why) : null, rank(t)),
          kind === 'there' ? h('span', { class: 'dt-muted' }, t.match.definition || 'in the vocabulary, without a definition') : def,
          kind === 'there' ? null : others,
          kind === 'there' ? null : h('div', { class: 'as-line' }, also, how),
          ev || (t.from ? h('span', { class: 'as-from', title: t.from }, 'seen in: ' + t.from) : null)));
    };
    const groups = ['clash', 'same', 'new', 'there'].map(k => [k, items.filter(i => i.t.match.kind === k && !i.t.dropped)]).filter(([, list]) => list.length);
    const leftOut = items.filter(i => i.t.dropped && i.t.match.kind !== 'there');
    const listEl = h('div', { class: 'as-list' });
    review.redraw = () => { put(listEl, ...groups.flatMap(([k, all]) => { const list = all.filter(i => !onlyFile || (i.t.files || []).includes(onlyFile)); return list.length ? [h('div', { class: 'as-group' }, h('strong', {}, `${KIND[k][0]} (${list.length})`), h('span', {}, KIND[k][1])), ...sorted(list).map(row)] : []; }),
      (() => { const list = leftOut.filter(i => !onlyFile || (i.t.files || []).includes(onlyFile)); return list.length ? h('details', { class: 'as-left' }, h('summary', {}, h('strong', {}, `${KIND.left[0]} (${list.length})`), h('span', {}, KIND.left[1])), ...list.map(row)) : null; })()); tell(); };
    add.addEventListener('click', async () => {
      if (!allowed()) return;
      err.textContent = ''; add.disabled = true;
      const chosen = items.filter(i => i.on && i.t.match.kind !== 'there' && (!onlyFile || (i.t.files || []).includes(onlyFile)));
      const taken = new Set(data.terms.map(x => x.label.toLowerCase()));
      const dup = chosen.find(i => i.as === 'add' && taken.has(i.t.name.trim().toLowerCase()));
      if (dup) { err.textContent = `${dup.t.name} is already a term. Give it another name, or untick it.`; add.disabled = false; return; }
      try {
        const item = i => (i.as === 'alt' ? { id: i.t.id, action: 'alt', iri: i.t.match.iri, name: i.t.name, also: i.t.also, files: i.t.files }
          : { id: i.t.id, action: 'add', name: i.t.name, definition: i.t.definition, also: i.t.also, origin: i.t.origin || '', page: i.t.page || null, files: i.t.files, broader: i.t.broader || '' });
        const r = st.batch ? await send('/api/readings/apply', 'POST', { items: chosen.map(item) }) : await send('/api/assistant/terms/apply', 'POST', { source: source.value.trim(), items: chosen.map(item) });
        dlg.close();
        toast(`Added ${count(r.added, 'term')} as drafts` + (r.named ? `, ${count(r.named, 'new name')} on existing terms` : '') + (st.batch && r.left ? `. ${count(r.left, 'term')} still to review.` : '.'));
        if (st.batch) refreshReadings();
        only = ''; await show();
      } catch (e) { err.textContent = e.message; add.disabled = false; }
    });
    const sure = items.filter(i => i.t.sure !== false && !i.t.dropped && i.t.match.kind !== 'there').length, defined = shown.filter(x => x.origin === 'document').length;
    const pick = (label, test) => h('button', { class: 'btn link', type: 'button', onclick: () => { items.forEach(i => { if (i.t.match.kind !== 'there' && !i.t.dropped) i.on = test(i); }); review.redraw(); } }, label);
    const picks2 = st.terms.length ? h('p', { class: 'as-picks' }, 'Tick: ', pick('all', () => true), pick('the likely ones', i => i.t.sure !== false), pick('only those the document defines', i => i.t.origin === 'document'), pick('none', () => false)) : null;
    const files = st.files || [];
    const byFile = st.batch && files.length > 1 ? h('select', { class: 'vc-src', 'aria-label': 'Show the terms of one file' }, h('option', { value: '' }, `All ${files.length} files`), files.map(f => h('option', { value: f }, f))) : null;
    if (byFile) byFile.addEventListener('change', () => { onlyFile = byFile.value; review.redraw(); });
    const several = st.batch && files.length > 1 ? st.terms.filter(x => (x.files || []).length > 1).length : 0;
    const forget = st.batch ? armed('Discard the list', 'Discard all of it?', async () => { await send('/api/readings', 'DELETE'); dlg.close(); toast('Discarded the list.'); refreshReadings(); }) : null;
    put(dlg, h('div', { class: 'body' }, h('h2', {}, st.batch ? 'Terms to review' : st.plain ? 'What the file holds' : 'What the assistant found'),
      h('p', { class: 'chg-note' }, `${count(shown.length, 'term')} in ${st.batch ? count(files.length, 'file') : st.file}` + (st.kind === 'text' ? `: ${defined} defined by the ${files.length > 1 ? 'documents themselves' : 'document itself'}` + (st.plain ? '' : `, ${shown.filter(x => x.origin === 'assistant').length} defined by the assistant` + (shown.some(x => x.added) ? `, ${shown.filter(x => x.added).length} named by it` : ''))
        + (several ? `, ${several} found in more than one file` : '') + (leftOut.length ? `; the assistant left out ${count(leftOut.length, 'phrase')}, listed at the end` : '') + (st.skipped ? `; ${count(st.skipped, 'phrase')} went without the assistant, whose answer could not be read` : '') : '')
        + `. The likely ones are ticked (${sure}).` + (st.scanned || st.pictures ? ` Read as pictures: ${[st.scanned ? count(st.scanned, 'scanned page') : '', st.pictures ? count(st.pictures, 'piece') + ' from pictures' : ''].filter(Boolean).join(', ')}. Check their spelling.` : '')),
      st.partial ? h('p', { class: 'as-partly' }, h('b', {}, 'The model is still working. '), 'These are the terms the documents define and those it has answered so far. More follow; what you add now stays added.') : null,
      (st.partly || []).length ? h('p', { class: 'as-partly' }, h('b', {}, 'Not everything was read. '), st.partly.map(x => `${x.file}: ${x.notes.join('; ')}`).join(' · ') + '.') : null,
      st.terms.length ? h('div', { class: 'as-picksrow' }, picks2, h('span', { class: 'as-sortrow' }, byFile, (() => {
        const sel = h('select', { class: 'vc-src', 'aria-label': 'Order of the list' }, h('option', { value: 'rank' }, 'Sort: most relevant first'), h('option', { value: 'uses' }, 'Sort: most used first'), h('option', { value: 'name' }, 'Sort: by name'));
        sel.addEventListener('change', () => { order = sel.value; review.redraw(); });
        return sel;
      })())) : null,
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
      ['csv', 'CSV', 'The same rows as plain text.'], ['ttl', 'SKOS (Turtle)', 'For other tools: the terms with their trees, each tree named from its top down.']];
    const iris = () => (what === 'all' ? null : what === 'ticked' ? [...picks] : shown.map(x => x.iri));
    // some terms only: their broader terms come along unless this is unticked, so that no tree is cut
    const up = h('input', { type: 'checkbox' }); up.checked = true;
    const upRow = h('label', { class: 'vx-up' }, up, h('span', {}, 'With their broader terms, so that no term stands under one that is missing'));
    const sync = () => { upRow.hidden = what === 'all' || !data.terms.some(x => (x.broader || []).length); };
    const seg = (items, get, set) => { const el = h('div', { class: 'vx-cards', role: 'radiogroup' }); const draw = () => put(el, items.map(([k, title, line]) =>
      h('button', { type: 'button', role: 'radio', class: 'as-card' + (get() === k ? ' on' : ''), 'aria-checked': String(get() === k), onclick: () => { set(k); draw(); } },
        h('span', { class: 'as-radio', 'aria-hidden': 'true' }), h('span', { class: 'as-cardtext' }, h('strong', {}, title), line ? h('span', {}, line) : null)))); draw(); return el; };
    const folder = text('', { placeholder: 'A folder on this computer', spellcheck: 'false' });
    try { folder.value = localStorage.getItem('ontodesk.vocab.folder') || ''; } catch (_) { /* nothing kept */ }
    const body = () => ({ kind, iris: iris(), broader: what !== 'all' && up.checked });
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
      WHAT.length > 1 ? h('div', { class: 'vi-label' }, 'Which terms') : null, WHAT.length > 1 ? seg(WHAT, () => what, k => { what = k; sync(); }) : null, WHAT.length > 1 ? upRow : null,
      h('div', { class: 'vi-label' }, 'As'), seg(KINDS, () => kind, k => { kind = k; }),
      local ? h('div', { class: 'vx-save' }, field('Or save in a folder', folder),
        h('button', { class: 'btn', type: 'button', onclick: async () => { const pth = await R.pickPath({ folder: true, title: 'Folder to save in' }); if (pth) folder.value = pth; } }, 'Browse…'),
        h('button', { class: 'btn', type: 'button', onclick: () => saveTo(false) }, 'Save')) : null,
      err, okay, foot(down)));
    sync();
    if (!dlg.open) dlg.showModal();
  }
  R.vocabExport = async () => { await show(); if (data && data.terms.length) openExport(data.terms); };      // the same export from the Taxonomy page: one file holds both

  // ---------- from the vocabulary to an ontology ----------
  // Terms become classes (or properties, or single things) in an ontology file; a term's broader term becomes the
  // class above it where the person confirms that it is "a kind of". Nothing is written before Add.
  async function openOntology() {
    dlg.dataset.view = 'ontology';
    let plan;
    try { plan = await send('/api/vocab/ontology/plan', 'POST', {}); } catch (e) { toast(e.message, true); return; }
    if (!plan.terms.length) { toast('There are no terms yet.', true); return; }
    const KIND = [['class', 'Class', 'a kind of thing'], ['data', 'Property with a value', 'a date, a number, a name'], ['object', 'Property to another thing', 'links two things'], ['individual', 'One single thing', 'not a kind']];
    const approved = plan.terms.filter(t => t.status === 'approved').length, ticked = plan.terms.filter(t => picks.has(t.iri)).length;
    let scope = ticked ? 'ticked' : approved ? 'approved' : 'all';
    let asTree = plan.terms.some(t => t.broader);      // the terms as they stand in the taxonomy, or by name
    let only = '';                                    // one point to check, picked from the summary: only those terms are shown
    const inScope = t => scope === 'all' || (scope === 'ticked' ? picks.has(t.iri) : t.status === 'approved');
    const rows = plan.terms.map(t => ({ t, on: !t.there, kind: t.kind, kindOf: true, of: '', to: '', type: t.valueType || 'text' }));      // kindOf: its broader term is taken as "is a kind of"
    const by = new Map(rows.map(r => [r.t.iri, r]));
    const WHAT = [['approved', `Approved (${approved})`], ['ticked', `Ticked (${ticked})`], ['all', `All (${plan.terms.length})`]]
      .filter(([k]) => k === 'all' || (k === 'approved' && approved) || (k === 'ticked' && ticked));
    const tabs = (items, get, set, label) => { const el = h('div', { class: 'vt-tabs vo-view', role: 'group', 'aria-label': label }); const draw = () => put(el, items.map(([k, l]) =>
      h('button', { type: 'button', class: 'vt-tab' + (get() === k ? ' on' : ''), 'aria-pressed': String(get() === k), onclick: () => { set(k); draw(); } }, l))); draw(); return el; };
    const writable = plan.files.filter(f => f.writable);
    let where = 'new', fileId = writable.length ? writable[0].id : '';
    const name = text(plan.newName, { spellcheck: 'false' }), ns = text(plan.namespace, { spellcheck: 'false' });
    const fileSel = h('select', { 'aria-label': 'The ontology file to add to' }, plan.files.map(f => { const o = h('option', { value: f.id }, f.name + (f.writable ? '' : ' (cannot be changed)')); o.disabled = !f.writable; return o; }));
    fileSel.value = fileId; fileSel.addEventListener('change', () => { fileId = fileSel.value; });
    const err = h('div', { class: 'err', role: 'alert' }), note = h('span', { class: 'dt-muted' }), listEl = h('div', { class: 'vo-list' }), whereEl = h('div', { class: 'vo-where' });
    const sumEl = h('div', { class: 'vo-sum' }), prevEl = h('div', { class: 'vo-prev' });
    const add = h('button', { class: 'btn primary', type: 'button' }, 'Add');
    const chosen = () => rows.filter(r => inScope(r.t) && r.on && !r.t.there);
    const isClass = r => r && ((r.t.there && r.t.there.kind === 'class') || (inScope(r.t) && r.on && !r.t.there && r.kind === 'class'));      // a class after this step: written now, or there already
    // a subclass link is written when the term and its broader term both become classes (now, or the broader one is one already) and the person left it ticked
    const upClass = r => r.t.broader && r.kind === 'class' && isClass(by.get(r.t.broader.iri));
    const classes = () => rows.filter(isClass).sort((a, b) => a.t.label.localeCompare(b.t.label));
    const PROBLEMS = [['same', 'name already a class elsewhere', r => !!r.t.sameName], ['nodef', 'without a definition', r => !r.t.definition.trim()], ['draft', 'not approved', r => r.t.status !== 'approved']];

    // ---- what will be written, drawn before it is written
    const preview = () => {
      const mine = chosen(), cls = mine.filter(r => r.kind === 'class');
      const parentOf = r => (upClass(r) && r.kindOf ? by.get(r.t.broader.iri) : null);
      const kids = new Map();
      for (const r of cls) { const p = parentOf(r); if (p) { if (!kids.has(p)) kids.set(p, []); kids.get(p).push(r); } }
      const tops = [...new Set([...cls.filter(r => !parentOf(r)), ...[...kids.keys()].filter(p => p.t.there)])].sort((a, b) => a.t.label.localeCompare(b.t.label));
      const node = (r, depth) => [h('div', { class: 'vo-node' + (r.t.there ? ' there' : ''), style: `--d:${depth}` }, depth ? h('span', { class: 'vo-elbow', 'aria-hidden': 'true' }, '└') : null, h('span', {}, r.t.label),
        r.t.there ? h('i', {}, 'already there') : !parentOf(r) && r.t.broader ? h('i', { title: `It stands under ${r.t.broader.label} in the tree, but is not written as its subclass.` }, `not under ${r.t.broader.label}`) : null),
      ...(kids.get(r) || []).sort((a, b) => a.t.label.localeCompare(b.t.label)).flatMap(c => node(c, depth + 1))];
      const lab = iri => (by.get(iri) ? by.get(iri).t.label : '');
      const props = mine.filter(r => r.kind === 'data' || r.kind === 'object'), ones = mine.filter(r => r.kind === 'individual');
      put(prevEl, h('div', { class: 'vo-ptitle' }, 'What will be written'),
        h('div', { class: 'vo-psec' }, h('strong', {}, `Classes (${cls.length})`), cls.length ? h('div', { class: 'vo-tree' }, tops.flatMap(r => node(r, 0))) : h('p', { class: 'dt-muted' }, 'None.')),
        props.length ? h('div', { class: 'vo-psec' }, h('strong', {}, `Properties (${props.length})`), ...props.map(r => h('div', { class: 'vo-prop' }, h('span', {}, r.t.label),
          h('i', {}, (isClass(by.get(r.of)) ? `of ${lab(r.of)}` : 'of any thing') + (r.kind === 'data' ? ` → ${r.type}` : isClass(by.get(r.to)) ? ` → ${lab(r.to)}` : ' → any thing'))))) : null,
        ones.length ? h('div', { class: 'vo-psec' }, h('strong', {}, `Single things (${ones.length})`), ...ones.map(r => h('div', { class: 'vo-prop' }, h('span', {}, r.t.label), isClass(by.get(r.of)) ? h('i', {}, `a ${lab(r.of)}`) : null))) : null);
    };
    const tell = () => {
      const mine = chosen(), links = mine.filter(r => upClass(r) && r.kindOf).length;
      const n = k => mine.filter(r => r.kind === k).length;
      const parts = [[n('class'), 'class', 'classes'], [n('data') + n('object'), 'property', 'properties'], [n('individual'), 'single thing', 'single things']].filter(([c]) => c).map(([c, one, many]) => count(c, one, many));
      note.textContent = mine.length ? parts.join(', ') + (links ? ` · ${count(links, 'subclass link')}` : '') : 'Nothing to add.';
      add.disabled = !mine.length; add.textContent = mine.length ? `Add ${count(mine.length, 'term')}` : 'Add';
      const inList = rows.filter(r => inScope(r.t) && !r.t.there);
      put(sumEl, h('span', { class: 'vo-sumline' }, mine.length ? parts.join(' · ') + (links ? ` · ${count(links, 'subclass link')}` : '') : 'Nothing ticked'),
        ...PROBLEMS.map(([k, label, test]) => { const c = inList.filter(r => r.on && test(r)).length; return c || only === k ? h('button', { type: 'button', class: 'vc-chip flag' + (only === k ? ' on' : ''), 'aria-pressed': String(only === k),
          title: only === k ? 'Show all terms again' : 'Show only these', onclick: () => { only = only === k ? '' : k; drawList(); } }, `${c} ${label}`) : null; }));
      preview();
    };
    const pickClass = (r, key, label, none) => {      // the class a property belongs to, leads to, or a single thing is one of
      const sel = h('select', { 'aria-label': `${label} for ${r.t.label}` }, h('option', { value: '' }, none), classes().filter(c => c !== r).map(c => h('option', { value: c.t.iri }, c.t.label)));
      sel.value = isClass(by.get(r[key])) ? r[key] : ''; r[key] = sel.value;
      sel.addEventListener('change', () => { r[key] = sel.value; tell(); });
      return h('label', { class: 'vo-pick' }, h('span', {}, label), sel);
    };
    const rowOf = (r, depth) => {
      if (r.t.there) return h('div', { class: 'vo-row there', style: `--d:${depth}` }, h('span', { class: 'vo-tick' }), h('div', { class: 'vo-what' }, h('strong', {}, r.t.label), h('span', {}, `Already in ${r.t.there.file}`)), h('span', {}));
      const tick = h('input', { type: 'checkbox', 'aria-label': 'Add ' + r.t.label }); tick.checked = r.on;
      tick.addEventListener('change', () => { r.on = tick.checked; drawList(); });
      const kind = h('select', { 'aria-label': 'What ' + r.t.label + ' becomes' }, KIND.map(([k, l, hint]) => h('option', { value: k, title: hint }, l)));
      kind.value = r.kind; kind.disabled = !r.on;
      kind.addEventListener('change', () => { r.kind = kind.value; drawList(); });
      let under = null, more = null;
      if (r.on && r.t.broader) {
        if (upClass(r)) {
          const k = h('input', { type: 'checkbox' }); k.checked = r.kindOf; k.addEventListener('change', () => { r.kindOf = k.checked; tell(); });
          under = h('label', { class: 'vo-under', title: 'Tick it when every ' + r.t.label + ' is a ' + r.t.broader.label + '. Untick it when the term only belongs to it, as a part does to a whole.' }, k,
            h('span', {}, 'is a kind of ', h('b', {}, r.t.broader.label), ' → subclass'));
        } else under = h('span', { class: 'vo-under none' }, r.kind !== 'class' ? `Stands under ${r.t.broader.label} in the tree; only a class gets a class above it.` : `Stands under ${r.t.broader.label}, which is not added as a class.`);
      }
      if (r.on && r.kind === 'object') more = h('div', { class: 'vo-picks' }, pickClass(r, 'of', 'From', 'any thing'), pickClass(r, 'to', 'To', 'any thing'));
      if (r.on && r.kind === 'data') {
        const ty = h('select', { 'aria-label': 'The kind of value of ' + r.t.label }, plan.types.map(x => h('option', { value: x }, x)));
        ty.value = r.type; ty.addEventListener('change', () => { r.type = ty.value; tell(); });
        more = h('div', { class: 'vo-picks' }, pickClass(r, 'of', 'Of', 'any thing'), h('label', { class: 'vo-pick' }, h('span', {}, 'Value'), ty));
      }
      if (r.on && r.kind === 'individual') more = h('div', { class: 'vo-picks' }, pickClass(r, 'of', 'One of', 'no class'));
      return h('div', { class: 'vo-row' + (r.on ? '' : ' off'), style: `--d:${depth}` }, tick,
        h('div', { class: 'vo-what' }, h('strong', {}, r.t.label), h('span', { class: r.t.definition ? '' : 'none' }, r.t.definition || 'No definition'),
          r.t.sameName ? h('span', { class: 'vo-same' }, `${r.t.sameName.file} already has a ${r.t.sameName.kind === 'class' ? 'class' : 'term'} of this name. This one is added beside it.`) : null, under, more), kind);
    };
    function drawList() {
      let mine = rows.filter(r => inScope(r.t));
      const test = only && PROBLEMS.find(([k]) => k === only)[2];
      if (test) mine = mine.filter(r => !r.t.there && r.on && test(r));
      let out;
      if (asTree && !test) {      // each term under its broader term, as on the Taxonomy page
        const inside = new Set(mine), kids = new Map();
        for (const r of mine) { const p = r.t.broader && by.get(r.t.broader.iri); if (p && inside.has(p)) { if (!kids.has(p)) kids.set(p, []); kids.get(p).push(r); } }
        const walk = (r, d) => [rowOf(r, d), ...(kids.get(r) || []).flatMap(c => walk(c, d + 1))];
        out = mine.filter(r => !(r.t.broader && inside.has(by.get(r.t.broader.iri)))).flatMap(r => walk(r, 0));
      } else out = mine.map(r => rowOf(r, 0));
      put(listEl, out.length ? out : h('p', { class: 'dt-empty' }, test ? 'None of the ticked terms.' : 'No terms in this choice.'));
      tell();
    }
    const view = h('div', { class: 'vt-tabs vo-view', role: 'group', 'aria-label': 'Order of the terms' });
    const drawView = () => put(view, ...[[true, 'As the tree'], [false, 'By name']].map(([v, l]) => h('button', { type: 'button', class: 'vt-tab' + (asTree === v ? ' on' : ''), 'aria-pressed': String(asTree === v), onclick: () => { asTree = v; only = ''; drawView(); drawList(); } }, l)));
    // one line: where it goes, and the fields for it beside the choice
    const drawWhere = () => put(whereEl, h('span', { class: 'vi-label' }, 'Write to'),
      tabs([['new', 'A new file'], ...(plan.files.length ? [['file', 'A file of the workspace']] : [])], () => where, k => { where = k; drawWhere(); }, 'Where to write'),
      ...(where === 'new' ? [h('label', { class: 'vo-inline' }, h('span', {}, 'Name'), name), h('label', { class: 'vo-inline wide', title: 'A full web address. It is fixed once the file is written.' }, h('span', {}, 'Address for its terms'), ns)]
        : [h('label', { class: 'vo-inline wide' }, h('span', {}, 'File'), fileSel), h('span', { class: 'dt-muted' }, (plan.files.find(f => f.id === fileSel.value) || {}).why || 'Its own address is used for the new terms.')]));
    add.addEventListener('click', async () => {
      if (!allowed()) return;
      err.textContent = ''; add.disabled = true;
      const mine = chosen();
      const cls = iri => (isClass(by.get(iri)) ? iri : undefined);
      try {
        const r = await send('/api/vocab/ontology', 'POST', { items: mine.map(x => ({ iri: x.t.iri, kind: x.kind, of: x.kind === 'class' ? undefined : cls(x.of), to: x.kind === 'object' ? cls(x.to) : undefined, valueType: x.kind === 'data' ? x.type : undefined })),
          pairs: mine.filter(x => upClass(x) && x.kindOf).map(x => ({ child: x.t.iri, parent: x.t.broader.iri })),
          target: where === 'new' ? { new: name.value.trim(), namespace: ns.value.trim() } : { file: fileSel.value } });
        if (typeof refreshFiles === 'function') await refreshFiles();
        const renamed = r.added.filter(a => a.renamed);
        dlg.classList.remove('vo-wide');
        put(dlg, h('div', { class: 'body' }, h('h2', {}, `Added to ${r.file}`),
          h('p', { class: 'chg-note' }, `${count(r.added.length, 'term')} added` + (r.new ? ' to a new file' : '') + '. Each keeps a link back to its term in the vocabulary.'),
          renamed.length || r.skipped.length ? h('div', { class: 'vx-list' }, ...renamed.map(a => h('p', { class: 'vx-prob' }, h('b', {}, a.label + ': '), `its plain address was taken, so it got ${a.iri.split(/[#/]/).pop()}.`)),
            ...r.skipped.map(x => h('p', { class: 'vx-prob' }, h('b', {}, x.label + ': '), `left out, ${x.why}.`))) : null,
          h('div', { class: 'foot' }, h('button', { class: 'btn', type: 'button', onclick: () => dlg.close() }, 'Close'),
            r.id ? h('button', { class: 'btn primary', type: 'button', onclick: async () => { dlg.close(); R.stage('onto'); try { await viewFiles([r.id]); } catch (e) { toast(e.message, true); } } }, 'Open it in Ontology') : null)));
      } catch (e) { err.textContent = e.message; add.disabled = false; }
    });
    dlg.classList.add('vo-wide');
    dlg.addEventListener('close', () => dlg.classList.remove('vo-wide'), { once: true });
    put(dlg, h('div', { class: 'body' }, h('h2', {}, 'Add terms to an ontology'),
      h('p', { class: 'chg-note' }, 'Each term becomes a class, a property or one single thing, with a link back to the term. The right side shows what will be written; nothing is written before you press Add. Only “stands under” comes from the vocabulary: other relationships are the properties you set here, or are added later in Ontology.'),
      h('div', { class: 'vo-cols' },
        h('div', { class: 'vo-left' },
          h('div', { class: 'vo-lhead' }, h('span', { class: 'vi-label' }, 'Terms'), WHAT.length > 1 ? tabs(WHAT, () => scope, k => { scope = k; only = ''; drawList(); }, 'Which terms') : null, h('span', { class: 'vc-sp' }), view),
          sumEl, listEl),
        prevEl),
      whereEl, err,
      h('div', { class: 'foot' }, h('span', { class: 'left' }, note), h('button', { class: 'btn', type: 'button', onclick: () => dlg.close() }, 'Close'), add)));
    drawView(); drawList(); drawWhere();
    if (!dlg.open) dlg.showModal();
  }
  R.vocabToOntology = async () => { await show(); openOntology(); };
  // ---------- start again: every term and with it the trees ----------
  function openClear() {
    const n = data ? data.terms.length : 0, waits = reading && reading.toReview ? reading.toReview : 0;
    dlg.dataset.view = 'clear';
    const also = h('input', { type: 'checkbox' }); also.checked = false;
    const go = armed(`Clear ${count(n, 'term')}`, 'Really clear all of them?', async () => {
      const r = await send('/api/vocab/clear', 'POST', { waiting: also.checked });
      dlg.close(); sel = null; picks.clear();
      toast(`Cleared ${count(r.removed, 'term')}.` + (r.kept ? ` A copy is in ${r.kept}.` : ''));
      await show(); await refreshReadings();
      if (R.taxonomyStage && R.stageNow && R.stageNow() === 'tax') R.taxonomyStage();
      if (R.refreshShell) R.refreshShell();
    });
    put(dlg, h('div', { class: 'body' }, h('h2', {}, 'Clear the vocabulary'),
      h('p', {}, n ? `This takes all ${count(n, 'term')} out, and with them the taxonomy: the trees are made of these terms.` : 'There are no terms to clear.'),
      n ? h('p', { class: 'dt-muted' }, 'A copy of the vocabulary as it is now is put in the workspace’s trash folder. Classes already made from terms stay in their ontology files.') : null,
      waits ? h('label', { class: 'vc-also' }, also, h('span', {}, `Also discard the ${count(waits, 'term')} waiting to be reviewed, and the files they came from`)) : null,
      h('div', { class: 'foot' }, h('button', { class: 'btn', type: 'button', onclick: () => dlg.close() }, 'Cancel'), n || waits ? go : null)));
    if (!dlg.open) dlg.showModal();
  }
  R.vocabClear = async () => { await show(); openClear(); };
  function reimport(got) {
    // what a workbook that came back would change: shown row by row, ticked by default, nothing applied until Apply
    dlg.dataset.view = 'reimport';
    const FIELD = { label: 'Name', definition: 'Definition', alt: 'Also called', source: 'Source', status: 'Status', broader: 'Broader term' };
    const rows = [...got.changed.map(c => ({ kind: 'changed', c, on: true })), ...got.new.map(c => ({ kind: 'new', c, on: true }))];
    const err = h('div', { class: 'err', role: 'alert' }), note = h('span', { class: 'dt-muted' });
    const go = h('button', { class: 'btn primary', type: 'button' }, 'Apply');
    const tell = () => { const n = rows.filter(r => r.on).length; note.textContent = n ? `${count(n, 'change')} ticked` : 'Tick what to apply.'; go.disabled = !n; go.textContent = n ? `Apply ${count(n, 'change')}` : 'Apply'; };
    const line = r => {
      const tick = h('input', { type: 'checkbox', 'aria-label': 'Apply the change to ' + r.c.label }); tick.checked = r.on;
      tick.addEventListener('change', () => { r.on = tick.checked; tell(); });
      return h('label', { class: 'vx-row' }, tick, h('div', { class: 'vx-what' }, h('strong', {}, r.kind === 'new' ? r.c.label : r.c.name),
        r.kind === 'new' ? h('span', {}, [r.c.definition || 'no definition', r.c.status !== 'draft' ? `as ${r.c.status}` : '', r.c.broader ? `under ${r.c.broader}` : ''].filter(Boolean).join(' · '))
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
      run ? (s.step === 'asking' ? `Asking the model · ${s.percent}%` : `Reading ${Math.min(done + 1, s.files.length)} of ${s.files.length} · ${s.percent}%`) + (s.partial && s.toReview ? ` · ${s.toReview} ready` : '')
        : s.toReview ? `${count(s.toReview, 'term')} to review`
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
    review({ batch: true, file: '', kind: 'text', plain: got.plain, terms: got.terms, status: 'done', partial: !!got.partial, left_out: got.leftOut, skipped: got.skipped, scanned: got.scanned, pictures: got.pictures, files: got.files, error: got.error, partly: got.partly || [] });
  }
  // while the model is asked: how far it is, how long the question still out has waited, and a plain word when that is long
  function askingNote(s) {
    const waited = s.waitingSince ? Math.max(0, Math.round((Date.now() - new Date(s.waitingSince).getTime()) / 1000)) : 0;
    const time = waited >= 90 ? `${Math.round(waited / 60)} min` : `${waited} s`;
    const line = `Asking the model: ${s.answered || 0} of ${s.asked} phrases answered` + (s.questions ? ` · ${s.questionsDone || 0} of ${count(s.questions, 'question')} back` : '')
      + (s.waitingSince ? ` · waiting ${time} for the next answer` : '') + '.';
    const slow = waited >= 120 || s.busy;
    return h('div', { class: 'rd-ask' + (slow ? ' slow' : '') }, h('p', { class: 'dt-muted' }, line),
      slow ? h('p', { class: 'rd-slow' }, (s.trouble ? s.trouble + ' ' : waited >= 120 ? `The model has not answered for ${time}. It may be slow or overloaded. ` : '')
        + 'You can go on waiting, or press Stop: the files are read and nothing is lost.'
        + (s.partial && s.toReview ? ' What is answered so far can be reviewed now.' : '')) : null);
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
      s.running && s.asked ? askingNote(s) : null,
      s.error && !s.running ? h('p', { class: 'err' }, s.error) : null,
      h('div', { class: 'rd-list' }, rows),
      (s.leftOutFiles || []).length ? h('details', { class: 'vi-left rd-left' }, h('summary', {}, `${count(s.leftOutFiles.length, 'file')} left out`),
        h('div', { class: 'vi-leftlist' }, s.leftOutFiles.map(x => h('div', {}, h('code', {}, x.name), h('span', {}, x.why))))) : null,
      h('div', { class: 'foot' }, h('span', { class: 'left' }, s.running ? act('Stop', '/api/readings/stop', 'POST') : waiting ? act('Read the rest', '/api/readings/resume', 'POST') : null,
        !s.running ? armed('Discard', 'Discard files and list?', async () => { await send('/api/readings', 'DELETE'); dlg.close(); await refreshReadings(); }) : null),
        h('button', { class: 'btn', type: 'button', onclick: openImport }, 'Add files…'),
        h('button', { class: 'btn', type: 'button', onclick: () => dlg.close() }, 'Close'),
        s.toReview ? h('button', { class: 'btn primary', type: 'button', onclick: reviewBatch, title: s.running && s.partial ? 'What the documents define and what the model has answered so far. The rest follows.' : null },
          s.running && s.partial ? `Review ${count(s.toReview, 'term')} so far` : `Review ${count(s.toReview, 'term')}`) : null)));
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
