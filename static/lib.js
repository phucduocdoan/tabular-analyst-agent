// Pure helpers of the chat UI (no DOM), loaded by the page and by the node tests.
// Everything here works on plain strings and arrays; app.js turns the results into DOM nodes with textContent.
const _fmt = typeof fmtColumn !== 'undefined' ? { fmtCell, fmtColumn } : require('./format.js');

// ── Pipe tables in answer text ───────────────────────────────────
const pipeCells = l => l.trim().replace(/^\|/, '').replace(/(^|[^\\])\|$/, '$1').split(/(?<!\\)\|/).map(c => c.replace(/\\\|/g, '|').trim());
const isPipeRow = l => l.includes('|') && l.trim().length > 1;
const isPipeSep = (l, n) => { const c = pipeCells(l); return l.includes('|') && c.length === n && c.every(x => /^:?-+:?$/.test(x)); };
// A number as printed: plain digits or comma groups of three, optional decimals. "1,2,3" and "1.2.3" are not numbers.
const NUM_BODY = String.raw`(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?`;
const NUM_CELL = new RegExp(String.raw`^[-+]?(?:${NUM_BODY}|\.\d+)\s*%?$`);

// Split an answer into text blocks and pipe tables: [{type:'text',text} | {type:'table',head,rows}].
function parseBlocks(text) {
  const lines = text.split('\n'), blocks = []; let buf = [];
  const flush = () => { const t = buf.join('\n').trim(); if (t) blocks.push({ type: 'text', text: t }); buf = []; };
  for (let i = 0; i < lines.length; i++) {
    if (isPipeRow(lines[i]) && i + 1 < lines.length && isPipeSep(lines[i + 1], pipeCells(lines[i]).length)) {
      flush();
      const head = pipeCells(lines[i]), n = head.length, lead = lines[i].trim().startsWith('|');  // piped header => piped rows
      let j = i + 2;
      while (j < lines.length && isPipeRow(lines[j]) && pipeCells(lines[j]).length === n && (lead ? lines[j].trim().startsWith('|') : true)) j++;
      const rows = lines.slice(i + 2, j).map(l => { const c = pipeCells(l); return Array.from({ length: n }, (_, k) => c[k] ?? ''); });
      blocks.push({ type: 'table', head, rows });
      i = j - 1;
    } else buf.push(lines[i]);
  }
  flush();
  return blocks;
}

// Cells as displayed (thousands separators) and which columns are numeric (right-aligned).
function displayTable(head, rows) {
  const cols = head.map((h, k) => _fmt.fmtColumn(h, rows.map(r => r[k] ?? '')));
  return { cells: rows.map((_, i) => cols.map(c => c[i])), numeric: head.map((_, k) => rows.length > 0 && cols[k].every(c => NUM_CELL.test(c))) };
}

