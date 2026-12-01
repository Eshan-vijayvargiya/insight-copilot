// Small, dependency-free SVG charts for query results: bar, line and donut.
// Pure functions that return SVG text, so they are unit-tested in Node (tests/js/chart.test.mjs).

const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const short = (s, n = 22) => { s = String(s ?? ""); return s.length > n ? s.slice(0, n - 1) + "…" : s; };
const num = v => (typeof v === "number" && isFinite(v) ? v : Number(v));

export function fmt(v) {
  if (v === null || v === undefined || v === "") return "–";
  const n = num(v);
  if (!isFinite(n)) return esc(v);
  const a = Math.abs(n);
  if (a >= 1e6) return (n / 1e6).toFixed(2).replace(/\.?0+$/, "") + "M";
  if (a >= 1000) return Math.round(n).toLocaleString("en-US");
  if (Number.isInteger(n)) return String(n);
  return a >= 10 ? n.toFixed(1) : n.toFixed(2);
}

const frame = (w, h, title, body) =>
  `<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="${esc(title)}" xmlns="http://www.w3.org/2000/svg">` +
  `<title>${esc(title)}</title>${body}</svg>`;

export function bar(rows, xi, yi, title, W = 640) {
  rows = rows.slice(0, 15);
  const label = W < 480 ? 118 : 180, row = 30, top = 8, plot = W - label - (W < 480 ? 54 : 70);
  const max = Math.max(...rows.map(r => Math.abs(num(r[yi]) || 0)), 1);
  const body = rows.map((r, i) => {
    const v = num(r[yi]) || 0, w = Math.max(2, (Math.abs(v) / max) * plot), y = top + i * row;
    return `<text class="lbl" x="${label - 10}" y="${y + 19}" text-anchor="end">${esc(short(r[xi], W < 480 ? 15 : 22))}</text>` +
      `<rect class="bar${v < 0 ? " neg" : ""}" x="${label}" y="${y + 5}" width="${w.toFixed(1)}" height="${row - 10}" rx="5">` +
      `<title>${esc(r[xi])}: ${fmt(v)}</title></rect>` +
      `<text class="val" x="${(label + w + 8).toFixed(1)}" y="${y + 19}">${fmt(v)}</text>`;
  }).join("");
  return frame(W, top * 2 + rows.length * row, title, body);
}

export function line(rows, xi, yi, title, W = 640) {
  const H = W < 480 ? 240 : 280, L = 56, R = 16, T = 16, B = 40;
  const vals = rows.map(r => num(r[yi]) || 0);
  const lo = Math.min(0, ...vals), hi = Math.max(...vals, lo + 1);
  const X = i => L + (rows.length === 1 ? (W - L - R) / 2 : (i * (W - L - R)) / (rows.length - 1));
  const Y = v => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
  const grid = [0, 1, 2, 3, 4].map(k => {
    const v = lo + ((hi - lo) * k) / 4;
    return `<line class="grid" x1="${L}" x2="${W - R}" y1="${Y(v).toFixed(1)}" y2="${Y(v).toFixed(1)}"/>` +
      `<text class="axis" x="${L - 8}" y="${(Y(v) + 4).toFixed(1)}" text-anchor="end">${fmt(v)}</text>`;
  }).join("");
  const step = Math.max(1, Math.ceil(rows.length / (W < 480 ? 4 : 8)));
  const ticks = rows.map((r, i) => (i % step === 0 || i === rows.length - 1)
    ? `<text class="axis" x="${X(i).toFixed(1)}" y="${H - 14}" text-anchor="middle">${esc(short(r[xi], 10))}</text>` : "").join("");
  const pts = vals.map((v, i) => `${X(i).toFixed(1)},${Y(v).toFixed(1)}`).join(" ");
  const area = `<polygon class="area" points="${X(0).toFixed(1)},${Y(lo).toFixed(1)} ${pts} ${X(vals.length - 1).toFixed(1)},${Y(lo).toFixed(1)}"/>`;
  const dots = vals.map((v, i) => `<circle class="dot" cx="${X(i).toFixed(1)}" cy="${Y(v).toFixed(1)}" r="3.5">` +
    `<title>${esc(rows[i][xi])}: ${fmt(v)}</title></circle>`).join("");
  return frame(W, H, title, grid + ticks + area + `<polyline class="line" points="${pts}"/>` + dots);
}

export function pie(rows, xi, yi, title) {
  let parts = rows.map(r => [r[xi], Math.max(0, num(r[yi]) || 0)]).sort((a, b) => b[1] - a[1]);
  if (parts.length > 8) parts = [...parts.slice(0, 7), ["Other", parts.slice(7).reduce((s, p) => s + p[1], 0)]];
  const total = parts.reduce((s, p) => s + p[1], 0) || 1, cx = 130, cy = 130, r = 105, ir = 62;
  let angle = -Math.PI / 2;
  const pt = (a, rad) => `${(cx + rad * Math.cos(a)).toFixed(2)} ${(cy + rad * Math.sin(a)).toFixed(2)}`;
  const slices = parts.map(([k, v], i) => {
    const share = v / total, a0 = angle, a1 = angle + Math.min(share, 0.9999) * 2 * Math.PI, big = share > 0.5 ? 1 : 0;
    angle += share * 2 * Math.PI;
    const d = `M ${pt(a0, r)} A ${r} ${r} 0 ${big} 1 ${pt(a1, r)} L ${pt(a1, ir)} A ${ir} ${ir} 0 ${big} 0 ${pt(a0, ir)} Z`;
    return `<path class="slice s${i}" d="${d}"><title>${esc(k)}: ${fmt(v)} (${Math.round(share * 100)}%)</title></path>`;
  }).join("");
  const legend = parts.map(([k, v], i) => `<rect class="slice s${i}" x="290" y="${28 + i * 28}" width="14" height="14" rx="3"/>` +
    `<text class="lbl" x="312" y="${40 + i * 28}">${esc(short(k, 26))}</text>` +
    `<text class="val" x="630" y="${40 + i * 28}" text-anchor="end">${Math.round((v / total) * 100)}%</text>`).join("");
  return frame(640, Math.max(270, 40 + parts.length * 28), title, slices + legend);
}

export function render(spec, result, width = 640) {
  if (!spec || !result) return "";
  const xi = result.columns.indexOf(spec.x), yi = result.columns.indexOf(spec.y);
  if (xi < 0 || yi < 0 || !result.rows.length) return "";
  const draw = { bar, line, pie }[spec.type];
  return draw ? draw(result.rows, xi, yi, spec.title || `${spec.y} by ${spec.x}`, spec.type === "pie" ? 640 : width) : "";
}
