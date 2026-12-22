import { $, api, fail, later, replan, toast } from "./app.js";
import { checkIn } from "./checkin.js";

document.addEventListener("click", async (e) => {
  const mark = e.target.closest("[data-block]");
  if (!mark) return;
  const id = mark.dataset.block, topic = $("h3", mark).textContent;
  if (e.target.closest("[data-done]")) checkIn({ id, topic, minutes: +$("p", mark).textContent.match(/(\d+) min/)[1] });
  if (e.target.closest("[data-skip]")) {
    try {
      await api(`/blocks/${id}/miss`);
      mark.classList.replace("planned", "missed");
      $("details", mark).remove(); $(".mark-acts", mark).remove();
      toast(`Skipped ${topic}`, { action: "Find it a new time", onAction: () => replan(`I skipped ${topic}`) });
    } catch (err) { fail(err); }
  }
});
