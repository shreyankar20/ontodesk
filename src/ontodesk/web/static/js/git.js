/* Git add-on for OntoDesk.
   Working together through a shared repository, from inside the app: what changed here since the last commit
   (per term), commit, push, pull, and what others changed that is not here yet. The app runs the Git installed
   on the computer, so signing in is whatever that Git already uses. */
(function () {
'use strict';

function startGit() {
  const R = window.OntoDesk;
  const allowed = () => !R.guardEdit || R.guardEdit();
  const send = (path, body) => api(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });
  const count = (n, word) => `${Number(n).toLocaleString()} ${word}${n === 1 ? '' : 's'}`;
  const text = (value, attrs = {}) => h('input', { type: 'text', autocomplete: 'off', spellcheck: 'false', value: value == null ? '' : String(value), ...attrs });
  const field = (label, control, hint) => h('label', {}, label, control, hint ? h('span', { class: 'dt-hint' }, hint) : null);
  const btn = document.getElementById('gitBtn');
  const body = h('div', { class: 'body' });
  const dlg = h('dialog', { class: 'ontodesk wide git-dlg' }, body);
  document.body.append(dlg);
  let st = null;

  // the button in the top bar: the branch, and how many changes wait here (●), to be pushed (↑) and to be pulled (↓)
  function paintButton() {
    const ico = btn.querySelector('.tb-ico') || '', lbl = h('span', { class: 'tb-lbl' }, 'Git');      // the icon of the button stays whatever else it shows
    if (!st || !st.repo) { btn.replaceChildren(ico, lbl); btn.title = 'Work together through a Git repository'; btn.classList.remove('has'); return; }
    const bits = [st.changed.length ? '●' + st.changed.length : '', st.ahead ? '↑' + st.ahead : '', st.behind ? '↓' + st.behind : ''].filter(Boolean);
    btn.replaceChildren(ico, lbl, h('span', { class: 'git-branch' }, st.branch), bits.length ? h('span', { class: 'git-bits' }, bits.join(' ')) : '');
    btn.classList.toggle('has', bits.length > 0);
    btn.title = (st.via ? `Git in WSL (${st.via}). ` : '') + `Branch ${st.branch}: ${count(st.changed.length, 'changed file')} here, ${count(st.ahead, 'commit')} to push, ${count(st.behind, 'commit')} to pull`;
  }
  // Asking Git is slow on Windows. Several parts of the page ask at the same moment (the button, Home, a switch of
  // workspace): they share one question, and an answer of the last two seconds is good for those who only read it.
  let asking = null, askedAt = 0;
  function refresh() {
    if (asking) return asking;
    asking = (async () => {
      try { st = await api('/api/git'); } catch (_) { st = null; }
      askedAt = Date.now(); asking = null;
      paintButton();
      if (R.renderEditBar) R.renderEditBar();          // saving looks different in a workspace that is a repository
      return st;
    })();
    return asking;
  }
  R.gitOn = () => !!(st && st.repo);
  R.gitRefresh = refresh;
  R.gitRecent = () => (asking || (Date.now() - askedAt < 2000 ? Promise.resolve(st) : refresh()));
  R.gitOpen = () => btn.click();

  const KIND = { changed: 'changed', added: 'new', removed: 'removed' };
  // one file with the terms that differ in it
  function fileRow(f, tick) {
    const terms = f.terms || [];
    const more = f.count != null && f.count > terms.length ? h('span', { class: 'hint' }, `and ${f.count - terms.length} more`) : null;
    return h('div', { class: 'git-file' },
      h('div', { class: 'git-fhead' }, tick || null, h('code', { title: f.path }, f.path), h('span', { class: 'ftag git-' + f.state }, f.state),
        f.count != null ? h('span', { class: 'hint' }, count(f.count, 'term')) : null),
      terms.length ? h('div', { class: 'git-terms' }, terms.map(t => {
        const can = !!f.file;                               // a file that is open here: the term's own history can be looked up
        return h(can ? 'button' : 'span', { class: 'git-term ' + t.kind, type: can ? 'button' : null, title: `${t.display}: ${KIND[t.kind]}` + (can ? '. Click for its history.' : ''),
          onclick: can ? () => showTerm(f.file, t.iri) : null },
          h('span', { class: 'git-mark' }, t.kind === 'added' ? '+' : t.kind === 'removed' ? '−' : '~'), t.display);
      }), more) : null);
  }

  // A file changed here, term by term: each term can be compared with the last commit, put back, and ticked or
  // left out of the commit. `picks` collects the ticks: path -> { file, terms: Map(iri -> tick), all }.
  function changedFile(f, picks) {
    const terms = f.terms || [];
    const perTerm = f.state === 'changed' && terms.length > 0 && f.count === terms.length;      // every changed term is listed: they can be chosen one by one
    const fileTick = h('input', { type: 'checkbox', title: 'Include in the commit' }); fileTick.checked = f.state !== 'conflict';
    const termTicks = new Map();
    picks.set(f.path, { file: fileTick, terms: termTicks, perTerm });
    const sure = (label, run) => {                      // a second click does it: the change is gone afterwards
      const b = h('button', { class: 'more git-revert', type: 'button' }, label);
      let timer = null;
      b.addEventListener('click', async () => {
        if (!allowed()) return;
        if (!b.classList.contains('armed')) { b.classList.add('armed'); b.textContent = 'Sure? Click again'; timer = setTimeout(() => { b.classList.remove('armed'); b.textContent = label; }, 4000); return; }
        clearTimeout(timer); b.disabled = true;
        try { st = await run(); paintButton(); await refreshFiles(); if (S && R.reloadView) await R.reloadView({}); paint(); } catch (err) { paint(err.message); }
      });
      return b;
    };
    fileTick.addEventListener('click', e => e.stopPropagation());
    if (perTerm) terms.forEach(t => {
      const tick = h('input', { type: 'checkbox', title: 'Include this term in the commit' }); tick.checked = fileTick.checked;
      termTicks.set(t.iri, tick);
      tick.addEventListener('change', () => { fileTick.checked = [...termTicks.values()].some(x => x.checked); fileTick.indeterminate = fileTick.checked && [...termTicks.values()].some(x => !x.checked); });
    });
    const made = new Map();                              // a term's row is built when it is first shown
    const rowOf = t => {
      if (made.has(t.iri)) return made.get(t.iri);
      const row = h('div', { class: 'git-trow' }), item = h('div', { class: 'git-titem' }, row);
      let grid = null;
      const compare = h('button', { class: 'more', type: 'button', title: 'The last commit and now, side by side' }, 'Compare');
      compare.addEventListener('click', async () => {
        if (grid) { grid.hidden = !grid.hidden; compare.textContent = grid.hidden ? 'Compare' : 'Hide'; row.classList.toggle('open', !grid.hidden); return; }
        grid = h('div', { class: 'git-cmp' }, h('span', { class: 'hint' }, 'Loading…'));
        item.append(grid); compare.textContent = 'Hide'; row.classList.add('open');
        try {
          const d = await api(`/api/git/term-diff?path=${encodeURIComponent(f.path)}&iri=${encodeURIComponent(t.iri)}`);
          if (!R.diffGrid) { grid.replaceChildren(h('span', { class: 'hint' }, 'The comparison is not available.')); return; }
          const cmp = R.diffGrid(d.display, d.before, d.after, 'Last commit', 'Now');
          grid.replaceChildren(R.diffBadges ? h('div', { class: 'git-cmphead' }, R.diffBadges(cmp.removed, cmp.added)) : '', cmp.grid);
        } catch (err) { grid.replaceChildren(h('span', { class: 'hint dt-bad' }, err.message)); }
      });
      row.append(perTerm ? termTicks.get(t.iri) : h('span', { class: 'git-notick' }), h('span', { class: 'ftag git-kind ' + t.kind }, KIND[t.kind]),
        h('code', { class: 'git-tname', title: t.iri }, t.display),
        h('span', { class: 'git-tacts' }, compare, f.file ? h('button', { class: 'more', type: 'button', onclick: () => showTerm(f.file, t.iri) }, 'History') : null,
          f.state === 'changed' ? sure('Revert', () => send('/api/git/revert-term', { path: f.path, iri: t.iri })) : null));
      made.set(t.iri, item);
      return item;
    };
    fileTick.addEventListener('change', () => { fileTick.indeterminate = false; termTicks.forEach(x => { x.checked = fileTick.checked; }); });
    const FIRST = 50;
    const list = h('div', { class: 'git-tlist' }), arrow = h('span', { class: 'git-arrow', 'aria-hidden': 'true' }, '▸');
    let open = false, all = false, query = '';
    const card = h('div', { class: 'git-file' });
    function fill() {
      arrow.textContent = open ? '▾' : '▸'; headBtn.setAttribute('aria-expanded', String(open)); list.hidden = !open;
      if (!open) return;
      const hits = query ? terms.filter(t => t.display.toLowerCase().includes(query)) : terms;
      const shown = all || query ? hits.slice(0, query && !all ? 200 : hits.length) : hits.slice(0, FIRST);
      const rest = hits.length - shown.length, hidden = f.count != null ? f.count - terms.length : 0;
      list.replaceChildren(...shown.map(rowOf),
        ...(rest > 0 ? [h('button', { class: 'more git-showall', type: 'button', onclick: () => { all = true; fill(); } }, `Show all ${hits.length.toLocaleString()}`)] : []),
        ...(hidden > 0 && !query ? [h('p', { class: 'hint git-moreterms' }, `and ${hidden.toLocaleString()} more. With this many, the file is committed as a whole.`)] : []),
        ...(!hits.length ? [h('p', { class: 'hint git-moreterms' }, terms.length ? 'No term matches.' : 'No terms to show for this file.')] : []));
    }
    const n = k => terms.filter(t => t.kind === k).length;
    const counted = f.count != null && f.count === terms.length;
    const parts = counted ? [['added', 'new'], ['changed', 'changed'], ['removed', 'removed']].map(([k, w]) => [k, n(k), w]).filter(x => x[1]) : [];
    const headBtn = h('button', { class: 'git-fopen', type: 'button', title: 'Show or hide the terms', onclick: () => { open = !open; fill(); } },
      arrow, h('code', { title: f.path }, f.path), h('span', { class: 'ftag git-' + f.state }, f.state),
      parts.length ? h('span', { class: 'git-counts' }, parts.map(([k, c, w]) => h('span', { class: k }, `${c.toLocaleString()} ${w}`)))
        : f.count != null ? h('span', { class: 'hint' }, count(f.count, 'term')) : null);
    card.append(h('div', { class: 'git-fhead' }, fileTick, headBtn,
      f.state === 'changed' || f.state === 'deleted' ? h('span', { class: 'git-tacts' }, sure('Revert file', () => send('/api/git/revert-file', { path: f.path }))) : null), list);
    fill();
    // the search field: a file stays when its path or one of its terms matches, and opens on its matches
    card.find = q => {
      query = q; all = false;
      const inPath = f.path.toLowerCase().includes(q), inTerms = q && terms.some(t => t.display.toLowerCase().includes(q));
      card.hidden = !!q && !inPath && !inTerms;
      if (q && !inTerms) query = '';
      if (q) open = !!inTerms;
      fill();
      return !card.hidden;
    };
    return card;
  }

  // an action that changes something: the button waits, the answer becomes the new state, files on screen follow
  function action(label, cls, run, reload) {
    const b = h('button', { class: 'btn' + (cls ? ' ' + cls : ''), type: 'button' }, label);
    b.addEventListener('click', async () => {
      if (!allowed()) return;
      b.disabled = true; const was = b.textContent; b.textContent = label + '…';
      try {
        const got = await run();
        if (got === false) { b.disabled = false; b.textContent = was; return; }
        st = got; paintButton();
        if (reload) { await refreshFiles(); if (S && R.reloadView) await R.reloadView({}); }
        paint();
      } catch (err) {
        if (err.code === 'sign_in') failed = { run, reload };
        await refresh();                                 // part of it may have gone through (a commit before a push that failed)
        if (reload) { await refreshFiles(); if (S && R.reloadView) await R.reloadView({}); }
        if (st && st.busy) { tab = 'changes'; paint(err.code === 'conflict' || err.code === 'busy' ? null : err.message); return; }
        paint(err.message);
      }
    });
    return b;
  }

  // The passphrase of an SSH key. The app keeps it in memory until it closes; it is never stored.
  let failed = null;                                     // the action that could not sign in, to run again with the passphrase
  function keyBox() {
    if (!failed) return null;
    const again = failed;
    const pass = h('input', { type: 'password', autocomplete: 'off', placeholder: 'Passphrase of your SSH key', 'aria-label': 'Passphrase of your SSH key' });
    const go = h('button', { class: 'btn primary', type: 'button' }, 'Try again');
    const run = async () => {
      if (!pass.value) { pass.focus(); return; }
      go.disabled = true; go.textContent = 'Trying…';
      try {
        await send('/api/git/passphrase', { passphrase: pass.value });
        failed = null;
        st = await again.run(); paintButton();
        if (again.reload) { await refreshFiles(); if (S && R.reloadView) await R.reloadView({}); }
        paint();
      } catch (err) { if (err.code === 'sign_in') failed = again; if (st) st.passphrase = true; paint(err.message); }
    };
    go.addEventListener('click', run);
    pass.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); run(); } });
    setTimeout(() => pass.focus(), 0);
    return h('div', { class: 'git-key' }, pass, go, h('span', { class: 'dt-muted' }, 'Kept until the app closes. Not saved.'));
  }

  const withTitle = (el, title) => { el.title = title; return el; };
  let checkNote = '';                                    // why the shared repository could not be looked at when the screen opened
  let way = 'clone';                                     // which of the ways to begin is open
  const typed = { url: '', folder: '', remote: '' };          // what was typed stays when an attempt fails and the screen is drawn again
  function paintSetup(error) {
    const url = text(typed.url, { placeholder: 'git@github.com:you/ontology.git  or  https://github.com/you/ontology.git' });
    // where on this computer the repository is put: only where the app can reach the computer's folders
    const local = typeof LOCAL_FILES !== 'undefined' && LOCAL_FILES;
    const folder = text(typed.folder, { placeholder: 'Leave empty to keep it with the app’s workspaces' });
    // the desktop app shows the computer's own folder dialog; in a browser the app's own folder list does the same job
    const choose = h('button', { class: 'btn', type: 'button', onclick: async () => { const p = await R.pickPath({ folder: true, title: 'Folder to put the repository in' }); if (p) { folder.value = p; typed.folder = p; } } }, 'Browse…');
    const remote = text(typed.remote, { placeholder: 'git@github.com:you/new-repository.git' });
    for (const [k, el] of [['url', url], ['folder', folder], ['remote', remote]]) el.addEventListener('input', () => { typed[k] = el.value; });
    // three ways to begin, one chosen at a time; only the chosen one shows its fields
    const cloneBtn = action('Clone', 'primary', async () => {
      if (!url.value.trim()) { paintSetup('Give the address of the repository.'); return false; }
      const got = await send('/api/git/clone', { url: url.value, folder: local ? folder.value : '' });
      toast(`Got the repository as the workspace ${got.workspace.name}.`);
      setTimeout(() => location.reload(), 600);              // another workspace is now the active one: the page starts on it
      return got;
    });
    const openBtn = action('Open folder…', 'primary', async () => {
      const path = await R.pickPath({ folder: true, title: 'Folder of the repository' });
      if (!path) return false;
      const made = await send('/api/workspaces/folder', { path });
      toast(`Opened ${made.name}.`);
      setTimeout(() => location.reload(), 600);              // another workspace is now the active one
      return await api('/api/git');
    });
    const startBtn = action('Start tracking', 'primary', () => send('/api/git/init', { remote: remote.value }));
    const WAYS = [
      ['clone', 'Clone', 'Download a repository from a server.', () => [field('Repository address (SSH or HTTPS)', url),
        local ? h('div', { class: 'git-setrow one' }, field('Put it in this folder (optional)', folder), choose) : null,
        h('div', { class: 'git-wayfoot' }, h('span', { class: 'dt-muted' }, 'Opens as a new workspace.'), cloneBtn)]],
      ...(local ? [['open', 'Open', 'Use a repository already on this computer.', () => [
        h('div', { class: 'git-wayfoot' }, h('span', { class: 'dt-muted' }, 'The folder stays where it is.'), openBtn)]]] : []),
      ['start', 'Start', 'Put this workspace under Git.', () => [field('Address of an empty repository to share to (optional)', remote),
        h('div', { class: 'git-wayfoot' }, h('span', { class: 'dt-muted' }, 'Nothing is uploaded until you push.'), startBtn)]],
    ];
    if (!WAYS.some(w => w[0] === way)) way = 'clone';
    const fields = h('div', { class: 'git-waybody' }, WAYS.find(w => w[0] === way)[3]().filter(Boolean));
    const cards = h('div', { class: 'git-ways', role: 'radiogroup', 'aria-label': 'How to begin' }, WAYS.map(([k, title, line]) =>
      h('button', { type: 'button', role: 'radio', class: 'as-card git-way' + (k === way ? ' on' : ''), 'aria-checked': String(k === way), onclick: () => { way = k; paintSetup(); } },
        h('span', { class: 'as-radio', 'aria-hidden': 'true' }), h('span', { class: 'as-cardtext' }, h('strong', {}, title), h('span', {}, line)))));
    body.replaceChildren(...[h('h2', {}, 'Git'),
      h('p', { class: 'chg-note' }, 'Work on the same files with others. Choose how to begin.'),
      error ? h('p', { class: 'err' }, error) : null, keyBox(),
      cards, fields,
      h('div', { class: 'foot' }, h('button', { class: 'btn', type: 'button', onclick: () => dlg.close() }, 'Close'))].filter(Boolean));
  }

  let tab = 'changes';
  const TABS = [['changes', 'Changes'], ['history', 'History'], ['branches', 'Branches'], ['settings', 'Settings']];
  const close = () => h('div', { class: 'foot' }, h('button', { class: 'btn', type: 'button', onclick: () => dlg.close() }, 'Close'));
  const head = () => [h('h2', {}, 'Git'),
    h('div', { class: 'dt-tabs', role: 'tablist' }, TABS.map(([k, label]) => h('button', { type: 'button', role: 'tab', class: k === tab ? 'on' : null, onclick: () => { tab = k; paint(); } }, label)),
      h('span', { class: 'git-branch big git-here', title: 'The branch you are on' }, st.branch))];
  const dateOf = iso => fmtDate(iso);
  const commitRow = (c, onclick) => h('button', { class: 'git-commitrow', type: 'button', onclick }, h('code', {}, c.id), h('span', { class: 'what', title: c.what }, c.what + (c.merge ? '  (merge)' : '')),
    h('span', { class: 'who' }, c.who), h('span', { class: 'when' }, dateOf(c.when)));

  // --- History: the commits drawn as lines of work, newest on top; one commit opened shows the terms it changed ---
  // Each line of work keeps a column of its own. A commit sits on its line; where a branch starts or is merged,
  // lines split and join. `lanes` holds, per column, the commit that column is waiting for next.
  const LANE_COLORS = ['#5B8FF9', '#E8B04A', '#6CCB7A', '#F0787F', '#B07CFF', '#4FC3D9', '#F29F5B', '#9AA7B8'];
  const LANE_W = 14, ROW_H = 30;
  function drawRow(c, lanes) {
    const before = lanes.slice();
    let col = before.indexOf(c.full);
    if (col < 0) { col = before.indexOf(null); if (col < 0) col = before.length; }
    const after = before.slice();
    while (after.length <= col) after.push(null);
    for (let i = 0; i < after.length; i++) if (after[i] === c.full) after[i] = null;      // every line that led to this commit ends in it
    const into = [];                                                                      // the columns its parents continue in
    c.parents.forEach((p, n) => {
      let k = after.indexOf(p);
      if (k < 0) { k = n === 0 && after[col] == null ? col : after.indexOf(null); if (k < 0) k = after.length; after[k] = p; }
      into.push(k);
    });
    while (after.length && after[after.length - 1] == null) after.pop();
    const width = Math.max(before.length, after.length, col + 1);
    const x = i => i * LANE_W + LANE_W / 2, mid = ROW_H / 2, color = i => LANE_COLORS[i % LANE_COLORS.length];
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('width', String(width * LANE_W + 4)); svg.setAttribute('height', String(ROW_H)); svg.setAttribute('class', 'git-graph');
    const line = (x1, y1, x2, y2, i) => {
      const el = document.createElementNS(ns, 'path');
      // straight down its own column; a smooth bend where it changes column
      el.setAttribute('d', x1 === x2 ? `M${x1} ${y1} L${x2} ${y2}` : `M${x1} ${y1} C${x1} ${(y1 + y2) / 2}, ${x2} ${(y1 + y2) / 2}, ${x2} ${y2}`);
      el.setAttribute('stroke', color(i)); el.setAttribute('stroke-width', '2'); el.setAttribute('fill', 'none');
      svg.append(el);
    };
    before.forEach((h_, i) => {
      if (h_ == null) return;
      if (h_ === c.full) line(x(i), 0, x(col), mid, i);                // a line arriving at this commit
      else line(x(i), 0, x(i), ROW_H, i);                              // a line passing by
    });
    into.forEach(k => line(x(col), mid, x(k), ROW_H, k === col ? col : k));
    const dot = document.createElementNS(ns, 'circle');
    dot.setAttribute('cx', String(x(col))); dot.setAttribute('cy', String(mid)); dot.setAttribute('r', c.merge ? '3.5' : '4.5');
    dot.setAttribute('fill', c.merge ? 'var(--surface)' : color(col)); dot.setAttribute('stroke', color(col)); dot.setAttribute('stroke-width', '2');
    svg.append(dot);
    lanes.length = 0; lanes.push(...after);
    return svg;
  }
  const refTag = r => {
    const here = r.startsWith('HEAD -> '), name = r.replace('HEAD -> ', '').replace('tag: ', '');
    return h('span', { class: 'git-ref' + (here ? ' here' : r.startsWith('tag: ') ? ' tag' : name.includes('/') ? ' remote' : ''), title: here ? 'You are here' : r.startsWith('tag: ') ? 'Tag' : name.includes('/') ? 'In the shared repository' : 'Branch' }, name);
  };
  let allBranches = false;
  async function paintHistory(error) {
    const list = h('div', { class: 'git-log tall graph' }), more = h('button', { class: 'btn', type: 'button' }, 'Show older');
    const lanes = [];
    let shown = 0;
    async function fill() {
      try {
        const r = await api(`/api/git/history?limit=60&skip=${shown}&all=${allBranches}`);
        list.append(...r.commits.map(c => h('button', { class: 'git-commitrow graph', type: 'button', onclick: () => showCommit(c.id) },
          drawRow(c, lanes), h('span', { class: 'what', title: c.what }, c.refs.map(refTag), c.what),
          h('span', { class: 'who' }, c.who), h('span', { class: 'when' }, dateOf(c.when)), h('code', {}, c.id))));
        shown += r.commits.length; more.hidden = !r.more;
        // the graph takes the same room in every row, so the messages start in one line
        const graphs = [...list.querySelectorAll('svg.git-graph')], widest = Math.max(0, ...graphs.map(g => +g.getAttribute('width')));
        graphs.forEach(g => { g.style.marginRight = (widest - +g.getAttribute('width')) + 'px'; });
        if (!shown) list.replaceChildren(h('p', { class: 'dt-empty' }, 'No commits yet.'));
      } catch (err) { list.replaceChildren(h('p', { class: 'err' }, err.message)); more.hidden = true; }
    }
    more.addEventListener('click', fill);
    const all = h('input', { type: 'checkbox' }); all.checked = allBranches;
    all.addEventListener('change', () => { allBranches = all.checked; paintHistory(); });
    body.replaceChildren(...[...head(), error ? h('p', { class: 'err' }, error) : null,
      h('div', { class: 'dt-bar' }, h('span', { class: 'chg-note' }, 'Each line is a line of work; lines join where branches were merged. Click a commit to see which terms it changed.'),
        h('label', { class: 'dt-check' }, all, ' All branches')),
      list, h('div', { class: 'dt-bar' }, h('span', {}), more), close()].filter(Boolean));
    await fill();
  }
  async function showCommit(id) {
    body.replaceChildren(...head(), h('p', { class: 'chg-note' }, 'Loading…'));
    try {
      const c = await api('/api/git/commit/' + id);
      body.replaceChildren(...[...head(),
        h('div', { class: 'git-chead' }, h('strong', {}, c.what), h('div', { class: 'dt-muted' }, `${c.who} · ${dateOf(c.when)} · `, h('code', {}, c.id), c.merge ? ' · merge' : '')),
        c.more ? h('pre', { class: 'git-body' }, c.more) : null,
        c.files.length ? h('div', { class: 'git-list tall' }, c.files.map(f => fileRow(f))) : h('p', { class: 'dt-empty' }, 'This commit changed no files.'),
        h('div', { class: 'foot' }, h('button', { class: 'btn left', type: 'button', onclick: () => paintHistory() }, 'Back to history'), h('button', { class: 'btn', type: 'button', onclick: () => dlg.close() }, 'Close'))].filter(Boolean));
    } catch (err) { paintHistory(err.message); }
  }
  // --- one term through time ---
  const stmt = x => `${x.dir === 'in' ? '← ' : ''}${x.pDisplay}  ` + (x.value.blank ? '[ … ]' : x.value.iri ? x.value.display : JSON.stringify(x.value.v) + (x.value.lang ? '@' + x.value.lang : x.value.dt ? '^^' + x.value.dt : ''));
  async function showTerm(file, iri) {
    const back = tab;
    body.replaceChildren(...head(), h('p', { class: 'chg-note' }, 'Loading…'));
    try {
      const r = await api(`/api/git/term?file=${encodeURIComponent(file)}&iri=${encodeURIComponent(iri)}`);
      const inGraph = S && S.nodes.has(iri);
      body.replaceChildren(...[...head(),
        h('div', { class: 'git-chead' }, h('strong', {}, 'History of ', h('code', {}, r.display)), h('div', { class: 'dt-muted' }, 'in ', h('code', {}, r.file),
          inGraph ? [' · ', h('button', { class: 'more', type: 'button', onclick: () => { dlg.close(); selectNode(iri, { focus: true }); } }, 'show in the graph')] : null)),
        r.uncommitted ? h('p', { class: 'chg-note' }, 'It has changes here that are not committed yet.') : null,
        r.commits.length ? h('div', { class: 'git-list tall' }, r.commits.map(c => h('div', { class: 'git-file' },
          h('div', { class: 'git-fhead' }, h('span', { class: 'ftag git-' + (c.kind === 'added' ? 'new' : c.kind === 'removed' ? 'deleted' : 'changed') }, c.kind), h('strong', { class: 'git-what' }, c.what),
            h('span', { class: 'hint' }, `${c.who} · ${dateOf(c.when)}`), h('button', { class: 'more', type: 'button', title: 'Everything this commit changed', onclick: () => showCommit(c.id) }, c.id)),
          h('div', { class: 'git-diff' }, c.before.map(x => h('div', { class: 'del' }, '− ' + stmt(x))), c.after.map(x => h('div', { class: 'add' }, '+ ' + stmt(x)))))))
          : h('p', { class: 'dt-empty' }, 'No commit changed this term' + (r.searchedAll ? '.' : ' in the commits that were looked at.')),
        r.searchedAll ? null : h('p', { class: 'chg-note' }, 'Only the latest commits of this file were searched.'),
        h('div', { class: 'foot' }, h('button', { class: 'btn left', type: 'button', onclick: () => { tab = back; paint(); } }, 'Back'), h('button', { class: 'btn', type: 'button', onclick: () => dlg.close() }, 'Close'))].filter(Boolean));
    } catch (err) { tab = back; paint(err.message); }
  }

  // --- Branches: switch, start a new one, get one that others made ---
  async function paintBranches(error) {
    body.replaceChildren(...head(), h('p', { class: 'chg-note' }, 'Loading…'));
    let r;
    try { r = await api('/api/git/branches'); } catch (err) { body.replaceChildren(...head(), h('p', { class: 'err' }, err.message), close()); return; }
    const name = text('', { placeholder: 'Name of the new branch, e.g. add-suppliers' });
    const go = (label, cls, run) => action(label, cls, async () => { const got = await run(); tab = 'changes'; return got; }, true);
    const here = r.local.find(b => b.current), others = r.local.filter(b => !b.current);
    const line = (b, name, acts) => {
      const row = h('div', { class: 'git-brow' }, h('div', { class: 'git-bname' }, h('strong', { title: name }, name), h('span', { class: 'dt-muted', title: b.what }, [b.what, b.when ? dateOf(b.when) : ''].filter(Boolean).join(' · '))), h('span', { class: 'dt-acts' }, acts));
      row.dataset.find = name.toLowerCase();
      return row;
    };
    const rows = [
      ...others.map(b => line(b, b.name, [
        withTitle(go('Merge in', '', () => send('/api/git/merge', { other: b.name })), `Bring the commits of ${b.name} into ${r.current}`),
        withTitle(go('Rebase onto', '', () => send('/api/git/rebase', { other: b.name })), `Put your commits of ${r.current} on top of ${b.name}`),
        withTitle(go('Switch', '', () => send('/api/git/switch', { name: b.name })), `Go to ${b.name}`)])),
      ...r.remote.map(b => line(b, b.short, [h('span', { class: 'ftag' }, 'not here yet'), withTitle(go('Get and switch', '', () => send('/api/git/switch', { name: b.short })), `Download ${b.short} and go to it`)]))];
    const none = h('p', { class: 'dt-empty', hidden: '' }, 'No branch matches.');
    const find = h('input', { type: 'search', class: 'git-find', placeholder: 'Find a branch', 'aria-label': 'Find a branch', spellcheck: 'false' });
    find.addEventListener('input', () => { const q = find.value.trim().toLowerCase(); let any = false; rows.forEach(x => { x.hidden = !!q && !x.dataset.find.includes(q); any = any || !x.hidden; }); none.hidden = any; });
    body.dataset.tab = 'branches';
    body.replaceChildren(...[...head(), error ? h('p', { class: 'err' }, error) : null,
      here ? h('div', { class: 'git-bcard here' }, h('span', { class: 'dt-h2' }, 'You are on'), h('strong', { class: 'git-bcur', title: here.name }, here.name),
        h('span', { class: 'dt-muted' }, [here.what, here.when ? dateOf(here.when) : ''].filter(Boolean).join(' · '))) : null,
      rows.length ? h('div', { class: 'git-chbar' }, h('span', { class: 'dt-h2' }, `Other branches (${rows.length})`), rows.length > 5 ? find : null) : null,
      rows.length ? h('div', { class: 'git-legend' },
        h('span', {}, h('strong', {}, 'Merge in'), ' brings its commits into yours.'), h('span', {}, h('strong', {}, 'Rebase onto'), ' puts your commits on top of it.'),
        h('span', {}, h('strong', {}, 'Switch'), ' goes to it. Commit your changes first.')) : null,
      rows.length ? h('div', { class: 'git-blist' }, rows, none) : h('p', { class: 'dt-empty' }, 'No other branches yet.'),
      h('div', { class: 'dt-h2' }, 'Start a new branch'),
      h('div', { class: 'git-setrow one' }, field('It starts from the branch you are on', name), go('Create and switch', 'primary', () => send('/api/git/branch', { name: name.value }))),
      close()].filter(Boolean));
  }

  // --- a merge or rebase that stopped: choose a side where both changed, then it goes on. Abort puts everything back. ---
  function sure(label, cls, run) {                       // a second click does it
    const b = h('button', { class: 'btn ' + cls, type: 'button' }, label);
    let timer = null;
    b.addEventListener('click', async () => {
      if (!allowed()) return;
      if (!b.classList.contains('armed')) { b.classList.add('armed'); b.textContent = 'Sure? Click again'; timer = setTimeout(() => { b.classList.remove('armed'); b.textContent = label; }, 4000); return; }
      clearTimeout(timer); b.disabled = true;
      try { await run(); } catch (err) { await refresh(); paint(err.message); }
    });
    return b;
  }
  async function afterStep(got, done) {
    st = got; paintButton();
    await refreshFiles(); if (S && R.reloadView) await R.reloadView({});
    toast(st.busy ? `Step done. Next: step ${st.busy.step} of ${st.busy.steps}.` : done);
    paint();
  }
  async function showBusy(error) {
    body.dataset.tab = 'merge';
    body.replaceChildren(...head(), h('p', { class: 'chg-note' }, 'Looking at both sides…'));
    let r;
    try { r = await api('/api/git/conflicts'); } catch (err) { await refresh(); if (st && st.busy) { body.replaceChildren(...head(), h('p', { class: 'err' }, err.message), close()); return; } paint(err.message); return; }
    const busy = r.busy, rebase = busy.kind === 'rebase';
    const picks = [];                                    // one per term or whole file: { path, iri, side, set, off }
    const left = h('span', { class: 'dt-muted' });
    const sides = (pick, mineGone, theirsGone) => {
      const mine = h('button', { class: 'git-side', type: 'button', title: mineGone ? 'Your side has removed it' : 'Keep your version' }, mineGone ? 'Mine (removed)' : 'Mine');
      const theirs = h('button', { class: 'git-side', type: 'button', title: theirsGone ? 'Their side has removed it' : 'Take their version' }, theirsGone ? 'Theirs (removed)' : 'Theirs');
      pick.set = side => { pick.side = side; mine.classList.toggle('on', side === 'mine'); theirs.classList.toggle('on', side === 'theirs'); mine.setAttribute('aria-pressed', String(side === 'mine')); theirs.setAttribute('aria-pressed', String(side === 'theirs')); tell(); };
      mine.onclick = () => pick.set('mine'); theirs.onclick = () => pick.set('theirs');
      picks.push(pick);
      return h('span', { class: 'git-tacts git-sides' }, mine, theirs);
    };
    const go = action(rebase ? (busy.steps > busy.step ? 'Continue' : 'Finish rebase') : 'Finish merge', 'primary', async () => {
      const choices = {}, whole = {};
      for (const p of picks.filter(x => !x.off)) { if (p.iri) (choices[p.path] = choices[p.path] || {})[p.iri] = p.side; else whole[p.path] = p.side; }
      const got = await send(r.files.length ? '/api/git/resolve' : '/api/git/continue', { choices, whole });
      await afterStep(got, rebase ? 'Rebase finished.' : 'Merged.');
      return false;
    });
    const tell = () => {
      const live = picks.filter(p => !p.off), open = live.filter(p => !p.side).length;
      const mine = live.filter(p => p.side === 'mine').length, theirs = live.filter(p => p.side === 'theirs').length;
      left.textContent = open ? `${open.toLocaleString()} left to choose` : live.length ? `Chosen: ${mine} mine, ${theirs} theirs.` : '';
      go.disabled = open > 0;
    };
    const cards = r.files.map(f => {
      if (f.kind === 'file') {
        return h('div', { class: 'git-file' }, h('div', { class: 'git-fhead' }, h('code', { title: f.path }, f.path), h('span', { class: 'ftag git-conflict' }, 'whole file'),
          h('span', { class: 'hint git-what' }, 'Both sides changed this file. It is taken from one side as a whole.'), sides({ path: f.path, iri: null, side: null }, f.mineGone, f.theirsGone)));
      }
      const termPicks = [];
      const list = h('div', { class: 'git-tlist' }, f.terms.map(t => {
        const pick = { path: f.path, iri: t.iri, side: null };
        termPicks.push(pick);
        const cmp = R.diffGrid ? R.diffGrid(t.display, t.mine, t.theirs, 'Mine', 'Theirs') : null;
        return h('div', { class: 'git-titem' },
          h('div', { class: 'git-trow open' }, h('code', { class: 'git-tname', title: t.iri }, t.display), sides(pick, t.mineGone, t.theirsGone)),
          cmp ? h('div', { class: 'git-cmp' }, cmp.grid) : null);
      }));
      // the way out when a file cannot be put together term by term: one side for all of it
      const wholePick = { path: f.path, iri: null, side: null, off: true };
      const wholeRow = h('div', { class: 'git-trow open git-wholerow', hidden: '' }, h('span', { class: 'hint git-what' }, 'The whole file from one side. The other side’s changes to it are left out.'), sides(wholePick, false, false));
      const swap = h('button', { class: 'more', type: 'button' }, 'Whole file instead');
      swap.onclick = () => {
        wholePick.off = !wholePick.off; termPicks.forEach(x => { x.off = !wholePick.off; });
        list.hidden = !wholePick.off; wholeRow.hidden = wholePick.off; swap.textContent = wholePick.off ? 'Whole file instead' : 'Term by term instead'; tell();
      };
      return h('div', { class: 'git-file' },
        h('div', { class: 'git-fhead' }, h('code', { title: f.path }, f.path), f.terms.length ? h('span', { class: 'ftag git-conflict' }, count(f.terms.length, 'term') + ' to choose') : h('span', { class: 'ftag git-new' }, 'nothing to choose'),
          h('span', { class: 'hint git-what' }, (f.terms.length ? '' : 'Only lines clashed, no term. ') + `Go together by themselves: ${f.mineOnly.toLocaleString()} of yours, ${f.theirsOnly.toLocaleString()} of theirs`), h('span', { class: 'git-tacts' }, swap)),
        wholeRow, list);
    });
    const all = side => h('button', { class: 'btn', type: 'button', onclick: () => picks.filter(p => !p.off).forEach(p => p.set(side)) }, side === 'mine' ? 'All mine' : 'All theirs');
    const title = rebase ? `Rebase: step ${busy.step} of ${busy.steps}` : 'Merge';
    const about = rebase ? `Putting your commit “${busy.what}” on top of theirs.` : (busy.what || 'Bringing the other side into yours.');
    body.replaceChildren(...[...head(),
      h('div', { class: 'git-chbar' }, h('span', {}, h('strong', {}, title), h('span', { class: 'dt-muted' }, '  ' + about)),
        picks.length > 1 ? h('span', { class: 'dt-acts' }, all('mine'), all('theirs')) : null),
      h('p', { class: 'chg-note' }, cards.length ? 'Both sides changed what is listed here. Choose which version to keep. Abort puts everything back as it was.'
        : 'Nothing clashes any more. Press ' + go.textContent + ', or Abort to put everything back as it was.'),
      error ? h('p', { class: 'err' }, error) : null,
      cards.length ? h('div', { class: 'git-list main' }, cards) : null,
      h('div', { class: 'foot' }, h('span', { class: 'left' }, left),
        sure('Abort', 'git-abort', async () => { const got = await send('/api/git/abort'); await afterStep(got, 'Aborted. Everything is as it was before.'); }), go)].filter(Boolean));
    tell();
  }

  function paint(error) {
    body.dataset.tab = tab;
    if (st && st.repo && tab === 'history') { paintHistory(error); return; }
    if (st && st.repo && tab === 'branches') { paintBranches(error); return; }
    if (st && st.repo && tab === 'settings' && !st.busy) { paintSettings(error); return; }
    if (!st) { body.replaceChildren(h('h2', {}, 'Git'), h('p', { class: 'err' }, error || 'The state of the repository could not be read.'), h('div', { class: 'foot' }, h('button', { class: 'btn', type: 'button', onclick: () => dlg.close() }, 'Close'))); return; }
    if (!st.available) { body.replaceChildren(h('h2', {}, 'Git'), h('p', { class: 'chg-note' }, st.reason), h('div', { class: 'foot' }, h('button', { class: 'btn', type: 'button', onclick: () => dlg.close() }, 'Close'))); return; }
    if (!st.repo && st.refused) {
      // Git itself would not read the folder: say why, and offer the one step that settles it
      body.replaceChildren(h('h2', {}, 'Git'),
        h('p', { class: 'chg-note' }, 'This folder is a Git repository, but Git refuses to read it because the folder belongs to another user of this computer.'),
        h('p', { class: 'hint' }, 'If the folder is yours, tell Git to trust it. This adds it to Git’s list of safe folders.'),
        error ? h('p', { class: 'err' }, error) : null,
        h('div', { class: 'foot' }, h('button', { class: 'btn', type: 'button', onclick: () => dlg.close() }, 'Close'),
          action('Trust this folder', 'primary', () => send('/api/git/trust', {}))));
      return;
    }
    if (!st.repo) { paintSetup(error); return; }
    if (st.busy) { showBusy(error); return; }
    const picks = new Map();
    const cards = st.changed.map(f => changedFile(f, picks));
    const none = h('p', { class: 'dt-empty', hidden: '' }, 'Nothing matches.');
    const find = h('input', { type: 'search', class: 'git-find', placeholder: 'Find a term or file', 'aria-label': 'Find a term or file', spellcheck: 'false' });
    find.addEventListener('input', () => { const q = find.value.trim().toLowerCase(); none.hidden = cards.map(c => c.find(q)).some(Boolean); });
    const message = h('textarea', { rows: '2', placeholder: 'What did you change? (a few words)', spellcheck: 'true' });
    const who = st.name && st.email ? `${st.name} <${st.email}>` : '';
    const doCommit = async () => {
            // a file with some of its terms left out is committed in part; the rest stays as changes not committed yet
            const files = [];
            for (const [path, p] of picks) {
              if (!p.file.checked) continue;
              const chosen = [...p.terms].filter(([, t]) => t.checked).map(([iri]) => iri);
              files.push({ path, terms: p.perTerm && chosen.length < p.terms.size ? chosen : null });
            }
            if (!files.length) { paint('Tick at least one file or term.'); return false; }
            return send('/api/git/commit-chosen', { message: message.value, files });
    };
    const ago = iso => { const m = Math.round((Date.now() - new Date(iso).getTime()) / 60000); return m < 1 ? 'just now' : m < 60 ? `${m} min ago` : m < 1440 ? `${Math.round(m / 60)} h ago` : dateOf(iso); };
    const pull = () => send('/api/git/pull'), push = () => send('/api/git/push');
    const shared = !!st.upstream, canPush = !!st.remote && (st.ahead > 0 || (!st.upstream && st.log.length > 0));
    // the three steps of sharing work, and which one is next
    const steps = [['commit', 'Commit', st.changed.length === 0], ['pull', 'Pull', !shared || st.behind === 0], ['push', 'Push', !canPush]];
    const next = (steps.find(x => !x[2]) || [''])[0];
    const both = next === 'pull' && st.ahead > 0;       // their commits and yours: one click does both
    const big = {
      commit: [h('button', { class: 'btn primary git-big', type: 'button', onclick: () => { message.scrollIntoView({ block: 'nearest' }); message.focus(); } }, 'Commit changes'), `${count(st.changed.length, 'file')} changed. Say what you changed, then commit.`],
      pull: both ? [action('Sync', 'primary git-big', async () => { await pull(); return push(); }, true), `Takes ${count(st.behind, 'commit')} from others, then sends ${count(st.ahead, 'commit')} of yours.`]
        : [action(`Pull ${count(st.behind, 'commit')}`, 'primary git-big', pull, true), 'Others pushed new work. This brings it in.'],
      push: [action(st.ahead ? `Push ${count(st.ahead, 'commit')}` : 'Push', 'primary git-big', push), 'Sends your commits to the shared repository.'],
      '': [h('span', { class: 'git-allgood' }, '✓ ' + (shared ? 'All saved and shared' : st.remote ? 'All committed' : 'All committed')), shared ? 'Nothing waits here or in the shared repository.' : 'No shared repository yet: give its address under Settings.'],
    }[next];
    const counter = (n, label, cls) => h('div', { class: 'git-count' + (n ? ' ' + cls : '') }, h('strong', {}, Number(n).toLocaleString()), h('span', {}, label));
    const card = h('div', { class: 'git-card' },
      h('div', { class: 'git-where' }, h('span', { class: 'dt-h2' }, 'Branch'), h('strong', { title: st.branch }, st.branch),
        h('span', { class: 'dt-muted' }, checkNote ? '' : st.remote ? (st.checked ? `Checked ${ago(st.checked)}` : 'Not checked yet') : 'Only on this computer')),
      h('div', { class: 'git-counts3' }, counter(st.changed.length, 'changed', 'warn'), counter(shared ? st.behind : 0, 'to pull', 'info'), counter(st.ahead, 'to push', 'info')),
      h('div', { class: 'git-nextbox' }, big[0], h('span', { class: 'dt-muted' }, big[1])));
    const strip = h('ol', { class: 'git-steps' }, steps.map(([k, label, done], i) => h('li', { class: done ? 'done' : k === next ? 'now' : '' },
      h('span', { class: 'n' }, done ? '✓' : String(i + 1)), label)));
    const act = (icon, title, desc, run, reload) => {
      const b = action(title, 'git-act', run, reload);
      b.replaceChildren(h('span', { class: 'i', 'aria-hidden': 'true' }, icon), h('span', { class: 't' }, h('strong', {}, title), h('span', {}, desc)));
      return b;
    };
    const last = st.log[0];
    body.replaceChildren(...[
      ...head(),
      card,
      checkNote ? h('p', { class: 'git-note' }, checkNote) : null,
      error ? h('p', { class: 'err' }, error) : null, keyBox(),
      h('div', { class: 'git-row2' }, strip,
        st.remote ? h('div', { class: 'git-acts' },
          act('⟳', 'Fetch', 'Check for new work', () => { checkNote = ''; return send('/api/git/fetch'); }),
          shared ? act('↓', st.behind ? `Pull ${st.behind}` : 'Pull', st.pullMode === 'rebase' ? 'Bring it in, yours on top' : 'Bring it in', pull, true) : null,
          act('↑', st.ahead ? `Push ${st.ahead}` : 'Push', 'Send your commits', push),
          shared ? act('⇅', 'Sync', 'Pull, then push', async () => { await pull(); return push(); }, true) : null) : null),

      st.incoming.length ? h('div', { class: 'dt-h2' }, `From others, not here yet (${st.incoming.length})`) : null,
      st.incoming.length ? h('div', { class: 'git-list' }, st.incoming.map(f => fileRow({ ...f, file: null }))) : null,

      st.changed.length ? h('div', { class: 'git-chbar' }, h('span', { class: 'dt-h2' }, `Changed here since the last commit (${st.changed.length})`), find) : null,
      st.changed.length ? h('div', { class: 'git-list main' }, cards, none)
        : h('div', { class: 'git-empty' }, h('strong', {}, 'No changes to commit'), h('span', {}, 'Saved edits show up here.'),
          last ? h('span', { class: 'dt-muted' }, `Last commit: “${last.what}” · ${last.who} · ${dateOf(last.when)}`) : null),
      st.changed.length ? h('div', { class: 'git-commit' }, message,
        h('div', { class: 'dt-bar' }, who ? h('span', { class: 'dt-muted' }, 'As ' + who) : h('button', { class: 'more', type: 'button', onclick: () => { tab = 'settings'; paint(); } }, 'Give your name under Settings first'),
          h('span', { class: 'dt-acts' },
            st.remote ? withTitle(action('Commit and push', '', async () => { const got = await doCommit(); if (got === false) return false; st = got; return push(); }), 'Commit what is ticked, then send it to the shared repository') : null,
            action('Commit', 'primary', () => doCommit())))) : null,
      close()].filter(Boolean));
  }

  function paintSettings(error) {
    const who = st.name && st.email;
    const nameIn = text(st.name, { placeholder: 'Your name' }), mailIn = text(st.email, { placeholder: 'you@example.org' });
    const remoteIn = text(st.remote, { placeholder: 'git@github.com:you/ontology.git' });
    const modeIn = h('select', {}, h('option', { value: 'merge' }, 'Merge: keeps both lines of work and joins them (the usual way)'), h('option', { value: 'rebase' }, 'Rebase: puts your commits on top of theirs, one straight line'));
    modeIn.value = st.pullMode || 'merge';
    modeIn.addEventListener('change', async () => { try { st = await send('/api/git/pull-mode', { mode: modeIn.value }); toast('Saved.'); } catch (err) { paint(err.message); } });
    const passIn = h('input', { type: 'password', autocomplete: 'off', placeholder: st.passphrase ? '••••••••' : '' });
    const row = (title, about, ...controls) => h('div', { class: 'git-setcard' }, h('div', { class: 'git-sethead' }, h('strong', {}, title), h('span', { class: 'dt-muted' }, about)), ...controls);
    body.replaceChildren(...[...head(), error ? h('p', { class: 'err' }, error) : null,
      row('You', who ? 'Shown on your commits.' : 'Needed before you can commit.',
        h('div', { class: 'git-setrow' }, field('Name', nameIn), field('Email', mailIn), action('Save', who ? '' : 'primary', () => send('/api/git/identity', { name: nameIn.value, email: mailIn.value })))),
      row('Shared repository', 'Where commits are pushed to and pulled from.',
        h('div', { class: 'git-setrow one' }, field('Address (SSH or HTTPS)', remoteIn), action('Save', '', () => send('/api/git/remote', { remote: remoteIn.value })))),
      row('Pulling', 'How Pull brings in the work of others.', h('div', { class: 'git-setrow one' }, modeIn, h('span', {}))),
      row('SSH key passphrase', st.passphrase ? 'Given. Kept until the app closes, never saved.' : 'Only if your key has one. Kept until the app closes, never saved.',
        h('div', { class: 'git-setrow one' }, passIn, h('span', { class: 'dt-acts' }, action('Use', '', () => (passIn.value ? send('/api/git/passphrase', { passphrase: passIn.value }) : false)),
          st.passphrase ? action('Forget', '', () => { failed = null; return send('/api/git/passphrase', { passphrase: '' }); }) : null))),
      close()].filter(Boolean));
  }

  btn.addEventListener('click', async () => {
    tab = 'changes';
    body.replaceChildren(h('h2', {}, 'Git'), h('p', { class: 'chg-note' }, 'Loading…'));
    if (!dlg.open) dlg.showModal();
    await refresh();
    paint();
    // look what others pushed, quietly, unless that was done a minute ago
    if (st && st.repo && st.remote && !st.busy && (!st.checked || Date.now() - new Date(st.checked).getTime() > 60000)) {
      try { st = await send('/api/git/fetch'); checkNote = ''; paintButton(); }
      catch (err) { checkNote = 'Could not check for changes: ' + err.message; if (err.code === 'sign_in' && !failed) failed = { run: () => send('/api/git/fetch') }; }
      if (dlg.open && tab === 'changes' && st && !st.busy && !body.querySelector('textarea')?.value) paint(failed ? 'Checking for changes needs your sign-in.' : undefined);
    }
  });
  R.hooks.view.push(() => { refresh(); });
  refresh();
}

if (window.OntoDesk && window.OntoDesk.ready) startGit(); else document.addEventListener('ontodesk-ready', startGit, { once: true });
})();
