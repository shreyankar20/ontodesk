/* The assistant: a language model on this computer (or at an address the user gives) that the app can ask.
   This file holds its switch and settings. It is off until switched on, and nothing it proposes is applied
   without the user's yes. */
(function () {
'use strict';

function startAssistant() {
  const R = window.OntoDesk;
  const send = (path, method, body) => api(path, { method, headers: { 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined });
  const btn = $('#assistBtn');
  const body = h('div', { class: 'body' });
  const dlg = h('dialog', { class: 'ontodesk wide as-dlg' }, body);
  document.body.append(dlg);
  dlg.addEventListener('cancel', e => { e.preventDefault(); dlg.close(); });
  let st = null, timer = null;
  const field = (label, control, hint) => h('label', {}, label, control, hint ? h('span', { class: 'dt-hint' }, hint) : null);
  const text = (value, attrs = {}) => h('input', { type: 'text', autocomplete: 'off', spellcheck: 'false', value: value == null ? '' : String(value), ...attrs });

  async function refresh() {
    try { st = await api('/api/assistant'); } catch (_) { st = null; }
    paintButton();
    return st;
  }
  const ready = () => !!(st && st.settings.mode !== 'off' && st.settings.model && st.reachable);
  function paintButton() {
    const on = st && st.settings.mode !== 'off';
    btn.classList.toggle('on', ready());
    btn.classList.toggle('warn', !!on && !ready());
    btn.title = !st ? 'The assistant' : !on ? 'The assistant is off. Click to switch it on.' : ready() ? `The assistant is on: ${st.settings.model}` : 'The assistant is on, but not ready. Click to see why.';
  }
  R.assistant = { ready, refresh, open: () => open(), state: () => st };

  function paint(error, note) {
    const s = st.settings, c = st.computer;
    let mode = s.mode;
    const seg = h('div', { class: 'as-seg', role: 'group', 'aria-label': 'Assistant' }, [['off', 'Off'], ['local', 'On this computer'], ['other', 'Other address']].map(([k, l]) =>
      h('button', { type: 'button', 'aria-pressed': String(k === mode), onclick: async () => { if (k === mode) return; await save({ mode: k, url: k === 'other' ? (s.mode === 'other' ? s.url : '') : '' }); } }, l)));
    const comp = c.memoryGb == null ? c.advice
      : `This computer: ${c.memoryGb} GB of memory, ${c.graphics ? c.graphics.name + (c.graphics.memoryGb ? ` (${c.graphics.memoryGb} GB)` : '') : 'no graphics card a model can use'}. ${c.advice}` + (c.slow ? ' Without a graphics card, answers take longer: about a minute for a sheet.' : '');
    const parts = [h('h2', {}, 'Assistant'),
      h('p', { class: 'chg-note' }, 'A language model that reads files for terms and drafts definitions. It only suggests: nothing is added until you accept it. Off, the app works fully without it.'),
      seg];
    if (mode !== 'off') {
      const url = text(s.url, { placeholder: mode === 'local' ? st.localUrl : 'https://…/v1' });
      const key = h('input', { type: 'password', autocomplete: 'off', placeholder: s.hasKey ? 'saved; leave empty to keep it' : 'if the service needs one' });
      const fits = m => (m.sizeGb == null ? '' : ` · ${m.sizeGb} GB` + (m.fits ? '' : ' · too large for this computer'));
      const model = st.models.length ? h('select', {}, [h('option', { value: '' }, 'Choose a model…'), ...st.models.map(m => h('option', { value: m.name }, m.name + fits(m)))]) : text(s.model, { placeholder: 'name of the model' });
      model.value = s.model || '';
      const saveBtn = h('button', { class: 'btn primary', type: 'button', onclick: () => save({ mode, url: url.value, model: model.value, key: key.value || null }) }, 'Save');
      const testBtn = h('button', { class: 'btn', type: 'button' }, 'Test');
      testBtn.addEventListener('click', async () => {
        testBtn.disabled = true; testBtn.textContent = 'Asking the model…';
        try { await send('/api/assistant', 'PUT', { mode, url: url.value, model: model.value, key: key.value || null }); const r = await send('/api/assistant/test', 'POST'); await refresh(); paint(null, `The model ${r.model} answered.`); }
        catch (err) { await refresh(); paint(err.message); }
      });
      parts.push(mode === 'local' ? h('p', { class: 'as-comp' }, comp) : null,
        st.reachable === false ? h('p', { class: 'err' }, st.error) : null,
        h('div', { class: 'row' }, field(mode === 'local' ? 'Address of the model service' : 'Address (a service that speaks the OpenAI chat format)', url, mode === 'local' && c.inDocker ? 'In Docker, the model service is another container or another computer: give its address.' : null),
          mode === 'other' ? field('Key', key) : null),
        field('Model', model, st.reachable && !st.models.length ? 'The service has no model yet. Download one below.' : null));
      if (mode === 'local') {
        const name = text('', { placeholder: 'for example llama3.1:8b' });
        const p = st.pull;
        const pct = p.total ? Math.round(100 * p.done / p.total) : 0;
        const get = h('button', { class: 'btn', type: 'button', disabled: p.running ? '' : null, onclick: async () => { try { await send('/api/assistant/pull', 'POST', { model: name.value }); await refresh(); paint(); watch(); } catch (err) { paint(err.message); } } }, 'Download');
        parts.push(h('div', { class: 'as-pull' }, field('Get another model (the model service downloads it; several GB)', name), get),
          p.running ? h('div', { class: 'as-progress' }, h('span', { style: `width:${pct}%` })) : null,
          p.running ? h('p', { class: 'dt-muted' }, `Downloading ${p.model}: ${p.status}${p.total ? ` · ${pct}%` : ''}`) : p.error ? h('p', { class: 'err' }, `${p.model}: ${p.error}`) : null);
      }
      const ctx = h('textarea', { rows: '4', spellcheck: 'true', placeholder: 'For example: We are a public library network. ILL means interlibrary loan. A branch is a lending location.' }, st.context);
      const ctxBtn = h('button', { class: 'btn', type: 'button', onclick: async () => { try { await send('/api/assistant/context', 'PUT', { text: ctx.value }); toast('Saved the note.'); await refresh(); } catch (err) { paint(err.message); } } }, 'Save note');
      parts.push(field('About your organisation (given to the model with every question; kept in this workspace)', ctx, 'A few sentences and your abbreviations. This is what keeps the model from guessing.'),
        error ? h('p', { class: 'err' }, error) : null, note ? h('p', { class: 'dt-ok' }, note) : null,
        h('div', { class: 'foot' }, h('span', { class: 'left' }, ctxBtn), h('button', { class: 'btn', type: 'button', onclick: () => dlg.close() }, 'Close'), testBtn, saveBtn));
    } else {
      parts.push(h('p', { class: 'as-comp' }, comp), error ? h('p', { class: 'err' }, error) : null,
        h('div', { class: 'foot' }, h('button', { class: 'btn', type: 'button', onclick: () => dlg.close() }, 'Close')));
    }
    body.replaceChildren(...parts.filter(Boolean));
  }
  async function save(change) {
    try { st = await send('/api/assistant', 'PUT', change); paintButton(); paint(null, change.model ? 'Saved.' : null); if (R.refreshShell) R.refreshShell(); }
    catch (err) { await refresh(); paint(err.message); }
  }
  function watch() {
    clearInterval(timer);
    timer = setInterval(async () => { if (!dlg.open) { clearInterval(timer); return; } await refresh(); paint(); if (!st.pull.running) clearInterval(timer); }, 1500);
  }
  async function open() {
    body.replaceChildren(h('h2', {}, 'Assistant'), h('p', { class: 'chg-note' }, 'Loading…'));
    if (!dlg.open) dlg.showModal();
    await refresh();
    if (!st) { body.replaceChildren(h('h2', {}, 'Assistant'), h('p', { class: 'err' }, 'The settings could not be read.'), h('div', { class: 'foot' }, h('button', { class: 'btn', type: 'button', onclick: () => dlg.close() }, 'Close'))); return; }
    paint();
    if (st.pull.running) watch();
  }
  btn.addEventListener('click', open);
  refresh();
}

if (window.OntoDesk && window.OntoDesk.ready) startAssistant(); else document.addEventListener('ontodesk-ready', startAssistant, { once: true });
})();
