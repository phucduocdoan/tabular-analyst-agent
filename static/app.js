'use strict';
// Chat UI. Pure helpers (tables, answer check, chart, highlighting, grouping, export) live in lib.js.
// All model/file text goes into the page with textContent; the only innerHTML is fixed icon markup and the chart SVG (escaped in lib.js).

const $ = s => document.querySelector(s);
const view = $('#view'), scroller = $('#scroll'), input = $('#input'), sendBtn = $('#send'), stopBtn = $('#stop');

// ── DOM helpers ──────────────────────────────────────────────────
const ICONS = {
  logo: '<path d="M3 3v16a2 2 0 0 0 2 2h16"/><path d="M18 17V9"/><path d="M13 17V5"/><path d="M8 17v-3"/>',
  sidebar: '<rect width="18" height="18" x="3" y="3" rx="2"/><path d="M9 3v18"/>',
  plus: '<path d="M5 12h14"/><path d="M12 5v14"/>',
  search: '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>',
  clip: '<path d="m21.44 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l8.57-8.57A4 4 0 1 1 18 8.84l-8.59 8.57a2 2 0 0 1-2.83-2.83l8.49-8.48"/>',
  send: '<path d="m5 12 7-7 7 7"/><path d="M12 19V5"/>',
  stop: '<rect width="12" height="12" x="6" y="6" rx="1.5" fill="currentColor"/>',
  table: '<path d="M12 3v18"/><rect width="18" height="18" x="3" y="3" rx="2"/><path d="M3 9h18"/><path d="M3 15h18"/>',
  sheet: '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/><path d="M8 13h2"/><path d="M14 13h2"/><path d="M8 17h2"/><path d="M14 17h2"/>',
  chevron: '<path d="m9 18 6-6-6-6"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  loader: '<path d="M21 12a9 9 0 1 1-6.219-8.56"/>',
  copy: '<rect width="14" height="14" x="8" y="8" rx="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/>',
  refresh: '<path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/><path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16"/><path d="M8 16H3v5"/>',
  more: '<circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/><circle cx="5" cy="12" r="1"/>',
  pencil: '<path d="M21.174 6.812a1 1 0 0 0-3.986-3.987L3.842 16.174a2 2 0 0 0-.5.83l-1.321 4.352a.5.5 0 0 0 .623.622l4.353-1.32a2 2 0 0 0 .83-.497z"/><path d="m15 5 4 4"/>',
  download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 10 5 5 5-5"/><path d="M12 15V3"/>',
  trash: '<path d="M3 6h18"/><path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/><path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/>',
  x: '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
  upload: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m17 8-5-5-5 5"/><path d="M12 3v12"/>',
  chart: '<path d="M3 3v16a2 2 0 0 0 2 2h16"/><path d="M18 17V9"/><path d="M13 17V5"/><path d="M8 17v-3"/>',
  alert: '<circle cx="12" cy="12" r="10"/><path d="M12 8v4"/><path d="M12 16h.01"/>',
  info: '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>',
  msg: '<path d="M7.9 20A9 9 0 1 0 4 16.1L2 22Z"/>',
};
function ic(name, size = 18, cls = '') {
  const t = document.createElement('template');
  t.innerHTML = '<svg class="ic ' + cls + '" width="' + size + '" height="' + size + '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + ICONS[name] + '</svg>';
  return t.content.firstChild;
}
function h(tag, props, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k === 'class') e.className = v;
    else if (k.startsWith('on')) e[k] = v;
    else e.setAttribute(k, v === true ? '' : v);
  }
  for (const c of kids.flat(Infinity)) if (c != null && c !== false) e.append(c.nodeType ? c : document.createTextNode(c));
  return e;
}
const sleep = ms => new Promise(r => setTimeout(r, ms));
const atBottom = () => scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight < 90;
const toBottom = () => { scroller.scrollTop = scroller.scrollHeight; };
async function api(path, opts) {
  const r = await fetch(path, opts);
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof j.detail === 'string' ? j.detail : r.statusText);
  return j;
}
function flash(btn, label) {  // brief confirmation on a button
  const old = [...btn.childNodes];
  btn.replaceChildren(ic('check', 15), label);
  setTimeout(() => btn.replaceChildren(...old), 1400);
}
async function copyText(text, btn, label = 'Copied') {
  try { await navigator.clipboard.writeText(text); flash(btn, label); } catch (_) { flash(btn, 'Copy failed'); }
}
function download(name, text, type) {
  const a = h('a', { href: URL.createObjectURL(new Blob([text], { type })), download: name });
  document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

// ── State ────────────────────────────────────────────────────────
let sid = null;               // current thread; null = new chat, created on first upload or question
let switchToken = 0;          // bumped on every thread change; streams and history loads compare against it
const busy = new Set();       // thread ids with an answer still streaming
let historyLoading = false;
let threads = [], query = '';
let files = [];               // files of the current thread: {filename, size, status, error, summary}
let uploading = 0, indexWait = null;
const aborts = new Map();    // thread id -> AbortController of its running stream (Stop aborts the current thread's)
const panel = { open: false, file: null, sheet: null };
const summaryCache = new Map();

const isBusy = () => !!sid && busy.has(sid);
function syncComposer() {
  const waiting = indexingNow();
  sendBtn.disabled = !input.value.trim() || historyLoading || isBusy() || uploading > 0 || waiting;
  sendBtn.hidden = isBusy(); stopBtn.hidden = !isBusy();
  input.placeholder = waiting ? 'Indexing your file…' : 'Ask about your data';
}
const indexingNow = () => files.some(f => f.status === 'pending') && indexWait !== 'timeout';
input.addEventListener('input', () => { input.style.height = 'auto'; input.style.height = Math.min(input.scrollHeight, 168) + 'px'; syncComposer(); });
input.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); if (!sendBtn.disabled) send(input.value.trim()); } });
sendBtn.onclick = () => send(input.value.trim());
function setInput(text) { input.value = text; input.dispatchEvent(new Event('input')); input.focus(); }

