// The Files panel (list, upload, delete, open) and loading a view of the selected files.
'use strict';

/* ---------- files ---------- */
async function refreshFiles() {
  try {
    const listing = await api('/api/files');
    FILES = listing.files;
    LOCAL_FILES = !!listing.localFiles;
    const waiting = FILES.filter(f => f.sync && (f.sync.state === 'ontologyChanged' || f.sync.state === 'bothChanged'));
    const fb = $('#filesBtn');
    if (fb) {
      const old = fb.querySelector('.upd'); if (old) old.remove();
      if (waiting.length) fb.append(h('span', { class: 'upd', title: 'An ontology file has changed since your workspace copy: open Files and press Update' }));
    }
    const sig = waiting.map(f => f.id).sort().join(',');
    if (waiting.length && refreshFiles.told !== sig) {
      refreshFiles.told = sig;
      toast(`The actual ontology file has changed for ${waiting.map(f => f.name).join(', ')}. Open Files and press Update to bring the change into your workspace before you start.`);
    } else if (!waiting.length) refreshFiles.told = '';
    const where = $('#wsWhere');
    if (where) {
      where.hidden = !listing.workspace;
      $('#clearBtn').hidden = !listing.workspace;
      showWorkspace(listing.workspace && listing.workspace.space);
      if (listing.workspace) where.textContent = 'Workspace: ' + listing.workspace.label + '. Everything you do here stays in the workspace'
        + (listing.workspace.exportFolder ? '; a file reaches ' + listing.workspace.exportFolder + ' only when you press Export.' : '.');
    }
  }
  catch (err) { toast('Could not reach the server: ' + err.message, true); FILES = []; }
  $('#filesCount').textContent = FILES.length;
  renderFilesPanel();
  renderRecent();
}
function renderFilesPanel() {
  const list = $('#filesList');
  if (!FILES.length) { list.replaceChildren(h('div', { class: 'fp-empty' }, 'Nothing here yet. Use Open file… below, or drag a file onto the window.')); return; }
  const current = new Set(S ? S.fileIds : []);
  list.replaceChildren(...FILES.map(f => {
    const cb = h('input', { type: 'checkbox', value: f.id, 'aria-label': 'Select ' + f.name });
    cb.checked = current.has(f.id);
    cb.disabled = !!f.error;
    const ws = f.source === 'workspace';
    const sync = f.sync || {};
    const behind = sync.state === 'ontologyChanged' || sync.state === 'bothChanged';
    const ahead = sync.state === 'workspaceChanged' || sync.state === 'bothChanged';
    const tags = [
      behind ? h('button', { class: 'ftag warn act', type: 'button', title: 'The actual ontology file has changed since your workspace copy was taken. Click to open Changes and update.', onclick: e => { e.preventDefault(); e.stopPropagation(); if (OntoDesk.openChangesFor) OntoDesk.openChangesFor(f); } }, 'update available') : null,
      ahead ? h('button', { class: 'ftag act', type: 'button', title: 'The workspace file has changes that are not in the actual ontology file yet. Click to open Changes and export.', onclick: e => { e.preventDefault(); e.stopPropagation(); if (OntoDesk.openChangesFor) OntoDesk.openChangesFor(f); } }, 'not exported') : null,

      ws && !f.origin ? h('span', { class: 'ftag', title: 'A file in the workspace folder on disk' }, 'workspace') : null,
      f.origin ? h('span', { class: 'ftag from', title: 'The file this working copy belongs to. Export writes to it, Update reads it again.\n' + f.origin }, '\u200e' + f.origin) : null,
      ws && f.versions ? h('button', { class: 'ftag act', type: 'button', title: `This is version ${f.version}. ${f.versions} other version${f.versions === 1 ? ' is' : 's are'} kept. Click to open Changes, where History is.`, onclick: e => { e.preventDefault(); e.stopPropagation(); if (OntoDesk.openChangesFor) OntoDesk.openChangesFor(f); } }, 'v' + f.version) : null,
      f.error ? h('span', { class: 'ftag bad', title: f.error }, 'error') : null,
      ws && !f.error && !f.writable ? h('span', { class: 'ftag', title: f.readonlyReason || '' }, f.protected ? 'protected' : 'read-only') : null,
      f.generated ? h('span', { class: 'ftag warn', title: 'Produced by a generator script: hand edits are overwritten the next time the script runs' }, 'generated') : null,
      f.dirty ? h('button', { class: 'ftag warn act', type: 'button', title: 'Changes not saved to the file yet. Click to see them, save or discard.',
        onclick: e => { e.preventDefault(); e.stopPropagation(); if (OntoDesk.openChangesFor) OntoDesk.openChangesFor(f); } }, f.dirty + ' unsaved') : null];
    const del = ws && !f.deletable ? null
      : h('button', { class: 'del', type: 'button', title: ws ? 'Remove this file from the workspace (it is moved to the .ontodesk/trash folder, not erased)' : 'Delete this upload' }, 'Delete');
    if (del) del.addEventListener('click', async e => {
      e.preventDefault(); e.stopPropagation();
      if (OntoDesk.guardEdit && !OntoDesk.guardEdit()) return;      // the Read-only switch
      if (!del.classList.contains('armed')) { del.classList.add('armed'); del.textContent = 'Confirm'; setTimeout(() => { del.classList.remove('armed'); del.textContent = 'Delete'; }, 3000); return; }
      try {
        await api('/api/files/' + f.id, { method: 'DELETE' });
        sources.delete(f.id);
        toast('Deleted ' + f.name + '.');
        if (S && S.fileIds.includes(f.id)) {
          const rest = S.fileIds.filter(x => x !== f.id);
          await refreshFiles();
          if (rest.length) viewFiles(rest); else closeView();
        } else await refreshFiles();
      } catch (err) { toast('Delete failed: ' + err.message, true); }
    });
    const facts = f.error ? f.error : `${f.triples != null ? f.triples.toLocaleString() + ' triples · ' : ''}${fmtSize(f.size)} · ${fmtDate(f.uploaded)}`;
    return h('label', { class: 'fp-row' + (f.error ? ' broken' : '') }, cb,
      h('span', { class: 'fp-main' }, h('span', { class: 'nm', title: f.name }, f.name), h('span', { class: 'meta' }, h('span', { class: 'ftags' }, tags), facts)),
      h('span', { class: 'acts' }, del));
  }));
}
function renderRecent() {
  const box = $('#recent');
  if (!FILES.length) { box.hidden = true; return; }
  const usable = FILES.filter(f => !f.error);
  if (!usable.length) { box.hidden = true; return; }
  box.replaceChildren(h('h3', {}, 'Your files'),
    ...usable.slice(0, 6).map(f => h('button', { type: 'button', onclick: () => viewFiles([f.id]) },
      h('span', { class: 'nm' }, f.name), h('span', { class: 'meta' }, f.triples != null ? f.triples.toLocaleString() + ' triples' : fmtSize(f.size)))));
  box.hidden = false;
}
function toggleFilesPanel(open) {
  const p = $('#filesPanel'), b = $('#filesBtn');
  const show = open == null ? p.hidden : open;
  p.hidden = !show; b.setAttribute('aria-expanded', String(show));
  if (show) renderFilesPanel();
}
async function uploadFile(file) { return uploadFiles(file ? [file] : []); }
// several files (picker or drag-drop): upload each, then open the accepted ones merged
async function uploadFiles(files, dropped) {
  files = [...files].filter(Boolean);
  if (!files.length) return;
  if (OntoDesk.guardEdit && !OntoDesk.guardEdit()) return;          // the Read-only switch
  const ids = [], failed = [];
  for (const file of files) {
    const fd = new FormData();
    fd.append('file', file, file.name);
    toast('Opening ' + file.name + '…');
    try {
      const meta = await api('/api/files', { method: 'POST', body: fd });
      ids.push(meta.id);
      if (files.length === 1) toast(meta.existing ? `${meta.name} is already in the workspace with the same content; opening it.`
        : meta.replaced ? `Replaced ${meta.name}: it is now version ${meta.version}. The previous version is kept; use History to see it or switch back.`
        : `Added ${meta.name} to the workspace: ${meta.triples.toLocaleString()} triples.`);
      sources.delete(meta.id);
    } catch (err) {
      failed.push(`${file.name}: ${err.message}`);
    }
  }
  await refreshFiles();
  if (failed.length) toast('Could not open: ' + failed.join(' · '), true);
  else if (files.length > 1) toast(`Opened ${ids.length} files; showing them merged.`);
  // a dropped file arrives as a copy: the app is not told where it lives
  if (dropped && LOCAL_FILES && ids.length && !failed.length) toast('Opened a copy. A dropped file does not tell the app where it lives: use Open file… instead and Export will write back to the original.');
  if (ids.length) {
    // keep the files that are open and add the uploaded ones to the view
    const open = S ? S.fileIds : [];
    if (open.length && ids.every(id => open.includes(id))) await reloadView({});
    else await viewFiles([...new Set([...open, ...ids])].slice(0, 10));
  }
}

