import { $ } from "./app.js";
import { bars, dumbbell, mount } from "./charts.js";

const data = JSON.parse($("#data").textContent);
mount($("[data-chart=ready]"), (w) => dumbbell(w, data.exams, { from: "now", to: "then", note: (r) => `exam in ${r.days} days`, tip: (r) => `${r.name}: ${r.now}% now, ${r.then}% on exam day` }));
mount($("[data-chart=daily]"), (w) => bars(w, data.daily));
const c = $("[data-chart=calibration]");
if (c) mount(c, (w) => dumbbell(w, data.calibration, { from: "felt", to: "scored", tip: (r) => `${r.topic}: you felt ${r.felt}%, you scored ${r.scored}%` }));
