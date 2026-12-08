/* The Publish stage: is it ready, what goes out, and the package itself. One zip with the vocabulary, the ontology
   files, the mappings, the loaded data if wanted, and a page to read. Every package is noted in the workspace. */
(function () {
'use strict';

function startPublish() {
  const R = window.OntoDesk;
  const put = (el, ...kids) => el.replaceChildren(...kids.flat().filter(k => k != null && k !== false));
  const page = $('#pubPage');
  const allowed = () => !R.guardEdit || R.guardEdit();
  const count = (n, one, many) => `${Number(n).toLocaleString()} ${n === 1 ? one : many || one + 's'}`;
  const size = n => (n >= 1048576 ? (n / 1048576).toFixed(1) + ' MB' : n >= 1024 ? Math.round(n / 1024) + ' KB' : n + ' bytes');
  const when = iso => { try { return new Date(iso).toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' }); } catch (_) { return iso; } };
  // what the person set on this page; kept while the app is open, so that a look at another stage does not lose it
  const form = { version: null, notes: '', parts: { vocabulary: true, mappings: true, data: false, documentation: true }, files: null, tag: false, folder: '', show: { points: false, files: false, more: false } };
  try { form.folder = localStorage.getItem('ontodesk.publish.folder') || ''; } catch (_) { /* nothing kept */ }
  let got = null, facts = null;

  async function show() {
    try { [got, facts] = await Promise.all([api('/api/publish'), R.facts ? R.facts(true) : null]); }
    catch (e) { put(page, h('div', { class: 'vocab pb out' }, h('div', { class: 'vt-head' }, h('div', {}, h('h1', {}, 'Publish'))), h('p', { class: 'err' }, e.message))); return; }
    if (form.version === null) form.version = got.suggested;
    if (form.files === null) form.files = new Set(got.ontology.map(f => f.id));
    form.files = new Set([...form.files].filter(id => got.ontology.some(f => f.id === id)));
    paint();
  }
  R.publishStage = show;

  // ---------- is it ready: read from the other stages; it tells, it does not block ----------
  function checks() {
    const f = facts || {}, out = [];
    const line = (state, text, where, go) => out.push({ state, text, where, go });
    const v = got.vocabulary;
    if (v.terms) {
      const drafts = f.drafts || 0;
      if (drafts) line('warn', `${count(drafts, 'term is still a draft', 'terms are still drafts')}`, 'Vocabulary', () => R.stage('vocab'));
      if (f.undefinedTerms) line('warn', `${count(f.undefinedTerms, 'term has', 'terms have')} no definition`, 'Vocabulary', () => R.stage('vocab'));
      if (!drafts && !f.undefinedTerms) line('ok', `All ${count(v.terms, 'term')} are reviewed or approved, each with a definition`, 'Vocabulary');
      if (f.proposals) line('warn', `${count(f.proposals, 'term has', 'terms have')} a proposed place in the tree that nobody looked at`, 'Taxonomy', () => R.stage('tax'));
      else if (v.terms - v.placed) line('note', `${count(v.terms - v.placed, 'term is', 'terms are')} not placed in a tree`, 'Taxonomy', () => R.stage('tax'));
      else line('ok', 'Every term has its place in a tree', 'Taxonomy');
    } else line('note', 'There are no terms. The package goes out without a vocabulary.', 'Vocabulary', () => R.stage('vocab'));
    const unsaved = got.ontology.filter(x => x.unsaved);
    if (!got.ontology.length) line('warn', 'There is no ontology file in the workspace', 'Ontology', () => R.stage('onto'));
    else if (unsaved.length) line('warn', `${count(unsaved.length, 'file has', 'files have')} unsaved changes: the package takes them as saved`, 'Ontology', () => R.stage('onto'));
    else line('ok', `${count(got.ontology.length, 'ontology file')}, all saved`, 'Ontology');
    const q = f.quality;
    if (got.ontology.length) {
      if (!q) line('note', 'The files are not checked. Open them and look at Check.', 'Check', () => R.stage('check'));
      else if (q.error) line('bad', `${count(q.error, 'error')} in the open files`, 'Check', () => R.stage('check'));
      else if (q.warning) line('warn', `${count(q.warning, 'warning')} in the open files`, 'Check', () => R.stage('check'));
      else line('ok', 'No issues in the open files', 'Check');
    }
    if (got.mappings) {
      if (f.notLoaded) line('warn', `${count(f.notLoaded, 'mapping is', 'mappings are')} not loaded`, 'Mapping', () => R.stage('map'));
      else line('ok', `All ${count(got.mappings, 'mapping')} are loaded`, 'Mapping');
    }
    if (got.git) {
      if (got.git.changed) line('warn', `${count(got.git.changed, 'file is', 'files are')} changed and not committed`, 'Git', () => $('#gitBtn').click());
      else line('ok', 'Everything is committed', 'Git');
    }
    return out;
  }

  const body = () => ({ version: form.version.trim(), notes: form.notes, tag: !!(got.git && form.tag),
    parts: { vocabulary: form.parts.vocabulary && got.vocabulary.terms > 0, ontology: [...form.files], mappings: form.parts.mappings && got.mappings > 0, data: form.parts.data && got.data.instances > 0, documentation: form.parts.documentation } });

  function paint() {
    const list = checks(), open = list.filter(c => c.state === 'warn' || c.state === 'bad');
    const MARK = { ok: '✓', warn: '!', bad: '!', note: '·' };
    // a part that folds: what is open is kept, so that a tick elsewhere does not close it
    const fold = (key, cls, summary, ...kids) => { const d = h('details', { class: 'pb-fold ' + cls }, h('summary', {}, summary), ...kids); d.open = form.show[key]; d.addEventListener('toggle', () => { form.show[key] = d.open; }); return d; };
    // what other stages still have open: one quiet line, the list on request; it never blocks
    const shown = list.filter(c => c.state !== 'ok');
    const points = !open.length ? h('p', { class: 'pb-fine' }, h('i', { 'aria-hidden': 'true' }, '✓'), 'Nothing is open in the other stages.')
      : fold('points', 'pb-points', [h('span', { class: 'pb-dot' }), `${count(open.length, 'thing is', 'things are')} still open in other stages`, h('span', { class: 'pb-hint' }, 'You can publish anyway')],
        h('div', { class: 'pb-rows' }, shown.map(c => h('div', { class: 'pb-check ' + c.state }, h('i', { 'aria-hidden': 'true' }, MARK[c.state]), h('span', { class: 'pb-ctext' }, c.text), h('span', { class: 'pb-where' }, c.where),
          c.go ? h('button', { class: 'btn link', type: 'button', onclick: c.go }, 'Open') : h('span', {})))));

    // ---- in the package: one short line each
    const tick = (on, set, off) => { const t = h('input', { type: 'checkbox' }); t.checked = on && !off; t.disabled = !!off; t.addEventListener('change', () => { set(t.checked); paint(); }); return t; };
    const row = (box, title, detail, act, off) => h('div', { class: 'pb-part' + (off ? ' off' : '') }, h('label', {}, box, h('strong', {}, title)), h('span', { class: 'pb-det' }, detail), act || h('span', {}));
    const part = (key, title, detail, off, act) => row(tick(form.parts[key], v => { form.parts[key] = v; }, off), title, detail, act, off);
    const v = got.vocabulary, nf = got.ontology.length, picked = form.files.size;
    const link = (text, fn, title) => h('button', { class: 'btn link', type: 'button', title: title || null, onclick: fn }, text);
    const fileList = nf && form.show.files ? h('div', { class: 'pb-flist' }, got.ontology.map(f => h('label', { class: 'pb-file' }, tick(form.files.has(f.id), on => { if (on) form.files.add(f.id); else form.files.delete(f.id); }), h('code', {}, f.name), h('span', {}, size(f.size) + (f.unsaved ? ' · without unsaved changes' : ''))))) : null;
    const preview = link('Preview', () => look(), 'Opens the page as it would go into the package. Nothing is published.');
    preview.disabled = !form.parts.documentation;
    const what = h('div', { class: 'pb-card' },
      h('div', { class: 'pb-chead' }, h('strong', {}, 'In the package')),
      h('div', { class: 'pb-rows' },
        part('documentation', 'Documentation page', 'Terms, trees, classes and properties. Opens in any browser.', false, preview),
        part('vocabulary', 'Vocabulary', v.terms ? `${count(v.terms, 'term')} · SKOS and Excel` : 'No terms yet', !v.terms),
        row(tick(picked > 0, on => { form.files = new Set(on ? got.ontology.map(f => f.id) : []); }, !nf), 'Ontology', nf ? (picked === nf ? count(nf, 'file') : `${picked} of ${count(nf, 'file')}`) : 'No ontology file yet',
          nf > 1 ? link(form.show.files ? 'Hide' : 'Choose', () => { form.show.files = !form.show.files; paint(); }) : null, !nf),
        fileList,
        part('mappings', 'Mappings', got.mappings ? `${count(got.mappings, 'mapping')} · R2RML` : 'No mappings yet', !got.mappings),
        part('data', 'Loaded data', got.data.instances ? `${count(got.data.instances, 'instance')} · can be large` : 'Nothing is loaded', !got.data.instances)));

    // ---- the package
    const version = h('input', { type: 'text', value: form.version, spellcheck: 'false', autocomplete: 'off', 'aria-label': 'Version' });
    const zipName = h('span', { class: 'pb-name' }, `${got.name}-${form.version || '…'}.zip`);
    version.addEventListener('input', () => { form.version = version.value; zipName.textContent = `${got.name}-${form.version.trim() || '…'}.zip`; });
    const notes = h('textarea', { rows: '2', placeholder: 'What changed, in a few words', 'aria-label': 'Notes' }); notes.value = form.notes;
    notes.addEventListener('input', () => { form.notes = notes.value; });
    const err = h('div', { class: 'err', role: 'alert' });
    const nothing = !body().parts.vocabulary && !body().parts.ontology.length && !body().parts.mappings && !body().parts.data;
    const down = h('button', { class: 'btn primary', type: 'button' }, 'Download package');
    down.disabled = nothing;
    const say = e => { if (e.code === 'exists' && form.folder) put(err, e.message + ' ', h('button', { class: 'btn link', type: 'button', onclick: () => save(true) }, 'Replace it')); else err.textContent = e.message; };
    down.addEventListener('click', async () => {
      if (!allowed()) return;
      err.textContent = ''; down.disabled = true;
      try {
        const res = await fetch('/api/publish', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-OntoDesk': '1' }, body: JSON.stringify(body()) });
        if (!res.ok) { let m = res.statusText, code = ''; try { const j = await res.json(); m = j.detail || m; code = j.code || ''; } catch (_) { /* not JSON */ } const e = new Error(m); e.code = code; throw e; }
        const name = decodeURIComponent((/filename\*=UTF-8''([^;]+)/.exec(res.headers.get('content-disposition') || '') || [])[1] || `${got.name}-${form.version}.zip`);
        const url = URL.createObjectURL(await res.blob());
        const a = h('a', { href: url, download: name }); document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 2000);
        const tag = res.headers.get('x-ontodesk-tag');
        toast(`Published ${form.version}` + (tag ? `, tagged ${tag}` : '') + '.');
        form.version = null; form.notes = ''; form.tag = false;
        if (R.refreshShell) R.refreshShell();
        await show();
      } catch (e) { say(e); down.disabled = false; }
    });
    async function save(replace) {
      if (!allowed()) return;
      err.textContent = '';
      try {
        const r = await api('/api/publish/save', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ...body(), folder: form.folder.trim(), replace: !!replace }) });
        try { localStorage.setItem('ontodesk.publish.folder', form.folder.trim()); } catch (_) { /* not kept */ }
        toast(`Published ${r.version}: saved ${r.name}.`);
        form.version = null; form.notes = ''; form.tag = false;
        if (R.refreshShell) R.refreshShell();
        await show();
      } catch (e) { say(e); }
    }
    async function look() {
      err.textContent = '';
      const tab = window.open('', '_blank');      // opened at the click, so that the browser lets it through; filled when the page is there
      try {
        const res = await fetch('/api/publish/preview', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-OntoDesk': '1' }, body: JSON.stringify(body()) });
        if (!res.ok) { let m = res.statusText; try { m = (await res.json()).detail || m; } catch (_) { /* not JSON */ } throw new Error(m); }
        const url = URL.createObjectURL(new Blob([await res.text()], { type: 'text/html' }));
        if (tab) tab.location = url; else window.location.assign(url);
      } catch (e) { if (tab) tab.close(); err.textContent = e.message; }
    }
    const local = typeof LOCAL_FILES !== 'undefined' && LOCAL_FILES;
    const folder = h('input', { type: 'text', value: form.folder, placeholder: 'A folder on this computer', spellcheck: 'false', 'aria-label': 'Folder to save in' });
    folder.addEventListener('input', () => { form.folder = folder.value; });
    const tagRow = got.git ? (() => {
      const t = h('input', { type: 'checkbox' }); t.checked = form.tag && !got.git.changed; t.disabled = !!got.git.changed;
      t.addEventListener('change', () => { form.tag = t.checked; });
      return h('label', { class: 'pb-tag' + (got.git.changed ? ' off' : '') }, t, h('span', {}, 'Also mark this version in Git (a tag)',
        got.git.changed ? h('small', {}, 'Commit your changes first.') : null));
    })() : null;
    const make = h('div', { class: 'pb-card pb-hero' },
      h('div', { class: 'pb-form' },
        h('div', { class: 'pb-line' }, h('label', { class: 'pb-field pb-ver' }, h('span', {}, 'Version'), version), h('label', { class: 'pb-field pb-notes' }, h('span', {}, 'Notes (optional)'), notes)),
        h('div', { class: 'pb-acts' }, down, zipName),
        nothing ? h('p', { class: 'pb-foot' }, 'Tick something below first.') : null, err));
    const more = got.git || local ? fold('more', 'pb-more', 'More options',
      h('div', { class: 'pb-form' }, tagRow,
        local ? h('div', { class: 'pb-save' }, h('span', { class: 'vd-label' }, 'Save in a folder instead'), folder,
          h('button', { class: 'btn', type: 'button', onclick: async () => { const pth = await R.pickPath({ folder: true, title: 'Folder to save the package in' }); if (pth) { form.folder = pth; folder.value = pth; } } }, 'Browse…'),
          h('button', { class: 'btn', type: 'button', onclick: () => save(false) }, 'Save')) : null)) : null;

    // ---- what was published before
    const past = h('div', { class: 'pb-card pb-past' },
      h('div', { class: 'pb-chead' }, h('strong', {}, 'Published before'), h('span', { class: 'pb-n' }, String(got.history.length))),
      got.history.length ? h('div', { class: 'pb-hist' }, got.history.map(x => h('div', { class: 'pb-ver-row' },
        h('div', { class: 'pb-vline' }, h('strong', {}, x.version), x.tag ? h('span', { class: 'ftag', title: 'Marked in Git with this tag' }, x.tag) : null, h('time', {}, when(x.published))),
        x.notes ? h('p', {}, x.notes) : null,
        h('span', { class: 'pb-vnums' }, [x.counts.terms ? count(x.counts.terms, 'term') : '', x.counts.ontologyFiles ? count(x.counts.ontologyFiles, 'ontology file') : '', x.counts.mappings ? count(x.counts.mappings, 'mapping') : '',
          x.counts.instances ? count(x.counts.instances, 'instance') : ''].filter(Boolean).join(' · ') || `${x.files} files`),
        x.where && x.where !== 'downloaded' ? h('code', { class: 'pb-path', title: x.where }, x.where) : null)))
        : h('p', { class: 'pb-empty' }, 'Nothing yet. Every version you publish is listed here.'));

    put(page, h('div', { class: 'vocab pb out' },
      h('div', { class: 'vt-head' }, h('div', {}, h('h1', {}, 'Publish'), h('p', {}, 'One zip file with your vocabulary, ontology, mappings and a documentation page.'))),
      h('div', { class: 'pb-split' }, h('div', { class: 'pb-main' }, make, what, points, more), past)));
  }

  if (R.stageNow && R.stageNow() === 'pub') show();
}

if (window.OntoDesk && window.OntoDesk.ready) startPublish(); else document.addEventListener('ontodesk-ready', startPublish, { once: true });
})();