// ── Static chrome ────────────────────────────────────────────────
$('#mark').append(ic('logo', 16));
$('#closeSide').append(ic('sidebar', 18));
$('#openSide').append(ic('sidebar', 18));
$('#newChat').append(ic('plus', 18), 'New chat');
$('#searchIc').append(ic('search', 17));
$('#attach').append(ic('clip', 20));
stopBtn.append(ic('stop', 16), 'Stop');
sendBtn.append(ic('send', 19));
$('#closeSide').onclick = () => setSide(false);
$('#openSide').onclick = () => setSide(true);
function setSide(open) { $('#side').hidden = !open; $('#openSide').hidden = open; }
$('#newChat').onclick = newChat;
$('#attach').onclick = () => $('#file').click();
$('#file').onchange = e => { uploadFiles([...e.target.files]); e.target.value = ''; };
stopBtn.onclick = () => { const c = sid && aborts.get(sid); if (c) c.abort(); };
$('#search').addEventListener('input', e => { query = e.target.value.trim(); renderThreads(); });

// ── Thread list ──────────────────────────────────────────────────
const titleOf = t => t.title || t.session_id.slice(0, 8);
async function loadThreads() {
  try { threads = await api('/api/sessions'); } catch (_) { return; }
  renderThreads(); renderHeader();
}
let renaming = false;  // a rename box is open: re-rendering the list would destroy it
function renderThreads() {
  if (renaming) return;
  const list = $('#tlist'); list.replaceChildren();
  const shown = query ? threads.filter(t => titleOf(t).toLowerCase().includes(query.toLowerCase())) : threads;
  $('#searchCount').textContent = query ? shown.length + (shown.length === 1 ? ' match' : ' matches') : '';
  if (!shown.length) { list.append(h('div', { class: 'sidenote' }, query ? 'No threads match' : 'No threads yet')); return; }
  for (const g of groupThreads(shown, Date.now())) {
    list.append(h('div', { class: 'glabel' }, g.label));
    for (const t of g.items) list.append(threadItem(t));
  }
}
function threadItem(t) {
  const wrap = h('div', { class: 'titem' });
  const more = h('button', { class: 'more', 'aria-label': 'Thread options', 'aria-haspopup': 'menu', 'aria-expanded': 'false' }, ic('more', 18));
  const title = h('span', { class: 't' }, splitMatch(titleOf(t), query).map(p => p.hit ? h('mark', {}, p.text) : p.text));
  const row = h('div', { class: 'thread' + (t.session_id === sid ? ' act' : ''), tabindex: '0', role: 'button', title: titleOf(t),
    onclick: () => switchSession(t.session_id),
    onkeydown: e => { if (e.target === row && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); switchSession(t.session_id); } } }, title, more);
  more.onclick = e => { e.stopPropagation(); openMenu(wrap, more, t); };
  wrap.append(row);
  return wrap;
}
let menuTrigger = null, popTrigger = null;  // where Escape returns focus to
function closeMenu() { document.querySelectorAll('.menu').forEach(m => m.remove()); document.querySelectorAll('.more.open').forEach(b => { b.classList.remove('open'); b.setAttribute('aria-expanded', 'false'); }); }
document.addEventListener('click', e => { if (!e.target.closest('.menu')) closeMenu(); if (!e.target.closest('.pop') && !e.target.closest('.pv thead')) closePop(); });
document.addEventListener('keydown', e => {
  if (e.key !== 'Escape') return;
  const back = document.querySelector('.menu') ? menuTrigger : document.querySelector('.pop') ? popTrigger : null;
  closeMenu(); closePop();
  if (back && back.isConnected) back.focus();
});
function openMenu(wrap, btn, t) {
  const was = wrap.querySelector('.menu'); closeMenu(); if (was) return;
  btn.classList.add('open'); btn.setAttribute('aria-expanded', 'true'); menuTrigger = btn;
  let armed = false;
  const del = h('button', { class: 'mi del', role: 'menuitem' }, ic('trash', 16), 'Delete');
  del.onclick = async e => {
    e.stopPropagation();
    if (!armed) { armed = true; del.replaceChildren(ic('trash', 16), 'Click again to delete'); return; }
    closeMenu(); await deleteThread(t);
  };
  const menu = h('div', { class: 'menu', role: 'menu' },
    h('button', { class: 'mi', role: 'menuitem', onclick: e => { e.stopPropagation(); closeMenu(); startRename(wrap, t); } }, ic('pencil', 16), 'Rename'),
    h('button', { class: 'mi', role: 'menuitem', onclick: async e => { e.stopPropagation(); closeMenu(); await exportThread(t); } }, ic('download', 16), 'Export as Markdown'),
    h('div', { class: 'sep' }), del);
  wrap.append(menu);
  menu.querySelector('.mi').focus();
}
function startRename(wrap, t) {
  const row = wrap.querySelector('.thread');
  const inp = h('input', { value: titleOf(t), maxlength: '80', 'aria-label': 'Thread name' });
  const box = h('div', { class: 'rename' }, inp);
  let done = false; renaming = true;
  const finish = async save => {
    if (done) return; done = true;
    const v = inp.value.trim().replace(/\s+/g, ' ');
    if (save && v && v !== titleOf(t)) {
      try { const r = await api('/api/session/' + t.session_id, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ title: v }) }); const cur = threads.find(x => x.session_id === t.session_id); if (cur) cur.title = r.title; }
      catch (err) { alert('Rename failed: ' + err.message); }
    }
    renaming = false; renderThreads(); renderHeader();
  };
  inp.onkeydown = e => { if (e.key === 'Enter') finish(true); else if (e.key === 'Escape') finish(false); };
  inp.onblur = () => finish(true);
  row.replaceWith(box); inp.focus(); inp.select();
}
async function deleteThread(t) {
  aborts.get(t.session_id)?.abort();  // a running answer stops; the server closes its turn when it sees the disconnect
  try { await api('/api/session/' + t.session_id, { method: 'DELETE' }); } catch (e) { alert('Delete failed: ' + e.message); return; }
  if (t.session_id === sid) newChat();
  loadThreads();
}
async function exportThread(t) {
  try {
    const msgs = await api('/api/session/' + t.session_id + '/messages');
    const name = titleOf(t).replace(/[^\w.-]+/g, '_').slice(0, 40) || 'thread';
    download(name + '.md', threadToMarkdown(titleOf(t), msgs), 'text/markdown');
  } catch (e) { alert('Export failed: ' + e.message); }
}

