/* The Competency questions stage. Every ontology file has its own questions; the page shows the files that are open
   (Files panel), a tab each. Left the questions, right the chosen one in full: the model says part by part whether
   the file can answer it, and what is missing. Also here, for this page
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
  let st = null, rows = [], cur = null, sel = 0, checking = false, error = '', only = false;       // cur: the file shown; sel: the question shown in full

  const clean = () => rows.map(x => x.trim()).filter(x => x.length >= 8);
  const ago = iso => { const m = Math.round((Date.now() - new Date(iso).getTime()) / 60000); return m < 1 ? 'just now' : m < 60 ? `${m} min ago` : m < 1440 ? `${Math.round(m / 60)} h ago` : new Date(iso).toLocaleDateString(); };
  R.askState = () => st;

  // ---------- a file to save: the sample sheet, or the questions with their result ----------
  function openFile(what, coverage, files) {
    let kind = 'xlsx';
    const err = h('div', { class: 'err', role: 'alert' }), okay = h('p', { class: 'dt-ok' });
    const folder = h('input', { type: 'text', placeholder: 'A folder on this computer', spellcheck: 'false' });
    try { folder.value = localStorage.getItem('ontodesk.questions.folder') || ''; } catch (_) { /* nothing kept */ }
    const body = () => ({ kind: what === 'sample' ? 'xlsx' : kind, what, ...(coverage ? { coverage } : {}), ...(files && files.length ? { files } : {}) });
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
        : [h('p', {}, 'Each question with where it stands, how it is answered and what is missing; under it, one row per part.', files && files.length > 1 ? ` One sheet per file: ${files.join(', ')}.` : ''), kinds],
      local ? h('div', { class: 'vx-save' }, h('label', { class: 'cq-folder' }, h('span', {}, 'Or save in a folder'), folder),
        h('button', { class: 'btn', type: 'button', onclick: async () => { const pth = await R.pickPath({ folder: true, title: 'Folder to save in' }); if (pth) folder.value = pth; } }, 'Browse…'),
        h('button', { class: 'btn', type: 'button', onclick: () => saveTo(false) }, 'Save')) : null,
      err, okay,
      h('div', { class: 'foot' }, h('button', { class: 'btn', type: 'button', onclick: () => dlg.close() }, 'Close'), down)));
    if (!dlg.open) dlg.showModal();
  }
  R.questionsFile = openFile;

  // ---------- the page: the files that are open (Files panel) each have their own questions and their own check ----------
  const openNames = () => (R.state && R.state() && R.state().files ? R.state().files.map(f => f.name) : []);
  const mine = () => openNames().filter(n => st.available.includes(n));          // the open ontology files of the workspace
  const of = name => (st.files[name] || { questions: [], result: null });
  const score = name => { const r = of(name).result, c = r ? r.coverage : null; return c ? { yes: c.filter(x => x.covered === true).length, all: c.length } : null; };
  // for the rail: the open files together (every file, when none is open)
  R.askScore = () => {
    if (!st) return null;
    const names = mine().length ? mine() : Object.keys(st.files);
    const got = names.map(score).filter(Boolean);
    return got.length ? { yes: got.reduce((n, x) => n + x.yes, 0), all: got.reduce((n, x) => n + x.all, 0) } : null;
  };

  async function show() {
    try { st = await api('/api/questions'); } catch (e) { put(page, h('div', { class: 'vocab' }, h('p', { class: 'err' }, e.message))); return; }
    const names = mine();
    if (!names.includes(cur)) { cur = names[0] || null; sel = 0; }
    rows = cur ? [...of(cur).questions] : [];
    if (sel >= rows.length) sel = Math.max(0, rows.length - 1);
    paint();
    if (R.refreshShell) R.refreshShell();
  }
  R.askStage = show;

  async function keep() {
    if (!allowed() || !cur) return false;
    try { st = await send('/api/questions', 'PUT', { file: cur, questions: clean() }); rows = [...of(cur).questions]; if (sel >= rows.length) sel = Math.max(0, rows.length - 1); if (R.refreshShell) R.refreshShell(); return true; } catch (e) { error = e.message; return false; }
  }

  // "Defect --has cause--> Cause; Material . thickness" as small boxes, one per relation or attribute
  const boxes = (how, missing) => String(how || '').split(/\s*;\s*/).map(t => t.trim()).filter(Boolean).map(t => {
    const m = /^(.+?)\s*--\s*(.+?)\s*--?>\s*(.+)$/.exec(t), a = m ? null : /^(.+?)\s+\.\s+(.+)$/.exec(t);
    return h('span', { class: 'cq-box' + (missing ? ' miss' : '') }, m ? [m[1], h('i', {}, m[2] + ' →'), m[3]] : a ? [a[1], h('i', {}, 'has'), a[2]] : t);
  });

  function paint(focusNew) {
    const A = R.assistant, on = !!(A && A.ready && A.ready());
    const names = mine(), others = openNames().filter(n => !names.includes(n));
    const btn = (label, run, cls) => h('button', { class: 'btn' + (cls ? ' ' + cls : ''), type: 'button', onclick: run }, label);
    const files = e => { e.stopPropagation(); toggleFilesPanel(true); };
    const sheet = h('input', { type: 'file', hidden: '', accept: '.xlsx,.xlsm,.csv,.tsv,.txt,.md' });
    sheet.addEventListener('change', async () => {
      if (!sheet.files.length) return;
      const name = sheet.files[0].name, fd = new FormData(); fd.append('file', sheet.files[0]);
      try {
        const got = await api('/api/draft/questions', { method: 'POST', body: fd });
        if (!got.questions.length) { toast('No questions found in that file. Column A needs the heading "Question" and one question per row.', true); return; }
        const fresh = got.questions.filter(q => !rows.includes(q));
        rows = [...rows, ...fresh]; await keep();
        toast(`Took ${count(fresh.length, 'new question')} from ${name} for ${cur}.`); paint();
      } catch (e) { toast(e.message, true); }
    });
    const head = h('div', { class: 'vt-head' }, h('div', {}, h('h1', {}, 'Competency questions'), h('p', {}, 'What an ontology file should be able to answer, and whether it can.')),
      h('div', { class: 'vt-acts' }, btn('Sample Excel', () => openFile('sample')), cur ? btn('Import from Excel…', () => sheet.click()) : null,
        names.some(n => of(n).questions.length) ? btn('Export…', () => openFile('questions', null, names.filter(n => of(n).questions.length))) : null));

    if (!cur) {
      const waiting = Object.keys(st.files).filter(n => of(n).questions.length);
      put(page, h('div', { class: 'vocab cq' }, head, sheet,
        h('section', { class: 'cq-nofile' }, h('h2', {}, 'Open an ontology file'),
          h('p', {}, 'Every file has its own questions. The files you open in the Files panel are shown here.'),
          others.length ? h('p', { class: 'dr-note' }, `${others.join(', ')} ${others.length === 1 ? 'is' : 'are'} open, but ${others.length === 1 ? 'is' : 'are'} not an ontology file of this workspace.`) : null,
          waiting.length ? h('p', { class: 'dr-note' }, 'With questions: ', waiting.join(', '), '.') : null,
          h('button', { class: 'btn primary', type: 'button', onclick: files }, 'Open Files'))));
      return;
    }

    const res = of(cur).result, cov = res ? res.coverage : [], byQ = new Map(cov.map(c => [c.question, c]));
    const cls = x => (!x ? 'un' : x.covered === true ? 'ok' : x.covered === false ? 'no' : 'un');
    const grow = t => { t.style.height = 'auto'; t.style.height = t.scrollHeight + 2 + 'px'; };
    const stale = res && (res.stale || res.questions.join('\n') !== clean().join('\n'));
    const sc = score(cur);
    const allParts = cov.flatMap(c => (c.parts && c.parts.length ? c.parts : [c])), partsYes = allParts.filter(p => p.covered === true).length;

    const go = h('button', { class: 'btn primary', type: 'button' }, checking ? 'Checking…' : res ? 'Check again' : 'Check the questions');
    go.disabled = checking || !on || !rows.length;
    go.addEventListener('click', async () => {
      if (!allowed()) return;
      const file = cur;
      error = ''; checking = true; paint();
      try { if (await keep()) { st = await send('/api/questions/check', 'POST', { file }); if (cur === file) rows = [...of(cur).questions]; } } catch (e) { error = e.message; }
      checking = false;
      if (!R.stageNow || R.stageNow() === 'ask') paint();
      if (R.refreshShell) R.refreshShell();
    });

    // the files that are open: one tab each, with its score
    const tabs = names.length > 1 ? h('div', { class: 'cq-tabs', role: 'tablist', 'aria-label': 'Open ontology files' }, names.map(n => {
      const x = score(n);
      return h('button', { type: 'button', role: 'tab', class: 'cq-tab' + (n === cur ? ' on' : ''), 'aria-selected': String(n === cur), onclick: () => { cur = n; sel = 0; error = ''; rows = [...of(n).questions]; paint(); } },
        h('span', {}, n), x ? h('span', { class: 'cq-pill ' + (x.yes === x.all ? 'ok' : 'no') }, `${x.yes}/${x.all}`) : of(n).questions.length ? h('span', { class: 'cq-pill un' }, String(of(n).questions.length)) : null);
    })) : null;

    const strip = h('section', { class: 'cq-bar' },
      h('div', { class: 'cq-sum' },
        sc ? [h('strong', { class: 'cq-big ' + (sc.yes === sc.all ? 'ok' : 'gap') }, `${sc.yes} of ${sc.all}`), h('span', {}, 'answered'),
          allParts.length > cov.length ? h('span', { class: 'dr-note' }, `· ${partsYes} of ${allParts.length} parts`) : null,
          h('span', { class: 'dr-note' }, `· checked ${ago(res.at)}`)]
          : h('span', { class: 'dr-note' }, rows.length ? `${count(rows.length, 'question')}, not checked yet` : 'No questions yet'),
        names.length === 1 ? h('span', { class: 'cq-file' }, h('span', { class: 'dr-note' }, 'for'), h('code', {}, cur), h('button', { class: 'btn link', type: 'button', title: 'Open another file in the Files panel', onclick: files }, 'Other file…')) : null),
      h('div', { class: 'cq-run' },
        on ? h('span', { class: 'dr-model' }, 'Model ', h('code', {}, A.state() ? A.state().settings.model : ''), ' ', h('button', { class: 'btn link', type: 'button', onclick: () => A.open() }, 'Change'))
          : h('span', { class: 'dr-model' }, 'Needs the assistant. ', h('button', { class: 'btn link', type: 'button', onclick: () => { if (A) A.open(); } }, 'Set it up')),
        go));

    // left: the questions of this file, one line each
    const open = c => !(c && c.covered === true);
    const shown = rows.map((q, i) => [q, i]).filter(([q]) => !only || open(byQ.get(q.trim())));
    const item = ([q, i]) => {
      const c = byQ.get(q.trim()), ps = c ? c.parts || [] : [], done = ps.filter(p => p.covered === true).length;
      return h('button', { type: 'button', class: 'cq-item ' + cls(c) + (i === sel ? ' sel' : ''), 'aria-current': i === sel ? 'true' : null, onclick: () => { sel = i; paint(); } },
        h('span', { class: 'cq-dot' }), h('span', { class: 'cq-text' }, q),
        !c ? null : c.covered === true ? h('span', { class: 'cq-pill ok' }, '✓') : h('span', { class: 'cq-pill no' }, ps.length ? `${done}/${ps.length}` : c.covered === false ? 'open' : '?'));
    };
    const fresh = h('textarea', { rows: '1', spellcheck: 'true', placeholder: 'Type a question and press Enter', 'aria-label': 'A new question' });
    const add = () => { const v = fresh.value.trim(); if (v.length < 8) { if (v) toast('A question needs a few more words.', true); return; } rows.push(v); sel = rows.length - 1; keep().then(() => paint(true)); };
    fresh.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); add(); } });
    fresh.addEventListener('input', () => grow(fresh));
    const onlyTick = h('input', { type: 'checkbox' }); onlyTick.checked = only; onlyTick.addEventListener('change', () => { only = onlyTick.checked; paint(); });

    // questions from elsewhere that this file can take
    const take = (label, list) => (list.length ? h('button', { class: 'btn link', type: 'button', onclick: async () => { rows = [...rows, ...list.filter(q => !rows.includes(q))]; await keep(); paint(); } }, label) : null);
    const offers = [
      st.unfiled.length ? h('button', { class: 'btn link', type: 'button', onclick: async () => { try { st = await send('/api/questions/unfiled', 'POST', { file: cur }); rows = [...of(cur).questions]; } catch (e) { error = e.message; } paint(); } }, `Take the ${count(st.unfiled.length, 'question')} kept from before`) : null,
      take(`Take the ${count(st.draftQuestions.filter(q => !rows.includes(q)).length, 'question')} of the open draft`, st.draftQuestions.filter(q => !rows.includes(q))),
      ...Object.keys(st.files).filter(n => n !== cur).map(n => [n, of(n).questions.filter(q => !rows.includes(q))]).filter(([, l]) => l.length).slice(0, 4).map(([n, l]) => take(`Copy ${count(l.length, 'question')} from ${n}`, l)),
    ].filter(Boolean);

    const left = h('div', { class: 'cq-left' },
      sc && sc.yes < sc.all ? h('label', { class: 'cq-only' }, onlyTick, h('span', {}, 'Only the open ones')) : null,
      h('div', { class: 'cq-items' }, shown.map(item),
        !rows.length ? h('p', { class: 'cq-none' }, 'No questions for this file yet.') : null),
      h('div', { class: 'cq-new' }, fresh, h('button', { class: 'btn', type: 'button', onclick: add }, 'Add')),
      offers.length ? h('div', { class: 'cq-offers' }, offers) : null);

    // right: the chosen question in full
    let right;
    if (!rows.length) {
      right = h('div', { class: 'cq-right cq-hint' }, h('h2', {}, `Questions for ${cur}`),
        h('p', {}, 'Type a question on the left, or fill in the ', h('button', { class: 'btn link', type: 'button', onclick: () => openFile('sample') }, 'sample Excel'), ' and import it.'),
        h('p', { class: 'dr-note' }, 'Example: Which cause leads to a spine break?'));
    } else {
      const q = rows[sel], c = byQ.get(q.trim());
      const ps = !c ? [] : c.parts && c.parts.length ? c.parts : [{ text: '', covered: c.covered, how: c.how, missing: c.missing }];
      const done = ps.filter(p => p.covered === true).length;
      const box = h('textarea', { rows: '1', class: 'cq-q', spellcheck: 'true', 'aria-label': `Question ${sel + 1}` }); box.value = q;
      const at = sel;
      box.addEventListener('input', () => { rows[at] = box.value; grow(box); });
      box.addEventListener('change', () => { keep().then(() => paint()); });
      box.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); box.blur(); } });
      setTimeout(() => grow(box), 0);
      const word = p => (p.covered === true ? 'answered' : p.covered === false ? 'missing' : 'no answer');
      right = h('div', { class: 'cq-right' },
        h('div', { class: 'cq-rhead' }, h('span', { class: 'cq-no' }, String(sel + 1)),
          !c ? h('span', { class: 'cq-pill un' }, 'not checked') : c.covered === true ? h('span', { class: 'cq-pill ok' }, 'answered')
            : h('span', { class: 'cq-pill no' }, ps.length > 1 ? `${done} of ${ps.length} parts answered` : c.covered === false ? 'not answered' : 'no answer'),
          h('span', { class: 'dr-sp' }),
          h('button', { class: 'btn link cq-rm', type: 'button', onclick: () => { rows.splice(at, 1); keep().then(() => paint()); } }, 'Remove')),
        box,
        !c ? h('p', { class: 'dr-note' }, res ? 'Added or changed since the last check. Press Check again.' : 'Press Check the questions to see whether the ontology can answer it.')
          : ps.map((p, n) => h('div', { class: 'cq-part ' + cls(p) },
            h('div', { class: 'cq-lab' }, ps.length > 1 ? `Part ${n + 1} · ` : '', word(p)),
            p.text ? h('p', { class: 'cq-ptext' }, p.text) : null,
            p.covered === true ? h('div', { class: 'cq-boxes' }, p.how ? boxes(p.how) : h('span', { class: 'dr-note' }, 'By the classes and relations of the ontology.'))
              : p.covered === false ? h('div', { class: 'cq-boxes' }, boxes(p.missing || 'not covered', true))
                : h('p', { class: 'dr-note' }, 'The model gave no answer for this one. Check again.'))));
    }

    put(page, h('div', { class: 'vocab cq' }, head, sheet, tabs, strip,
      error ? h('p', { class: 'err', role: 'alert' }, error) : null,
      stale ? h('p', { class: 'as-partly' }, h('b', {}, 'This check is out of date. '), 'The questions have changed since. Press Check again.') : null,
      others.length ? h('p', { class: 'dr-note' }, `Not shown: ${others.join(', ')} (not an ontology file of this workspace).`) : null,
      h('section', { class: 'cq-grid' }, left, right),
      res ? h('p', { class: 'dr-note' }, 'This says what the classes and relations allow. It does not run the questions against data.') : null));
    if (focusNew) { const f = page.querySelector('.cq-new textarea'); if (f) f.focus(); }
    const on_ = page.querySelector('.cq-item.sel'); if (on_ && on_.scrollIntoView) on_.scrollIntoView({ block: 'nearest' });
  }

  // a file was opened or closed in the Files panel: the page follows
  const follow = () => setTimeout(() => { if (st && !checking && R.stageNow && R.stageNow() === 'ask') show(); else if (R.refreshShell) R.refreshShell(); }, 0);
  R.hooks.view.push(follow); (R.hooks.close = R.hooks.close || []).push(follow);
  window.addEventListener('resize', () => { for (const t of page.querySelectorAll('.cq textarea')) { t.style.height = 'auto'; t.style.height = t.scrollHeight + 2 + 'px'; } });
  api('/api/questions').then(s => { st = s; if (R.stageNow && R.stageNow() === 'ask') show(); else if (R.refreshShell) R.refreshShell(); }).catch(() => {});
}

if (window.OntoDesk && window.OntoDesk.ready) startQuestions(); else document.addEventListener('ontodesk-ready', startQuestions, { once: true });
})();
