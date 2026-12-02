/* Versions add-on for the OntoDesk.
   A workspace file that is replaced (same file name uploaded again) or saved keeps its earlier contents.
   This shows them: per file (Changes -> History) and per term (Inspector -> History), and lets the user go back. */
(() => {
'use strict';

function start() {
  const R = window.OntoDesk;
  const { h, api, toast } = R;
  const post = (path, body) => api(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const when = iso => { try { return iso ? new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' }) : ''; } catch (_) { return iso || ''; } };
  const size = n => (n < 1024 ? n + ' B' : n < 1048576 ? (n / 1024).toFixed(0) + ' KB' : (n / 1048576).toFixed(1) + ' MB');
  const openFiles = () => (R.state() ? R.state().files : []);
  const isOpen = id => openFiles().some(f => f.id === id);
  let busy = false;
  const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;

  // ---------- versions of a file ----------
  const body = h('div', { class: 'body' });
  const dlg = h('dialog', { class: 'ontodesk wide' }, body);
  document.body.append(dlg);

  const allowed = () => !R.guardEdit || R.guardEdit();      // the Read-only switch (static/editor.js)
  async function goBackFile(file, v, btn) {
    if (busy || !allowed()) return;
    if (!btn.classList.contains('armed')) {
      btn.classList.add('armed'); btn.textContent = 'Switch to version ' + v.n + '?';
      setTimeout(() => { btn.classList.remove('armed'); btn.textContent = 'Switch to this version'; }, 3500);
      return;
    }
    busy = true;
    try {
      const r = await post('/api/restore', { file: file.id, version: v.n });
      toast(`${file.name} is now at version ${r.version}. The version you left is still in the list.`);
      dlg.close();
      await R.refreshFiles();
      if (isOpen(file.id)) await R.reloadView({});
    } catch (err) { toast(err.message, true); }
    finally { busy = false; }
  }

  async function openVersions(file) {
    body.replaceChildren(h('h2', {}, 'Versions'), h('p', { class: 'sub' }, file.name), h('p', { class: 'chg-note' }, 'Loading…'));
    if (!dlg.open) dlg.showModal();
    let data;
    try { data = await api('/api/versions?file=' + encodeURIComponent(file.id)); }
    catch (err) { body.replaceChildren(h('h2', {}, 'Versions'), h('p', { class: 'chg-note' }, err.message), h('div', { class: 'foot' }, h('button', { class: 'btn', type: 'button', onclick: () => dlg.close() }, 'Close'))); return; }
    let changes = {};
    try { for (const c of (await api('/api/versions/changes?file=' + encodeURIComponent(file.id))).versions) changes[c.n] = c; } catch (_) { changes = {}; }
    // what a version changed against the one before it: a line of counts, the terms as buttons, one term side by side
    const changeBox = v => {
      const c = changes[v.n];
      if (!c || c.comparedWith == null) return h('div', { class: 'ver-why' }, 'The oldest version kept: nothing earlier to compare it with.');
      const total = c.changed + c.added + c.removed;
      if (!total) return h('div', { class: 'ver-why' }, `Same statements as version ${c.comparedWith}; only the text layout differs.`);
      const text = [c.changed ? plural(c.changed, 'term changed', 'terms changed') : null, c.added ? c.added + ' added' : null, c.removed ? c.removed + ' removed' : null].filter(Boolean).join(' · ');
      const detail = h('div', { class: 'x-pane', hidden: true });
      const toggle = h('button', { class: 'btn', type: 'button' }, 'Show what changed');
      let built = false;
      toggle.addEventListener('click', () => {
        detail.hidden = !detail.hidden;
        toggle.textContent = detail.hidden ? 'Show what changed' : 'Hide';
        if (built || detail.hidden) return;
        built = true;
        const view = h('div', { class: 'x-view' });
        const buttons = [];
        const show = async (term, btn) => {
          buttons.forEach(b => b.classList.toggle('on', b === btn));
          view.replaceChildren(h('p', { class: 'chg-note' }, 'Loading…'));
          try {
            const one = await api(`/api/versions/term?file=${encodeURIComponent(file.id)}&version=${v.n}&iri=${encodeURIComponent(term.iri)}`);
            const d = diffGrid(one.display, one.before, one.after, 'Version ' + one.comparedWith, 'Version ' + one.version);
            view.replaceChildren(d.grid, h('p', { class: 'chg-note' }, diffBadges(d.removed, d.added), `  ${one.display} in version ${one.version}, against version ${one.comparedWith}.`));
          } catch (err) { view.replaceChildren(h('p', { class: 'chg-note' }, err.message)); }
        };
        const cls = { changed: 'changed', added: 'onlyWorkspace', removed: 'onlyOntology' }, sign = { changed: '~', added: '+', removed: '−' };
        const list = h('div', { class: 'x-terms' }, c.terms.map(term => {
          const b = h('button', { class: 'x-term ' + cls[term.kind], type: 'button', title: term.iri + ' · ' + term.kind }, h('span', { class: 'x-k' }, sign[term.kind]), term.display);
          b.addEventListener('click', () => show(term, b));
          buttons.push(b);
          return b;
        }), c.more ? h('span', { class: 'ver-when' }, `… and ${c.more} more`) : null);
        detail.append(list, view);
        if (c.terms.length) show(c.terms[0], buttons[0]);
      });
      return h('div', { class: 'ver-chg' }, h('div', { class: 'ver-chg-h' }, h('span', {}, `Against version ${c.comparedWith}: ${text}.`), toggle), detail);
    };
    const rows = data.versions.slice().reverse().map(v => {
      const btn = v.current ? null : h('button', { class: 'btn', type: 'button' }, 'Switch to this version');
      if (btn) btn.addEventListener('click', () => goBackFile(file, v, btn));
      return h('div', { class: 'ver' + (v.current ? ' cur' : '') },
        h('div', { class: 'ver-h' }, h('strong', {}, 'Version ' + v.n), v.current ? h('span', { class: 'ver-chip on' }, 'current') : null,
          h('span', { class: 'ver-when' }, [v.reason, when(v.saved)].filter(Boolean).join(' · ')), h('span', { class: 'ver-when' }, size(v.size))),
        changeBox(v),
        btn ? h('div', { class: 'ver-act' }, btn) : null);
    });
    // removes the earlier versions of this file and of its terms; the file itself and unsaved edits stay
    const earlier = data.versions.filter(v => !v.current).length;
    const clearLabel = 'Clear this file\u2019s history…';
    const clearBtn = h('button', { class: 'btn ver-clear', type: 'button', title: 'Remove the earlier versions of this file and of its terms. What the file contains now stays, and so do unsaved edits.' }, clearLabel);
    clearBtn.addEventListener('click', async () => {
      if (busy || !allowed()) return;
      if (!clearBtn.classList.contains('armed')) {
        clearBtn.classList.add('armed'); clearBtn.textContent = `Remove ${plural(earlier, 'earlier version', 'earlier versions')}?`;
        setTimeout(() => { clearBtn.classList.remove('armed'); clearBtn.textContent = clearLabel; }, 5000);
        return;
      }
      busy = true;
      try {
        const r = await post('/api/clear', { what: 'file', file: file.id });
        toast(`Removed ${plural(r.versions, 'earlier version', 'earlier versions')} of ${file.name}. The file itself is unchanged.`);
        dlg.close();
        await R.refreshFiles();
        if (isOpen(file.id)) await R.reloadView({});
      } catch (err) { toast(err.message, true); }
      finally { busy = false; }
    });
    body.replaceChildren(
      h('h2', {}, 'Versions'),
      h('p', { class: 'sub' }, data.name),
      h('p', { class: 'chg-note' }, `New content (an upload with the same file name, or saved changes) becomes a new version. `
        + `Switching to another version does not make a new one: it only changes which version is the current one. `
        + `The current version and ${data.keep} others are kept. To see what changed for one term, open the file and select the term: its history is in the Inspector.`),
      h('div', { class: 'chg-list' }, rows),
      h('div', { class: 'foot' }, earlier ? clearBtn : null, h('button', { class: 'btn', type: 'button', onclick: () => dlg.close() }, 'Close')));
  }
  R.openVersions = openVersions;

  // A side-by-side comparison in the manner of a code diff: one statement per line, written as Turtle. `left` is how
  // the term is now, `right` how it would be. Lines only on the left (red) go away, lines only on the right (green)
  // come in; unchanged lines sit next to each other.
  const ttlValue = v => (v.blank ? '[ … ]' : v.iri ? v.display : JSON.stringify(v.v) + (v.lang ? '@' + v.lang : v.dt ? '^^' + v.dt : ''));
  const ttlLine = st => `${st.pDisplay} ${ttlValue(st.value)}`;
  function diffGrid(display, left, right, leftTitle, rightTitle) {
    const L = new Set(left.map(ttlLine)), Rt = new Set(right.map(ttlLine));
    const rdfType = t => (t.startsWith('rdf:type ') ? 0 : 1);
    const lines = [...new Set([...L, ...Rt])].sort((a, b) => rdfType(a) - rdfType(b) || a.localeCompare(b));
    // the term's own line is on a side only when the term exists there
    const rows = [{ text: display, kind: !L.size ? 'add' : !Rt.size ? 'rem' : 'same' },
      ...lines.map(t => ({ text: '    ' + t + ' ;', kind: !Rt.has(t) ? 'rem' : !L.has(t) ? 'add' : 'same' }))];
    let ln = 0, rn = 0;
    const cell = (show, n, sign, text, cls) => h('div', { class: 'df-cell ' + cls },
      h('span', { class: 'df-n' }, show ? String(n) : ''), h('span', { class: 'df-s' }, show ? sign : ''), h('span', { class: 'df-t' }, show ? text : ''));
    const grid = h('div', { class: 'df-grid' }, h('div', { class: 'df-head' }, leftTitle), h('div', { class: 'df-head' }, rightTitle));
    // Shown: the term's own line, every changed line, and one unchanged line on each side of a change. A longer
    // stretch of unchanged lines is folded into one row that opens on a click, as in a code review.
    const changed = rows.map(r => r.kind !== 'same');
    const keep = rows.map((r, i) => i === 0 || changed[i] || !!changed[i - 1] || !!changed[i + 1]);
    const anyChange = changed.some(Boolean);
    let hunk = 0, folded = [];
    const closeFold = () => {
      if (folded.length >= 3) {
        const cells = folded;
        const b = h('button', { class: 'df-fold', type: 'button', title: 'Show these lines' }, `… ${cells.length / 2} unchanged lines`);
        b.addEventListener('click', () => { cells.forEach(c => c.classList.remove('df-hidden')); b.remove(); });
        cells.forEach(c => c.classList.add('df-hidden'));
        grid.insertBefore(b, cells[0]);
      }
      folded = [];
    };
    rows.forEach((r, i) => {
      const onLeft = r.kind !== 'add', onRight = r.kind !== 'rem';
      if (onLeft) ln++;
      if (onRight) rn++;
      const a = cell(onLeft, ln, r.kind === 'rem' ? '−' : '', r.text, onLeft ? (r.kind === 'rem' ? 'rem' : '') : 'gap');
      const b = cell(onRight, rn, r.kind === 'add' ? '+' : '', r.text, onRight ? (r.kind === 'add' ? 'add' : '') : 'gap');
      if (changed[i]) {                       // a run of changed lines is one stop for the previous / next arrows
        if (!changed[i - 1]) { hunk++; a.classList.add('hunk'); }
        a.dataset.hunk = b.dataset.hunk = String(hunk);
      }
      grid.append(a, b);
      if (anyChange && !keep[i]) folded.push(a, b); else closeFold();
    });
    closeFold();
    return { grid, removed: lines.filter(t => !Rt.has(t)).length, added: lines.filter(t => !L.has(t)).length };
  }
  const diffBadges = (n, m) => [h('span', { class: 'df-badge rem' }, '−' + n), ' ', h('span', { class: 'df-badge add' }, '+' + m)];
  R.diffGrid = diffGrid; R.diffBadges = diffBadges;       // also used by the Changes list (static/editor.js)

  // ---------- exchange with the actual ontology file ----------
  // The workspace is a working copy: nothing here reaches the ontology folder until the user exports a file.
  const xBody = h('div', { class: 'body' });
  const xDlg = h('dialog', { class: 'ontodesk wide' }, xBody);
  document.body.append(xDlg);
  const names = list => (list && list.length ? ': ' + list.join(', ') + (list.length >= 12 ? ', …' : '') : '');

  // mode 'export': workspace -> ontology file (end of a piece of work).
  // mode 'update': ontology file -> workspace (start of one, when the ontology file has moved on).
  async function openExchange(file, mode) {
    const exporting = mode !== 'update';
    const title = exporting ? 'Export to the ontology file' : 'Update the workspace from the ontology file';
    const closeBtn = () => h('button', { class: 'btn', type: 'button', onclick: () => xDlg.close() }, 'Close');
    const download = () => h('a', { class: 'btn', href: '/api/files/' + encodeURIComponent(file.id) + '/download', download: '' }, 'Download a copy');
    xBody.replaceChildren(h('h2', {}, title), h('p', { class: 'sub' }, file.name), h('p', { class: 'chg-note' }, 'Loading…'));
    if (!xDlg.open) xDlg.showModal();
    let info;
    try { info = await api('/api/exchange?file=' + encodeURIComponent(file.id)); }
    catch (err) { xBody.replaceChildren(h('h2', {}, title), h('p', { class: 'chg-note' }, err.message), h('div', { class: 'foot' }, closeBtn())); return; }
    const head = [h('h2', {}, title), h('p', { class: 'sub' }, `${file.name} · workspace version ${info.version}`),
      h('p', { class: 'chg-note' }, exporting
        ? 'The workspace is your working copy. The actual ontology file changes only when you export to it here.'
        : 'Brings what is in the actual ontology file into your workspace, as a new version of the workspace file. The ontology file is not changed.')];
    // choose (or change) the actual file this workspace file belongs to; the app remembers it
    const choose = async () => {
      const path = await R.pickPath({ save: exporting, name: file.name.split('/').pop(),
        title: exporting ? 'Where should this file be exported to?' : 'Which file should it be updated from?' });
      if (!path) return;
      try { await post('/api/local/origin', { file: file.id, path }); }
      catch (err) { toast(err.message, true); return; }
      await R.refreshFiles();
      openExchange(file, mode);
    };
    const chooseBtn = (label, primary) => h('button', { class: 'btn' + (primary ? ' primary' : ''), type: 'button', onclick: choose }, label);
    if (!info.configured || !info.targets.length) {
      const leaf = file.name.split('/').pop();
      const createIt = exporting && info.originMissing;
      const create = createIt ? h('button', { class: 'btn primary', type: 'button', disabled: !!info.unsaved || info.protected }, 'Export: create this file') : null;
      if (create) create.addEventListener('click', async () => {
        if (busy || !allowed()) return;
        busy = true; create.disabled = true;
        try {
          const r = await post('/api/exchange', { file: file.id, target: info.origin, direction: 'export' });
          toast(`Exported ${file.name} (workspace version ${r.version}) to ${info.origin}.`);
          xDlg.close(); await R.refreshFiles();
        } catch (err) { toast(err.message, true); create.disabled = false; }
        finally { busy = false; }
      });
      xBody.replaceChildren(...[...head,
        h('p', { class: 'chg-note' },
          info.origin ? [h('code', {}, info.origin), exporting ? ' does not exist yet. Exporting creates it.' : ' does not exist, so there is nothing to update from.']
            : info.configured ? `No file named ${leaf} was found in ${info.folder}.`
            : info.localFiles ? 'The app does not know which file on this computer this workspace file belongs to. Choose it once; it is remembered.'
            : 'No ontology folder is connected to this app.'),
        createIt && info.unsaved ? h('p', { class: 'chg-note' }, `The workspace file has ${plural(info.unsaved, 'unsaved change', 'unsaved changes')}. Save or discard them first.`) : null,
        exporting && !info.localFiles ? h('p', { class: 'chg-note' }, 'You can download the workspace file and put it in place yourself.') : null,
        h('div', { class: 'foot' }, closeBtn(), exporting ? download() : null,
          info.localFiles ? chooseBtn(info.origin ? 'Choose another file…' : exporting ? 'Choose where to export…' : 'Choose the file…', !createIt) : null, create)].filter(Boolean));
      return;
    }
    let t = info.targets[0];
    const pick = info.targets.length > 1 ? h('select', {}, info.targets.map(x => h('option', { value: x.path }, x.path))) : null;
    const pane = h('div', { class: 'x-pane' });
    const run = async (btn, label) => {
      if (busy || !allowed()) return;
      if (!btn.classList.contains('armed')) { btn.classList.add('armed'); btn.dataset.label = btn.textContent; btn.textContent = label; setTimeout(() => { btn.classList.remove('armed'); btn.textContent = btn.dataset.label; }, 4000); return; }
      busy = true; btn.disabled = true;
      try {
        const r = await post('/api/exchange', { file: file.id, target: t.path, direction: exporting ? 'export' : 'import' });
        if (exporting) toast(`Exported ${file.name} (workspace version ${r.version}) to ${t.full || info.folder + '/' + t.path}. Nothing is committed; check it with git diff.`);
        else toast(r.unchanged ? `${file.name} already has the content of the ontology file.` : `${file.name} now has the content of the ontology file, as workspace version ${r.version}. Your earlier version is in its History.`);
        xDlg.close();
        await R.refreshFiles();
        if (!exporting && isOpen(file.id)) await R.reloadView({});
      } catch (err) { toast(err.message, true); btn.disabled = false; }
      finally { busy = false; }
    };
    const draw = () => {
      const full = t.full || `${info.folder}/${t.path}`;
      const out = [h('p', { class: 'x-target' }, 'Ontology file: ', h('code', {}, full), h('span', { class: 'ver-when' }, ' · last changed ' + when(t.modified)),
        info.localFiles ? h('button', { class: 'more', type: 'button', title: 'Use another file on this computer for this workspace file', onclick: choose }, 'change…') : null)];
      if (t.identical) out.push(h('p', { class: 'chg-note' }, exporting ? 'It is identical to the workspace file. There is nothing to export.' : 'The workspace file is identical to it. There is nothing to update.'));
      else {
        const state = (info.sync || {}).state;
        const hint = exporting
          ? (state === 'ontologyChanged' ? 'The ontology file has changed since your workspace copy was taken, and the workspace has no changes of its own. Exporting would undo those changes; you probably want Update instead.'
            : state === 'bothChanged' ? 'Both the workspace and the ontology file have changed since they last agreed. Exporting overwrites the changes made in the ontology file.' : null)
          : (state === 'workspaceChanged' ? 'Only the workspace has changed since the two last agreed. Updating would replace your workspace changes with the older ontology file; you probably want Export instead.'
            : state === 'bothChanged' ? 'Both the workspace and the ontology file have changed since they last agreed. Updating replaces your workspace changes (they stay in the file\'s History).' : null);
        if (t.sameStatements) out.push(h('p', { class: 'chg-note' }, 'It says the same as the workspace file; only the layout of the text differs.'));
        else {
          const KIND = { changed: 'differs', onlyWorkspace: 'only in the workspace', onlyOntology: 'only in the ontology file' };
          out.push(h('p', { class: 'chg-note' },
            [t.changed ? plural(t.changed, 'term differs', 'terms differ') : null,
              t.onlyWorkspace ? plural(t.onlyWorkspace, 'term is', 'terms are') + ' only in the workspace' + (exporting ? ' (export adds them)' : ' (update removes them)') : null,
              t.onlyOntology ? plural(t.onlyOntology, 'term is', 'terms are') + ' only in the ontology file' + (exporting ? ' (export removes them)' : ' (update brings them in)') : null].filter(Boolean).join(' · ') + '. Pick a term to compare it.'));
          const view = h('div', { class: 'x-view' }, h('p', { class: 'chg-note' }, 'Loading…'));
          const buttons = [];
          const show = async (term, btn) => {
            buttons.forEach(b => b.classList.toggle('on', b === btn));
            view.replaceChildren(h('p', { class: 'chg-note' }, 'Loading…'));
            try {
              const one = await api(`/api/exchange/term?file=${encodeURIComponent(file.id)}&target=${encodeURIComponent(t.path)}&iri=${encodeURIComponent(term.iri)}`);
              // left: the side that gets changed, as it is now; right: what it becomes
              const d = exporting ? diffGrid(one.display, one.ontology, one.workspace, 'Ontology file now', 'Workspace (after export)')
                : diffGrid(one.display, one.workspace, one.ontology, 'Workspace now', 'Ontology file (after update)');
              const where = exporting ? 'the ontology file' : 'the workspace file';
              view.replaceChildren(d.grid, h('p', { class: 'chg-note' }, diffBadges(d.removed, d.added),
                `  For ${one.display}, ${exporting ? 'export' : 'update'} removes the red ${d.removed === 1 ? 'line' : 'lines'} from ${where} and adds the green ${d.added === 1 ? 'one' : 'ones'}.`));
            } catch (err) { view.replaceChildren(h('p', { class: 'chg-note' }, err.message)); }
          };
          // seen from the side that gets changed: + comes in, − goes away
          const mark = k => (k === 'changed' ? '~' : (k === 'onlyWorkspace') === exporting ? '+' : '−');
          const list = h('div', { class: 'x-terms' }, t.terms.map(term => {
            const b = h('button', { class: 'x-term ' + (mark(term.kind) === '+' ? 'onlyWorkspace' : mark(term.kind) === '−' ? 'onlyOntology' : 'changed'), type: 'button', title: term.iri + ' · ' + KIND[term.kind] },
              h('span', { class: 'x-k' }, mark(term.kind)), term.display);
            b.addEventListener('click', () => show(term, b));
            buttons.push(b);
            return b;
          }), t.more ? h('span', { class: 'ver-when' }, `… and ${t.more} more`) : null);
          out.push(list, view);
          if (t.terms.length) show(t.terms[0], buttons[0]);
        }
        const warn = [];
        if (hint) warn.push(hint);
        if (info.unsaved) warn.push(`The workspace file has ${plural(info.unsaved, 'unsaved change', 'unsaved changes')}. Save or discard them first.`);
        if (exporting && !t.writable) warn.push('The ontology file cannot be written from here.');
        if (info.protected) warn.push('This file is protected by the workspace settings: it can be compared here, but it is not exported and not replaced.');
        if (warn.length) out.push(h('ul', { class: 'ver-warn' }, warn.map(w => h('li', {}, w))));
        const act = h('button', { class: 'btn primary', type: 'button', disabled: !!info.unsaved || info.protected || (exporting && !t.writable) },
          exporting ? 'Export to the ontology file' : 'Update the workspace');
        act.addEventListener('click', () => run(act, exporting ? 'Overwrite the ontology file?' : 'Replace the workspace file?'));
        out.push(h('div', { class: 'ver-confirm' + (exporting ? '' : ' mild') },
          h('strong', {}, exporting ? 'Export overwrites the actual ontology file.' : 'Update replaces the workspace file.'),
          h('p', {}, exporting
            ? `${full} gets the content of the workspace file as it is now (version ${info.version}). Nothing is committed for you: check the result with git diff, and undo it there if needed.`
            : `The workspace file gets the content of ${full} as a new version. The version you have now stays in the file's History, so you can switch back. The ontology file itself is not touched.`),
          h('div', { class: 'foot' }, act)));
      }
      pane.replaceChildren(...out);
    };
    if (pick) pick.addEventListener('change', () => { t = info.targets.find(x => x.path === pick.value); draw(); });
    draw();
    // filter: replaceChildren(null) would print the text "null"
    xBody.replaceChildren(...[...head, pick ? h('label', {}, 'Several ontology files have this name. Which one?', pick) : null, pane,
      h('div', { class: 'foot' }, closeBtn(), exporting ? download() : null)].filter(Boolean));
  }
  R.openExchange = openExchange;

  // ---------- history of one term (Inspector) ----------
  const showValue = v => (v.blank ? [h('span', { class: 'ver-blank' }, 'a nested expression')]
    : v.iri ? [h('code', { title: v.iri }, v.display)]
    : [h('span', {}, '“' + v.v + '”'), v.lang ? h('span', { class: 'tag' }, '@' + v.lang) : null, v.dt ? h('span', { class: 'tag' }, v.dt) : null]);
  const line = (sign, s) => h('div', { class: 'ver-line ' + (sign === '+' ? 'add' : 'rem') }, h('span', { class: 'sg' }, sign),
    s.dir === 'in' ? [showValue(s.value), ' ', h('code', {}, s.pDisplay), ' this term'] : [h('code', {}, s.pDisplay), ' ', showValue(s.value)]);
  // ---------- one version of a term: look at it, then (after a warning) use it ----------
  const tBody = h('div', { class: 'body' });
  const tDlg = h('dialog', { class: 'ontodesk wide' }, tBody);
  document.body.append(tDlg);
  const plainLine = st => h('div', { class: 'ver-line' }, h('span', { class: 'sg' }, ''), h('code', {}, st.pDisplay), ' ', showValue(st.value));

  // the term as the file has it now (left) against the chosen version (right)
  function diffView(p) {
    const key = st => ttlLine(st);
    const added = new Set(p.toAdd.map(key));
    const now = [...p.content.filter(st => !added.has(key(st))), ...p.toRemove];
    const d = diffGrid(p.display, now, p.content, 'In the file now', `Version ${p.version}`);
    const n = p.toRemove.length, m = p.toAdd.length;
    const summary = n || m
      ? h('p', { class: 'chg-note' }, diffBadges(n, m), `  Using version ${p.version} removes the red ${n === 1 ? 'line' : 'lines'} from the file and adds the green ${m === 1 ? 'one' : 'ones'}.`)
      : h('p', { class: 'chg-note' }, 'No difference: the file says the same about this term now.');
    return [d.grid, summary];
  }

  async function useTermVersion(file, iri, p, btn) {
    if (busy || !allowed()) return;
    busy = true; btn.disabled = true;
    try {
      const r = await post('/api/restore', { file: file.id, version: p.version, iri });
      if (!r.restored) { toast(`${p.display} already says the same as in its version ${p.version}.`); tDlg.close(); return; }
      if (p.otherUnsaved) {
        toast(`${p.display} now says what it said in its version ${p.version}. It is added to the file's other unsaved changes; press Save when you are ready.`);
      } else {
        const st = await post('/api/save', { file: file.id, force: false });
        toast(`${p.display} is back at its version ${p.version}, and ${file.name} is saved (${plural(st.saved, 'change', 'changes')}).`);
      }
      tDlg.close();
      await R.refreshFiles();
      await R.reloadView({ reselect: iri });
    } catch (err) { toast(err.message, true); btn.disabled = false; }
    finally { busy = false; }
  }

  async function openTermVersion(file, d, v, confirmNow) {
    tBody.replaceChildren(h('h2', {}, 'Version ' + v.n), h('p', { class: 'chg-note' }, 'Loading…'));
    if (!tDlg.open) tDlg.showModal();
    let p;
    try { p = await post('/api/restore', { file: file.id, version: v.n, iri: d.id, preview: true }); }
    catch (err) { tBody.replaceChildren(h('h2', {}, 'Version ' + v.n), h('p', { class: 'chg-note' }, err.message), h('div', { class: 'foot' }, h('button', { class: 'btn', type: 'button', onclick: () => tDlg.close() }, 'Close'))); return; }
    const differs = p.toAdd.length || p.toRemove.length;
    const usable = differs && p.writable && !p.problem;
    const meta = [p.reason, when(p.saved), p.fileVersion ? 'from file version ' + p.fileVersion : ''].filter(Boolean).join(' · ');
    const warn = [];
    if (p.skipped) warn.push(`${plural(p.skipped, 'statement with a nested expression differs', 'statements with nested expressions differ')} and cannot be brought back for a single term; `
      + `${p.skipped === 1 ? 'it stays' : 'they stay'} as in the file now.`);
    if (p.missing.length) warn.push(`This version refers to ${p.missing.map(m => m.display).join(', ')}, which the file no longer describes. `
      + 'The reference is written anyway and points to nothing until that term is brought back too.');
    if (!p.present) warn.push('The term is not in the file now. Using this version puts it back.');
    if (p.otherUnsaved) warn.push(`The file has ${plural(p.otherUnsaved, 'other unsaved change', 'other unsaved changes')}. This change is added to them and nothing is saved yet; press Save when you are ready.`);
    if (p.problem) warn.push('This version cannot be written: ' + p.problem);
    const imp = p.impact || { breaks: [], followUps: [], notes: [] };
    for (const b of imp.breaks) if (b.kind !== 'missing') warn.push(b.text);      // missing references are named above
    for (const f of imp.followUps) warn.push('Usually changed together with it, and not part of this version: ' + f.text);
    for (const n of imp.notes) warn.push(n.text);
    const confirmBox = h('div', { class: 'ver-confirm', hidden: !confirmNow });
    const useBtn = h('button', { class: 'btn primary', type: 'button' }, p.otherUnsaved ? 'Yes, use this version' : 'Yes, use this version and save');
    useBtn.addEventListener('click', () => useTermVersion(file, d.id, p, useBtn));
    const askBtn = h('button', { class: 'btn primary', type: 'button', hidden: !!confirmNow }, 'Use this version');
    askBtn.addEventListener('click', () => { confirmBox.hidden = false; askBtn.hidden = true; confirmBox.scrollIntoView({ block: 'nearest' }); });
    confirmBox.append(
      h('strong', {}, 'This changes the ontology file.'),
      h('p', {}, p.otherUnsaved
        ? `Only ${p.display} changes: ${plural(p.toRemove.length, 'statement is', 'statements are')} removed and ${p.toAdd.length} added, as an unsaved change in ${p.fileName}.`
        : `Only ${p.display} changes: ${plural(p.toRemove.length, 'statement is', 'statements are')} removed and ${p.toAdd.length} added, and ${p.fileName} is saved straight away. `
          + `The file becomes version ${p.fileVersionNow + 1}; the term is back at its version ${p.version}. The rest of the file is not touched.`),
      h('p', {}, 'To undo it later, use another version of this term, or switch the whole file back in Changes → History.'),
      h('div', { class: 'foot' }, h('button', { class: 'btn', type: 'button', onclick: () => { confirmBox.hidden = true; askBtn.hidden = false; } }, 'Not now'), useBtn));
    tBody.replaceChildren(...[
      h('h2', {}, `${p.display} · version ${p.version}`),
      h('p', { class: 'sub' }, meta || 'the first version kept'),
      ...diffView(p),
      warn.length ? h('ul', { class: 'ver-warn' }, warn.map(w => h('li', {}, w))) : null,
      usable ? confirmBox : null,
      h('div', { class: 'foot' }, h('button', { class: 'btn', type: 'button', onclick: () => tDlg.close() }, 'Close'), usable ? askBtn : null)
    ].filter(Boolean));
    if (usable && confirmNow) confirmBox.scrollIntoView({ block: 'nearest' });
  }

  // The term's own versions: a new one only when the term itself changed, whatever happened to the rest of the file.
  function renderHistory(box, file, d, data) {
    const only = data.versions.length === 1 && data.versions[0].status !== 'oldest kept';
    const notes = [];
    if (data.removed) notes.push(h('p', { class: 'hint' }, `This term is not in the file now. It was last there before the file was ${data.removed.reason}`
      + (data.removed.file_version ? ` (file version ${data.removed.file_version})` : '') + '. Its versions are kept below.'));
    if (data.unsavedChanges) notes.push(h('p', { class: 'hint' }, 'This term has unsaved changes. They become its next version when you save.'));
    if (only && data.present) notes.push(h('p', { class: 'hint' }, 'This term is at version 1: it has not changed since the first kept version of the file.'));
    if (only && !data.present && !data.removed) notes.push(h('p', { class: 'hint' }, 'This term has no statements of its own in the file, so it has no versions. Other terms only refer to it.'));
    const rows = only ? [] : data.versions.slice().reverse().map(v => {
      const meta = [v.reason, when(v.saved), v.fileVersion ? 'file version ' + v.fileVersion : ''].filter(Boolean).join(' · ');
      const head = h('div', { class: 'ver-h' }, h('strong', {}, 'Version ' + v.n), v.current ? h('span', { class: 'ver-chip on' }, 'current') : null,
        h('span', { class: 'ver-when' }, meta));
      const lines = v.added.length || v.removed.length
        ? h('div', { class: 'ver-lines' }, v.removed.map(s => line('−', s)), v.added.map(s => line('+', s)))
        : h('div', { class: 'ver-why' }, `${v.statements} statement${v.statements === 1 ? '' : 's'}; the oldest version kept, so there is nothing earlier to compare it with.`);
      const canBack = (!v.current || data.unsavedChanges) && file.writable;
      const view = h('button', { class: 'btn', type: 'button', title: 'Look at what this term said in its version ' + v.n + '. Nothing is changed.' }, 'View');
      view.addEventListener('click', () => openTermVersion(file, d, v, false));
      const btn = canBack ? h('button', { class: 'btn', type: 'button', title: 'Make this term say what it said in its version ' + v.n + '. You are shown what changes and asked to confirm first.' }, 'Use this version') : null;
      if (btn) btn.addEventListener('click', () => openTermVersion(file, d, v, true));
      return h('div', { class: 'ver' + (v.current ? ' cur' : '') }, head, lines,
        v.blank ? h('div', { class: 'ver-why' }, `${v.blank} of its statements ${v.blank === 1 ? 'is a nested expression' : 'are nested expressions'}, which cannot be brought back for a single term.`) : null,
        h('div', { class: 'ver-act' }, view, btn));
    });
    box.replaceChildren(...[...notes, rows.length ? h('div', { class: 'ver-list' }, rows) : null,
      h('p', { class: 'hint ver-foot' }, `A term gets a new version only when its own properties or relations change. The current version and ${data.keep} others are kept per term, `
        + 'also after the file versions they came from are gone. To switch the whole file, use Changes → History.')].filter(Boolean));
  }

  // ---------- marks on the graph: new / changed in the current version, and unsaved ----------
  let marked = { added: [], changed: [], unsaved: [] };
  let markSeq = 0;
  async function loadMarks() {
    const seq = ++markSeq;
    const open = openFiles().map(f => R.files().find(x => x.id === f.id)).filter(f => f && f.source === 'workspace');
    const next = { added: [], changed: [], unsaved: [] };
    await Promise.all(open.map(async f => {
      if (f.versions) {
        try {
          const c = (await api(`/api/versions/changes?file=${encodeURIComponent(f.id)}&version=${f.version}`)).versions[0];
          if (c && c.comparedWith != null) { next.added.push(...c.addedIris); next.changed.push(...c.changedIris); }
        } catch (_) { /* marks are a help; the view works without them */ }
      }
      if (f.dirty) {
        try { next.unsaved.push(...((await api('/api/changes?file=' + encodeURIComponent(f.id))).terms || []).map(t => t.iri)); } catch (_) { /* as above */ }
      }
    }));
    if (seq !== markSeq) return;
    marked = next;
    const map = new Map();
    for (const id of next.changed) map.set(id, 'changed');
    for (const id of next.added) map.set(id, 'added');
    for (const id of next.unsaved) map.set(id, 'unsaved');
    R.setMarks(map);
  }
  R.legendExtra = () => {
    const rows = [['added', 'New in the current version', 'new nodes'], ['changed', 'Changed in the current version', 'changed nodes'], ['unsaved', 'With unsaved changes', 'nodes with unsaved changes']]
      .filter(([k]) => marked[k].length)
      .map(([k, label, what]) => h('div', { class: 'lg-row click', role: 'button', tabindex: '0', title: 'Show only these: the rest of the graph is dimmed. Click empty canvas to clear.',
        onclick: () => R.highlightGroup(marked[k], what) },
        h('span', { class: 'sw ring', style: `border-color:${R.markColors[k]}` }), h('span', { class: 'nm' }, label), h('span', { class: 'ct' }, marked[k].length.toLocaleString())));
    return rows.length ? h('div', {}, h('h4', {}, 'Changes · click to show only these'), rows) : null;
  };
  R.hooks.view.push(() => { loadMarks(); });
  R.hooks.close.push(() => { marked = { added: [], changed: [], unsaved: [] }; markSeq++; });

  R.hooks.details.push((d, el) => {
    if (!d || d.kind === 'meta' || !d.id || d.id.startsWith('_:')) return;
    // the files list (refreshed after every upload, save and restore) knows how many versions each file has
    const listed = id => R.files().find(f => f.id === id);
    // the file the term is written in: with several files open, the one (of those open) that defines it
    const open = openFiles().map(f => listed(f.id)).filter(f => f && f.source === 'workspace');
    const defining = (d.definedIn || []).map(listed).filter(f => f && f.source === 'workspace');
    const pool = defining.length ? defining : (open.length === 1 ? open : []);
    const file = pool.find(f => f.versions) || null;
    if (!file) return;                       // no file of this term has earlier versions yet
    const box = h('div', { class: 'ver-box' }, h('p', { class: 'hint' }, 'Loading…'));
    el.append(R.section('Versions', null, box));
    api(`/api/history?file=${encodeURIComponent(file.id)}&iri=${encodeURIComponent(d.id)}`).then(data => {
      if (!box.isConnected) return;          // another term was selected meanwhile
      const kept = data.versions.filter(v => v.status !== 'only version' && v.status !== 'not in the file').length;
      const where = openFiles().length > 1 ? ' in ' + file.name : '';
      const headline = data.current == null
        ? (kept ? `Not in the file now${where}; ${kept} earlier version${kept === 1 ? '' : 's'} kept.` : null)
        : `This term is at version ${data.current}${where}` + (kept > 1 ? ` (${kept} versions kept).` : '.');
      renderHistory(box, file, d, data);
      if (headline) box.prepend(h('p', { class: 'ver-now' }, headline));
    }).catch(err => { if (box.isConnected) box.replaceChildren(h('p', { class: 'hint' }, err.message)); });
  });
}

if (window.OntoDesk && window.OntoDesk.ready) start(); else document.addEventListener('ontodesk-ready', start, { once: true });
})();