/* ---------- files on this computer: a file dialog, and opening a file from where it lives ---------- */
// Whether the app may open files by their path (the desktop app, or a server started on this computer).
let LOCAL_FILES = false;
const localGet = path => api(path, { headers: { 'X-OntoDesk': '1' } });
// Ask for a file. opts.save: a place to write to (the file may not exist yet); opts.name: suggested file name.
// opts.folder: ask for a folder instead of a file.
// Resolves to the full path, or null when cancelled. The desktop app answers with the computer's own dialog.
function pickPath(opts = {}) {
  const native = window.pywebview && window.pywebview.api;
  if (opts.folder && native && native.pick_folder) return native.pick_folder().then(p => p || null, () => null);
  if (!opts.folder && native && native.pick_path) return native.pick_path(!!opts.save, opts.name || '').then(p => p || null, () => null);
  return new Promise(resolve => {
    const where = h('input', { type: 'text', spellcheck: 'false', autocomplete: 'off', 'aria-label': 'Folder' });
    const list = h('div', { class: 'pp-list' });
    const nameIn = h('input', { type: 'text', spellcheck: 'false', autocomplete: 'off', value: opts.name || '' });
    const err = h('div', { class: 'err', role: 'alert' });
    const dlg = h('dialog', { class: 'ontodesk' });
    let cur = null;
    const done = v => { dlg.close(); dlg.remove(); resolve(v); };
    const join = name => cur.dir + (cur.dir.endsWith(cur.sep) ? '' : cur.sep) + name;
    async function go(dir) {
      err.textContent = '';
      try { cur = await localGet('/api/local/browse' + (dir ? '?dir=' + encodeURIComponent(dir) : '')); }
      catch (e) { err.textContent = e.message; return; }
      where.value = cur.dir;
      const row = (cls, text, right, onclick) => h('button', { class: 'pp-row ' + cls, type: 'button', onclick }, h('span', { class: 'n' }, text), right ? h('span', { class: 'r' }, right) : null);
      list.replaceChildren(
        ...(cur.parent ? [row('dir', '↑  Up one folder', null, () => go(cur.parent))] : []),
        ...cur.drives.map(d => row('dir', d, 'drive', () => go(d))),
        ...cur.dirs.map(d => row('dir', d, 'folder', () => go(join(d)))),
        ...(opts.folder ? [] : cur.files.map(f => row('file', f.name, fmtSize(f.size), () => { if (opts.save) nameIn.value = f.name; else done(join(f.name)); }))),
        ...(cur.dirs.length || (!opts.folder && cur.files.length) ? [] : [h('p', { class: 'chg-note' }, opts.folder ? 'No folders in here.' : 'No folders or Turtle files here.')]));
      list.scrollTop = 0;
    }
    where.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); go(where.value.trim()); } });
    const save = () => {
      let name = nameIn.value.trim();
      if (!name) { err.textContent = 'Give the file a name.'; return; }
      if (!/\.(ttl|turtle|n3|nt)$/i.test(name)) name += '.ttl';
      done(join(name));
    };
    nameIn.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); save(); } });
    dlg.append(h('div', { class: 'body' },
      h('h2', {}, opts.title || (opts.folder ? 'Choose a folder' : opts.save ? 'Choose where to save' : 'Open a file')),
      h('p', { class: 'chg-note' }, opts.folder ? 'Click a folder to go in. Press Choose this folder when you are in the one you want.' : opts.save ? 'Go to the folder, then give the file name. Picking an existing file fills in its name.' : 'Folders and Turtle files on this computer. Click a folder to go in, a file to open it.'),
      h('div', { class: 'pp-where' }, where, h('button', { class: 'btn', type: 'button', onclick: () => go(where.value.trim()) }, 'Go'),
        h('button', { class: 'btn', type: 'button', title: 'Your home folder', onclick: () => go(cur ? cur.home : null) }, 'Home')),
      list,
      opts.save ? h('label', {}, 'File name', nameIn) : null,
      err,
      h('div', { class: 'foot' }, h('button', { class: 'btn', type: 'button', onclick: () => done(null) }, 'Cancel'),
        opts.folder ? h('button', { class: 'btn primary', type: 'button', onclick: () => done(where.value.trim() || (cur && cur.dir) || null) }, 'Choose this folder') : null,
        opts.save ? h('button', { class: 'btn primary', type: 'button', onclick: save }, 'Choose this place') : null)));
    dlg.addEventListener('cancel', e => { e.preventDefault(); done(null); });
    document.body.append(dlg);
    dlg.showModal();
    go(null);
  });
}
OntoDesk.pickPath = pickPath;
async function openLocalFile() {
  if (OntoDesk.guardEdit && !OntoDesk.guardEdit()) return;          // the Read-only switch
  const path = await pickPath({});
  if (!path) return;
  let meta;
  try { meta = await api('/api/local/open', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ path }) }); }
  catch (err) { toast('Could not open the file: ' + err.message, true); return; }
  sources.delete(meta.id);
  toast(meta.existing ? `${meta.name} is already open with the same content.`
    : meta.replaced ? `${meta.name} was read again from ${meta.origin}: it is now version ${meta.version}. The previous version is kept in its History.`
    : `Opened ${meta.name}. You work on a copy; Export writes it back to ${meta.origin}.`);
  await refreshFiles();
  const open = S ? S.fileIds : [];
  if (open.includes(meta.id)) await reloadView({});
  else await viewFiles([...new Set([...open, meta.id])].slice(0, 10));
}

