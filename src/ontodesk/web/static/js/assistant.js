/* The assistant: a language model on this computer, or at a service the user chooses, that the app can ask.
   This file holds its switch and settings. It is off until switched on, and nothing it proposes is applied
   without the user's yes. */
(function () {
'use strict';

function startAssistant() {
  const R = window.OntoDesk;
  const put = (el, ...kids) => el.replaceChildren(...kids.flat().filter(k => k != null && k !== false));      // nothing for null, never the word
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
  const SERVICES = [['off', 'Off'], ['local', 'On this computer'], ['anthropic', 'Anthropic'], ['openai', 'OpenAI'], ['gemini', 'Google'], ['gateway', 'Gateway']];
  const nameOf = k => (SERVICES.find(x => x[0] === k) || [k, k])[1];
  function paintButton() {
    const on = st && st.settings.mode !== 'off', ext = !!on && st.settings.external;
    btn.classList.toggle('on', ready());
    btn.classList.toggle('warn', !!on && !ready());
    btn.classList.toggle('ext', ext && ready());
    btn.title = !st ? 'The assistant' : !on ? 'The assistant is off. Click to switch it on.'
      : ready() ? `The assistant is on: ${st.settings.model}` + (ext ? `. Text it reads is sent to ${st.settings.mode === 'gateway' ? 'the gateway' : nameOf(st.settings.mode)}.` : '')
        : 'The assistant is on, but not ready. Click to see why.';
  }
  R.assistant = { ready, refresh, open: () => open(), state: () => st };

  function paint(error, note) {
    const s = st.settings, c = st.computer;
    let mode = s.mode;
    // which service is in use, said in one line; then the services as a list, the one in use marked
    const ok = ready(), sv = st.saved || {};
    const ABOUT = { off: 'The app works fully without it.', local: 'A model on this computer. Nothing leaves it.', anthropic: 'Claude models, with your own key.', openai: 'GPT models, with your own key.',
      gemini: 'Gemini models, with your own key.', gateway: 'A company gateway, or any address in the OpenAI format.' };
    const banner = mode === 'off' ? h('div', { class: 'as-now off' }, h('b', {}, 'The assistant is off.'), ' Choose a service below to switch it on.')
      : ok ? h('div', { class: 'as-now on' }, h('span', { class: 'as-tick', 'aria-hidden': 'true' }, '✓'), h('span', {}, h('b', {}, `In use: ${nameOf(mode)} · ${s.model}`), s.external ? ' Text it reads is sent outside this computer.' : ' Nothing leaves this computer.'))
        : h('div', { class: 'as-now warn' }, h('span', { class: 'as-tick', 'aria-hidden': 'true' }, '!'), h('span', {}, h('b', {}, `${nameOf(mode)} is chosen, but not ready.`), ' ' + (st.error || (s.model ? 'The service does not answer.' : 'Choose a model.'))));
    const seg = h('div', { class: 'as-cards', role: 'radiogroup', 'aria-label': 'Service' }, SERVICES.map(([k, l]) => {
      const mine = k === mode, set = k !== 'off' && sv[k] && (sv[k].hasKey || sv[k].model);
      const badge = mine ? h('span', { class: 'as-badge ' + (k === 'off' || ok ? 'use' : 'warn') }, k === 'off' ? 'Off' : ok ? 'In use' : 'Not ready') : set ? h('span', { class: 'as-badge set', title: 'A key or a model is saved for this service' }, 'set up') : null;
      return h('button', { type: 'button', role: 'radio', class: 'as-card' + (mine ? ' on' : ''), 'aria-checked': String(mine), onclick: async () => { if (!mine) await save({ mode: k }); } },
        h('span', { class: 'as-radio', 'aria-hidden': 'true' }), h('span', { class: 'as-cardtext' }, h('strong', {}, l), h('span', {}, !mine && set && sv[k].model ? sv[k].model : ABOUT[k])), badge);
    }));
    const comp = c.memoryGb == null ? c.advice
      : `This computer: ${c.memoryGb} GB of memory, ${c.graphics ? c.graphics.name + (c.graphics.memoryGb ? ` (${c.graphics.memoryGb} GB)` : '') : 'no graphics card a model can use'}. ${c.advice}` + (c.slow ? ' Without a graphics card, answers take longer: about a minute for a sheet.' : '');
    const head = [h('h2', {}, 'Assistant'),
      h('p', { class: 'chg-note' }, 'A language model that reads files for terms and drafts definitions. It only suggests: nothing is added until you accept it.'), banner];
    const parts = [];
    if (mode !== 'off') {
      const local = mode === 'local', gateway = mode === 'gateway', ext = !local;
      const url = text(s.url, { placeholder: local ? st.localUrl : 'https://…/v1' });
      const key = h('input', { type: 'password', autocomplete: 'off', placeholder: s.keyFrom === 'environment' ? 'given to the app from outside; type one to use another'
        : s.hasKey ? 'saved; leave empty to keep it' : gateway ? 'if the gateway needs one' : 'your key' });
      const auth = h('select', {}, h('option', { value: 'bearer' }, 'Authorization: Bearer (usual)'), h('option', { value: 'api-key' }, 'api-key (Azure)'));
      auth.value = s.auth || 'bearer';
      const fits = m => (m.sizeGb == null ? '' : ` · ${m.sizeGb} GB` + (m.fits ? '' : ' · too large for this computer'));
      // a dropdown of what the service offers; "Type a name…" swaps it for a text field
      const TYPE = '\u0000type';
      const names = st.models.map(m => m.name);
      let model = text(s.model, { placeholder: 'name of the model' });
      const holder = h('span', { class: 'as-model' });
      if (names.length) {
        const sel = h('select', {}, [h('option', { value: '' }, 'Choose a model…'),
          ...(s.model && !names.includes(s.model) ? [h('option', { value: s.model }, s.model + ' (not in the list)')] : []),
          ...st.models.map(m => h('option', { value: m.name }, m.name + (m.title && m.title !== m.name ? ` · ${m.title}` : '') + fits(m))),
          ...(local ? [] : [h('option', { value: TYPE }, 'Type a name…')])]);
        sel.value = s.model || '';
        sel.addEventListener('change', () => { if (sel.value !== TYPE) return; model = text('', { placeholder: 'name of the model' }); put(holder, model); model.focus(); });
        model = sel;
      }
      else if (ext && !gateway) {                      // no list yet: it comes from the service, once the key is in
        model = h('select', { disabled: '' }, h('option', { value: s.model || '' }, s.hasKey ? 'No models listed: check the key' : 'Paste your key above: the models then appear here'));
      }
      holder.append(model);
      // the key is saved as soon as it is pasted or typed, so the list of models fills without another click
      const keyIn = () => { if (key.value.trim() && (!gateway || url.value.trim())) save(now()); };
      key.addEventListener('change', keyIn);
      key.addEventListener('paste', () => setTimeout(keyIn, 0));
      const now = () => ({ mode, model: model.value, key: key.value || null, ...(local || gateway ? { url: url.value } : {}), ...(gateway ? { auth: auth.value } : {}) });
      const saveBtn = h('button', { class: 'btn primary', type: 'button', onclick: () => save(now(), true) }, 'Save');
      const testBtn = h('button', { class: 'btn', type: 'button' }, 'Test');
      testBtn.addEventListener('click', async () => {
        testBtn.disabled = true; testBtn.textContent = 'Asking the model…';
        // a real question in the form the app uses for terms: an answer alone is not enough, it must be usable
        try {
          await send('/api/assistant', 'PUT', now());
          const r = await send('/api/assistant/check', 'POST', {});
          await refresh();
          if (r.ok && r.sound) paint(null, `${r.model} ${r.verdict} (${r.seconds} s).`);
          else paint(`${r.model}: ${r.verdict} (${r.seconds} s).` + (r.detail ? ' ' + r.detail : '') + ' Try another model, or press Find a model that works.');
        }
        catch (err) { await refresh(); paint(err.message); }
      });
      const forget = ext && s.keyFrom === 'setting' ? h('button', { class: 'btn link', type: 'button', onclick: () => save({ mode, forgetKey: true }) }, 'Forget the key') : null;
      parts.push(local ? h('p', { class: 'as-comp' }, comp)
        : h('p', { class: 'as-out' }, h('b', {}, 'Outside this computer. '), `Text from the files you let the assistant read (column names with a few values, sentences of documents, your terms and the note below) is sent to ${gateway ? 'the gateway you give' : nameOf(mode)}. Use it only for content you may share with that service.`),
        local || gateway ? field(local ? 'Address of the model service' : 'Address of the gateway (it must speak the OpenAI chat format)', url,
          local && c.inDocker ? 'In Docker, the model service is another container or another computer: give its address.' : gateway ? 'For example a company gateway, LiteLLM, OpenRouter or Azure. The address usually ends in /v1.' : null) : null,
        ext ? h('div', { class: 'row' }, field('Key', key, 'Kept on this computer only, outside the workspace. Never shown again.'), gateway ? field('How the gateway takes the key', auth) : null) : null,
        forget,
        field('Model', holder, local && st.reachable && !st.models.length ? 'The service has no model yet. Download one below.' : ext && st.reachable && st.models.length ? `${st.models.length} models offered by the service.` : null),
        st.models.length > 1 ? surveyBox(now) : null);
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
    const all = parts.filter(Boolean), foot = all.find(x => x.classList && x.classList.contains('foot'));
    put(body, ...head, h('div', { class: 'as-two' }, seg, h('div', { class: 'as-right' }, ...all.filter(x => x !== foot))), foot);
  }
  // "Find a model that works": the models that could do the job are each asked one small question; the list says which answer, and how fast
  let found = null, foundTimer = null;
  function surveyBox(now) {
    const box = h('div', { class: 'as-survey' });
    const draw = () => {
      const rows = (found && found.rows) || [];
      const start = h('button', { class: 'btn', type: 'button' }, found && found.running ? 'Stop' : rows.length ? 'Try them again' : 'Find a model that works');
      start.addEventListener('click', async () => {
        try {
          if (found && found.running) { found = await send('/api/assistant/survey/stop', 'POST', {}); }
          else { await send('/api/assistant', 'PUT', now()); found = await send('/api/assistant/survey', 'POST', {}); watchSurvey(draw); }
        } catch (err) { toast(err.message, true); }
        draw();
      });
      put(box, h('div', { class: 'as-shead' }, start,
        h('span', { class: 'dt-muted' }, found && found.running ? `Trying ${Math.min(rows.length + 1, found.total)} of ${found.total}…` : rows.length ? `${rows.filter(r => r.ok && r.sound).length} of ${rows.length} answer well.` : 'Asks each model that could do the job one small question.')),
        rows.length ? h('div', { class: 'as-srows' }, rows.map(r => h('div', { class: 'as-srow ' + (r.ok && r.sound ? 'ok' : r.ok ? 'so' : 'no'), title: r.detail || null },
          h('code', {}, r.model), h('span', { class: 'as-sv' }, r.verdict), h('span', { class: 'as-st' }, `${r.seconds} s`),
          r.ok ? h('button', { class: 'btn link', type: 'button', onclick: () => save({ ...now(), model: r.model }) }, 'Use') : h('span', {})))) : null);
    };
    draw();
    if (found && found.running) watchSurvey(draw);
    return box;
  }
  function watchSurvey(draw) {
    clearInterval(foundTimer);
    foundTimer = setInterval(async () => {
      try { found = await api('/api/assistant/survey'); } catch (_) { clearInterval(foundTimer); return; }
      if (!dlg.open || !found.running) clearInterval(foundTimer);
      draw();
    }, 1500);
  }
  async function save(change, thenClose) {
    try {
      st = await send('/api/assistant', 'PUT', change); paintButton(); if (R.refreshShell) R.refreshShell();
      if (thenClose) { dlg.close(); toast('Assistant saved.'); return; }      // the Save button: saved, and the window is done with
      paint(null, change.model ? 'Saved.' : null);
    }
    catch (err) { await refresh(); paint(err.message); }
  }
  function watch() {
    clearInterval(timer);
    timer = setInterval(async () => { if (!dlg.open) { clearInterval(timer); return; } await refresh(); paint(); if (!st.pull.running) clearInterval(timer); }, 1500);
  }
  async function open() {
    put(body, h('h2', {}, 'Assistant'), h('p', { class: 'chg-note' }, 'Loading…'));
    if (!dlg.open) dlg.showModal();
    await refresh();
    if (!st) { put(body, h('h2', {}, 'Assistant'), h('p', { class: 'err' }, 'The settings could not be read.'), h('div', { class: 'foot' }, h('button', { class: 'btn', type: 'button', onclick: () => dlg.close() }, 'Close'))); return; }
    paint();
    if (st.pull.running) watch();
  }
  btn.addEventListener('click', open);
  refresh();
}

if (window.OntoDesk && window.OntoDesk.ready) startAssistant(); else document.addEventListener('ontodesk-ready', startAssistant, { once: true });
})();