// ── Header and file pills ────────────────────────────────────────
function renderHeader() {
  const t = threads.find(x => x.session_id === sid);
  $('#ttl').textContent = t ? titleOf(t) : 'New chat';
  const pills = $('#pills'); pills.replaceChildren();
  for (const f of files) {
    const on = panel.open && panel.file === f.filename;
    pills.append(h('button', { class: 'pill' + (on ? ' on' : ''), title: f.filename, 'aria-pressed': String(on), onclick: () => on ? closePanel() : openPanel(f.filename) },
      ic(/\.xlsx?$/i.test(f.filename) ? 'sheet' : 'table', 17), h('span', {}, f.filename)));
  }
}

// ── Files: upload, status, summary ───────────────────────────────
async function ensureSession() {
  if (sid) return sid;
  const j = await api('/api/session', { method: 'POST' });
  sid = j.session_id; switchToken++;
  return sid;
}
async function loadFiles(forSid, token) {
  let rows;
  try { rows = await api('/api/session/' + forSid + '/files'); } catch (_) { return; }
  if (token !== switchToken) return;
  files = rows.map(r => ({ filename: r.filename, status: r.status, error: r.error_msg, size: null, summary: null }));
  renderHeader(); watchIndexing(); syncComposer();
}
// poll the index status until nothing is pending (at most 60 s, then Send is released anyway)
function watchIndexing() {
  clearTimeout(watchIndexing.timer);
  if (!files.some(f => f.status === 'pending')) { indexWait = null; syncComposer(); return; }
  const started = watchIndexing.started = watchIndexing.started || Date.now();
  const token = switchToken, mine = sid;
  watchIndexing.timer = setTimeout(async () => {
    if (token !== switchToken) return;
    if (Date.now() - started > 60000) { indexWait = 'timeout'; watchIndexing.started = 0; syncComposer(); return; }
    try {
      const rows = await api('/api/session/' + mine + '/files');
      if (token !== switchToken) return;
      for (const r of rows) { const f = files.find(x => x.filename === r.filename); if (f) { f.status = r.status; f.error = r.error_msg; } }
    } catch (_) {}
    if (!files.some(f => f.status === 'pending')) watchIndexing.started = 0;
    watchIndexing(); syncComposer();
    const failed = files.filter(f => f.status === 'failed' && !f.reported);
    failed.forEach(f => { f.reported = true; notice('Indexing failed for ' + f.filename + (f.error ? ': ' + f.error : '') + '. Questions about it may not work.', true); });
  }, 1500);
}
async function uploadFiles(list) {
  for (const f of list) {
    if (!/\.(csv|xlsx)$/i.test(f.name)) { clearEmpty(); notice(f.name + ': only CSV and XLSX files are supported.', true); continue; }
    await uploadOne(f);
  }
}
async function uploadOne(file) {
  clearEmpty(); uploading++; syncComposer();
  const bub = h('div', { class: 'userbub' }, h('div', { class: 'fileb' }, ic('table', 18), h('span', {}, file.name), h('small', { style: 'color:var(--mute)' }, 'uploading…')));
  view.append(bub); toBottom();
  try {
    const s = await ensureSession();
    const token = switchToken;
    const fd = new FormData(); fd.append('file', file);
    const j = await api('/api/upload/' + s, { method: 'POST', body: fd });
    if (token !== switchToken) return;
    bub.querySelector('small').textContent = fmtBytes(j.size);
    const rec = { filename: j.filename, status: 'pending', size: j.size, summary: null };
    files = files.filter(x => x.filename !== j.filename).concat(rec);
    for (const k of [...summaryCache.keys()]) if (k.startsWith(s + '|' + j.filename + '|')) summaryCache.delete(k);
    if (panel.open && panel.file === j.filename) { panel.sheet = null; renderPanel(); }
    watchIndexing.started = 0; indexWait = null;
    renderHeader(); watchIndexing(); loadThreads();
    await showSummary(s, token, rec);
  } catch (e) {
    bub.remove(); notice('Upload failed: ' + e.message, true);
  } finally { uploading--; syncComposer(); }
}
async function getSummary(s, filename, sheet) {
  const key = s + '|' + filename + '|' + (sheet || '');
  if (!summaryCache.has(key)) {
    const q = sheet ? '?sheet=' + encodeURIComponent(sheet) : '';
    summaryCache.set(key, api('/api/session/' + s + '/files/' + encodeURIComponent(filename) + '/summary' + q).catch(e => { summaryCache.delete(key); throw e; }));
  }
  return summaryCache.get(key);
}
async function showSummary(s, token, rec) {
  let sm;
  try { sm = await getSummary(s, rec.filename); } catch (e) { if (token === switchToken) notice('Could not read ' + rec.filename + ': ' + e.message, true); return; }
  if (token !== switchToken) return;
  rec.summary = sm;
  view.append(summaryCard(sm));
  if (!view.querySelector('.turn')) view.append(suggestionList('Suggested questions', sm.suggestions));
  toBottom();
}
function summaryCard(sm) {
  const nm = sm.health.missing_cells, dup = sm.health.duplicate_rows;
  const ok = !nm && !dup;
  const hp = [];
  if (nm) hp.push(nm.toLocaleString('en-US') + ' missing cell' + (nm === 1 ? '' : 's'));
  if (dup) hp.push(dup.toLocaleString('en-US') + ' duplicate row' + (dup === 1 ? '' : 's'));
  const stat = (b, s) => h('div', { class: 'stat' }, h('b', {}, b), h('span', {}, s));
  const MAXC = 12;
  return h('div', { class: 'sumcard' },
    h('h3', {}, ic(/\.xlsx?$/i.test(sm.filename) ? 'sheet' : 'table', 18), h('span', {}, sm.filename),
      sm.sheets.length > 1 ? h('small', {}, sm.sheets.length + ' sheets, showing "' + sm.sheet + '"') : null,
      h('button', { class: 'sm', style: sm.sheets.length > 1 ? '' : 'margin-left:auto', onclick: () => openPanel(sm.filename) }, 'Preview')),
    h('div', { class: 'stats' }, stat(sm.rows.toLocaleString('en-US'), 'rows'), stat(String(sm.columns.length), 'columns'),
      stat(nm.toLocaleString('en-US'), 'missing values'), stat(fmtBytes(sm.size_bytes), sm.kind === 'csv' ? 'CSV file' : 'Excel file')),
    h('div', { class: 'cols' }, sm.columns.slice(0, MAXC).map(c => h('span', { class: 'col-t', title: c.name + ' (' + c.type + ')' }, h('code', {}, c.name), h('small', {}, c.type))),
      sm.columns.length > MAXC ? h('button', { class: 'col-t more', title: 'Open the preview to see every column', onclick: () => openPanel(sm.filename) }, h('small', {}, '+' + (sm.columns.length - MAXC) + ' more')) : null),
    h('div', { class: 'health' + (ok ? '' : ' warn'), title: 'Counted by pandas over the whole file' }, ic(ok ? 'check' : 'alert', 16),
      ok ? 'Data health: no missing values, no duplicate rows' : 'Data health: ' + hp.join(', ')));
}
function suggestionList(label, qs) {
  if (!qs || !qs.length) return h('span');
  return h('div', { class: 'follow samples' }, h('div', { class: 'lbl' }, label),
    h('div', { class: 'chips' }, qs.map(q => h('button', { class: 'chip', onclick: () => send(q) }, q))));
}

