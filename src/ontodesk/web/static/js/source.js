// The source pane: the Turtle text with the selected term's lines marked.
'use strict';

/* ---------- source pane ---------- */
async function loadSource(fid) {
  if (sources.has(fid)) return sources.get(fid);
  const s = await api(`/api/files/${fid}/source`);
  s.lines = s.text.split('\n').map(l => (l.endsWith('\r') ? l.slice(0, -1) : l));
  s.defined = new Map();
  s.chunks.forEach((c, i) => {
    c.text = s.lines.slice(c.sL, c.eL + 1).join('\n');
    for (const subj of c.subjects || []) { if (!s.defined.has(subj)) s.defined.set(subj, []); s.defined.get(subj).push(i); }
  });
  sources.set(fid, s);
  return s;
}
let srcSeq = 0;
async function showSourceFile(fid) {
  // only the most recent request may render: a slow earlier load must not replace a newer one
  const seq = ++srcSeq;
  let s;
  try { s = await loadSource(fid); }
  catch (err) { if (seq === srcSeq) toast('Could not load source: ' + err.message, true); return null; }
  if (seq !== srcSeq) return null;
  // Virtualised: the pane is split into pages of chunks whose height is known in advance
  // (lines × line height), and a page's highlighted HTML is only built when it scrolls near the
  // viewport. Building all of it up front blocked the page for ~9 s on a 200k-triple file.
  const body = $('#source');
  if (SRC.observer) SRC.observer.disconnect();
  const lh = sourceLineHeight(body);
  const pages = [];
  for (let i = 0; i < s.chunks.length; i += SRC_PAGE) {
    const to = Math.min(i + SRC_PAGE, s.chunks.length);
    pages.push({ from: i, to, lines: s.chunks[to - 1].eL - s.chunks[i].sL + 1 });
  }
  body.innerHTML = pages.map((pg, pi) => `<div class="src-page" data-p="${pi}" style="height:${pg.lines * lh}px"></div>`).join('');
  body.scrollTop = 0;
  SRC = { fid, chunkEls: new Array(s.chunks.length), pages, pageEls: Array.from(body.children), filled: new Set(), cls: new Map(), lh,
          hl: [], nav: [], navPos: -1, observer: null };
  SRC.observer = new IntersectionObserver(entries => {
    for (const en of entries) if (en.isIntersecting) fillSourcePage(+en.target.dataset.p);
  }, { root: body, rootMargin: '1500px 0px' });
  SRC.pageEls.forEach(el => SRC.observer.observe(el));
  $('#srcFile').value = fid;
  $('#srcInfo').textContent = `${s.lineCount.toLocaleString()} lines`;
  $('#srcPrev').disabled = $('#srcNext').disabled = true;
  return s;
}
const SRC_PAGE = 300;  // chunks per lazily-rendered page
let _lhCache = null;
function sourceLineHeight(body) {
  // exact rendered height of one source line, so page placeholders match the real content
  const probe = document.createElement('div');
  probe.className = 'chunk gap'; probe.style.visibility = 'hidden';
  probe.innerHTML = '<pre class="gut">1\n2\n3\n4\n5\n6\n7\n8\n9\n10</pre><pre class="code"> </pre>';
  body.appendChild(probe);
  const v = probe.getBoundingClientRect().height / 10;
  probe.remove();
  if (v > 0) _lhCache = v;
  return _lhCache || 19.2;
}
function fillSourcePage(pi) {
  if (SRC.filled.has(pi)) return;
  const s = sources.get(SRC.fid), pg = SRC.pages[pi], el = SRC.pageEls[pi];
  if (!s || !pg || !el) return;
  SRC.filled.add(pi);
  const parts = [];
  for (let ci = pg.from; ci < pg.to; ci++) {
    const c = s.chunks[ci];
    const nums = []; for (let l = c.sL; l <= c.eL; l++) nums.push(l + 1);
    const extra = SRC.cls.get(ci) || '';
    parts.push(`<div class="chunk ${c.type}${extra ? ' ' + extra : ''}" data-c="${ci}"><pre class="gut">${nums.join('\n')}</pre><pre class="code">${highlightTtl(c.text) || ' '}</pre></div>`);
  }
  el.innerHTML = parts.join('');
  el.style.height = '';
  Array.from(el.children).forEach((ch, i) => { SRC.chunkEls[pg.from + i] = ch; });
}
const pageOfChunk = ci => Math.floor(ci / SRC_PAGE);
function markChunk(ci, cls) {  // remembered, so pages rendered later get it too
  SRC.cls.set(ci, cls);
  const el = SRC.chunkEls[ci]; if (el) el.classList.add(cls);
}
function clearSourceHighlight() {
  for (const ci of SRC.hl) { const el = SRC.chunkEls[ci]; if (el) el.classList.remove('hl', 'ref'); }
  if (SRC.cls) SRC.cls.clear();
  SRC.hl = []; SRC.nav = []; SRC.navPos = -1;
  $('#srcPrev').disabled = $('#srcNext').disabled = true;
  const s = sources.get(SRC.fid);
  if (s) $('#srcInfo').textContent = `${s.lineCount.toLocaleString()} lines`;
}
function scrollToChunk(ci, smooth) {
  const s = sources.get(SRC.fid), body = $('#source');
  if (!s || !s.chunks[ci]) return;
  fillSourcePage(pageOfChunk(ci));
  const el = SRC.chunkEls[ci];
  const top = Math.max(0, (el ? el.offsetTop : s.chunks[ci].sL * SRC.lh) - 28);
  body.scrollTo({ top, behavior: smooth && Math.abs(body.scrollTop - top) < 15000 ? 'smooth' : 'auto' });
}
async function showInSource(key, definedIn, { scroll = true, token = null, force = null, limitTo = null, refCap = null } = {}) {
  if (!S || !SRC.fid) return;
  // a blank node is written inside some IRI subject's block: highlight that block
  const det = key.startsWith('_:') ? S.details.get(key) : null;
  const anchorNote = det && det.anchor ? ` (inside ${displayName(det.anchor)})` : '';
  if (det && det.anchor) key = det.anchor;
  const view = S;
  let fid = force || SRC.fid;
  if (!force && definedIn && definedIn.length && !definedIn.includes(fid)) fid = definedIn[0];
  if (fid !== SRC.fid) { if (!(await showSourceFile(fid))) return; }
  if (S !== view || (token != null && token !== S.token)) return;
  clearSourceHighlight();
  const s = sources.get(fid);
  const defs = s.defined.get(key) || [];
  const defSet = new Set(defs);
  const allRefs = [];
  if (!key.startsWith('_:')) {
    const forms = ['<' + key + '>'];
    for (const [p, ns] of Object.entries(s.prefixes)) if (ns && key.startsWith(ns) && key.length > ns.length) forms.push(p + ':' + key.slice(ns.length));
    // relative IRIs written against @base (or the upload's own base), e.g. <#Account> or <Account>
    // (only forms that really resolve back to key: "#x" against the document, "name#x" against its folder)
    for (const b of s.bases || []) {
      const doc = b.split('#')[0], dir = doc.slice(0, doc.lastIndexOf('/') + 1);
      if (key === doc) forms.push('<>');
      else if (key.startsWith(doc + '#')) forms.push('<' + key.slice(doc.length) + '>');
      if (dir && key.startsWith(dir) && key.length > dir.length && !/^[\/#?]/.test(key.slice(dir.length))) forms.push('<' + key.slice(dir.length) + '>');
    }
    // look-behind too, so ":Person" doesn't match inside "foaf:Person" nor "ex:Bank" inside "gex:Bank"
    const re = new RegExp(forms.map(f => '(?<![\\w\\-.:%])' + escRe(f) + '(?![\\w\\-:%]|\\.[\\w\\-])').join('|'));
    s.chunks.forEach((c, ci) => { if (c.type === 'stmt' && !defSet.has(ci) && re.test(c.text)) allRefs.push(ci); });
  }
  let refs = allRefs;
  if (limitTo) refs = allRefs.filter(ci => (s.chunks[ci].subjects || []).some(x => limitTo.has(x)));
  // none of the references involve drawn neighbours: still offer some, rather than "0 highlighted"
  if (limitTo && !refs.length && allRefs.length) refs = allRefs.slice(0, refCap || getLimit());
  if (refCap != null && refs.length > refCap) refs = refs.slice(0, refCap);
  defs.forEach(ci => markChunk(ci, 'hl'));
  refs.forEach(ci => markChunk(ci, 'ref'));
  SRC.hl = [...defs, ...refs];
  SRC.nav = [...SRC.hl].sort((a, b) => a - b);
  const first = defs.length ? defs[0] : refs[0];
  SRC.navPos = first != null ? SRC.nav.indexOf(first) : -1;
  $('#srcPrev').disabled = $('#srcNext').disabled = SRC.nav.length < 2;
  let loc = 'not defined in this file';
  if (defs.length) { const c = s.chunks[defs[0]]; loc = (c.sL === c.eL ? `defined at line ${c.sL + 1}` : `defined at lines ${c.sL + 1}–${c.eL + 1}`) + anchorNote; }
  $('#srcInfo').textContent = loc + (allRefs.length ? ` \u00b7 referenced in ${allRefs.length.toLocaleString()} block${allRefs.length === 1 ? '' : 's'}` + (refs.length < allRefs.length ? `, ${refs.length.toLocaleString()} highlighted` : '') : '');
  if (scroll && first != null) scrollToChunk(first, true);
}
// after an edit: bring the changed line into view and flash its block
function flashSourceLine(line) {
  const s = sources.get(SRC.fid);
  if (!s) return;
  const ci = s.chunks.findIndex(c => c.sL <= line && line <= c.eL);
  if (ci < 0) return;
  scrollToChunk(ci, false);
  const el = SRC.chunkEls[ci];
  if (el) { el.classList.remove('flash'); void el.offsetWidth; el.classList.add('flash'); setTimeout(() => el.classList.remove('flash'), 1800); }
}
function stepSource(dir) {
  if (SRC.nav.length < 2) return;
  SRC.navPos = (SRC.navPos + dir + SRC.nav.length) % SRC.nav.length;
  scrollToChunk(SRC.nav[SRC.navPos], true);
}