function tableToCsv(head, rows) {
  // a text cell that a spreadsheet would run as a formula gets a leading quote
  const safe = c => /^[=+\-@\t\r]/.test(c) && c.trim() !== '-' && !NUM_CELL.test(c.trim()) ? "'" + c : c;
  const q = c => { c = safe(c); return /[",\r\n]/.test(c) ? '"' + c.replace(/"/g, '""') + '"' : c; };
  return [head, ...rows].map(r => r.map(q).join(',')).join('\n');
}

// "**bold**" is the only inline markup shown; everything else stays literal text.
function inlineParts(text) {
  return text.split(/\*\*(.+?)\*\*/).map((t, i) => ({ text: t, bold: i % 2 === 1 })).filter(p => p.text);
}

// ── Answer check: how many numbers of the answer appear in the saved pandas output ──
// Same boundaries on both sides: a number is not part of a word, a date, a code or a comma list.
const ANSWER_NUM = new RegExp(String.raw`(?<![\w.,/-]|(?<![\w.])\d{1,2}:)[-+]?${NUM_BODY}(?![\w-]|[.,/:]\d)`, 'g');
const OUTPUT_NUM = new RegExp(String.raw`(?<![\w.,]|\w[-/]|(?<![\w.])\d{1,2}:)-?${NUM_BODY}(?![\w]|[.,/:-]\d)`, 'g');
const toNumber = s => parseFloat(s.replace(/,/g, ''));
const isCodeStep = s => /pandas code/i.test(s.name || '') && s.status !== 'error';

function answerNumbers(text) {
  const clean = text.split('\n').map(l => l.replace(/^\s*\d+[.)]\s/, '')).join('\n');  // list numbering is not data
  return [...clean.matchAll(ANSWER_NUM)].map(m => {
    const raw = m[0];
    return { raw, value: toNumber(raw), decimals: (raw.split('.')[1] || '').length, pct: /^[ \u00a0]*%/.test(clean.slice(m.index + raw.length, m.index + raw.length + 8)) };
  });
}

// null when there is nothing to check (no numbers in the answer, or no successful pandas step).
// An answer number counts as found when the same value is in the output; a rounded one (at least one decimal)
// also counts when some output value rounds to it; a percentage also matches the fraction (53.96% or 54% vs 0.5396).
// It does not say the answer is correct.
function answerCheck(answerText, steps) {
  const outputs = (steps || []).filter(isCodeStep).map(s => s.content || '');
  const nums = answerNumbers(answerText);
  if (!outputs.length || !nums.length) return null;
  const hit = n => outputs.some(o => outputMatches(o, n).length > 0);
  return { matched: nums.filter(hit).length, total: nums.length };
}

const sameNum = (a, b) => Math.abs(a - b) <= 1e-9 * Math.max(1, Math.abs(a), Math.abs(b));
// Where in a pandas output the answer number n ({value, decimals}) appears: [{start, end}]
function outputMatches(text, n) {
  const out = [];
  // rounded to the digits shown: any decimals; a percentage also matches the fraction ("54%" is 0.5396)
  const close = v => sameNum(v, n.value) || (n.decimals > 0 && sameNum(+v.toFixed(n.decimals), n.value));
  const closePct = v => sameNum(v, n.value) || sameNum(+v.toFixed(n.decimals), n.value);  // the fraction, rounded to the shown digits
  for (const m of text.matchAll(OUTPUT_NUM)) {
    const v = toNumber(m[0]);
    if (Number.isFinite(v) && (close(v) || (n.pct && closePct(v * 100)))) out.push({ start: m.index, end: m.index + m[0].length });
  }
  return out;
}
// A shown answer number ("6,440", "53.96%") as {value, decimals}; null when the text is not one number
function numberOf(text) {
  const t = text.trim();
  if (!NUM_CELL.test(t)) return null;
  const raw = t.replace('%', '').trim();
  const value = toNumber(raw);
  return Number.isFinite(value) ? { value, decimals: (raw.split('.')[1] || '').length, pct: t.endsWith('%') } : null;
}
// text cut at the ranges: [{text, hit}]
function splitRanges(text, ranges) {
  const out = []; let at = 0;
  for (const r of ranges) { if (r.start > at) out.push({ text: text.slice(at, r.start), hit: false }); out.push({ text: text.slice(r.start, r.end), hit: true }); at = r.end; }
  if (at < text.length) out.push({ text: text.slice(at), hit: false });
  return out;
}
// Sorted copy of preview rows by column k. Numeric columns compare as numbers; empty cells always go last.
function sortRows(rows, k, dir, numeric) {
  const sign = dir === 'desc' ? -1 : 1;
  const key = r => numeric ? toNumber(String(r[k]).replace(/,/g, '')) : String(r[k]).toLowerCase();
  const empty = r => String(r[k]).trim() === '' || (numeric && !Number.isFinite(key(r)));
  return rows.map((r, i) => [r, i]).sort(([a, i], [b, j]) => {
    if (empty(a) || empty(b)) return empty(a) === empty(b) ? i - j : empty(a) ? 1 : -1;
    const ka = key(a), kb = key(b);
    return (ka < kb ? -sign : ka > kb ? sign : 0) || i - j;
  }).map(x => x[0]);
}

// ── Chart from a result table ────────────────────────────────────
const MAX_BARS = 12;
const cellNumber = c => NUM_CELL.test(c.trim()) ? toNumber(c.replace('%', '')) : NaN;

// First numeric column of the table against its first column; null when there is nothing to chart.
function chartData(head, rows) {
  if (rows.length < 2 || rows.length > 40 || head.length < 2) return null;
  const k = head.findIndex((_, i) => i > 0 && rows.every(r => Number.isFinite(cellNumber(r[i] ?? ''))));
  if (k < 0) return null;
  const shown = rows.slice(0, MAX_BARS);
  return {
    labelHeader: head[0], valueHeader: head[k], total: rows.length,
    labels: shown.map(r => r[0]), values: shown.map(r => cellNumber(r[k])),
  };
}

const escXml = s => String(s).replace(/[&<>"']/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
const fmtNum = (n, dec = 2) => _fmt.fmtCell(String(+n.toFixed(dec)));

function niceStep(raw) {
  const p = Math.pow(10, Math.floor(Math.log10(raw))), f = raw / p;
  return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10) * p;
}

const _fmtNum = fmtNum;
function chartSvg(d) {
  const W = 640, left = 44, top = 19, base = 124, plotH = base - top;
  const lo = Math.min(0, ...d.values), hi = Math.max(0, ...d.values), span = hi - lo || 1;
  const y = v => base - ((v - lo) / span) * plotH;
  const n = d.values.length, slot = (W - left) / n, bw = Math.min(96, slot * 0.55);
  const tilt = d.labels.some(l => l.length * 6.6 > slot - 6);
  const H = tilt ? 190 : 150;
  const step = niceStep(span / 3), out = [];
  const dec = Math.min(8, Math.max(2, 1 - Math.floor(Math.log10(step))));  // small ranges need more digits than 2
  const fmtNum = n => _fmtNum(n, dec);
  for (let t = Math.ceil(lo / step) * step; t <= hi + 1e-9; t += step) {
    out.push(`<line x1="${left}" x2="${W}" y1="${y(t)}" y2="${y(t)}" stroke="#ececE7"/><text x="${left - 8}" y="${y(t) + 4}" text-anchor="end" font-size="11.5" fill="#5f6773">${fmtNum(t)}</text>`);
  }
  d.values.forEach((v, i) => {
    const x = left + slot * i + (slot - bw) / 2, cx = x + bw / 2, yv = y(v), y0 = y(0);
    const label = d.labels[i], maxCh = tilt ? 22 : Math.max(4, Math.floor(slot / 7.2));
    const short = label.length > maxCh ? label.slice(0, maxCh - 1) + '…' : label;
    out.push(`<rect x="${x}" y="${Math.min(yv, y0)}" width="${bw}" height="${Math.max(1, Math.abs(y0 - yv))}" rx="4" fill="#2b59c3"><title>${escXml(label)}: ${fmtNum(v)}</title></rect>`);
    if (slot >= 44) out.push(`<text x="${cx}" y="${(v >= 0 ? yv - 6 : yv + 15)}" text-anchor="middle" font-size="12.5" font-weight="600" fill="#1f2328">${fmtNum(v)}</text>`);
    out.push(tilt
      ? `<text x="${cx}" y="142" text-anchor="end" font-size="12" fill="#5f6773" transform="rotate(-35 ${cx} 142)">${escXml(short)}</text>`
      : `<text x="${cx}" y="142" text-anchor="middle" font-size="12.5" fill="#5f6773">${escXml(short)}</text>`);
  });
  const aria = escXml(`Bar chart of ${d.valueHeader} by ${d.labelHeader}. ` + d.labels.map((l, i) => `${l} ${fmtNum(d.values[i])}`).join(', '));
  return `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="${aria}" style="display:block;margin-top:6px;font-family:inherit">${out.join('')}</svg>`;
}

// ── Python highlighting: tokens [cssClass, text]; class '' is plain ──
const PY_KEYWORDS = new Set('and as assert async await break class continue def del elif else except finally for from global if import in is lambda not or pass raise return try while with yield True False None print'.split(' '));
const PY_TOKEN = /(#[^\n]*)|("""[\s\S]*?"""|'''[\s\S]*?'''|(?:[rRbBfFuU]{1,2})?(?:"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'))|(\b\d[\d_]*\.?\d*(?:[eE][-+]?\d+)?\b)|([A-Za-z_]\w*)/g;

function highlightPython(code) {
  const out = []; let last = 0, m;
  const push = (cls, text) => { if (text) out.push([cls, text]); };
  PY_TOKEN.lastIndex = 0;
  while ((m = PY_TOKEN.exec(code))) {
    push('', code.slice(last, m.index));
    if (m[1]) push('c', m[0]);
    else if (m[2]) push('s', m[0]);
    else if (m[3]) push('n', m[0]);
    else push(PY_KEYWORDS.has(m[0]) ? 'k' : /^\s*\(/.test(code.slice(PY_TOKEN.lastIndex, PY_TOKEN.lastIndex + 8)) ? 'f' : '', m[0]);
    last = PY_TOKEN.lastIndex;
  }
  push('', code.slice(last));
  return out;
}

// ── Time, thread list, export, suggestions ───────────────────────
function fmtDuration(ms) {
  if (ms < 100) return '<0.1 s';
  if (ms < 59950) return (ms / 1000).toFixed(1) + ' s';
  const sec = Math.round(ms / 1000);
  return Math.floor(sec / 60) + ' m ' + (sec % 60) + ' s';
}

// Sidebar groups by the local day of created_at (the server stores UTC without a zone suffix).
function groupThreads(threads, nowMs) {
  const day = ms => { const d = new Date(ms); return Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()); };
  const groups = [];
  for (const t of threads) {
    const ago = Math.round((day(nowMs) - day(Date.parse(t.created_at + 'Z'))) / 86400000);
    const label = ago <= 0 ? 'Today' : ago === 1 ? 'Yesterday' : ago <= 7 ? 'Previous 7 days' : 'Older';
    const g = groups.find(x => x.label === label) || (groups.push({ label, items: [] }), groups[groups.length - 1]);
    g.items.push(t);
  }
  return groups;
}

function splitMatch(text, q) {
  const i = q ? text.toLowerCase().indexOf(q.toLowerCase()) : -1;
  if (i < 0) return [{ text, hit: false }];
  return [{ text: text.slice(0, i), hit: false }, { text: text.slice(i, i + q.length), hit: true }, { text: text.slice(i + q.length), hit: false }].filter(p => p.text);
}

// a code fence longer than any backtick run inside the content
const fence = s => '`'.repeat(Math.max(3, ...(s.match(/`+/g) || []).map(r => r.length + 1)));
function threadToMarkdown(title, messages) {
  const parts = ['# ' + title, ''];
  for (const m of messages) {
    parts.push(m.role === 'user' ? '## You' : '## Assistant', '');
    for (const s of m.steps || []) {
      parts.push('**' + s.name + '**', '');
      if (s.input && isCodeStep({ ...s, status: 'ok' })) { const f = fence(s.input); parts.push(f + 'python', s.input, f, ''); }
      if (s.content && isCodeStep({ ...s, status: 'ok' })) { const f = fence(s.content); parts.push('Output:', '', f + 'text', s.content, f, ''); }
    }
    parts.push(m.stopped ? '_' + (m.failed ? 'Ended with an error before an answer.' : 'Stopped before an answer.') + '_' : m.text, '');
  }
  return parts.join('\n');
}

// Template follow-ups from the file's columns and the answer's table. Not model output.
// ctx: {columns: [{name,type,unique}], head, rows (the answer's first table, if any), question}
function followups(ctx) {
  const cols = ctx.columns || [];
  const idLike = n => /(^|[_\s-])(id|code|zip|phone|year|index|no)($|[_\s-])/i.test(n);
  const measures = cols.filter(c => (c.type === 'integer' || c.type === 'decimal') && !idLike(c.name)).map(c => c.name);
  const cats = cols.filter(c => c.type === 'text' && c.unique > 1 && c.unique <= 50 && !idLike(c.name) && !/date/i.test(c.name)).map(c => c.name);
  const dates = cols.filter(c => c.type === 'date' || (c.type === 'text' && /date/i.test(c.name))).map(c => c.name);
  const q = (ctx.question || '').toLowerCase();
  const used = n => q.includes(n.toLowerCase());
  const m1 = measures.find(used) || measures[0], m2 = measures.find(m => !used(m)) || measures[1];
  const grouped = ctx.head && ctx.head.length ? cats.find(c => c.toLowerCase() === ctx.head[0].toLowerCase()) : undefined;
  const top = ctx.rows && ctx.rows[0] ? ctx.rows[0][0] : '';
  const other = cats.find(c => c !== grouped && !used(c));
  const c0 = grouped || cats.find(c => !used(c)) || cats[0];
  const out = [];
  if (grouped && top && other && m1) out.push(`Which ${other} has the highest total ${m1} for ${top}?`);
  if (c0 && m2) out.push(`What is the average ${m2} by ${c0}?`);
  if (dates.length && m1) out.push(`How does total ${m1} change by month of ${dates[0]}?`);
  if (c0) out.push(`How many rows are there per ${c0}?`);
  const seen = new Set([q.trim()]);
  return out.filter(s => !seen.has(s.toLowerCase()) && seen.add(s.toLowerCase())).slice(0, 3);
}

const fmtBytes = n => n < 1024 ? n + ' B' : n < 1048576 ? (n / 1024).toFixed(1) + ' KB' : (n / 1048576).toFixed(1) + ' MB';

if (typeof module !== 'undefined') module.exports = { parseBlocks, displayTable, tableToCsv, inlineParts, answerNumbers, answerCheck, chartData, chartSvg, highlightPython, fmtDuration, groupThreads, splitMatch, threadToMarkdown, followups, fmtBytes, escXml, outputMatches, numberOf, splitRanges, sortRows };
