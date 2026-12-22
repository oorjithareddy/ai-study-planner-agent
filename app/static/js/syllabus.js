// Paste or upload a syllabus and edit the topics it finds. Used in setup and on subject pages.
import { $, $$, api, esc, fail, icon } from "./app.js";

const HARD = ["Very easy", "Easy", "Medium", "Hard", "Very hard"];

export function topicRow(t = {}) {
  return `<li class="trow" data-unit="${esc(t.unit || "")}" data-needs="${esc(t.builds_on || "")}">
    <input type="text" aria-label="Topic" value="${esc(t.name || "")}" data-f="name" placeholder="Topic name">
    <input type="number" aria-label="Minutes needed" value="${t.est_minutes || 90}" min="20" max="600" step="5" data-f="est_minutes">
    <select aria-label="Difficulty" data-f="difficulty">${HARD.map((h, i) => `<option value="${i + 1}" ${i + 1 === (t.difficulty || 3) ? "selected" : ""}>${h}</option>`).join("")}</select>
    <button type="button" class="icon-btn" data-drop aria-label="Remove topic">${icon("x")}</button></li>`;
}

export function readTopics(root) {
  return $$(".trow", root).map((r) => ({
    name: $("[data-f=name]", r).value.trim(), est_minutes: +$("[data-f=est_minutes]", r).value, difficulty: +$("[data-f=difficulty]", r).value,
    unit: r.dataset.unit, builds_on: r.dataset.needs || null,
  })).filter((t) => t.name);
}

/** Fill `root` with the import box. `subject` returns the current subject name. */
export function syllabusBox(root, subject, start = []) {
  root.innerHTML = `<div class="stack">
    <label>Syllabus<textarea data-text placeholder="Unit 1: Signal types, convolution, LTI systems&#10;Unit 2: Fourier series, Fourier transform"></textarea></label>
    <div class="row"><button type="button" class="btn" data-find>${icon("sparkles")} Find topics</button>
      <label class="btn">${icon("upload")} Upload PDF or text<input type="file" accept=".pdf,.txt,.md" class="sr" data-file></label>
      <button type="button" class="btn plain" data-blank>${icon("plus")} Add a topic by hand</button></div>
    <div data-found hidden><div class="trow-head"><span>Topic</span><span>Minutes</span><span>Difficulty</span></div><ul class="trows"></ul><p class="soft small" data-from></p></div></div>`;
  const found = $("[data-found]", root), rows = $(".trows", root);
  const show = (list, from = "") => { found.hidden = false; rows.insertAdjacentHTML("beforeend", list.map(topicRow).join("")); $("[data-from]", root).textContent = from; };
  if (start.length) show(start);
  const run = async (options) => {
    const b = $("[data-find]", root), old = b.innerHTML;
    b.disabled = true; b.innerHTML = `<span class="spin"></span> Reading`;
    try {
      const r = await api("/syllabus", options);
      rows.innerHTML = "";
      show(r.topics, r.source === "gemini" ? "Gemini split these out and judged time and difficulty. Change anything that looks wrong."
        : "Split by commas and lines, with rough times. Check them before you go on.");
    } catch (e) { fail(e); }
    b.disabled = false; b.innerHTML = old;
  };
  $("[data-find]", root).onclick = () => run({ data: { text: $("[data-text]", root).value, subject: subject() } });
  $("[data-file]", root).onchange = (e) => {
    if (!e.target.files[0]) return;
    const form = new FormData();
    form.append("file", e.target.files[0]); form.append("subject", subject());
    run({ form }); e.target.value = "";
  };
  $("[data-blank]", root).onclick = () => { show([{}]); $$("[data-f=name]", rows).at(-1).focus(); };
  rows.onclick = (e) => { if (e.target.closest("[data-drop]")) e.target.closest("li").remove(); };
}
