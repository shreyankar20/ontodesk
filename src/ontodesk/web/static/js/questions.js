/* The Competency questions stage: questions put to the ontology files of the workspace. Each question is a row of its
   own; the model says part by part whether the ontology can answer it, and what is missing. Also here, for this page
   and for Draft: a sample sheet to fill in, and the questions with their result as a file. */
(function () {
'use strict';

function startQuestions() {
  const R = window.OntoDesk;
  const put = (el, ...kids) => el.replaceChildren(...kids.flat().filter(k => k != null && k !== false));
  const send = (path, method, body) => api(path, { method, headers: { 'Content-Type': 'application/json' }, body: body == null ? undefined : JSON.stringify(body) });
  const allowed = () => !R.guardEdit || R.guardEdit();
  const count = (n, one, many) => `${Number(n).toLocaleString()} ${n === 1 ? one : many || one + 's'}`;
  const page = $('#askPage');
  const dlg = h('dialog', { class: 'ontodesk' });
  document.body.append(dlg);
  let st = null, rows = [], picked = new Set(), checking = false, error = '', only = false, touched = false;
  const openQ = new Set();       // questions whose parts are shown

  const clean = () => rows.map(x => x.trim()).filter(x => x.length >= 8);
  const ago = iso => { const m = Math.round((Date.now() - new Date(iso).getTime()) / 60000); return m < 1 ? 'just now' : m < 60 ? `${m} min ago` : m < 1440 ? `${Math.round(m / 60)} h ago` : new Date(iso).toLocaleDateString(); };
  R.askState = () => st;

  // ---------- a file to save: the sample sheet, or the questions with their result ----------
  function openFile(what, coverage) {
    let kind = 'xlsx';
    const err = h('div', { class: 'err', role: 'alert' }), okay = h('p', { class: 'dt-ok' });
    const folder = h('input', { type: 'text', placeholder: 'A folder on this computer', spellcheck: 'false' });
    try { folder.value = localStorage.getItem('ontodesk.questions.folder') || ''; } catch (_) { /* nothing kept */ }
    const body = () => ({ kind: what === 'sample' ? 'xlsx' : kind, what, ...(coverage ? { coverage } : {}) });
    const down = h('button', { class: 'btn primary', type: 'button' }, 'Download');
    down.addEventListener('click', async () => {
      err.textContent = ''; okay.textContent = ''; down.disabled = true;
      try {
        const res = await fetch('/api/questions/export', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-OntoDesk': '1' }, body: JSON.stringify(body()) });
        if (!res.ok) { let m = res.statusText; try { m = (await res.json()).detail || m; } catch (_) { /* not JSON */ } throw new Error(m); }
        const name = (/filename="([^"]+)"/.exec(res.headers.get('content-disposition') || '') || [])[1] || 'competency-questions.' + body().kind;
        const url = URL.createObjectURL(await res.blob());
        const a = h('a', { href: url, download: name }); document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 2000);
        okay.textContent = `Downloaded ${name}.`;
      } catch (e) { err.textContent = e.message; }
      down.disabled = false;
    });
    const saveTo = async replace => {
      err.textContent = ''; okay.textContent = '';
      try {
        const r = await send('/api/questions/export/save', 'POST', { ...body(), folder: folder.value.trim(), replace: !!replace });
        try { localStorage.setItem('ontodesk.questions.folder', folder.value.trim()); } catch (_) { /* not kept */ }
        put(okay, 'Saved ', h('code', {}, r.path), '.');
      } catch (e) {
        if (e.code === 'exists') put(err, e.message + ' ', h('button', { class: 'btn link', type: 'button', onclick: () => saveTo(true) }, 'Replace it'));
        else err.textContent = e.message;
      }
    };
    const local = typeof LOCAL_FILES !== 'undefined' && LOCAL_FILES;
    const kinds = h('div', { class: 'cq-kinds', role: 'radiogroup' });
    const drawKinds = () => put(kinds, [['xlsx', 'Excel'], ['csv', 'CSV']].map(([k, l]) => h('button', { type: 'button', role: 'radio', class: 'btn' + (kind === k ? ' on' : ''), 'aria-checked': String(kind === k), onclick: () => { kind = k; drawKinds(); } }, l)));
    drawKinds();
    put(dlg, h('div', { class: 'body' }, h('h2', {}, what === 'sample' ? 'Sample Excel for questions' : 'Export the questions'),
      what === 'sample' ? [
        h('p', {}, 'Fill in this sheet and bring it back with ', h('b', {}, 'Import from Excel'), '.'),
        h('table', { class: 'cq-sample' }, h('thead', {}, h('tr', {}, h('th', {}, ''), h('th', {}, 'A'))),
          h('tbody', {}, h('tr', {}, h('td', {}, '1'), h('td', {}, h('b', {}, 'Question'))), h('tr', {}, h('td', {}, '2'), h('td', {}, 'Which cause leads to a spine break?')), h('tr', {}, h('td', {}, '3'), h('td', {}, 'Which check measures the strength of a binding?')))),
        h('p', { class: 'dt-muted' }, 'One question per row in column A, under the heading "Question". Other columns are ignored. CSV with the same column works too.')]
        : [h('p', {}, 'Each question with where it stands, how it is answered and what is missing; under it, one row per part.'), kinds],
      local ? h('div', { class: 'vx-save' }, h('label', { class: 'cq-folder' }, h('span', {}, 'Or save in a folder'), folder),
        h('button', { class: 'btn', type: 'button', onclick: async () => { const pth = await R.pickPath({ folder: true, title: 'Folder to save in' }); if (pth) folder.value = pth; } }, 'Browse…'),
        h('button', { class: 'btn', type: 'button', onclick: () => saveTo(false) }, 'Save')) : null,
      err, okay,
      h('div', { class: 'foot' }, h('button', { class: 'btn', type: 'button', onclick: () => dlg.close() }, 'Close'), down)));
    if (!dlg.open) dlg.showModal();
  }
  R.questionsFile = openFile;

  async function show() {
    try { st = await api('/api/questions'); } catch (e) { put(page, h('div', { class: 'vocab' }, h('p', { class: 'err' }, e.message))); return; }
    if (!touched) {
      rows = [...st.questions];
      const open = (R.state && R.state() && R.state().files ? R.state().files.map(f => f.name) : []).filter(n => st.available.includes(n));
      picked = new Set(st.files.length ? st.files : open.length ? open : st.available.length === 1 ? st.available : []);
    }
    paint();
  }
  R.askStage = show;

  async function keep() {
    if (!allowed()) return false;
    try { st = await send('/api/questions', 'PUT', { questions: clean(), files: [...picked] }); if (R.refreshShell) R.refreshShell(); return true; } catch (e) { error = e.message; return false; }
  }

  function paint(focusNew) {
    const A = R.assistant, on = !!(A && A.ready && A.ready());
    const res = st.result, cov = res ? res.coverage : [], byQ = new Map(cov.map(c => [c.question, c]));
    const sheet = h('input', { type: 'file', hidden: '', accept: '.xlsx,.xlsm,.csv,.tsv,.txt,.md' });
    sheet.addEventListener('change', async () => {
      if (!sheet.files.length) return;
      const name = sheet.files[0].name, fd = new FormData(); fd.append('file', sheet.files[0]);
      try {
        const got = await api('/api/draft/questions', { method: 'POST', body: fd });
        if (!got.questions.length) { toast('No questions found in that file. Column A needs the heading "Question" and one question per row.', true); return; }
        const fresh = got.questions.filter(q => !rows.includes(q));
        rows = [...rows, ...fresh]; touched = true; await keep();
        toast(`Took ${count(fresh.length, 'new question')} from ${name}.`); paint();
      } catch (e) { toast(e.message, true); }
    });
    const btn = (label, run, cls) => h('button', { class: 'btn' + (cls ? ' ' + cls : ''), type: 'button', onclick: run }, label);
    const mark = x => h('i', { 'aria-hidden': 'true' }, x.covered === true ? '✓' : x.covered === false ? '!' : '?');
    const cls = x => (x.covered === true ? 'ok' : x.covered === false ? 'no' : 'un');
    const said = x => (x.covered === true ? x.how : x.covered === false ? (x.missing || 'not covered') : 'the model gave no answer');
    const grow = t => { t.style.height = 'auto'; t.style.height = t.scrollHeight + 2 + 'px'; };

    const fileChip = name => {
      const t = h('input', { type: 'checkbox' }); t.checked = picked.has(name);
      t.addEventListener('change', () => { if (t.checked) picked.add(name); else picked.delete(name); touched = true; keep().then(() => paint()); });
      return h('label', { class: 'cq-chip' + (picked.has(name) ? ' on' : '') }, t, h('span', {}, name));
    };
    const go = h('button', { class: 'btn primary', type: 'button' }, checking ? 'Checking…' : res ? 'Check again' : 'Check the questions');
    go.disabled = checking || !on;
    go.addEventListener('click', async () => {
      if (!allowed()) return;
      if (!clean().length) { error = 'Add at least one question.'; paint(); return; }
      if (!picked.size) { error = 'Tick at least one ontology file.'; paint(); return; }
      error = ''; checking = true; paint();
      try { if (await keep()) { st = await send('/api/questions/check', 'POST', { files: [...picked] }); touched = false; rows = [...st.questions]; } } catch (e) { error = e.message; }
      checking = false;
      if (!R.stageNow || R.stageNow() === 'ask') paint();
      if (R.refreshShell) R.refreshShell();
    });

    // one cell per question: its number, the text (changed in place), where it stands, and under it its parts
    const cell = (q, i) => {
      const c = byQ.get(q.trim());
      const ps = c ? c.parts || [] : [], done = ps.filter(p => p.covered === true).length;
      const box = h('textarea', { rows: '1', spellcheck: 'true', 'aria-label': `Question ${i + 1}` }); box.value = q;
      box.addEventListener('input', () => { rows[i] = box.value; touched = true; grow(box); });
      box.addEventListener('change', () => { keep().then(() => paint()); });
      box.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); box.blur(); } });
      setTimeout(() => grow(box), 0);
      const pill = !c ? h('span', { class: 'cq-pill un' }, res ? 'not checked' : '')
        : c.covered === true ? h('span', { class: 'cq-pill ok' }, 'answered')
          : h('span', { class: 'cq-pill no' }, ps.length ? `${done} of ${ps.length} parts` : c.covered === false ? 'open' : 'no answer');
      const isOpen = openQ.has(q.trim());
      const flip = () => { if (isOpen) openQ.delete(q.trim()); else openQ.add(q.trim()); paint(); };
      return h('div', { class: 'cq-cell ' + (c ? cls(c) : 'un') },
        h('span', { class: 'cq-no' }, String(i + 1)),
        h('div', { class: 'cq-main' }, box,
          !c ? null : c.covered === true ? h('p', { class: 'cq-said' }, h('b', {}, 'Answered by: '), c.how || 'the classes and relations of the ontology')
            : c.covered === false ? [c.how ? h('p', { class: 'cq-said' }, h('b', {}, 'Answered so far by: '), c.how) : null, h('p', { class: 'cq-said no' }, h('b', {}, 'Missing: '), c.missing || 'not covered')]
              : h('p', { class: 'cq-said' }, 'The model gave no answer for this one.'),
          ps.length && isOpen ? h('div', { class: 'dr-parts cq-parts' }, ps.map(p => h('span', { class: 'dr-part ' + cls(p) }, mark(p), h('span', {}, p.text, h('small', {}, said(p)))))) : null),
        pill,
        h('span', { class: 'cq-tools' },
          ps.length ? h('button', { class: 'dr-qmore', type: 'button', 'aria-expanded': String(isOpen), title: isOpen ? 'Hide the parts' : 'Show the parts', onclick: flip }, isOpen ? '▾' : '▸') : null,
          h('button', { class: 'cq-x', type: 'button', title: 'Remove this question', 'aria-label': `Remove question ${i + 1}`, onclick: () => { rows.splice(i, 1); touched = true; keep().then(() => paint()); } }, '×')));
    };
    const fresh = h('textarea', { rows: '1', spellcheck: 'true', placeholder: 'Type a question and press Enter', 'aria-label': 'A new question' });
    const add = () => { const v = fresh.value.trim(); if (v.length < 8) { if (v) toast('A question needs a few more words.', true); return; } rows.push(v); touched = true; keep().then(() => paint(true)); };
    fresh.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); add(); } });
    fresh.addEventListener('input', () => grow(fresh));

    const yes = cov.filter(c => c.covered === true).length;
    const allParts = cov.flatMap(c => (c.parts && c.parts.length ? c.parts : [c])), partsYes = allParts.filter(p => p.covered === true).length;
    const changedFiles = res && (res.files.length !== picked.size || res.files.some(f => !picked.has(f)));
    const stale = res && (res.stale || changedFiles || res.questions.join('\n') !== clean().join('\n'));
    const onlyTick = h('input', { type: 'checkbox' }); onlyTick.checked = only; onlyTick.addEventListener('change', () => { only = onlyTick.checked; paint(); });
    const shown = rows.map((q, i) => [q, i]).filter(([q]) => !only || !(byQ.get(q.trim()) && byQ.get(q.trim()).covered === true));

    put(page, h('div', { class: 'vocab cq' },
      h('div', { class: 'vt-head' }, h('div', {}, h('h1', {}, 'Competency questions'), h('p', {}, 'What the ontology should be able to answer, and whether it can.')),
        h('div', { class: 'vt-acts' }, btn('Sample Excel', () => openFile('sample')), btn('Import from Excel…', () => sheet.click()), rows.length ? btn('Export…', () => openFile('questions')) : null)),
      sheet,
      h('section', { class: 'cq-bar' },
        h('div', { class: 'cq-against' }, h('strong', {}, 'Check against'),
          st.available.length ? st.available.map(fileChip) : h('span', { class: 'dr-note' }, 'No ontology file in this workspace yet. Make one on the Ontology page, or draft one.')),
        h('div', { class: 'cq-run' },
          on ? h('span', { class: 'dr-model' }, 'Model ', h('code', {}, A.state() ? A.state().settings.model : ''), ' ', h('button', { class: 'btn link', type: 'button', onclick: () => A.open() }, 'Change'))
            : h('span', { class: 'dr-model' }, 'Needs the assistant. ', h('button', { class: 'btn link', type: 'button', onclick: () => { if (A) A.open(); } }, 'Set it up')),
          go)),
      error ? h('p', { class: 'err', role: 'alert' }, error) : null,
      res ? h('div', { class: 'cq-sum' },
        h('strong', { class: 'cq-big ' + (yes === cov.length ? 'ok' : 'gap') }, `${yes} of ${cov.length}`), h('span', {}, 'questions can be answered'),
        allParts.length > cov.length ? h('span', { class: 'dr-note' }, `· ${partsYes} of ${allParts.length} parts`) : null,
        h('span', { class: 'dr-note' }, `· checked ${ago(res.at)} against ${res.files.join(', ')}`),
        h('span', { class: 'dr-sp' }),
        yes < cov.length ? h('label', { class: 'cq-only' }, onlyTick, h('span', {}, 'Only the open ones')) : null) : null,
      stale ? h('p', { class: 'as-partly' }, h('b', {}, 'This check is out of date. '), 'The questions or the files have changed since. Press Check again.') : null,
      h('section', { class: 'cq-cells' },
        shown.map(([q, i]) => cell(q, i)),
        !rows.length ? h('p', { class: 'cq-none' }, 'No questions yet. Type the first one below, or fill in the ', h('button', { class: 'btn link', type: 'button', onclick: () => openFile('sample') }, 'sample Excel'), ' and import it.') : null,
        h('div', { class: 'cq-cell cq-new' }, h('span', { class: 'cq-no' }, '+'), h('div', { class: 'cq-main' }, fresh), h('button', { class: 'btn', type: 'button', onclick: add }, 'Add'))),
      st.draftQuestions.length ? h('p', { class: 'dr-note' }, h('button', { class: 'btn link', type: 'button', onclick: async () => { rows = [...rows, ...st.draftQuestions]; touched = true; await keep(); paint(); } }, `Add the ${count(st.draftQuestions.length, 'question')} of the draft that is open`)) : null,
      res ? h('p', { class: 'dr-note' }, 'This says what the classes and relations allow. It does not run the questions against data.') : null));
    if (focusNew) { const f = page.querySelector('.cq-new textarea'); if (f) f.focus(); }
  }

  window.addEventListener('resize', () => { for (const t of page.querySelectorAll('.cq-cell textarea')) { t.style.height = 'auto'; t.style.height = t.scrollHeight + 2 + 'px'; } });
  api('/api/questions').then(s => { st = s; if (R.stageNow && R.stageNow() === 'ask') show(); else if (R.refreshShell) R.refreshShell(); }).catch(() => {});
}

if (window.OntoDesk && window.OntoDesk.ready) startQuestions(); else document.addEventListener('ontodesk-ready', startQuestions, { once: true });
})();