/* ---------- workspaces: each holds its own set of files; one is active ---------- */
let SPACE = null;               // { id, name } of the active workspace
function showWorkspace(space) {
  SPACE = space || null;
  $('#wsWrap').hidden = !SPACE;
  const tag = $('#filesWs');
  // the toolbar names the workspace once the user has left the first one
  tag.hidden = !SPACE || SPACE.id === 'default';
  if (SPACE) {
    tag.textContent = SPACE.name;
    $('#wsBtn').replaceChildren(h('span', { class: 'k' }, 'Workspace: '), SPACE.name, ' ▾');
  }
}
function closeWsMenu() { const m = $('#wsMenu'); if (!m.hidden) { m.hidden = true; m.replaceChildren(); $('#wsBtn').setAttribute('aria-expanded', 'false'); } }
const wsPost = (path, body, method = 'POST') => api(path, { method, headers: { 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined });
// after the active workspace changed: nothing of the old one stays on screen
async function enterWorkspace(space, message) {
  closeWsMenu();
  sources.clear();
  refreshFiles.told = '';
  closeView();
  await refreshFiles();
  toggleFilesPanel(true);
  toast(message || `Now in workspace ${space.name}.`);
}
async function openWsMenu() {
  const m = $('#wsMenu');
  if (!m.hidden) { closeWsMenu(); return; }
  let data;
  try { data = await api('/api/workspaces'); }
  catch (err) { toast('Could not read the workspaces: ' + err.message, true); return; }
  const item = (cls, kids, onclick) => { const b = h('button', { type: 'button', role: 'menuitem', class: cls || null }, kids); b.addEventListener('click', e => { e.stopPropagation(); onclick(); }); return b; };
  const cur = data.workspaces.find(w => w.active);
  // (replaceChildren would print a missing entry as the word "null")
  m.replaceChildren(...[
    ...data.workspaces.map(w => item(null, [h('span', { class: 'tick' }, w.active ? '✓' : ''), h('span', { class: 'n', title: w.name }, w.name), h('span', { class: 'r' }, `${w.files} file${w.files === 1 ? '' : 's'}`)],
      async () => {
        if (w.active) { closeWsMenu(); return; }
        try { await enterWorkspace(await wsPost('/api/workspaces/switch', { id: w.id })); }
        catch (err) { toast('Could not switch: ' + err.message, true); }
      })),
    h('div', { class: 'sep' }),
    item(null, [h('span', { class: 'tick' }, '+'), h('span', { class: 'n' }, 'New workspace…')], () => { closeWsMenu(); workspaceNameDialog(null); }),
    cur ? item(null, [h('span', { class: 'tick' }), h('span', { class: 'n' }, 'Rename this workspace…')], () => { closeWsMenu(); workspaceNameDialog(cur); }) : null,
    cur && !cur.first ? item('danger', [h('span', { class: 'tick' }), h('span', { class: 'n' }, 'Delete this workspace…')], () => { closeWsMenu(); workspaceDeleteDialog(cur); }) : null,
  ].filter(Boolean));
  m.hidden = false;
  $('#wsBtn').setAttribute('aria-expanded', 'true');
}
// New workspace (space = null) or a new name for an existing one.
function workspaceNameDialog(space) {
  if (OntoDesk.guardEdit && !OntoDesk.guardEdit()) return;          // the Read-only switch
  const input = h('input', { type: 'text', maxlength: '60', spellcheck: 'false', autocomplete: 'off', value: space ? space.name : '' });
  const err = h('div', { class: 'err', role: 'alert' });
  const dlg = h('dialog', { class: 'ontodesk' });
  const close = () => { dlg.close(); dlg.remove(); };
  const go = async () => {
    err.textContent = '';
    try {
      if (space) {
        const r = await wsPost(`/api/workspaces/${encodeURIComponent(space.id)}/rename`, { name: input.value });
        close(); await refreshFiles(); toast(`The workspace is now called ${r.name}.`);
      } else {
        const r = await wsPost('/api/workspaces', { name: input.value });
        close(); await enterWorkspace(r, `Created workspace ${r.name}. It is empty: use Open file… to bring files in.`);
      }
    } catch (e) { err.textContent = e.message; }
  };
  input.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); go(); } });
  dlg.append(h('div', { class: 'body' },
    h('h2', {}, space ? 'Rename workspace' : 'New workspace'),
    h('p', { class: 'chg-note' }, space ? 'Only the name changes; the files and their history stay as they are.'
      : 'A workspace holds its own set of files, with their history, unsaved edits and export locations. The one you are in now stays as it is, and you can switch back at any time.'),
    h('label', {}, 'Name', input), err,
    h('div', { class: 'foot' }, h('button', { class: 'btn', type: 'button', onclick: close }, 'Cancel'),
      h('button', { class: 'btn primary', type: 'button', onclick: go }, space ? 'Rename' : 'Create and switch to it'))));
  dlg.addEventListener('cancel', e => { e.preventDefault(); close(); });
  document.body.append(dlg);
  dlg.showModal();
  input.focus(); input.select();
}
function workspaceDeleteDialog(space) {
  if (OntoDesk.guardEdit && !OntoDesk.guardEdit()) return;          // the Read-only switch
  const err = h('div', { class: 'err', role: 'alert' });
  const dlg = h('dialog', { class: 'ontodesk' });
  const close = () => { dlg.close(); dlg.remove(); };
  const label = 'Delete workspace…', armed = `Delete ${space.name} with ${space.files} file${space.files === 1 ? '' : 's'}?`;
  const b = h('button', { class: 'btn ws-del', type: 'button' }, label);
  let timer = null;
  b.addEventListener('click', async () => {
    if (!b.classList.contains('armed')) { b.classList.add('armed'); b.textContent = armed; timer = setTimeout(() => { b.classList.remove('armed'); b.textContent = label; }, 5000); return; }
    clearTimeout(timer); b.disabled = true;
    try {
      const r = await wsPost(`/api/workspaces/${encodeURIComponent(space.id)}`, null, 'DELETE');
      close(); await enterWorkspace(r.active, `Deleted workspace ${r.name}. Its folder is in the trash of the workspaces folder. You are now in ${r.active.name}.`);
    } catch (e) { err.textContent = e.message; b.disabled = false; b.classList.remove('armed'); b.textContent = label; }
  });
  dlg.append(h('div', { class: 'body' },
    h('h2', {}, 'Delete workspace'),
    h('p', { class: 'sub' }, space.name),
    h('p', { class: 'chg-note' }, 'Removes this workspace with its working copies, their history and unsaved edits. The folder is moved to a trash folder, not erased, and the actual ontology files are not touched. Changes that were not exported exist only in that trash folder afterwards.'),
    err,
    h('div', { class: 'foot' }, h('button', { class: 'btn', type: 'button', onclick: close }, 'Cancel'), b)));
  dlg.addEventListener('cancel', e => { e.preventDefault(); close(); });
  document.body.append(dlg);
  dlg.showModal();
}

