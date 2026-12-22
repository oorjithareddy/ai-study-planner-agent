import { $, $$, api, dialog, esc, fail, icon, later, replan, toast } from "./app.js";

document.addEventListener("click", async (e) => {
  const li = e.target.closest("[data-id]"), b = e.target.closest("button");
  if (!li || !b) return;
  const path = `/memory/${li.dataset.id}`;
  try {
    if (b.dataset.pin) { await api(path, { method: "PATCH", data: { pinned: b.dataset.pin === "1" } }); location.reload(); }
    if ("restore" in b.dataset) { await api(path, { method: "PATCH", data: { status: "active" } }); location.reload(); }
    if ("forget" in b.dataset) { await api(path, { method: "DELETE" }); li.remove(); toast("Forgotten", { action: "Replan without it", onAction: () => replan("You removed a memory") }); }
  } catch (err) { fail(err); }
});

const FIELDS = {
  avoid: `<div class="row"><label>From<input type="time" name="start" value="21:00" required></label><label>Until<input type="time" name="end" value="23:59" required></label></div>
    <fieldset class="pick"><legend>On these days (none means every day)</legend>${["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d, i) => `<label><input type="checkbox" name="wd" value="${i}"><span>${d}</span></label>`).join("")}</fieldset>`,
  best: `<fieldset class="pick"><legend>Best time</legend>${["morning", "afternoon", "evening", "late night"].map((d, i) => `<label><input type="radio" name="daypart" value="${d}" ${i ? "" : "checked"}><span>${d[0].toUpperCase() + d.slice(1)}</span></label>`).join("")}</fieldset>`,
  max_block: `<label>Longest session in minutes<input type="number" name="minutes" min="20" max="120" value="40" required></label>`,
  boost: () => `<label>Subject<select name="subject_id">${Object.entries(JSON.parse($("#subjects").textContent)).map(([id, n]) => `<option value="${id}">${esc(n)}</option>`).join("")}</select></label>`,
  note: `<label>What should it remember?<textarea name="text" maxlength="400" required placeholder="I understand better with an example first"></textarea></label>`,
};
const KINDS = { avoid: "Keep time free", best: "My best time", max_block: "Session length", boost: "Focus on a subject", note: "Something else" };
const mins = (t) => { const [h, m] = t.split(":"); return h * 60 + +m; };
const say = (m) => new Date(2000, 0, 1, 0, m).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });

$("[data-add]").onclick = () => {
  const d = dialog(`<form class="dlg stack"><div class="dlg-top" style="margin:0"><h2>Add a memory</h2><button type="button" class="icon-btn" data-close aria-label="Close">${icon("x")}</button></div>
    <fieldset class="pick"><legend>What is it about?</legend>${Object.entries(KINDS).map(([k, t], i) => `<label><input type="radio" name="type" value="${k}" ${i ? "" : "checked"}><span>${t}</span></label>`).join("")}</fieldset>
    <div class="stack" data-fields></div><button class="btn main">Save memory</button></form>`);
  const draw = () => { const f = FIELDS[$("[name=type]:checked", d).value]; $("[data-fields]", d).innerHTML = typeof f === "function" ? f() : f; };
  $$("[name=type]", d).forEach((r) => { r.onchange = draw; });
  draw();
  $("form", d).onsubmit = async (e) => {
    e.preventDefault();
    const f = new FormData(e.target), type = f.get("type"), data = { type };
    if (type === "avoid") {
      const wd = f.getAll("wd").map(Number);
      Object.assign(data, { start: mins(f.get("start")), end: mins(f.get("end")) === 1439 ? 1440 : mins(f.get("end")), weekdays: wd });
      const days = wd.length ? ` on ${wd.map((i) => ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"][i]).join(", ")}` : "";
      data.text = data.end === 1440 ? `Keep time after ${say(data.start)} free${days}.` : `Keep ${say(data.start)} to ${say(data.end)} free${days}.`;
    }
    if (type === "best") { data.daypart = f.get("daypart"); data.text = `My best study time is ${data.daypart}.`; }
    if (type === "max_block") { data.minutes = +f.get("minutes"); data.text = `Keep sessions to ${data.minutes} minutes or less.`; }
    if (type === "boost") { data.subject_id = +f.get("subject_id"); data.text = `Give ${$("select", d).selectedOptions[0].textContent} more priority.`; }
    if (type === "note") data.text = f.get("text");
    try {
      await api("/memory", { data });
      if (type === "note") { later("Memory saved"); location.reload(); } else { d.close(); replan(data.text); }
    } catch (err) { fail(err); }
  };
};
