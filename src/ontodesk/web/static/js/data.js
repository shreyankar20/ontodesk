/* Data add-on for OntoDesk.
   Instance data is kept in a graph engine, not in the .ttl files. This file holds the three things the user sets
   up for that (the engine, the data sources, the mappings from a table to a class), the Data section of a class
   in the Inspector, and the lists of instances read back from the engine. */
(function () {
'use strict';

function start() {
  const R = window.OntoDesk;
  const allowed = () => !R.guardEdit || R.guardEdit();          // the Read-only switch
  const send = (path, method, body) => api(path, { method, headers: { 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined });
  const plural = (n, word) => `${Number(n).toLocaleString()} ${word}${n === 1 ? '' : 's'}`;
  const ago = iso => {
    const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
    return s < 90 ? 'just now' : s < 5400 ? Math.round(s / 60) + ' minutes ago' : s < 129600 ? Math.round(s / 3600) + ' hours ago' : Math.round(s / 86400) + ' days ago';
  };
  // a button whose second click does it: for things that cannot be taken back
  function armed(label, question, run, cls) {
    const b = h('button', { class: 'btn' + (cls ? ' ' + cls : ''), type: 'button' }, label);
    let timer = null;
    b.addEventListener('click', async () => {
      if (!allowed()) return;
      if (!b.classList.contains('armed')) { b.classList.add('armed'); b.textContent = question; timer = setTimeout(() => { b.classList.remove('armed'); b.textContent = label; }, 4000); return; }
      clearTimeout(timer); b.disabled = true;
      try { await run(); } catch (err) { toast(err.message, true); b.disabled = false; b.classList.remove('armed'); b.textContent = label; }
    });
    return b;
  }
  const field = (label, control, hint) => h('label', {}, label, control, hint ? h('span', { class: 'dt-hint' }, hint) : null);
  const text = (value, attrs = {}) => h('input', { type: 'text', autocomplete: 'off', spellcheck: 'false', value: value == null ? '' : String(value), ...attrs });
  const select = (options, value) => { const s = h('select', {}, options.map(([v, l]) => h('option', { value: v }, l))); s.value = value == null ? '' : value; return s; };

  // ---------- what the engine holds, per class (shown in the Inspector) ----------
  let summary = { available: false, counts: {}, mapped: {} };
  async function refreshSummary() {
    try { summary = await api('/api/data/summary'); } catch (_) { summary = { available: false, counts: {}, mapped: {} }; }
    if (S && S.selected && S.selected.type === 'node' && (S.nodes.get(S.selected.key) || {}).kind === 'class') selectNode(S.selected.key, { keepTab: true, fromSource: true });
  }

  // ---------- the Data dialog: mappings, sources, graph engine ----------
  const body = h('div', { class: 'body' });
  const dlg = h('dialog', { class: 'ontodesk wide data-dlg' }, body);
  document.body.append(dlg);
  let tab = 'mappings';
  const TABS = [['mappings', 'Mappings'], ['sources', 'Data sources'], ['engine', 'Graph engine']];
  function frame(content) {
    body.replaceChildren(
      h('h2', {}, 'Data'),
      h('p', { class: 'chg-note' }, 'Instance data, such as master data, lives in a graph engine and not in the .ttl files, so the files stay small. A mapping says which table fills which class.'),
      h('div', { class: 'dt-tabs', role: 'tablist' }, TABS.map(([k, label]) => h('button', { type: 'button', role: 'tab', class: k === tab ? 'on' : null, onclick: () => open(k) }, label))),
      ...[].concat(content),
      h('div', { class: 'foot' }, h('button', { class: 'btn', type: 'button', onclick: () => dlg.close() }, 'Close')));
  }
  async function open(which) {
    tab = which || tab;
    frame(h('p', { class: 'chg-note' }, 'Loading…'));
    if (!dlg.open) dlg.showModal();
    try { await ({ mappings: showMappings, sources: showSources, engine: showEngine })[tab](); }
    catch (err) { frame(h('p', { class: 'err' }, err.message)); }
  }

  // --- mappings ---
  function loadLine(last) {
    if (!last) return h('span', { class: 'dt-muted' }, 'not loaded yet');
    if (!last.ok) return h('span', { class: 'dt-bad', title: last.error }, 'last load failed: ' + last.error);
    const left = [last.noKey ? plural(last.noKey, 'row') + ' without a key left out' : null, last.duplicates ? plural(last.duplicates, 'repeated key') : null,
      (last.missingColumns || []).length ? 'columns gone from the source: ' + last.missingColumns.join(', ') : null].filter(Boolean);
    return h('span', { title: fmtDate(last.when) }, `${plural(last.written, 'instance')} from ${plural(last.rows, 'row')} · ${ago(last.when)}`,
      left.length ? h('span', { class: 'dt-warn' }, ' · ' + left.join(' · ')) : null);
  }
  async function showMappings() {
    const { mappings } = await api('/api/data/mappings');
    const one = async (m, btn) => {
      btn.disabled = true; btn.textContent = 'Loading…';
      try { const r = await send(`/api/data/mappings/${m.id}/load`, 'POST'); toast(`Loaded ${plural(r.lastLoad.written, 'instance')} of ${displayName(m.class)}.`); }
      catch (err) { toast(err.message, true); }
      await refreshSummary(); open('mappings');
    };
    const all = h('button', { class: 'btn', type: 'button' }, 'Refresh all');
    all.addEventListener('click', async () => {
      if (!allowed()) return;
      all.disabled = true; all.textContent = 'Loading…';
      try {
        const r = await send('/api/data/refresh', 'POST');
        toast(r.failed.length ? `${r.failed.length} of ${r.failed.length + r.loaded.length} could not be loaded: ${r.failed.map(f => f.name).join(', ')}.` : `Loaded all ${r.loaded.length} mappings again.`, r.failed.length > 0);
      } catch (err) { toast(err.message, true); }
      await refreshSummary(); open('mappings');
    });
    frame([
      h('div', { class: 'dt-bar' }, h('span', { class: 'dt-muted' }, mappings.length ? plural(mappings.length, 'mapping') : ''),
        h('span', { class: 'dt-acts' }, mappings.length > 1 ? all : null, h('button', { class: 'btn primary', type: 'button', onclick: () => editMapping(null) }, '+ New mapping'))),
      mappings.length ? h('div', { class: 'dt-list' }, mappings.map(m => {
        const refresh = h('button', { class: 'btn', type: 'button', title: 'Read the source again and replace what the engine holds for this mapping' }, 'Refresh');
        refresh.addEventListener('click', () => { if (allowed()) one(m, refresh); });
        return h('div', { class: 'dt-row' },
          h('div', { class: 'dt-main' },
            h('div', { class: 'dt-name' }, h('strong', {}, m.name)),
            h('div', { class: 'dt-sub' }, h('code', {}, m.table || 'a query'), ' in ', m.sourceName, '  →  ', h('code', {}, displayName(m.class))),
            h('div', { class: 'dt-sub' }, loadLine(m.lastLoad))),
          h('div', { class: 'dt-acts' }, refresh, h('button', { class: 'btn', type: 'button', onclick: () => editMapping(m) }, 'Edit'),
            armed('Delete', 'Delete with its data?', async () => { await send('/api/data/mappings/' + m.id, 'DELETE'); toast(`Deleted the mapping ${m.name} and the instances it loaded.`); await refreshSummary(); open('mappings'); })));
      })) : h('p', { class: 'dt-empty' }, 'No mappings yet. Add a data source first, then map one of its tables to a class.')]);
  }

  // --- data sources ---
  const SOURCE_TYPES = [['file', 'CSV or Excel file'], ['postgres', 'PostgreSQL'], ['snowflake', 'Snowflake']];
  const typeName = t => (SOURCE_TYPES.find(x => x[0] === t) || [0, t])[1];
  const sourceLine = s => (s.type === 'file' ? s.file : s.type === 'postgres' ? `${s.user || ''}@${s.host || 'localhost'}:${s.port || 5432}/${s.database || ''}`
    : [s.account, s.database, s.schema].filter(Boolean).join(' · '));
  async function showSources() {
    const { sources } = await api('/api/data/sources');
    frame([
      h('div', { class: 'dt-bar' }, h('span', { class: 'dt-muted' }, 'Sources are only read, never written to. Passwords and keys stay in the app’s private folder on this computer.'),
        h('span', { class: 'dt-acts' }, h('button', { class: 'btn primary', type: 'button', onclick: () => editSource(null) }, '+ Add source'))),
      sources.length ? h('div', { class: 'dt-list' }, sources.map(s => {
        const test = h('button', { class: 'btn', type: 'button' }, 'Test');
        test.addEventListener('click', async () => {
          test.disabled = true; test.textContent = 'Testing…';
          try { toast(s.name + ': ' + (await send('/api/data/sources/test', 'POST', { id: s.id, settings: {} })).detail); } catch (err) { toast(s.name + ': ' + err.message, true); }
          test.disabled = false; test.textContent = 'Test';
        });
        return h('div', { class: 'dt-row' },
          h('div', { class: 'dt-main' }, h('div', { class: 'dt-name' }, h('strong', {}, s.name), h('span', { class: 'ftag' }, typeName(s.type))), h('div', { class: 'dt-sub' }, sourceLine(s))),
          h('div', { class: 'dt-acts' }, test, s.type === 'file' ? null : h('button', { class: 'btn', type: 'button', onclick: () => editSource(s) }, 'Edit'),
            armed('Delete', 'Delete this source?', async () => { await send('/api/data/sources/' + s.id, 'DELETE'); open('sources'); })));
      })) : h('p', { class: 'dt-empty' }, 'No data sources yet. A source is a file or a database the instance data is read from.')]);
  }
  function editSource(src) {
    if (!allowed()) return;
    const type = select(SOURCE_TYPES, src ? src.type : 'file');
    type.disabled = !!src;
    const name = text(src ? src.name : '', { placeholder: 'A name you will recognise' });
    const err = h('div', { class: 'err', role: 'alert' });
    const fields = h('div', { class: 'dt-form' });
    const secret = (key, placeholder) => h('input', { type: 'password', autocomplete: 'new-password', placeholder: src && src['has_' + key] ? 'unchanged' : placeholder || '' });
    let get = () => ({});
    const paint = () => {
      const v = k => (src ? src[k] : '');
      if (type.value === 'file') {
        const file = h('input', { type: 'file', accept: '.csv,.tsv,.txt,.xlsx,.xlsm' });
        fields.replaceChildren(field('File', file, 'A copy is kept in the app’s private folder. In an Excel file every sheet is a table; the first row holds the column names.'));
        get = () => ({ file: file.files[0] });
      } else if (type.value === 'postgres') {
        const f = { host: text(v('host') || 'localhost'), port: text(v('port') || 5432), database: text(v('database')), user: text(v('user')), password: secret('password') };
        fields.replaceChildren(h('div', { class: 'row' }, field('Host', f.host), field('Port', f.port)), field('Database', f.database),
          h('div', { class: 'row' }, field('User', f.user), field('Password', f.password)));
        get = () => Object.fromEntries(Object.entries(f).map(([k, el]) => [k, el.value]));
      } else {
        const f = { account: text(v('account'), { placeholder: 'e.g. myorg-myaccount' }), user: text(v('user')), role: text(v('role')), warehouse: text(v('warehouse')),
          database: text(v('database')), schema: text(v('schema')), password: secret('password'),
          private_key: h('textarea', { spellcheck: 'false', placeholder: src && src.has_private_key ? 'unchanged' : '-----BEGIN ENCRYPTED PRIVATE KEY-----' }), passphrase: secret('passphrase') };
        fields.replaceChildren(h('div', { class: 'row' }, field('Account', f.account), field('User', f.user)),
          h('div', { class: 'row' }, field('Role', f.role), field('Warehouse', f.warehouse)), h('div', { class: 'row' }, field('Database', f.database), field('Schema', f.schema)),
          field('Password', f.password, 'Leave empty when you sign in with a key.'),
          field('Private key', f.private_key, 'For key-pair sign-in: the text of the private key file.'), field('Passphrase of the key', f.passphrase));
        get = () => Object.fromEntries(Object.entries(f).map(([k, el]) => [k, el.value]));
      }
    };
    const test = h('button', { class: 'btn', type: 'button' }, 'Test connection');
    type.addEventListener('change', () => { paint(); test.hidden = type.value === 'file'; }); paint();
    const settings = () => ({ type: type.value, name: name.value, ...get() });
    test.addEventListener('click', async () => {
      err.textContent = ''; test.disabled = true;
      try { const r = await send('/api/data/sources/test', 'POST', { id: src ? src.id : null, settings: settings() }); err.className = 'dt-ok'; err.textContent = r.detail; }
      catch (e) { err.className = 'err'; err.textContent = e.message; }
      test.disabled = false;
    });
    const save = h('button', { class: 'btn primary', type: 'button' }, src ? 'Save' : 'Add');
    save.addEventListener('click', async () => {
      err.className = 'err'; err.textContent = ''; save.disabled = true;
      try {
        const s = settings();
        if (s.type === 'file') {
          if (!s.file) throw new Error('Choose a file.');
          const fd = new FormData(); fd.append('file', s.file, s.file.name); fd.append('name', s.name);
          await api('/api/data/sources/file', { method: 'POST', body: fd });
        } else await send(src ? '/api/data/sources/' + src.id : '/api/data/sources', src ? 'PUT' : 'POST', { settings: s });
        open('sources');
      } catch (e) { err.textContent = e.message; save.disabled = false; }
    });
    frame([h('h3', { class: 'dt-h' }, src ? 'Edit ' + src.name : 'Add a data source'),
      h('div', { class: 'row' }, field('Kind of source', type), field('Name', name)), fields, err,
      h('div', { class: 'dt-bar' }, h('button', { class: 'btn', type: 'button', onclick: () => open('sources') }, 'Back'),
        h('span', { class: 'dt-acts' }, test, save))]);
    test.hidden = type.value === 'file';
  }

  // --- graph engine ---
  async function showEngine() {
    const { settings: s, kinds } = await api('/api/data/engine');
    const kind = select(kinds, s.kind || 'builtin');
    const f = { url: text(s.url, { placeholder: 'http://localhost:3030' }), dataset: text(s.dataset || 'ontodesk'), user: text(s.user || 'admin'),
      password: h('input', { type: 'password', autocomplete: 'new-password', placeholder: s.has_password ? 'unchanged' : '' }) };
    const server = h('div', { class: 'dt-form' }, h('div', { class: 'row' }, field('Address', f.url), field('Dataset', f.dataset)), h('div', { class: 'row' }, field('User', f.user), field('Password', f.password)));
    const note = h('p', { class: 'chg-note' });
    const paint = () => {
      server.hidden = kind.value !== 'fuseki';
      note.textContent = kind.value === 'fuseki' ? 'A Fuseki server, for example the one started by the compose file. The dataset is created if the server allows it.'
        : 'A store inside the app, kept in its private folder. Nothing to install or start.';
    };
    kind.addEventListener('change', paint); paint();
    const settings = () => ({ kind: kind.value, url: f.url.value.trim(), dataset: f.dataset.value.trim(), user: f.user.value.trim(), password: f.password.value });
    const out = h('div', { class: 'err', role: 'status' });
    const test = h('button', { class: 'btn', type: 'button' }, 'Test connection');
    test.addEventListener('click', async () => {
      out.textContent = ''; test.disabled = true;
      try { out.className = 'dt-ok'; out.textContent = (await send('/api/data/engine/test', 'POST', { settings: settings() })).detail; }
      catch (e) { out.className = 'err'; out.textContent = e.message; }
      test.disabled = false;
    });
    const save = h('button', { class: 'btn primary', type: 'button' }, 'Save');
    save.addEventListener('click', async () => {
      if (!allowed()) return;
      try { await send('/api/data/engine', 'PUT', { settings: settings() }); toast('Saved. Load the mappings again to fill this engine.'); await refreshSummary(); open('engine'); }
      catch (e) { out.className = 'err'; out.textContent = e.message; }
    });
    const sync = h('button', { class: 'btn', type: 'button', title: 'Copy the ontology files of this workspace into the engine, so queries there see model and data together. Also done on every load.' }, 'Copy the model now');
    sync.addEventListener('click', async () => {
      sync.disabled = true;
      try { const r = await send('/api/data/model/sync', 'POST'); out.className = 'dt-ok'; out.textContent = `Copied ${plural(r.files, 'ontology file')} into the engine.`; }
      catch (e) { out.className = 'err'; out.textContent = e.message; }
      sync.disabled = false;
    });
    frame([field('Where the instance data is kept', kind), note, server, out, h('div', { class: 'dt-bar' }, sync, h('span', { class: 'dt-acts' }, test, save))]);
  }

  // ---------- one mapping: a table to a class ----------
  const norm = s => String(s || '').toLowerCase().replace(/[^a-z0-9]/g, '');
  const templateFor = iri => { const cut = Math.max(iri.lastIndexOf('#'), iri.lastIndexOf('/')); return iri.slice(0, cut).replace(/[#/]+$/, '') + '/' + iri.slice(cut + 1) + '/{key}'; };
  const nodesOf = kind => (S ? [...S.nodes.values()].filter(n => n.kind === kind && !n.id.startsWith('_:')) : []);
  const byDisplay = kind => new Map(nodesOf(kind).map(n => [n.display, n.id]));
  const names = kind => [...byDisplay(kind).keys()].sort((a, b) => a.startsWith('<') - b.startsWith('<') || a.localeCompare(b));
  async function editMapping(m, forClass) {
    if (!allowed()) return;
    if (!S) { toast('Open the ontology file first: a mapping refers to its classes and properties.', true); return; }
    let sources, existing;
    try { [{ sources }, { mappings: existing }] = await Promise.all([api('/api/data/sources'), api('/api/data/mappings')]); }
    catch (err) { toast(err.message, true); return; }
    if (!sources.length) { toast('Add a data source first.'); open('sources'); return; }
    const classes = byDisplay('class'), props = byDisplay('property');
    const shown = iri => (S.nodes.get(iri) || {}).display || (iri ? '<' + iri + '>' : '');
    const toIri = (map, value) => map.get(value.trim()) || (/^<.+>$/.test(value.trim()) ? value.trim().slice(1, -1) : null);
    const cls = text(m ? shown(m.class) : forClass ? shown(forClass) : '', { placeholder: 'Type to pick a class' });
    const src = select(sources.map(s => [s.id, `${s.name} (${typeName(s.type)})`]), m ? m.source : sources[0].id);
    const table = select([['', 'Loading…']], '');
    const query = h('textarea', { spellcheck: 'false', placeholder: 'SELECT … (one read statement)' }, m && m.query ? m.query : '');
    const useQuery = h('input', { type: 'checkbox' }); useQuery.checked = !!(m && m.query);
    const key = select([['', '']], ''), label = select([['', '(none)']], '');
    const template = text(m ? m.template : '', { placeholder: 'https://example.org/Thing/{key}' });
    const grid = h('div', { class: 'dt-cols' });
    const out = h('div', { class: 'dt-preview' });
    const err = h('div', { class: 'err', role: 'alert' });
    let columns = [], rows = [], colState = new Map((m ? m.columns : []).map(c => [c.column, c]));
    const sourceOf = () => sources.find(s => s.id === src.value);
    // where the instances of a class live: what an existing mapping of that class says, else the usual place
    const targetTemplate = classIri => (existing.find(x => x.class === classIri && (!m || x.id !== m.id)) || {}).template || templateFor(classIri);
    // a column name that matches a property's name or label is offered as that property
    function suggest(col) {
      const n = norm(col);
      const hit = nodesOf('property').find(p => norm(p.local) === n || norm(p.label) === n) || nodesOf('property').find(p => n.length > 3 && (norm(p.local).endsWith(n) || n.endsWith(norm(p.local))) && norm(p.local).length > 3);
      if (!hit) return null;
      const link = (hit.types || []).some(t => t.endsWith('#ObjectProperty'));
      const range = link ? (S.edges.find(e => e.from === hit.id && e.pred === RANGE) || {}).to : null;
      return { column: col, property: hit.id, kind: link ? 'link' : 'value', template: range ? targetTemplate(range) : '', suggested: true };
    }
    function paintColumns() {
      const sample = c => { const i = columns.indexOf(c); const v = (rows.find(r => r[i] != null && r[i] !== '') || [])[i]; return v == null ? '' : String(v); };
      grid.replaceChildren(h('div', { class: 'dt-colhead' }, h('span', {}, 'Column'), h('span', {}, 'Example'), h('span', {}, 'Becomes'), h('span', {}, 'As')),
        ...columns.map(c => {
          const st = colState.get(c) || {};
          const prop = text(st.property ? shown(st.property) : '', { placeholder: c === key.value ? 'the key (already used for the address)' : c === label.value ? 'the name (already used); a property is optional' : 'not loaded' });
          const kind = select([['value', 'a value'], ['link', 'a link to another term']], st.kind || 'value');
          const tpl = text(st.template || '', { placeholder: 'https://example.org/Other/{key}', title: 'Where the linked terms live. {key} is replaced by the value of this column.' });
          const write = () => {
            const iri = toIri(props, prop.value);
            if (!prop.value.trim()) colState.delete(c);
            else colState.set(c, { column: c, property: iri || '', kind: kind.value, template: tpl.value.trim(), raw: prop.value });
            tpl.hidden = kind.value !== 'link' || !prop.value.trim();
          };
          prop.addEventListener('input', () => {                       // picking an object property switches to "link" and fills where its targets live
            const iri = toIri(props, prop.value), node = iri && S.nodes.get(iri);
            if (node && (node.types || []).some(t => t.endsWith('#ObjectProperty'))) {
              kind.value = 'link';
              const range = (S.edges.find(e => e.from === iri && e.pred === RANGE) || {}).to;
              if (range && !tpl.value) tpl.value = targetTemplate(range);
            }
            write();
          });
          [kind, tpl].forEach(el => el.addEventListener('input', write));
          tpl.hidden = kind.value !== 'link' || !st.property;
          return h('div', { class: 'dt-col' + (st.suggested ? ' sug' : '') }, h('code', { title: c }, c), h('span', { class: 'dt-ex', title: sample(c) }, sample(c)),
            R.combo ? R.combo(prop, () => names('property')) : prop, h('span', { class: 'dt-as' }, kind, tpl));
        }));
    }
    async function loadColumns(first) {
      err.textContent = ''; out.replaceChildren();
      const s = sourceOf();
      const q = useQuery.checked && s.type !== 'file' ? query.value.trim() : '';
      if (!q && !table.value) return;
      try {
        const r = await api(`/api/data/sources/${s.id}/preview?` + (q ? 'query=' + encodeURIComponent(q) : 'table=' + encodeURIComponent(table.value)));
        columns = r.columns; rows = r.rows;
      } catch (e) { err.textContent = e.message; columns = []; rows = []; }
      const opts = columns.map(c => [c, c]);
      const keep = (sel, extra, want) => { sel.replaceChildren(...[...extra, ...opts].map(([v, l]) => h('option', { value: v }, l))); sel.value = columns.includes(want) ? want : extra.length ? '' : (columns[0] || ''); };
      // a choice made for this table is kept; a different table starts from what its column names suggest
      const had = c => (columns.includes(c) ? c : '');
      keep(key, [], first && m ? m.key : had(key.value) || columns.find(c => /(^|_)(id|key|code|number|no|nr|sku)$/i.test(c)));
      keep(label, [['', '(none)']], first && m ? m.label : had(label.value) || columns.find(c => /name|title|label|description|text/i.test(c)));
      if (!(first && m)) for (const c of columns) if (!colState.has(c) && c !== key.value && c !== label.value) { const sug = suggest(c); if (sug) colState.set(c, sug); }
      paintColumns();
    }
    async function loadTables(first) {
      const s = sourceOf();
      queryRow.hidden = s.type === 'file';
      table.replaceChildren(h('option', { value: '' }, 'Loading…'));
      try {
        const { tables } = await api(`/api/data/sources/${s.id}/tables`);
        table.replaceChildren(...tables.map(t => h('option', { value: t.name }, t.name + (t.rows != null ? `  (${Number(t.rows).toLocaleString()} rows)` : ''))));
        table.value = first && m && m.table && tables.some(t => t.name === m.table) ? m.table : (tables[0] || {}).name || '';
      } catch (e) { table.replaceChildren(h('option', { value: '' }, '(could not be listed)')); err.textContent = e.message; }
      await loadColumns(first);
    }
    const queryRow = h('label', { class: 'dt-check' }, useQuery, ' Use a query instead of a whole table');
    const queryBox = field('Query', query, 'One SELECT statement. Run when you press Read columns.');
    const readBtn = h('button', { class: 'btn', type: 'button', onclick: () => loadColumns(false) }, 'Read columns');
    const paintQuery = () => { queryBox.hidden = readBtn.hidden = !useQuery.checked || sourceOf().type === 'file'; table.disabled = !queryBox.hidden; };
    useQuery.addEventListener('change', () => { paintQuery(); if (!useQuery.checked) loadColumns(false); });
    src.addEventListener('change', () => { colState = new Map(); loadTables(false).then(paintQuery); });
    table.addEventListener('change', () => { colState = new Map(); loadColumns(false); });
    key.addEventListener('change', paintColumns);
    label.addEventListener('change', paintColumns);
    cls.addEventListener('change', () => { const iri = toIri(classes, cls.value); if (iri && (!template.value || template.dataset.auto === '1')) { template.value = targetTemplate(iri); template.dataset.auto = '1'; } });
    template.addEventListener('input', () => { template.dataset.auto = ''; });
    if (!m && forClass) { template.value = targetTemplate(forClass); template.dataset.auto = '1'; }
    function collect() {
      const classIri = toIri(classes, cls.value);
      if (!classIri) throw new Error('Pick the class from the list.');
      const cols = [];
      for (const [c, st] of colState) {
        if (!columns.includes(c) || c === key.value) continue;
        if (!st.property) throw new Error(`Column ${c}: pick the property from the list, or clear the field to leave the column out.`);
        cols.push({ column: c, property: st.property, kind: st.kind || 'value', template: st.template || '' });
      }
      const s = sourceOf(), q = useQuery.checked && s.type !== 'file' ? query.value.trim() : '';
      return { name: m ? m.name : '', source: s.id, table: q ? '' : table.value, query: q, class: classIri, key: key.value, label: label.value, template: template.value.trim(), columns: cols };
    }
    const act = (labelText, primary, run) => {
      const b = h('button', { class: 'btn' + (primary ? ' primary' : ''), type: 'button' }, labelText);
      b.addEventListener('click', async () => {
        err.textContent = ''; b.disabled = true;
        try { await run(collect()); } catch (e) { err.textContent = e.message; }
        b.disabled = false;
      });
      return b;
    };
    const store = async (mapping, thenLoad) => {
      const saved = await send(m ? '/api/data/mappings/' + m.id : '/api/data/mappings', m ? 'PUT' : 'POST', { mapping });
      if (thenLoad) {
        const r = await send(`/api/data/mappings/${saved.id}/load`, 'POST');
        toast(`Loaded ${plural(r.lastLoad.written, 'instance')} of ${displayName(saved.class)} into the graph engine.`);
      } else toast('Saved the mapping. Nothing is loaded until you press Refresh.');
      await refreshSummary(); open('mappings');
    };
    frame([h('h3', { class: 'dt-h' }, m ? 'Edit mapping' : 'New mapping'),
      h('div', { class: 'row' }, field('Data source', src), field('Table', table)), queryRow, queryBox, readBtn,
      field('Each row becomes a', R.combo ? R.combo(cls, () => names('class')) : cls),
      h('div', { class: 'row' }, field('Key column', key, 'What identifies a row. Rows without it are left out.'), field('Name column (optional)', label, 'Shown as the name of each instance.')),
      field('Address of each instance', template, '{key} is replaced by the key. The address must stay the same from load to load, or links to it break.'),
      h('div', { class: 'dt-h2' }, 'Columns'), h('p', { class: 'chg-note' }, 'Columns whose name matches a property are filled in for you; check them. A column with an empty field is not loaded.'), grid,
      out, err,
      h('div', { class: 'dt-bar' }, h('button', { class: 'btn', type: 'button', onclick: () => open('mappings') }, 'Back'),
        h('span', { class: 'dt-acts' },
          act('Preview', false, async mapping => {
            const r = await send('/api/data/mappings/preview', 'POST', { mapping }), st = r.stats;
            out.replaceChildren(h('div', { class: 'dt-h2' }, 'Preview of the first rows'),
              h('p', { class: 'chg-note' }, `${plural(st.rows, 'row')} read: ${plural(st.written, 'instance')}, ${plural(st.statements, 'statement')}.`
                + (st.noKey ? ` ${plural(st.noKey, 'row')} without a key left out.` : '') + (st.duplicates ? ` ${plural(st.duplicates, 'repeated key')}: their values go to the same instance.` : '')),
              h('pre', { class: 'dt-nt' }, r.statements.slice(0, 40).join('\n')));
          }),
          act('Save', false, mapping => store(mapping, false)), act('Save and load', true, mapping => store(mapping, true))))]);
    paintQuery();
    await loadTables(true); paintQuery();
  }
  R.mapClass = iri => { tab = 'mappings'; if (!dlg.open) dlg.showModal(); editMapping(null, iri); };

  // ---------- instances read back from the engine ----------
  const iDlg = h('dialog', { class: 'ontodesk wide' });
  document.body.append(iDlg);
  const valueText = o => (o.type === 'literal' ? o.value : (S && S.nodes.has(o.value) ? displayName(o.value) : o.value));
  async function showInstance(iri, back) {
    const box = h('div', { class: 'body' }, h('h2', {}, 'Instance'), h('p', { class: 'sub' }, iri), h('p', { class: 'chg-note' }, 'Loading…'));
    iDlg.replaceChildren(box);
    if (!iDlg.open) iDlg.showModal();
    try {
      const r = await api('/api/data/instance?iri=' + encodeURIComponent(iri));
      box.replaceChildren(h('h2', {}, 'Instance'), h('p', { class: 'sub' }, iri),
        h('div', { class: 'dt-facts' }, r.statements.map(s => [h('code', { title: s.p }, displayName(s.p)),
          s.o.type === 'uri' && !(S && S.nodes.has(s.o.value)) ? h('button', { class: 'more', type: 'button', title: s.o.value, onclick: () => showInstance(s.o.value, () => showInstance(iri, back)) }, s.o.value)
            : h('span', { title: s.o.datatype || '' }, valueText(s.o))])),
        h('div', { class: 'foot' }, back ? h('button', { class: 'btn', type: 'button', onclick: back }, 'Back') : null, h('button', { class: 'btn', type: 'button', onclick: () => iDlg.close() }, 'Close')));
    } catch (err) { box.append(h('p', { class: 'err' }, err.message)); }
  }
  async function showInstances(classIri) {
    const search = text('', { placeholder: 'Search by name or key' });
    const list = h('div', { class: 'dt-inst' }), info2 = h('span', { class: 'dt-muted' });
    let offset = 0;
    const PAGE = 100;
    const more = h('button', { class: 'btn', type: 'button' }, 'Show more');
    async function fill(reset) {
      if (reset) { offset = 0; list.replaceChildren(); }
      try {
        const r = await api(`/api/data/instances?class=${encodeURIComponent(classIri)}&limit=${PAGE}&offset=${offset}&q=${encodeURIComponent(search.value)}`);
        list.append(...r.items.map(i => h('button', { class: 'dt-item', type: 'button', title: i.iri, onclick: () => showInstance(i.iri, () => showInstances(classIri)) },
          h('span', { class: 'n' }, i.label || decodeURIComponent(i.iri.replace(/^.*\//, ''))), h('span', { class: 'r' }, decodeURIComponent(i.iri.replace(/^.*\//, ''))))));
        offset += r.items.length;
        info2.textContent = `${offset.toLocaleString()} of ${r.total.toLocaleString()}`;
        more.hidden = offset >= r.total;
      } catch (err) { list.replaceChildren(h('p', { class: 'err' }, err.message)); more.hidden = true; }
    }
    let timer = null;
    search.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(() => fill(true), 250); });
    more.addEventListener('click', () => fill(false));
    iDlg.replaceChildren(h('div', { class: 'body' }, h('h2', {}, 'Instances'), h('p', { class: 'sub' }, displayName(classIri)),
      h('p', { class: 'chg-note' }, 'Read from the graph engine. They are not in the .ttl file.'), search, list,
      h('div', { class: 'dt-bar' }, info2, more), h('div', { class: 'foot' }, h('button', { class: 'btn', type: 'button', onclick: () => iDlg.close() }, 'Close'))));
    if (!iDlg.open) iDlg.showModal();
    fill(true);
  }

  // ---------- the Data section of a class in the Inspector ----------
  R.hooks.details.push((d, el) => {
    if (!d || d.kind !== 'class' || !d.id || d.id.startsWith('_:')) return;
    const n = summary.counts[d.id] || 0, maps = summary.mapped[d.id] || [];
    const map = h('button', { class: 'more', type: 'button', title: 'Fill this class from a table of a data source', onclick: () => R.mapClass(d.id) }, maps.length ? '+ Another table' : 'Map a table…');
    const rows = [];
    if (n) rows.push(h('p', { class: 'dt-count' }, h('strong', {}, n.toLocaleString()), ` instance${n === 1 ? '' : 's'} in the graph engine `,
      h('button', { class: 'more', type: 'button', onclick: () => showInstances(d.id) }, 'show')));
    for (const m of maps) rows.push(h('p', { class: 'hint' }, 'From ', h('strong', {}, m.name), ': ', loadLine(m.lastLoad)));
    if (maps.length && !summary.available) rows.push(h('p', { class: 'hint dt-bad' }, 'The graph engine cannot be reached right now' + (summary.error ? ': ' + summary.error : '.')));
    if (!rows.length) rows.push(h('p', { class: 'hint' }, 'No data is mapped to this class. Its instances can be loaded from a table and kept outside the file.'));
    const sec = sectionBox('Data', n || null, rows, { key: 'data', empty: !n && !maps.length });
    sec.querySelector('.sec-actions').append(map);
    sec.classList.add('has-actions');
    const before = el.querySelector('[data-sec="usedby"]');
    if (before) before.before(sec); else el.append(sec);
  });
  R.hooks.view.push(() => { refreshSummary(); });

  $('#dataBtn').addEventListener('click', () => open());
}

if (window.OntoDesk && window.OntoDesk.ready) start(); else document.addEventListener('ontodesk-ready', start, { once: true });
})();
