// Thousands separators for numbers in answer tables, matching the prose ("6440" -> "6,440").
// Left alone: years, ids/codes/dates (by header), leading-zero codes, month strings like 2025-06, values under 1000.
const ID_HEADER = /\b(year|id|code|zip|phone|date|month|quarter|week|period)\b|_id$/i;

function fmtCell(text) {
  const m = /^([-+]?)(\d+)(\.\d+)?(\s*%)?$/.exec(text.trim());
  if (!m || m[2].length < 4 || m[2][0] === '0') return text;
  return m[1] + m[2].replace(/\B(?=(\d{3})+(?!\d))/g, ',') + (m[3] || '') + (m[4] || '');
}

// header: the column title; cells: its body cells as strings. Returns the cells to display.
function fmtColumn(header, cells) {
  if (ID_HEADER.test(header)) return cells;
  if (cells.length && cells.every(c => /^\d{4}$/.test(c.trim()) && +c >= 1900 && +c <= 2100)) return cells;  // a year column
  return cells.map(fmtCell);
}

if (typeof module !== 'undefined') module.exports = { fmtCell, fmtColumn };
