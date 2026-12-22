import { $, $$, api, ask, esc, icon, stepHtml, stream } from "./app.js";

const thread = $(".thread"), form = $(".ask"), box = $("#say");
const end = () => scrollTo({ top: document.body.scrollHeight });
const size = () => { box.style.height = "auto"; box.style.height = `${Math.min(box.scrollHeight + 3, 180)}px`; };
let busy = false;

async function send(text) {
  if (busy || !text.trim()) return;
  busy = true;
  $(".starters")?.remove();
  thread.insertAdjacentHTML("beforeend", `<article class="msg you"><div class="bubble">${esc(text)}</div></article>
    <article class="msg coach"><details class="trace" open hidden><summary>${icon("workflow")} <span>Working</span></summary><ol class="steps"></ol></details><div class="bubble soft"><span class="dots">Thinking</span></div></article>`);
  const last = thread.lastElementChild, bubble = $(".bubble", last), trace = $(".trace", last), titles = [];
  box.value = ""; size(); end();
  try {
    const r = await stream("/coach", { text }, (s) => { trace.hidden = false; titles.push(s.title); $("ol", trace).insertAdjacentHTML("beforeend", stepHtml(s)); end(); });
    bubble.classList.remove("soft"); bubble.textContent = r.text;
    $("summary span", trace).textContent = titles.join(", "); trace.open = false;
    if (r.plan_id) last.insertAdjacentHTML("beforeend", `<button class="btn" data-review="${+r.plan_id}">Review the new plan</button>`);
  } catch (e) { bubble.classList.remove("soft"); bubble.textContent = e.message; }
  busy = false; end(); box.focus();
}
form.onsubmit = (e) => { e.preventDefault(); send(box.value); };
box.oninput = size;
box.onkeydown = (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); } };
$$(".starter").forEach((b) => { b.onclick = () => send(b.textContent); });
$("[data-clear]")?.addEventListener("click", async () => {
  if (await ask("Clear this chat?", "Messages are deleted. Memories and plans stay.", "Clear chat")) { await api("/coach", { method: "DELETE" }); location.href = "/coach"; }
});
const first = $(".coach-page").dataset.ask;
if (first) { history.replaceState(null, "", "/coach"); send(first); } else if ($(".msg")) end();
