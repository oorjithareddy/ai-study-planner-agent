import { $, $$, api, esc, fail } from "./app.js";

const queue = JSON.parse($("#cards").textContent), area = $(".flip-area"), RATES = ["Forgot", "Hard", "Good", "Easy"];
let open = false, seen = 0, busy = false;

function draw() {
  $("[data-left]").textContent = queue.length ? `${queue.length} left.${matchMedia("(hover:hover)").matches ? " Space turns the card, 1 to 4 rates it." : " Tap the card to turn it."}` : "";
  const c = queue[0];
  if (!c) { area.innerHTML = `<div class="sheet empty"><h2>${seen ? "All done for today" : "No cards due today"}</h2><p class="soft">${seen ? "They come back when you are about to forget them." : "Make a set from the Practice page."}</p><a class="btn main" href="/practice">Go to Practice</a></div>`; return; }
  open = false;
  area.innerHTML = `<button class="flip c-${esc(c.color)}" aria-label="Turn card"><span class="flip-in"><span class="face front"><small>${esc(c.topic)}</small><b>${esc(c.front)}</b></span><span class="face back" aria-hidden="true"><small>${esc(c.topic)}</small><b>${esc(c.back)}</b></span></span></button>
    <div class="rates" inert>${RATES.map((r, i) => `<button class="btn" data-r="${i}">${r} <kbd>${i + 1}</kbd></button>`).join("")}</div>`;
  $(".flip").onclick = turn;
  $$("[data-r]").forEach((b) => { b.onclick = () => rate(+b.dataset.r); });
}
function turn() {
  open = !open;
  $(".flip").classList.toggle("open", open);
  $(".front").setAttribute("aria-hidden", open); $(".back").setAttribute("aria-hidden", !open);
  if (open) $(".rates").inert = false;
}
async function rate(n) {
  if (busy) return;
  busy = true;
  try {
    await api(`/cards/${queue[0].id}/rate`, { data: { rating: n } });
    const c = queue.shift(); seen++;
    if (n === 0) queue.push(c);
    draw();
  } catch (e) { fail(e); }
  busy = false;
}
addEventListener("keydown", (e) => {
  if (!queue.length || $("dialog[open]")) return;
  if (e.code === "Space") { e.preventDefault(); turn(); }
  if (open && /^[1-4]$/.test(e.key)) rate(e.key - 1);
});
draw();