/* ---------- clearing: the history of all files, or the whole workspace ---------- */
async function openClearDialog() {
  if (OntoDesk.guardEdit && !OntoDesk.guardEdit()) return;          // the Read-only switch
  let info;
  try { info = await api('/api/clear'); }
  catch (err) { toast('Could not read the workspace: ' + err.message, true); return; }
  const dlg = h('dialog', { class: 'ontodesk' });
  const err = h('div', { class: 'err', role: 'alert' });
  const close = () => { dlg.close(); dlg.remove(); };
  const plural = (n, word) => `${n.toLocaleString()} ${word}${n === 1 ? '' : 's'}`;
  const names = list => list.length > 4 ? list.slice(0, 4).join(', ') + ` and ${list.length - 4} more` : list.join(', ');
  // The button states what will go; the second click, on the red button, does it.
  function confirmBtn(label, armedLabel, what, done) {
    const b = h('button', { class: 'btn', type: 'button' }, label);
    let timer = null;
    b.addEventListener('click', async () => {
      if (!b.classList.contains('armed')) {
        b.classList.add('armed'); b.textContent = armedLabel;
        timer = setTimeout(() => { b.classList.remove('armed'); b.textContent = label; }, 5000);
        return;
      }
      clearTimeout(timer); b.disabled = true; err.textContent = '';
      try {
        const r = await api('/api/clear', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ what }) });
        close();
        await done(r);
      } catch (e) { err.textContent = e.message; b.disabled = false; b.classList.remove('armed'); b.textContent = label; }
    });
    return b;
  }
  const hist = info.history, ws = info.workspace;
  const histText = hist.versions ? `${plural(hist.versions, 'earlier version')} of ${plural(hist.files, 'file')}` : null;
  const histBox = h('div', { class: 'clr-opt' },
    h('h3', {}, 'History of all files'),
    h('p', {}, 'Removes the earlier versions of every file and of every term. ', h('b', {}, 'Stays:'), ' what each file contains now, and edits you have not saved yet.'),
    histText
      ? confirmBtn('Clear history…', `Remove ${histText}?`, 'history', async r => {
          toast(`Removed ${plural(r.versions, 'earlier version')} of ${plural(r.files, 'file')}. The files themselves are unchanged.`);
          await refreshFiles();
          if (S) await reloadView({});
        })
      : h('p', {}, 'No earlier versions are kept at the moment.'));
  // one file at a time: every file of the workspace, with what can be cleared for it
  const post = body => api('/api/clear', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  function armBtn(label, armedLabel, run) {
    const b = h('button', { class: 'btn', type: 'button' }, label);
    let timer = null;
    b.addEventListener('click', async () => {
      if (!b.classList.contains('armed')) {
        b.classList.add('armed'); b.textContent = armedLabel;
        timer = setTimeout(() => { b.classList.remove('armed'); b.textContent = label; }, 5000);
        return;
      }
      clearTimeout(timer); b.disabled = true; err.textContent = '';
      try { await run(); }
      catch (e) { err.textContent = e.message; b.disabled = false; b.classList.remove('armed'); b.textContent = label; }
    });
    return b;
  }
  const fileRows = hist.perFile.map(f => {
    const facts = [f.versions ? plural(f.versions, 'earlier version') : 'no earlier versions', f.unsaved ? 'unsaved edits' : null, f.notExported ? 'not exported' : null].filter(Boolean).join(' · ');
    return h('div', { class: 'clr-file' },
      h('span', { class: 'nm', title: f.name }, f.name),
      h('span', { class: 'meta' + (f.unsaved || f.notExported ? ' warn' : '') }, facts),
      f.versions ? armBtn('Clear history', `Remove ${plural(f.versions, 'version')}?`, async () => {
        const r = await post({ what: 'file', file: f.id });
        toast(`Removed ${plural(r.versions, 'earlier version')} of ${f.name}. The file itself is unchanged.`);
        close();
        await refreshFiles();
        if (S && S.fileIds.includes(f.id)) await reloadView({});
        openClearDialog();          // back to the list, for the next file
      }) : null,
      f.removable ? armBtn('Remove file', f.unsaved ? 'Lose unsaved edits?' : 'Remove it?', async () => {
        await post({ what: 'remove', file: f.id });
        sources.delete(f.id);
        toast(`Removed ${f.name} from the workspace, with its history. The copy is in the .ontodesk/trash folder of the workspace.`);
        close();
        const left = S ? S.fileIds.filter(id => id !== f.id) : null;
        const wasOpen = S && S.fileIds.includes(f.id);
        await refreshFiles();
        if (wasOpen) { if (left.length) await viewFiles(left); else closeView(); }
        openClearDialog();
      }) : null);
  });
  const oneBox = h('div', { class: 'clr-opt' },
    h('h3', {}, 'One file'),
    h('p', {}, h('b', {}, 'Clear history'), ' removes the earlier versions of that file and of its terms; the file stays as it is. ',
      h('b', {}, 'Remove file'), ' takes the working copy out of the workspace with its history, unsaved edits and export location; the copy goes to the trash folder.'),
    fileRows.length ? h('div', { class: 'clr-files' }, fileRows) : h('p', {}, 'There are no files in this workspace.'));
  const n = ws.files.length;
  const wsBox = h('div', { class: 'clr-opt' },
    h('h3', {}, 'Whole workspace'),
    h('p', {}, 'Removes every working copy, all history, your unsaved edits, and where each file was opened from. ',
      h('b', {}, 'Stays:'), ' the actual files on your computer. The working copies are moved to the trash folder, not erased.'),
    ws.unsaved.length ? h('p', { class: 'warn' }, `Unsaved edits will be lost in: ${names(ws.unsaved)}.`) : null,
    ws.notExported.length ? h('p', { class: 'warn' }, `Not exported yet, so the actual file does not have these changes: ${names(ws.notExported)}.`) : null,
    ws.kept.length ? h('p', {}, `Protected by the workspace settings, so they stay: ${names(ws.kept)}.`) : null,
    n
      ? confirmBtn('Clear workspace…', `Remove ${plural(n, 'file')}${histText ? ' and ' + plural(hist.versions, 'earlier version') : ''}?`, 'workspace', async r => {
          sources.clear();
          toast(`Cleared the workspace: ${plural(r.moved.length, 'file')} moved to the .ontodesk/trash folder of the workspace.`);
          const left = S ? S.fileIds : [];
          await refreshFiles();
          const rest = left.filter(id => FILES.some(f => f.id === id));
          if (!S) return;
          if (rest.length) await viewFiles(rest); else closeView();
        })
      : h('p', {}, 'There are no files to remove.'));
  dlg.append(h('div', { class: 'body' },
    h('h2', {}, 'Clear'),
    h('p', { class: 'chg-note' }, 'None of these can be undone from the app, and none touches the actual ontology files.'),
    oneBox, histBox, wsBox, err,
    h('div', { class: 'foot' }, h('button', { class: 'btn', type: 'button', onclick: close }, 'Close'))));
  dlg.addEventListener('cancel', e => { e.preventDefault(); close(); });
  document.body.append(dlg);
  dlg.showModal();
}

