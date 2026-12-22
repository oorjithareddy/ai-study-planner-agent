// Weekly free-time editor. Used in setup and settings.
import { $, $$, icon } from "./app.js";

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const t = (m) => `${String(Math.min(23, (m / 60) | 0)).padStart(2, "0")}:${m >= 1440 ? "59" : String(m % 60).padStart(2, "0")}`;
const n = (v) => { const [h, m] = v.split(":"); return v === "23:59" ? 1440 : h * 60 + +m; };
const span = ([a, b]) => `<span class="span"><input type="time" aria-label="From" value="${t(a)}" required><span>to</span><input type="time" aria-label="Until" value="${t(b)}" required><button type="button" class="icon-btn" data-drop aria-label="Remove">${icon("x")}</button></span>`;

export function hoursEditor(root, hours) {
  root.innerHTML = DAYS.map((d, i) => `<div class="hday"><b>${d}</b><div class="spans">${hours[i].map(span).join("")}</div><button type="button" class="btn plain" data-plus>${icon("plus")} Add time</button>${i === 0 ? `<button type="button" class="btn plain" data-copy>Copy to weekdays</button>` : ""}</div>`).join("");
  root.onclick = (e) => {
    const day = e.target.closest(".hday");
    if (e.target.closest("[data-drop]")) e.target.closest(".span").remove();
    if (e.target.closest("[data-plus]")) { const all = $$("input", day); const from = all.length ? Math.min(1380, n(all.at(-1).value) + 60) : 1020; $(".spans", day).insertAdjacentHTML("beforeend", span([from, Math.min(1440, from + 90)])); }
    if (e.target.closest("[data-copy]")) { const mine = readHours(root)[0]; $$(".hday", root).slice(1, 5).forEach((d) => { $(".spans", d).innerHTML = mine.map(span).join(""); }); }
  };
}
export const readHours = (root) => $$(".hday", root).map((d) => $$(".span", d).map((s) => $$("input", s).map((i) => n(i.value))));
export const USUAL = [...Array(5).fill([[1050, 1170], [1230, 1320]]), [[540, 720], [900, 1080]], [[540, 720], [900, 1080]]];
