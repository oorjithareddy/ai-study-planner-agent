// The planner graph, drawn from the same nodes and edges as app/agent/planner_graph.py.
import { $, $$, esc } from "./app.js";

const N = {
  observe: [20, 60, "Look at progress", "Counts missed sessions, low quiz scores and sessions that ran long since the last plan."],
  recall: [200, 60, "Recall memory", "Updates patterns from past sessions and loads what you told it."],
  decide: [380, 60, "Is a change needed?", "If nothing has slipped, it stops here and your plan stays."],
  prioritise: [560, 60, "Rank subjects", "Compares work left with free time before each exam."],
  schedule: [740, 60, "Draft timetable", "Fills free time, always giving the next slot to the topic that needs it most."],
  check: [920, 60, "Check it", "A separate check for clashes, exam dates, free time and topic order."],
  adjust: [740, 205, "Compromise", "If work does not fit, uses more of your time or shortens easier topics, then drafts again."],
  explain: [560, 205, "Write a note", "Gemini explains the change in plain words, using only facts from this run."],
  save: [380, 205, "Ask you", "Saves the plan and waits for your approval, unless you chose automatic."],
};
const W = 140, H = 58;
const E = [["observe", "recall"], ["recall", "decide"], ["decide", "prioritise"], ["prioritise", "schedule"], ["schedule", "check"]];
const steps = JSON.parse($("#run").textContent), hits = (n) => steps.filter((s) => s.node === n);
const ran = new Set(steps.map((s) => s.node)), svg = $(".graph"), info = $(".node-info");
const on = (a, b) => ran.has(a) && ran.has(b) ? "on" : "";
const path = (d, c) => `<path d="${d}" class="edge ${c}" marker-end="url(#${c ? "ah-on" : "ah"})"/>`;

svg.innerHTML = `<defs>${["ah", "ah-on"].map((id) => `<marker id="${id}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0 10 5 0 10z" class="${id}"/></marker>`).join("")}</defs>`
  + E.map(([a, b]) => path(`M${N[a][0] + W} ${N[a][1] + H / 2}H${N[b][0] - 3}`, on(a, b))).join("")
  + path(`M${920 + W - 24} ${60 + H}V${205 + H / 2}H${740 + W + 3}`, on("check", "adjust")) + path(`M${740 + W / 2} 205V${60 + H + 3}`, on("adjust", "schedule"))
  + path(`M940 ${60 + H}V160H${560 + W / 2}V202`, on("check", "explain")) + path(`M560 ${205 + H / 2}H${380 + W + 3}`, on("explain", "save"))
  + `<text x="1028" y="184" class="elabel" text-anchor="end">too tight</text><text x="650" y="152" class="elabel">it fits</text><text x="450" y="152" class="elabel" text-anchor="middle">no change: stop</text>${path("M450 118V134", ran.has("decide") && !ran.has("prioritise") ? "on" : "")}`
  + Object.entries(N).map(([k, [x, y, t]]) => `<g class="node ${ran.has(k) ? "on" : ""}" data-n="${k}" tabindex="0" role="button" aria-label="${t}${ran.has(k) ? "" : ", not used in this run"}"><rect x="${x}" y="${y}" width="${W}" height="${H}" rx="6"/><text x="${x + W / 2}" y="${y + H / 2 + 5}" text-anchor="middle">${t}</text>${hits(k).length > 1 ? `<g class="times"><circle cx="${x + W}" cy="${y}" r="13"/><text x="${x + W}" y="${y + 5}" text-anchor="middle">${hits(k).length}×</text></g>` : ""}</g>`).join("");

function pick(k) {
  $$(".node").forEach((n) => { n.classList.toggle("sel", n.dataset.n === k); });
  const rows = hits(k);
  info.innerHTML = `<div><h2>${N[k][2]}</h2><p class="soft">${N[k][3]}</p></div><div>${rows.length ? rows.map((s) => `<h3>${esc(s.detail)}</h3>${s.items.length ? `<ul>${s.items.map((i) => `<li>${esc(i)}</li>`).join("")}</ul>` : ""}<p class="soft small">${s.ms} ms</p>`).join("") : `<p>This step was not needed in this run.</p>`}</div>`;
}
svg.addEventListener("click", (e) => { const n = e.target.closest(".node"); if (n) pick(n.dataset.n); });
svg.addEventListener("keydown", (e) => { const n = e.target.closest(".node"); if (n && ["Enter", " "].includes(e.key)) { e.preventDefault(); pick(n.dataset.n); } });
pick(ran.has("prioritise") ? "prioritise" : "observe");
