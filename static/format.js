// Thousands separators for numbers in answer tables, matching the prose ("6440" -> "6,440").
// Left alone: years, ids/codes/dates (by header), leading-zero and +prefixed codes, month strings like 2025-06, values under 1000.
// The header is split into words (snake_case, kebab-case, spaces, camelCase) and tested for id-like words.
// "number" / "no" count only as the last word after another word ("order number", "Invoice No"), so "Number of orders" is a count.
const ID_WORDS = new Set(['year', 'id', 'code', 'zip', 'postal', 'phone', 'sku', 'date', 'month', 'quarter', 'week', 'period',
  'mã', 'năm', 'tháng', 'quý', 'sđt', 'sdt']);
const ID_VI = /^số (hóa đơn|hoá đơn|điện thoại|tài khoản|chứng từ|hợp đồng|cmnd|cccd)/;  // not bare "số đơn": "Số đơn hàng" is a count
const AGGREGATE = new Set(['total', 'average', 'avg', 'mean', 'max', 'min', 'sum']);
const isIdHeader = header => {
  const words = header.normalize('NFC').split(/[\s_-]+|(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])/).filter(Boolean).map(w => w.toLowerCase().replace(/\.$/, ''));  // "No." is "no"
  const last = words[words.length - 1];
  return words.some(w => ID_WORDS.has(w)) || (words.length > 1 && (last === 'no' || last === 'number') && !AGGREGATE.has(words[words.length - 2]))
    || ID_VI.test(words.join(' '));
};

function fmtCell(text) {
  const m = /^([-+]?)(\d+)(\.\d+)?(\s*%)?$/.exec(text.trim());
  if (!m || m[1] === '+' || m[2].length < 4 || m[2][0] === '0') return text;
  return m[1] + m[2].replace(/\B(?=(\d{3})+(?!\d))/g, ',') + (m[3] || '') + (m[4] || '');
}

// header: the column title; cells: its body cells as strings. Returns the cells to display.
function fmtColumn(header, cells) {
  if (isIdHeader(header)) return cells;
  const valued = cells.map(c => c.trim()).filter(c => /^[-+]?(\d+|\d{1,3}(,\d{3})+)(\.\d+)?$/.test(c));  // only plain numbers count: empty, "Total", "2024 (est.)" do not
  if (valued.length && valued.every(c => /^\d{4}$/.test(c) && +c >= 1900 && +c <= 2100)) return cells;  // a year column: whole numbers only
  return cells.map(fmtCell);
}

if (typeof module !== 'undefined') module.exports = { fmtCell, fmtColumn };
