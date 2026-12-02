// Thousands separators for numbers in answer tables, matching the prose ("6440" -> "6,440").
// Left alone: years, ids/codes/dates (by header), leading-zero and +prefixed codes, month strings like 2025-06, values under 1000.
// The header is split into words (snake_case, kebab-case, spaces, camelCase) and each word is tested.
const ID_WORDS = new Set(['year', 'id', 'code', 'zip', 'postal', 'phone', 'sku', 'no', 'number', 'account', 'invoice',
  'date', 'month', 'quarter', 'week', 'period', 'mã', 'năm', 'tháng', 'quý', 'sđt', 'sdt']);
const isIdHeader = header => header.normalize('NFC').split(/[\s_-]+|(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])/)
  .some(w => ID_WORDS.has(w.toLowerCase()));

function fmtCell(text) {
  const m = /^([-+]?)(\d+)(\.\d+)?(\s*%)?$/.exec(text.trim());
  if (!m || m[1] === '+' || m[2].length < 4 || m[2][0] === '0') return text;
  return m[1] + m[2].replace(/\B(?=(\d{3})+(?!\d))/g, ',') + (m[3] || '') + (m[4] || '');
}

// header: the column title; cells: its body cells as strings. Returns the cells to display.
function fmtColumn(header, cells) {
  if (isIdHeader(header)) return cells;
  const numeric = cells.map(c => c.trim()).filter(c => /^\d+$/.test(c));  // empty and text cells ("Total") do not count
  if (numeric.length && numeric.every(c => /^\d{4}$/.test(c) && +c >= 1900 && +c <= 2100)) return cells;  // a year column
  return cells.map(fmtCell);
}

if (typeof module !== 'undefined') module.exports = { fmtCell, fmtColumn };
