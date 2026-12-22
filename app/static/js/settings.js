import { $, $$, api, ask, fail, later, replan, toast } from "./app.js";
import { hoursEditor, readHours } from "./hours.js";

const form = $("[data-form]"), box = $(".hours"), before = $("#hours").textContent;
hoursEditor(box, JSON.parse(before));
$$("input[type=range]", form).forEach((r) => { r.oninput = () => { $("output", r.parentElement).textContent = r.value + (r.name === "load" ? "%" : " min"); }; });
form.onsubmit = async (e) => {
  e.preventDefault();
  const f = new FormData(form), hours = readHours(box);
  try {
    await api("/settings", { data: { name: f.get("name"), replan_mode: f.get("replan_mode"), max_block: +f.get("max_block"), load: f.get("load") / 100, hours } });
    toast("Settings saved", { action: "Replan with these", onAction: () => replan("Your study hours or settings changed") });
  } catch (err) { fail(err); }
};
$("[data-demo]").onclick = async () => {
  if (!await ask("Load the sample semester?", "This replaces everything in the planner now. It cannot be undone.", "Replace my data")) return;
  try { await api("/demo"); later("Sample semester loaded"); location.href = "/"; } catch (e) { fail(e); }
};
$("[data-clear]").onclick = async () => {
  if (!await ask("Delete everything?", "Subjects, sessions, quizzes, memories and chats are all removed. This cannot be undone.", "Delete everything")) return;
  try { await api("/clear"); location.href = "/setup"; } catch (e) { fail(e); }
};
