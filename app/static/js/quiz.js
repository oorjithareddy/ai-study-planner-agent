import { $, $$, api, esc, fail, icon, replan } from "./app.js";

const root = $(".quiz");
async function again(id) { try { location.href = `/quiz/${(await api("/quiz", { data: { topic_id: +id } })).id}`; } catch (e) { fail(e); } }
$("[data-again]")?.addEventListener("click", (e) => again(e.target.dataset.again));

if (root) {
  const items = JSON.parse($("#items").textContent), answers = items.map(() => null), L = "ABCD";
  let at = 0;
  const draw = () => {
    const q = items[at];
    root.innerHTML = `<ol class="dots-nav">${items.map((_, i) => `<li><button data-go="${i}" class="${answers[i] !== null ? "answered" : ""}" ${i === at ? 'aria-current="step"' : ""} aria-label="Question ${i + 1}">${i + 1}</button></li>`).join("")}</ol>
      <fieldset class="sheet qsheet"><legend><h2>${esc(q.question)}</h2></legend>${q.options.map((o, i) => `<label class="opt"><input type="radio" name="o" value="${i}" ${answers[at] === i ? "checked" : ""}><span><b>${L[i]}</b>${esc(o)}</span></label>`).join("")}</fieldset>
      <div class="row between"><button class="btn" data-back ${at ? "" : "disabled"}>Back</button>${at < items.length - 1 ? `<button class="btn main" data-next>Next</button>` : `<button class="btn main" data-mark ${answers.includes(null) ? "disabled" : ""}>Mark my answers</button>`}</div>`;
  };
  const go = (n) => { at = Math.max(0, Math.min(items.length - 1, n)); draw(); };
  const mark = async () => {
    try {
      const r = await api(`/quiz/${root.dataset.id}`, { data: { answers } }), pct = Math.round(r.score / r.total * 100), low = pct < 60;
      root.innerHTML = `<div class="result"><div><b class="big num">${r.score}/${r.total}</b></div><div class="stack" style="gap:10px"><h2>${low ? "This needs another look" : pct >= 85 ? "You know this" : "Nearly there"}</h2>
          <p>${esc(r.topic)} moved from ${Math.round(r.before * 100)}% to ${Math.round(r.after * 100)}%.${low ? " Replan now to give it more time before the exam." : ""}</p>
          <div class="row">${low ? `<button class="btn main" data-fix>${icon("sparkles")} Replan around this</button>` : ""}<button class="btn" data-more>Take another</button></div></div></div>
        <ol class="marked">${r.items.map((q, i) => { const ok = answers[i] === q.answer; return `<li class="${ok ? "ok" : "no"}"><h3>${esc(q.question)}</h3>
          <p>${icon(ok ? "check" : "x")} ${ok ? "Correct" : `You chose: ${esc(q.options[answers[i]])}`}</p>${ok ? "" : `<p>Answer: <b>${esc(q.options[q.answer])}</b></p>`}<p class="soft">${esc(q.explanation)}</p></li>`; }).join("")}</ol>`;
      $("[data-fix]")?.addEventListener("click", () => replan(`Low quiz score in ${r.topic}`));
      $("[data-more]").onclick = () => again(root.dataset.topicId);
      scrollTo({ top: 0 });
    } catch (e) { fail(e); }
  };
  root.addEventListener("change", (e) => { answers[at] = +e.target.value; const m = $("[data-mark]"); if (m) m.disabled = answers.includes(null); $$(".dots-nav button")[at].classList.add("answered"); });
  root.addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    if ("next" in b.dataset) go(at + 1); else if ("back" in b.dataset) go(at - 1); else if (b.dataset.go) go(+b.dataset.go); else if ("mark" in b.dataset) mark();
  });
  draw();
}