// drag and drop anywhere on the page
let dragDepth = 0;
const hasFiles = e => e.dataTransfer && [...e.dataTransfer.types].includes('Files');
window.addEventListener('dragenter', e => { if (hasFiles(e)) { dragDepth++; $('#box').classList.add('drag'); } });
window.addEventListener('dragleave', e => { if (hasFiles(e) && --dragDepth <= 0) { dragDepth = 0; $('#box').classList.remove('drag'); } });
window.addEventListener('dragover', e => { if (hasFiles(e)) e.preventDefault(); });
window.addEventListener('drop', e => { if (!hasFiles(e)) return; e.preventDefault(); dragDepth = 0; $('#box').classList.remove('drag'); uploadFiles([...e.dataTransfer.files]); });

// ── Preview panel ────────────────────────────────────────────────
function openPanel(filename) { panel.open = true; panel.file = filename; panel.sheet = null; renderPanel(); renderHeader(); }
function closePanel() { panel.open = false; $('#panel').hidden = true; closePop(); renderHeader(); }
async function renderPanel() {
  const el = $('#panel'); el.hidden = false; el.replaceChildren(h('div', { class: 'pstate' }, 'Loading…'));
  const token = switchToken, s = sid, file = panel.file, sheet = panel.sheet;
  let sm;
  try { sm = await getSummary(s, file, sheet); }
  catch (e) { if (panelStale(token, file, sheet)) return; el.replaceChildren(panelHead(file, null), h('div', { class: 'pstate' }, 'Could not load the preview: ' + e.message)); return; }
  if (panelStale(token, file, sheet)) return;
  const wrap = h('div', { class: 'pvwrap' });
  const pv = h('div', { class: 'pv' });
  const isNum = c => c.type === 'integer' || c.type === 'decimal';
  let sort = null;  // {col, dir}: client side, on the preview rows only
  const thead = h('tr', {}, h('th', { class: 'idx' }), sm.columns.map((c, i) => h('th', { class: isNum(c) ? 'r' : '', title: 'Sort by ' + c.name, tabindex: '0', 'data-col': i, 'aria-sort': 'none' },
    h('span', { class: 'sa' }), c.name, h('button', { class: 'sinfo', title: 'Show stats for ' + c.name, 'aria-label': 'Show stats for ' + c.name, 'aria-expanded': 'false', 'aria-haspopup': 'dialog' }, ic('info', 13)), h('small', {}, c.type))));
  const tbody = h('tbody');
  const paintRows = () => {
    const rows = sort ? sortRows(sm.preview, sort.col, sort.dir, isNum(sm.columns[sort.col])) : sm.preview;
    tbody.replaceChildren(...rows.map((r, i) => h('tr', {}, h('td', { class: 'idx' }, String(i + 1)), sm.columns.map((c, k) => h('td', { class: isNum(c) ? 'r' : '', title: r[k] }, r[k])))));
    thead.querySelectorAll('th[data-col]').forEach(th => {
      const on = sort && sort.col === +th.dataset.col;
      th.setAttribute('aria-sort', on ? (sort.dir === 'asc' ? 'ascending' : 'descending') : 'none');
      th.querySelector('.sa').textContent = on ? (sort.dir === 'asc' ? '↑' : '↓') : '';
    });
  };
  const toggleSort = th => {
    const col = +th.dataset.col;
    sort = !sort || sort.col !== col ? { col, dir: 'asc' } : sort.dir === 'asc' ? { col, dir: 'desc' } : null;
    closePop(); paintRows();
  };
  paintRows();
  pv.append(h('table', {}, h('thead', {}, thead), tbody));
  pv.querySelector('thead').addEventListener('click', e => {
    const th = e.target.closest('th[data-col]'); if (!th) return;
    if (e.target.closest('.sinfo')) showPop(wrap, th, sm.columns[+th.dataset.col], e.target.closest('.sinfo')); else toggleSort(th);
  });
  pv.querySelector('thead').addEventListener('keydown', e => {
    const th = e.target.closest('th[data-col]');
    if (th && !e.target.closest('.sinfo') && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); toggleSort(th); }
  });
  wrap.append(pv);
  const shown = sm.preview.length;
  el.replaceChildren(...[panelHead(file, sm),
    sm.sheets.length > 1 ? h('div', { class: 'tabs', role: 'tablist' }, sm.sheets.map(n => h('button', { class: 'tab' + (n === sm.sheet ? ' on' : ''), role: 'tab', 'aria-selected': String(n === sm.sheet), onclick: () => { panel.sheet = n; renderPanel(); } }, n))) : null,
    wrap,
    h('div', { class: 'pf' }, h('span', {}, shown < sm.rows ? 'Showing first ' + shown.toLocaleString('en-US') + ' of ' + sm.rows.toLocaleString('en-US') + ' rows' : 'Showing all ' + sm.rows.toLocaleString('en-US') + ' rows'), h('span', {}, 'Click a column name to sort · ⓘ for stats'))].filter(Boolean));
}
const panelStale = (token, file, sheet) => token !== switchToken || !panel.open || panel.file !== file || panel.sheet !== sheet;
function panelHead(file, sm) {
  return h('div', { class: 'ph1' }, h('span', { class: 'fi' }, ic(/\.xlsx?$/i.test(file) ? 'sheet' : 'table', 18)),
    h('div', { class: 'meta' }, h('b', { title: file }, file), h('small', {}, sm ? sm.rows.toLocaleString('en-US') + ' rows · ' + sm.columns.length + ' columns' : '')),
    h('button', { class: 'iconbtn', 'aria-label': 'Close preview', title: 'Close preview', onclick: closePanel }, ic('x', 18)));
}
function closePop() { document.querySelectorAll('.pop').forEach(p => p.remove()); document.querySelectorAll('.sinfo[aria-expanded="true"]').forEach(b => b.setAttribute('aria-expanded', 'false')); }
function showPop(wrap, th, c, trigger) {
  closePop(); popTrigger = trigger; trigger.setAttribute('aria-expanded', 'true');
  const fmt = v => typeof v === 'number' ? fmtCell(String(+v.toFixed(4))) : String(v);
  const rows = [['Type', c.type], ['Missing', c.missing.toLocaleString('en-US')], ['Unique', c.unique.toLocaleString('en-US')]];
  const dash = v => v == null ? '—' : fmt(v);
  if (c.type === 'integer' || c.type === 'decimal') rows.push(['Min', dash(c.min)], ['Max', dash(c.max)], ['Mean', dash(c.mean)]);
  else if (c.min != null) rows.push(['Min', fmt(c.min)], ['Max', fmt(c.max)]);
  if (c.nonfinite) rows.push(['Infinite', c.nonfinite.toLocaleString('en-US')]);
  const pop = h('div', { class: 'pop', role: 'dialog', tabindex: '-1', 'aria-label': 'Stats for ' + c.name }, h('h4', { title: c.name }, c.name), h('dl', {}, rows.map(([k, v]) => [h('dt', {}, k), h('dd', { title: v }, v)])));
  wrap.append(pop);
  const wr = wrap.getBoundingClientRect(), tr = th.getBoundingClientRect();
  pop.style.left = Math.max(8, Math.min(tr.left - wr.left, wr.width - pop.offsetWidth - 8)) + 'px';
  pop.style.top = Math.min(tr.bottom - wr.top + 4, wr.height - pop.offsetHeight - 8) + 'px';
  pop.focus();
}

