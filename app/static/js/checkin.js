// The check-in after a session. Used on Today and in Focus.
import { $, api, dialog, esc, fail, icon, later, replan, toast } from "./app.js";

export function checkIn({ id, topic, minutes, note = "", next = "/" }) {
  const d = dialog(`<form class="dlg stack"><div class="dlg-top" style="margin:0"><h2>How did ${esc(topic)} go?</h2>
      <button type="button" class="icon-btn" data-close aria-label="Close">${icon("x")}</button></div>
    <label>Minutes you really spent<input type="number" name="minutes" min="1" max="600" value="${minutes}" required></label>
    <fieldset class="pick"><legend>How sure are you of it now?</legend>
      ${["Lost", "Shaky", "Okay", "Good", "Could teach it"].map((t, i) => `<label><input type="radio" name="confidence" value="${i + 1}" ${i === 2 ? "checked" : ""}><span>${t}</span></label>`).join("")}</fieldset>
    <label>Notes for next time<textarea name="note" placeholder="What to pick up from">${esc(note)}</textarea></label>
    <button class="btn main">Save session</button></form>`);
  $("form", d).onsubmit = async (e) => {
    e.preventDefault();
    const f = new FormData(e.target);
    $(".btn.main", d).disabled = true;
    try {
      const r = await api(`/blocks/${id}/finish`, { data: { minutes: +f.get("minutes"), confidence: +f.get("confidence"), note: f.get("note") } });
      later(`${r.topic} went from ${Math.round(r.before * 100)}% to ${Math.round(r.after * 100)}%`);
      if (r.low) { d.close(); return lowConfidence(r, next); }
      location.href = next;
    } catch (err) { $(".btn.main", d).disabled = false; fail(err); }
  };
}

function lowConfidence(r, next) {
  const d = dialog(`<div class="dlg stack"><h2>That one was hard</h2>
    <p>A short quiz will show what is missing. You can also ask for more time on it.</p></div>
    <div class="dlg-foot"><button class="btn" data-go>Not now</button><button class="btn" data-more>Give it more time</button><button class="btn main" data-quiz>Take a quiz</button></div>`);
  $("[data-go]", d).onclick = () => { location.href = next; };
  $("[data-more]", d).onclick = () => { d.close(); replan(`${r.topic} still feels hard`); };
  $("[data-quiz]", d).onclick = async () => {
    try { location.href = `/quiz/${(await api("/quiz", { data: { topic_id: r.topic_id } })).id}`; } catch (e) { toast(e.message, { bad: true }); }
  };
}
