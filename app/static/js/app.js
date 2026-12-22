// Shared pieces: requests, toasts, dialogs, the command palette and agent runs.

export const $ = (s, root = document) => root.querySelector(s);
export const $$ = (s, root = document) => [...root.querySelectorAll(s)];
export const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
export const icon = (n) => `<svg class="icon" aria-hidden="true"><use href="#i-${n}"/></svg>`;
export const clock = (m) => `${((m / 60) | 0) % 12 || 12}:${String(m % 60).padStart(2, "0")} ${(m % 1440) < 720 ? "am" : "pm"}`;

export async function api(path, { method = "POST", data, form } = {}) {
  let response;
  try {
    response = await fetch(`/api${path}`, form ? { method, body: form }
      : { method, headers: { "Content-Type": "application/json" }, body: data === undefined ? undefined : JSON.stringify(data) });
  } catch {
    throw new Error("The app is not responding. Check that it is still running in your terminal.");
  }
  const out = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(out.error || "That did not work.");
  return out;
}

/** Read an agent run as it happens. Calls onStep for each finished step and returns the result. */
export async function stream(path, data, onStep) {
  const response = await fetch(`/api${path}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) })
    .catch(() => { throw new Error("The app is not responding. Check that it is still running in your terminal."); });
  if (!response.ok) throw new Error((await response.json().catch(() => ({}))).error || "That did not work.");
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "", result = null;
  for (;;) {
    const { value, done } = await reader.read();
    buffer += value || "";
    const lines = buffer.split("\n");
    buffer = lines.pop();
    for (const line of lines.filter(Boolean)) {
      const event = JSON.parse(line);
      if (event.event === "step") await onStep(event.step);
      else if (event.event === "error") throw new Error(event.error);
      else result = event;
    }
    if (done) return result;
  }
}

export function toast(text, { bad = false, action, onAction, stay = false } = {}) {
  const el = document.createElement("div");
  el.className = `toast${bad ? " bad" : ""}`;
  el.innerHTML = `<span>${esc(text)}</span>${action ? `<button>${esc(action)}</button>` : ""}`;
  $("button", el)?.addEventListener("click", () => { el.remove(); onAction(); });
  $(".toasts").append(el);
  if (!stay) setTimeout(() => el.remove(), action ? 9000 : 4500);
}
export const fail = (e) => toast(e.message, { bad: true });

/** Show a toast after the next page load. */
export function later(text) { try { sessionStorage.setItem("toast", text); } catch { /* private mode */ } }
try { const t = sessionStorage.getItem("toast"); if (t) { sessionStorage.removeItem("toast"); toast(t); } } catch { /* private mode */ }

export function dialog(html, cls = "") {
  const d = document.createElement("dialog");
  d.className = cls;
  d.innerHTML = html;
  document.body.append(d);
  d.addEventListener("click", (e) => { if (e.target === d || e.target.closest("[data-close]")) d.close(); });
  d.addEventListener("close", () => d.remove());
  d.showModal();
  return d;
}
const head = (title) => `<div class="dlg-top"><h2>${esc(title)}</h2><button class="icon-btn" data-close aria-label="Close">${icon("x")}</button></div>`;

export function ask(title, text, yes, danger = true) {
  return new Promise((resolve) => {
    const d = dialog(`<div class="dlg">${head(title)}<p>${esc(text)}</p></div>
      <div class="dlg-foot"><button class="btn" data-close>Cancel</button><button class="btn ${danger ? "danger" : "main"}" data-yes>${esc(yes)}</button></div>`);
    let ok = false;
    $("[data-yes]", d).onclick = () => { ok = true; d.close(); };
    d.addEventListener("close", () => resolve(ok));
  });
}

// ------------------------------------------------------------ agent runs

export const stepHtml = (s) => `<li>${icon("check")}<b>${esc(s.title)}</b><time class="num">${s.ms} ms</time><small>${esc(s.detail)}</small></li>`;
const pause = (ms) => new Promise((r) => setTimeout(r, matchMedia("(prefers-reduced-motion:reduce)").matches ? 0 : ms));

export async function replan(reason, force = true) {
  const d = dialog(`<div class="dlg">${head("Replanning")}<ol class="steps" aria-live="polite"></ol>
    <p class="row soft" data-busy style="margin-top:10px"><span class="spin"></span> Working</p></div>`);
  try {
    const result = await stream("/agent/replan", { reason, force }, async (s) => {
      $(".steps", d).insertAdjacentHTML("beforeend", stepHtml(s));
      d.scrollTop = d.scrollHeight;
      await pause(260); // The rules finish in milliseconds. Slow enough to read what happened.
    });
    if (!result?.plan_id) { $("[data-busy]", d).innerHTML = esc(result?.note || "Nothing needs to move."); return; }
    await pause(350);
    d.close();
    if (result.status === "proposed") return review(result.plan_id);
    later("New plan applied");
    location.reload();
  } catch (e) { d.close(); fail(e); }
}

export async function review(id) {
  let p;
  try { p = await api(`/plans/${id}`, { method: "GET" }); } catch (e) { return fail(e); }
  const count = (k) => p.changes.filter((c) => c.change === k).length;
  const days = new Map();
  for (const c of p.changes) {
    const day = (c.to || c.from).day;
    if (!days.has(day)) days.set(day, []);
    days.get(day).push(c);
  }
  const at = (v) => `${esc(v.day)}, ${esc(v.time)}`;
  const line = (c) => `<li class="c-${esc(c.color)}"><span class="swatch"></span><span>${esc(c.topic)}${c.kind === "review" ? ` <span class="soft">review</span>` : ""}</span>
    <span class="when">${c.change === "added" ? `new, ${at(c.to)}` : c.change === "removed" ? `<span class="was">${at(c.from)}</span>`
      : `<span class="was">${at(c.from)}</span><br>${at(c.to)}`}</span></li>`;
  const groups = [...days].map(([day, rows]) => `<h3>${esc(day[0].toUpperCase() + day.slice(1))}</h3><ul>${rows.map(line).join("")}</ul>`);
  const open = p.status === "proposed";
  const d = dialog(`<div class="dlg">${head(open ? "Review the new plan" : "What changed")}
    <p class="hand" style="font-size:18px">${esc(p.note)}</p>
    <div class="tally"><span><b>${count("moved")}</b>moved</span><span><b>${count("added")}</b>added</span><span><b>${count("removed")}</b>removed</span></div>
    ${p.memories.length ? `<h3 style="margin-top:18px">What it took into account</h3><ul style="margin:6px 0 0;padding-left:20px">${p.memories.map((m) => `<li>${esc(m)}</li>`).join("")}</ul>` : ""}
    <div class="changes">${groups.slice(0, 4).join("")}${groups.length > 4 ? `<details class="data"><summary>Show ${groups.length - 4} more days</summary>${groups.slice(4).join("")}</details>` : ""}</div></div>
    ${open ? `<div class="dlg-foot"><button class="btn" data-act="decline">Keep current plan</button><button class="btn main" data-act="accept">Use new plan</button></div>` : ""}`);
  $$("[data-act]", d).forEach((b) => b.onclick = async () => {
    try {
      await api(`/plans/${id}/${b.dataset.act}`);
      later(b.dataset.act === "accept" ? "New plan in use" : "Kept your current plan");
      location.reload();
    } catch (e) { fail(e); }
  });
}

// ------------------------------------------------------------ palette

const PAGES = [["Today", "/", "calendar-check"], ["Plan", "/plan", "calendar-range"], ["Subjects", "/subjects", "library"], ["Practice", "/practice", "pencil-line"],
  ["Coach", "/coach", "message-circle"], ["Memory", "/memory", "brain"], ["How it decides", "/agent", "workflow"], ["Progress", "/progress", "chart-line"],
  ["Lab", "/lab", "flask-conical"], ["Settings", "/settings", "settings"], ["Flashcards", "/cards", "layers"]];
const go = (url) => { location.href = url; };

function palette() {
  if ($(".palette")) return;
  const items = [...PAGES.map(([t, u, i]) => ({ t, i, hint: "Page", run: () => go(u) })),
    { t: "Replan my week", i: "sparkles", hint: "Action", run: () => replan("You asked for a new plan") },
    { t: "Switch light and dark", i: "moon", hint: "Action", run: toggleTheme },
    { t: "Export to calendar", i: "download", hint: "Action", run: () => go("/calendar.ics") }];
  const d = dialog(`<input type="search" role="combobox" aria-expanded="true" aria-controls="pal" aria-label="Search pages and actions" placeholder="Go to a page, or ask the coach"><ul id="pal" role="listbox"></ul>`, "palette");
  const input = $("input", d), list = $("ul", d);
  let shown = [], at = 0;
  const draw = () => {
    const q = input.value.trim().toLowerCase();
    shown = items.filter((x) => x.t.toLowerCase().includes(q));
    if (q) shown.push({ t: `Ask the coach: ${input.value.trim()}`, i: "message-circle", hint: "", run: () => go(`/coach?ask=${encodeURIComponent(input.value.trim())}`) });
    at = Math.min(at, shown.length - 1);
    list.innerHTML = shown.map((x, n) => `<li role="option" id="pal-${n}" aria-selected="${n === at}" data-n="${n}">${icon(x.i)}${esc(x.t)}<small>${x.hint}</small></li>`).join("");
    input.setAttribute("aria-activedescendant", `pal-${at}`);
    $(`#pal-${at}`, d)?.scrollIntoView({ block: "nearest" });
  };
  const run = (n) => { const x = shown[n]; d.close(); x?.run(); };
  input.oninput = () => { at = 0; draw(); };
  input.onkeydown = (e) => {
    if (e.key === "ArrowDown") at = (at + 1) % shown.length;
    else if (e.key === "ArrowUp") at = (at - 1 + shown.length) % shown.length;
    else if (e.key === "Enter") { e.preventDefault(); return run(at); } else return;
    e.preventDefault(); draw();
  };
  list.onclick = (e) => { const li = e.target.closest("li"); if (li) run(+li.dataset.n); };
  draw(); input.focus();
}

function toggleTheme() {
  const t = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = t;
  try { localStorage.setItem("theme", t); } catch { /* private mode */ }
  label();
  dispatchEvent(new Event("themechange"));
}
function label() { $$("[data-theme-toggle] span").forEach((s) => { s.textContent = document.documentElement.dataset.theme === "dark" ? "Light mode" : "Dark mode"; }); }
label();

document.addEventListener("click", (e) => {
  const t = e.target.closest("[data-palette],[data-review],[data-replan],[data-theme-toggle]");
  if (!t) return;
  if ("palette" in t.dataset) palette();
  if ("themeToggle" in t.dataset) toggleTheme();
  if (t.dataset.review) review(t.dataset.review);
  if (t.dataset.replan) replan(t.dataset.replan);
});
addEventListener("keydown", (e) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); palette(); } });