// ── Turns, steps, answer ─────────────────────────────────────────
function notice(text, err) {
  const n = h('div', { class: 'notice' + (err ? ' err' : '') }, err ? ic('alert', 16) : null, text);
  view.append(n); toBottom(); return n;
}
function clearEmpty() { const e = view.querySelector('.empty'); if (e) e.remove(); }
const userBubble = text => h('div', { class: 'userbub' }, h('div', {}, text));

function newTurn(question) {
  const t = { question, steps: [], text: '', el: h('div', { class: 'turn' }), stepsBox: h('div'), ans: h('div', { class: 'ans' }), foot: h('div', { class: 'foot' }) };
  if (question != null) t.el.append(userBubble(question));
  t.el.append(t.stepsBox, t.ans, t.foot); view.append(t.el);
  return t;
}
// "Selected file: x" and "Step 2: pandas code (fix after error)" become label + detail
function stepLabel(name) {
  let m = /^Selected file:\s*(.*)$/.exec(name); if (m) return { lbl: 'Picked file', strong: m[1] };
  m = /^Step (\d+):\s*(.*?)(?:\s*\((fix after error)\))?$/.exec(name); if (m) return { lbl: 'Step ' + m[1] + ' · ' + m[2], sub: m[3] };
  return { lbl: name || 'Step' };
}
function buildStep(step) {
  const run = step.status === 'run';
  const code = isCodeStep({ name: step.name, status: 'ok' });
  const L = stepLabel(step.name);
  const icon = run ? h('span', { class: 'st st-run' }, ic('loader', 14)) : step.status === 'error' ? h('span', { class: 'st st-err' }, ic('x', 13))
    : step.status === 'stopped' ? h('span', { class: 'st st-stop' }, ic('stop', 11)) : h('span', { class: 'st st-ok' }, ic('check', 13));
  const time = h('span', { class: 'time' }, step.ms != null ? fmtDuration(step.ms) : run && step.t0 ? fmtDuration(performance.now() - step.t0) : '');
  time._step = step;
  const hasBody = !!(step.input || step.content);
  const head = h(hasBody ? 'button' : 'div', { class: 'sh', 'aria-expanded': hasBody ? String(!!step.open) : null },
    icon, h('span', { class: 'lbl' }, L.lbl), L.strong ? h('span', { class: 'strong', title: L.strong }, L.strong) : null,
    L.sub ? h('span', { class: 'sub' }, L.sub) : null, step.status === 'stopped' ? h('span', { class: 'sub' }, 'stopped') : null,
    h('span', { class: 'grow' }), time, hasBody ? ic('chevron', 16, 'chev') : null);
  const el = h('div', { class: 'step' + (run ? ' run' : '') + (step.open ? ' open' : '') }, head);
  if (hasBody) head.onclick = () => { step.open = !step.open; paintStep(step); };
  if (hasBody && step.open) {
    if (step.input) {
      const pre = h('pre', {}, highlightPython(code ? step.input : '').map(([c, t]) => c ? h('span', { class: c }, t) : t));
      if (!code) pre.textContent = step.input;
      const copy = h('button', { class: 'sm', 'aria-label': 'Copy code' }, ic('copy', 14), 'Copy');
      copy.onclick = () => copyText(step.input, copy);
      el.append(h('div', { class: 'codewrap' }, h('div', { class: 'codebar' }, h('span', {}, code ? 'python (pandas)' : 'input'), h('span', { class: 'grow' }), copy), pre));
    }
    if (step.content) el.append(h('div', { class: 'outlbl' }, step.status === 'error' ? 'Error' : 'Output'), h('pre', { class: 'out' }, step.hl && step.hl.length ? splitRanges(step.content, step.hl).map(p => p.hit ? h('mark', { class: 'hit' }, p.text) : p.text) : step.content));
  }
  return el;
}
function paintStep(step) { const el = buildStep(step); if (step.el) step.el.replaceWith(el); step.el = el; }
function stepsBlock(steps) { return h('div', { class: 'steps' }, steps.map(s => (s.el = buildStep(s)))); }

