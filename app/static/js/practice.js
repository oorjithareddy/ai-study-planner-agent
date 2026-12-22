import { $, api, dialog, fail, icon, later } from "./app.js";

document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-quiz]");
  if (!b) return;
  b.disabled = true;
  $("span", b).textContent = "Writing questions";
  try { location.href = `/quiz/${(await api("/quiz", { data: { topic_id: +b.dataset.quiz } })).id}`; } catch (err) { b.disabled = false; $("span", b).textContent = "Try again"; fail(err); }
});
$("[data-make]").onsubmit = async (e) => {
  e.preventDefault();
  const b = $("button", e.target);
  b.disabled = true;
  try { const r = await api("/cards/make", { data: { topic_id: +$("select", e.target).value } }); later(`${r.count} cards added`); location.reload(); } catch (err) { b.disabled = false; fail(err); }
};
$("[data-own]").onclick = () => {
  const d = dialog(`<form class="dlg stack"><div class="dlg-top" style="margin:0"><h2>Write a card</h2><button type="button" class="icon-btn" data-close aria-label="Close">${icon("x")}</button></div>
    <label>Topic<select name="topic">${$("[data-make] select").innerHTML}</select></label><label>Front<textarea name="front" required></textarea></label><label>Back<textarea name="back" required></textarea></label><button class="btn main">Save card</button></form>`);
  $("form", d).onsubmit = async (e) => {
    e.preventDefault();
    const f = new FormData(e.target);
    try { await api("/cards", { data: { topic_id: +f.get("topic"), front: f.get("front"), back: f.get("back") } }); later("Card saved"); location.reload(); } catch (err) { fail(err); }
  };
};
