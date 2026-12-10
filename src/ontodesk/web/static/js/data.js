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
    if (S && typeof renderLegend === 'function') renderLegend();       // the legend explains the dashed circles once there is data
    if (S && S.selected && S.selected.type === 'node' && (S.nodes.get(S.selected.key) || {}).kind === 'class') selectNode(S.selected.key, { keepTab: true, fromSource: true });
  }

  // ---------- the Data dialog: mappings, sources, graph engine ----------
  const body = h('div', { class: 'body' });
  const dlg = h('dialog', { class: 'ontodesk wide data-dlg' }, body);
  ($('#mapHost') || document.body).append(dlg);
  let tab = 'mappings';
  // The window lives inside two stages of the app: Mapping (mappings, data sources) and Data (what is loaded, the
  // graph engine). It is one element that sits in the stage that is showing.
  const STAGE_TABS = { map: [['mappings', 'Mappings'], ['sources', 'Data sources']], data: [['loaded', 'Loaded data'], ['engine', 'Graph engine']] };
  const STAGE_OF = { mappings: 'map', sources: 'map', loaded: 'data', engine: 'data' };
  const HEAD = { map: ['Mapping', 'A mapping says which table fills which class. Nothing is loaded until you press Load.'],
    data: ['Data', 'What the graph engine holds. The data is kept outside the .ttl files.'] };
  const inline = !!$('#mapHost');
  const visible = () => (inline ? ['map', 'data'].includes(R.stageNow && R.stageNow()) : dlg.open);
  function reveal() {
    if (!inline) { if (!dlg.open) dlg.showModal(); return; }
    const stage = STAGE_OF[tab] || 'map';
    $(stage === 'map' ? '#mapHost' : '#dataHost').append(dlg);
    if (!dlg.open) dlg.show();
    if (R.stage && R.stageNow() !== stage) R.stage(stage, { quiet: true });
  }
  function frame(content) {
    body.classList.remove('editing');
    const stage = STAGE_OF[tab] || 'map';
    const tabs = inline ? STAGE_TABS[stage] : [...STAGE_TABS.map, STAGE_TABS.data[1]];
    body.replaceChildren(...[
      h('h2', {}, inline ? HEAD[stage][0] : 'Data'),
      h('p', { class: 'chg-note' }, inline ? HEAD[stage][1] : 'Data from your tables is kept outside the .ttl files. A mapping links a table to a class.'),
      h('div', { class: 'dt-tabs', role: 'tablist' }, tabs.map(([k, label]) => h('button', { type: 'button', role: 'tab', class: k === tab ? 'on' : null, onclick: () => open(k) }, label))),
      ...[].concat(content).filter(Boolean),
      inline ? null : h('div', { class: 'foot' }, h('button', { class: 'btn', type: 'button', onclick: () => dlg.close() }, 'Close'))].filter(Boolean));
  }
  async function open(which) {
    tab = which || tab;
    frame(h('p', { class: 'chg-note' }, 'Loading…'));
    reveal();
    try { await ({ mappings: showMappings, sources: showSources, engine: showEngine, loaded: showLoaded })[tab](); }
    catch (err) { frame(h('p', { class: 'err' }, err.message)); }
  }

  // The Files panel says which files are shown. A mapping, or a class of loaded data, belongs to the file that defines
  // its class: a section per open file, and what belongs to no open file closed under "Other files". With no file
  // open, or one file that everything belongs to, the rows stand as they are.
  function byFile(items, classOf, none, draw) {
    const flat = () => h('div', { class: 'dt-list dt-byfile' }, items.map(draw));
    if (!S || !S.files || !S.files.length) return flat();
    const cf = S.classFiles || {}, here = x => (cf[classOf(x)] || []);
    const rest = items.filter(x => !here(x).some(id => S.fileIds.includes(id)));
    if (S.files.length === 1 && !rest.length) return flat();
    const part = (name, rows, open, cls) => h('details', { class: 'dt-file' + (cls ? ' ' + cls : ''), open: open ? '' : null },
      h('summary', {}, h('span', { class: 'dt-fname' }, name), h('span', { class: 'ct' }, String(rows.length))),
      rows.length ? h('div', { class: 'dt-list' }, rows.map(draw)) : h('p', { class: 'dt-empty' }, none));
    return h('div', { class: 'dt-files dt-byfile' }, S.files.map(f => part(f.name, items.filter(x => here(x).includes(f.id)), true)),
      rest.length ? part('Other files', rest, false, 'dt-other') : null);
  }

  // "in 3 tables", or "in 2 columns" when one table was read once per key column
  const readsOf = tables => { const names = new Set(tables.map(t => t.table.replace(/ \([^)]*\)$/, ''))); return names.size === tables.length ? `${tables.length} tables` : names.size === 1 ? `${tables.length} columns` : `${names.size} tables, ${tables.length} columns`; };
  // --- mappings ---
  function loadLine(last) {
    if (!last) return h('span', { class: 'dt-muted' }, 'not loaded yet');
    if (!last.ok) return h('span', { class: 'dt-bad', title: last.error }, 'last load failed: ' + last.error);
    if (last.removed) return h('span', { class: 'dt-muted', title: fmtDate(last.when) }, `its data was removed ${ago(last.when)} · not loaded`);
    const several = (last.tables || []).length > 1;      // a value found in two tables is expected there, not something to look into
    const left = [last.noKey ? plural(last.noKey, 'row') + ' without a key left out' : null, last.duplicates && !several ? plural(last.duplicates, 'repeated key') : null,
      (last.missingColumns || []).length ? 'columns gone from the source: ' + last.missingColumns.join(', ') : null].filter(Boolean);
    const per = (last.tables || []).length > 1 ? last.tables.map(t => `${t.table}: ${Number(t.rows).toLocaleString()} read, ${Number(t.new).toLocaleString()} new`).join('\n') : '';
    return h('span', { title: fmtDate(last.when) + (per ? '\n' + per : '') }, `${plural(last.written, 'instance')} from ${plural(last.rows, 'different row')}` + (per ? ` in ${readsOf(last.tables)}` : '') + ` · ${ago(last.when)}`,
      left.length ? h('span', { class: 'dt-warn' }, ' · ' + left.join(' · ')) : null);
  }
  async function showMappings() {
    const { mappings, missing = [] } = await api('/api/data/mappings');
    // mappings made for a source this computer does not have: said once, with one control that points them at a source it has
    let fix = null;
    if (missing.length) {
      let mine = [];
      try { mine = (await api('/api/data/sources')).sources; } catch (_) { /* the list stays empty: the button below leads to the sources */ }
      const KINDS = { snowflake: 'Snowflake', postgres: 'PostgreSQL', oracle: 'Oracle', databricks: 'Databricks', file: 'file' };
      fix = h('div', { class: 'dt-missing' }, missing.map(g => {
        const what = g.name ? `${KINDS[g.type] ? KINDS[g.type] + ' source ' : ''}“${g.name}”` : 'a data source';
        const pick = h('select', { 'aria-label': 'Source to use' }, h('option', { value: '' }, 'Choose a source…'), mine.map(s => h('option', { value: s.id }, s.name + (KINDS[s.type] ? ` · ${KINDS[s.type]}` : ''))));
        const use = h('button', { class: 'btn primary', type: 'button', disabled: '' }, `Use for ${plural(g.count, 'mapping')}`);
        pick.addEventListener('change', () => { use.disabled = !pick.value; });
        use.addEventListener('click', async () => {
          if (!allowed()) return;
          use.disabled = true;
          try { const r = await send('/api/data/mappings/source', 'POST', { old: g.id, new: pick.value }); toast(`${plural(r.changed, 'mapping')} now ${r.changed === 1 ? 'uses' : 'use'} that source.`); }
          catch (err) { toast(err.message, true); }
          open('mappings');
        });
        return h('div', { class: 'dt-missrow' },
          h('div', { class: 'dt-misstext' }, h('strong', {}, `${plural(g.count, 'mapping')} ${g.count === 1 ? 'uses' : 'use'} ${what}, which is not set up on this computer.`),
            h('span', {}, mine.length ? 'Pick the source to use instead. Data already loaded stays.' : 'Add the source first, then come back.')),
          mine.length ? h('span', { class: 'dt-acts' }, pick, use) : h('button', { class: 'btn primary', type: 'button', onclick: () => open('sources') }, 'Add a data source'));
      }));
    }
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
        const left = (r.skipped || []).length ? ` ${plural(r.skipped.length, 'mapping')} whose data you removed ${r.skipped.length === 1 ? 'was' : 'were'} left out.` : '';
        toast((r.failed.length ? `${r.failed.length} of ${r.failed.length + r.loaded.length} could not be loaded: ${r.failed.map(f => f.name).join(', ')}.` : `Loaded ${plural(r.loaded.length, 'mapping')} again.`) + left, r.failed.length > 0);
      } catch (err) { toast(err.message, true); }
      await refreshSummary(); open('mappings');
    });
    frame([
      fix,
      h('div', { class: 'dt-bar' }, h('span', { class: 'dt-muted' }, mappings.length ? plural(mappings.length, 'mapping') : ''),
        h('span', { class: 'dt-acts' }, h('button', { class: 'btn', type: 'button', title: 'Look the tables of a source over for lists of values worth mapping', onclick: () => showSuggest() }, 'Suggest master data…'),
          mappings.length ? h('button', { class: 'btn', type: 'button', title: 'The loaded data as Turtle, and the mappings as R2RML', onclick: () => showExport(mappings.length) }, 'Export…') : null,
          mappings.length > 1 ? all : null,
          h('button', { class: 'btn', type: 'button', title: 'Make mappings from an R2RML file', onclick: importR2rml }, 'Import R2RML…'),
          h('button', { class: 'btn primary', type: 'button', onclick: () => editMapping(null) }, '+ New mapping'))),
      mappings.length ? byFile(mappings, m => m.class, 'No mapping for a class of this file yet.', m => {
        const loaded = m.lastLoad && m.lastLoad.ok && !m.lastLoad.removed;
        const refresh = h('button', { class: 'btn', type: 'button', title: 'Read the source again and replace what the engine holds for this mapping' }, loaded ? 'Refresh' : 'Load');
        // empties the mapping's data and keeps the mapping: it stays out of "Refresh all" until it is loaded again
        const unload = loaded ? armed('Remove loaded data', `Remove ${plural(m.lastLoad.written, 'instance')}?`, async () => {
          await send(`/api/data/mappings/${m.id}/unload`, 'POST');
          toast(`Removed the data of ${m.name}. The mapping stays.`);
          await refreshSummary(); open('mappings');
        }) : null;
        refresh.addEventListener('click', () => { if (allowed()) one(m, refresh); });
        if (m.sourceMissing) { refresh.disabled = true; refresh.title = 'Its source is not set up on this computer: choose one at the top'; }
        return h('div', { class: 'dt-row' },
          h('div', { class: 'dt-main' },
            h('div', { class: 'dt-name' }, h('strong', {}, m.name)),
            h('div', { class: 'dt-sub' }, h('code', {}, m.where || m.table || 'a query'), ' in ', m.sourceMissing ? h('span', { class: 'dt-warn', title: 'This source is not set up on this computer' }, m.sourceName + ' (not here)') : m.sourceName, '  →  ',
              S && S.nodes.has(m.class) ? h('button', { class: 'more', type: 'button', title: 'Show this class in the graph', onclick: () => { if (inline) R.stage('onto'); else dlg.close(); selectNode(m.class, { focus: true }); } }, displayName(m.class)) : h('code', {}, displayName(m.class)),
              loaded ? [' · ', h('button', { class: 'more', type: 'button', onclick: () => showInstances(m.class) }, 'show instances')] : null),
            h('div', { class: 'dt-sub' }, loadLine(m.lastLoad))),
          h('div', { class: 'dt-acts' }, refresh, unload, h('button', { class: 'btn', type: 'button', onclick: () => editMapping(m) }, 'Edit'),
            armed('Delete', 'Delete with its data?', async () => { await send('/api/data/mappings/' + m.id, 'DELETE'); toast(`Deleted the mapping ${m.name} and the instances it loaded.`); await refreshSummary(); open('mappings'); })));
      }) : h('p', { class: 'dt-empty' }, 'No mappings yet. Add a data source, then a mapping.')]);
  }

  // --- mappings from an R2RML file ---
  // `opened`: an R2RML file that is open in the app ({file, name, mappings}); without it, a file is chosen here
  async function importR2rml(opened) {
    opened = opened && opened.file ? opened : null;
    if (!allowed()) return;
    let sources;
    try { ({ sources } = await api('/api/data/sources')); } catch (err) { toast(err.message, true); return; }
    if (!sources.length) { toast('Add a data source first: the imported mappings read from it.'); open('sources'); return; }
    const file = h('input', { type: 'file', accept: '.ttl,.r2rml,.rml,.n3' });
    const src = select(sources.map(s => [s.id, `${s.name} (${typeName(s.type)})`]), sources[0].id);
    const out = h('div', { role: 'status' });
    const go = h('button', { class: 'btn primary', type: 'button' }, 'Import');
    go.addEventListener('click', async () => {
      if (!opened && !file.files[0]) { out.className = 'err'; out.textContent = 'Choose a file.'; return; }
      go.disabled = true; out.textContent = '';
      try {
        let r;
        if (opened) r = await send('/api/data/mappings/r2rml/file', 'POST', { file: opened.file, source: src.value });
        else {
          const fd = new FormData(); fd.append('file', file.files[0], file.files[0].name); fd.append('source', src.value);
          r = await api('/api/data/mappings/r2rml', { method: 'POST', body: fd });
        }
        out.className = '';
        out.replaceChildren(...[h('p', { class: r.created.length ? 'dt-ok' : 'err' }, r.created.length ? `Made ${plural(r.created.length, 'mapping')}: ${r.created.join(', ')}. Press Load on each to pull its data.` : 'No mapping could be made from this file.'),
          r.notes.length ? h('div', { class: 'dt-notes' }, h('p', { class: 'dt-muted' }, 'Not taken over:'), h('ul', {}, r.notes.map(n => h('li', {}, n)))) : null].filter(Boolean));
        await refreshSummary();
      } catch (e) { out.className = 'err'; out.textContent = e.message; }
      go.disabled = false;
    });
    frame([h('h3', { class: 'dt-h' }, 'Import R2RML'),
      h('p', { class: 'chg-note' }, opened ? `${opened.name} holds ${plural(opened.mappings, 'mapping')}. Import ${opened.mappings === 1 ? 'it' : 'them'}? Nothing is loaded until you press Load.`
        : 'Makes mappings from an R2RML file. Nothing is loaded until you press Load.'),
      opened ? field('Data source the tables are in', src) : h('div', { class: 'row' }, field('R2RML file (.ttl)', file), field('Data source the tables are in', src)), out,
      h('div', { class: 'dt-bar' }, h('button', { class: 'btn', type: 'button', onclick: () => open('mappings') }, 'Back'), h('span', { class: 'dt-acts' }, go))]);
  }

  // --- the loaded data (Turtle) and the mappings (R2RML) as files: saved into a folder, or downloaded ---
  async function showExport(mappingCount) {
    frame(h('p', { class: 'chg-note' }, 'Loading…'));
    let files;
    try { ({ files } = await api('/api/data/export')); } catch (err) { frame(h('p', { class: 'err' }, err.message)); return; }
    const local = typeof LOCAL_FILES !== 'undefined' && LOCAL_FILES;
    let last = '';
    try { last = localStorage.getItem('ontodesk.exportFolder') || ''; } catch (_) { /* no storage */ }
    const folder = h('input', { type: 'text', spellcheck: 'false', autocomplete: 'off', placeholder: 'Folder on this computer', 'aria-label': 'Folder to save in', value: last });
    const keep = () => { try { localStorage.setItem('ontodesk.exportFolder', folder.value.trim()); } catch (_) { /* no storage */ } };
    const savers = [];
    // one file: its name, a count, where it went, and the two ways to get it
    function card(name, tag, sub, what, key, url, more) {
      const state = h('div', { class: 'dt-sub ex-state', role: 'status' });
      const btn = h('button', { class: 'btn primary', type: 'button' }, 'Save');
      async function save(replace) {
        if (!folder.value.trim()) { state.className = 'dt-sub ex-state bad'; state.textContent = 'Choose a folder first.'; folder.focus(); return false; }
        btn.disabled = true;
        try {
          const done = await send('/api/data/export/save', 'POST', { folder: folder.value.trim(), what, file: key, replace: !!replace });
          keep();
          state.className = 'dt-sub ex-state good'; state.replaceChildren('Saved: ', h('code', {}, done.path));
          btn.textContent = 'Save'; btn.classList.remove('armed'); btn.dataset.replace = '';
          return true;
        } catch (err) {
          state.className = 'dt-sub ex-state bad';
          if (err.code === 'exists') { state.textContent = err.message + ' Press Replace to overwrite it.'; btn.textContent = 'Replace'; btn.classList.add('armed'); btn.dataset.replace = '1'; }
          else state.textContent = err.message;
          return false;
        } finally { btn.disabled = false; }
      }
      btn.onclick = () => save(btn.dataset.replace === '1');
      savers.push(save);
      return h('div', { class: 'ex-card' },
        h('div', { class: 'ex-top' },
          h('div', { class: 'dt-main' }, h('div', { class: 'dt-name' }, h('strong', {}, name), tag ? h('span', { class: 'ftag' }, tag) : null), sub ? h('div', { class: 'dt-sub' }, sub) : null, state),
          h('div', { class: 'dt-acts' }, local ? btn : null, h('a', { class: 'btn', href: url, download: name }, 'Download'))),
        more || null);
    }
    const shortTable = t => t.split(', ').map(x => x.replace(/^[^./]+\./, '')).join(', ');
    const dataCards = files.map(f => card(f.name, plural(f.instances, 'instance'),
      f.model ? ['Model: ', h('code', {}, f.model), f.ontology ? null : ' · not linked: the model has no ontology address'] : 'No model file found for these classes',
      'data', f.file, '/api/data/export/download?file=' + encodeURIComponent(f.file),
      h('details', { class: 'ex-more' }, h('summary', {}, `Classes (${f.mappings.length})`),
        h('table', { class: 'ex-table' },
          h('thead', {}, h('tr', {}, h('th', {}, 'Class'), h('th', { class: 'num' }, 'Instances'), h('th', {}, 'From'))),
          h('tbody', {}, f.mappings.map(m => h('tr', {}, h('td', {}, displayName(m.class)), h('td', { class: 'num' }, m.instances.toLocaleString()), h('td', { class: 'from' }, shortTable(m.table)))))))));
    const mapCard = card('mappings.r2rml.ttl', mappingCount ? plural(mappingCount, 'mapping') : null, 'The standard format other tools read. Holds no data.', 'r2rml', '', '/api/data/mappings/r2rml');
    const all = h('button', { class: 'btn', type: 'button', title: 'Save every file below into the folder', onclick: async () => {
      if (!folder.value.trim()) { toast('Choose a folder first.', true); folder.focus(); return; }
      all.disabled = true;
      let ok = 0;
      for (const save of savers) if (await save(false)) ok++;
      all.disabled = false;
      toast(ok === savers.length ? `Saved ${plural(ok, 'file')}.` : `Saved ${ok} of ${savers.length}. See the notes below.`, ok !== savers.length);
    } }, 'Save all');
    frame([h('h3', { class: 'dt-h' }, 'Export'),
      local ? h('div', { class: 'ex-folder' }, h('span', { class: 'dt-h2' }, 'Save in'), folder,
          h('button', { class: 'btn', type: 'button', onclick: async () => { const p = await R.pickPath({ folder: true, title: 'Folder to save in' }); if (p) { folder.value = p; keep(); } } }, 'Browse…'), all)
        : h('p', { class: 'chg-note' }, 'This copy cannot see your folders. Use Download.'),
      h('div', { class: 'dt-h2' }, 'Data (Turtle)'),
      dataCards.length ? h('div', { class: 'ex-list' }, dataCards) : h('p', { class: 'dt-empty' }, 'No data loaded yet.'),
      h('div', { class: 'dt-h2' }, 'Mappings (R2RML)'),
      h('div', { class: 'ex-list' }, mapCard),
      h('div', { class: 'dt-bar' }, h('button', { class: 'btn', type: 'button', onclick: () => open('mappings') }, 'Back'))].filter(Boolean));
  }

  // --- suggestions: which columns of a source hold lists of values worth mapping (master data) ---
  const sgPicks = new Map();                             // what the user ticked and typed, kept while the list is drawn again
  let sgTimer = null, sgShow = { ids: false, q: '' };
  const sgKey = g => g.kind[0] + '|' + g.members.map(m => m.table + '.' + m.column).join('|');
  const sgShort = t => t.replace(/^[^./]+\./, '');
  const sgKind = { shared: 'Shared across tables', list: 'Code list', identifier: 'Identifier' };
  async function showSuggest(setup) {
    clearInterval(sgTimer);
    frame(h('p', { class: 'chg-note' }, 'Loading…'));
    let st;
    try { st = await api('/api/data/suggest'); } catch (err) { frame(h('p', { class: 'err' }, err.message)); return; }
    if (setup || st.status === 'none') return suggestSetup(st);
    suggestList(st);
  }
  async function suggestSetup(prev) {
    const { sources } = await api('/api/data/sources');
    const back = h('button', { class: 'btn', type: 'button', onclick: () => (prev && prev.status !== 'none' ? showSuggest() : open('mappings')) }, 'Back');
    if (!sources.length) { frame([h('h3', { class: 'dt-h' }, 'Suggest master data'), h('p', { class: 'dt-empty' }, 'Add a data source first.'), h('div', { class: 'dt-bar' }, back)]); return; }
    const src = select(sources.map(s => [s.id, `${s.name} (${typeName(s.type)})`]), prev && prev.source && sources.some(s => s.id === prev.source) ? prev.source : sources[0].id);
    const sample = text('100000', { inputmode: 'numeric' });
    const sql = h('input', { type: 'file', accept: '.sql,.txt', multiple: '' });
    const find = h('input', { type: 'search', class: 'git-find', placeholder: 'Find a table', 'aria-label': 'Find a table', spellcheck: 'false' });
    const list = h('div', { class: 'sg-tables' }), note = h('span', { class: 'dt-muted' }), err = h('div', { class: 'err', role: 'alert' });
    const all = h('input', { type: 'checkbox' });
    let tables = [], ticks = new Map();
    const tell = () => { const n = [...ticks.values()].filter(x => x.checked).length; note.textContent = tables.length ? `${plural(n, 'table')} of ${tables.length} chosen. Reads counts and short values of the first rows only; nothing is loaded.` : ''; go.disabled = !n; all.checked = n === tables.length; all.indeterminate = n > 0 && n < tables.length; };
    const paintTables = () => {
      const q = find.value.trim().toLowerCase();
      list.replaceChildren(...tables.filter(t => !q || t.name.toLowerCase().includes(q)).map(t => h('label', { class: 'sg-table' }, ticks.get(t.name), h('code', {}, sgShort(t.name)), t.rows != null ? h('span', { class: 'dt-muted' }, Number(t.rows).toLocaleString() + ' rows') : null)));
      if (!list.children.length) list.append(h('p', { class: 'dt-empty' }, tables.length ? 'No table matches.' : 'No tables.'));
    };
    async function loadTables() {
      list.replaceChildren(h('p', { class: 'chg-note' }, 'Reading the list of tables…')); err.textContent = ''; tables = []; ticks = new Map(); tell();
      try { ({ tables } = await api(`/api/data/sources/${src.value}/tables`)); } catch (e) { list.replaceChildren(); err.textContent = e.message; return; }
      const many = tables.length > 60;                   // a large schema: nothing ticked, the user chooses
      for (const t of tables) { const c = h('input', { type: 'checkbox' }); c.checked = !many; c.addEventListener('change', tell); ticks.set(t.name, c); }
      paintTables(); tell();
    }
    all.addEventListener('change', () => { const q = find.value.trim().toLowerCase(); tables.forEach(t => { if (!q || t.name.toLowerCase().includes(q)) ticks.get(t.name).checked = all.checked; }); tell(); });
    find.addEventListener('input', paintTables);
    src.addEventListener('change', loadTables);
    const go = h('button', { class: 'btn primary', type: 'button' }, 'Start');
    go.addEventListener('click', async () => {
      if (!allowed()) return;
      go.disabled = true; err.textContent = '';
      try {
        const texts = await Promise.all([...sql.files].map(f => f.text()));
        await send('/api/data/suggest', 'POST', { source: src.value, tables: tables.filter(t => ticks.get(t.name).checked).map(t => t.name), sample: Number(sample.value) || 100000, sql: texts });
        sgPicks.clear();
        showSuggest();
      } catch (e) { err.textContent = e.message; go.disabled = false; }
    });
    frame([h('h3', { class: 'dt-h' }, 'Suggest master data'),
      h('p', { class: 'chg-note' }, 'The app looks at the first rows of each table and suggests columns that hold lists of values: few values that repeat, the same values in several tables, and identifiers.'),
      h('div', { class: 'row' }, field('Data source', src), field('Rows to look at per table', sample)),
      field('SQL to learn from (optional)', sql, 'Columns these files filter, join or group by are marked "used in filters".'),
      h('div', { class: 'git-chbar' }, h('label', { class: 'sg-all' }, all, 'Tables'), find),
      list, err,
      h('div', { class: 'dt-bar' }, note, h('span', { class: 'dt-acts' }, back, go))]);
    loadTables();
  }
  function suggestList(st) {
    const classes = byDisplay('class');
    // the class a list most likely belongs to: the same name, or the only class whose name holds the column's name
    const guess = g => {
      const want = g.names.map(norm), local = d => norm(d.replace(/^[^:]*:/, ''));
      const same = [...classes.keys()].find(d => want.includes(local(d)));
      if (same) return same;
      const near = [...classes.keys()].filter(d => want.some(w => w.length >= 4 && (local(d).includes(w) || (local(d).length >= 4 && w.includes(local(d))))));
      return near.length === 1 ? near[0] : '';
    };
    const head = h('div', { class: 'sg-head' }), listEl = h('div', { class: 'sg-list' }), foot = h('span', { class: 'dt-muted' }), err = h('div', { class: 'err', role: 'alert' });
    const create = h('button', { class: 'btn primary', type: 'button' }, 'Create mappings');
    const chosen = () => (st.groups || []).map(g => [g, sgPicks.get(sgKey(g))]).filter(([, p]) => p && p.on);
    const tell = () => { const n = chosen().length; foot.textContent = n ? `${plural(n, 'mapping')} to create. Nothing is loaded until you press Load.` : 'Tick the lists you want.'; create.disabled = !n; };
    function row(g) {
      const key = sgKey(g);
      if (!sgPicks.has(key)) sgPicks.set(key, { on: false, cls: guess(g), off: new Set(), open: false });
      const p = sgPicks.get(key);
      const tick = h('input', { type: 'checkbox', 'aria-label': 'Use ' + g.name }); tick.checked = p.on;
      tick.addEventListener('change', () => { p.on = tick.checked; tell(); });
      const cls = text(p.cls, { placeholder: 'Class…', 'aria-label': 'Class for ' + g.name });
      cls.addEventListener('input', () => { p.cls = cls.value; }); cls.addEventListener('change', () => { p.cls = cls.value; if (cls.value.trim() && !p.on) { p.on = tick.checked = true; tell(); } });
      const make = R.newTerm ? h('button', { class: 'more', type: 'button', title: 'Add a class for this list to the ontology' }, 'New…') : null;
      if (make) make.onclick = () => R.newTerm({ kind: 'class', name: g.name.replace(/[^\w.\-]/g, '_').replace(/^[^A-Za-z_]/, '_$&'), then: iri => { const n = S && S.nodes.get(iri); p.cls = n ? n.display : `<${iri}>`; p.on = true; suggestList(st); } });
      const tabs = [...new Set(g.members.map(m => sgShort(m.table)))];
      const more = h('div', { class: 'sg-more', hidden: p.open ? null : '' }, g.members.map(m => {
        const id = m.table + '.' + m.column, c = h('input', { type: 'checkbox' }); c.checked = !p.off.has(id);
        c.addEventListener('change', () => { if (c.checked) p.off.delete(id); else p.off.add(id); });
        return h('label', { class: 'sg-member' }, c, h('code', {}, sgShort(m.table)), h('code', { class: 'col' }, m.column), h('span', { class: 'dt-muted' }, plural(m.values, 'value')));
      }));
      const arrow = h('button', { class: 'sg-open', type: 'button', title: 'Show the tables and columns', 'aria-expanded': String(!!p.open) }, p.open ? '▾' : '▸');
      arrow.onclick = () => { p.open = !p.open; more.hidden = !p.open; arrow.textContent = p.open ? '▾' : '▸'; arrow.setAttribute('aria-expanded', String(p.open)); };
      return h('div', { class: 'sg-item' },
        h('div', { class: 'sg-row' }, tick, arrow,
          h('div', { class: 'sg-name' }, h('strong', { title: g.names.join(', ') }, g.names.join(' / ')), g.comment ? h('span', { class: 'dt-muted', title: g.comment }, g.comment) : null),
          h('span', { class: 'ftag sg-kind ' + g.kind }, sgKind[g.kind]),
          h('div', { class: 'sg-where' }, h('span', { title: tabs.join(', ') }, tabs.length > 3 ? `${tabs.slice(0, 3).join(', ')} +${tabs.length - 3}` : tabs.join(', ')), h('span', { class: 'dt-muted' }, g.why)),
          h('div', { class: 'sg-vals' }, h('strong', {}, Number(g.values).toLocaleString()), g.sample.length ? h('span', { class: 'dt-muted', title: g.sample.join(', ') }, g.sample.slice(0, 5).join(', ')) : null),
          h('div', { class: 'sg-class' }, R.combo ? R.combo(cls, () => names('class')) : cls, make)),
        more);
    }
    function paintList() {
      const q = sgShow.q.trim().toLowerCase();
      const rows = (st.groups || []).filter(g => (sgShow.ids ? g.kind === 'identifier' : g.kind !== 'identifier') && (!q || g.names.some(n => n.toLowerCase().includes(q)) || g.members.some(m => m.table.toLowerCase().includes(q)) || (g.comment || '').toLowerCase().includes(q)));
      listEl.replaceChildren(...(rows.length ? rows.slice(0, 400).map(row) : [h('p', { class: 'dt-empty' }, st.status === 'running' ? 'Nothing found yet.' : q ? 'Nothing matches.' : sgShow.ids ? 'No identifiers found.' : 'No lists of values found.')]),
        ...(rows.length > 400 ? [h('p', { class: 'dt-muted' }, `Showing the first 400 of ${rows.length}. Use the search field.`)] : []));
      tell();
    }
    function paintHead() {
      const running = st.status === 'running', lists = (st.groups || []).filter(g => g.kind !== 'identifier').length, ids = (st.groups || []).length - lists;
      const tab = (on, label, ids_) => h('button', { type: 'button', role: 'tab', class: on ? 'on' : null, onclick: () => { sgShow.ids = ids_; paintHead(); paintList(); } }, label);
      const find = h('input', { type: 'search', class: 'git-find', placeholder: 'Find a column or table', 'aria-label': 'Find a column or table', spellcheck: 'false', value: sgShow.q });
      find.addEventListener('input', () => { sgShow.q = find.value; paintList(); });
      const said = { running: `Looking at ${st.current ? sgShort(st.current) : '…'}`, done: 'Scan finished', stopped: 'Scan stopped', failed: 'Scan failed: ' + (st.error || '') }[st.status] || '';
      head.replaceChildren(...[
        h('div', { class: 'dt-bar' }, h('span', {}, h('strong', {}, said), h('span', { class: 'dt-muted' }, `  ${st.done} of ${st.total} tables · ${st.sourceName} · first ${Number(st.sample).toLocaleString()} rows of each` + (st.skipped.length ? ` · ${st.skipped.length} could not be read` : ''))),
          h('span', { class: 'dt-acts' }, running ? h('button', { class: 'btn', type: 'button', onclick: async () => { try { st = await send('/api/data/suggest/stop', 'POST'); } catch (e) { toast(e.message, true); } paintHead(); paintList(); } }, 'Stop') : null,
            (st.groups || []).length ? h('a', { class: 'btn', href: '/api/data/suggest/download', download: 'master-data-suggestions.csv' }, 'Download CSV') : null,
            running ? null : h('button', { class: 'btn', type: 'button', onclick: () => showSuggest(true) }, 'New scan…'))),
        running ? h('div', { class: 'sg-progress', role: 'progressbar', 'aria-valuemin': '0', 'aria-valuemax': String(st.total), 'aria-valuenow': String(st.done) }, h('span', { style: `width:${Math.round(100 * st.done / Math.max(1, st.total))}%` })) : null,
        st.skipped.length ? h('details', { class: 'sg-skipped' }, h('summary', {}, `${plural(st.skipped.length, 'table')} could not be read`), st.skipped.map(x => h('div', {}, h('code', {}, sgShort(x.table)), ' ', x.why))) : null,
        h('div', { class: 'git-chbar' }, h('div', { class: 'dt-tabs sg-tabs', role: 'tablist' }, tab(!sgShow.ids, `Lists of values (${lists})`, false), tab(sgShow.ids, `Identifiers (${ids})`, true)), find)].filter(Boolean));
    }
    create.addEventListener('click', async () => {
      if (!allowed()) return;
      err.textContent = '';
      const items = [];
      for (const [g, p] of chosen()) {
        const iri = classes.get((p.cls || '').trim()) || (/^<.+>$/.test((p.cls || '').trim()) ? p.cls.trim().slice(1, -1) : null);
        if (!iri) { err.textContent = `Pick the class for ${g.name} from the list, or press New… to add one.`; return; }
        const members = g.members.filter(m => !p.off.has(m.table + '.' + m.column));
        if (!members.length) { err.textContent = `${g.name}: every column is unticked.`; return; }
        items.push({ class: iri, members, template: (existingTemplates.get(iri) || templateFor(iri)) });
      }
      create.disabled = true;
      try {
        const done = await send('/api/data/suggest/create', 'POST', { items });
        for (const [, p] of chosen()) p.on = false;
        clearInterval(sgTimer);
        toast(`Created ${plural(done.created.length, 'mapping')}. Press Load on each to bring the values in.`);
        open('mappings');
      } catch (e) { err.textContent = e.message; create.disabled = false; }
    });
    const existingTemplates = new Map();
    api('/api/data/mappings').then(r => r.mappings.forEach(m => existingTemplates.set(m.class, m.template))).catch(() => {});
    frame([h('h3', { class: 'dt-h' }, 'Suggest master data'), head, listEl, err,
      h('div', { class: 'dt-bar' }, foot, h('span', { class: 'dt-acts' }, h('button', { class: 'btn', type: 'button', onclick: () => { clearInterval(sgTimer); open('mappings'); } }, 'Back'), create))]);
    paintHead(); paintList();
    clearInterval(sgTimer);
    if (st.status === 'running') sgTimer = setInterval(async () => {
      if (!dlg.open || !listEl.isConnected) { clearInterval(sgTimer); return; }
      let now;
      try { now = await api('/api/data/suggest'); } catch (_) { return; }
      const grew = (now.groups || []).length !== (st.groups || []).length || now.status !== st.status;
      st = now;
      paintHead();
      if (grew && !listEl.contains(document.activeElement)) paintList();      // not under the user's hands while they type
      if (st.status !== 'running') { clearInterval(sgTimer); paintList(); }
    }, 1500);
  }

  // --- what the engine holds, class by class ---
  async function showLoaded() {
    let sum, maps;
    try { [sum, { mappings: maps }] = await Promise.all([api('/api/data/summary'), api('/api/data/mappings')]); } catch (err) { frame(h('p', { class: 'err' }, err.message)); return; }
    summary = sum;
    const byClass = new Map();
    for (const m of maps) { const x = byClass.get(m.class) || { maps: [], when: null }; x.maps.push(m); if (m.lastLoad && m.lastLoad.ok && (!x.when || m.lastLoad.when > x.when)) x.when = m.lastLoad.when; byClass.set(m.class, x); }
    const classes = [...new Set([...Object.keys(sum.counts || {}), ...byClass.keys()])].sort((a, b) => (sum.counts[b] || 0) - (sum.counts[a] || 0) || displayName(a).localeCompare(displayName(b)));
    const total = Object.values(sum.counts || {}).reduce((a, b) => a + b, 0);
    const all = h('button', { class: 'btn primary', type: 'button', title: 'Load every mapping again from its source' }, 'Refresh all');
    all.addEventListener('click', async () => {
      if (!allowed()) return;
      all.disabled = true; all.textContent = 'Refreshing…';
      try { const r = await send('/api/data/refresh', 'POST'); toast(`Loaded ${plural((r.loaded || []).length, 'mapping')}` + ((r.failed || []).length ? `, ${r.failed.length} failed` : '') + '.', (r.failed || []).length > 0); } catch (err) { toast(err.message, true); }
      await refreshSummary(); open('loaded');
    });
    frame([
      h('div', { class: 'dt-bar' }, h('span', { class: 'dt-muted' }, sum.available === false ? 'The graph engine is not set up or not reachable. See Graph engine.' : `${plural(total, 'instance')} in ${(n => `${n.toLocaleString()} class${n === 1 ? '' : 'es'}`)(classes.filter(c => sum.counts[c]).length)}`),
        h('span', { class: 'dt-acts' }, h('button', { class: 'btn', type: 'button', title: 'Ask the data a question', onclick: () => { R.stage('onto'); showRTab('sparql'); const t = $('#sqTarget'); if (t) { t.value = 'data'; t.dispatchEvent(new Event('change')); } } }, 'Query…'), maps.length ? all : null)),
      classes.length ? byFile(classes, c => c, 'Nothing is loaded for a class of this file.', c => {
        const x = byClass.get(c), n = sum.counts[c] || 0;
        return h('div', { class: 'dt-row' },
          h('div', { class: 'dt-main' }, h('div', { class: 'dt-name' }, h('strong', {}, displayName(c)), h('span', { class: 'ftag' }, plural(n, 'instance'))),
            h('div', { class: 'dt-sub' }, x ? [`from ${plural(x.maps.length, 'mapping')}`, x.when ? ' · loaded ' + ago(x.when) : ' · not loaded yet'] : 'no mapping (loaded another way)')),
          h('div', { class: 'dt-acts' }, n ? h('button', { class: 'btn', type: 'button', onclick: () => showInstances(c) }, 'Browse') : null,
            x ? h('button', { class: 'btn', type: 'button', onclick: () => open('mappings') }, 'Mapping') : null));
      }) : h('p', { class: 'dt-empty' }, 'Nothing is loaded yet. Make a mapping in the Mapping stage and press Load.')]);
  }

  // --- data sources ---
  const SOURCE_TYPES = [['file', 'CSV or Excel file'], ['postgres', 'PostgreSQL'], ['snowflake', 'Snowflake'], ['oracle', 'Oracle'], ['databricks', 'Databricks']];
  const typeName = t => (SOURCE_TYPES.find(x => x[0] === t) || [0, t])[1];
  const sourceLine = s => (s.type === 'file' ? s.file : s.type === 'postgres' ? `${s.user || ''}@${s.host || 'localhost'}:${s.port || 5432}/${s.database || ''}`
    : s.type === 'oracle' ? `${s.user || ''}@${s.host || 'localhost'}:${s.port || 1521}/${s.service || ''}` + (s.schema ? ' · ' + s.schema : '')
    : s.type === 'databricks' ? [s.host, s.catalog, s.schema].filter(Boolean).join(' · ')
    : [s.account, s.database, s.schema].filter(Boolean).join(' · '));
  async function showSources() {
    const { sources } = await api('/api/data/sources');
    frame([
      h('div', { class: 'dt-bar' }, h('span', { class: 'dt-muted' }, 'Sources are read only. Passwords and keys stay on this computer.'),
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
      } else if (type.value === 'oracle') {
        const f = { host: text(v('host') || 'localhost'), port: text(v('port') || 1521), service: text(v('service'), { placeholder: 'e.g. ORCLPDB1' }),
          schema: text(v('schema'), { placeholder: 'optional: only this schema' }), user: text(v('user')), password: secret('password') };
        fields.replaceChildren(h('div', { class: 'row' }, field('Host', f.host), field('Port', f.port)), h('div', { class: 'row' }, field('Service name', f.service), field('Schema', f.schema)),
          h('div', { class: 'row' }, field('User', f.user), field('Password', f.password)));
        get = () => Object.fromEntries(Object.entries(f).map(([k, el]) => [k, el.value]));
      } else if (type.value === 'databricks') {
        const f = { host: text(v('host'), { placeholder: 'e.g. adb-1234567890.1.azuredatabricks.net' }), http_path: text(v('http_path'), { placeholder: '/sql/1.0/warehouses/…' }),
          catalog: text(v('catalog')), schema: text(v('schema')), password: secret('password') };
        fields.replaceChildren(field('Server hostname', f.host), field('HTTP path', f.http_path, 'Both are on the SQL warehouse’s Connection details tab.'),
          h('div', { class: 'row' }, field('Catalog', f.catalog), field('Schema', f.schema)), field('Access token', f.password));
        get = () => Object.fromEntries(Object.entries(f).map(([k, el]) => [k, el.value]));
      } else {
        const f = { account: text(v('account'), { placeholder: 'e.g. myorg-myaccount' }), user: text(v('user')), role: text(v('role')), warehouse: text(v('warehouse')),
          database: text(v('database')), schema: text(v('schema')), password: secret('password'),
          private_key: h('textarea', { spellcheck: 'false', placeholder: src && src.has_private_key ? 'unchanged' : '-----BEGIN ENCRYPTED PRIVATE KEY-----' }), passphrase: secret('passphrase') };
        // the key file is read here in the browser and sent as text with the other settings: no copying by hand
        const keyFile = h('input', { type: 'file', accept: '.p8,.pem,.key,.txt', hidden: true });
        const keyNote = h('span', { class: 'dt-muted' });
        keyFile.addEventListener('change', async () => {
          const file = keyFile.files[0];
          if (!file) return;
          const body = await file.text();
          if (!/-----BEGIN [A-Z ]*PRIVATE KEY-----/.test(body)) { keyNote.className = 'dt-bad'; keyNote.textContent = `${file.name} does not look like a private key file.`; return; }
          f.private_key.value = body.trim(); keyNote.className = 'dt-ok'; keyNote.textContent = `Read ${file.name}` + (/ENCRYPTED/.test(body) ? ': it is encrypted, so give its passphrase below.' : '.');
          keyFile.value = '';
        });
        const keyBox = h('div', { class: 'dt-keybox' }, h('div', { class: 'dt-bar' }, h('button', { class: 'btn', type: 'button', onclick: () => keyFile.click() }, 'Choose key file…'), keyNote, keyFile), f.private_key);
        fields.replaceChildren(h('div', { class: 'row' }, field('Account', f.account), field('User', f.user)),
          h('div', { class: 'row' }, field('Role', f.role), field('Warehouse', f.warehouse)), h('div', { class: 'row' }, field('Database', f.database), field('Schema', f.schema)),
          field('Password', f.password, 'Leave empty when you sign in with a key.'),
          field('Private key', keyBox, 'For key-pair sign-in. Choose the private key file (.p8 or .pem), or paste its text.'), field('Passphrase of the key', f.passphrase));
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
    const { settings: s, kinds, note: engineNote } = await api('/api/data/engine');
    const kind = select(kinds, s.kind || 'builtin');
    const f = { url: text(s.url, { placeholder: 'http://localhost:3030' }), dataset: text(s.dataset || 'ontodesk'), user: text(s.user || 'admin'),
      password: h('input', { type: 'password', autocomplete: 'new-password', placeholder: s.has_password ? 'unchanged' : '' }) };
    const server = h('div', { class: 'dt-form' }, h('div', { class: 'row' }, field('Address', f.url), field('Dataset', f.dataset)), h('div', { class: 'row' }, field('User', f.user), field('Password', f.password)));
    const note = h('p', { class: 'chg-note' });
    const paint = () => {
      server.hidden = kind.value !== 'fuseki';
      if (kind.value === 'fuseki' && !f.url.value.trim()) f.url.value = 'http://localhost:3030';      // where a Fuseki on this computer usually is
      note.textContent = kind.value === 'fuseki' ? 'A Fuseki server you run yourself; for one on this computer the address is usually http://localhost:3030. The dataset is created if the server allows it.'
        : kind.value === 'bundled' ? 'Comes with the app and starts with it. Nothing to install.'
        : 'A store inside the app. Nothing to install or start.';
    };
    kind.addEventListener('change', paint); paint();
    const settings = () => ({ kind: kind.value, url: f.url.value.trim(), dataset: f.dataset.value.trim(), user: f.user.value.trim(), password: f.password.value });
    // the commonest slip: this app's own address typed where the Fuseki server's belongs
    const ownAddress = () => kind.value === 'fuseki' && f.url.value.trim().replace(/\/+$/, '') === location.origin
      ? 'That is the address of this app itself. A Fuseki server on this computer is usually at http://localhost:3030.' : '';
    const out = h('div', { class: 'err', role: 'status' });
    const test = h('button', { class: 'btn', type: 'button' }, 'Test connection');
    test.addEventListener('click', async () => {
      out.textContent = ''; 
      if (ownAddress()) { out.className = 'err'; out.textContent = ownAddress(); return; }
      test.disabled = true;
      try { out.className = 'dt-ok'; out.textContent = (await send('/api/data/engine/test', 'POST', { settings: settings() })).detail; }
      catch (e) { out.className = 'err'; out.textContent = e.message; }
      test.disabled = false;
    });
    const save = h('button', { class: 'btn primary', type: 'button' }, 'Save');
    save.addEventListener('click', async () => {
      if (!allowed()) return;
      if (ownAddress()) { out.className = 'err'; out.textContent = ownAddress(); return; }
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
    frame([field('Where the instance data is kept', kind), note, engineNote ? h('p', { class: 'err' }, engineNote) : null, server, out, h('div', { class: 'dt-bar' }, sync, h('span', { class: 'dt-acts' }, test, save))]);
  }

  // ---------- one mapping: one or more tables to a class ----------
  const norm = s => String(s || '').toLowerCase().replace(/[^a-z0-9]/g, '');
  const templateFor = iri => { const cut = Math.max(iri.lastIndexOf('#'), iri.lastIndexOf('/')); return iri.slice(0, cut).replace(/[#/]+$/, '') + '/' + iri.slice(cut + 1) + '/{key}'; };
  const nodesOf = kind => (S ? [...S.nodes.values()].filter(n => n.kind === kind && !n.id.startsWith('_:')) : []);
  const byDisplay = kind => new Map(nodesOf(kind).map(n => [n.display, n.id]));
  const names = kind => [...byDisplay(kind).keys()].sort((a, b) => a.startsWith('<') - b.startsWith('<') || a.localeCompare(b));
  const SAMPLE_ROWS = 100000;                      // a table's columns are sized up on its first rows as soon as it is chosen
  const MANY_INSTANCES = 50000;                    // loading more than this from one key column is asked about first
  // what the number of different values says about a column
  function cardinality(distinct, rows) {
    if (distinct == null || rows == null) return null;
    // rank: how well the column suits a list of master data, best first (the column list is ordered by it)
    if (!distinct) return { cls: 'none', rank: 4, word: 'empty', tip: 'No values in this column.' };
    if (distinct === 1) return { cls: 'none', rank: 3, word: 'one value', tip: 'Every row has the same value: nothing to tell rows apart or to filter by.' };
    if (rows > 1 && distinct >= rows * 0.95) return { cls: 'id', rank: 2, word: 'one per row', tip: 'Almost every row has its own value: this identifies a row. Right as the key of a master table, not as a list to filter by.' };
    if (distinct <= 2000 && distinct <= rows * 0.2) return { cls: 'list', rank: 0, word: 'few values', tip: 'Few different values that repeat over many rows: a code, type or status. Good as a list to filter by.' };
    return { cls: 'many', rank: 1, word: 'many values', tip: 'Many different values. Loading it as a list gives one instance per value: check that this is what you want.' };
  }
  async function editMapping(m, forClass) {
    if (!allowed()) return;
    if (!S) { toast('Open the ontology file first.', true); return; }
    let sources, existing;
    try { [{ sources }, { mappings: existing }] = await Promise.all([api('/api/data/sources'), api('/api/data/mappings')]); }
    catch (err) { toast(err.message, true); return; }
    if (!sources.length) { toast('Add a data source first.'); open('sources'); return; }
    const classes = byDisplay('class'), props = byDisplay('property');
    const shown = iri => (S.nodes.get(iri) || {}).display || (iri ? '<' + iri + '>' : '');
    const toIri = (map, value) => map.get(value.trim()) || (/^<.+>$/.test(value.trim()) ? value.trim().slice(1, -1) : null);
    const cls = text(m ? shown(m.class) : forClass ? shown(forClass) : '', { placeholder: 'Type to pick a class' });
    const src = select(sources.map(s => [s.id, `${s.name} (${typeName(s.type)})`]), m ? m.source : sources[0].id);
    const template = text(m ? m.template : '', { placeholder: 'https://example.org/Thing/{key}' });
    const out = h('div', { class: 'dt-preview' });
    const err = h('div', { class: 'err', role: 'alert' });
    const cards = h('div', { class: 'dt-inputs' });
    const sourceOf = () => sources.find(s => s.id === src.value);
    // where the instances of a class live: what an existing mapping of that class says, else the usual place
    const targetTemplate = classIri => (existing.find(x => x.class === classIri && (!m || x.id !== m.id)) || {}).template || templateFor(classIri);
    // a column name that matches a property's name or label is offered as that property
    function suggest(col) {
      const n = norm(col);
      // only a property with the same name or label: "description" must not be taken for "lineDescription"
      const hit = nodesOf('property').find(p => norm(p.local) === n || (p.label && norm(p.label) === n));
      if (!hit) return null;
      const link = (hit.types || []).some(t => t.endsWith('#ObjectProperty'));
      const range = link ? (S.edges.find(e => e.from === hit.id && e.pred === RANGE) || {}).to : null;
      return { column: col, use: true, property: hit.id, kind: link ? 'link' : 'value', template: range ? targetTemplate(range) : '', suggested: true };
    }
    let tables = [], tablesError = '';
    let inputs = [];                               // one per table the mapping reads

    // One table of the mapping: which table, its key and name column, and which of its columns are used.
    function makeInput(init) {
      const table = select([['', 'Loading…']], '');          // holds the chosen table; what the user sees is the search field
      const tableBox = text('', { placeholder: 'Loading…', class: 'dt-tablebox' });
      let tableCut = 0;                                     // the schema in front of every name, left out of what is shown
      const shortName = name => name.slice(tableCut);
      tableBox.addEventListener('change', () => {
        const typed = tableBox.value.trim().toLowerCase();
        const hit = tables.find(t => shortName(t.name).toLowerCase() === typed) || tables.find(t => t.name.toLowerCase() === typed);
        if (!hit) { if (typed) tableBox.value = table.value ? shortName(table.value) : ''; return; }   // not a table: back to the one chosen
        tableBox.value = shortName(hit.name);
        if (hit.name !== table.value) { table.value = hit.name; table.dispatchEvent(new Event('change')); }
      });
      tableBox.addEventListener('focus', () => tableBox.select());
      const query = h('textarea', { spellcheck: 'false', placeholder: 'SELECT … (one read statement)' }, init && init.query ? init.query : '');
      const useQuery = h('input', { type: 'checkbox' }); useQuery.checked = !!(init && init.query);
      const key = select([['', '']], ''), label = select([['', '(none)']], '');
      // a column is chosen by typing part of its name; the select underneath holds the choice
      function picker(sel, placeholder, mayBeEmpty) {
        const box = text('', { placeholder });
        const opts = () => [...sel.options].map(o => o.value).filter(Boolean);
        const sync = () => { box.value = sel.value || ''; };
        box.addEventListener('change', () => {
          const typed = box.value.trim().toLowerCase();
          const hit = typed ? opts().find(o => o.toLowerCase() === typed) : (mayBeEmpty ? '' : null);
          if (hit == null) { sync(); return; }
          box.value = hit;
          if (hit !== sel.value) { sel.value = hit; sel.dispatchEvent(new Event('change')); }
        });
        box.addEventListener('focus', () => box.select());
        return { el: R.combo ? R.combo(box, opts) : sel, sync };
      }
      const keyPick = picker(key, 'Type to search columns', false), labelPick = picker(label, '(none)', true);
      // further columns of the same table that hold values of the list (a second currency column, say)
      let extraKeys = ((init && init.keys) || []).slice(1);
      const isKey = c => c === key.value || extraKeys.includes(c);
      const moreKeys = h('div', { class: 'dt-morekeys' });
      function paintKeys() {
        extraKeys = extraKeys.filter(k => columns.includes(k) && k !== key.value);
        const add = text('', { placeholder: '+ another key column', class: 'dt-addkey', title: 'Another column of this table that holds values of the same list. Each value still becomes one instance.' });
        add.addEventListener('change', () => {
          const hit = columns.find(c => c.toLowerCase() === add.value.trim().toLowerCase());
          if (hit && !isKey(hit)) { extraKeys.push(hit); paintKeys(); paintColumns(); } else add.value = '';
        });
        moreKeys.replaceChildren(...extraKeys.map(k => h('span', { class: 'dt-keychip' }, h('code', {}, k),
          h('button', { type: 'button', title: 'Take this key column out', 'aria-label': 'Remove ' + k, onclick: () => { extraKeys = extraKeys.filter(x => x !== k); paintKeys(); paintColumns(); } }, '×'))),
          columns.length ? (R.combo ? R.combo(add, () => columns.filter(c => !isKey(c))) : add) : '');
      }
      const filter = text('', { placeholder: 'Search columns', class: 'dt-filter', type: 'search' });
      const onlyUsed = h('input', { type: 'checkbox' });
      const grid = h('div', { class: 'dt-cols' });
      const countBtn = h('button', { class: 'btn', type: 'button' }, 'Count different values');
      const countNote = h('span', { class: 'dt-muted' });
      const usedNote = h('span', { class: 'dt-muted' });
      const title = h('strong', {});
      let columns = [], rows = [], counts = null;
      let colState = new Map(((init && init.columns) || []).map(c => [c.column, { ...c, use: true }]));
      let readQuery = init && init.query ? init.query.trim() : '';
      const usesQuery = () => useQuery.checked && sourceOf().type !== 'file';
      const stale = () => usesQuery() && query.value.trim() !== readQuery;
      const staleNote = h('span', { class: 'dt-stale', hidden: true }, 'The columns below are not those of this query yet.');
      const readBtn = h('button', { class: 'btn', type: 'button', onclick: () => { colState = new Map(); loadColumns(false); } }, 'Read columns');
      const queryRow = h('label', { class: 'dt-check dt-useq', title: 'Read the result of a SELECT statement instead of a whole table' }, useQuery, ' Use a query');
      const queryBox = h('div', { class: 'dt-query' }, field('Query', query, 'One SELECT statement. Its columns are read when you leave the field, press Ctrl+Enter, or press Read columns.'),
        h('div', { class: 'dt-bar' }, staleNote, readBtn));
      function paintStale() { staleNote.hidden = !stale(); grid.classList.toggle('stale', stale()); }
      const paintQuery = () => { queryRow.hidden = sourceOf().type === 'file'; queryBox.hidden = !usesQuery(); table.disabled = tableBox.disabled = usesQuery(); paintStale(); };
      const what = () => (usesQuery() ? 'a query' : table.value || 'No table chosen yet');
      const examples = c => {
        const i = columns.indexOf(c), seen = [];
        for (const r of rows) { const v = r[i]; if (v != null && v !== '' && !seen.includes(String(v))) { seen.push(String(v)); if (seen.length === 3) break; } }
        return seen.join(', ');
      };
      const visible = () => {
        const f = filter.value.trim().toLowerCase();
        const list = columns.filter(c => (!f || c.toLowerCase().includes(f)) && (!onlyUsed.checked || isKey(c) || c === label.value || (colState.get(c) || {}).use));
        if (!counts) return list;
        // best suited as master data first: short lists, the fewest values first; then many values, identifiers, and what holds nothing
        const order = c => { const d = counts.counts[c]; if (d == null) return [5, 0]; return [cardinality(d, counts.rows).rank, d]; };
        return list.map((c, i) => [c, order(c), i]).sort((a, b) => a[1][0] - b[1][0] || a[1][1] - b[1][1] || a[2] - b[2]).map(x => x[0]);
      };
      const ticked = () => columns.filter(c => (colState.get(c) || {}).use || isKey(c) || c === label.value);
      // the columns a count is made for: the ticked ones and the key, else the ones the search shows
      const toCount = () => { const t = [...new Set([key.value, label.value, ...ticked()].filter(c => c && columns.includes(c)))]; return filter.value.trim() || onlyUsed.checked ? [...new Set([...visible(), ...t])] : columns; };
      let colsOpen = ((init && init.columns) || []).length > 0, counted = false;     // the column list is shown when asked for, or when the mapping uses columns
      const colsBtn = h('button', { class: 'btn dt-colsbtn', type: 'button' });
      const panel = h('div', { class: 'dt-colpanel' });
      function paintPanel() {
        panel.hidden = !colsOpen || !columns.length; colsBtn.hidden = !columns.length;
        if (colsOpen && columns.length && !counted) { counted = true; count(columns, SAMPLE_ROWS); }   // sized up on the first rows, once the list is looked at
      }
      colsBtn.addEventListener('click', () => { colsOpen = !colsOpen; paintPanel(); paintHead(); });
      function paintHead() {
        title.textContent = what();
        const n = ticked().length;
        colsBtn.textContent = `${colsOpen ? '▾' : '▸'} Columns · ${n} of ${columns.length} used`;
        usedNote.textContent = counts && !counts.sample ? `${Number(counts.rows).toLocaleString()} rows` : '';
        const c = toCount().length;
        countBtn.textContent = counts && !counts.sample ? 'Count again' : 'Count whole table';
        countBtn.title = `Counts the different values of ${c === columns.length ? 'all ' + c : c} column${c === 1 ? '' : 's'} in the whole table, not only in its first rows. On a large table this takes a moment. Search first to count only some columns.`;
        countBtn.hidden = !columns.length;
      }
      function paintColumns() {
        const list = visible();
        grid.replaceChildren(h('div', { class: 'dt-colhead' }, h('span', {}, 'Use'), h('span', {}, 'Column'), h('span', {}, 'Examples'), h('span', {}, 'Distinct values'), h('span', {}, 'Becomes'), h('span', {}, 'As')),
          ...list.map(c => {
            const st = colState.get(c) || {};
            const role = isKey(c) ? 'key' : c === label.value ? 'name' : '';
            // the key and the name column are always read: their tick is set and cannot be taken away here
            const use = h('input', { type: 'checkbox', title: role ? `Always read: it is the ${role} column. Choose another ${role} column above to change that.` : 'Load this column' });
            use.checked = !!st.use || !!role; use.disabled = !!role;
            const prop = text(st.property ? shown(st.property) : st.raw || '', { placeholder: role ? 'optional: a property' : 'pick a property', title: role ? `The ${role} column is read anyway. Pick a property here to keep its value as that property too.` : '' });
            const kind = select([['value', 'a value'], ['link', 'a link to another term']], st.kind || 'value');
            const tpl = text(st.template || '', { placeholder: 'https://example.org/Other/{key}', title: 'Where the linked terms live. {key} is replaced by the value of this column.' });
            const row = h('div', { class: 'dt-col' + (st.suggested ? ' sug' : '') + (st.use || role ? ' used' : '') + (role ? ' role' : '') });
            const write = () => {
              const iri = toIri(props, prop.value);
              const wanted = role ? !!prop.value.trim() : use.checked;      // for the key and name column, a property is what makes it a column to load as well
              if (!prop.value.trim() && !wanted) colState.delete(c);
              else colState.set(c, { column: c, use: wanted, property: iri || '', kind: kind.value, template: tpl.value.trim(), raw: prop.value });
              tpl.hidden = kind.value !== 'link' || !prop.value.trim();
              row.classList.toggle('used', use.checked); row.classList.remove('sug');
              paintHead();
            };
            use.addEventListener('change', () => { write(); if (use.checked && !prop.value.trim()) prop.focus(); });
            prop.addEventListener('input', () => {                       // picking an object property switches to "link" and fills where its targets live
              const iri = toIri(props, prop.value), node = iri && S.nodes.get(iri);
              if (node && (node.types || []).some(t => t.endsWith('#ObjectProperty'))) {
                kind.value = 'link';
                const range = (S.edges.find(e => e.from === iri && e.pred === RANGE) || {}).to;
                if (range && !tpl.value) tpl.value = targetTemplate(range);
              }
              if (!role) use.checked = !!prop.value.trim();              // naming a property means the column is wanted
              write();
            });
            [kind, tpl].forEach(el => el.addEventListener('input', write));
            tpl.hidden = kind.value !== 'link' || !st.property;
            const d = counts && counts.counts[c] != null ? counts.counts[c] : null, card = cardinality(d, counts && counts.rows);
            return (row.append(h('span', { class: 'dt-use' }, use),
              h('span', { class: 'dt-cn' }, h('code', { title: c }, c), role ? h('span', { class: 'dt-role' }, role) : null),
              h('span', { class: 'dt-ex', title: examples(c) }, examples(c)),
              h('span', { class: 'dt-card' }, d == null ? h('span', { class: 'dt-muted' }, '–') : [h('span', { class: 'n' }, (counts.approx ? '≈ ' : '') + Number(d).toLocaleString()), h('span', { class: 'dt-cardtag ' + card.cls, title: card.tip }, card.word)]),
              R.combo ? R.combo(prop, () => names('property')) : prop, h('span', { class: 'dt-as' }, kind, tpl)), row);
          }),
          ...(columns.length && !list.length ? [h('p', { class: 'dt-empty' }, onlyUsed.checked && !filter.value.trim() ? 'No column is used yet. Untick “Only used” to see them all.' : 'No column matches.')] : []));
        paintHead();
      }
      async function loadColumns(first) {
        err.textContent = ''; out.replaceChildren(); counts = null; countRun++; countNote.textContent = '';
        const s = sourceOf();
        const q = usesQuery() ? query.value.trim() : '';
        readQuery = q;
        paintStale();
        if ((!q && !table.value) || (usesQuery() && !q)) { columns = []; rows = []; keyPick.sync(); labelPick.sync(); paintKeys(); paintColumns(); paintPanel(); return; }
        grid.replaceChildren(h('p', { class: 'dt-empty' }, 'Reading the columns…'));
        try {
          const r = await api(`/api/data/sources/${s.id}/preview?` + (q ? 'query=' + encodeURIComponent(q) : 'table=' + encodeURIComponent(table.value)));
          columns = r.columns; rows = r.rows;
        } catch (e) { err.textContent = e.message; columns = []; rows = []; }
        const opts = columns.map(c => [c, c]);
        const keep = (sel, extra, want) => { sel.replaceChildren(...[...extra, ...opts].map(([v, l]) => h('option', { value: v }, l))); sel.value = columns.includes(want) ? want : extra.length ? '' : (columns[0] || ''); };
        // a choice made for this table is kept; another table of the same mapping starts from the key the first one uses
        const had = c => (columns.includes(c) ? c : '');
        const other = inputs.find(x => x !== self && x.keyValue());
        keep(key, [], first && init ? init.key : had(key.value) || (other && had(other.keyValue())) || columns.find(c => /(^|_)(id|key|code|number|no|nr|sku)$/i.test(c)));
        keep(label, [['', '(none)']], first && init ? init.label : had(label.value) || '');   // no name column is guessed: a wrong one would give every instance a wrong name
        if (!(first && init)) for (const c of columns) if (!colState.has(c) && c !== key.value && c !== label.value) { const sug = suggest(c); if (sug) colState.set(c, sug); }
        onlyUsed.checked = false; counted = false;
        keyPick.sync(); labelPick.sync(); paintKeys();
        paintColumns(); paintPanel();
      }
      let countRun = 0;
      async function count(cols, sample) {
        const run = ++countRun, s = sourceOf(), t = usesQuery() ? null : table.value, q = usesQuery() ? query.value.trim() : null;
        countBtn.disabled = !sample; countNote.className = 'dt-muted';
        countNote.textContent = sample ? 'Counting different values…' : `Counting ${cols.length} column${cols.length === 1 ? '' : 's'} in the whole table…`;
        try {
          const r = await send(`/api/data/sources/${s.id}/profile`, 'POST', { table: t, query: q, columns: cols, sample: sample || null });
          if (run !== countRun) return;                          // another table was chosen, or another count started, meanwhile
          // counts of the whole table replace those of the first rows; the two are never mixed
          counts = { rows: r.rows, approx: r.approx, sample: r.sample, counts: counts && !counts.sample === !r.sample ? { ...counts.counts, ...r.counts } : r.counts };
          countNote.textContent = r.sample ? `Counted in the first ${Number(r.sample).toLocaleString()} rows.` : 'Counted in the whole table' + (r.approx ? ' (≈ estimates)' : '') + '.';
        } catch (e) { if (run !== countRun) return; countNote.className = 'dt-bad'; countNote.textContent = 'Could not count: ' + e.message; }
        countBtn.disabled = false; paintColumns();
      }
      function fillTables(first) {
        paintQuery();
        if (tablesError) { table.replaceChildren(h('option', { value: '' }, '(could not be listed)')); tableBox.placeholder = 'The tables could not be listed'; return loadColumns(first); }
        const keepTable = first && init && init.table ? init.table : table.value;
        // all tables in one schema: the schema is left out of the label, so typing the first letters of a table jumps to it
        const lead = tables.length && tables[0].name.includes('.') ? tables[0].name.split('.')[0] + '.' : '';
        const cut = lead && tables.every(t => t.name.startsWith(lead)) ? lead.length : 0;
        // no table is chosen for you: choosing one reads its first rows, and that is the user's call
        table.replaceChildren(h('option', { value: '' }, `Choose a table (${tables.length.toLocaleString()})…`),
          ...tables.map(t => h('option', { value: t.name }, t.name.slice(cut) + (t.rows != null ? `  (${Number(t.rows).toLocaleString()} rows)` : ''))));
        table.value = tables.some(t => t.name === keepTable) ? keepTable : tables.length === 1 ? tables[0].name : '';
        tableCut = cut;
        tableBox.value = table.value ? shortName(table.value) : '';
        tableBox.placeholder = `Type to search ${tables.length.toLocaleString()} table${tables.length === 1 ? '' : 's'}`;
        return loadColumns(first);
      }
      countBtn.addEventListener('click', () => { const cols = toCount(); if (cols.length) count(cols, 0); });
      useQuery.addEventListener('change', () => { paintQuery(); colState = new Map(); loadColumns(false); });
      query.addEventListener('input', paintStale);
      query.addEventListener('change', () => { if (stale()) { colState = new Map(); loadColumns(false); } });
      query.addEventListener('keydown', e => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); colState = new Map(); loadColumns(false); } });
      table.addEventListener('change', () => { colState = new Map(); loadColumns(false); });
      key.addEventListener('change', () => { paintKeys(); paintColumns(); });
      label.addEventListener('change', paintColumns);
      filter.addEventListener('input', paintColumns);
      onlyUsed.addEventListener('change', paintColumns);
      const remove = h('button', { class: 'btn', type: 'button', title: 'Leave this table out of the mapping' }, 'Remove table');
      remove.addEventListener('click', () => { inputs = inputs.filter(x => x !== self); paintCards(); });
      panel.append(h('div', { class: 'dt-colbar' }, filter, h('label', { class: 'dt-check' }, onlyUsed, ' Only used'), h('span', { class: 'dt-acts' }, countNote, countBtn)), grid);
      const el = h('div', { class: 'dt-input' },
        h('div', { class: 'dt-inhead' }, title, usedNote, h('span', { class: 'dt-acts' }, queryRow, remove)),
        h('div', { class: 'row three' }, field('Table', R.combo ? R.combo(tableBox, () => tables.map(t => shortName(t.name))) : table),
          h('label', { title: 'The column that identifies an instance' }, 'Key column', keyPick.el), h('label', { title: 'Shown as the name of each instance' }, 'Name column (optional)', labelPick.el)),
        moreKeys,
        queryBox,
        h('div', { class: 'dt-bar' }, colsBtn),
        panel);
      const self = {
        el, remove, fillTables, stale, keyValue: () => key.value,
        reread: () => { colState = new Map(); return loadColumns(false); },
        // more instances than is usual for a list of values: said before it is loaded
        large: () => (counts && !counts.sample && counts.counts[key.value] > MANY_INSTANCES ? `${what()}: the key column ${key.value} has about ${Number(counts.counts[key.value]).toLocaleString()} different values` : ''),
        collect() {
          const cols = [];
          if (!key.value) throw new Error(`${what()}: choose the key column.`);
          for (const [c, st] of colState) {
            if (!columns.includes(c) || !st.use) continue;
            if (!st.property) throw new Error(`${what()}, column ${c}: pick the property from the list, or untick the column to leave it out.`);
            cols.push({ column: c, property: st.property, kind: st.kind || 'value', template: st.template || '' });
          }
          const q = usesQuery() ? query.value.trim() : '';
          return { table: q ? '' : table.value, query: q, key: key.value, keys: [key.value, ...extraKeys.filter(k => k !== key.value)], label: label.value, columns: cols };
        },
      };
      return self;
    }
    const addBtn = h('button', { class: 'btn', type: 'button', title: 'The same class can be filled from several tables: each names its own key column, and the same key is the same instance' }, '+ Add another table');
    function paintCards() {
      inputs.forEach(x => { x.remove.hidden = inputs.length < 2; });
      cards.replaceChildren(...inputs.map(x => x.el));
    }
    addBtn.addEventListener('click', () => { const x = makeInput(null); inputs.push(x); paintCards(); x.fillTables(false); x.el.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); });
    async function loadTables(first) {
      const s = sourceOf();
      tables = []; tablesError = '';
      try { ({ tables } = await api(`/api/data/sources/${s.id}/tables`)); } catch (e) { tablesError = e.message; err.textContent = e.message; }
      for (const x of inputs) await x.fillTables(first);
    }
    src.addEventListener('change', () => { inputs = [makeInput(null)]; paintCards(); loadTables(false); });
    cls.addEventListener('change', () => { const iri = toIri(classes, cls.value); if (iri && (!template.value || template.dataset.auto === '1')) { template.value = targetTemplate(iri); template.dataset.auto = '1'; } });
    template.addEventListener('input', () => { template.dataset.auto = ''; });
    if (!m && forClass) { template.value = targetTemplate(forClass); template.dataset.auto = '1'; }
    function collect() {
      const classIri = toIri(classes, cls.value);
      if (!classIri) throw new Error('Pick the class from the list.');
      return { name: m ? m.name : '', source: sourceOf().id, class: classIri, template: template.value.trim(), inputs: inputs.map(x => x.collect()) };
    }
    const act = (labelText, primary, run) => {
      const b = h('button', { class: 'btn' + (primary ? ' primary' : ''), type: 'button' }, labelText);
      b.addEventListener('click', async () => {
        err.textContent = ''; b.disabled = true;
        try {
          const old = inputs.filter(x => x.stale());
          if (old.length) { for (const x of old) await x.reread(); throw new Error('A query changed, so its columns were read again. Check the mapping below, then press the button once more.'); }
          await run(collect(), b);
        } catch (e) { err.textContent = e.message; }
        b.disabled = false;
      });
      return b;
    };
    const store = async (mapping, thenLoad) => {
      const saved = await send(m ? '/api/data/mappings/' + m.id : '/api/data/mappings', m ? 'PUT' : 'POST', { mapping });
      if (thenLoad) {
        const r = await send(`/api/data/mappings/${saved.id}/load`, 'POST');
        toast(`Loaded ${plural(r.lastLoad.written, 'instance')} of ${displayName(saved.class)} into the graph engine.`);
      } else toast('Saved the mapping. Nothing is loaded until you press Load.');
      await refreshSummary(); open('mappings');
    };
    inputs = (m ? (m.inputs && m.inputs.length ? m.inputs : [m]) : [null]).map(makeInput);
    frame([h('h3', { class: 'dt-h' }, m ? 'Edit mapping' : 'New mapping'),
      h('div', { class: 'row' }, field('Data source', src), field('Each row becomes a', R.combo ? R.combo(cls, () => names('class')) : cls)),
      field('Address of each instance', template, '{key} is replaced by the key. Keep it stable.'),
      h('div', { class: 'dt-h2', title: 'Tick the columns to load and pick a property for each. Only distinct values are pulled. Best columns for master data come first.' }, 'Tables'),
      cards, h('div', { class: 'dt-bar' }, addBtn),
      out, err,
      h('div', { class: 'dt-bar dt-foot' }, h('button', { class: 'btn', type: 'button', onclick: () => open('mappings') }, 'Back'),
        h('span', { class: 'dt-acts' },
          act('Preview', false, async mapping => {
            const r = await send('/api/data/mappings/preview', 'POST', { mapping }), st = r.stats;
            out.replaceChildren(h('div', { class: 'dt-h2' }, 'Preview of the first rows'),
              h('p', { class: 'chg-note' }, `${plural(st.rows, 'different row')} read` + (r.tables.length > 1 ? ` from ${readsOf(r.tables)}` : '') + `: ${plural(st.written, 'instance')}, ${plural(st.statements, 'statement')}.`
                + (st.noKey ? ` ${plural(st.noKey, 'row')} without a key left out.` : '') + (st.duplicates ? ` ${plural(st.duplicates, 'repeated key')}: their values go to the same instance.` : '')),
              h('pre', { class: 'dt-nt' }, r.statements.slice(0, 40).join('\n')));
          }),
          act('Save', false, mapping => store(mapping, false)),
          act('Save and load', true, async (mapping, b) => {
            const big = inputs.map(x => x.large()).filter(Boolean);
            if (big.length && b.dataset.sure !== '1') { b.dataset.sure = '1'; throw new Error(big.join('; ') + '. That many instances would be loaded. Press Save and load once more to do it anyway.'); }
            await store(mapping, true);
          })))]);
    body.classList.add('editing');                 // the form gets the whole dialog: no heading, intro or second Close
    paintCards();
    await loadTables(true);
  }
  R.hasData = () => Object.keys(summary.counts).length > 0;
  R.mapClass = iri => { tab = 'mappings'; reveal(); editMapping(null, iri); };

  // ---------- instances read back from the engine ----------
  const iDlg = h('dialog', { class: 'ontodesk wide' });
  document.body.append(iDlg);
  const valueText = o => (o.type === 'literal' ? o.value : (S && S.nodes.has(o.value) ? displayName(o.value) : o.value));
  // One instance: said plainly that it comes from a data source and is not in the file, then what is known of it.
  // a property's short name, also for the common vocabularies when the open file does not declare their prefix
  const COMMON_NS = { rdf: 'http://www.w3.org/1999/02/22-rdf-syntax-ns#', rdfs: 'http://www.w3.org/2000/01/rdf-schema#', owl: 'http://www.w3.org/2002/07/owl#',
    xsd: 'http://www.w3.org/2001/XMLSchema#', skos: 'http://www.w3.org/2004/02/skos/core#' };
  function shortName(iri) {
    if (S && S.nodes.has(iri)) return S.nodes.get(iri).display;
    let best = null;
    for (const [pfx, ns] of Object.entries({ ...COMMON_NS, ...(S ? S.prefixes : {}) })) if (ns && iri.startsWith(ns) && iri.length > ns.length && (!best || ns.length > best[1].length)) best = [pfx, ns];
    return best ? best[0] + ':' + iri.slice(best[1].length) : iri;
  }
  const FACT_WORDS = { 'http://www.w3.org/1999/02/22-rdf-syntax-ns#type': 'is a', 'http://www.w3.org/2000/01/rdf-schema#label': 'name' };
  async function showInstance(iri, back) {
    const key = decodeURIComponent(iri.replace(/^.*\//, ''));
    const badge = () => h('span', { class: 'dt-badge' }, 'From a data source');
    const foot = () => h('div', { class: 'foot' }, back ? h('button', { class: 'btn', type: 'button', onclick: back }, 'Back') : null, h('button', { class: 'btn', type: 'button', onclick: () => iDlg.close() }, 'Close'));
    const box = h('div', { class: 'body' }, badge(), h('h2', {}, key), h('p', { class: 'chg-note' }, 'Loading…'));
    iDlg.replaceChildren(box);
    if (!iDlg.open) iDlg.showModal();
    try {
      const r = await api('/api/data/instance?iri=' + encodeURIComponent(iri));
      const name = (r.statements.find(s => FACT_WORDS[s.p] === 'name') || { o: {} }).o.value;
      const from = r.origin.length
        ? r.origin.map(o => h('p', { class: 'dt-origin' }, 'Row ', h('code', {}, key), ' of ', h('code', {}, o.table), ' in ', h('strong', {}, o.source),
            o.loaded ? [' · loaded ', h('span', { title: fmtDate(o.loaded) }, ago(o.loaded))] : null))
        : [h('p', { class: 'dt-origin' }, 'Loaded by a mapping that no longer exists.')];
      box.replaceChildren(...[badge(), h('h2', {}, key), name && name !== key ? h('p', { class: 'dt-iname' }, name) : null,
        h('div', { class: 'dt-from' }, from,
          h('p', { class: 'dt-origin dt-muted' }, 'Not written in the ontology file. It is a copy held in the graph engine: change it in the source, then press Refresh.')),
        h('div', { class: 'dt-h2' }, 'What is known about it'),
        h('div', { class: 'dt-facts' }, r.statements.map(s => [
          h('span', { class: 'dt-fk', title: s.p }, FACT_WORDS[s.p] ? [h('span', { class: 'w' }, FACT_WORDS[s.p]), ' ', h('code', {}, shortName(s.p))] : h('code', {}, shortName(s.p))),
          s.o.type === 'uri' && !(S && S.nodes.has(s.o.value)) ? h('button', { class: 'more', type: 'button', title: s.o.value, onclick: () => showInstance(s.o.value, () => showInstance(iri, back)) }, decodeURIComponent(s.o.value.replace(/^.*\//, '')))
            : h('span', { title: s.o.datatype || '' }, valueText(s.o))])),
        h('p', { class: 'dt-addr', title: 'Its address in the graph' }, iri),
        foot()].filter(Boolean));
    } catch (err) { box.replaceChildren(badge(), h('h2', {}, key), h('p', { class: 'err' }, err.message), foot()); }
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

  // ---------- what a class shows about its data ----------
  // Only the instances that were pulled for it. Everything about mappings (which table, refresh, remove, export)
  // is in one place for all classes: Data, in the top bar.
  const LISTED = 8;
  R.hooks.details.push((d, el) => {
    if (!d || d.kind !== 'class' || !d.id || d.id.startsWith('_:')) return;
    const n = summary.counts[d.id] || 0;
    if (!n) return;
    const list = h('div', { class: 'dt-chips' }, h('span', { class: 'hint' }, 'Loading…'));
    const sec = sectionBox('Instances from data', n, [list], { key: 'data' });
    const before = el.querySelector('[data-sec="usedby"]');
    if (before) before.before(sec); else el.append(sec);
    api(`/api/data/instances?class=${encodeURIComponent(d.id)}&limit=${LISTED}`).then(r => {
      if (!list.isConnected) return;               // another term was selected meanwhile
      list.replaceChildren(...r.items.map(i => {
        const key = decodeURIComponent(i.iri.replace(/^.*\//, ''));
        return h('button', { class: 'chip dt-chip', type: 'button', title: [key, i.label, i.iri].filter(Boolean).join('\n'), onclick: () => (S && S.nodes.has(i.iri) ? selectNode(i.iri, { focus: true }) : showInstance(i.iri)) },
          h('span', { class: 'sw dot data' }), h('span', { class: 't' }, key), i.label && i.label !== key ? h('span', { class: 'dt-chip-name' }, i.label) : null);
      }), r.total > r.items.length ? h('button', { class: 'more', type: 'button', onclick: () => showInstances(d.id) }, `show all ${r.total.toLocaleString()}`) : null);
    }).catch(err => { if (list.isConnected) list.replaceChildren(h('span', { class: 'hint dt-bad' }, err.message)); });
    drawInstances(d.id, n);
  });

  // ---------- instances from the engine, drawn around their class ----------
  // They are not in the file, so they are not part of the graph that was loaded. While their class is selected,
  // the first ones are drawn around it with a dashed outline (as are the values of a term), and go away again
  // with the selection. Clicking one opens it.
  const DRAWN = 24;
  const BLUE = '#6C8EF5';
  async function drawInstances(classIri, total) {
    if (!S || !network || !nodesDS || !nodesDS.get(classIri)) return;
    const view = S;
    let r;
    try { r = await api(`/api/data/instances?class=${encodeURIComponent(classIri)}&limit=${DRAWN}`); } catch (_) { return; }
    // only if that class is still the selected one, and nothing was drawn for it meanwhile
    if (S !== view || !S.selected || S.selected.key !== classIri || !nodesDS.get(classIri) || S.sat.some(id => String(id).startsWith('lit:data:'))) return;
    if (r.items.some(i => S.nodes.has(i.iri))) return;      // the data file is open too: these instances are in the graph already
    const pos = network.getPositions([classIri])[classIri] || { x: 0, y: 0 };
    // the key first (it is what identifies the instance), its name under it when that says more
    const cut = (t, n) => (t.length > n ? t.slice(0, n - 1) + '…' : t);
    const items = r.items.map(i => {
      const key = decodeURIComponent(i.iri.replace(/^.*\//, ''));
      const name = i.label && i.label !== key ? i.label : '';
      return { id: 'lit:data:' + i.iri, label: cut(key, 30) + (name ? '\n' + cut(name, 34) : ''), title: [key, name, i.iri, 'From the graph engine, not in the file. Click to open.'].filter(Boolean).join('\n') };
    });
    if (total > r.items.length) items.push({ id: 'lit:data:more:' + classIri, label: `+${(total - r.items.length).toLocaleString()} more`, title: 'Show all instances', more: true });
    // drawn like the instances written in the file (same size, the colour of their class), but with a dashed
    // outline and a lighter fill: they live in the graph engine
    // the colour of every other individual: what sets these apart is the dashed outline and the lighter fill
    const col = typeof colorOf === 'function' ? colorOf({ kind: 'individual', primaryType: classIri }) : BLUE;
    const fill = typeof rgba === 'function' ? rgba(col, 0.38) : T.canvas;
    const draw = () => items.forEach((it, i) => {
      const a = (i / items.length) * Math.PI * 2 - Math.PI / 2 + 0.35, radius = 270 + (i % 2) * 80;
      nodesDS.add({ id: it.id, label: it.label, title: it.title, shape: it.more ? 'box' : 'dot', size: 12, margin: 5,
        x: pos.x + Math.cos(a) * radius, y: pos.y + Math.sin(a) * radius, borderWidth: 2, shapeProperties: { borderDashes: [5, 3] },
        color: { background: it.more ? T.canvas : fill, border: col, highlight: { background: fill, border: col }, hover: { background: fill, border: col } },
        font: { color: T.ink, size: 11, face: 'Inter, system-ui, sans-serif', strokeWidth: 3, strokeColor: T.canvas } });
      edgesDS.add({ id: 'le:data:' + i, from: it.id, to: classIri, label: it.more ? '' : 'type', dashes: [2, 4], width: 1.2, length: 220,
        color: { color: col, highlight: col, hover: col, inherit: false, opacity: 0.8 }, arrows: { to: { enabled: !it.more, scaleFactor: 0.45 } },
        font: { size: 9, color: T.muted, strokeWidth: 3, strokeColor: T.canvas, face: 'Inter, system-ui, sans-serif' } });
      S.sat.push(it.id); S.satE.push('le:data:' + i);
    });
    if (typeof quietDraw === 'function') quietDraw(draw); else draw();
  }
  // a click on such a node (static/graph.js sends it here)
  R.openDataNode = id => {
    const rest = id.slice('lit:data:'.length);
    if (rest.startsWith('more:')) showInstances(rest.slice(5)); else showInstance(rest);
  };
  // the open files changed: the lists that are sorted by file are drawn again (not a form or a table that is being looked at)
  const follow = () => { if (visible() && (tab === 'mappings' || tab === 'loaded') && (body.querySelector('.dt-byfile') || body.querySelector(':scope > .dt-empty'))) open(tab); };
  R.hooks.view.push(() => { refreshSummary(); follow(); });
  R.hooks.close.push(() => setTimeout(follow, 0));

  // ---------- Quality, Shapes part: the loaded instances checked against the shapes of the open files ----------
  R.hooks.quality.push(async (qd, ui) => {
    if (!qd.shapes) return;                        // whether anything is loaded is for the answer to say: the page may not know yet
    const view = S, box = ui.loaded;
    const head = n => h('div', { class: 'q-gh' }, h('span', {}, 'In loaded data'), h('span', { class: 'ct' }, n));
    box.hidden = false; box.replaceChildren(head('…'), h('p', { class: 'q-empty' }, 'Checking…'));
    try {
      const r = await api('/api/data/shacl?files=' + S.fileIds.join(','));
      if (S !== view || !box.isConnected) return;
      if (!r.instances) { box.replaceChildren(head('–'), h('p', { class: 'q-empty' }, 'No data is loaded.')); return; }
      box.replaceChildren(...[head(r.count ? r.count.toLocaleString() : '✓'),
        h('p', { class: 'q-desc' }, `${plural(r.instances, 'loaded instance')} checked by ${r.by}.` + (r.count ? '' : ' None breaks a shape.')),
        ...r.items.map(i => ui.row(i.severity, h('button', { class: 'chip dt-chip', type: 'button', title: i.iri, onclick: () => showInstance(i.iri) },
          h('span', { class: 'sw dot data' }), h('span', { class: 't' }, decodeURIComponent(i.iri.replace(/^.*\//, '')))), i.message)),
        r.count > r.items.length ? h('p', { class: 'q-desc q-more' }, `Showing the first ${r.items.length} of ${r.count.toLocaleString()}. Download has them all.`) : null].filter(Boolean));
      ui.setLoaded(r.count, r.items.some(i => i.severity === 'error') ? 'error' : 'warning');
    } catch (err) { if (box.isConnected) box.replaceChildren(head('!'), h('p', { class: 'q-empty dt-bad' }, err.message)); }
  });

  // ---------- an R2RML file was opened like any other file: offer to make mappings of it ----------
  const RR = 'http://www.w3.org/ns/r2rml#';
  // each version of a file is offered once, also across reloads; after that, Import R2RML… is the way
  const OFFERED = 'ontodesk.r2rmlOffered';
  const offered = { has: k => { try { return (JSON.parse(localStorage.getItem(OFFERED)) || []).includes(k); } catch (_) { return false; } },
    add: k => { try { const all = JSON.parse(localStorage.getItem(OFFERED)) || []; localStorage.setItem(OFFERED, JSON.stringify([...all, k].slice(-200))); } catch (_) { /* no storage: it is offered again */ } } };
  R.hooks.view.push(async view => {
    if (!view || visible()) return;
    const looksLikeMappings = [...view.nodes.values()].some(n => (n.types || []).includes(RR + 'TriplesMap')) || view.edges.some(e => e.pred === RR + 'logicalTable');
    if (!looksLikeMappings) return;
    for (const f of view.files) {
      const key = f.id + ':' + (f.rev || '');
      if (offered.has(key)) continue;
      offered.add(key);
      try {
        const found = await api('/api/data/mappings/r2rml/check?file=' + encodeURIComponent(f.id));
        if (found.mappings && S === view && !visible()) { tab = 'mappings'; reveal(); await importR2rml(found); return; }
      } catch (_) { /* not readable as mappings: it stays an ordinary file */ }
    }
  });

  $('#dataBtn').addEventListener('click', () => open());
  // the stages of the app show this window: each on the tab it was on last
  const lastTab = { map: 'mappings', data: 'loaded' };
  R.dataStage = stage => { if (STAGE_OF[tab] !== stage) tab = lastTab[stage]; else lastTab[stage] = tab; return open(tab); };
  R.hooks.stage && R.hooks.stage.push(stage => { if (STAGE_OF[tab] && STAGE_OF[tab] !== stage && (stage === 'map' || stage === 'data')) lastTab[STAGE_OF[tab]] = tab; });
}

if (window.OntoDesk && window.OntoDesk.ready) start(); else document.addEventListener('ontodesk-ready', start, { once: true });
})();
