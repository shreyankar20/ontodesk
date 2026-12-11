/* The shell of OntoDesk: the stages of the pipeline down the left, one working area per stage, and Home, which
   says where each stage stands. Stages that are not built yet say what they will do. */
(function () {
'use strict';

function startShell() {
  const R = window.OntoDesk;
  const STAGES = ['home', 'draft', 'vocab', 'tax', 'onto', 'rules', 'map', 'data', 'check', 'ask', 'pub'];
  const NAME = { home: 'Home', draft: 'Draft', vocab: 'Vocabulary', tax: 'Taxonomy', onto: 'Ontology', rules: 'Rules', map: 'Mapping', data: 'Data', check: 'Check', ask: 'Competency questions', pub: 'Publish' };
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
    if (name === 'draft' && R.draftStage) R.draftStage();
    if (name === 'ask' && R.askStage) R.askStage();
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
  let facts = null, factsAt = 0, gathering = null;
  // several parts ask at once (the list of stages, Home, Publish): they share one round of questions
  function gather(force) {
    if (!force && facts && Date.now() - factsAt < 3000) return Promise.resolve(facts);
    if (!gathering) gathering = collect().finally(() => { gathering = null; });
    return gathering;
  }
  async function collect() {
    const get = path => api(path).catch(() => null);
    const [files, maps, sum, git, voc, tax, pub] = await Promise.all([get('/api/files'), get('/api/data/mappings'), get('/api/data/summary'), (R.gitRecent ? R.gitRecent().catch(() => null) : get('/api/git')), get('/api/vocab'), get('/api/taxonomy'), get('/api/publish')]);
    const kinds = { class: 0, property: 0, individual: 0 };
    if (S) for (const n of S.nodes.values()) if (!n.id.startsWith('_:') && n.kind in kinds) kinds[n.kind]++;
    const mappings = (maps && maps.mappings) || [];
    const counts = (sum && sum.counts) || {};
    const q = S && S.quality ? S.quality.summary : null;
    facts = {
      files: ((files && files.files) || []).filter(x => !(x.source === 'workspace' && (x.vocabulary || x.name === 'vocabulary.ttl'))), open: S ? S.files.length : 0, kinds,
      mappings: mappings.length, notLoaded: mappings.filter(m => !(m.lastLoad && m.lastLoad.ok)).length,
      instances: Object.values(counts).reduce((a, b) => a + b, 0), loadedClasses: Object.values(counts).filter(Boolean).length, engine: !sum || sum.available !== false,
      quality: q, git: git && git.repo ? git : null,
      terms: voc ? voc.terms.length : 0, drafts: voc ? voc.counts.draft : 0, undefinedTerms: voc ? voc.undefined : 0,
      placed: tax ? tax.placed : 0, trees: tax ? tax.trees : 0, proposals: tax ? tax.proposals : 0, approved: voc ? voc.counts.approved : 0,
      published: pub ? pub.history.length : 0, lastVersion: pub && pub.history.length ? pub.history[0].version : '',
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
    { const c = R.askScore && R.askScore(); set('ask', c ? `${c.yes}/${c.all}` : null, c ? (c.yes === c.all ? 'g' : 'w') : ''); }
    { const d = R.draftState && R.draftState(); set('draft', d && !d.running && d.status === 'done' && d.concepts ? short(d.concepts) : null, d && d.running ? 'w' : d && d.status === 'done' && d.concepts ? 'g' : ''); }
    set('vocab', f.terms ? short(f.terms) : null, f.terms ? (f.drafts ? 'w' : 'g') : ''); set('tax', f.placed ? short(f.placed) : null, f.terms ? (f.proposals ? 'w' : f.placed ? 'g' : '') : ''); set('rules', null, ''); set('pub', f.published ? short(f.published) : null, f.published ? 'g' : '');
    set('onto', S ? short(f.kinds.class) : null, S ? 'g' : '');
    set('map', f.mappings ? short(f.mappings) : null, f.mappings ? (f.notLoaded ? 'w' : 'g') : '');
    set('data', f.instances ? short(f.instances) : null, f.instances ? 'g' : '');
    const cb = tabs.find(t => t.dataset.stage === 'check');
    if (cb) cb.querySelector('.dot').className = 'dot' + (f.quality ? (f.quality.error ? ' b' : f.quality.warning ? ' w' : ' g') : '');
  }
  R.refreshShell = () => { refreshRail(true); if (now === 'home') paintHome(); };

  // ---------- Home: the pipeline as one line of steps, what is waiting, and what happened lately ----------
  const FAM = { vocab: 'words', tax: 'words', onto: 'model', rules: 'model', map: 'data', data: 'data', check: 'out', ask: 'out', pub: 'out' };
  const plural = (n, one, many) => `${Number(n).toLocaleString()} ${n === 1 ? one : many}`;
  const ago = iso => { const m = Math.round((Date.now() - new Date(iso).getTime()) / 60000); return m < 1 ? 'just now' : m < 60 ? `${m} min ago` : m < 1440 ? `${Math.round(m / 60)} h ago` : m < 43200 ? `${Math.round(m / 1440)} day${Math.round(m / 1440) === 1 ? '' : 's'} ago` : new Date(iso).toLocaleDateString(); };
  async function paintHome() {
    const page = $('#homePage');
    const f = await gather(true);
    if (now !== 'home') return;
    const q = f.quality, issues = q ? q.error + q.warning : 0;
    const openFile = () => { stage('onto'); const b = $('#openFileStart'); if (!f.files.length && b) b.click(); else setTimeout(() => $('#filesBtn').click(), 0); };      // after this click has passed, or the page closes the panel again
    const steps = [
      { k: 'vocab', big: Number(f.terms).toLocaleString(), ln: f.terms ? `${f.terms === 1 ? 'term' : 'terms'}, ${f.approved} approved` : 'terms yet', st: f.terms ? (f.drafts ? ['todo', `Review ${Number(f.drafts).toLocaleString()}`] : ['ok', 'In step']) : ['none', 'Add terms'] },
      { k: 'tax', big: Number(f.placed).toLocaleString(), ln: f.terms ? `of ${plural(f.terms, 'term', 'terms')} placed` : 'terms to place', st: !f.terms ? ['none', 'Needs terms'] : f.proposals ? ['todo', plural(f.proposals, 'proposal', 'proposals')] : f.placed ? ['ok', 'In step'] : ['none', 'Place terms'] },
      S ? { k: 'onto', big: Number(f.kinds.class).toLocaleString(), ln: `${f.kinds.class === 1 ? 'class' : 'classes'} · ${plural(f.kinds.property, 'property', 'properties')}`, st: ['ok', `${f.open} open`] }
        : { k: 'onto', big: f.files.length ? Number(f.files.length).toLocaleString() : '0', ln: f.files.length ? `${f.files.length === 1 ? 'file' : 'files'} · none open` : 'files yet', st: ['todo', 'Open a file'], act: openFile },
      { k: 'rules', later: true, big: '–', ln: 'editor in a later version', st: ['none', 'Later'] },
      { k: 'map', big: Number(f.mappings).toLocaleString(), ln: f.mappings ? `${f.mappings === 1 ? 'mapping' : 'mappings'} · ${f.notLoaded ? f.notLoaded + ' not loaded' : 'all loaded'}` : 'mappings yet', st: f.mappings ? (f.notLoaded ? ['todo', `Load ${f.notLoaded}`] : ['ok', 'In step']) : ['none', 'Add a mapping'] },
      { k: 'data', big: Number(f.instances).toLocaleString(), ln: f.instances ? `instances in ${plural(f.loadedClasses, 'class', 'classes')}` : 'instances loaded', st: f.engine ? (f.instances ? ['ok', 'In step'] : ['none', 'Nothing loaded']) : ['bad', 'Engine down'] },
      q ? { k: 'check', big: Number(issues).toLocaleString(), ln: `${plural(q.error, 'error', 'errors')} · ${plural(q.warning, 'warning', 'warnings')}`, st: issues ? [q.error ? 'bad' : 'todo', 'Open issues'] : ['ok', 'No issues'] }
        : { k: 'check', big: '–', ln: S ? 'Not run yet' : 'Needs an open file', st: S ? ['todo', 'Run checks'] : ['none', 'Nothing yet'] },
      { k: 'pub', big: Number(f.published).toLocaleString(), ln: f.published ? `${f.published === 1 ? 'version' : 'versions'} · last ${f.lastVersion}` : 'versions yet',
        st: f.git && f.git.changed.length ? ['todo', `${f.git.changed.length} not committed`] : f.published ? ['ok', 'In step'] : ['none', 'Publish a version'] },
    ];
    // what is waiting, most pressing first
    const todo = [];
    if (!S) todo.push({ fam: 'model', t: f.files.length ? 'No file is open' : 'There is no ontology file yet', s: 'Ontology', b: 'Open a file', go: openFile });
    if (!f.engine) todo.push({ fam: 'data', t: 'The graph engine is not reachable', s: 'Data', b: 'Open', go: () => stage('data') });
    if (q && q.error) todo.push({ fam: 'out', t: `${plural(q.error, 'error', 'errors')} in the open files`, s: 'Check', b: 'Open', go: () => stage('check') });
    if (S && !q) todo.push({ fam: 'out', t: 'The open files are not checked yet', s: 'Check', b: 'Run the checks', go: () => stage('check') });
    if (f.drafts) todo.push({ fam: 'words', t: `${plural(f.drafts, 'draft term waits', 'draft terms wait')} for review`, s: 'Vocabulary', b: 'Review', go: () => stage('vocab') });
    if (f.proposals) todo.push({ fam: 'words', t: `${plural(f.proposals, 'term has', 'terms have')} a proposed place in the taxonomy`, s: 'Taxonomy', b: 'Open', go: () => stage('tax') });
    if (f.undefinedTerms) todo.push({ fam: 'words', t: `${plural(f.undefinedTerms, 'term has', 'terms have')} no definition`, s: 'Vocabulary', b: 'Open', go: () => stage('vocab') });
    if (f.notLoaded) todo.push({ fam: 'data', t: `${plural(f.notLoaded, 'mapping is', 'mappings are')} not loaded`, s: 'Mapping', b: 'Open', go: () => stage('map') });
    if (f.git && f.git.changed.length) todo.push({ fam: 'out', t: `${plural(f.git.changed.length, 'file has', 'files have')} changes that are not committed`, s: 'Git', b: 'Commit', go: () => $('#gitBtn').click() });
    if (f.git && f.git.behind) todo.push({ fam: 'out', t: `Others pushed ${plural(f.git.behind, 'commit', 'commits')} you do not have`, s: 'Git', b: 'Pull', go: () => $('#gitBtn').click() });
    if (f.git && f.git.ahead && !f.git.changed.length) todo.push({ fam: 'out', t: `${plural(f.git.ahead, 'commit waits', 'commits wait')} to be pushed`, s: 'Git', b: 'Push', go: () => $('#gitBtn').click() });
    if (q && !q.error && q.warning) todo.push({ fam: 'out', t: `${plural(q.warning, 'warning', 'warnings')} in the open files`, s: 'Check', b: 'Open', go: () => stage('check') });
    const log = f.git ? (f.git.log || []).slice(0, 5) : [];
    const sub = todo.length ? `${todo.length === 1 ? 'One thing is' : todo.length + ' things are'} waiting.` : 'Nothing is waiting. Everything is in step.';
    const icon = k => { const t = k === 'git' ? $('#gitBtn') : tabs.find(b => b.dataset.stage === k), svg = t && t.querySelector('svg'); return svg ? svg.cloneNode(true) : null; };
    const keyOf = name => (name === 'Git' ? 'git' : Object.keys(NAME).find(k => NAME[k] === name));
    const brief = n => (n >= 10000 ? (n / 1000).toFixed(n >= 100000 ? 0 : 1).replace(/\.0$/, '') + 'k' : Number(n).toLocaleString());      // 18,240 → 18.2k: the figure has to fit its card
    const card = c => h('button', { class: `hp-card ${FAM[c.k]}${c.later ? ' later' : ''} hp-${c.later ? 'none' : c.st[0]}`, type: 'button', title: c.later ? `${NAME[c.k]}: not in this version` : `Open ${NAME[c.k]}`, onclick: () => (c.act ? c.act() : stage(c.k)) },
      h('span', { class: 'hp-top' }, h('span', { class: 'hp-ico' }, icon(c.k)), h('span', { class: 'hp-nm' }, NAME[c.k]), !c.later && (c.st[0] === 'todo' || c.st[0] === 'bad') ? h('i', { class: 'hp-flag', title: c.st[1] }) : null),
      h('span', { class: 'hp-n' }, c.later ? '–' : /^[\d,.]+$/.test(String(c.big)) ? brief(Number(String(c.big).replace(/[,.]/g, ''))) : c.big),
      h('span', { class: 'hp-ln' }, c.ln),
      h('span', { class: 'hp-st ' + (c.later ? 'none' : c.st[0]) }, c.later ? 'Later' : c.st[1]));      // what waits there, or that it is in step: in words, no bar
    const WHY = { Vocabulary: 'Reviewed terms can be approved, placed in the taxonomy and added to the ontology.', Taxonomy: 'Placed terms become the class hierarchy when they are added to the ontology.',
      Ontology: 'The graph, the checks and the reasoner work on the files that are open.', Mapping: 'A loaded mapping puts its rows into the graph as instances.', Data: 'Without the engine, instance data cannot be loaded or queried.',
      Check: 'Checks, shapes and the reasoner say what does not hold in the open files.', Git: 'Committed changes can be pushed, compared and taken back.' };
    const first = todo[0], rest = todo.slice(1, 6);
    const hero = first
      ? h('div', { class: 'hm-hero ' + first.fam }, h('span', { class: 'hm-heroico' }, icon(keyOf(first.s))),
        h('div', { class: 'hm-herotext' }, h('span', {}, `Next · ${first.s}`), h('strong', {}, first.t), WHY[first.s] ? h('p', {}, WHY[first.s]) : null),
        h('button', { class: 'btn primary hm-herobtn', type: 'button', onclick: first.go }, first.b))
      : h('div', { class: 'hm-hero allok' }, h('span', { class: 'hm-heroico' }, '✓'),
        h('div', { class: 'hm-herotext' }, h('span', {}, 'Nothing is waiting'), h('strong', {}, 'Everything is in step')));
    page.replaceChildren(h('div', { class: 'home hm' },
      h('div', { class: 'hm-head' }, h('div', {}, h('h1', {}, 'Home'), h('p', {}, 'From words to a published model. No stage is required: start where your work starts.')),
        h('button', { class: 'btn hm-draft', type: 'button', title: 'The app reads your documents and proposes the kinds, concepts and relations of a first ontology for you to correct', onclick: () => R.draftOpen && R.draftOpen() },
          (R.draftState && R.draftState() && R.draftState().running) ? 'Drafting the ontology…' : (R.draftState && R.draftState() && R.draftState().status === 'done' && R.draftState().concepts) ? 'Open the draft of the base ontology' : 'Draft a base ontology from documents…')),
      h('div', { class: 'hp-flow', role: 'group', 'aria-label': 'The pipeline' }, steps.map(card)),
      hero,
      rest.length || log.length ? h('div', { class: 'hm-two' + (rest.length && log.length ? '' : ' one') },
        rest.length ? h('div', { class: 'h-panel' }, h('h2', { class: 'h-label' }, 'Also waiting'),
          ...rest.map(t => h('div', { class: 'hm-row ' + t.fam }, h('span', { class: 'hm-rowico' }, icon(keyOf(t.s))), h('div', { class: 't' }, h('b', {}, t.t), h('span', {}, t.s)),
            h('button', { class: 'btn', type: 'button', onclick: t.go }, t.b)))) : null,
        log.length ? h('div', { class: 'h-panel' }, h('h2', { class: 'h-label' }, 'Lately'),
          ...log.map(c => h('div', { class: 'hm-act', title: `${c.who}: ${c.what}` }, h('div', { class: 'hm-what' }, c.what), h('div', { class: 'hm-who' }, h('span', {}, c.who), h('time', {}, ago(c.when)))))) : null) : null));
  }

  // ---------- stages that are not built yet: what they will do ----------
  const soon = (id, title, step, lead, points, extra, fam) => $(id).replaceChildren(h('div', { class: 'soon ' + (fam || '') },
    h('span', { class: 'soon-tag' }, 'In a later version'), h('h1', {}, title), h('p', { class: 'lead' }, lead),
    h('ul', {}, points.map(p => h('li', {}, p))), extra || ''));
  soon('#rulesPage', 'Rules', 5, 'What must be true of the data, written by choosing words.',
    ['Rules such as “every loan has exactly one member”', 'Run the rules on loaded data and see what fails', 'Kept as standard SHACL shapes'],
    h('p', {}, 'Until then, shapes in your files are read and checked: ', h('button', { class: 'more', type: 'button', onclick: () => stage('check') }, 'open Check'), '.'), 'model');

  // the Publish stage is its own file (publish.js); it reads what the other stages know from here
  R.facts = gather;
  function paintPublish() { if (R.publishStage) R.publishStage(); }

  // ---------- About: what this is, which version, who made it ----------
  const aboutBtn = $('#aboutBtn');
  if (aboutBtn) {
    const SITE = 'https://github.com/shreyankar20/ontodesk';
    const about = h('dialog', { class: 'ontodesk about', 'aria-labelledby': 'aboutTitle' });
    document.body.append(about);
    aboutBtn.addEventListener('click', () => {
      const logo = document.querySelector('.brand svg').cloneNode(true); logo.setAttribute('width', '44'); logo.setAttribute('height', '44');
      about.replaceChildren(h('div', { class: 'body ab' }, logo,
        h('h2', { id: 'aboutTitle' }, 'OntoDesk'),
        h('p', { class: 'ab-ver' }, 'Version ' + aboutBtn.dataset.version),
        h('p', {}, 'From terms to a published ontology, in one place.'),
        h('dl', {},
          h('dt', {}, 'Created by'), h('dd', {}, 'Shreyankar Roy'),
          h('dt', {}, 'Licence'), h('dd', {}, 'MIT'),
          h('dt', {}, 'Website'), h('dd', {}, h('a', { href: SITE, target: '_blank', rel: 'noopener' }, SITE.replace('https://', '')))),
        h('div', { class: 'foot' }, h('button', { class: 'btn', type: 'button', onclick: () => about.close() }, 'Close'))));
      about.showModal();
    });
    about.addEventListener('click', e => { if (e.target === about) about.close(); });      // a click beside the window closes it
  }

  // light and dark: the button shows what a click leads to, and the choice is kept in this browser
  { const b = $('#themeBtn'), root = document.documentElement;
    const dark = () => (root.dataset.theme ? root.dataset.theme === 'dark' : window.matchMedia('(prefers-color-scheme: dark)').matches);
    const tell = () => { b.classList.toggle('is-dark', dark()); b.title = dark() ? 'Switch to light' : 'Switch to dark'; b.setAttribute('aria-label', b.title); };
    if (b) { tell(); b.addEventListener('click', () => {
      root.dataset.theme = dark() ? 'light' : 'dark';
      try { localStorage.setItem('ontodesk.theme', root.dataset.theme); } catch (_) { /* not kept */ }
      tell(); if (typeof onTheme === 'function') onTheme();
    }); } }
  { const b = $('#draftStart'); if (b) b.addEventListener('click', () => R.draftOpen && R.draftOpen()); }
  // ---------- moving between stages by what the user does ----------
  // a term picked in the search field or in a check is shown where terms live
  $('#searchResults').addEventListener('click', () => stage('onto'));
  $('#search').addEventListener('keydown', e => { if (e.key === 'Enter') stage('onto'); });
  $('#stage-check').addEventListener('click', e => { if (e.target.closest('button.chip')) stage('onto'); });
  // a file the user opens is shown; a file the app opens again by itself at the start is not
  for (const id of ['#viewSelected', '#openFile', '#openFileStart', '#recent', '#filesList']) { const el = $(id); if (el) el.addEventListener('click', () => { openWanted = true; setTimeout(() => { openWanted = false; }, 8000); }, true); }
  R.hooks.view.push(view => {
    if (view && now !== 'onto') {
      // the Files panel is the file switcher of the pages that show what belongs to the open files: a file opened
      // from Check, Competency, Mapping or Data leaves that page showing, now for that file
      if (openWanted && ['check', 'ask', 'map', 'data'].includes(now)) { openWanted = false; needFit = true; }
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