// finished turn: steps collapse into one summary line
function collapseSteps(t) {
  t.stepsBox.replaceChildren();
  if (!t.steps.length) return;
  t.steps.forEach(s => { s.open = false; });
  const err = t.steps.some(s => s.status === 'error');
  const list = stepsBlock(t.steps); list.hidden = true;
  const line = h('button', { class: 'sumline', 'aria-expanded': 'false' }, h('span', { class: 'dotok' }, ic('check', 11)),
    t.steps.length + (t.steps.length === 1 ? ' step' : ' steps') + (t.total != null ? ' · ' + fmtDuration(t.total) : '') + (err ? ' · includes a retry' : '') + ' · computed with pandas', ic('chevron', 15, 'chev'));
  line.onclick = () => { list.hidden = !list.hidden; line.classList.toggle('open', !list.hidden); line.setAttribute('aria-expanded', String(!list.hidden)); };
  t.stepsBox.append(line, list);
  t.expandSteps = () => { if (list.hidden) line.click(); };
}

// link(text) returns a click handler when the number is in a pandas output, else null
function numNode(tag, props, text, link) {
  const go = link && link(text);
  if (!go) return h(tag, props, text);
  const btn = { class: 'numlink', tabindex: '0', role: 'button', title: 'Show this number in the pandas output',
    onclick: go, onkeydown: e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go(); } } };
  // no role=button on a table cell: the number goes in a span inside it
  if (tag === 'td') return h('td', props, h('span', btn, text));
  return h(tag, { ...props, ...btn, class: (props.class ? props.class + ' ' : '') + btn.class }, text);
}
function renderInline(p, text, link) { for (const part of inlineParts(text)) p.append(part.bold ? numNode('b', { class: 'num' }, part.text, link) : part.text); }
// final=false while the text is still being revealed: no buttons yet
function renderAnswer(el, text, final, link) {
  el.replaceChildren();
  for (const b of parseBlocks(text)) {
    if (b.type === 'text') { for (const para of b.text.split(/\n{2,}/)) { const p = h('p'); renderInline(p, para, link); el.append(p); } continue; }
    const d = displayTable(b.head, b.rows);
    const table = h('table', {}, h('thead', {}, h('tr', {}, b.head.map((c, k) => h('th', { class: d.numeric[k] ? 'r' : '' }, c)))),
      h('tbody', {}, d.cells.map(r => h('tr', {}, r.map((c, k) => numNode('td', { class: d.numeric[k] ? 'r' : '' }, c, d.numeric[k] ? link : null))))));
    const bar = h('div', { class: 'cardh' }, h('span', { class: 'grow' }, b.rows.length + (b.rows.length === 1 ? ' row' : ' rows')));
    const card = h('div', { class: 'card' }, bar, h('div', { class: 'tscroll' }, table));
    if (final) {
      const copy = h('button', { class: 'sm' }, ic('copy', 14), 'Copy as CSV');
      copy.onclick = () => copyText(tableToCsv(b.head, b.rows), copy);
      bar.append(copy);
      const cd = chartData(b.head, b.rows);
      if (cd) {
        const cb = h('button', { class: 'sm', 'aria-pressed': 'false' }, ic('chart', 14), 'Chart');
        let cw = null;
        cb.onclick = () => {
          if (cw) { cw.remove(); cw = null; } else {
            cw = h('div', { class: 'chartwrap' }, h('div', { class: 'ct' }, cd.valueHeader + ' by ' + cd.labelHeader),
              h('div', { class: 'cs' }, 'Drawn from the table above' + (cd.total > cd.labels.length ? ' · first ' + cd.labels.length + ' of ' + cd.total + ' rows' : '')));
            const tpl = document.createElement('template'); tpl.innerHTML = chartSvg(cd); cw.append(tpl.content);
            card.append(cw); cw.scrollIntoView({ block: 'nearest' });
          }
          cb.classList.toggle('on', !!cw); cb.setAttribute('aria-pressed', String(!!cw));
        };
        bar.append(cb);
      }
    }
    el.append(card);
  }
}

// Footer of a finished answer: check badge, copy, regenerate, follow-ups
async function finishTurn(t, { last, stopped }) {
  collapseSteps(t);
  renderAnswer(t.ans, t.text, true, numberLink(t));
  t.foot.replaceChildren();
  if (!t.text) return;
  const chk = stopped ? null : answerCheck(t.text, t.steps);
  if (chk) t.foot.append(h('div', { class: 'verify' + (chk.matched < chk.total ? ' partial' : ''), title: 'Compares the numbers in the answer with the saved pandas output, as printed. It does not prove the answer is correct, and a small whole number can match a row index.' },
    ic(chk.matched === chk.total ? 'check' : 'alert', 15), chk.matched + ' of ' + chk.total + (chk.total === 1 ? ' number' : ' numbers') + ' in the answer appear in the pandas output'));
  const copy = h('button', { class: 'sm', 'aria-label': 'Copy answer' }, ic('copy', 15), 'Copy');
  copy.onclick = () => copyText(t.text, copy);
  const acts = h('div', { class: 'actions' }, copy);
  if (last && t.question) {
    const re = h('button', { class: 'sm regen', 'aria-label': 'Regenerate answer' }, ic('refresh', 15), 'Regenerate');
    re.onclick = () => { if (!sendBtn.hidden && !historyLoading && !isBusy()) send(t.question); };
    acts.append(re);
  }
  t.foot.append(acts);
  if (last && !stopped) {
    const fsm = await followupSource();
    if (!t.el.isConnected) return;
    const first = parseBlocks(t.text).find(b => b.type === 'table');
    const qs = followups({ columns: fsm ? fsm.columns : [], head: first && first.head, rows: first && first.rows, question: t.question });
    if (qs.length) t.foot.append(h('div', { class: 'follow' }, h('div', { class: 'lbl' }, 'Follow-up'), h('div', { class: 'chips' }, qs.map(q => h('button', { class: 'chip', onclick: () => send(q) }, q)))));
  }
}
// Click an answer number: open the steps and mark the same value in the pandas output
function numberLink(t) {
  const codeSteps = () => t.steps.filter(isCodeStep);
  return text => {
    const n = numberOf(text);
    if (!n || !codeSteps().some(s => outputMatches(s.content || '', n).length)) return null;
    return () => {
      t.expandSteps();
      let first = null;
      for (const s of t.steps) {
        s.hl = isCodeStep(s) ? outputMatches(s.content || '', n) : [];
        if (s.hl.length) s.open = true;
        paintStep(s);
        first = first || (s.hl.length ? s.el : null);
      }
      const mark = first && first.querySelector('mark.hit');
      if (mark) mark.scrollIntoView({ block: 'center', behavior: 'smooth' });
    };
  };
}
async function followupSource() {
  const f = files[0]; if (!f) return null;
  try { return f.summary || (f.summary = await getSummary(sid, f.filename)); } catch (_) { return null; }
}

