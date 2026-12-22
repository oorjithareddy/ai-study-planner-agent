import { $, $$, api, esc, fail, icon, replan } from "./app.js";
import { hoursEditor, readHours, USUAL } from "./hours.js";
import { readTopics, syllabusBox } from "./syllabus.js";

const COLORS = ["sky", "pink", "mint", "orange", "yellow", "violet"], subjects = [], forms = $$("[data-step]");
let name = "";
const box = $("[data-box]"), fresh = () => syllabusBox(box, () => $("[name=subject]").value);
fresh();
hoursEditor($(".hours"), USUAL);
const soon = new Date(Date.now() + 864e5); $("[name=exam]").min = `${soon.getFullYear()}-${String(soon.getMonth() + 1).padStart(2, "0")}-${String(soon.getDate()).padStart(2, "0")}`;

function show(n) {
  forms.forEach((f, i) => { f.hidden = i !== n; });
  $$(".wsteps li").forEach((l, i) => { i === n ? l.setAttribute("aria-current", "step") : l.removeAttribute("aria-current"); l.classList.toggle("done", i < n); });
  scrollTo({ top: 0 });
}
function echo() {
  $("[data-echo=name]").textContent = name;
  $("[data-echo=subjects]").textContent = subjects.map((s) => s.name).join(", ");
  $(".added").innerHTML = subjects.map((s, i) => `<li class="line c-${s.color}"><span class="swatch"></span><b>${esc(s.name)}</b><span class="soft">${s.topics.length} topics</span><button type="button" class="icon-btn" data-remove="${i}" aria-label="Remove ${esc(s.name)}">${icon("x")}</button></li>`).join("");
}
function keep() {
  const s = { name: $("[name=subject]").value.trim(), exam_date: $("[name=exam]").value, topics: readTopics(box) };
  const missing = !s.name ? "Name the subject." : !s.exam_date ? "Choose the exam date." : !s.topics.length ? "Add at least one topic. Paste the syllabus and press Find topics." : null;
  if (missing) { fail(new Error(missing)); return false; }
  subjects.push({ ...s, color: COLORS[subjects.length % COLORS.length] });
  $("[name=subject]").value = $("[name=exam]").value = ""; fresh(); echo();
  return true;
}
$("[name=name]").oninput = (e) => { name = e.target.value; echo(); };
$("[data-save-subject]").onclick = keep;
$(".added").onclick = (e) => { const b = e.target.closest("[data-remove]"); if (b) { subjects.splice(+b.dataset.remove, 1); echo(); } };
$$("[data-back]").forEach((b) => { b.onclick = () => show(forms.indexOf(b.form) - 1); });
forms[0].onsubmit = (e) => { e.preventDefault(); show(1); };
forms[1].onsubmit = (e) => {
  e.preventDefault();
  const started = $("[name=subject]").value.trim() || $(".trow", box);
  if ((started || !subjects.length) && !keep()) return;
  show(2);
};
forms[2].onsubmit = async (e) => {
  e.preventDefault();
  try {
    await api("/setup", { data: { name, max_block: +new FormData(forms[0]).get("max_block"), hours: readHours($(".hours")), subjects } });
    history.replaceState(null, "", "/"); // replan() reloads the page, which is Today from here on.
    await replan("Your first plan");
  } catch (err) { fail(err); }
};
$("[data-demo]").onclick = async (e) => {
  e.target.disabled = true; e.target.innerHTML = `<span class="spin"></span> Loading`;
  try { await api("/demo"); location.href = "/"; } catch (err) { e.target.disabled = false; e.target.textContent = "Try again"; fail(err); }
};
