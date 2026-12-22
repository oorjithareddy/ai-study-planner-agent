// The page fills with highlighter as the session goes on, one line at a time.
import { $, toast } from "./app.js";
import { checkIn } from "./checkin.js";

const root = $(".focus"), { id, topic } = root.dataset, KEY = `focus-${id}`, LINES = 14;
let state = { total: root.dataset.minutes * 60, spent: 0, since: null, note: "" };
try { state = { ...state, ...JSON.parse(localStorage.getItem(KEY) || "{}") }; } catch { /* private mode */ }
const save = () => { state.note = $("#note").value; try { localStorage.setItem(KEY, JSON.stringify(state)); } catch { /* private mode */ } };
const spent = () => state.spent + (state.since ? (Date.now() - state.since) / 1000 : 0);

$("#note").value = state.note;
$(".page-lines").innerHTML = "<span><i></i></span>".repeat(LINES);
const lines = [...document.querySelectorAll(".page-lines i")];
let rang = spent() >= state.total;

function draw() {
  const s = spent(), left = Math.round(state.total - s), n = Math.abs(left);
  const text = `${left < 0 ? "+" : ""}${(n / 60) | 0}:${String(n % 60).padStart(2, "0")}`;
  $(".time").textContent = text;
  document.title = `${text} ${topic}`;
  const p = Math.min(1, s / state.total) * LINES;
  lines.forEach((l, i) => { l.style.width = `${Math.max(0, Math.min(1, p - i)) * 100}%`; });
  if (left <= 0 && !rang) { rang = true; toast("Time is up. Finish now or keep going.", { action: "Finish", onAction: finish, stay: true }); }
}
function label() {
  $("[data-toggle] span").textContent = state.since ? "Pause" : state.spent ? "Resume" : "Start";
  $("[data-toggle] use").setAttribute("href", state.since ? "#i-pause" : "#i-play");
}
function toggle() {
  if (state.since) { state.spent = spent(); state.since = null; } else state.since = Date.now();
  save(); label(); draw();
}
function finish() {
  if (state.since) toggle();
  checkIn({ id, topic, minutes: Math.max(1, Math.round(state.spent / 60)) || root.dataset.minutes, note: $("#note").value });
}
$("[data-toggle]").onclick = toggle;
$("[data-plus]").onclick = () => { state.total += 300; rang = false; save(); draw(); };
$("[data-finish]").onclick = finish;
$("#note").oninput = save;
addEventListener("keydown", (e) => { if (e.code === "Space" && e.target === document.body) { e.preventDefault(); toggle(); } });
setInterval(() => { if (state.since) draw(); }, 500);
label(); draw();
