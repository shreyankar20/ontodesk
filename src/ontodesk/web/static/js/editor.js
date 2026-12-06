/* Editing add-on for the OntoDesk (milestone A1a: literal statements of a term).
   Edits go to an unsaved draft on the server; the file on disk changes only on Save. */
(() => {
'use strict';
const XSD = 'http://www.w3.org/2001/XMLSchema#';
const COMMON = ['rdfs:label', 'skos:prefLabel', 'skos:altLabel', 'skos:definition', 'rdfs:comment', 'dct:description',
  'skos:example', 'skos:scopeNote', 'skos:editorialNote', 'dct:title', 'owl:versionInfo'];
const DATATYPES = [['', 'Text'], ['integer', 'Whole number'], ['decimal', 'Decimal number'], ['boolean', 'true / false'],
  ['date', 'Date (2026-01-31)'], ['dateTime', 'Date and time'], ['anyURI', 'Web address']];

function start() {
  const R = window.OntoDesk;
  const { h, $, api, toast } = R;
  const NO_IMPACT = { breaks: [], followUps: [], notes: [] };
  let draft = { dirty: 0, canUndo: false, canRedo: false, changes: [], conflicts: [], impact: NO_IMPACT };
  let busy = false;

  // ---------- which file is being edited ----------
  // A1a edits one open file. With several files open the view is read-only (active-ontology
  // selection arrives with multi-file editing).
  const openFiles = () => (R.state() ? R.state().files : []);
  // With several files open, the file being edited is the one the selected term is written in: selecting a term
  // makes its file the active one, and Undo / Save / the unsaved-changes list then belong to that file.
  let activeId = null;
  const definingFile = d => {
    const fs = openFiles();
    const def = d && Array.isArray(d.definedIn) ? d.definedIn.filter(id => fs.some(f => f.id === id)) : [];
    return def.length === 1 ? def[0] : null;
  };
  const target = () => {
    const fs = openFiles();
    if (fs.length === 1) return fs[0];
    const id = definingFile(R.current);
    if (id) activeId = id;
    return fs.find(f => f.id === activeId) || null;
  };
  const canEdit = () => !!(target() && target().writable);
  const whyNot = () => {
    const fs = openFiles();
    if (!fs.length) return '';
    const t = target();
    if (!t) return 'Several files are open. Select a term to edit the file it is written in.';
    return t.writable ? '' : (t.readonlyReason || 'This file is read-only.');
  };
  const hasWorkspace = () => R.files().some(f => f.source === 'workspace');
  // an upload that also exists in the workspace folder (same file name): offer to open that one
  const workspaceTwin = () => {
    const t = target();
    if (!t || t.source === 'workspace') return null;
    const base = n => n.split('/').pop().replace(/ \(\d+\)(?=\.ttl$)/i, '').toLowerCase();
    return R.files().find(f => f.source === 'workspace' && !f.error && base(f.name) === base(t.name)) || null;
  };
  const post = (path, body) => api(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });

  // ---------- edit bar ----------
  // Read-only is a switch the user sets, off by default. While it is on nothing can be changed: every attempt
  // (an edit, Save, switching a version, Update, Export, upload, delete) is answered with a reminder to turn it off.
  let readOnly = false;
  try { readOnly = localStorage.getItem('ontodesk.readOnly') === '1'; } catch (_) { readOnly = false; }
  const roBtn = h('button', { class: 'state ro', type: 'button' }, 'Read-only: off');
  const paintRo = () => {
    roBtn.textContent = readOnly ? 'Read-only: on' : 'Read-only: off';
    roBtn.classList.toggle('on', readOnly);
    roBtn.setAttribute('aria-pressed', String(readOnly));
    roBtn.title = readOnly ? 'Nothing can be changed while this is on. Click to turn it off and allow changes.'
      : 'Changes are allowed. Click to turn Read-only on: then the files can only be looked at.';
  };
  roBtn.addEventListener('click', () => {
    readOnly = !readOnly;
    try { localStorage.setItem('ontodesk.readOnly', readOnly ? '1' : '0'); } catch (_) { /* the switch still works for this visit */ }
    paintRo(); renderBar();
    toast(readOnly ? 'Read-only is on.' : 'Read-only is off.');
  });
  // call before anything that changes a file; false means: stop, the user has been told why
  const allowed = () => {
    if (!readOnly) return true;
    toast('Read-only is on. Turn it off in the toolbar.', true);
    roBtn.classList.remove('nudge'); void roBtn.offsetWidth; roBtn.classList.add('nudge');
    return false;
  };
  R.guardEdit = allowed;
  R.combo = (input, options) => combo(input, options);        // a text field with suggestions, also for the Data screens
  const stateChip = h('span', { class: 'state' }, '');
  const genChip = h('span', { class: 'state warn', hidden: true, title: 'This file is produced by a generator script. Hand edits are overwritten the next time the script runs.' }, 'Generated file');
  const undoBtn = h('button', { class: 'btn', type: 'button', title: 'Undo the last change (Ctrl+Z)' }, 'Undo');
  const redoBtn = h('button', { class: 'btn', type: 'button', title: 'Redo (Ctrl+Shift+Z)' }, 'Redo');
  const dirtyBtn = h('button', { class: 'btn', type: 'button', title: 'Review the changes that are not saved yet' }, 'No changes');
  const saveBtn = h('button', { class: 'btn primary', type: 'button', title: 'Write the changes to the file (Ctrl+S)' }, 'Save');
  const discardBtn = h('button', { class: 'btn', type: 'button', title: 'Throw away all unsaved changes' }, 'Discard');
  const openTwin = h('button', { class: 'btn', type: 'button', hidden: true }, 'Open editable copy');
  // Save, Discard, Update, Export and History are all in the Changes view (one place); the toolbar only has
  // the switch, Undo / Redo for the last edit, and the button that opens Changes.
  // in a workspace that is a Git repository the saved file is the real file: one button saves, Git does the rest
  const quickBtn = h('button', { class: 'btn primary', type: 'button', hidden: '' }, 'Save');
  const bar = h('span', { class: 'editbar', id: 'editBar', hidden: true }, roBtn, undoBtn, redoBtn, quickBtn, dirtyBtn);
  // a repository, and no file tied to an actual file somewhere else
  const gitMode = () => !!(R.gitOn && R.gitOn()) && R.files().filter(f => f.source === 'workspace').every(f => !f.sync || !f.sync.state || f.sync.state === 'none');
  const editOrder = [], redoOrder = [];          // files of the edits made in this visit, newest last
  // first in the actions row of the header: editing on the left, the view buttons stay on the right
  const actions = $('#actions');
  if (actions) actions.insertBefore(bar, actions.firstChild);
  else { const anchor = $('#resetBtn'); anchor.parentNode.insertBefore(bar, anchor); }

  function renderBar() {
    const fs = openFiles();
    const anyWorkspace = fs.length > 0 && (fs.some(f => f.source === 'workspace') || hasWorkspace());
    bar.hidden = !anyWorkspace;
    if (!anyWorkspace) return;
    paintRo();
    // the Changes button stands for every workspace file, not only the one being edited
    const wsFiles = R.files().filter(f => f.source === 'workspace');
    const dirtyFiles = wsFiles.filter(f => f.dirty);
    const total = Math.max(dirtyFiles.reduce((sum, f) => sum + f.dirty, 0), draft.dirty);
    const waiting = wsFiles.some(f => f.sync && (f.sync.state === 'ontologyChanged' || f.sync.state === 'bothChanged'));
    const open = draft.impact.breaks.length + draft.impact.followUps.length;
    dirtyBtn.textContent = 'Changes' + [
      total ? `${total} unsaved` + (dirtyFiles.length > 1 ? ` in ${dirtyFiles.length} files` : '') : null,
      draft.conflicts.length ? `${draft.conflicts.length} need review` : null,
      open ? `${open} to check` : null,
      waiting ? 'update available' : null].filter(Boolean).map(x => ' · ' + x).join('');
    dirtyBtn.title = 'Unsaved changes beside the saved file, with Save, Discard, Update, Export and History per file (Ctrl+S)';
    dirtyBtn.classList.toggle('dirty', total > 0 || draft.conflicts.length > 0 || waiting);
    dirtyBtn.hidden = false; dirtyBtn.disabled = false;
    const git = gitMode();
    quickBtn.hidden = true;                           // saving is not offered without the edits in view
    if (git) {
      const held = draft.conflicts.length + open;      // something to look at before saving
      dirtyBtn.textContent = total ? `Review and save · ${total}` : held ? `Review · ${held} to check` : 'Saved';
      dirtyBtn.title = total ? 'See your edits beside the saved file, then save them (Ctrl+S)' : 'Nothing to save';
      dirtyBtn.disabled = busy || (!total && !held);
      dirtyBtn.classList.toggle('primary', total > 0);
      dirtyBtn.classList.toggle('dirty', false);
    } else dirtyBtn.classList.remove('primary');
    undoBtn.hidden = redoBtn.hidden = false;
    undoBtn.disabled = busy || !total;
    redoBtn.disabled = busy || !(redoOrder.length || draft.canRedo);
    undoBtn.title = 'Undo the last change (Ctrl+Z)';
    redoBtn.title = 'Redo (Ctrl+Shift+Z)';
  }
  function setDraft(st) {
    draft = { dirty: st.dirty || 0, canUndo: !!st.canUndo, canRedo: !!st.canRedo, changes: st.changes || [], conflicts: st.conflicts || [], impact: st.impact || NO_IMPACT };
    renderBar();
  }
  async function refreshDraft() {
    const t = target();
    if (!t || t.source !== 'workspace') { setDraft({}); return; }
    try { setDraft(await api('/api/changes?file=' + t.id)); } catch (_) { setDraft({}); }
  }
  const currentKey = () => (R.current && R.state() && R.state().selected && R.state().selected.type === 'node' ? R.current.id : null);

  async function run(fn, { reselect = true } = {}) {
    if (busy) return false;
    busy = true; renderBar();
    const key = reselect ? currentKey() : null;
    try {
      const st = await fn();
      if (st) setDraft(st);
      await R.reloadView({ reselect: key });
      if (st && st.line != null) R.flashSourceLine(st.line);
      return true;
    } catch (err) {
      if (err.code === 'stale') {
        toast('The file had changed and was reloaded. Try again.', true);
        await R.reloadView({ reselect: key });
        await refreshDraft();
      } else if (err.code === 'conflicts') {
        if (err.data) setDraft({ ...draft, conflicts: err.data.conflicts || [], changes: err.data.changes || draft.changes });
        openHub();
      } else toast(err.message, true);
      return false;
    } finally { busy = false; renderBar(); }
  }
  // ---------- what a change affects (advice only: the user can always go ahead) ----------
  const impBody = h('div', { class: 'body' });
  const impDlg = h('dialog', { class: 'ontodesk' }, impBody);
  document.body.append(impDlg);
  // the list used in the dialog below and in the unsaved-changes list; `picked` collects the follow-ups to apply
  function impactList(imp, picked) {
    const out = [];
    if (imp.breaks.length) out.push(h('div', { class: 'imp-group' }, h('strong', {}, 'This will be wrong after the change'),
      h('ul', { class: 'imp-list bad' }, imp.breaks.map(b => h('li', {}, b.text)))));
    if (imp.followUps.length) out.push(h('div', { class: 'imp-group' }, h('strong', {}, 'Usually changed together with it'),
      h('ul', { class: 'imp-list' }, imp.followUps.map(f => {
        // "<why>: add <statement>." reads better as: what would be done, the statement on a line of its own, then why
        const m = /^(.*): (add|remove) (.+?)\.( .*)?$/s.exec(f.text || '');
        const body = m ? h('span', { class: 'imp-what' },
          h('span', { class: 'imp-do' }, m[2] === 'add' ? 'Also add' : 'Also remove'), h('code', {}, m[3]),
          h('span', { class: 'imp-why' }, m[1] + '.' + (m[4] || ''))) : h('span', {}, f.text);
        if (!f.ops || !picked) return h('li', {}, body);
        const cb = h('input', { type: 'checkbox' });
        cb.checked = true; picked.add(f);
        cb.addEventListener('change', () => { if (cb.checked) picked.add(f); else picked.delete(f); });
        return h('li', { class: 'choice' }, h('label', { class: 'imp-pick' }, cb, body));
      }))));
    if (imp.notes.length) out.push(h('div', { class: 'imp-group' }, h('strong', {}, 'Also worth knowing'),
      h('ul', { class: 'imp-list note' }, imp.notes.map(n => h('li', {}, n.text)))));
    return out;
  }
  function askImpact(imp) {
    return new Promise(resolve => {
      const picked = new Set();
      const done = v => { impDlg.close(); resolve(v); };
      const hasPicks = imp.followUps.some(f => f.ops);
      impBody.replaceChildren(
        h('h2', {}, 'Before this change is applied'),
        h('p', { class: 'chg-note' }, 'The change affects more than the statement you edited. You can go ahead anyway; anything left open stays listed with the unsaved changes.'),
        ...impactList(imp, picked),
        h('div', { class: 'foot' },
          h('button', { class: 'btn left', type: 'button', onclick: () => done(null) }, 'Cancel'),
          hasPicks ? h('button', { class: 'btn', type: 'button', onclick: () => done([]) }, 'Apply only my change') : null,
          h('button', { class: 'btn primary', type: 'button', onclick: () => done([...picked].flatMap(f => f.ops)) }, hasPicks ? 'Apply with the ticked changes' : 'Apply anyway')));
      impDlg.addEventListener('cancel', () => resolve(null), { once: true });
      impDlg.showModal();
    });
  }
  async function applyOps(ops) {
    if (!allowed()) return false;
    const t = target();
    let imp = null;
    try { imp = await post('/api/impact', { file: t.id, ops }); } catch (_) { imp = null; }   // the check is a help, not a gate
    if (imp && !imp.problem && (imp.breaks.length || imp.followUps.length)) {
      const extra = await askImpact(imp);
      if (extra === null) return false;
      ops = ops.concat(extra);
    }
    const ok = await run(() => post('/api/edit', { file: t.id, rev: t.rev, ops }));
    if (ok) { editOrder.push(t.id); redoOrder.length = 0; R.refreshFiles().then(renderBar); }
    return ok;
  }

  // Undo takes back the last edit, whichever file it was in. After a reload the order of edits is not known any
  // more: then it is the file with unsaved changes if there is only one, else the file of the selected term.
  const fileToUndo = () => {
    const dirty = R.files().filter(f => f.source === 'workspace' && f.dirty);
    while (editOrder.length && !dirty.some(f => f.id === editOrder[editOrder.length - 1])) editOrder.pop();
    if (editOrder.length) return editOrder[editOrder.length - 1];
    if (dirty.length === 1) return dirty[0].id;
    const t = target();
    return t && dirty.some(f => f.id === t.id) ? t.id : null;
  };
  undoBtn.addEventListener('click', async () => {
    if (!allowed()) return;
    const fid = fileToUndo();
    if (!fid) { toast('Several files have changes. Pick a term of the file to undo in.', true); return; }
    if (await run(() => post('/api/undo', { file: fid }))) {
      if (editOrder[editOrder.length - 1] === fid) editOrder.pop();
      redoOrder.push(fid);
      await R.refreshFiles(); renderBar();
    }
  });
  redoBtn.addEventListener('click', async () => {
    if (!allowed()) return;
    const fid = redoOrder.length ? redoOrder[redoOrder.length - 1] : (target() ? target().id : null);
    if (!fid) return;
    if (await run(() => post('/api/redo', { file: fid }))) {
      if (redoOrder[redoOrder.length - 1] === fid) redoOrder.pop();
      editOrder.push(fid);
      await R.refreshFiles(); renderBar();
    }
  });
  async function save(force) {
    const t = target(); if (!t || !allowed()) return;
    const ok = await run(async () => {
      const st = await post('/api/save', { file: t.id, force: !!force });
      toast(`Saved ${st.saved} change${st.saved === 1 ? '' : 's'} to ${t.name}.`);
      return st;
    });
    if (ok) { changesDlg.close(); R.refreshFiles(); }
  }
  saveBtn.addEventListener('click', () => save(false));
  let disarm = null;
  discardBtn.addEventListener('click', async () => {
    if (!allowed()) return;
    if (!discardBtn.classList.contains('armed')) {
      discardBtn.classList.add('armed'); discardBtn.textContent = 'Discard all?';
      disarm = setTimeout(() => { discardBtn.classList.remove('armed'); discardBtn.textContent = 'Discard'; }, 3000);
      return;
    }
    clearTimeout(disarm); discardBtn.classList.remove('armed'); discardBtn.textContent = 'Discard';
    const ok = await run(() => post('/api/discard', { file: target().id }));
    if (ok) { toast('Unsaved changes discarded.'); changesDlg.close(); R.refreshFiles(); }
  });

  // ---------- suggestions under a text field (the browser's own list cannot be styled) ----------
  // `options()` gives the current choices. Typing filters them; any other text can still be entered.
  // A term without a short name is written as its full address, <https://…/Name>. In a list those all begin the
  // same way and get cut off before the part that tells them apart: show the name first, the address after it.
  const tailOf = o => (o.startsWith('<') ? o.slice(1, -1).replace(/[#/]+$/, '').replace(/^.*[#/]/, '') : '');
  const optionText = o => (o.startsWith('<') && tailOf(o)
    ? [h('span', { class: 'co-name' }, tailOf(o)), h('span', { class: 'co-from' }, o.slice(1, -1).replace(/^[a-z]+:\/\//i, ''))] : o);
  function combo(input, options) {
    const list = h('div', { class: 'combo-list', role: 'listbox', hidden: true });
    const box = h('div', { class: 'combo' }, input, list);
    // The field sits inside a <label>: a click anywhere in the label is passed on to the field, which opened the
    // list again right after a choice was made. And pressing on the list's scrollbar must not take the focus away.
    list.addEventListener('click', e => e.preventDefault());
    list.addEventListener('mousedown', e => e.preventDefault());
    let shown = [], active = -1;
    const close = () => { list.hidden = true; active = -1; };
    const choose = v => { input.value = v; close(); input.dispatchEvent(new Event('input', { bubbles: true })); input.dispatchEvent(new Event('change', { bubbles: true })); };
    const mark = () => [...list.children].forEach((el, i) => { el.classList.toggle('on', i === active); if (i === active) el.scrollIntoView({ block: 'nearest' }); });
    function open(all) {
      if (input.readOnly || input.disabled) return close();
      const ql = all ? '' : input.value.trim().toLowerCase();
      const opts = options();
      // names are written prefix:Name; what is typed is matched against the start of either part first
      const starts = o => { const l = o.toLowerCase(); return l.startsWith(ql) || l.slice(l.indexOf(':') + 1).startsWith(ql) || tailOf(l).startsWith(ql); };
      shown = [...opts.filter(starts), ...opts.filter(o => !starts(o) && o.toLowerCase().includes(ql))].slice(0, 60);
      if (!shown.length || (shown.length === 1 && shown[0] === input.value)) return close();
      list.replaceChildren(...shown.map(o => h('div', { class: 'combo-opt', role: 'option', title: o, onmousedown: e => { e.preventDefault(); choose(o); } }, optionText(o))));
      active = -1; list.hidden = false;
    }
    input.addEventListener('focus', () => open(true));
    input.addEventListener('click', () => { if (list.hidden) open(true); });
    input.addEventListener('input', e => { if (e.isTrusted) open(false); });
    input.addEventListener('blur', close);
    input.addEventListener('keydown', e => {
      if (list.hidden) { if (e.key === 'ArrowDown') { open(true); e.preventDefault(); } return; }
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { active = (active + (e.key === 'ArrowDown' ? 1 : shown.length - 1) + (active < 0 && e.key === 'ArrowUp' ? 1 : 0)) % shown.length; mark(); e.preventDefault(); }
      else if (e.key === 'Enter' && active >= 0) { choose(shown[active]); e.preventDefault(); }
      else if (e.key === 'Escape') { close(); e.preventDefault(); e.stopPropagation(); }
    });
    return box;
  }

  // ---------- value editor ----------
  const fProp = h('input', { type: 'text', autocomplete: 'off', placeholder: 'e.g. rdfs:label', required: true });
  let propNames = [];
  const LANGS = ['en', 'de', 'fr', 'es', 'it', 'nl', 'pt', 'zh', 'ja'];
  const fValue = h('textarea', { required: true, spellcheck: 'true' });
  const fLang = h('input', { type: 'text', autocomplete: 'off', placeholder: 'none', maxlength: '20' });
  const fType = h('select', {}, DATATYPES.map(([v, label]) => h('option', { value: v }, label)));
  const fErr = h('div', { class: 'err', role: 'alert' });
  const litTitle = h('h2', {}, 'Edit value');
  const litSub = h('p', { class: 'sub' });
  const litSave = h('button', { class: 'btn primary', type: 'submit' }, 'Apply');
  const litForm = h('form', { method: 'dialog' }, litTitle, litSub,
    h('label', {}, 'Property', combo(fProp, () => propNames)),
    h('label', {}, 'Value', fValue),
    h('div', { class: 'row' },
      h('label', {}, 'Language', combo(fLang, () => LANGS)),
      h('label', {}, 'Kind of value', fType)),
    fErr,
    h('div', { class: 'foot' },
      h('button', { class: 'btn', type: 'button', onclick: () => litDlg.close() }, 'Cancel'), litSave));
  const litDlg = h('dialog', { class: 'ontodesk' }, litForm);
  document.body.append(litDlg);
  let editing = null;   // { subject, old: literal or null }

  fType.addEventListener('change', () => { fLang.disabled = !!fType.value; if (fType.value) fLang.value = ''; });
  fLang.addEventListener('input', () => { fType.disabled = !!fLang.value.trim(); });

  function toIri(text) {
    const S = R.state();
    text = text.trim();
    if (!text) return null;
    if (text.startsWith('<') && text.endsWith('>')) return text.slice(1, -1);
    if (/^[a-z][a-z0-9+.-]*:\/\//i.test(text) || text.startsWith('urn:')) return text;
    const i = text.indexOf(':');
    if (i < 0) return null;
    const ns = S.prefixes[text.slice(0, i)];
    return ns ? ns + text.slice(i + 1) : null;
  }
  // short name for any address, including terms the open file doesn't define (xsd:string, owl:Class, …)
  function disp(iri) {
    const n = R.info(iri);
    if (n.kind !== 'meta' && n.display) return n.display;
    const S = R.state();
    let best = null;
    for (const [pfx, ns] of Object.entries(S ? S.prefixes : {})) {
      if (ns && iri.startsWith(ns) && iri.length > ns.length && (!best || ns.length > best[1].length)) best = [pfx, ns];
    }
    return best ? best[0] + ':' + iri.slice(best[1].length) : '<' + iri + '>';
  }
  const fromLit = l => ({ lit: { v: l.v, lang: l.lang || '', dt: l.dt || '' } });
  function readLit() {
    const lang = fLang.value.trim();
    const dt = !lang && fType.value ? XSD + fType.value : '';
    return { lit: { v: fValue.value, lang, dt } };
  }
  function openLit(subject, old) {
    if (!allowed()) return;
    const S = R.state();
    editing = { subject, old };
    litTitle.textContent = old ? 'Edit value' : 'Add a label, definition or other value';
    litSub.textContent = R.displayName(subject);
    fErr.textContent = '';
    const names = new Set(COMMON.filter(c => toIri(c)));
    for (const n of S.nodes.values()) {
      if (n.kind === 'property' && n.types.some(t => /#(DatatypeProperty|AnnotationProperty)$/.test(t))) names.add(n.display);
    }
    propNames = [...names];
    fProp.value = old ? R.displayName(old.p) : '';
    fProp.readOnly = !!old;
    fValue.value = old ? old.v : '';
    const known = old && old.dt && old.dt.startsWith(XSD) && DATATYPES.some(([v]) => v === old.dt.slice(XSD.length));
    fType.value = known ? old.dt.slice(XSD.length) : '';
    let lang = old ? (old.lang || '') : '';
    if (!old) {   // new values default to the language this term already uses
      const used = (R.current && R.current.lits || []).map(l => l.lang).filter(Boolean);
      lang = used[0] || localStorage.getItem('ontodesk.lang') || '';
    }
    fLang.value = fType.value ? '' : lang;
    fLang.disabled = !!fType.value; fType.disabled = !!fLang.value;
    if (old && old.dt && !known) {   // a datatype this dialog doesn't offer: keep it as it is
      fType.replaceChildren(...DATATYPES.map(([v, label]) => h('option', { value: v }, label)), h('option', { value: '__keep' }, R.displayName(old.dt)));
      fType.value = '__keep'; fLang.disabled = true;
    } else if (fType.options.length > DATATYPES.length) {
      fType.replaceChildren(...DATATYPES.map(([v, label]) => h('option', { value: v }, label)));
      fType.value = known ? old.dt.slice(XSD.length) : '';
    }
    litDlg.showModal();
    (old ? fValue : fProp).focus();
  }
  litForm.addEventListener('submit', async e => {
    e.preventDefault();
    const p = editing.old ? editing.old.p : toIri(fProp.value);
    if (!p) { fErr.textContent = 'Choose a property from the list, or type one as prefix:name or a full address.'; fProp.focus(); return; }
    if (!fValue.value) { fErr.textContent = 'The value is empty.'; fValue.focus(); return; }
    const value = readLit();
    if (fType.value === '__keep') value.lit.dt = editing.old.dt;
    if (value.lit.lang) { try { localStorage.setItem('ontodesk.lang', value.lit.lang); } catch (_) { /* private mode */ } }
    const op = editing.old
      ? { op: 'replace', s: editing.subject, p, old: fromLit(editing.old), new: value }
      : { op: 'add', s: editing.subject, p, o: value };
    litSave.disabled = true;
    const ok = await applyOps([op]);
    litSave.disabled = false;
    if (ok) litDlg.close(); else fErr.textContent = 'That change could not be applied (see the message below).';
  });

  // ---------- controls inside the inspector ----------
  // with several files open, only a term written in exactly one of them can be edited (in that file)
  const editableTerm = d => canEdit() && d && !d.id.startsWith('_:') && d.kind !== 'meta'
    && (openFiles().length === 1 || definingFile(d) === target().id);
  R.hooks.literal.push((l, el) => {
    const d = R.current;
    if (!editableTerm(d)) return;
    el.append(h('span', { class: 'lit-actions' },
      h('button', { type: 'button', title: 'Edit this value', onclick: ev => { ev.stopPropagation(); openLit(d.id, l); } }, 'Edit'),
      h('button', { type: 'button', class: 'rm', title: 'Remove this value', 'aria-label': 'Remove this value',
        onclick: async ev => {
          ev.stopPropagation();
          if (await applyOps([{ op: 'remove', s: d.id, p: l.p, o: fromLit(l) }])) toast('Removed. Use Undo to bring it back.');
        } }, '✕')));
  });
  let draftOf = null;
  R.hooks.details.push((d, el) => {
    if (openFiles().length > 1) {
      const t = target();
      if ((t ? t.id : null) !== draftOf) { draftOf = t ? t.id : null; refreshDraft(); } else renderBar();
    }
    if (!(openFiles().some(f => f.source === 'workspace') || hasWorkspace()) || d.kind === 'meta') return;
    if (editableTerm(d)) {
      const copy = el.querySelector('.icon-btn');
      if (copy) copy.after(
        h('button', { class: 'icon-btn', type: 'button', title: 'Give this term a new name, in every file that uses it', onclick: () => openRename(d) }, 'Rename'),
        h('button', { class: 'icon-btn danger', type: 'button', title: 'Remove this term from the file', onclick: () => deleteTerm(d) }, 'Delete'));
      const slot = (key, button, extras) => {
        const sec = el.querySelector(`[data-sec="${key}"]`);
        if (!sec) return;
        sec.classList.add('has-actions');
        sec.querySelector('.sec-actions').append(button);
        if (extras) sec.querySelector('.sec-body').append(...extras.filter(Boolean));
      };
      slot('values', h('button', { class: 'more', type: 'button', title: 'Add a label, definition or other value', onclick: () => openLit(d.id, null) }, '+ Add'));
      slot('relations', addMenu(d), relationExtras(d));
    } else if (!d.id.startsWith('_:')) {
      const twin = workspaceTwin();
      el.append(h('div', { class: 'd-edit' }, h('span', { class: 'why' }, 'Read-only: ' + (whyNot()
        || 'This term is written in more than one of the open files, or in none of them. Open a single file to edit it.')),
        twin ? h('button', { class: 'btn', type: 'button', onclick: () => { location.hash = '#files=' + twin.id; } }, 'Open the editable copy: ' + twin.name) : null));
    }
  });

  // ---------- relations to other terms ----------
  const NSX = { rdf: 'http://www.w3.org/1999/02/22-rdf-syntax-ns#', rdfs: 'http://www.w3.org/2000/01/rdf-schema#', owl: 'http://www.w3.org/2002/07/owl#' };
  const P = {
    type: NSX.rdf + 'type', subClassOf: NSX.rdfs + 'subClassOf', equivalentClass: NSX.owl + 'equivalentClass', disjointWith: NSX.owl + 'disjointWith',
    domain: NSX.rdfs + 'domain', range: NSX.rdfs + 'range', subPropertyOf: NSX.rdfs + 'subPropertyOf', inverseOf: NSX.owl + 'inverseOf'
  };
  const XSD_TYPES = ['string', 'integer', 'decimal', 'boolean', 'date', 'dateTime', 'anyURI', 'double'].map(t => XSD + t);
  const OWL_TYPES = ['Class', 'NamedIndividual', 'ObjectProperty', 'DatatypeProperty', 'AnnotationProperty'].map(t => NSX.owl + t);
  const COMMON_REL = ['rdfs:seeAlso', 'owl:sameAs', 'owl:differentFrom', 'skos:broader', 'skos:narrower', 'skos:related', 'skos:exactMatch', 'skos:closeMatch'];
  const CHARACTERISTICS = [['FunctionalProperty', 'Functional'], ['InverseFunctionalProperty', 'Inverse functional'], ['TransitiveProperty', 'Transitive'],
    ['SymmetricProperty', 'Symmetric'], ['AsymmetricProperty', 'Asymmetric'], ['ReflexiveProperty', 'Reflexive'], ['IrreflexiveProperty', 'Irreflexive']];
  const kindFor = p => (p === P.type ? 'type' : p === P.range ? 'range' : [P.subClassOf, P.equivalentClass, P.disjointWith, P.domain].includes(p) ? 'class'
    : [P.subPropertyOf, P.inverseOf].includes(p) ? 'property' : 'any');

  const rTitle = h('h2', {}, 'Add a relation');
  const rSub = h('p', { class: 'sub' });
  const rPred = h('input', { type: 'text', autocomplete: 'off', placeholder: 'e.g. rdfs:seeAlso or one of your properties' });
  let relNames = [];
  const rPredRow = h('label', {}, 'Relation', combo(rPred, () => relNames));
  const rCreate = h('div', { class: 'rel-create', hidden: true });       // offered when the typed relation does not exist yet
  const rSearch = h('input', { type: 'text', autocomplete: 'off', placeholder: 'Type to search by name or label' });
  const rResults = h('div', { class: 'pick-list', role: 'listbox' });
  const rPicked = h('div', { class: 'pick-chosen' });
  const rErr = h('div', { class: 'err', role: 'alert' });
  const rApply = h('button', { class: 'btn primary', type: 'submit' }, 'Apply');
  const relForm = h('form', { method: 'dialog' }, rTitle, rSub, rPredRow, rCreate,
    h('label', {}, 'Points to', rSearch), rResults, rPicked, rErr,
    h('div', { class: 'foot' }, h('button', { class: 'btn', type: 'button', onclick: () => relDlg.close() }, 'Cancel'), rApply));
  const relDlg = h('dialog', { class: 'ontodesk' }, relForm);
  document.body.append(relDlg);
  let rel = null;   // { subject, p (fixed or null), old (address or null), kind, picked }

  const KIND_WORD = { class: 'class', property: 'property', individual: 'individual', ontology: 'ontology' };
  const PICK_SHOWN = 40;
  // The classes a relation says it points to (rdfs:range), with their subclasses. null: it does not say.
  const rangeCache = new Map();
  function rangeOf(p) {
    const S = R.state();
    if (!p || !S) return null;
    if (rangeCache.get('state') !== S) { rangeCache.clear(); rangeCache.set('state', S); }
    if (rangeCache.has(p)) return rangeCache.get(p);
    const top = S.edges.filter(e => e.from === p && e.pred === P.range && (S.nodes.get(e.to) || {}).kind === 'class').map(e => e.to);
    let found = null;
    if (top.length) {
      const all = new Set(top);
      for (let grew = true; grew;) {
        grew = false;
        for (const e of S.edges) if (e.pred === P.subClassOf && all.has(e.to) && !all.has(e.from)) { all.add(e.from); grew = true; }
      }
      const members = [...S.nodes.values()].filter(n => n.kind !== 'blank' && (n.types || []).some(t => all.has(t))).length;
      if (members) found = { top, all, members };          // a class without members narrows nothing
    }
    rangeCache.set(p, found);
    return found;
  }
  function candidates(kind, query, fit) {
    const S = R.state(), ql = query.trim().toLowerCase();
    const kindOk = n => (kind === 'class' || kind === 'range' || kind === 'type' ? n.kind === 'class' : kind === 'property' ? n.kind === 'property' : n.kind !== 'blank');
    // `fit`: only members of the classes the relation points to
    const want = n => kindOk(n) && (!fit || (n.types || []).some(t => fit.all.has(t)));
    const hits = [];
    for (const n of S.nodes.values()) {
      if (!want(n) || n.id === rel.subject || n.id.startsWith('_:')) continue;
      const name = n.local.toLowerCase(), label = (n.label || '').toLowerCase();
      if (!ql) { hits.push([2, n]); continue; }
      const rank = name.startsWith(ql) || label.startsWith(ql) ? 0 : (name.includes(ql) || label.includes(ql) || n.display.toLowerCase().includes(ql)) ? 1 : -1;
      if (rank >= 0) hits.push([rank, n]);
    }
    hits.sort((a, b) => a[0] - b[0] || a[1].local.localeCompare(b[1].local));
    // Either everything or nothing: without a search the list is only shown when it holds every choice. A cut-off
    // list of some forty out of thousands looks complete and is not.
    const cut = hits.length > PICK_SHOWN;
    const out = (cut && !ql ? [] : hits.slice(0, PICK_SHOWN)).map(([, n]) => ({ iri: n.id, display: n.display, label: n.label, what: KIND_WORD[n.kind] || n.kind }));
    out.total = hits.length;
    const extra = kind === 'range' ? XSD_TYPES : kind === 'type' ? OWL_TYPES : [];
    for (const x of extra) {
      const short = disp(x);
      if (!ql || short.toLowerCase().includes(ql)) out.push({ iri: x, display: short, label: '', what: kind === 'range' ? 'kind of value' : 'OWL type' });
    }
    return out;
  }
  function pick(c) {
    rel.picked = c ? c.iri : null;
    rPicked.replaceChildren(...(c ? [h('span', {}, 'Selected: '), h('code', {}, c.display), c.label ? h('span', {}, ' “' + c.label + '”') : null].filter(Boolean) : []));
    rErr.textContent = '';
  }
  // the relation being added, and whether the list is narrowed to what it points to
  const relPred = () => rel.p || toIri(rPred.value) || '';
  const relFit = kind => (kind === 'any' && !rel.anyTarget ? rangeOf(relPred()) : null);
  function renderCreate() {
    const S = R.state(), v = rPred.value.trim(), vl = v.toLowerCase();
    const iri = toIri(v);
    // offered once what is typed can no longer become one of the listed relations
    const unknown = !rel.p && v && !/\s/.test(v) && !(iri && S.nodes.has(iri)) && !relNames.some(n => n.toLowerCase().includes(vl));
    rCreate.hidden = !unknown;
    if (!unknown) return;
    const local = (iri || v).replace(/^.*[#/:]/, '');
    rCreate.replaceChildren(h('span', {}, 'There is no relation called ', h('code', {}, v), ' yet.'),
      h('button', { class: 'btn', type: 'button', onclick: () => {
        const subject = rel.subject;
        relDlg.close();
        openNew({ kind: 'objprop', name: local, ns: iri ? iri.slice(0, iri.length - local.length) : null,
          // back to the term the relation was being added to, with the new relation filled in
          then: async made => { if (R.state().nodes.has(subject)) await R.selectNode(subject, { keepTab: true }); openRel(subject, { p: made, title: 'Add a relation' }); } });
      } }, `Create relation “${local}”…`));
  }
  function renderResults() {
    renderCreate();
    const kind = rel.p ? rel.kind : kindFor(toIri(rPred.value) || '');
    const fit = relFit(kind);
    const list = candidates(kind, rSearch.value, fit);
    const typed = rSearch.value.trim();
    const rows = list.map(c => h('button', { type: 'button', class: 'pick' + (c.iri === rel.picked ? ' on' : ''), role: 'option',
      onclick: () => { pick(c); rSearch.value = c.display; renderResults(); } },
      h('code', {}, c.display), c.label ? h('span', { class: 'lb' }, c.label) : null, h('span', { class: 'kd' }, c.what)));
    const note = text => h('div', { class: 'pick-none' }, text);
    if (!typed && list.total > PICK_SHOWN) rows.unshift(note(`${list.total.toLocaleString()} terms can be chosen here. Type part of a name or label to find one.`));
    else if (typed && list.total > PICK_SHOWN) rows.push(note(`The first ${PICK_SHOWN} of ${list.total.toLocaleString()} matches. Type more to narrow it down.`));
    else if (!list.length) rows.push(note('No match in this file. You can also type a full name such as prefix:Name or https://… to point at a term from elsewhere.'));
    // narrowed to what the relation points to: say so, and offer the way out
    const range = kind === 'any' ? rangeOf(relPred()) : null;
    if (range) {
      const names = range.top.map(disp).join(', ');
      const swap = h('button', { class: 'pick-swap', type: 'button', onclick: () => { rel.anyTarget = !rel.anyTarget; pick(null); renderResults(); rSearch.focus(); } },
        rel.anyTarget ? `Only members of ${names}` : 'Search all terms');
      rows.unshift(h('div', { class: 'pick-fit' }, h('span', {}, rel.anyTarget ? 'All terms are searched.'
        : [`This relation points to `, h('code', {}, names), `: its ${range.members.toLocaleString()} member${range.members === 1 ? ' is' : 's are'} offered.`]), swap));
    }
    rResults.replaceChildren(...rows);
  }
  rSearch.addEventListener('input', () => { pick(null); renderResults(); });
  rPred.addEventListener('input', () => { rel.anyTarget = false; renderResults(); });
  rSearch.addEventListener('keydown', e => {
    if (e.key === 'Enter' && !rel.picked) {
      const kind = rel.p ? rel.kind : kindFor(toIri(rPred.value) || '');
      const first = candidates(kind, rSearch.value, relFit(kind))[0];
      if (first && rSearch.value.trim()) { e.preventDefault(); pick(first); rSearch.value = first.display; renderResults(); }
    }
  });
  function openRel(subject, { p = null, old = null, kind = null, title = null } = {}) {
    if (!allowed()) return;
    const S = R.state();
    rel = { subject, p, old, kind: kind || (p ? kindFor(p) : 'any'), picked: null };
    rTitle.textContent = title || (old ? 'Change what this points to' : 'Add a relation');
    rSub.textContent = disp(subject) + (p ? '   ' + disp(p) : '');
    rPredRow.hidden = !!p;
    if (!p) {
      const names = new Set(['rdf:type', ...COMMON_REL].filter(c => toIri(c)));
      for (const n of S.nodes.values()) if (n.kind === 'property' && !n.types.some(t => /#(DatatypeProperty|AnnotationProperty)$/.test(t))) names.add(n.display);
      relNames = [...names];
      rPred.value = '';
    }
    rSearch.value = ''; rErr.textContent = '';
    pick(null); renderResults();
    relDlg.showModal();
    (p ? rSearch : rPred).focus();
  }
  relForm.addEventListener('submit', async e => {
    e.preventDefault();
    const p = rel.p || toIri(rPred.value);
    if (!p) { rErr.textContent = 'Choose a relation from the list, or type one as prefix:name or a full address.'; rPred.focus(); return; }
    const o = rel.picked || toIri(rSearch.value);
    if (!o) { rErr.textContent = 'Pick a term from the list, or type one as prefix:Name or a full address.'; rSearch.focus(); return; }
    const op = rel.old ? { op: 'replace', s: rel.subject, p, old: { iri: rel.old }, new: { iri: o } } : { op: 'add', s: rel.subject, p, o: { iri: o } };
    rApply.disabled = true;
    const ok = await applyOps([op]);
    rApply.disabled = false;
    if (ok) relDlg.close(); else rErr.textContent = 'That change could not be applied (see the message below).';
  });

  // Replace / Remove appear on a relation's chip when the pointer is over it (or it has keyboard focus)
  R.hooks.relation.push((d, p, o, wrap) => {
    if (!editableTerm(d) || o.startsWith('_:')) return;
    const words = REL_WORDS[p] || disp(p);
    wrap.classList.add('can-edit');
    wrap.append(h('span', { class: 'rchip-hint', 'aria-hidden': 'true' }, '⋯'),
      h('span', { class: 'rchip-acts' },
        h('button', { type: 'button', title: `Keep "${words}" but point it to a different term`, onclick: ev => { ev.stopPropagation(); openRel(d.id, { p, old: o }); } }, 'Replace'),
        h('button', { type: 'button', class: 'rm', title: 'Remove this statement from the term', 'aria-label': 'Remove',
          onclick: async ev => { ev.stopPropagation(); if (await applyOps([{ op: 'remove', s: d.id, p, o: { iri: o } }])) toast('Removed. Use Undo to bring it back.'); } }, '✕')));
  });
  // "+ Add" in the Relations section: one menu, each choice in plain words with the technical name beside it.
  // [words, technical name, what it opens]
  function addChoices(d) {
    const rel = (p, kind, title) => () => openRel(d.id, { p, kind, title });
    const other = ['Other…', 'any relation, also a type', () => openRel(d.id)];
    if (d.kind === 'class') return [
      ['Is a kind of…', 'superclass', rel(P.subClassOf, 'class', 'Is a kind of')],
      ['Means the same as…', 'equivalent class', rel(P.equivalentClass, 'class', 'Means the same as')],
      ['Never overlaps with…', 'disjoint class', rel(P.disjointWith, 'class', 'Never overlaps with')],
      ['New relationship to another class…', 'new property', () => openNew({ kind: 'objprop', domain: d.display, then: () => R.selectNode(d.id, { keepTab: true }) })],
      other];
    if (d.kind === 'property') return [
      ['Starts from…', 'domain', rel(P.domain, 'class', 'Starts from')],
      ['Points to…', 'range', rel(P.range, 'range', 'Points to')],
      ['Is a special case of…', 'super-property', rel(P.subPropertyOf, 'property', 'Is a special case of')],
      ['Is the reverse of…', 'inverse', rel(P.inverseOf, 'property', 'Is the reverse of')],
      other];
    if (d.kind === 'individual') return [['Is a…', 'its class', rel(P.type, 'class', 'Is a')], other];
    return [other];
  }
  let openAddMenu = null;
  document.addEventListener('click', () => { if (openAddMenu) openAddMenu(); });
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && openAddMenu) openAddMenu(); });
  function addMenu(d) {
    const menu = h('div', { class: 'add-menu', role: 'menu', hidden: true });
    const button = h('button', { class: 'more', type: 'button', title: 'Add a relation to another term', 'aria-haspopup': 'menu' }, '+ Add');
    const close = () => { menu.hidden = true; if (openAddMenu === close) openAddMenu = null; };
    button.addEventListener('click', e => {
      e.stopPropagation();
      if (!menu.hidden) { close(); return; }
      if (openAddMenu) openAddMenu();
      menu.replaceChildren(...addChoices(d).map(([words, tech, run]) => {
        const b = h('button', { type: 'button', role: 'menuitem' }, h('span', { class: 'n' }, words), h('span', { class: 'r' }, tech));
        b.addEventListener('click', ev => { ev.stopPropagation(); close(); run(); });
        return b;
      }));
      menu.hidden = false; openAddMenu = close;
    });
    return h('span', { class: 'add-wrap' }, button, menu);
  }
  // what the editor adds below the relations: the characteristics of a property
  function relationExtras(d) {
    let chars = null;
    if (d.kind === 'property') {
      const isData = d.types.some(t => t.endsWith('#DatatypeProperty')), isAnnot = d.types.some(t => t.endsWith('#AnnotationProperty')) && !d.types.some(t => t.endsWith('#ObjectProperty'));
      const offered = isAnnot ? [] : isData ? CHARACTERISTICS.slice(0, 1) : CHARACTERISTICS;
      if (offered.length) {
        chars = h('div', { class: 'rel-chars' }, h('span', { class: 'rel-pred' }, 'Characteristics'), offered.map(([name, label]) => {
          const iri = NSX.owl + name;
          const cb = h('input', { type: 'checkbox' });
          cb.checked = d.types.includes(iri);
          cb.addEventListener('change', async () => {
            cb.disabled = true;
            const ok = await applyOps([{ op: cb.checked ? 'add' : 'remove', s: d.id, p: P.type, o: { iri } }]);
            if (!ok) { cb.checked = !cb.checked; cb.disabled = false; }
          });
          return h('label', {}, cb, ' ' + label);
        }));
      }
    }
    return [chars];
  }

  // ---------- pending changes ----------
  const chgBody = h('div', { class: 'body' });
  const changesDlg = h('dialog', { class: 'ontodesk wide' }, chgBody);
  document.body.append(changesDlg);
  const showVal = v => (v.iri ? [h('code', { title: v.iri }, v.display)]
    : [h('span', {}, '“' + v.v + '”'), v.lang ? h('span', { class: 'tag' }, '@' + v.lang) : null, v.dt ? h('span', { class: 'tag' }, v.dt) : null]);

  // ---------- whole terms: create, rename, delete ----------
  const RDFS_LABEL = 'http://www.w3.org/2000/01/rdf-schema#label';
  const KINDS = [
    ['class', 'Class', NSX.owl + 'Class', 'Kind of (optional)', 'class'],
    ['individual', 'Individual', NSX.owl + 'NamedIndividual', 'Is a (its class)', 'class'],
    ['objprop', 'Property linking two terms', NSX.owl + 'ObjectProperty', 'Special case of (optional)', 'property'],
    ['dataprop', 'Property holding a value', NSX.owl + 'DatatypeProperty', 'Special case of (optional)', 'property']
  ];
  const namesOf = kind => { const out = []; for (const n of R.state().nodes.values()) if (n.kind === kind && !n.id.startsWith('_:')) out.push(n.display);
    // short names first; terms written as a full address after them
    return out.sort((a, b) => a.startsWith('<') - b.startsWith('<') || a.localeCompare(b)); };
  // the namespace most terms of the open files are written in: where a new term most likely belongs
  function usualNamespace() {
    const count = new Map();
    const cur = R.current && !R.current.id.startsWith('_:') ? R.current.id : null;
    const ns = iri => iri.slice(0, Math.max(iri.lastIndexOf('#'), iri.lastIndexOf('/')) + 1);
    if (cur) return ns(cur);
    for (const n of R.state().nodes.values()) if (!n.external && n.kind !== 'blank' && n.kind !== 'meta') count.set(ns(n.id), (count.get(ns(n.id)) || 0) + 1);
    return [...count].sort((a, b) => b[1] - a[1]).map(x => x[0])[0] || '';
  }
  const writableOpen = () => openFiles().filter(f => f.writable);
  async function editFile(file, ops, selectAfter) {
    const ok = await run(() => post('/api/edit', { file: file.id, rev: file.rev, ops }), { reselect: false });
    if (ok) {
      editOrder.push(file.id); redoOrder.length = 0;
      await R.refreshFiles(); renderBar();
      if (selectAfter && R.state().nodes.has(selectAfter)) R.selectNode(selectAfter, { focus: true });
    }
    return ok;
  }

  const nKind = h('select', {}, KINDS.map(([v, label]) => h('option', { value: v }, label)));
  const nNs = h('input', { type: 'text', autocomplete: 'off', spellcheck: 'false' });
  const nName = h('input', { type: 'text', autocomplete: 'off', spellcheck: 'false', placeholder: 'e.g. Invoice (no spaces)', required: true });
  const nLabel = h('input', { type: 'text', autocomplete: 'off', placeholder: 'The name people read (optional)' });
  const nDef = h('textarea', { spellcheck: 'true', rows: '2', placeholder: 'What it means, in a sentence or two (optional)' });
  const nParent = h('input', { type: 'text', autocomplete: 'off', spellcheck: 'false' });
  const nParentCap = h('span', {}, '');
  // for a property: the class it starts from, and what it points to (a class, or a kind of value)
  const nDomain = h('input', { type: 'text', autocomplete: 'off', spellcheck: 'false', placeholder: 'Type to pick a class' });
  const nRange = h('input', { type: 'text', autocomplete: 'off', spellcheck: 'false', placeholder: 'Type to pick a class' });
  const nRangeType = h('select', {}, h('option', { value: '' }, 'Not stated'), XSD_TYPES.map(x => h('option', { value: x }, 'xsd:' + x.slice(XSD.length))));
  const nRangeCombo = combo(nRange, () => namesOf('class'));
  const nRangeCap = h('span', {}, '');
  const nEnds = h('div', { class: 'new-ends' },
    h('label', {}, 'Starts from (domain, optional)', combo(nDomain, () => namesOf('class'))),
    h('label', {}, nRangeCap, nRangeCombo, nRangeType));
  const nFile = h('select', {});
  const nFileRow = h('label', {}, 'Write it in', nFile);
  const nIri = h('code', { class: 'new-iri' });
  const nErr = h('div', { class: 'err', role: 'alert' });
  const kindRow = () => KINDS.find(k => k[0] === nKind.value);
  const newIri = () => nNs.value.trim() + nName.value.trim();
  const paintNew = () => {
    const k = kindRow();
    nParentCap.textContent = k[3];
    nParent.placeholder = k[4] === 'class' ? 'Type to pick a class' : 'Type to pick a property';
    // domain and range only make sense for a property; a property holding a value points to a kind of value
    const prop = k[4] === 'property', value = k[0] === 'dataprop';
    nEnds.hidden = !prop;
    nRangeCap.textContent = value ? 'Kind of value (range, optional)' : 'Points to (range, optional)';
    nRangeCombo.hidden = value; nRangeType.hidden = !value;
    nIri.textContent = nName.value.trim() ? newIri() : '';
    nErr.textContent = '';
  };
  [nKind, nNs, nName].forEach(el => el.addEventListener('input', paintNew));
  const newForm = h('form', { method: 'dialog' },
    h('h2', {}, 'New term'),
    h('p', { class: 'chg-note' }, 'The term is added to the file as an unsaved change, like any other edit.'),
    h('label', {}, 'What it is', nKind),
    h('div', { class: 'row' }, h('label', {}, 'Namespace', nNs), h('label', {}, 'Name', nName)),
    h('div', { class: 'new-iri-row' }, h('span', {}, 'Full IRI: '), nIri),
    h('label', {}, 'Label', nLabel),
    h('label', {}, 'Definition', nDef),
    nEnds,
    h('label', {}, nParentCap, combo(nParent, () => namesOf(kindRow()[4]))),
    nFileRow, nErr,
    h('div', { class: 'foot' }, h('button', { class: 'btn', type: 'button', onclick: () => newDlg.close() }, 'Cancel'),
      h('button', { class: 'btn primary', type: 'submit' }, 'Create')));
  const newDlg = h('dialog', { class: 'ontodesk' }, newForm);
  document.body.append(newDlg);
  let newThen = null;            // what to do with the term once it is created (set by whoever opened the dialog)
  function openNew(opts = {}) {
    if (!allowed()) return;
    newThen = opts.then || null;
    const files = writableOpen();
    if (!files.length) { toast(whyNot() || 'None of the open files can be edited.', true); return; }
    nFile.replaceChildren(...files.map(f => h('option', { value: f.id }, f.name)));
    const t = target();
    if (t && files.some(f => f.id === t.id)) nFile.value = t.id;
    nFileRow.hidden = files.length < 2;
    nNs.value = usualNamespace(); nName.value = ''; nLabel.value = ''; nDef.value = ''; nParent.value = '';
    nDomain.value = ''; nRange.value = ''; nRangeType.value = '';
    if (R.current && R.current.kind === 'class') nParent.value = R.current.display;
    nKind.value = opts.kind || 'class';
    if (opts.kind) nParent.value = '';
    if (opts.name) nName.value = opts.name;
    if (opts.ns) nNs.value = opts.ns;
    if (opts.domain) nDomain.value = opts.domain;
    paintNew();
    newDlg.showModal(); (opts.name ? nLabel : nName).focus();
  }
  newForm.addEventListener('submit', async e => {
    e.preventDefault();
    const k = kindRow(), iri = newIri(), name = nName.value.trim();
    if (!/^[A-Za-z_][\w.\-]*$/.test(name)) { nErr.textContent = 'The name may contain letters, digits, _ . and -, and must start with a letter.'; return; }
    if (!/^[a-z][a-z0-9+.\-]*:\S+[#/:]$/i.test(nNs.value.trim())) { nErr.textContent = 'The namespace must be a full address ending in # or /, for example https://example.org/model#'; return; }
    if (R.state().nodes.has(iri)) { nErr.textContent = 'A term with this IRI already exists.'; return; }
    const statements = [{ p: P.type, o: { iri: k[2] } }];
    const parent = nParent.value.trim() ? toIri(nParent.value) : null;
    if (nParent.value.trim() && !parent) { nErr.textContent = 'Pick the ' + k[4] + ' from the list, or leave the field empty.'; return; }
    if (k[0] === 'individual') {
      if (!parent) { nErr.textContent = 'An individual needs the class it belongs to.'; return; }
      statements.push({ p: P.type, o: { iri: parent } });
    } else if (parent) statements.push({ p: k[0] === 'class' ? P.subClassOf : P.subPropertyOf, o: { iri: parent } });
    if (k[4] === 'property') {
      const ends = [[nDomain, P.domain, 'the class it starts from'], k[0] === 'dataprop' ? null : [nRange, P.range, 'the class it points to']].filter(Boolean);
      for (const [field, pred, what] of ends) {
        const text = field.value.trim();
        if (!text) continue;
        const end = toIri(text);
        if (!end) { nErr.textContent = `Pick ${what} from the list, or leave the field empty.`; field.focus(); return; }
        statements.push({ p: pred, o: { iri: end } });
      }
      if (k[0] === 'dataprop' && nRangeType.value) statements.push({ p: P.range, o: { iri: nRangeType.value } });
    }
    if (nLabel.value.trim()) statements.push({ p: RDFS_LABEL, o: { lit: { v: nLabel.value.trim(), lang: 'en', dt: '' } } });
    if (nDef.value.trim()) statements.push({ p: 'http://www.w3.org/2004/02/skos/core#definition', o: { lit: { v: nDef.value.trim(), lang: 'en', dt: '' } } });
    const file = openFiles().find(f => f.id === nFile.value);
    newDlg.close();
    const then = newThen; newThen = null;
    // made for use somewhere else (a relation typed in Add a relation): stay on the term the user was on
    if (await editFile(file, [{ op: 'create', s: iri, statements }], then ? null : iri)) {
      toast('Created ' + disp(iri) + '. It is unsaved until you save it in Changes.');
      if (then) then(iri);
    }
  });
  R.newTerm = openNew;                               // other screens open the same dialog (opts.then gets the new IRI)
  const newBtn = h('button', { class: 'btn', type: 'button', title: 'Add a new class, property or individual' }, '+ New term');
  newBtn.addEventListener('click', () => openNew());
  bar.append(newBtn);

  // rename: the same name is changed in every workspace file that writes it
  const rnTo = h('input', { type: 'text', autocomplete: 'off', spellcheck: 'false', required: true });
  const rnPlan = h('div', { class: 'rn-plan' });
  const rnErr = h('div', { class: 'err', role: 'alert' });
  const rnSub = h('p', { class: 'sub' });
  const rnGo = h('button', { class: 'btn primary', type: 'submit' }, 'Rename');
  const rnForm = h('form', { method: 'dialog' }, h('h2', {}, 'Rename term'), rnSub,
    h('label', {}, 'New name', rnTo),
    h('p', { class: 'chg-note' }, 'Write it short (prefix:Name) or as a full IRI. Labels and definitions are not changed, only the name used in the files.'),
    rnPlan, rnErr,
    h('div', { class: 'foot' }, h('button', { class: 'btn', type: 'button', onclick: () => rnDlg.close() }, 'Cancel'), rnGo));
  const rnDlg = h('dialog', { class: 'ontodesk' }, rnForm);
  document.body.append(rnDlg);
  let rnOld = null, rnTimer = null, rnSeq = 0;
  const rnTarget = () => { const v = rnTo.value.trim(); return v ? toIri(v) : null; };
  async function rnPreview() {
    const to = rnTarget(), seq = ++rnSeq;
    rnErr.textContent = ''; rnGo.disabled = true;
    if (!to) { rnPlan.replaceChildren(h('p', { class: 'why' }, rnTo.value.trim() ? 'The prefix is not known in these files. Use a known prefix or the full IRI.' : '')); return; }
    if (to === rnOld) { rnPlan.replaceChildren(h('p', { class: 'why' }, 'That is its name now.')); return; }
    try {
      const r = await post('/api/rename', { iri: rnOld, to, dryRun: true });
      if (seq !== rnSeq) return;
      const bad = r.files.filter(f => f.status === 'failed');
      rnPlan.replaceChildren(h('strong', {}, 'Where the name is written'),
        h('ul', { class: 'imp-list' }, r.files.map(f => h('li', { class: f.status === 'ok' ? null : 'warn' },
          h('code', {}, f.name), ` · ${f.statements} statement${f.statements === 1 ? '' : 's'}`,
          f.status === 'ok' ? ' · will be changed' : f.status === 'readonly' ? ' · cannot be edited here, so the old name stays there: change it by hand. ' + (f.reason || '') : ' · cannot be changed: ' + f.reason))),
        h('p', { class: 'why' }, 'New IRI: ' + to));
      rnGo.disabled = bad.length > 0 || !r.files.some(f => f.status === 'ok');
      if (bad.length) rnErr.textContent = 'Nothing is renamed while one of the files cannot take the change.';
    } catch (err) { if (seq === rnSeq) { rnPlan.replaceChildren(); rnErr.textContent = err.message; } }
  }
  rnTo.addEventListener('input', () => { clearTimeout(rnTimer); rnGo.disabled = true; rnTimer = setTimeout(rnPreview, 250); });
  function openRename(d) {
    if (!allowed()) return;
    rnOld = d.id;
    rnSub.textContent = disp(d.id) + '   ' + d.id;
    rnTo.value = disp(d.id).startsWith('<') ? d.id : disp(d.id);
    rnPlan.replaceChildren(); rnErr.textContent = ''; rnGo.disabled = true;
    rnDlg.showModal(); rnTo.focus(); rnTo.select();
  }
  rnForm.addEventListener('submit', async e => {
    e.preventDefault();
    const to = rnTarget();
    if (!to || rnGo.disabled) return;
    rnDlg.close();
    let done = null;
    const ok = await run(async () => { done = await post('/api/rename', { iri: rnOld, to }); return null; }, { reselect: false });
    if (!ok || !done) return;
    if (!done.applied) { toast('Nothing was renamed: ' + (done.files.find(f => f.status === 'failed') || {}).reason, true); return; }
    const changed = done.files.filter(f => f.status === 'ok');
    changed.forEach(f => editOrder.push(f.file)); redoOrder.length = 0;
    await R.refreshFiles(); await refreshDraft(); renderBar();
    if (R.state().nodes.has(to)) R.selectNode(to, { focus: true });
    const left = done.files.length - changed.length;
    toast(`Renamed in ${changed.length} file${changed.length === 1 ? '' : 's'}`
      + (left ? `. ${left} file${left === 1 ? '' : 's'} still use the old name.` : '.'), left > 0);
  });
  async function deleteTerm(d) {
    if (await applyOps([{ op: 'delete', s: d.id }])) toast('Deleted ' + disp(d.id) + '. Use Undo to bring it back.');
  }

  function changeRow(c, lost) {
    const head = h('div', { class: 't' }, c.text ? c.sDisplay : c.sDisplay + '  ' + c.pDisplay);
    let body;
    if (c.text) body = h('div', { class: 'v' }, c.text);
    else if (c.op === 'replace') body = h('div', { class: 'v' }, h('span', { class: 'old' }, showVal(c.old)), '  →  ', showVal(c.new));
    else body = h('div', { class: 'v' }, c.op === 'add' ? 'Added ' : 'Removed ', showVal(c.value));
    return h('div', { class: 'chg ' + (lost ? 'lost' : c.op) }, head, body, lost ? h('div', { class: 'reason' }, c.reason) : null);
  }
  // what the unsaved changes, taken together, still leave open. Each follow-up can be applied from here.
  function openImpact(imp, file, after) {
    if (!imp || !(imp.breaks.length + imp.followUps.length + imp.notes.length)) return [];
    const box = h('div', { class: 'imp-open' }, h('p', { class: 'chg-note' }, 'These changes leave the following open. Saving is still possible.'), ...impactList(imp, null));
    const doable = imp.followUps.filter(f => f.ops);
    if (doable.length && file && file.writable) {
      const btn = h('button', { class: 'btn', type: 'button' }, doable.length === 1 ? 'Apply the missing change' : `Apply the ${doable.length} missing changes`);
      btn.addEventListener('click', async () => {
        if (!allowed()) return;
        btn.disabled = true;
        try {
          await post('/api/edit', { file: file.id, ops: doable.flatMap(f => f.ops) });
          if (after) await after('Added to the unsaved changes.');
        } catch (err) { toast(err.message, true); btn.disabled = false; }
      });
      box.append(btn);
    }
    return [box];
  }

  // ---------- Changes: every workspace file in one place ----------
  // What is not saved yet (as a side-by-side comparison per term), and how each file stands against the actual
  // ontology file, with Save / Discard / Update / Export / History per file. Opened from the toolbar and from the
  // "N unsaved" tag in the Files panel; `focusId` puts one file first.
  let hubFocus = null;
  // only states that call for an action get a tag; "same" is visible nowhere because there is nothing to do
  const SYNC_TEXT = { ontologyChanged: 'update available', workspaceChanged: 'not exported', bothChanged: 'update available · not exported', differs: 'differs from the actual file' };
  // A file's changes come in up to three kinds, each in its own block with its own colour and its own buttons:
  //   unsaved   edits of this session, not in the workspace file yet        -> Save, Discard
  //   export    saved in the workspace, not in the actual file yet           -> Export
  //   update    the actual file has changed since the workspace copy          -> Update
  // (when both sides changed, or it is not known which did, export and update share one block: `both`)
  const BLOCK = {
    unsaved: ['Not saved yet', 'Edits you made that are not in the workspace file yet.'],
    export: ['Saved, not exported yet', 'Saved in the workspace, but not in the actual file yet.'],
    update: ['The actual file has changed', 'The actual file has changed since your workspace copy was taken.'],
    both: ['Workspace and actual file differ', '']
  };
  // `opts.step`: the block's number when the order matters; `opts.more(dir)`: bring in the next / previous term
  function hubBlock(kind, detail, buttons, body, opts = {}) {
    const kids = (body || []).filter(Boolean);
    const bodyEl = kids.length ? h('div', { class: 'hub-body' }, kids) : null;       // scrolls by itself
    return h('div', { class: 'hub-block ' + kind },
      h('div', { class: 'hub-block-h' },
        h('div', { class: 'hub-block-t' }, h('span', { class: 'hub-kind' }, (opts.step ? opts.step + ' · ' : '') + BLOCK[kind][0]), h('span', { class: 'hub-what' }, detail || BLOCK[kind][1])),
        h('div', { class: 'hub-acts' }, bodyEl ? changeNav(bodyEl, opts.more) : null, buttons)),
      bodyEl);
  }
  // Previous / next change inside one block, as in a code editor's comparison: the arrows go from one run of
  // changed lines to the next, and on to the next term when the block shows one term at a time.
  function changeNav(scroller, more) {
    const count = h('span', { class: 'df-count' });
    let at = -1;
    const hunks = () => [...scroller.querySelectorAll('.df-cell.hunk')];
    const show = i => {
      const hs = hunks();
      if (!hs.length) { count.textContent = 'no changes'; return; }
      at = (i + hs.length) % hs.length;
      scroller.querySelectorAll('.df-cell.cur').forEach(c => c.classList.remove('cur'));
      hs[at].parentElement.querySelectorAll(`.df-cell[data-hunk="${hs[at].dataset.hunk}"]`).forEach(c => c.classList.add('cur'));
      const top = hs[at].getBoundingClientRect().top - scroller.getBoundingClientRect().top + scroller.scrollTop;
      scroller.scrollTo({ top: Math.max(0, top - 64), behavior: 'smooth' });
      count.textContent = `${at + 1} of ${hs.length}`;
    };
    const go = async dir => {
      const hs = hunks(), next = at + dir;
      if (at >= 0 && more && (next < 0 || next >= hs.length) && await more(dir)) { show(dir > 0 ? 0 : hunks().length - 1); return; }
      show(at < 0 ? (dir > 0 ? 0 : hs.length - 1) : next);
    };
    const btn = (sym, title, dir) => h('button', { class: 'df-nav', type: 'button', title, 'aria-label': title, onclick: () => go(dir) }, sym);
    return h('span', { class: 'df-navs' }, count, btn('↑', 'Previous change', -1), btn('↓', 'Next change', 1));
  }
  // the terms that differ between the workspace file and the actual file; pick one to see it side by side
  // `act`: { state, after } lets single terms be exported or reverted; without it the terms are only shown
  function exchangeTerms(f, t, exporting, act) {
    if (t.sameStatements) return [h('p', { class: 'chg-note' }, 'Both say the same; only the layout of the text differs.')];
    const KIND = { changed: 'differs', onlyWorkspace: 'only in the workspace', onlyOntology: 'only in the actual file' };
    const view = h('div', { class: 'hub-term' });
    const buttons = [];
    const show = async (term, btn) => {
      buttons.forEach(b => b.classList.toggle('on', b === btn));
      view.replaceChildren(h('p', { class: 'chg-note' }, 'Loading…'));
      try {
        const one = await api(`/api/exchange/term?file=${encodeURIComponent(f.id)}&target=${encodeURIComponent(t.path)}&iri=${encodeURIComponent(term.iri)}`);
        // left: the side that would be changed, as it is now; right: what it becomes
        const d = exporting ? R.diffGrid(one.display, one.ontology, one.workspace, 'Actual file now', 'After export')
          : R.diffGrid(one.display, one.workspace, one.ontology, 'Workspace now', 'After update');
        view.replaceChildren(h('div', { class: 'hub-term-h' }, h('span', {}, h('code', {}, one.display), ' ', R.diffBadges(d.removed, d.added)), termActs(term, one.display)), d.grid);
      } catch (err) { view.replaceChildren(h('p', { class: 'chg-note' }, err.message)); }
    };
    // One term at a time: write it to the actual file, or take the actual file's version of it into the workspace.
    const sendTerm = (iri, direction) => post('/api/exchange/term', { file: f.id, target: t.path, iri, direction });
    const tiny = (label, armed, title, run) => {
      const b = h('button', { class: 'btn', type: 'button', title }, label);
      let timer = null;
      b.addEventListener('click', async () => {
        if (!allowed()) return;
        if (armed && !b.classList.contains('armed')) { b.classList.add('armed'); b.textContent = armed; timer = setTimeout(() => { b.classList.remove('armed'); b.textContent = label; }, 4000); return; }
        clearTimeout(timer); b.disabled = true;
        try { await run(); }
        catch (err) { toast(err.message, true); b.disabled = false; b.classList.remove('armed'); b.textContent = label; }
      });
      return b;
    };
    const left = k => (k ? ` ${k} term${k === 1 ? ' is' : 's are'} still waiting.` : ' Nothing else is waiting.');
    const skippedNote = r => (r.skipped ? ` ${r.skipped} statement${r.skipped === 1 ? '' : 's'} with a bracketed value could not be carried over.` : '');
    function termActs(term, display) {
      if (!act) return null;
      const revert = tiny(exporting ? 'Revert to actual file' : 'Update this term only', null,
        exporting ? 'Put this term in the workspace back to what the actual file says. It arrives as an unsaved edit: you can look at it, undo it, and it only counts once saved.'
          : 'Bring only this term from the actual file into the workspace, as an unsaved edit.',
        async () => {
          const r = await sendTerm(term.iri, 'revert');
          await act.after(r.changed ? `${display} is back to what the actual file says, as an unsaved edit. Save it to keep it.${skippedNote(r)}` : `${display} could not be changed this way.${skippedNote(r)}`);
        });
      // single terms can only be written while the actual file itself has not moved on
      const send = act.state === 'workspaceChanged' ? tiny('Export this term only', `Write ${display} to the actual file?`,
        'Write only this term to the actual file. The other terms stay waiting.',
        async () => {
          const r = await sendTerm(term.iri, 'export');
          const missing = (r.missing || []).length ? ` It points to ${r.missing.join(', ')}, which the actual file does not describe yet.` : '';
          await act.after(`Wrote ${display} to the actual file.${left(r.left)}${missing}${skippedNote(r)}`);
        }) : null;
      return h('span', { class: 'hub-term-acts' }, send, revert);
    }
    // seen from the side that gets changed: + comes in, − goes away
    const mark = k => (k === 'changed' ? '~' : (k === 'onlyWorkspace') === exporting ? '+' : '−');
    const list = h('div', { class: 'x-terms' }, t.terms.map(term => {
      const b = h('button', { class: 'x-term ' + (mark(term.kind) === '+' ? 'onlyWorkspace' : mark(term.kind) === '−' ? 'onlyOntology' : 'changed'), type: 'button', title: term.iri + ' · ' + KIND[term.kind] },
        h('span', { class: 'x-k' }, mark(term.kind)), term.display);
      b.addEventListener('click', () => show(term, b));
      buttons.push(b);
      return b;
    }), t.more ? h('span', { class: 'ver-when' }, `… and ${t.more} more`) : null);
    if (t.terms.length) show(t.terms[0], buttons[0]);
    const count = t.terms.length + (t.more || 0);
    // one term: it is simply shown. Several: a line of them to pick from, and the arrows walk through them.
    const out = count > 1 ? [h('p', { class: 'chg-note' }, `${count} terms differ (~ changed, + added, − removed).`), list, view] : [view];
    out.more = async dir => {
      if (buttons.length < 2) return false;
      const j = (buttons.findIndex(b => b.classList.contains('on')) + dir + buttons.length) % buttons.length;
      await show(t.terms[j], buttons[j]);
      return true;
    };
    return out;
  }
  // `st`: the file's unsaved changes (or null); `ex`: how it compares with the actual file (or null)
  function fileSection(f, st, ex, after) {
    const sync = f.sync || {};
    const n = f.dirty || 0, lost = st ? (st.conflicts || []).length : 0;
    const elsewhere = fn => () => { changesDlg.close(); fn(); };
    const blocks = [];

    // a small button for one term; `armed`: the text of the second click it needs (null: acts at once)
    const termBtn = (label, armed, title, run) => {
      const b = h('button', { class: 'btn', type: 'button', title }, label);
      let timer = null;
      b.addEventListener('click', async () => {
        if (!allowed()) return;
        if (armed && !b.classList.contains('armed')) { b.classList.add('armed'); b.textContent = armed; timer = setTimeout(() => { b.classList.remove('armed'); b.textContent = label; }, 4000); return; }
        clearTimeout(timer); b.disabled = true;
        try { await run(); }
        catch (err) { toast(err.message, true); b.disabled = false; b.classList.remove('armed'); b.textContent = label; }
      });
      return b;
    };
    const several = st && (st.terms || []).length > 1;
    // 1. not saved yet
    if (n || lost) {
      const save = n ? h('button', { class: 'btn primary', type: 'button' }, lost ? 'Save the rest' : several ? 'Save all' : 'Save') : null;
      if (save) save.addEventListener('click', async () => {
        if (!allowed()) return;
        save.disabled = true;
        try { const r = await post('/api/save', { file: f.id, force: lost > 0 }); await after(`Saved ${r.saved} change${r.saved === 1 ? '' : 's'} to ${f.name}.`); }
        catch (err) { toast(err.message, true); save.disabled = false; }
      });
      const dropLabel = several ? 'Discard all' : 'Discard';
      const drop = h('button', { class: 'btn', type: 'button' }, dropLabel);
      drop.addEventListener('click', async () => {
        if (!allowed()) return;
        if (!drop.classList.contains('armed')) { drop.classList.add('armed'); drop.textContent = 'Discard all ' + n + '?'; setTimeout(() => { drop.classList.remove('armed'); drop.textContent = dropLabel; }, 3500); return; }
        try { await post('/api/discard', { file: f.id }); await after(`Discarded the unsaved changes of ${f.name}.`); }
        catch (err) { toast(err.message, true); }
      });
      const body = [];
      if (st) {
        if (lost) body.push(h('p', { class: 'chg-note' }, `The file changed on disk. ${lost} of the change${lost === 1 ? '' : 's'} could not be put back on top of the new content and will not be saved:`),
          h('div', { class: 'chg-list' }, st.conflicts.map(c => changeRow(c, true))));
        body.push(...openImpact(st.impact || NO_IMPACT, f, after));
        const terms = st.terms || [];
        if (terms.length && R.diffGrid) {
          for (const t of terms) {
            const d = R.diffGrid(t.display, t.saved, t.changed, 'Saved in the workspace', 'With your edits');
            // with several terms waiting, each can be saved or discarded by itself
            const also = (t.with || []).length ? ` Also takes ${t.with.join(', ')}: a rename ties them together.` : '';
            const one = terms.length > 1 && !lost ? h('span', { class: 'hub-term-acts' },
              termBtn('Save this term', null, 'Write only the edits of this term to the workspace copy. The other edits stay unsaved.' + also,
                async () => { const r = await post('/api/save', { file: f.id, term: t.iri }); await after(`Saved ${t.display} to ${f.name}. ${r.dirty} edit${r.dirty === 1 ? ' is' : 's are'} still unsaved.`); }),
              termBtn('Discard', (t.with || []).length ? `Discard, also ${t.with.join(', ')}?` : 'Discard this term?', 'Drop only the edits of this term. The other edits stay.' + also,
                async () => { await post('/api/discard', { file: f.id, term: t.iri }); await after(`Discarded the edits of ${t.display}.`); })) : null;
            body.push(h('div', { class: 'hub-term' }, h('div', { class: 'hub-term-h' }, h('span', {}, h('code', {}, t.display), ' ', R.diffBadges(d.removed, d.added)), one), d.grid));
          }
        } else if (n) body.push(h('p', { class: 'chg-note' }, 'The edits cancel each other out: saving would leave the file as it is.'));
      }
      blocks.push(['unsaved', gitMode() ? `Save writes ${n === 1 ? 'it' : 'them'} to the file.` : `Save writes ${n === 1 ? 'it' : 'them'} to the workspace copy.`, [save, drop], body, {}]);
    }

    // 2. and 3. against the actual file
    const t = ex && ex.targets && ex.targets.length === 1 ? ex.targets[0] : null;
    // with unsaved edits the button says what it leaves out
    const exportBtn = (primary) => h('button', { class: 'btn' + (primary ? ' primary' : ''), type: 'button', title: 'Look at it once more, then write the workspace file to the actual file' + (n ? '. Unsaved edits are not in the workspace file, so they are not exported.' : ''),
      onclick: elsewhere(() => R.openExchange(f, 'export')) }, n ? `Export without the unsaved edit${n === 1 ? '' : 's'}…` : 'Export…');
    const updateBtn = (primary) => h('button', { class: 'btn' + (primary ? ' primary' : ''), type: 'button', title: 'Look at it once more, then bring the actual file into the workspace', onclick: elsewhere(() => R.openExchange(f, 'update')) }, 'Update…');
    const unsavedNote = n ? h('p', { class: 'chg-note hub-warn' }, `Your ${n} unsaved edit${n === 1 ? ' is' : 's are'} not part of this. Save ${n === 1 ? 'it' : 'them'} first to include ${n === 1 ? 'it' : 'them'}.`) : null;
    if (t && !t.identical && R.diffGrid) {
      const xt = exchangeTerms(f, t, sync.state !== 'ontologyChanged', { state: sync.state, after });
      if (sync.state === 'workspaceChanged') {
        blocks.push(['export', `Export writes version ${ex.version} to the actual file.`, [exportBtn(!n)], [...xt], { more: xt.more }]);
      } else if (sync.state === 'ontologyChanged') {
        blocks.push(['update', 'Update brings the changes of the actual file into the workspace copy.', [updateBtn(!n)], [unsavedNote, ...xt], { more: xt.more }]);
      } else {
        const known = sync.state === 'bothChanged';
        blocks.push(['both', (known ? 'Both changed since they last agreed.' : 'It is not known which side changed.')
          + ' Export overwrites the actual file; Update replaces the workspace copy (it stays in History).', [updateBtn(false), exportBtn(false)], [unsavedNote, ...xt], { more: xt.more }]);
      }
    }
    // saving comes before exporting: when both are waiting, the blocks are numbered
    const ordered = blocks.length > 1 && blocks[0][0] === 'unsaved' && blocks[1][0] !== 'update';
    const built = blocks.map((b, i) => hubBlock(b[0], b[1], b[2], b[3], { ...b[4], step: ordered ? i + 1 : 0 }));
    const waitsOnFile = blocks.some(b => b[0] !== 'unsaved');
    const head = h('div', { class: 'hub-head' },
      h('div', { class: 'hub-name' }, h('strong', {}, f.name)),
      h('div', { class: 'hub-acts' },
        // the two already match: exporting is still possible, for writing the file somewhere else
        !waitsOnFile && sync.state !== 'none' && sync.state && R.openExchange ? h('button', { class: 'more', type: 'button', title: 'The workspace copy and the actual file match. Use this to write the file to another place.', onclick: elsewhere(() => R.openExchange(f, 'export')) }, 'Export to another file…') : null,
        f.versions && R.openVersions ? h('button', { class: 'more', type: 'button', title: 'Earlier versions of this file, and switching to one', onclick: elsewhere(() => R.openVersions(f)) }, 'History') : null));
    const choose = R.openExchange ? h('button', { class: 'btn', type: 'button', title: 'Say which file on your computer this working copy belongs to. Export then writes to it.', onclick: elsewhere(() => R.openExchange(f, 'export')) }, 'Choose where to export…') : null;
    // the name and the line stay in view while the blocks of this file scroll past
    // how much is waiting at each step: terms with unsaved edits, and terms that differ from the actual file
    const counts = { unsaved: st ? (st.terms || []).length : 0, differ: t && !t.identical ? t.terms.length + (t.more || 0) : 0 };
    if (gitMode()) return h('section', { class: 'hub-file' }, h('div', { class: 'hub-top' }, h('div', { class: 'hub-head' }, h('div', { class: 'hub-name' }, h('strong', {}, f.name)))),
      built.length ? h('div', { class: 'hub-blocks' }, built) : null);
    return h('section', { class: 'hub-file' }, h('div', { class: 'hub-top' }, head, hubTrack(f, n, choose, counts)),
      built.length ? h('div', { class: 'hub-blocks' }, built) : null);
  }
  // The three places a change passes through, and how they stand to each other right now. The same line reads
  // "all fine" (two ticks) and "something is waiting" (a coloured dot where it is held up, matching its block below).
  function hubTrack(f, n, choose, counts = {}) {
    const sync = f.sync || {};
    const terms = k => `${k} term${k === 1 ? '' : 's'}`;
    const k = counts.differ || 0;
    const place = (title, sub, cls) => h('div', { class: 'hub-place' + (cls ? ' ' + cls : '') }, h('span', { class: 't' }, title), h('span', { class: 's' }, sub));
    const link = (cls, sym, text, title) => h('div', { class: 'hub-link ' + cls, title: title || null },
      h('span', { class: 'bar' }, h('span', { class: 'ln' }), h('span', { class: 'dot' }, sym), h('span', { class: 'ln' })), h('span', { class: 'cap' }, text));
    const first = n ? link('wait unsaved', '●', counts.unsaved ? `${terms(counts.unsaved)} not saved` : 'not saved', 'Edits that are not in the workspace file yet. Save writes them there.')
      : link('ok', '✓', 'saved', 'Nothing is waiting to be saved.');
    const SECOND = {
      same: ['ok', '✓', 'match', 'The workspace copy and the actual file say the same.'],
      workspaceChanged: ['wait export', '●', k ? `${terms(k)} not exported` : 'not exported', 'Saved in the workspace, not in the actual file yet. Export writes it there.'],
      ontologyChanged: ['wait update', '●', k ? `${terms(k)} changed in the actual file` : 'actual file changed', 'The actual file has changed since the workspace copy was taken. Update brings the change in.'],
      bothChanged: ['wait both', '●', k ? `${terms(k)} differ, both changed` : 'both changed', 'Both sides changed since they last agreed.'],
      differs: ['wait both', '●', k ? `${terms(k)} differ` : 'differ', 'The two differ, and it is not known which side changed.'],
    };
    const second = SECOND[sync.state] ? link(...SECOND[sync.state]) : link('off', '', 'not connected', 'This working copy has no actual file yet.');
    const where = f.origin || sync.target;
    return h('div', { class: 'hub-track' },
      place('Your edits', n ? `${n} edit${n === 1 ? '' : 's'}` : 'none'),
      first,
      place('Workspace copy', 'version ' + f.version),
      second,
      SECOND[sync.state] && where ? place('Actual file', h('span', { class: 'path', title: where }, '‎' + where))
        : place('Actual file', choose || 'no file chosen', 'none'));
  }
  async function openHub(focusId) {
    hubFocus = focusId || hubFocus || (target() ? target().id : null);
    if (!changesDlg.open) {
      chgBody.replaceChildren(h('h2', {}, 'Changes'), h('p', { class: 'chg-note' }, 'Loading…'));
      changesDlg.showModal();
    }
    await R.refreshFiles();
    const git = gitMode();
    const files = R.files().filter(f => f.source === 'workspace' && !f.error && (!git || f.dirty))      // in a repository: only files with edits
      .sort((a, b) => (b.id === hubFocus) - (a.id === hubFocus) || (b.dirty > 0) - (a.dirty > 0) || a.name.localeCompare(b.name));
    const states = await Promise.all(files.map(f => (f.dirty ? api('/api/changes?file=' + encodeURIComponent(f.id)).catch(() => null) : null)));
    // how each file stands against its actual file: only asked for where the two differ
    const differs = f => f.sync && ['workspaceChanged', 'ontologyChanged', 'bothChanged', 'differs'].includes(f.sync.state);
    const exchanges = await Promise.all(files.map(f => (differs(f) ? api('/api/exchange?file=' + encodeURIComponent(f.id)).catch(() => null) : null)));
    const after = async msg => {
      if (msg) toast(msg);
      await R.refreshFiles();
      if (R.state()) await R.reloadView({});
      await refreshDraft();
      if (R.gitRefresh && gitMode()) await R.gitRefresh();
      if (changesDlg.open) openHub(hubFocus);
    };
    const dirtyNow = files.filter(f => f.dirty);
    let saveAll = null;
    if (dirtyNow.length > 1) {
      const b = h('button', { class: 'btn primary', type: 'button' }, `Save all ${dirtyNow.length} files`);
      b.addEventListener('click', async () => {
        if (!allowed()) return;
        b.disabled = true;
        const failed = [];
        for (const f of dirtyNow) {
          try { await post('/api/save', { file: f.id, force: false }); } catch (err) { failed.push(`${f.name}: ${err.message}`); }
        }
        await after(failed.length ? null : `Saved the changes of ${dirtyNow.length} files.`);
        if (failed.length) toast('Not saved: ' + failed.join(' · '), true);
      });
      saveAll = h('div', { class: 'hub-all' }, b);
    }
    // one line on top that says what is waiting, in the order it is dealt with
    const count = (n, one, many) => (n ? `${n} file${n === 1 ? ' ' + one : 's ' + many}` : null);
    const stateIs = (...st) => files.filter(f => f.sync && st.includes(f.sync.state)).length;
    const connected = files.filter(f => f.sync && f.sync.state && f.sync.state !== 'none');
    const waiting = [count(dirtyNow.length, 'has unsaved edits', 'have unsaved edits'),
      count(stateIs('ontologyChanged'), 'has a changed actual file', 'have a changed actual file'),
      count(stateIs('workspaceChanged'), 'is not exported', 'are not exported'),
      count(stateIs('bothChanged', 'differs'), 'differs from its actual file', 'differ from their actual files')].filter(Boolean);
    if (git) {
      const edits = files.reduce((sum, f) => sum + (f.dirty || 0), 0), blocked = states.some(s => s && (s.conflicts || []).length);
      chgBody.replaceChildren(...[
        h('h2', {}, 'Review and save'),
        files.length ? h('p', { class: 'hub-sum' }, `${edits} edit${edits === 1 ? '' : 's'} in ${files.length} file${files.length === 1 ? '' : 's'}. Check them, then save. Commit in Git afterwards.`)
          : h('p', { class: 'hub-sum fine' }, 'Everything is saved.'),
        files.length ? h('div', { class: 'hub-list' }, files.map((f, i) => fileSection(f, states[i], exchanges[i], after))) : null,
        h('div', { class: 'foot' }, R.gitOpen ? h('span', { class: 'left' }, h('button', { class: 'btn', type: 'button', onclick: () => { changesDlg.close(); R.gitOpen(); } }, 'Open Git')) : null,
          h('button', { class: 'btn', type: 'button', onclick: () => changesDlg.close() }, files.length ? 'Not now' : 'Close'),
          // one Save for everything shown above; where an edit could not be kept, the file's own button says what happens
          edits && !blocked ? h('button', { class: 'btn primary', type: 'button', onclick: e2 => { e2.currentTarget.disabled = true; saveEverything(); } }, `Save ${edits} edit${edits === 1 ? '' : 's'}`) : null)
      ].filter(Boolean));
      return;
    }
    chgBody.replaceChildren(...[
      h('h2', {}, 'Changes'),
      h('p', { class: 'hub-sum' + (waiting.length ? '' : ' fine') }, waiting.length ? waiting.join(' · ') : (files.length ? 'Everything is saved' + (connected.length ? ' and matches the actual files.' : '.') : '')),
      waiting.length ? null : h('p', { class: 'chg-note' }, 'A change goes from your edits into the workspace copy when you save, and from there into the actual file when you export.'),
      saveAll,
      files.length ? h('div', { class: 'hub-list' }, files.map((f, i) => fileSection(f, states[i], exchanges[i], after))) : h('p', { class: 'chg-note' }, 'No files in the workspace yet.'),
      h('div', { class: 'foot' }, h('button', { class: 'btn', type: 'button', onclick: () => changesDlg.close() }, 'Close'))
    ].filter(Boolean));
  }
  dirtyBtn.addEventListener('click', () => openHub(target() ? target().id : null));
  async function saveEverything() {
    if (!allowed()) return;
    await R.refreshFiles();
    const dirty = R.files().filter(f => f.source === 'workspace' && !f.error && f.dirty);
    if (!dirty.length) return;
    const failed = [];
    for (const f of dirty) {
      try { await post('/api/save', { file: f.id, force: false }); } catch (err) { failed.push(`${f.name}: ${err.message}`); }
    }
    await R.refreshFiles();
    if (R.state()) await R.reloadView({});
    await refreshDraft();
    const st = R.gitRefresh ? await R.gitRefresh() : null;
    const n = st && st.changed ? st.changed.length : 0;
    if (failed.length) { toast('Not saved: ' + failed.join(' · '), true); openHub(); }
    else { if (changesDlg.open) changesDlg.close(); toast('Saved.' + (n ? ` ${n} file${n === 1 ? '' : 's'} to commit in Git.` : '')); }
  }
  R.renderEditBar = renderBar;
  R.openChangesFor = f => openHub(f.id);

  // ---------- keyboard ----------
  document.addEventListener('keydown', e => {
    if (bar.hidden || !(e.ctrlKey || e.metaKey) || litDlg.open || relDlg.open) return;
    const k = e.key.toLowerCase();
    if (k === 's') { e.preventDefault(); openHub(); return; }                 // saving is done with the edits in view
    if (/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) return;
    if (k === 'z' && !e.shiftKey && !undoBtn.disabled) { e.preventDefault(); undoBtn.click(); }
    else if ((k === 'z' && e.shiftKey) || k === 'y') { if (!redoBtn.disabled) { e.preventDefault(); redoBtn.click(); } }
  });

  // ---------- keep in step with the files on disk ----------
  R.hooks.view.push(() => { renderBar(); refreshDraft(); });
  R.hooks.close.push(() => { setDraft({}); bar.hidden = true; });
  window.addEventListener('focus', async () => {
    const S = R.state();
    if (!S || busy || !S.files.some(f => f.source === 'workspace')) return;
    try {
      await R.refreshFiles();
      const now = new Map(R.files().map(f => [f.id, f]));
      if (S.files.some(f => now.has(f.id) && now.get(f.id).rev && now.get(f.id).rev !== f.rev)) {
        await R.reloadView({ reselect: currentKey() });
        toast('A file changed on disk, so the view was reloaded.');
      }
    } catch (_) { /* offline or server restarting */ }
  });

  renderBar();
  if (R.state()) refreshDraft();
}
if (window.OntoDesk && window.OntoDesk.ready) start(); else document.addEventListener('ontodesk-ready', start, { once: true });
})();
