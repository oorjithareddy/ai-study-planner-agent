import { $, api, fail } from "./app.js";
import { mount, strips } from "./charts.js";

const ROWS = [["fixed", "Fixed plan", "made once, never changed"], ["catchup", "Catching up", "repeats what was missed"], ["replan", "Replans nightly", "without memory"], ["memory", "Replans with memory", "what this app does"]];
const pct = (n) => `${n > 0 ? "+" : n < 0 ? "−" : ""}${Math.abs(n)}%`;
function say(d, other, name) {
  const l = d.lift[other], clear = l.ci[0] > 0 || l.ci[1] < 0;
  return `<li><b class="num">${clear ? pct(l.relative) : "No clear gap"}</b><span>against ${name}${clear ? `, 95% range ${pct(l.ci[0])} to ${pct(l.ci[1])}` : ""}</span></li>`;
}
function draw(r) {
  const root = $(".lab");
  if (!r) { root.innerHTML = `<div class="sheet empty"><p>No results yet. Run the test to see them.</p></div>`; return; }
  root.innerHTML = [["readiness", "Ready on exam day"], ["completion", "Work done before exams"]].map(([k, t]) => `<section class="sheet"><div class="row between"><h2>${t}</h2><span class="soft">${r.students} simulated students</span></div>
    <div class="chart" data-k="${k}" style="margin:18px 0"></div><ul class="lifts">${say(r[k], "fixed", "a fixed plan")}${say(r[k], "catchup", "catching up in order")}${say(r[k], "replan", "replanning without memory")}</ul></section>`).join("");
  for (const k of ["readiness", "completion"]) mount($(`[data-k=${k}]`), (w) => strips(w, r[k], ROWS));
}
draw(JSON.parse($("#results").textContent));
$("[data-lab]").onsubmit = async (e) => {
  e.preventDefault();
  const b = $("button", e.target), old = b.innerHTML;
  b.disabled = true; b.innerHTML = `<span class="spin"></span> Simulating`;
  try { draw(await api("/lab", { data: { students: +$("#n").value, seed: 1 + Math.floor(Math.random() * 9998) } })); } catch (err) { fail(err); }
  b.disabled = false; b.innerHTML = old;
};
