// Small SVG charts. Each one redraws at the real width of its box.
import { $, $$, esc } from "./app.js";

export function mount(el, render) {
  const draw = () => { const w = el.clientWidth; if (w) { el.innerHTML = render(w); tips(el); } };
  new ResizeObserver(draw).observe(el);
}
function tips(el) {
  const tip = document.createElement("div");
  tip.className = "tip"; tip.hidden = true; el.append(tip);
  $$("[data-tip]", el).forEach((m) => {
    const show = () => {
      const a = m.getBoundingClientRect(), b = el.getBoundingClientRect();
      tip.textContent = m.dataset.tip; tip.hidden = false;
      const half = tip.offsetWidth / 2;
      tip.style.left = `${Math.max(half, Math.min(b.width - half, a.left + a.width / 2 - b.left))}px`; tip.style.top = `${a.top - b.top}px`;
    };
    m.addEventListener("pointerenter", show); m.addEventListener("focus", show);
    m.addEventListener("pointerleave", () => { tip.hidden = true; }); m.addEventListener("blur", () => { tip.hidden = true; });
  });
}

/** Rows of start and end dots on a 0 to 100 scale. */
export function dumbbell(w, rows, { from, to, tip, note }) {
  const narrow = w < 560, left = narrow ? 0 : 190, right = 14, row = narrow ? 62 : 48, h = rows.length * row + 30, x = (v) => left + 14 + (w - left - right - 14) * v / 100;
  return `<svg height="${h}" role="img" aria-label="${esc(rows.map(tip).join(". "))}">
    ${[0, 25, 50, 75, 100].map((v) => `<line x1="${x(v)}" x2="${x(v)}" y1="0" y2="${h - 26}" stroke="var(--line)"/><text x="${x(v)}" y="${h - 8}" text-anchor="${v === 100 ? "end" : "middle"}">${v}%</text>`).join("")}
    ${rows.map((r, i) => { const y = i * row + (narrow ? 42 : 26), a = r[from], b = r[to]; return `<text class="strong" x="0" y="${narrow ? y - 20 : y + 1}">${esc(r.name || r.topic)}</text>${note && !narrow ? `<text x="0" y="${y + 17}">${esc(note(r))}</text>` : ""}
      <line x1="${x(a)}" x2="${x(b)}" y1="${y}" y2="${y}" stroke="var(--pen)" stroke-width="2"/><circle cx="${x(a)}" cy="${y}" r="7" fill="var(--paper)" stroke="var(--pen)" stroke-width="2.5"/><circle cx="${x(b)}" cy="${y}" r="7" fill="var(--pen)"/>
      <text class="strong" x="${x(b) + (b >= a ? 13 : -13)}" y="${y + 5}" text-anchor="${b >= a ? (x(b) > w - 60 ? "end" : "start") : "end"}" ${b >= a && x(b) > w - 60 ? `dy="-13" dx="-6"` : ""}>${b}%</text>
      <rect x="0" y="${y - row / 2}" width="${w}" height="${row}" fill="transparent" tabindex="0" data-tip="${esc(tip(r))}"/>`; }).join("")}</svg>`;
}

/** Stacked daily bars, done on the baseline and missed above it. */
export function bars(w, rows) {
  const h = 230, bottom = 26, left = 40, top = 10, max = Math.max(60, ...rows.map((r) => r.done + r.missed)), step = max > 240 ? 120 : 60, cap = Math.ceil(max / step) * step;
  const slot = (w - left) / rows.length, bw = Math.min(26, slot * 0.66), y = (v) => top + (h - top - bottom) * (1 - v / cap);
  return `<svg height="${h}" role="img" aria-label="Minutes done and missed on each of the last 14 days">
    ${Array.from({ length: cap / step + 1 }, (_, i) => i * step).map((v) => `<line x1="${left}" x2="${w}" y1="${y(v)}" y2="${y(v)}" stroke="var(--line)"/><text x="${left - 8}" y="${y(v) + 5}" text-anchor="end">${v}</text>`).join("")}
    ${rows.map((r, i) => { const x = left + slot * i + (slot - bw) / 2, gap = r.done && r.missed ? 2 : 0; return `${r.done ? `<path d="${round(x, y(r.done), bw, y(0) - y(r.done))}" fill="var(--pen)"/>` : ""}
      ${r.missed ? `<path d="${round(x + 0.75, y(r.done + r.missed), bw - 1.5, y(r.done) - y(r.done + r.missed) - gap)}" fill="none" stroke="var(--soft)" stroke-width="1.5" stroke-dasharray="3 3"/>` : ""}
      <text x="${x + bw / 2}" y="${h - 6}" text-anchor="middle">${r.short}</text><rect x="${left + slot * i}" y="0" width="${slot}" height="${h}" fill="transparent" tabindex="0" data-tip="${esc(r.label)}: ${r.done} min done, ${r.missed} missed"/>`; }).join("")}</svg>`;
}
function round(x, y, w, h) { const r = Math.min(4, Math.max(h, 0) / 2); return h <= 0 ? "" : `M${x} ${y + h}V${y + r}q0-${r} ${r}-${r}h${w - 2 * r}q${r} 0 ${r} ${r}V${y + h}z`; }

/** One dot per student and a line at the mean. */
export function strips(w, data, rows) {
  const narrow = w < 620, left = narrow ? 0 : 200, row = narrow ? 88 : 72, h = rows.length * row + 28, x = (v) => left + 8 + (w - left - 24) * v / 100;
  return `<svg height="${h}" role="img" aria-label="${esc(rows.map(([k, n]) => `${n}: ${data.mean[k]}%`).join(". "))}">
    ${[0, 25, 50, 75, 100].map((v) => `<line x1="${x(v)}" x2="${x(v)}" y1="0" y2="${h - 24}" stroke="var(--line)"/><text x="${x(v)}" y="${h - 6}" text-anchor="${v === 100 ? "end" : v ? "middle" : "start"}">${v}%</text>`).join("")}
    ${rows.map(([k, name, hint], i) => { const y = i * row + (narrow ? 56 : 36), m = data.mean[k], me = k === "memory", c = me ? "var(--pen)" : "var(--soft)"; return `<text class="strong" x="0" y="${narrow ? y - 34 : y - 2}">${name}</text>${narrow ? "" : `<text x="0" y="${y + 16}">${hint}</text>`}
      <g fill="${c}" opacity="${me ? 0.32 : 0.26}">${data.values[k].map((v, n) => `<circle cx="${x(v).toFixed(1)}" cy="${(y + ((n * 37) % 29) - 14).toFixed(1)}" r="3"/>`).join("")}</g>
      <line x1="${x(m)}" x2="${x(m)}" y1="${y - 21}" y2="${y + 21}" stroke="${me ? "var(--pen)" : "var(--ink)"}" stroke-width="4"/><text class="strong" x="${x(m)}" y="${y - 25}" text-anchor="middle">${m}%</text>
      <rect x="${left}" y="${y - 24}" width="${w - left}" height="48" fill="transparent" tabindex="0" data-tip="${name}: ${m}% on average, from ${Math.min(...data.values[k])}% to ${Math.max(...data.values[k])}%"/>`; }).join("")}</svg>`;
}
