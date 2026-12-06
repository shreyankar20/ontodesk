/* The shell of OntoDesk: the stages of the pipeline down the left, one working area per stage, and Home, which
   says where each stage stands. Stages that are not built yet say what they will do. */
(function () {
'use strict';

function startShell() {
  const R = window.OntoDesk;
  const STAGES = ['home', 'vocab', 'tax', 'onto', 'rules', 'map', 'data', 'check', 'pub'];
  const NAME = { home: 'Home', vocab: 'Vocabulary', tax: 'Taxonomy', onto: 'Ontology', rules: 'Rules', map: 'Mapping', data: 'Data', check: 'Check', pub: 'Publish' };
  const tabs = [...document.querySelectorAll('#rail [role=tab]')];
  const count = (n, word) => `${Number(n).toLocaleString()} ${word}${n === 1 ? '' : 's'}`;
  let now = null, needFit = false, openWanted = false;

  function stage(name, opts = {}) {
    if (!STAGES.includes(name)) name = 'home';
    const was = now;
    now = name;
    for (const s of document.querySelectorAll('#stages > .stage')) s.hidden = s.dataset.stage !== name;
    tabs.forEach(b => { const on = b.dataset.stage === name; b.setAttribute('aria-selected', String(on)); b.tabIndex = on ? 0 : -1; });
    try { localStorage.setItem('ontodesk.stage', name); } catch (_) { /* no storage: the app opens on Home */ }
    if (was !== name) for (const f of R.hooks.stage || []) { try { f(name, was); } catch (_) { /* one add-on must not stop the switch */ } }
    if (name === 'onto' && typeof network !== 'undefined' && network) { network.redraw(); if (needFit) { needFit = false; network.fit(); } }
    if (name === 'home') paintHome();
    if ((name === 'map' || name === 'data') && !opts.quiet && R.dataStage) R.dataStage(name);
    if (name === 'check' && S && !S.quality && !S.qualityLoading) loadQuality();
    if (name === 'pub') paintPublish();
    $('#railNow').textContent = NAME[name];
    refreshRail();
  }
  R.stage = stage;
  R.stageNow = () => now;
  // the Check page with no file open: one message and a way to open a file, nothing else
  const syncCheck = () => $('#qualityPane').classList.toggle('nofile', !R.state || !R.state());
  R.hooks.view.push(syncCheck); R.hooks.close.push(() => setTimeout(syncCheck, 0));
  R.hooks.stage.push(name => { if (name === 'check') syncCheck(); });
  $('#qOpen').addEventListener('click', e => { e.stopPropagation(); $('#filesBtn').click(); });      // a click that reaches the page closes the Files panel again

  tabs.forEach((b, i) => {
    b.addEventListener('click', () => stage(b.dataset.stage));
    b.addEventListener('keydown', e => {
      const d = e.key === 'ArrowDown' || e.key === 'ArrowRight' ? 1 : e.key === 'ArrowUp' || e.key === 'ArrowLeft' ? -1 : 0;
      if (!d) return;
      e.preventDefault();
      const n = tabs[(i + d + tabs.length) % tabs.length];
      n.focus(); stage(n.dataset.stage);
    });
  });

  // the list of stages has two states: open with names, or collapsed to icons. It never goes away.
  const RAIL = ['open', 'icons'];
  function setRail(mode) {
    if (!RAIL.includes(mode)) mode = 'icons';        // "hidden" of an earlier version
    $('#shell').dataset.rail = mode;
    $('#railNow').hidden = true;
    $('#railBtn').setAttribute('aria-expanded', String(mode === 'open'));
    $('#railBtn').title = mode === 'open' ? 'Collapse the list of stages to icons' : 'Expand the list of stages';
    try { localStorage.setItem('ontodesk.rail', mode); } catch (_) { /* no storage: it is open next time */ }
    if (now === 'onto' && typeof network !== 'undefined' && network) network.redraw();
  }
  $('#railBtn').addEventListener('click', () => setRail($('#shell').dataset.rail === 'open' ? 'icons' : 'open'));
  let railMode = 'open';
  try { const v = localStorage.getItem('ontodesk.rail'); railMode = v === '0' ? 'icons' : v === '1' ? 'open' : v || 'open'; } catch (_) { /* no storage */ }
  setRail(railMode);

  // what the graph shows: one button, the options in a small panel under it
  const viewBtn = $('#viewBtn'), viewPop = $('#viewPop');
  const setView = open => { viewPop.hidden = !open; viewBtn.setAttribute('aria-expanded', String(open)); };
  viewBtn.addEventListener('click', e => { e.stopPropagation(); setView(viewPop.hidden); });
  document.addEventListener('click', e => { if (!viewPop.hidden && !e.target.closest('.view-wrap')) setView(false); });
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && !viewPop.hidden) { setView(false); viewBtn.focus(); } });

  // ---------- what the app knows about each stage ----------
  let facts = null, factsAt = 0;
  async function gather(force) {
    if (!force && facts && Date.now() - factsAt < 3000) return facts;
    const get = path => api(path).catch(() => null);
    const [files, maps, sum, git, voc] = await Promise.all([get('/api/files'), get('/api/data/mappings'), get('/api/data/summary'), get('/api/git'), get('/api/vocab')]);
    const kinds = { class: 0, property: 0, individual: 0 };
    if (S) for (const n of S.nodes.values()) if (!n.id.startsWith('_:') && n.kind in kinds) kinds[n.kind]++;
    const mappings = (maps && maps.mappings) || [];
    const counts = (sum && sum.counts) || {};
    const q = S && S.quality ? S.quality.summary : null;
    facts = {
      files: ((files && files.files) || []).filter(x => !(x.source === 'workspace' && x.name === 'vocabulary.ttl')), open: S ? S.files.length : 0, kinds,
      mappings: mappings.length, notLoaded: mappings.filter(m => !(m.lastLoad && m.lastLoad.ok)).length,
      instances: Object.values(counts).reduce((a, b) => a + b, 0), loadedClasses: Object.values(counts).filter(Boolean).length, engine: !sum || sum.available !== false,
      quality: q, git: git && git.repo ? git : null,
      terms: voc ? voc.terms.length : 0, drafts: voc ? voc.counts.draft : 0, undefinedTerms: voc ? voc.undefined : 0,
    };
    factsAt = Date.now();
    return facts;
  }
  const short = n => (n >= 10000 ? Math.round(n / 1000) + 'k' : Number(n).toLocaleString());
  async function refreshRail(force) {
    const f = await gather(force);
    const set = (k, text, dot) => {
      const n = document.getElementById('rail-' + k); if (n) n.textContent = text == null ? '' : text;
      const b = tabs.find(t => t.dataset.stage === k); if (b) b.querySelector('.dot').className = 'dot' + (dot ? ' ' + dot : '');
    };
    set('home', null, '');
    set('vocab', f.terms ? short(f.terms) : null, f.terms ? (f.drafts ? 'w' : 'g') : ''); set('tax', null, ''); set('rules', null, ''); set('pub', f.git && f.git.changed.length ? short(f.git.changed.length) : null, f.git && f.git.changed.length ? 'w' : '');
    set('onto', S ? short(f.kinds.class) : null, S ? 'g' : '');
    set('map', f.mappings ? short(f.mappings) : null, f.mappings ? (f.notLoaded ? 'w' : 'g') : '');
    set('data', f.instances ? short(f.instances) : null, f.instances ? 'g' : '');
    const cb = tabs.find(t => t.dataset.stage === 'check');
    if (cb) cb.querySelector('.dot').className = 'dot' + (f.quality ? (f.quality.error ? ' b' : f.quality.warning ? ' w' : ' g') : '');
  }
  R.refreshShell = () => { refreshRail(true); if (now === 'home') paintHome(); };

  // ---------- Home: the pipeline as one line of steps, what is waiting, and what happened lately ----------
  const FAM = { vocab: 'words', tax: 'words', onto: 'model', rules: 'model', map: 'data', data: 'data', check: 'out', pub: 'out' };
  const plural = (n, one, many) => `${Number(n).toLocaleString()} ${n === 1 ? one : many}`;
  const ago = iso => { const m = Math.round((Date.now() - new Date(iso).getTime()) / 60000); return m < 1 ? 'just now' : m < 60 ? `${m} min ago` : m < 1440 ? `${Math.round(m / 60)} h ago` : m < 43200 ? `${Math.round(m / 1440)} days ago` : new Date(iso).toLocaleDateString(); };
  async function paintHome() {
    const page = $('#homePage');
    const f = await gather(true);
    if (now !== 'home') return;
    const q = f.quality, issues = q ? q.error + q.warning : 0;
    const openFile = () => { stage('onto'); const b = $('#openFileStart'); if (!f.files.length && b) b.click(); else setTimeout(() => $('#filesBtn').click(), 0); };      // after this click has passed, or the page closes the panel again
    const steps = [
      { k: 'vocab', big: Number(f.terms).toLocaleString(), ln: f.terms ? `${f.terms === 1 ? 'term' : 'terms'}, ${f.drafts ? plural(f.drafts, 'draft', 'drafts') : 'none in draft'}` : 'terms yet', st: f.terms ? (f.drafts ? ['todo', `Review ${plural(f.drafts, 'draft', 'drafts')}`] : ['ok', 'In step']) : ['none', 'Add or import terms'] },
      { k: 'tax', later: true, big: 'Not built yet', ln: 'Terms in trees', st: ['none', 'In a later version'] },
      S ? { k: 'onto', big: Number(f.kinds.class).toLocaleString(), ln: `${f.kinds.class === 1 ? 'class' : 'classes'}, ${plural(f.kinds.property, 'property', 'properties')}`, st: ['ok', `${plural(f.open, 'file', 'files')} open`] }
        : { k: 'onto', big: f.files.length ? Number(f.files.length).toLocaleString() : '0', ln: f.files.length ? `${f.files.length === 1 ? 'file' : 'files'}, none open` : 'files yet', st: ['todo', 'Open a file'], act: openFile },
      { k: 'rules', later: true, big: 'Read only', ln: 'Shapes are checked under Check', st: ['none', 'Editor in a later version'] },
      { k: 'map', big: Number(f.mappings).toLocaleString(), ln: f.mappings ? `${f.mappings === 1 ? 'mapping' : 'mappings'}, ${f.notLoaded ? f.notLoaded + ' not loaded' : 'all loaded'}` : 'mappings yet', st: f.mappings ? (f.notLoaded ? ['todo', `Load ${plural(f.notLoaded, 'mapping', 'mappings')}`] : ['ok', 'In step']) : ['none', 'Make the first mapping'] },
      { k: 'data', big: Number(f.instances).toLocaleString(), ln: f.instances ? `instances in ${plural(f.loadedClasses, 'class', 'classes')}` : 'instances loaded', st: f.engine ? (f.instances ? ['ok', 'In step'] : ['none', 'Nothing loaded yet']) : ['bad', 'Engine not reachable'] },
      q ? { k: 'check', big: Number(issues).toLocaleString(), ln: `${issues === 1 ? 'issue' : 'issues'}: ${plural(q.error, 'error', 'errors')}, ${plural(q.warning, 'warning', 'warnings')}`, st: issues ? [q.error ? 'bad' : 'todo', 'Open the issues'] : ['ok', 'No issues'] }
        : { k: 'check', big: '–', ln: S ? 'Not run yet' : 'Needs an open file', st: S ? ['todo', 'Run the checks'] : ['none', 'Nothing to check'] },
      f.git ? { k: 'pub', big: Number(f.git.changed.length).toLocaleString(), ln: `changed ${f.git.changed.length === 1 ? 'file' : 'files'} on ${f.git.branch}`, st: f.git.changed.length ? ['todo', 'Commit your changes'] : f.git.ahead ? ['todo', `Push ${plural(f.git.ahead, 'commit', 'commits')}`] : f.git.behind ? ['todo', `Pull ${plural(f.git.behind, 'commit', 'commits')}`] : ['ok', 'In step'], act: () => $('#gitBtn').click() }
        : { k: 'pub', later: true, big: 'Versions', ln: 'Per file, under Changes', st: ['none', 'Package in a later version'] },
    ];
    // what is waiting, most pressing first
    const todo = [];
    if (!S) todo.push({ fam: 'model', t: f.files.length ? 'No file is open' : 'There is no ontology file yet', s: 'Ontology', b: 'Open a file', go: openFile });
    if (!f.engine) todo.push({ fam: 'data', t: 'The graph engine is not reachable', s: 'Data', b: 'Open', go: () => stage('data') });
    if (q && q.error) todo.push({ fam: 'out', t: `${plural(q.error, 'error', 'errors')} in the open files`, s: 'Check', b: 'Open', go: () => stage('check') });
    if (S && !q) todo.push({ fam: 'out', t: 'The open files are not checked yet', s: 'Check', b: 'Run the checks', go: () => stage('check') });
    if (f.drafts) todo.push({ fam: 'words', t: `${plural(f.drafts, 'draft term waits', 'draft terms wait')} for review`, s: 'Vocabulary', b: 'Review', go: () => stage('vocab') });
    if (f.undefinedTerms) todo.push({ fam: 'words', t: `${plural(f.undefinedTerms, 'term has', 'terms have')} no definition`, s: 'Vocabulary', b: 'Open', go: () => stage('vocab') });
    if (f.notLoaded) todo.push({ fam: 'data', t: `${plural(f.notLoaded, 'mapping is', 'mappings are')} not loaded`, s: 'Mapping', b: 'Open', go: () => stage('map') });
    if (f.git && f.git.changed.length) todo.push({ fam: 'out', t: `${plural(f.git.changed.length, 'file has', 'files have')} changes that are not committed`, s: 'Git', b: 'Commit', go: () => $('#gitBtn').click() });
    if (f.git && f.git.behind) todo.push({ fam: 'out', t: `Others pushed ${plural(f.git.behind, 'commit', 'commits')} you do not have`, s: 'Git', b: 'Pull', go: () => $('#gitBtn').click() });
    if (f.git && f.git.ahead && !f.git.changed.length) todo.push({ fam: 'out', t: `${plural(f.git.ahead, 'commit waits', 'commits wait')} to be pushed`, s: 'Git', b: 'Push', go: () => $('#gitBtn').click() });
    if (q && !q.error && q.warning) todo.push({ fam: 'out', t: `${plural(q.warning, 'warning', 'warnings')} in the open files`, s: 'Check', b: 'Open', go: () => stage('check') });
    const log = f.git ? (f.git.log || []).slice(0, 5) : [];
    const sub = todo.length ? `${todo.length === 1 ? 'One thing is' : todo.length + ' things are'} waiting.` : 'Nothing is waiting. Everything is in step.';
    page.replaceChildren(h('div', { class: 'home' },
      h('div', { class: 'home-head' }, h('h1', {}, f.git ? f.git.folder : 'Home'), h('p', {}, sub + ' No stage is required: start where your work starts.')),
      h('div', {}, h('h2', { class: 'h-label' }, 'The pipeline'),
        h('div', { class: 'flow' }, steps.map((c, i) => h('button', { class: `step ${FAM[c.k]}${c.later ? ' later' : ''}`, type: 'button', onclick: () => (c.act ? c.act() : stage(c.k)) },
          h('span', { class: 'node' }, h('span', { class: 'ball' }, String(i + 1))),
          h('span', { class: 'card' }, h('span', { class: 'nm' }, NAME[c.k]), h('span', { class: 'big' }, c.big), h('span', { class: 'ln' }, c.ln), h('span', { class: 'st ' + c.st[0] }, c.st[1])))))),
      h('div', { class: 'home-two' + (log.length ? '' : ' one') },
        h('div', { class: 'h-panel' }, h('h2', { class: 'h-label' }, 'Next up'),
          ...(todo.length ? todo.slice(0, 6).map((t, i) => h('div', { class: 'todo-row ' + t.fam }, h('i', { class: 'tag' }), h('div', { class: 't' }, h('b', {}, t.t), h('span', {}, t.s)),
            h('button', { class: 'btn' + (i === 0 ? ' primary' : ''), type: 'button', onclick: t.go }, t.b))) : [h('p', { class: 'h-empty' }, 'Nothing is waiting.')])),
        log.length ? h('div', { class: 'h-panel' }, h('h2', { class: 'h-label' }, 'Lately'),
          ...log.map(c => h('div', { class: 'h-act' }, h('div', { class: 'w', title: c.what }, h('b', {}, c.who), ' ', h('span', {}, c.what)), h('time', {}, ago(c.when))))) : '')));
  }

  // ---------- stages that are not built yet: what they will do ----------
  const soon = (id, title, step, lead, points, extra, fam) => $(id).replaceChildren(h('div', { class: 'soon ' + (fam || '') },
    h('span', { class: 'soon-tag' }, 'In a later version'), h('h1', {}, title), h('p', { class: 'lead' }, lead),
    h('ul', {}, points.map(p => h('li', {}, p))), extra || ''));
  soon('#taxPage', 'Taxonomy', 3, 'Terms arranged from broad to narrow.',
    ['Build trees by dragging terms', 'Keep several trees side by side', 'See terms that are not placed yet, and loops'], null, 'words');
  soon('#rulesPage', 'Rules', 5, 'What must be true of the data, written by choosing words.',
    ['Rules such as “every loan has exactly one member”', 'Run the rules on loaded data and see what fails', 'Kept as standard SHACL shapes'],
    h('p', {}, 'Until then, shapes in your files are read and checked: ', h('button', { class: 'more', type: 'button', onclick: () => stage('check') }, 'open Check'), '.'), 'model');

  function paintPublish() {
    const file = S && S.files[0];
    const changes = document.querySelector('#editBar button:last-of-type');
    $('#pubPage').replaceChildren(h('div', { class: 'soon out' },
      h('span', { class: 'soon-tag' }, 'In a later version'), h('h1', {}, 'Publish'), h('p', { class: 'lead' }, 'Cut a version, read what changed, and hand over one package.'),
      h('ul', {}, ['A summary of what changed since the last version', 'Documentation pages made from the model', 'One package: vocabulary, ontology, rules, mappings and, if wanted, data'].map(p => h('li', {}, p))),
      h('p', {}, 'What works today:'),
      h('div', { class: 'soon-acts' },
        h('button', { class: 'btn', type: 'button', disabled: file && changes ? null : '', title: file ? 'Unsaved and saved changes, update and export of the open files' : 'Open a file first', onclick: () => changes && changes.click() }, 'Changes and export…'),
        h('button', { class: 'btn', type: 'button', disabled: file && R.openVersions ? null : '', title: file ? 'Earlier versions of ' + file.name : 'Open a file first', onclick: () => R.openVersions(file) }, 'Versions…'),
        h('button', { class: 'btn', type: 'button', onclick: () => $('#gitBtn').click() }, 'Git…'),
        h('button', { class: 'btn', type: 'button', title: 'The loaded data as Turtle and the mappings as R2RML', onclick: () => stage('map') }, 'Export data and mappings…'))));
  }

  // ---------- moving between stages by what the user does ----------
  // a term picked in the search field or in a check is shown where terms live
  $('#searchResults').addEventListener('click', () => stage('onto'));
  $('#search').addEventListener('keydown', e => { if (e.key === 'Enter') stage('onto'); });
  $('#stage-check').addEventListener('click', e => { if (e.target.closest('button.chip')) stage('onto'); });
  // a file the user opens is shown; a file the app opens again by itself at the start is not
  for (const id of ['#viewSelected', '#openFile', '#openFileStart', '#recent', '#filesList']) { const el = $(id); if (el) el.addEventListener('click', () => { openWanted = true; setTimeout(() => { openWanted = false; }, 8000); }, true); }
  R.hooks.view.push(view => {
    if (view && now !== 'onto') {
      // a file opened from the Check page is opened to be checked: the page stays, and runs its checks
      if (openWanted && now === 'check') { openWanted = false; needFit = true; }
      else if (openWanted) { openWanted = false; needFit = true; stage('onto'); }
      else needFit = true;
    }
    refreshRail(true);
    if (now === 'home') paintHome();
    if (now === 'check' && view && !view.quality && !view.qualityLoading) loadQuality();
    if (now === 'pub') paintPublish();
  });
  R.hooks.quality.push(() => { refreshRail(true); });

  let first = 'home';
  try { first = localStorage.getItem('ontodesk.stage') || 'home'; } catch (_) { /* no storage */ }
  stage(first);
}

if (window.OntoDesk && window.OntoDesk.ready) startShell(); else document.addEventListener('ontodesk-ready', startShell, { once: true });
})();