// Reveal streamed text at a steady pace: Gemini sends a short answer in a few big chunks,
// so appending each chunk as it lands would still look like one block. The backlog drains in about a second.
function makeReveal(t, live) {
  let target = '', shown = 0, raf = 0; const waiters = [];
  const draw = () => { const stick = atBottom(); renderAnswer(t.ans, target.slice(0, shown), false); t.text = target.slice(0, shown); if (stick) toBottom(); };
  const step = () => {
    raf = 0; if (!live()) { waiters.splice(0).forEach(f => f()); return; }
    const back = target.length - shown; if (back <= 0) return;
    shown = Math.min(target.length, shown + Math.max(2, Math.ceil(back / 20))); draw();
    if (shown < target.length) raf = requestAnimationFrame(step); else waiters.splice(0).forEach(f => f());
  };
  return {
    push(x) { target += x; if (!raf) raf = requestAnimationFrame(step); },
    // the final answer differs from what streamed: keep the common start, animate the rest
    replace(x) { let k = 0; while (k < shown && k < x.length && x[k] === target[k]) k++; target = x; shown = k; if (!raf) raf = requestAnimationFrame(step); },
    stop() { cancelAnimationFrame(raf); raf = 0; waiters.splice(0).forEach(f => f()); },
    // resolves once everything is shown (or after 3 s, e.g. a background tab pauses animation frames)
    drain() { return shown >= target.length ? Promise.resolve() : new Promise(res => { waiters.push(res); setTimeout(res, 3000); }); },
    finish() { this.stop(); shown = target.length; t.text = target; if (target) draw(); },
  };
}

// live elapsed time of running steps, measured here in the browser
setInterval(() => {
  document.querySelectorAll('.step.run .time').forEach(el => { const s = el._step; if (s && s.t0) el.textContent = fmtDuration(performance.now() - s.t0); });
}, 200);

const STOPPED_TEXT = 'Stopped before an answer.';
const STAGE = { orchestrate: 'Reading the question', plan_query: 'Planning the query', retrieval: 'Finding the files', verify_coverage: 'Checking the files cover it', solve: 'Working on it', format_answer: 'Writing the answer', direct_answer: 'Answering', no_files: 'Checking for files' };
// ── Send ─────────────────────────────────────────────────────────
async function send(text) {
  if (!text || historyLoading || uploading || indexingNow() || (sid && busy.has(sid))) return;
  let s;
  try { s = await ensureSession(); } catch (e) { clearEmpty(); notice('Could not start a thread: ' + e.message, true); return; }
  const thread = s, myGen = switchToken, live = () => switchToken === myGen;
  clearEmpty();
  view.querySelectorAll('.regen').forEach(b => b.remove());
  view.querySelectorAll('.follow').forEach(b => b.remove());
  view.querySelectorAll('.samples').forEach(b => b.remove());
  const ctl = new AbortController(); aborts.set(thread, ctl);
  busy.add(thread); setInput(''); syncComposer();
  const t = newTurn(text); toBottom();
  const reveal = makeReveal(t, live);
  const sentAt = performance.now();
  const start = { name: 'Starting', status: 'run', t0: performance.now() };
  let pseudo = true;
  const dropPseudo = () => { if (pseudo) { pseudo = false; live_box.replaceChildren(); t.stepsBox.replaceChildren(); } };
  let stage = null;  // the server's current node, shown with its own timer until the first real step or token
  const byId = new Map();
  const live_box = h('div', { class: 'steps' }); t.stepsBox.append(live_box);
  start.el = buildStep(start); live_box.append(start.el);
  const addStep = step => { dropPseudo(); if (!live_box.isConnected) t.stepsBox.append(live_box); t.steps.push(step); step.el = buildStep(step); live_box.append(step.el); };
  let stopped = false;
  try {
    const r = await fetch('/api/chat/stream', { method: 'POST', headers: { 'Content-Type': 'application/json' }, signal: ctl.signal, body: JSON.stringify({ session_id: thread, message: text }) });
    if (!r.ok) { const j = await r.json().catch(() => ({ detail: r.statusText })); if (live()) { dropPseudo(); notice('Error ' + r.status + ': ' + (j.detail || r.statusText), true); } return; }
    loadThreads();  // the thread has a title now, so it can be reopened while it streams
    const reader = r.body.getReader(), decoder = new TextDecoder(); let buffer = '';
    while (true) {
      const { value, done } = await reader.read(); if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const frames = buffer.split('\n\n'); buffer = frames.pop();
      for (const frame of frames) {
        if (!live()) continue;
        const line = frame.split('\n').find(x => x.startsWith('data: ')); if (!line) continue;
        let e; try { e = JSON.parse(line.slice(6)); } catch (_) { continue; }
        const stick = atBottom();
        if (e.event === 'token') { dropPseudo(); live_box.hidden = false; reveal.push(e.text); }
        else if (e.event === 'replace') { dropPseudo(); reveal.replace(e.text); }
        else if (e.event === 'node_start') {
          if (pseudo && STAGE[e.node]) {
            if (stage) { stage.status = 'ok'; stage.ms = performance.now() - stage.t0; paintStep(stage); } else start.el.remove();
            stage = { name: STAGE[e.node], status: 'run', t0: performance.now() }; stage.el = buildStep(stage); live_box.append(stage.el);
          }
        }
        else if (e.event === 'tool_start') {
          const code = isCodeStep({ name: e.name, status: 'ok' });
          const step = { id: e.id, name: e.name, input: e.input == null ? '' : typeof e.input === 'string' ? e.input : JSON.stringify(e.input, null, 2), content: '', status: 'run', t0: performance.now(), open: code };
          byId.set(e.id, step); addStep(step);
        } else if (e.event === 'tool_result') {
          let step = byId.get(e.id);
          if (!step) { step = { id: e.id, name: e.name, input: '', status: 'run', t0: performance.now() }; byId.set(e.id, step); addStep(step); }
          step.status = e.status === 'error' ? 'error' : 'ok'; step.content = e.content == null ? '' : String(e.content); step.ms = performance.now() - step.t0; paintStep(step);
        } else if (e.event === 'error') {
          dropPseudo(); notice([e.reason, e.detail || e.message].filter(Boolean).join(': ') || 'Unknown error', true);
        }
        if (stick) toBottom();
      }
    }
    if (live()) { await reveal.drain(); if (live()) reveal.finish(); }
    loadThreads();
  } catch (err) {
    if (err.name === 'AbortError') stopped = true;
    else if (live()) { reveal.finish(); dropPseudo(); notice('The connection was interrupted: ' + err.message, true); }
  } finally {
    reveal.stop();
    busy.delete(thread); aborts.delete(thread); 
    t.total = performance.now() - sentAt;  // wall time from Send to the end, measured in the browser
    if (live()) {
      if (stopped) {
        reveal.finish();
        for (const st of t.steps) if (st.status === 'run') { st.status = 'stopped'; st.ms = null; }
        dropPseudo();
        await finishTurn(t, { last: true, stopped: true });
        t.foot.append(h('div', { class: 'notice' }, ic('stop', 14), t.text ? 'Stopped. The partial answer above is not complete.' : STOPPED_TEXT));
      } else {
        for (const st of t.steps) if (st.status === 'run') { st.status = 'error'; st.ms = null; }
        dropPseudo();
        await finishTurn(t, { last: true, stopped: false });
      }
    } else if (sid === thread) {
      if (stopped) await sleep(1000);  // the server closes a stopped turn once it notices the disconnect
      loadHistory(thread, switchToken, true);
    }  // user came back mid-stream: show the finished answer
    syncComposer();
  }
  toBottom();
}

