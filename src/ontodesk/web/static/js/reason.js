/* Reasoner add-on for OntoDesk.
   A section at the top of the Quality tab: run ELK or HermiT on the open files, see whether the ontology is
   consistent, which classes can never have a member (and why), and what follows from what is written.
   What is inferred can be drawn in the graph; it is never written to a file. */
(function () {
'use strict';

function startReasoner() {
  const R = window.OntoDesk;
  let offer = null;                                // which reasoners this installation has (asked once)
  const INFERRED = C.inferred;
  const name = (r, iri) => (S && S.nodes.has(iri) ? S.nodes.get(iri).display : (r.names || {})[iri] || iri);
  const term = (r, iri) => (S && S.nodes.has(iri) ? nodeChip(iri, { keepTab: true }) : h('code', { title: iri }, name(r, iri)));
  const count = (n, word) => `${Number(n).toLocaleString()} ${word}${n === 1 ? '' : 's'}`;

  function undraw() { const ids = edgesDS ? edgesDS.getIds().filter(id => String(id).startsWith('le:inf:')) : []; if (ids.length) edgesDS.remove(ids); }
  // inferred "is a kind of" links between classes that are drawn, dashed and in a colour of their own
  function draw(r) {
    undraw();
    if (!edgesDS || !nodesDS) return 0;
    const add = r.subclasses.filter(([a, b]) => nodesDS.get(a) && nodesDS.get(b)).map(([a, b], i) => ({ id: 'le:inf:' + i, from: a, to: b, label: 'subClassOf (inferred)',
      dashes: [6, 4], width: 1.6, color: { color: INFERRED, highlight: INFERRED, hover: INFERRED, inherit: false }, arrows: { to: { enabled: true, scaleFactor: 0.6 } },
      font: { size: 9, color: INFERRED, strokeWidth: 3, strokeColor: T.canvas, face: 'Inter, system-ui, sans-serif' } }));
    if (add.length) { if (typeof quietDraw === 'function') quietDraw(() => edgesDS.add(add)); else edgesDS.add(add); }
    return add.length;
  }

  function results(r) {
    const out = [];
    const why = iri => (r.explanations.find(e => e.iri === iri) || {}).because;
    if (!r.consistent) {
      const because = (r.explanations[0] || {}).because;
      out.push(h('div', { class: 'q-item' }, h('span', { class: 'q-dot error' }), h('div', { class: 'q-what' }, h('div', { class: 'msg' }, 'The ontology contradicts itself, so nothing can be inferred from it.'),
        because ? h('div', { class: 'rs-why' }, h('span', { class: 'hint' }, 'These statements cannot all be true:'), h('ul', {}, because.map(b => h('li', {}, b)))) : null)));
    }
    if (r.unsatisfiable.length) {
      out.push(h('p', { class: 'q-desc' }, `${count(r.unsatisfiableCount, 'class')} can never have a member. Fix ${r.unsatisfiableCount === 1 ? 'it' : 'them'} to see what is inferred.`));
      for (const iri of r.unsatisfiable) {
        const because = why(iri);
        out.push(h('div', { class: 'q-item' }, h('span', { class: 'q-dot error' }), h('div', { class: 'q-what' }, h('div', { class: 'chips' }, term(r, iri)),
          because ? h('div', { class: 'rs-why' }, h('span', { class: 'hint' }, 'Because:'), h('ul', {}, because.map(b => h('li', {}, b)))) : null)));
      }
    }
    if (r.consistent && !r.unsatisfiable.length) {
      const total = (r.subclassCount || 0) + r.equivalent.length + (r.typeCount || 0);
      out.push(h('p', { class: 'q-line' }, h('span', { class: 'q-tally' }, h('span', { class: 'q-dot ok' }), 'Consistent.'), ' ' + (total ? `${count(total, 'inferred statement')}, not written in the files.` : 'Nothing new follows from what is written.')));
      if (r.subclasses.length) {
        const show = h('input', { type: 'checkbox' }); show.checked = !!S.reasonShown;
        show.addEventListener('change', () => { S.reasonShown = show.checked; if (show.checked) { const n = draw(r); toast(n ? `Drew ${count(n, 'inferred link')}.` : 'None of these classes are drawn at the moment.'); } else undraw(); });
        out.push(h('label', { class: 'rs-show' }, show, ' Show inferred links in the graph'));
      }
      // "why?" on an inferred statement: the written statements it follows from, asked for when wanted
      const whyButton = (kind, a, b, row) => {
        const btn = h('button', { class: 'more rs-whybtn', type: 'button', title: 'Show the written statements this follows from' }, 'why?');
        let box = null;
        btn.addEventListener('click', async () => {
          if (box) { box.hidden = !box.hidden; btn.textContent = box.hidden ? 'why?' : 'hide'; return; }
          box = h('div', { class: 'rs-why rs-because' }, h('span', { class: 'hint' }, 'Asking the reasoner…'));
          row.after(box); btn.textContent = 'hide';
          try {
            const got = await api('/api/reason/why', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ files: S.fileIds, reasoner: r.reasoner, kind, a, b }) });
            box.replaceChildren(h('span', { class: 'hint' }, 'Because these are written:'), h('ul', {}, got.because.map(x => h('li', {}, x))));
          } catch (err) { box.replaceChildren(h('span', { class: 'hint rs-bad' }, err.message)); }
        });
        return btn;
      };
      const pairs = (title, list, word, n, kind) => (list.length ? [h('div', { class: 'q-gh' }, h('span', {}, title), h('span', { class: 'ct' }, Number(n).toLocaleString())),
        ...list.map(([a, b]) => { const row = h('div', { class: 'q-item rs-pair' }, term(r, a), h('span', { class: 'hint' }, word), term(r, b)); row.append(whyButton(kind, a, b, row)); return row; }),
        n > list.length ? h('p', { class: 'q-desc' }, `Showing the first ${list.length}.`) : null] : []);
      out.push(...pairs('Kind of', r.subclasses, 'is a kind of', r.subclassCount, 'subclass'), ...pairs('Same as', r.equivalent, 'is the same as', r.equivalent.length, 'equivalent'),
        ...pairs('Member of', r.types, 'is a', r.typeCount, 'type'));
    }
    if (r.note) out.push(h('p', { class: 'q-desc' }, r.note));
    if (r.plain && r.plain.length) out.push(h('p', { class: 'q-desc' }, `Values of kind ${r.plain.join(', ')} were read as plain text: OWL reasoners do not know ${r.plain.length === 1 ? 'that kind' : 'those kinds'}.`));
    return out.filter(Boolean);
  }

  function paint(box, ui) {
    const r = S.reason;
    const pick = h('select', { title: 'ELK is fast and covers the simpler part of OWL. HermiT covers all of it and can be slow.' }, offer.reasoners.map(([v, l]) => h('option', { value: v }, l)));
    pick.value = S.reasonWith || 'elk';
    const run = h('button', { class: 'btn', type: 'button' }, r ? 'Run again' : 'Run reasoner');
    const state = h('span', { class: 'hint' }, r ? `${r.reasoner === 'elk' ? 'ELK' : 'HermiT'} · ${r.seconds} s` : '');
    const start = async () => {
      const view = S;
      run.disabled = true; pick.disabled = true; state.className = 'hint'; state.textContent = 'Reasoning…'; S.reasonWith = pick.value;
      try {
        const got = await api('/api/reason', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ files: S.fileIds, reasoner: pick.value }) });
        if (S !== view) return;
        S.reason = got; undraw(); if (S.reasonShown) draw(got);
      } catch (err) { if (S === view) { S.reason = null; state.className = 'hint rs-bad'; state.textContent = err.message; run.disabled = false; pick.disabled = false; } return; }
      if (box.isConnected) paint(box, ui);
    };
    run.addEventListener('click', start);
    const bad = r && (!r.consistent || r.unsatisfiable.length);
    ui.mark('reason', !r ? null : bad ? (r.consistent ? r.unsatisfiableCount : 1) : 0, 'error');
    box.replaceChildren(...[
      h('div', { class: 'rs-bar' }, pick, run, state),
      r ? null : h('p', { class: 'q-empty' }, 'Checks that the ontology does not contradict itself and shows what follows from it. Nothing is written to the files.'),
      ...(r ? results(r) : [])].filter(Boolean));
  }

  R.hooks.quality.push(async (qd, ui) => {
    if (!offer) { try { offer = await api('/api/reason'); } catch (_) { offer = { available: false }; } }
    if (!offer.available || !S || !ui.panes.reason.isConnected) return;
    const box = h('div', { class: 'rs-box' });
    ui.panes.reason.replaceChildren(h('h3', { class: 'q-h' }, 'Reasoner'), box);
    paint(box, ui);
  });
  R.hooks.view.push(view => { if (view && view.reasonShown && view.reason) draw(view.reason); });
}

if (window.OntoDesk && window.OntoDesk.ready) startReasoner(); else document.addEventListener('ontodesk-ready', startReasoner, { once: true });
})();
