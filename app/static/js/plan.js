import { $, $$, api, clock, dialog, esc, fail, icon, later } from "./app.js";
import { checkIn } from "./checkin.js";

const week = $(".week"), first = +week.dataset.first * 60, last = +week.dataset.last * 60;

async function move(id, day, start) {
  try { later(`Moved to ${(await api(`/blocks/${id}/move`, { data: { day, start } })).when}`); location.reload(); } catch (e) { fail(e); return false; }
  return true;
}

function details(b) {
  const s = b.dataset, open = s.status === "planned" || s.status === "missed", day = b.closest(".day").dataset.day;
  const hhmm = `${String((s.start / 60) | 0).padStart(2, "0")}:${String(s.start % 60).padStart(2, "0")}`;
  const d = dialog(`<div class="dlg stack"><div class="dlg-top" style="margin:0"><div><h2>${esc(s.topic)}</h2>
      <p class="soft">${esc(s.subject)}, ${clock(+s.start)}, ${s.minutes} min${s.kind === "review" ? " review" : ""}</p></div>
      <button class="icon-btn" data-close aria-label="Close">${icon("x")}</button></div>
    <div><h3>Why now?</h3><p>${esc(s.why)}</p></div>
    ${open ? `<form class="row" style="align-items:end"><label>Day<input type="date" name="day" value="${day}" required></label><label>Start<input type="time" name="start" value="${hhmm}" step="300" required></label><button class="btn">Move</button></form>` : ""}</div>
    ${s.status === "planned" ? `<div class="dlg-foot"><button class="btn" data-done>Mark as done</button><a class="btn main" href="/focus/${s.id}">${icon("play")} Start session</a></div>` : ""}`);
  $("form", d)?.addEventListener("submit", (e) => {
    e.preventDefault();
    const f = new FormData(e.target), [h, m] = f.get("start").split(":");
    move(s.id, f.get("day"), h * 60 + +m);
  });
  $("[data-done]", d)?.addEventListener("click", () => { d.close(); checkIn({ id: s.id, topic: s.topic, minutes: s.minutes, next: location.href }); });
}

for (const b of $$(".blk")) {
  let drag = null;
  b.addEventListener("click", (e) => { if (!b.dataset.dragged) details(b); e.preventDefault(); });
  // Dragging is for a mouse or pen. On touch the page must scroll, so a tap opens the move form instead.
  b.addEventListener("pointerdown", (e) => {
    if (e.pointerType === "touch" || e.button || !["planned", "missed"].includes(b.dataset.status) || innerWidth < 821) return;
    drag = { x: e.clientX, y: e.clientY, on: false, grab: e.clientY - b.getBoundingClientRect().top };
    addEventListener("pointermove", onMove); addEventListener("pointerup", onUp); addEventListener("pointercancel", onCancel);
  });
  // These listen on the window because the session changes parent as it crosses days.
  const stop = () => { removeEventListener("pointermove", onMove); removeEventListener("pointerup", onUp); removeEventListener("pointercancel", onCancel); b.classList.remove("drag"); drag = null; };
  function onMove(e) {
    if (!drag.on && Math.hypot(e.clientX - drag.x, e.clientY - drag.y) < 6) return;
    drag.on = true;
    b.classList.add("drag");
    const col = $$(".day").find((d) => { const r = d.getBoundingClientRect(); return e.clientX >= r.left && e.clientX < r.right; });
    if (!col) return;
    const box = $(".col", col).getBoundingClientRect(), per = (last - first) / box.height;
    const start = Math.max(first, Math.min(last - b.dataset.minutes, first + Math.round((e.clientY - drag.grab - box.top) * per / 15) * 15));
    drag.day = col.dataset.day; drag.start = start;
    $(".col", col).append(b);
    b.style.setProperty("--s", start - first);
    $("span", b).textContent = clock(start);
  }
  async function onUp() {
    const { on, day, start } = drag;
    stop();
    if (!on) return;
    b.dataset.dragged = 1;
    setTimeout(() => { delete b.dataset.dragged; }, 50);
    if (!day || !(await move(b.dataset.id, day, start))) setTimeout(() => location.reload(), 2200);
  }
  function onCancel() { const { on } = drag; stop(); if (on) location.reload(); }
}
