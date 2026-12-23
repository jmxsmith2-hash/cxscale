// A set's build, live: a ring for how far it is, the stages it goes through, the part it is on, and the time
// taken and the time left. The server works the time left out from each part's size and what it still needs, and
// says it only once it can be trusted (``core/eta.py``): while new parts are in Blender it says how many. The stages are read from the job's messages, which the build
// sends in this order: the cache check, a part id for each part built, the mini figure joints, a file per part,
// then (for a model with steps) the building instructions.
"use strict";

const STAGES = [
  ["Checking", m => m === "starting" || m === "cache checked"],
  ["Building parts", m => !m.includes(" ")],
  ["Fitting joints", m => m.startsWith("Cutting room")],
  ["Writing files", m => m.startsWith("Writing the file") || m === "Writing the plates"],
  ["Instructions", m => m.startsWith("Drawing the building instructions")],
];

function clock(sec) {
  sec = Math.max(0, Math.round(sec));
  const h = Math.floor(sec / 3600), m = Math.floor(sec / 60) % 60, s = sec % 60;
  return h ? `${h} h ${m} min` : m ? `${m} min ${String(s).padStart(2, "0")} s` : `${s} s`;
}

// The panel; ``panel.update(job)`` moves it on. ``job`` may be null before the server has answered.
// With ``jobId`` it has a Pause button: the build stops once the parts under way are done, and keeps them.
function buildProgress(job, startedAt, title, jobId) {
  const ring = el("div", { className: "ring spin", role: "progressbar", "aria-valuemin": "0", "aria-valuemax": "100" });
  const num = el("span", { className: "ring-num num" });
  ring.append(num);
  const now = el("p", { className: "bp-now", "aria-live": "polite" });
  const stageList = el("ol", { className: "stages", "aria-label": "Stages" });
  const items = STAGES.map(([name]) => el("li", {}, el("i", { "aria-hidden": "true" }), name));
  stageList.append(...items);
  const elapsed = el("b"), left = el("b");
  const leftChip = el("span", {}, ico("bolt"), left, " left");
  const blenderNote = el("span", { className: "muted" });
  const times = el("div", { className: "bp-times" }, el("span", {}, ico("clock"), elapsed, " so far"), leftChip, blenderNote);
  const pauseBtn = el("button", { className: "btn small ghost", type: "button", style: "justify-self:start", title: "Stop once the parts under way are done; carry on later from there", hidden: !jobId },
    ico("pause"), "Pause");
  pauseBtn.onclick = async () => {
    pauseBtn.disabled = true;
    try { await api(`/api/queue/${encodeURIComponent(jobId)}/pause`, "POST"); pauseBtn.lastChild.textContent = "Pausing…"; }
    catch (e) { pauseBtn.disabled = false; toast(e.message); }
  };
  const panel = el("section", { className: "panel build-progress", "aria-label": "Build progress" },
    ring,
    el("div", { className: "bp-main" },
      el("div", { className: "bp-title" }, el("h3", { textContent: "Building " + (title || "") }), now),
      stageList, times, pauseBtn));
  let stage = 0, lastPct = 0;
  panel.update = j => {
    const done = j ? j.done : 0, total = j ? j.total : 0, msg = j ? j.message : "starting";
    if (msg.startsWith("Pausing")) { pauseBtn.disabled = true; pauseBtn.lastChild.textContent = "Pausing…"; }
    const k = STAGES.findIndex(([, test]) => test(msg.replace(/^Pausing: finishing what is under way \((.*)\)$/, "$1")));
    if (k > stage) stage = k;
    // the server's clock when it has one (right after the window is opened again mid-build), else this page's
    const secs = j && j.elapsed_s != null ? j.elapsed_s : (Date.now() - startedAt) / 1000;
    const est = j ? j.left_s : null;
    // how far: by the time when the time left is known (the first parts take far longer than the plates, which
    // are a single step of the count at the end), else by the count of things done; never back
    const pct = est != null && secs + est > 0 ? Math.min(99, Math.floor(100 * secs / (secs + est)))
      : total ? Math.min(100, Math.floor(100 * done / total)) : 0;
    lastPct = Math.max(lastPct, pct);
    panel.pct = lastPct;
    ring.style.setProperty("--p", lastPct);
    ring.setAttribute("aria-valuenow", String(lastPct));
    num.replaceChildren(String(lastPct), el("small", { textContent: "%" }));
    now.textContent = progressText(msg) + (total ? ` · ${done.toLocaleString()} of ${total.toLocaleString()}` : "");
    items.forEach((li, i) => {
      li.className = i < stage ? "done" : i === stage ? "now" : "";
      li.querySelector("i").textContent = i < stage ? "✓" : String(i + 1);
    });
    // the instructions only come with a model that has steps: hide that stage until the build reaches it
    items[4].hidden = stage < 4;
    elapsed.textContent = clock(secs);
    leftChip.hidden = est == null;
    if (!leftChip.hidden) left.textContent = "about " + clock(est);
    const inBlender = j && j.blender_left ? j.blender_left : 0;
    // with no estimate yet and Blender done, say so: a first build otherwise shows a bare clock for minutes
    const timing = !inBlender && est == null && j && j.elapsed_s != null && stage <= 1;
    blenderNote.hidden = !inBlender && !timing;
    const again = j && j.blender_again ? j.blender_again : 0;
    blenderNote.textContent = timing ? "Timing the first parts; the time left shows once a few are done"
      : !inBlender ? ""
      : again ? `${inBlender.toLocaleString()} part${inBlender === 1 ? "" : "s"} in Blender (${again === inBlender ? "all" : again.toLocaleString()} made again finer for this bigger scale); the time left shows after`
      : `${inBlender.toLocaleString()} new part${inBlender === 1 ? "" : "s"} in Blender (once ever); the time left shows after`;
  };
  panel.update(job);
  return panel;
}
