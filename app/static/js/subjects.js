import { $, api, ask, dialog, esc, fail, icon, later } from "./app.js";
import { readTopics, syllabusBox } from "./syllabus.js";

const COLORS = ["yellow", "pink", "sky", "mint", "orange", "violet"];
const top = (t) => `<div class="dlg-top"><h2>${esc(t)}</h2><button type="button" class="icon-btn" data-close aria-label="Close">${icon("x")}</button></div>`;
const done = (text) => { later(text); location.reload(); };

const subjectFields = (s = {}) => `
  <label>Name<input type="text" name="name" value="${esc(s.name || "")}" required maxlength="120"></label>
  <label>Exam date<input type="date" name="exam_date" value="${s.exam_date || ""}" required></label>
  <fieldset class="pick"><legend>Importance</legend>${[[0.75, "Lower"], [1, "Normal"], [1.25, "Higher"]].map(([v, t]) => `<label><input type="radio" name="weight" value="${v}" ${v === (s.weight ?? 1) ? "checked" : ""}><span>${t}</span></label>`).join("")}</fieldset>
  <fieldset class="pick"><legend>Highlighter</legend>${COLORS.map((c, i) => `<label class="c-${c}"><input type="radio" name="color" value="${c}" ${c === s.color || (!s.color && !i) ? "checked" : ""}><span><i class="swatch"></i>${c[0].toUpperCase() + c.slice(1)}</span></label>`).join("")}</fieldset>`;
const read = (form) => { const f = new FormData(form); return { name: f.get("name"), exam_date: f.get("exam_date"), weight: +f.get("weight"), color: f.get("color") }; };

$("[data-add-subject]")?.addEventListener("click", () => {
  const d = dialog(`<form class="dlg stack">${top("Add subject")}${subjectFields()}<div data-box></div><button class="btn main">Save subject</button></form>`);
  syllabusBox($("[data-box]", d), () => $("[name=name]", d).value);
  $("form", d).onsubmit = async (e) => {
    e.preventDefault();
    try { await api("/subjects", { data: { ...read(e.target), topics: readTopics(d) } }); done("Subject saved. Replan to give it time."); } catch (err) { fail(err); }
  };
});

$("[data-add-topics]")?.addEventListener("click", (e) => {
  const { addTopics: id, name } = e.currentTarget.dataset;
  const d = dialog(`<form class="dlg stack">${top("Add topics")}<div data-box></div><button class="btn main">Save topics</button></form>`);
  syllabusBox($("[data-box]", d), () => name);
  $("form", d).onsubmit = async (ev) => {
    ev.preventDefault();
    const topics = readTopics(d);
    if (!topics.length) return fail(new Error("Add at least one topic."));
    try { await api(`/subjects/${id}/topics`, { data: { topics } }); done("Topics saved. Replan to give them time."); } catch (err) { fail(err); }
  };
});

$("[data-edit-subject]")?.addEventListener("click", (e) => {
  const s = JSON.parse(e.currentTarget.dataset.editSubject);
  const d = dialog(`<form class="dlg stack">${top("Edit subject")}${subjectFields(s)}<div class="row between"><button type="button" class="btn danger" data-del>${icon("trash-2")} Delete subject</button><button class="btn main">Save subject</button></div></form>`);
  $("form", d).onsubmit = async (ev) => { ev.preventDefault(); try { await api(`/subjects/${s.id}`, { method: "PATCH", data: read(ev.target) }); done("Subject saved"); } catch (err) { fail(err); } };
  $("[data-del]", d).onclick = async () => {
    if (!await ask(`Delete ${s.name}?`, "Its topics, sessions, quizzes and flashcards go too. This cannot be undone.", "Delete subject")) return;
    try { await api(`/subjects/${s.id}`, { method: "DELETE" }); later("Subject deleted"); location.href = "/subjects"; } catch (err) { fail(err); }
  };
});

document.addEventListener("click", async (e) => {
  const quiz = e.target.closest("[data-quiz]"), edit = e.target.closest("[data-edit-topic]");
  if (quiz) {
    quiz.disabled = true;
    try { location.href = `/quiz/${(await api("/quiz", { data: { topic_id: +quiz.dataset.quiz } })).id}`; } catch (err) { quiz.disabled = false; fail(err); }
  }
  if (!edit) return;
  const t = JSON.parse(edit.dataset.editTopic), names = JSON.parse($("#names").textContent);
  const d = dialog(`<form class="dlg stack">${top("Edit topic")}<label>Name<input type="text" name="name" value="${esc(t.name)}" required maxlength="160"></label>
    <label>Minutes needed in total<input type="number" name="est_minutes" min="20" max="600" value="${t.est_minutes}" required></label>
    <label>Difficulty, 1 to 5<input type="range" name="difficulty" min="1" max="5" value="${t.difficulty}"></label>
    <label>How well you know it: <output>${Math.round(t.mastery * 100)}%</output><input type="range" name="mastery" min="0" max="100" value="${Math.round(t.mastery * 100)}"></label>
    <label>Builds on<select name="prereq_id"><option value="">Nothing</option>${Object.entries(names).filter(([id]) => +id !== t.id).map(([id, n]) => `<option value="${id}" ${+id === t.prereq_id ? "selected" : ""}>${esc(n)}</option>`).join("")}</select></label>
    <div class="row between"><button type="button" class="btn danger" data-del>${icon("trash-2")} Delete topic</button><button class="btn main">Save topic</button></div></form>`);
  $("[name=mastery]", d).oninput = (ev) => { $("output", d).textContent = `${ev.target.value}%`; };
  $("form", d).onsubmit = async (ev) => {
    ev.preventDefault();
    const f = new FormData(ev.target), data = { name: f.get("name"), est_minutes: +f.get("est_minutes"), difficulty: +f.get("difficulty"), prereq_id: +f.get("prereq_id") || null };
    if (+f.get("mastery") !== Math.round(t.mastery * 100)) data.mastery = f.get("mastery") / 100;
    try { await api(`/topics/${t.id}`, { method: "PATCH", data }); done("Topic saved"); } catch (err) { fail(err); }
  };
  $("[data-del]", d).onclick = async () => {
    if (!await ask(`Delete ${t.name}?`, "Its sessions, quizzes and flashcards go too. This cannot be undone.", "Delete topic")) return;
    try { await api(`/topics/${t.id}`, { method: "DELETE" }); done("Topic deleted"); } catch (err) { fail(err); }
  };
});
