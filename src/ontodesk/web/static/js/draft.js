/* The Draft stage: a base ontology made from documents. Choose the documents; if you like, say what the field is
   and which questions the ontology should answer; look at what the model proposes (the kinds of thing, the concepts
   with their meaning and place, the relations); take out what is wrong; write it.
   Also here: going through a vocabulary that is there already, to clear out what is no concept (a window). */
(function () {
'use strict';

function startDraft() {
  const R = window.OntoDesk;
  const put = (el, ...kids) => el.replaceChildren(...kids.flat().filter(k => k != null && k !== false));
  const send = (path, method, body) => api(path, { method, headers: { 'Content-Type': 'application/json' }, body: body == null ? undefined : JSON.stringify(body) });
  const allowed = () => !R.guardEdit || R.guardEdit();
  const count = (n, one, many) => `${Number(n).toLocaleString()} ${n === 1 ? one : many || one + 's'}`;
  const page = $('#draftPage');
  const dlg = h('dialog', { class: 'ontodesk wide df-dlg' });      // only for the clean-up of a vocabulary
  document.body.append(dlg);
  let st = null, timer = null, field = '', asked = '', files = [], work = null;      // work: the draft as the person is changing it
  let view = null, openAbout = false, openAsked = false, showAsked = false;
  const looked = new Map();          // a zip chosen -> what it holds
  try { field = localStorage.getItem('ontodesk.draft.field') || ''; asked = localStorage.getItem('ontodesk.draft.questions') || ''; } catch (_) { /* nothing kept */ }

  const here = () => !R.stageNow || R.stageNow() === 'draft';
  async function refresh() { try { st = await api('/api/draft'); } catch (_) { st = null; } return st; }
  function watch() {
    clearInterval(timer);
    timer = setInterval(async () => {
      await refresh();
      if (!st || !st.running) clearInterval(timer);
      if (here() && view === 'progress') { if (st && !st.running && st.status === 'done' && st.concepts) review(); else progress(); }
      if (R.refreshShell && st && !st.running) R.refreshShell();
    }, 1500);
  }
  R.draftState = () => st;
  R.draftOpen = () => { if (R.stage) R.stage('draft'); };

  async function show() {
    await refresh();
    if (st && st.running) { if (view === 'review' && work) paintReview(); else progress(); watch(); }
    else if (st && st.status === 'done' && st.concepts && view !== 'begin') review();
    else begin(st && (st.status === 'failed' || st.status === 'interrupted') ? st.error || 'The last draft did not finish.' : null);
  }
  R.draftStage = show;

  const head = (title, line, ...acts) => h('div', { class: 'vt-head' }, h('div', {}, h('h1', {}, title), h('p', {}, line)), acts.some(Boolean) ? h('div', { class: 'vt-acts' }, acts) : null);

  // ---------- starting fresh: the draft, the files written from it and the terms it added all go ----------
  async function openClearAll() {
    let made;
    try { made = await api('/api/draft/made'); } catch (e) { toast(e.message, true); return; }
    const nothing = !made.draft && !made.files.length && !made.terms.length;
    const fTick = h('input', { type: 'checkbox' }); fTick.checked = true;
    const tTick = h('input', { type: 'checkbox' }); tTick.checked = true;
    const err = h('div', { class: 'err', role: 'alert' });
    const go = h('button', { class: 'btn vc-del', type: 'button' }, 'Clear all');
    let armedAt = 0;
    go.addEventListener('click', async () => {
      if (!allowed()) return;
      if (Date.now() - armedAt > 4000) { armedAt = Date.now(); go.textContent = 'Really clear all?'; go.classList.add('armed'); return; }
      go.disabled = true;
      try {
        const r = await send('/api/draft/clear', 'POST', { files: fTick.checked, terms: tTick.checked });
        dlg.close(); work = null; files = []; view = null; clearInterval(timer);
        toast('Cleared the draft' + (r.files.length ? `, ${count(r.files.length, 'file')}` : '') + (r.terms ? `, ${count(r.terms, 'term')}` : '') + '.' + (r.problems.length ? ' ' + r.problems.join(' ') : ''), r.problems.length > 0);
        if (typeof refreshFiles === 'function') await refreshFiles();
        await show();
        if (R.refreshShell) R.refreshShell();
      } catch (e) { err.textContent = e.message; go.disabled = false; }
    });
    put(dlg, h('div', { class: 'body' }, h('h2', {}, 'Clear the draft and start fresh'),
      nothing ? h('p', {}, 'There is nothing to clear.') : [
        h('p', {}, 'This takes out:'),
        h('div', { class: 'dr-clear' },
          h('label', {}, (() => { const t = h('input', { type: 'checkbox' }); t.checked = true; t.disabled = true; return t; })(), h('span', {}, made.draft ? `The draft${made.concepts ? ` (${count(made.concepts, 'concept')})` : ''} and the documents given for it` : 'The draft (none at the moment)')),
          made.files.length ? h('label', {}, fTick, h('span', {}, `The ontology ${made.files.length === 1 ? 'file' : 'files'} written from a draft: `, h('b', {}, made.files.map(f => f.name).join(', ')))) : null,
          made.terms.length ? h('label', {}, tTick, h('span', {}, `${count(made.terms.length, 'term')} the draft added to the vocabulary, with their places in the taxonomy`)) : null),
        h('p', { class: 'dt-muted' }, 'Files and a copy of the vocabulary go to the workspace’s trash folder. The next draft writes a new file.')],
      err,
      h('div', { class: 'foot' }, h('button', { class: 'btn', type: 'button', onclick: () => dlg.close() }, nothing ? 'Close' : 'Cancel'), nothing ? null : go)));
    if (!dlg.open) dlg.showModal();
  }

  // ---------- 1. the documents, and what may guide the model ----------
  // what was typed to guide the model is kept in this browser, and so is its removal
  const remember = () => { try { localStorage.setItem('ontodesk.draft.field', field.trim()); localStorage.setItem('ontodesk.draft.questions', asked); } catch (_) { /* not kept */ } };
  function begin(error) {
    view = 'begin';
    remember();
    const A = R.assistant, on = !!(A && A.ready && A.ready());
    const model = on && A.state() ? A.state().settings.model : '';
    const pick = h('input', { type: 'file', hidden: '', multiple: '', accept: '.pdf,.docx,.pptx,.html,.htm,.txt,.md,.csv,.tsv,.xlsx,.xlsm,.zip' });
    const drop = h('div', { class: 'dr-drop', tabindex: '0', role: 'button', 'aria-label': 'Choose the documents' });
    const lookInto = async z => {
      if (looked.has(z)) return;
      looked.set(z, { busy: true });
      const fd = new FormData(); fd.append('file', z);
      try { looked.set(z, await api('/api/readings/look', { method: 'POST', body: fd })); } catch (e) { looked.set(z, { error: e.message }); }
      if (files.includes(z) && view === 'begin') paintDrop();
    };
    const paintDrop = () => {
      const zips = files.filter(f => /\.zip$/i.test(f.name));
      zips.forEach(lookInto);
      const size = files.reduce((n, f) => n + f.size, 0);
      const inside = zips.map(z => looked.get(z)).filter(x => x && !x.busy && !x.error);
      const total = files.length - zips.length + inside.reduce((n, x) => n + (x.files || 0), 0), left = inside.reduce((n, x) => n + (x.leftOutCount || 0), 0);
      const bad = zips.map(z => looked.get(z)).find(x => x && x.error);
      put(drop, files.length ? [
        h('span', { class: 'dr-ico ok', 'aria-hidden': 'true' }, '✓'),
        h('strong', {}, files.length === 1 ? files[0].name : `${files.length} files`),
        h('span', {}, zips.some(z => (looked.get(z) || {}).busy) ? 'Looking inside…' : bad ? bad.error
          : `${count(total, 'document')} to read` + (left ? ` · ${left} left out as not readable` : '') + ` · ${Math.max(1, Math.round(size / 1024)).toLocaleString()} KB`),
        h('button', { class: 'btn link', type: 'button', onclick: e => { e.stopPropagation(); files = []; pick.value = ''; paintDrop(); } }, 'Remove')]
        : [h('span', { class: 'dr-ico', 'aria-hidden': 'true' }, '↑'), h('strong', {}, 'Drop the documents here, or click to choose'),
          h('span', {}, 'PDF, Word, PowerPoint, Excel, CSV, web pages, text, or a zip of them. Mails, reports and slides are fine.')]);
      drop.classList.toggle('has', files.length > 0);
    };
    drop.addEventListener('click', () => pick.click());
    drop.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pick.click(); } });
    drop.addEventListener('dragover', e => { e.preventDefault(); drop.classList.add('over'); });
    drop.addEventListener('dragleave', () => drop.classList.remove('over'));
    drop.addEventListener('drop', e => { e.preventDefault(); drop.classList.remove('over'); if (e.dataTransfer.files.length) { files = [...e.dataTransfer.files]; paintDrop(); } });
    pick.addEventListener('change', () => { files = [...pick.files]; paintDrop(); });
    paintDrop();

    // the two things that may guide the model: small while empty, so the page is no form to fill in
    const about = h('textarea', { rows: '3', spellcheck: 'true', placeholder: 'For example: Faults of bookbinding in a library: the faults, what causes them, the materials and machines used, and the checks.' });
    about.value = field;
    about.addEventListener('input', () => { field = about.value; remember(); });
    const questions = () => asked.split('\n').map(x => x.trim()).filter(x => x.length >= 8);
    // the questions as cells: one question per cell, a last cell to type the next one into
    const qcells = () => {
      const rowsQ = asked.split('\n').map(x => x.trim()).filter(Boolean);
      const box = h('div', { class: 'dr-qcells' });
      const sync = () => { asked = rowsQ.join('\n'); remember(); };
      const grow = t => { t.style.height = 'auto'; t.style.height = t.scrollHeight + 2 + 'px'; };
      const flat = v => v.replace(/\s*\n\s*/g, ' ');
      const draw = focusNew => {
        const fresh = h('textarea', { rows: '1', spellcheck: 'true', placeholder: 'Type a question and press Enter', 'aria-label': 'A new question' });
        const add = quiet => { const v = flat(fresh.value).trim(); if (v.length < 8) { if (v && !quiet) toast('A question needs a few more words.', true); return false; } rowsQ.push(v); sync(); if (!quiet) draw(true); return true; };
        fresh.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); add(); } });
        fresh.addEventListener('input', () => grow(fresh));
        box.commit = () => add(true);                 // what stands in the last cell counts too when the card is closed
        put(box, rowsQ.map((q, i) => {
          const t = h('textarea', { rows: '1', spellcheck: 'true', 'aria-label': `Question ${i + 1}` }); t.value = q;
          t.addEventListener('input', () => { rowsQ[i] = flat(t.value); sync(); grow(t); });
          t.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); fresh.focus(); } });
          setTimeout(() => grow(t), 0);
          return h('div', { class: 'dr-qcell' }, h('span', { class: 'cq-no' }, String(i + 1)), t,
            h('button', { class: 'dr-qx', type: 'button', title: 'Remove this question', 'aria-label': `Remove question ${i + 1}`, onclick: () => { rowsQ.splice(i, 1); sync(); draw(); } }, '×'));
        }), h('div', { class: 'dr-qcell dr-qnew' }, h('span', { class: 'cq-no' }, '+'), fresh, h('button', { class: 'btn', type: 'button', onclick: () => add() }, 'Add')));
        if (focusNew) fresh.focus();
      };
      draw();
      return box;
    };
    const cellsEl = openAsked ? qcells() : null;
    const sheet = h('input', { type: 'file', hidden: '', accept: '.xlsx,.xlsm,.csv,.tsv,.txt,.md' });
    sheet.addEventListener('change', async () => {
      if (!sheet.files.length) return;
      const name = sheet.files[0].name, fd = new FormData(); fd.append('file', sheet.files[0]);
      try {
        const got = await api('/api/draft/questions', { method: 'POST', body: fd });
        if (!got.questions.length) { toast('No questions found in that file. Column A needs the heading "Question" and one question per row.', true); return; }
        asked = got.questions.join('\n'); openAsked = false;
        toast(`Took ${count(got.questions.length, 'question')} from ${name}.`);
        begin();
      } catch (e) { toast(e.message, true); }
    });
    const link = (text, run) => h('button', { class: 'btn link', type: 'button', onclick: run }, text);
    const opt = () => h('span', { class: 'dr-opt' }, 'optional');
    const aboutCard = h('div', { class: 'dr-card' + (field.trim() ? ' filled' : '') },
      h('div', { class: 'dr-chead' }, h('strong', {}, 'What it is about'), opt()),
      openAbout ? [about, h('div', { class: 'dr-cfoot' }, h('small', {}, 'One or two sentences.'), link('Done', () => { openAbout = false; begin(); }))]
        : field.trim() ? [h('p', { class: 'dr-preview' }, field.trim()), h('div', { class: 'dr-cfoot' }, link('Change', () => { openAbout = true; begin(); }), link('Remove', () => { field = ''; begin(); }))]
          : [h('p', { class: 'dr-hint' }, 'Left empty, the model works it out from the documents.'), h('div', { class: 'dr-cfoot' }, link('Add a description', () => { openAbout = true; begin(); }))]);
    const qs = questions();
    const askedCard = h('div', { class: 'dr-card' + (qs.length ? ' filled' : '') },
      h('div', { class: 'dr-chead' }, h('strong', {}, 'Questions it should answer'), opt()),
      openAsked ? [cellsEl, h('div', { class: 'dr-cfoot' }, h('small', {}, 'One question per cell.'), link('Take them from an Excel or CSV file…', () => (R.questionsImport ? R.questionsImport(() => sheet.click()) : sheet.click())), link('Done', () => { cellsEl.commit(); openAsked = false; begin(); }))]
        : qs.length ? [showAsked ? [h('p', { class: 'dr-preview' }, h('b', {}, count(qs.length, 'question'))), h('ol', { class: 'dr-qlist' }, qs.map(q => h('li', {}, q)))]
          : h('p', { class: 'dr-preview' }, h('b', {}, count(qs.length, 'question') + ': '), qs.slice(0, 2).join(' · ') + (qs.length > 2 ? ' …' : '')),
          h('div', { class: 'dr-cfoot' }, link(showAsked ? 'Hide' : 'Show all', () => { showAsked = !showAsked; begin(); }), link('Edit', () => { openAsked = true; begin(); }), link('Take them from another file…', () => (R.questionsImport ? R.questionsImport(() => sheet.click()) : sheet.click())), link('Remove', () => { asked = ''; begin(); }))]
          : [h('p', { class: 'dr-hint' }, 'The draft is then built so that they can be answered, and you see which are covered.'),
            h('div', { class: 'dr-cfoot' }, link('Add questions', () => { openAsked = true; begin(); }), link('Take them from an Excel or CSV file…', () => (R.questionsImport ? R.questionsImport(() => sheet.click()) : sheet.click())))]);

    const err = h('div', { class: 'err', role: 'alert' }, error || '');
    const go = h('button', { class: 'btn primary dr-gobtn', type: 'button' }, 'Draft the ontology');
    go.disabled = !on;
    go.addEventListener('click', async () => {
      if (!allowed()) return;
      if (!files.length) { err.textContent = 'Choose the documents first.'; return; }
      err.textContent = ''; go.disabled = true; go.textContent = 'Starting…';
      try {
        const fd = new FormData();
        for (const f of files) fd.append('files', f);
        fd.append('field', field.trim());
        fd.append('questions', asked);
        try { localStorage.setItem('ontodesk.draft.field', field.trim()); localStorage.setItem('ontodesk.draft.questions', asked); } catch (_) { /* not kept */ }
        st = await api('/api/draft', { method: 'POST', body: fd });
        work = null; files = []; progress(); watch();
        if (R.refreshShell) R.refreshShell();
      } catch (e) { err.textContent = e.message; go.disabled = false; go.textContent = 'Draft the ontology'; }
    });
    put(page, h('div', { class: 'vocab dr dr-begin' },
      head('Draft a base ontology', 'From your documents to a first ontology that you correct and build on.',
        h('button', { class: 'btn', type: 'button', onclick: openClearAll }, 'Clear all…'),
        st && st.status === 'done' && st.concepts ? h('button', { class: 'btn', type: 'button', onclick: review }, 'Back to the draft') : null),
      pick, sheet,
      h('section', { class: 'dr-step' }, h('h2', {}, h('span', { class: 'dr-no' }, '1'), 'The documents'), drop),
      h('section', { class: 'dr-step' }, h('h2', {}, h('span', { class: 'dr-no' }, '2'), 'Guide the model', h('span', { class: 'dr-opt' }, 'optional')),
        !field.trim() && !questions().length ? h('p', { class: 'dr-tip' }, h('b', {}, 'Tip: '), 'give at least one of the two. The ontology gets better when the model knows what it is for.') : null,
        h('div', { class: 'dr-cards' }, aboutCard, askedCard)),
      h('section', { class: 'dr-go' },
        h('p', { class: 'dr-need', role: 'note' }, h('b', {}, 'Needs a strong model. '), 'A small or weak model drafts a poor ontology. Use the best model you have.'),
        on ? h('p', { class: 'dr-model' }, 'Model ', h('code', {}, model), A.state() && A.state().settings.external ? ' · the text of the documents is sent to that service ' : ' ',
          h('button', { class: 'btn link', type: 'button', onclick: () => A.open() }, 'Change'))
          : h('p', { class: 'as-out' }, h('b', {}, 'This needs the assistant. '), 'Telling a concept from mere wording is a judgement about meaning, which rules cannot make. ',
            h('button', { class: 'btn link', type: 'button', onclick: () => { if (A) A.open(); } }, 'Set up the assistant')),
        go),
      err,
      h('p', { class: 'dr-what' }, 'The model proposes the kinds of thing, the concepts with their meaning, and how they hang together. You see the sentence behind every item. Nothing is written before you confirm it.')));
    if (openAbout) about.focus(); else if (openAsked) { const n = page.querySelector('.dr-qnew textarea'); if (n) n.focus(); }
  }

  // ---------- 2. while it works ----------
  const STEPS = [['reading', 'Reading the files'], ['kinds', 'Finding what the field is about'], ['concepts', 'Telling concepts from wording'], ['tree', 'Arranging the concepts'],
    ['relations', 'Finding how the kinds are connected'], ['coverage', 'Checking which questions are covered']];
  function progress() {
    view = 'progress';
    const s = st || {};
    const waited = s.waitingSince ? Math.max(0, Math.round((Date.now() - new Date(s.waitingSince).getTime()) / 1000)) : 0;
    const time = waited >= 90 ? `${Math.round(waited / 60)} min` : `${waited} s`;
    const slow = waited >= 120 || s.trouble;
    const read = (s.files || []).filter(f => f.state === 'read').length, failed = (s.files || []).filter(f => f.state === 'failed');
    const at = STEPS.findIndex(x => x[0] === s.step);
    put(page, h('div', { class: 'vocab dr dr-begin' },
      head(s.running ? 'Drafting the ontology' : s.status === 'failed' ? 'The draft did not finish' : 'Draft', s.running ? 'You can go to another page and keep working; it goes on.' + (s.model ? ` Model ${s.model}.` : '') : s.error || ''),
      h('section', { class: 'dr-run' },
        s.running ? h('div', { class: 'as-progress' }, h('span', { style: `width:${s.percent || 0}%` })) : null,
        s.running ? h('ol', { class: 'dr-steps' }, STEPS.map(([, label], i) => h('li', { class: s.step === 'done' || at > i ? 'done' : at === i ? 'now' : '' }, label))) : null,
        h('p', { class: 'dt-muted' }, `${read} of ${count((s.files || []).length, 'file')} read` + (s.questions ? ` · ${s.questionsDone || 0} of ${count(s.questions, 'request')} answered by the model` : '')
          + (s.waitingSince ? ` · waiting ${time} for the next answer` : '') + '.'),
        slow && s.running ? h('p', { class: 'rd-slow df-slow' }, (s.trouble ? s.trouble + ' ' : `The model has not answered for ${time}. It may be slow or overloaded. After 10 minutes a request is asked again in smaller pieces; the draft goes on. `) + 'You can go on waiting, or stop.') : null,
        failed.length ? h('p', { class: 'dt-muted' }, `Not read: ${failed.map(f => f.name).join(', ')}.`) : null,
        (s.leftOutFiles || []).length ? h('p', { class: 'dt-muted' }, `${count(s.leftOutFiles.length, 'file')} of the zip left out as not readable.`) : null,
        h('div', { class: 'dr-racts' },
          s.running ? h('button', { class: 'btn', type: 'button', onclick: async () => { try { st = await send('/api/draft/stop', 'POST'); } catch (e) { toast(e.message, true); } progress(); } }, 'Stop')
            : h('button', { class: 'btn', type: 'button', onclick: () => begin() }, 'Start again'),
          s.concepts ? h('button', { class: 'btn primary', type: 'button', onclick: review }, s.running ? `Look at ${count(s.concepts, 'concept')} so far` : `Review ${count(s.concepts, 'concept')}`) : null))));
  }

  // ---------- 3. the draft, to be corrected ----------
  async function review() {
    let got;
    try { got = await api('/api/draft/result'); } catch (e) { toast(e.message, true); return; }
    view = 'review';
    if (!work || work.made !== got.made) {
      work = { made: got.made, field: got.field, fieldGuessed: !!got.fieldGuessed, partial: got.partial, files: got.files,
        kinds: got.kinds.map(k => ({ ...k, was: k.name, on: true })),
        concepts: got.concepts.map(c => ({ ...c, on: !c.individual })),      // one particular thing is left out unless the person wants it
        relations: got.relations.map(r => ({ ...r, on: true })),
        attributes: (got.attributes || []).map(a => ({ ...a, on: true })),
        questions: got.questions || [], coverage: got.coverage || [],
        file: 'base-ontology.ttl', namespace: '', vocabulary: true, sel: null, openQ: new Set(), showCov: true, covStale: false, checking: false, closing: false };
    }
    paintReview();
  }

  function paintReview(error) {
    const w = work, byId = new Map(w.concepts.map(c => [c.id, c]));
    const liveKinds = w.kinds.filter(k => k.on);
    const kindNow = c => { const k = w.kinds.find(x => x.was === c.kind); return k && k.on ? k : null; };
    const kept = w.concepts.filter(c => c.on && kindNow(c));
    const rels = w.relations.filter(r => r.on && liveKinds.some(k => k.was === r.from) && liveKinds.some(k => k.was === r.to));
    const attrs = w.attributes.filter(a => a.on && liveKinds.some(k => k.was === a.of));
    const nameOf = was => { const k = w.kinds.find(x => x.was === was); return k ? k.name : was; };
    const again = changed => {
      if (changed !== false && (w.coverage || []).length) w.covStale = true;
      // what was scrolled stays where it was: the page, the tree, the questions, the concept
      const sc = page.closest('.stage'), spots = ['.dr-tree', '.dr-qblocks', '.dr-side'], was = spots.map(q => { const el = page.querySelector(q); return el ? el.scrollTop : 0; }), top = sc ? sc.scrollTop : 0;
      paintReview();
      spots.forEach((q, n) => { const el = page.querySelector(q); if (el) el.scrollTop = was[n]; });
      if (sc) sc.scrollTop = top;
    };
    const tick = (on, set) => { const t = h('input', { type: 'checkbox' }); t.checked = on; t.addEventListener('click', e => e.stopPropagation()); t.addEventListener('change', () => { set(t.checked); again(); }); return t; };
    const badge = c => h('span', { class: 'badge ' + (c.origin === 'document' ? 'ok' : c.origin === 'person' ? '' : 'warn'), title: c.origin === 'document' ? 'The meaning is in the document’s own words' : c.origin === 'person' ? 'Written by you' : 'The model wrote this meaning from the sentences: check it' },
      c.origin === 'document' ? 'from the document' : c.origin === 'person' ? 'yours' : 'drafted');
    const owl = (text, cls, title) => h('span', { class: 'dr-owl' + (cls ? ' ' + cls : ''), title }, text);
    const parentName = c => { const up = c.parent && byId.get(c.parent); return up && up.on && !up.individual ? up.name : ''; };
    // one concept as a line of the tree; a click shows all about it on the right
    const row = (c, depth) => {
      const kids = w.concepts.filter(x => x.parent === c.id && x.kind === c.kind);
      const pickIt = () => { w.sel = c.id; again(false); };
      return [h('div', { class: 'dr-row' + (c.on ? '' : ' off') + (w.sel === c.id ? ' sel' : ''), style: `--d:${depth}`, tabindex: '0', role: 'button', 'aria-pressed': String(w.sel === c.id),
        onclick: pickIt, onkeydown: e => { if (e.key === 'Enter' && e.target === e.currentTarget) pickIt(); } },
        tick(c.on, v => { c.on = v; }), h('strong', {}, c.name), h('span', { class: 'df-def', title: c.definition }, c.definition),
        h('span', { class: 'dr-tags' }, c.individual ? owl('Individual', 'ind', 'Written as owl:NamedIndividual of ' + (parentName(c) || nameOf(c.kind))) : owl('Class', '', 'Written as owl:Class, rdfs:subClassOf ' + (parentName(c) || nameOf(c.kind))), badge(c))),
      ...(c.on ? kids.flatMap(k => row(k, depth + 1)) : [])];
    };
    const groups = w.kinds.map(k => {
      const mine = w.concepts.filter(c => c.kind === k.was);
      const tops = mine.filter(c => !(c.parent && byId.get(c.parent) && byId.get(c.parent).on && byId.get(c.parent).kind === c.kind));
      const name = h('input', { type: 'text', class: 'df-kname', value: k.name, spellcheck: 'false', 'aria-label': 'Name of the kind' });
      name.addEventListener('change', () => { k.name = name.value.trim() || k.name; again(); });
      return h('section', { class: 'df-kind' + (k.on ? '' : ' off') },
        h('div', { class: 'df-khead' }, tick(k.on, v => { k.on = v; }), name, h('span', { class: 'df-about', title: k.about }, k.about),
          h('span', { class: 'df-n' }, k.proposed ? owl('proposed', 'ind', k.question ? 'Proposed for: ' + k.question : 'Proposed for your questions') : null, owl('Class', '', 'Written as owl:Class, at the top'), ` ${mine.filter(c => c.on && k.on).length} of ${mine.length}`)),
        k.on && !mine.length ? h('p', { class: 'dr-askedkind' }, 'Your questions need this kind. The documents name no concept for it yet.') : null,
        k.on ? h('div', { class: 'df-rows' }, tops.flatMap(c => row(c, 0))) : null);
    });
    const relRows = w.relations.length ? h('section', { class: 'df-kind' },
      h('div', { class: 'df-khead' }, h('strong', {}, 'How the kinds are connected'), h('span', { class: 'df-about' }, 'Each becomes a relation from one class (its domain) to another (its range).'), h('span', { class: 'df-n' }, owl('Object property', '', 'Written as owl:ObjectProperty with rdfs:domain and rdfs:range'), ` ${rels.length} of ${w.relations.length}`)),
      h('div', { class: 'df-rows' }, w.relations.map(r => {
        const live = liveKinds.some(k => k.was === r.from) && liveKinds.some(k => k.was === r.to);
        const name = h('input', { type: 'text', class: 'df-name', value: r.name, spellcheck: 'false', 'aria-label': 'Name of the relation' });
        name.addEventListener('change', () => { r.name = name.value.trim() || r.name; });
        return h('div', { class: 'df-rel' + (r.on && live ? '' : ' off') }, tick(r.on && live, v => { r.on = v; }),
          h('span', { class: 'df-pair' }, h('b', { title: 'rdfs:domain' }, nameOf(r.from), h('small', {}, 'domain')), name, h('b', { title: 'rdfs:range' }, nameOf(r.to), h('small', {}, 'range'))), h('span', { class: 'df-def', title: r.meaning }, r.meaning),
          r.evidence ? h('blockquote', {}, r.evidence) : r.question ? h('blockquote', { class: 'df-fromq' }, h('cite', {}, (r.proposed ? 'Proposed. ' : '') + 'No sentence shows it; it is needed to answer:'), r.question) : null);
      }))) : null;
    const TYPE = { text: 'text', date: 'date', number: 'number', 'yes/no': 'yes/no' };
    const attrRows = w.attributes.length ? h('section', { class: 'df-kind' },
      h('div', { class: 'df-khead' }, h('strong', {}, 'Values things have'), h('span', { class: 'df-about' }, 'Each becomes an attribute of a class: a date, a number, a status, a text.'), h('span', { class: 'df-n' }, owl('Datatype property', '', 'Written as owl:DatatypeProperty with rdfs:domain and an xsd type as range'), ` ${attrs.length} of ${w.attributes.length}`)),
      h('div', { class: 'df-rows' }, w.attributes.map(a => {
        const live = liveKinds.some(k => k.was === a.of);
        const name = h('input', { type: 'text', class: 'df-name', value: a.name, spellcheck: 'false', 'aria-label': 'Name of the attribute' });
        name.addEventListener('change', () => { a.name = name.value.trim() || a.name; });
        const type = h('select', { class: 'dr-type', 'aria-label': 'Type of the value' }, Object.keys(TYPE).map(t => h('option', { value: t }, TYPE[t]))); type.value = TYPE[a.type] ? a.type : 'text';
        type.addEventListener('change', () => { a.type = type.value; });
        return h('div', { class: 'df-rel' + (a.on && live ? '' : ' off') }, tick(a.on && live, v => { a.on = v; }),
          h('span', { class: 'df-pair dr-attr' }, h('b', { title: 'rdfs:domain' }, nameOf(a.of), h('small', {}, 'of')), name, type), h('span', { class: 'df-def', title: a.meaning }, a.meaning),
          a.question ? h('blockquote', { class: 'df-fromq' }, h('cite', {}, (a.proposed ? 'Proposed. ' : '') + 'Needed to answer:'), a.question) : null);
      }))) : null;

    // above the tree, for the whole draft: the questions, each with its parts, and whether the draft can answer them
    const cov = w.coverage || [], yes = cov.filter(c => c.covered === true).length;
    const allParts = cov.flatMap(c => (c.parts && c.parts.length ? c.parts : [c])), partsYes = allParts.filter(p => p.covered === true).length;
    const mark = x => h('i', { 'aria-hidden': 'true' }, x.covered === true ? '✓' : x.covered === false ? '!' : '?');
    const cls = x => (x.covered === true ? 'ok' : x.covered === false ? 'no' : 'un');
    const said = x => (x.covered === true ? x.how : x.covered === false ? (x.missing || 'not covered') : 'the model gave no answer');
    // the draft as it stands on the page, for the model to judge or to add to
    const standing = () => {
      const lk = w.kinds.filter(k => k.on), nm = was => { const k = w.kinds.find(x => x.was === was); return k ? k.name : was; }, live = was => lk.some(k => k.was === was);
      return { kinds: lk.map(k => ({ name: k.name, about: k.about, concepts: w.concepts.filter(x => x.on && x.kind === k.was).map(x => x.name) })),
        relations: w.relations.filter(r => r.on && live(r.from) && live(r.to)).map(r => ({ name: r.name, from: nm(r.from), to: nm(r.to) })),
        attributes: w.attributes.filter(a => a.on && live(a.of)).map(a => ({ name: a.name, of: nm(a.of), type: a.type })) };
    };
    const recheck = async () => {
      w.checking = true; again(false);
      try { const got = await send('/api/draft/coverage', 'POST', standing()); w.coverage = got.coverage; w.covStale = false; } catch (err) { toast(err.message, true); }
      w.checking = false; if (view === 'review' && here()) again(false);
    };
    const check = h('button', { class: 'btn', type: 'button' }, w.checking ? 'Checking…' : 'Check again');
    check.disabled = w.checking || w.closing;
    check.addEventListener('click', e => { e.preventDefault(); e.stopPropagation(); recheck(); });
    // what is still open: the model proposes the kinds, relations and attributes that would answer it; they come in ticked and marked
    const gaps = (w.coverage || []).flatMap(c => (c.parts && c.parts.length ? c.parts.filter(p => p.covered !== true).map(p => ({ text: p.text, missing: p.missing, question: c.question }))
      : c.covered !== true ? [{ text: c.question, missing: c.missing, question: c.question }] : []));
    const close = h('button', { class: 'btn', type: 'button', title: 'The model proposes what is missing; you untick what you do not want' }, w.closing ? 'Looking for what is missing…' : `Close ${count(gaps.length, 'gap')}`);
    close.disabled = w.closing || w.checking;
    close.addEventListener('click', async e => {
      e.preventDefault(); e.stopPropagation();
      if (!allowed()) return;
      w.closing = true; again(false);
      let added = null;
      try {
        const got = await send('/api/draft/gaps', 'POST', { ...standing(), gaps });
        const wasOf = name => { const k = w.kinds.find(x => x.on && x.name === name); return k ? k.was : name; };
        for (const k of got.kinds) if (!w.kinds.some(x => x.was === k.name)) w.kinds.push({ ...k, was: k.name, on: true, proposed: true });
        for (const r of got.relations) w.relations.push({ ...r, from: wasOf(r.from), to: wasOf(r.to), on: true, proposed: true });
        for (const a of got.attributes) w.attributes.push({ ...a, of: wasOf(a.of), on: true, proposed: true });
        added = got;
      } catch (err) { toast(err.message, true); }
      w.closing = false;
      if (added) {
        const n = added.kinds.length + added.relations.length + added.attributes.length;
        toast(n ? `Proposed ${[added.kinds.length ? count(added.kinds.length, 'kind') : '', added.relations.length ? count(added.relations.length, 'relation') : '', added.attributes.length ? count(added.attributes.length, 'attribute') : ''].filter(Boolean).join(', ')}. They are marked "proposed"; untick what you do not want.` : 'The model found nothing to add for the open questions.');
        if (n) { await recheck(); return; }
      }
      if (view === 'review' && here()) again(false);
    });
    const covCard = cov.length ? h('details', { class: 'dr-qstrip' },
      h('summary', {}, h('strong', {}, 'Your questions'), h('span', { class: 'dr-cov ' + (yes === cov.length ? 'ok' : 'gap') }, `${yes} of ${cov.length} covered`),
        allParts.length > cov.length ? h('span', { class: 'dr-note' }, `${partsYes} of ${allParts.length} parts`) : null,
        h('span', { class: 'dr-note' }, w.covStale ? 'You changed the draft since this check.' : 'For the whole draft.'), h('span', { class: 'dr-sp' }), gaps.length ? close : null, check,
        h('button', { class: 'btn', type: 'button', title: 'The questions with how they are answered, as Excel or CSV', onclick: e => { e.preventDefault(); e.stopPropagation(); if (R.questionsFile) R.questionsFile('questions', w.coverage); } }, 'Export…')),
      // one block per question: where it stands, in a line how it is answered or what is missing, and its parts on a click
      h('div', { class: 'dr-qblocks' }, cov.map((c, i) => {
        const ps = c.parts || [], done = ps.filter(p => p.covered === true).length, isOpen = w.openQ.has(i);
        const flip = () => { if (isOpen) w.openQ.delete(i); else w.openQ.add(i); again(false); };
        return h('div', { class: 'cq-cell dr-qblock ' + cls(c) + (ps.length ? ' has' : ''), onclick: ps.length ? flip : null },
          h('span', { class: 'cq-no' }, String(i + 1)),
          h('div', { class: 'cq-main' }, h('p', { class: 'dr-qtext' }, c.question),
            c.covered === true ? h('p', { class: 'cq-said' }, h('b', {}, 'Answered by: '), c.how || 'the kinds and relations of the draft')
              : c.covered === false ? [c.how ? h('p', { class: 'cq-said' }, h('b', {}, 'Answered so far by: '), c.how) : null, h('p', { class: 'cq-said no' }, h('b', {}, 'Missing: '), c.missing || 'not covered')]
                : h('p', { class: 'cq-said' }, 'The model gave no answer for this one.'),
            ps.length && isOpen ? h('div', { class: 'dr-parts' }, ps.map(p => h('span', { class: 'dr-part ' + cls(p) }, mark(p), h('span', {}, p.text, h('small', {}, said(p)))))) : null),
          h('span', { class: 'cq-pill ' + cls(c) }, c.covered === true ? 'answered' : ps.length ? `${done} of ${ps.length} parts` : c.covered === false ? 'open' : 'no answer'),
          ps.length ? h('button', { class: 'dr-qmore', type: 'button', 'aria-expanded': String(isOpen), title: isOpen ? 'Hide the parts' : 'Show the parts', onclick: e => { e.stopPropagation(); flip(); } }, isOpen ? '▾' : '▸') : h('span', {}));
      }))) : null;
    if (covCard) { covCard.open = w.showCov; covCard.addEventListener('toggle', () => { w.showCov = covCard.open; }); }
    const c = byId.get(w.sel);
    let detail;
    if (c) {
      const name = h('input', { type: 'text', value: c.name, spellcheck: 'false', 'aria-label': 'Name of the concept' });
      name.addEventListener('change', () => { c.name = name.value.trim() || c.name; again(); });
      const meaning = h('textarea', { rows: '4', spellcheck: 'true', 'aria-label': 'What it means' }); meaning.value = c.definition;
      meaning.addEventListener('change', () => { c.definition = meaning.value.trim(); c.origin = 'person'; again(); });
      const under = h('select', { 'aria-label': 'A sort of' }, h('option', { value: '' }, `directly under ${nameOf(c.kind)}`),
        ...w.concepts.filter(x => x.kind === c.kind && x.id !== c.id && x.on && !x.individual).map(x => h('option', { value: x.id }, x.name)));
      under.value = c.parent && byId.get(c.parent) && byId.get(c.parent).on ? c.parent : '';
      under.addEventListener('change', () => {
        let at = under.value, ring = false;
        for (let i = 0; i < 200 && at; i++) { if (at === c.id) { ring = true; break; } at = (byId.get(at) || {}).parent; }
        if (ring) { toast('That would put it under itself.', true); under.value = c.parent || ''; return; }
        c.parent = under.value || null; again();
      });
      const kindSel = h('select', { 'aria-label': 'Kind' }, liveKinds.map(k => h('option', { value: k.was }, k.name)));
      kindSel.value = c.kind;
      kindSel.addEventListener('change', () => { c.kind = kindSel.value; c.parent = null; for (const x of w.concepts) if (x.parent === c.id) x.parent = null; again(); });
      const asSel = h('select', { 'aria-label': 'Written as' }, h('option', { value: 'class' }, 'Class (a sort of thing)'), h('option', { value: 'ind' }, 'Individual (one particular thing)'));
      asSel.value = c.individual ? 'ind' : 'class';
      asSel.addEventListener('change', () => { c.individual = asSel.value === 'ind'; if (c.individual) for (const x of w.concepts) if (x.parent === c.id) x.parent = null; again(); });
      const up = parentName(c) || nameOf(c.kind);
      detail = h('section', { class: 'dr-scard dr-detail' },
        h('h3', {}, 'The concept', badge(c)),
        h('label', {}, h('span', {}, 'Name'), name), h('label', {}, h('span', {}, 'Meaning'), meaning),
        h('div', { class: 'df-two' }, h('label', {}, h('span', {}, 'Kind'), kindSel), h('label', {}, h('span', {}, c.individual ? 'One of' : 'A sort of'), under)),
        h('label', {}, h('span', {}, 'Written as'), asSel),
        h('p', { class: 'dr-infile' }, h('b', {}, 'In the file: '), h('code', {}, c.individual ? `a owl:NamedIndividual , ${up}` : `a owl:Class ; rdfs:subClassOf ${up}`)),
        (c.evidence || []).length ? h('div', { class: 'df-ev' }, h('span', {}, 'It rests on'), c.evidence.map(e => h('blockquote', {}, e.text, e.file ? h('cite', {}, e.file) : null))) : null,
        (c.also || []).length ? h('p', { class: 'dr-note' }, 'Also written: ' + c.also.join(', ')) : null);
    } else detail = h('section', { class: 'dr-scard dr-detail dr-nosel' }, h('h3', {}, 'The concept'), h('p', { class: 'dr-note' }, 'Click a concept to see the sentences it rests on, and to change its name, meaning or place.'));

    const file = h('input', { type: 'text', value: w.file, spellcheck: 'false', 'aria-label': 'Name of the file' });
    file.addEventListener('change', () => { w.file = file.value.trim(); });
    const ns = h('input', { type: 'text', value: w.namespace, spellcheck: 'false', placeholder: 'https://example.org/ontology#', 'aria-label': 'Address of the ontology' });
    ns.addEventListener('change', () => { w.namespace = ns.value.trim(); });
    const voc = h('input', { type: 'checkbox' }); voc.checked = w.vocabulary; voc.addEventListener('change', () => { w.vocabulary = voc.checked; });
    // which vocabulary file the terms go to: one that is there, or a new one under a name the person types
    const VF = R.vocabFiles ? R.vocabFiles() : { file: 'vocabulary.ttl', files: ['vocabulary.ttl'] };
    const NEWF = '\u0000new';
    if (VF.none && w.vocabNew == null) w.vocabNew = '';      // no vocabulary file has a name yet: the person gives one here
    if (w.vocabFile == null) w.vocabFile = VF.file;
    const vsel = h('select', { 'aria-label': 'Vocabulary file' }, VF.none ? null : VF.files.map(n => h('option', { value: n }, n)), h('option', { value: NEWF }, '+ New vocabulary file…'));
    vsel.value = w.vocabNew != null ? NEWF : (VF.files.includes(w.vocabFile) ? w.vocabFile : VF.file);
    const vnew = h('input', { type: 'text', value: w.vocabNew || '', spellcheck: 'false', placeholder: 'Name of the new file', 'aria-label': 'Name of the new vocabulary file', hidden: w.vocabNew != null ? null : '' });
    vsel.addEventListener('change', () => { if (vsel.value === NEWF) { w.vocabNew = w.vocabNew || ''; vnew.hidden = false; vnew.focus(); } else { w.vocabNew = null; w.vocabFile = vsel.value; vnew.hidden = true; } });
    vnew.addEventListener('input', () => { w.vocabNew = vnew.value; });
    const vwhere = h('label', { class: 'dr-vfile', hidden: w.vocabulary ? null : '' }, h('span', {}, 'Vocabulary file'), h('span', { class: 'dr-vrow' }, vsel, vnew));
    voc.addEventListener('change', () => { vwhere.hidden = !voc.checked; });
    const drafted = kept.filter(x => x.origin !== 'document' && x.origin !== 'person').length;
    const payload = () => ({ file: w.file || 'base-ontology.ttl', namespace: w.namespace, field: w.field, vocabulary: w.vocabulary, vocabularyFile: w.vocabNew != null ? w.vocabNew.trim() : w.vocabFile,
      kinds: liveKinds.map(k => ({ name: k.name, about: k.about })),
      concepts: kept.map(x => ({ id: x.id, name: x.name, kind: nameOf(x.kind), definition: x.definition, origin: x.origin === 'person' ? 'document' : x.origin, also: x.also, files: x.files, individual: !!x.individual,
        parent: x.parent && byId.get(x.parent) && byId.get(x.parent).on && kindNow(byId.get(x.parent)) ? x.parent : null })),
      relations: rels.map(r => ({ name: r.name, from: nameOf(r.from), to: nameOf(r.to), meaning: r.meaning, evidence: r.evidence, question: r.question || '' })),
      attributes: attrs.map(a => ({ name: a.name, of: nameOf(a.of), type: a.type, meaning: a.meaning, question: a.question || '' })),
      questions: w.questions || [] });
    const peek = h('button', { class: 'btn', type: 'button', title: 'The Turtle that Write would put into the file' }, 'Preview Turtle');
    peek.disabled = !kept.length;
    peek.addEventListener('click', async () => {
      try {
        const got = await send('/api/draft/preview', 'POST', payload());
        put(dlg, h('div', { class: 'body df' }, h('h2', {}, got.file),
          h('p', { class: 'chg-note' }, `What Write would put into the file: ${count(got.kinds + got.concepts, 'class', 'classes')}` + (got.individuals ? `, ${count(got.individuals, 'individual')}` : '') + (got.relations ? `, ${count(got.relations, 'object property', 'object properties')}` : '') + (got.attributes ? `, ${count(got.attributes, 'datatype property', 'datatype properties')}` : '') + '. Nothing is written yet.'),
          h('pre', { class: 'dr-ttl' }, got.turtle),
          h('div', { class: 'foot' }, h('button', { class: 'btn', type: 'button', onclick: async e => { try { await navigator.clipboard.writeText(got.turtle); e.target.textContent = 'Copied'; } catch (_) { toast('Could not copy.', true); } } }, 'Copy'),
            h('button', { class: 'btn primary', type: 'button', onclick: () => dlg.close() }, 'Close'))));
        if (!dlg.open) dlg.showModal();
      } catch (e) { toast(e.message, true); }
    });
    const write = h('button', { class: 'btn primary', type: 'button' }, `Write ${count(kept.length, 'concept')}`);
    write.disabled = !kept.length;
    write.addEventListener('click', async () => {
      if (!allowed()) return;
      if (w.vocabulary && w.vocabNew != null && !w.vocabNew.trim()) { toast('Give the new vocabulary file a name.', true); vnew.focus(); return; }
      write.disabled = true; write.textContent = 'Writing…';
      try {
        const out = await send('/api/draft/write', 'POST', payload());
        toast(`Wrote ${out.where || out.file}: ${count(out.kinds, 'kind')}, ${count(out.concepts, 'concept')}` + (out.individuals ? `, ${count(out.individuals, 'individual')}` : '') + (out.relations ? `, ${count(out.relations, 'relation')}` : '') + (out.attributes ? `, ${count(out.attributes, 'attribute')}` : '') + (out.terms ? `; ${count(out.terms, 'term')} added to the vocabulary` : '') + (out.questions ? `. Its ${count(out.questions, 'question')} are under Competency questions` : '') + '.');
        work = null; view = null; files = []; field = ''; asked = ''; clearInterval(timer);
        try { localStorage.removeItem('ontodesk.draft.field'); localStorage.removeItem('ontodesk.draft.questions'); } catch (_) { /* nothing kept */ }
        await refresh();
        if (typeof refreshFiles === 'function') await refreshFiles();
        if (out.id && typeof viewFiles === 'function') { await viewFiles([out.id]); if (R.stage) R.stage('onto'); }
        if (R.askStage) R.askStage();
        if (R.refreshShell) R.refreshShell();
        if (here()) show();
      } catch (e) { paintReview(e.message); }
    });
    put(page, h('div', { class: 'vocab dr dr-review' },
      head('The draft of the base ontology',
        `${count(kept.length, 'concept')} in ${count(liveKinds.length, 'kind')}` + (rels.length ? `, ${count(rels.length, 'relation')}` : '') + (attrs.length ? `, ${count(attrs.length, 'attribute')}` : '') + `, from ${count((w.files || []).length, 'file')}.`
        + (drafted ? ` ${drafted} ${drafted === 1 ? 'meaning was' : 'meanings were'} written by the model: check them.` : ''),
        h('button', { class: 'btn', type: 'button', onclick: openClearAll }, 'Clear all…'), h('button', { class: 'btn', type: 'button', onclick: () => begin() }, 'Other documents…')),
      w.partial ? h('p', { class: 'as-partly' }, h('b', {}, 'The model is still working. '), 'This is what is there so far; the tree and the relations follow.') : null,
      w.fieldGuessed && w.field ? h('p', { class: 'dr-took' }, h('b', {}, 'The model took the documents to be about: '), w.field) : null,
      // a draft that is poorer than it should be because of the model: said plainly, with what the model left unanswered
      st && st.weak && st.weak.length && !w.partial ? h('p', { class: 'dr-need', role: 'alert' }, h('b', {}, 'This draft is weak because of the model. '),
        `With ${st.model || 'this model'}, ${st.weak.join('; ')}. `, 'Draft again with a stronger model. ',
        R.assistant ? h('button', { class: 'btn link', type: 'button', onclick: () => R.assistant.open() }, 'Change the model') : null) : null,
      st && st.trouble && !w.partial ? h('p', { class: 'as-partly' }, st.trouble) : null,
      covCard,
      h('div', { class: 'dr-split' }, h('div', { class: 'dr-tree' }, groups, relRows, attrRows), h('aside', { class: 'dr-side' }, detail)),
      error ? h('p', { class: 'err' }, error) : null,
      h('div', { class: 'dr-bar' },
        h('label', {}, h('span', {}, 'File'), file), h('label', { class: 'dr-ns' }, h('span', {}, 'Address of the ontology (optional)'), ns),
        h('label', { class: 'dr-voc' }, voc, h('span', {}, 'Also add to the vocabulary')), vwhere,
        h('span', { class: 'dr-sp' }), h('span', { class: 'dr-note' }, 'Untick what is wrong.'), peek, write)));
  }

  // ---------- going through a vocabulary that is there: which terms are concepts, which only wording ----------
  let cu = null, cuTimer = null;
  async function openCleanup() {
    try { cu = await api('/api/draft/cleanup'); } catch (_) { cu = { status: 'none', rows: [] }; }
    paintCleanup();
    if (cu.running) watchCleanup();
    if (!dlg.open) dlg.showModal();
  }
  R.vocabCleanup = openCleanup;
  function watchCleanup() {
    clearInterval(cuTimer);
    cuTimer = setInterval(async () => {
      try { cu = await api('/api/draft/cleanup'); } catch (_) { clearInterval(cuTimer); return; }
      if (!cu.running) clearInterval(cuTimer);
      if (dlg.open) paintCleanup();
    }, 1500);
  }
  const unticked = new Set();
  function paintCleanup(error) {
    const A = R.assistant, on = !!(A && A.ready && A.ready());
    const about = h('textarea', { rows: '2', spellcheck: 'true', placeholder: 'What the vocabulary is about, in a sentence or two.' }); about.value = field;
    about.addEventListener('input', () => { field = about.value; });
    const go = h('button', { class: 'btn' + (cu.rows && cu.rows.length ? '' : ' primary'), type: 'button' }, cu.rows && cu.rows.length ? 'Go through it again' : 'Go through the vocabulary');
    go.disabled = !on || cu.running;
    go.addEventListener('click', async () => {
      if (!allowed()) return;
      if (about.value.trim().length < 8) { paintCleanup('Say in a sentence or two what the vocabulary is about.'); return; }
      try { localStorage.setItem('ontodesk.draft.field', about.value.trim()); } catch (_) { /* not kept */ }
      try { cu = await send('/api/draft/cleanup', 'POST', { field: about.value.trim() }); unticked.clear(); watchCleanup(); paintCleanup(); } catch (e) { paintCleanup(e.message); }
    });
    const not = (cu.rows || []).filter(r => r.concept === false), unsure = (cu.rows || []).filter(r => r.concept == null), yes = (cu.rows || []).filter(r => r.concept === true);
    const chosen = not.filter(r => !unticked.has(r.iri));
    const remove = h('button', { class: 'btn vc-del', type: 'button' }, `Remove ${count(chosen.length, 'term')}`);
    remove.disabled = !chosen.length;
    let armedAt = 0;
    remove.addEventListener('click', async () => {
      if (!allowed()) return;
      if (Date.now() - armedAt > 4000) { armedAt = Date.now(); remove.textContent = `Really remove ${chosen.length}?`; remove.classList.add('armed'); return; }
      try {
        const r = await send('/api/vocab/remove', 'POST', { iris: chosen.map(x => x.iri) });
        toast(`Removed ${count(r.removed, 'term')}.`);
        cu = await api('/api/draft/cleanup'); paintCleanup();
        if (R.vocabStage) R.vocabStage(); if (R.refreshShell) R.refreshShell();
      } catch (e) { paintCleanup(e.message); }
    });
    put(dlg, h('div', { class: 'body df' }, h('h2', {}, 'Clean up the vocabulary'),
      h('p', { class: 'chg-note' }, 'The model goes through every term and says whether it is a concept of your field or only wording that stood in a document. You see its list and decide what goes.'),
      h('label', { class: 'df-field' }, h('span', {}, 'What the vocabulary is about'), about),
      !on ? h('p', { class: 'as-out' }, h('b', {}, 'This needs the assistant. '), h('button', { class: 'btn link', type: 'button', onclick: () => { dlg.close(); if (A) A.open(); } }, 'Set up the assistant')) : null,
      cu.running ? [h('div', { class: 'as-progress' }, h('span', { style: `width:${cu.percent || 0}%` })),
        h('p', { class: 'dt-muted' }, `Going through ${count(cu.total || 0, 'term')}` + (cu.questions ? ` · ${cu.questionsDone || 0} of ${count(cu.questions, 'question')} back` : '') + '.' + (cu.trouble ? ' ' + cu.trouble : ''))] : null,
      cu.status === 'failed' ? h('p', { class: 'err' }, cu.error) : null,
      error ? h('p', { class: 'err' }, error) : null,
      (cu.rows || []).length && !cu.running ? [
        h('p', {}, h('b', {}, `${count(not.length, 'term')} of ${cu.rows.length} look like no concept. `), `${yes.length} are concepts` + (unsure.length ? `; ${unsure.length} got no answer and stay` : '') + '. Untick what you want to keep.'),
        h('div', { class: 'df-list df-clean' }, not.map(r => {
          const t = h('input', { type: 'checkbox' }); t.checked = !unticked.has(r.iri);
          t.addEventListener('change', () => { if (t.checked) unticked.delete(r.iri); else unticked.add(r.iri); paintCleanup(); });
          return h('label', { class: 'df-crow' }, t, h('strong', {}, r.label), h('span', { class: 'df-def' }, r.why || 'no concept of the field'),
            r.status !== 'draft' ? h('span', { class: 'badge warn', title: 'A person set this status' }, r.status) : h('span', {}));
        }))] : null,
      h('div', { class: 'foot' }, h('span', { class: 'left' }, go), h('button', { class: 'btn', type: 'button', onclick: () => dlg.close() }, 'Close'), (cu.rows || []).length && !cu.running ? remove : null)));
  }

  refresh().then(() => { if (st && st.running) watch(); if (R.stageNow && R.stageNow() === 'draft') show(); else if (R.refreshShell) R.refreshShell(); });
}

if (window.OntoDesk && window.OntoDesk.ready) startDraft(); else document.addEventListener('ontodesk-ready', startDraft, { once: true });
})();