// ── Thread switching and history ─────────────────────────────────
function resetView() {
  view.replaceChildren(); files = []; closePanel(); closePop(); watchIndexing.started = 0; indexWait = null; clearTimeout(watchIndexing.timer);
  summaryCache.clear();
}
function renderEmpty() {
  const samples = ['Which region had the highest total revenue?', 'Compute total revenue per month, then tell me which month was highest and which was lowest.', 'Show a table of total revenue by product, with each product’s share of the total.'];
  view.replaceChildren(h('div', { class: 'empty' },
    h('h1', {}, 'What would you like to know about your data?'),
    h('p', { class: 'sub' }, 'Attach a CSV or Excel file, then ask in plain English.'),
    h('button', { class: 'trysample', onclick: trySample }, ic('table', 16), 'Try sample data'),
    h('div', { class: 'samples' }, h('div', { class: 'lbl' }, 'Or attach your file, then try a question like'),
      samples.map(q => h('button', { class: 'sq', onclick: () => setInput(q) }, ic('msg', 16), q))),
    h('div', { class: 'dropnote' }, ic('upload', 16), 'Or drop a .csv or .xlsx file anywhere on this page')));
}
// Uploads the bundled synthetic CSV (static/sample_sales.csv) and puts a suggested question in the box
async function trySample() {
  const btn = document.querySelector('.trysample'); if (btn) btn.disabled = true;
  try {
    const r = await fetch('/static/sample_sales.csv');
    if (!r.ok) throw new Error('HTTP ' + r.status);
    await ensureSession();
    const token = switchToken;
    await uploadOne(new File([await r.blob()], 'sample_sales.csv', { type: 'text/csv' }));
    if (token !== switchToken || !sid) return;
    const sm = await getSummary(sid, 'sample_sales.csv').catch(() => null);
    if (sm && sm.suggestions[0]) setInput(sm.suggestions[0]);
  } catch (e) { clearEmpty(); notice('Could not load the sample data: ' + e.message, true); }
}
function newChat() {
  switchToken++; sid = null; historyLoading = false; resetView(); renderEmpty(); renderThreads(); renderHeader(); syncComposer(); setInput('');
}
async function switchSession(target) {
  if (target === sid) return;
  const token = ++switchToken;
  sid = target; resetView(); historyLoading = true; syncComposer(); renderThreads(); renderHeader();
  const status = busy.has(target) ? notice('Still answering… the reply will appear when it is done') : null;
  try { await Promise.all([loadFiles(target, token), loadHistory(target, token, false, status)]); }
  finally { if (token === switchToken) { historyLoading = false; syncComposer(); } }
}
function showThread(history) {
  view.replaceChildren();
  let t = null;
  const turns = [];
  for (const m of history) {
    if (m.role === 'user') { t = newTurn(m.text); turns.push(t); }
    else if (m.stopped) { if (!t || t.text) { t = newTurn(null); turns.push(t); } t.stopped = m.failed ? 'failed' : true; }
    else { if (!t || t.text) { t = newTurn(null); turns.push(t); } t.text = m.text; t.steps = (m.steps || []).map(s => ({ ...s, status: s.status === 'error' ? 'error' : 'ok', ms: null })); }
  }
  return turns;
}
// Render a thread's stored messages; a newer switch wins. reload=true replaces what is on screen.
async function loadHistory(forSid, token, reload, status) {
  let history;
  try { history = await api('/api/session/' + forSid + '/messages'); } catch (_) { return; }
  if (token !== switchToken || sid !== forSid) return;
  if (reload && busy.has(forSid)) return;
  if (!history.length) { if (!files.length && !view.querySelector('.turn')) renderEmpty(); return; }
  const turns = showThread(history);
  for (let i = 0; i < turns.length; i++) { await finishTurn(turns[i], { last: i === turns.length - 1, stopped: false }); if (turns[i].stopped) turns[i].foot.append(h('div', { class: 'notice' }, ic('stop', 14), turns[i].stopped === 'failed' ? 'Ended with an error before an answer.' : STOPPED_TEXT)); }
  if (status && busy.has(forSid)) view.append(status);
  toBottom();
}

// ── Boot ─────────────────────────────────────────────────────────
renderEmpty(); syncComposer();
loadThreads();
fetch('/api/info').then(r => r.json()).then(i => { $('#sfoot').textContent = 'CSV / XLSX · ' + i.model + ' · ' + i.execution + ' execution'; }).catch(() => {});