/* ---------- view lifecycle ---------- */
let viewSeq = 0;
// reload: the same files changed (an edit, or a change on disk). Keep the layout, what is expanded,
// the open tabs and the selection instead of starting over.
async function viewFiles(ids, { reload = false, reselect = null } = {}) {
  if (!ids.length) return;
  const seq = ++viewSeq;  // a slower earlier request must not overwrite the file the user picked last
  let g;
  $('#progress').hidden = false; $('#progressPct').textContent = 'loading';
  try { g = await api('/api/graph?files=' + ids.map(encodeURIComponent).join(',')); }
  catch (err) { if (seq === viewSeq) { $('#progress').hidden = true; toast('Could not load graph: ' + err.message, true); } return; }
  if (seq !== viewSeq) return;
  const old = reload ? S : null;
  if (!old) { toggleFilesPanel(false); if (network) { network.destroy(); network = null; } }
  else g.files.forEach(f => sources.delete(f.id));
  const typeColor = new Map();
  g.typeCounts.filter(t => t.type).forEach((t, i) => typeColor.set(t.type, PALETTE[i % PALETTE.length]));
  S = {
    fileIds: g.files.map(f => f.id), files: g.files, stats: g.stats,
    nodes: new Map(g.nodes.map(n => [n.id, n])), edges: g.edges,
    preds: new Map(Object.entries(g.predicates)), refs: new Map(), details: new Map(),
    typeCounts: g.typeCounts, typeColor, symmetric: new Set(g.symmetric),
    kinds: { class:true, individual:true, property:true, ontology:true, blank:true },
    selected: null, token: 0, sat: [], satE: [], drawn: new Set(), firstRender: true,
    mode: 'all', visible: new Set(), base: new Set(), exp: new Map(), addedBy: new Map(), manual: new Set(), viaEdge: new Set(),
    adj: new Map(), fullDegree: new Map(), prefixes: g.prefixes || {}
  };
  initExplore(!!old);
  if (old) {
    const keep = set => new Set([...set].filter(id => S.nodes.has(id)));
    S.mode = old.mode; S.kinds = old.kinds; S.firstRender = false;
    S.visible = new Set([...keep(old.visible), ...S.base]); S.manual = keep(old.manual); S.viaEdge = new Set();
    S.exp = new Map([...old.exp].filter(([id]) => S.nodes.has(id)));
    S.addedBy = new Map([...old.addedBy].filter(([id]) => S.nodes.has(id)).map(([id, set]) => [id, keep(set)]));
  }
  buildTrees();
  S.brTab = (document.querySelector('.br-tabs button.active') || {}).dataset?.tab || 'classes';
  if (old) { S.brOpen = old.brOpen || S.brOpen; }
  else $('#brFilter').value = '';
  populateClassFilter();
  history.replaceState(null, '', '#files=' + S.fileIds.join(','));
  $('#empty').hidden = true; $('#fitBtn').disabled = false; if (!old) $('#search').value = '';
  const sel = $('#srcFile');
  const srcWas = old && S.fileIds.includes(SRC.fid) ? SRC.fid : S.fileIds[0];
  const srcScroll = old ? $('#source').scrollTop : 0;
  sel.replaceChildren(...S.files.map(f => h('option', { value: f.id }, f.name)));
  sel.disabled = S.files.length < 2;
  // a reload keeps the user's zoom and position, not just the node layout
  const camera = old && network ? { position: network.getViewPosition(), scale: network.getScale() } : null;
  renderGraph(!!old);
  if (camera) network.moveTo({ ...camera, animation: false });
  renderOverview();
  renderFilesPanel();
  renderBrowser();
  $('#qBadge').hidden = true; $('#qSummary').replaceChildren();
  if (!old) $('#sqResults').replaceChildren();
  loadQuality();
  OntoDesk.hooks.view.forEach(fn => fn(S));
  await showSourceFile(srcWas);
  if (old) {
    $('#source').scrollTop = srcScroll;
    const key = reselect && (S.nodes.has(reselect) ? reselect : null);
    if (key) await selectNode(key, { keepTab: true, fromSource: true });
  }
}
const reloadView = (opts = {}) => (S ? viewFiles(S.fileIds, { reload: true, ...opts }) : Promise.resolve());
function closeView() {
  if (network) { network.destroy(); network = null; }
  S = null; nodesDS = edgesDS = null;
  OntoDesk.hooks.close.forEach(fn => fn());
  updateModeButtons();
  renderBrowser();
  $('#qBadge').hidden = true; $('#qSummary').replaceChildren();
  $('#qList').replaceChildren(h('p', { class: 'hint' }, 'Open a file to check it.')); $('#sqResults').replaceChildren();
  history.replaceState(null, '', location.pathname);
  $('#empty').hidden = false; $('#legend').hidden = true; $('#fitBtn').disabled = true; $('#search').disabled = true;
  $('#stats').replaceChildren(h('span', {}, 'No file open'));
  $('#details').replaceChildren(h('p', { class: 'hint' }, 'Open a Turtle file to begin.'));
  $('#source').replaceChildren(h('div', { class: 'src-empty' }, 'No file open.'));
  $('#srcFile').replaceChildren(h('option', {}, 'Turtle source')); $('#srcFile').disabled = true;
  $('#srcInfo').textContent = '';
  SRC = { fid: null, chunkEls: [], hl: [], nav: [], navPos: -1 };
}
