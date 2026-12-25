// The tour: a walk through the real window, a card beside each thing it shows, with that thing lit up and the rest
// dimmed. It can be taken any number of times (Learn, Get started, Ctrl+K, the Keys list), it picks up where you
// left it, and a lesson on the Learn page can start it at its own step ("Show me"). It uses the example set (the
// Porsche) unless you have a set open already. Nothing is blocked: you can try what a step shows while its card is up.
"use strict";

// Each step: id (a lesson's Show me names it), chapter, title, text, more (the detail, behind "More detail"), view
// (the page it is on: the window goes there), target (a selector, or a function giving an element; none: the card
// sits in the middle), set (needs a set open), action ({ label, run }: a button that does the thing for you).
const TOUR = [
  { id: "hello", chapter: "Welcome", title: "Welcome to CXscale",
    text: "CXscale makes print-ready files for any brick set, at any size from 1× to 10×, so the printed parts still snap together. This tour shows you the window in about three minutes, using a real set.",
    more: "Why does scaling need help? Your printer makes every hole a fraction of a millimeter too small and every stud a fraction too big. That fraction doesn't grow when the part does, so a part scaled up 3× and printed won't fit. CXscale scales each part exactly, then gives every joint back the room your printer needs." },
  { id: "sections", chapter: "Finding your way", title: "The sections", target: "#sidebar .nav",
    text: "Everything lives in these sections. Sets is where you'll spend most of your time. Printer is where you tell CXscale about your printer. Parts library is where the part shapes come from.",
    more: "Learn has short lessons on every idea in CXscale, and starts this tour again whenever you like. Mini figures opens a page of its own for making a figure at any scale. The Theme button below them sets the window light or dark, whatever your system says." },
  { id: "status", chapter: "Finding your way", title: "Is everything ready?",
    // the System panel; a phone hides it, and Get started (its badge, what's left to set up) stands in
    target: () => { const s = document.querySelector("#sidebar .status"); return s && s.getClientRects().length ? s : document.querySelector('#sidebar a[href$="#start"]'); },
    text: "CXscale needs two free things on your computer: the LDraw parts library (the shape of every brick) and Blender (which repairs each shape before it's scaled). The System panel at the foot of the sidebar shows whether each is ready: a green dot means it is. On a phone, Get started shows what's left.",
    more: "A red dot is a link: click it to set that thing up. The last row is the printer the plates are made for, with its bed size in millimeters." },
  { id: "rail", chapter: "Your sets", title: "Your sets", target: ".rail", view: "sets",
    text: "Every set you add is listed here. Click one to open it. Add brings in a new one: by its set number, or from a parts list or a model file.",
    more: "You can also drop a set's file (.ldr, .mpd, .io, .csv or a BrickLink .xml) anywhere on the window. With more than six sets, a search box appears: press / to jump to it." },
  { id: "example", chapter: "Your sets", title: "Try it on the example", target: ".rail", view: "sets", example: true,
    text: "CXscale comes with an example to try things on: a 1974 Porsche 911 Turbo, with all 70 of its building steps. The rest of the tour uses it (or the set you have open).",
    more: "Adding it changes nothing else, and you can delete it any time from its page (Edit set, then Delete)." },
  { id: "set", chapter: "A set's page", title: "A set's page", target: ".hero .hero-copy", view: "sets", set: true,
    text: "This is the set you picked: its name, how many different parts it has and how many pieces in all.",
    more: "Edit set renames it or changes its parts. Parts list shows every part with its color and LDraw's name for it: there you can swap a part LDraw doesn't have for one it does, or print one of the colors in another." },
  { id: "jump", chapter: "A set's page", title: "Go to", target: ".jump", view: "sets", set: true,
    try: { what: "jump", ask: "Try it: press Plates in the bar.", done: "Straight there. The bar stays at the top as you scroll." },
    text: "A set's page is long. Go to takes you straight to any part of it: size and fit, plates, building order, Build and the rest.",
    more: "It stays at the top of the window as you scroll, and marks the part you're reading." },
  { id: "model", chapter: "A set's page", title: "See it in 3D", target: () => [...document.querySelectorAll(".hero a, .hero button")].find(b => /3D model/.test(b.textContent)), view: "sets", set: true,
    text: "3D model shows the whole set built, and plays it back step by step. Drag to turn it.",
    more: "On the model page you can put things beside it (a 1× brick, a person, a can) to see how big it will really be at the scale you choose." },
  { id: "scale", chapter: "Size and fit", title: "Choose how big", target: 'section[aria-label="Size and fit"] .scale-row', view: "sets", set: true,
    try: { what: "scale", ask: "Try it: move the slider, and watch the sizes underneath change.", done: "That's it. Put it back wherever you like: nothing is built until you press Build." },
    text: "Drag the slider to choose the scale. 2× makes every part twice as long, wide and tall. Underneath, you can see what that means: how wide a stud is, and how big a 2×4 brick comes out.",
    more: "Twice the size in every direction takes about eight times the filament and much longer to print, so the estimate on the Build card climbs fast. Compare every scale (on the Build card) puts every scale side by side, and can pick the biggest that fits a shelf or a number of hours." },
  { id: "clearance", chapter: "Size and fit", title: "Clearance: the room each joint gets", target: 'section[aria-label="Size and fit"] .clear-row', view: "sets", set: true,
    text: "Clearance is the tiny gap CXscale adds where parts meet, so they push together without forcing. Normal (0.2 mm) is a good start for most printers.",
    more: "Bigger numbers fit looser (Loose is 0.3 mm). Zero and below are press fits, folded away under Press fits, for printers that print holes big: Jam is -0.3 mm. Any part of a brick can have its own number under More fit settings, and Pin hold sets how firmly a pin snaps in. Each choice is kept for this printer, at this scale or every scale." },
  { id: "fit", chapter: "Size and fit", title: "Not sure? Print a fit test", target: 'section[aria-label="Test prints"]', view: "sets", set: true,
    text: "A fit test prints each kind of joint at several clearances, numbered. Try them, then press the number that fit best: every build after that uses it on this printer.",
    more: "The test-fit print is smaller: one of each joint at the clearance you chose, to check before a big job. The scale display is a 2×4 brick at every scale, side by side, for a shelf." },
  { id: "plates", chapter: "Plates", title: "Plates: what you print", target: 'section[aria-label="Plates"]', view: "sets", set: true,
    text: "CXscale packs every piece onto print plates, one color to a plate, so you never change filament in the middle of a print. Every part is turned to print the best way up.",
    more: "Space between parts leaves room for brims and supports. Fit prints to the AMS merges a printed pattern's closest colors until it fits the spools you have loaded. Draft quality builds quicker and smaller, for a test print. Parts too big for the bed go on the diagonal or are cut into pieces that pin together." },
  { id: "order", chapter: "Plates", title: "Print in building order", target: 'section[aria-label="Building order"]', view: "sets", set: true,
    text: "A set with building steps can be printed in the order you build it: print step 1, build it while step 2 prints, and so on.",
    more: "By color uses the fewest plates. In step order keeps plates in the order of the steps. A file for each step makes step-001.3mf, step-002.3mf and so on. A set with no model file can still get its steps: give CXscale the instruction PDFs from lego.com and it reads each step's new pieces from them." },
  { id: "build", chapter: "Build", title: "Build it", target: 'section[aria-label="Build"]', view: "sets", set: true,
    text: "This card sums it up: the pieces, about how much filament and how many hours, and whether every part fits your printer's bed. Press Build this set to make the files.",
    more: "The first build of a part takes a few seconds (Blender repairs it), and every build after that reuses it, at every scale. You can queue several builds; each can be paused and carried on later, even after closing CXscale." },
  { id: "builds", chapter: "Build", title: "Your builds", target: () => document.querySelector('section[aria-label="Your builds"]:not([hidden])') || document.querySelector('section[aria-label="Build"]'), view: "sets", set: true,
    text: "Every build you make is kept here, with its scale, clearance and size on disk. Open one to see its plates, open them in Bambu Studio, or download them as a .zip.",
    more: "Each build is a folder of 3MF files: one per plate color, one with the whole set as a Bambu Studio project, and plates.txt listing what is on each plate. Any slicer that reads 3MF can open them." },
  { id: "track", chapter: "Printing", title: "Track your printing", target: "#track-btn", view: "sets", set: true,
    text: "Once you start printing, Track printing lists every plate. Check each one off as it finishes, and CXscale says which to print next and when you'll be done.",
    more: "A piece that failed can be reprinted on its own. The plates left can be split between several printers. Shift-click checks every plate since the last one you checked." },
  { id: "printer", chapter: "Your printer", title: "Tell CXscale about your printer", target: ".cards2 > :first-child", view: "printer",
    text: "Choose your printer here so plates fit its bed, and say how many colors its AMS holds. Each printer keeps its own fit-test results.",
    more: "Bambu Lab printers get projects with their own presets, ready to print. Lower down: the filament you have (so the tracker can say what to buy), your own logo on every stud, a phone alert when a long build ends, and a backup of everything." },
  { id: "library", chapter: "Parts library", title: "The parts library", target: () => document.querySelector("#main .setup") || document.querySelector("#main .panel"), view: "library",
    text: "This is where the part shapes come from. If LDraw or Blender is missing, the buttons here set them up (on Windows and Linux, CXscale can download Blender for you).",
    more: "Further down, Make the solids now does Blender's slow step for every part ahead of time, so any set builds in seconds. For the whole library it takes days and about 40 GB, runs in the background, and can be paused. You never have to: a set only repairs the parts it uses." },
  { id: "minifigures", chapter: "More", title: "Mini figures", target: '#sidebar a[href$="/minifigure"]',
    text: "Mini figures has a page of its own: make one at any scale, with its face and torso painted on from a photo, smooth arms and hands, and a cape printed flat.",
    more: "The figures in a set are built with the set too, on plates of their own." },
  { id: "keys", chapter: "More", title: "Quicker with the keyboard", target: "#sidebar .brand",
    try: { what: "palette", ask: "Try it: press Ctrl+K (⌘K on a Mac), then Esc to close it.", done: "That's the quickest way around CXscale." },
    text: "Press Ctrl+K (⌘K on a Mac) anywhere to go to a set, a page or a thing to do by typing a few letters. Press ? to see every key.",
    // a phone or tablet: the same words for when a keyboard is plugged in, and nothing to try without one
    touch: { text: "Search everything, at the top of Learn, finds a set, a page, a lesson or a thing to do as you type a few letters. With a keyboard plugged in, Ctrl+K (⌘K on a Mac) opens it anywhere, and ? shows every key.", try: null },
    more: "On Sets, / jumps to the search and ↑ ↓ go through the list. In a 3D view the arrows turn it, + and − zoom, and Home puts it back." },
  { id: "done", chapter: "Done", title: "You're ready", target: '#sidebar a[href$="#learn"]',
    text: "That's the whole window. Learn has a short lesson on every idea here, with a Show me button for each, and you can take this tour again any time from there.",
    more: "Stuck, or found a part that doesn't fit? The guide in the docs folder covers every page and button, and the project's Discussions are the place to ask." },
];

let tourAt = -1;          // the step shown, or -1 when the tour is not running
let tourBox = null;       // { spot, card } while it runs
let tourStepAt = 0;      // when the step shown was opened: its Try it counts what is done from then
let tourFollow = null;    // the observer and listeners that keep the card beside its target

const tourStepIndex = id => TOUR.findIndex(s => s.id === id);
function tourSaved() { const i = tourStepIndex(recall("tourAt") || ""); return i > 0 ? i : -1; }
function tourFinished() { return parseInt(recall("tourDone") || "0", 10) || 0; }

// Start the tour: at a step (an id or a number), else where it was left, else at the start.
function startTour(at) {
  if (!S) return;
  const i = typeof at === "string" ? tourStepIndex(at) : typeof at === "number" ? at : -1;
  remember("tourOffered", "1");
  if (tourAt >= 0) endTour(false);
  tourShow(i >= 0 ? i : 0);
}

function endTour(finished) {
  if (tourAt < 0) return;
  const at = tourAt;
  tourAt = -1;
  if (tourFollow) tourFollow();
  tourFollow = null;
  if (tourBox) { clearInterval(tourBox.tryTimer); tourBox.spot.remove(); tourBox.card.remove(); }
  tourBox = null;
  document.body.classList.remove("touring");
  if (finished) {
    remember("tourDone", tourFinished() + 1);
    try { localStorage.removeItem("cxscale.tourAt"); } catch (e) { /* fine */ }
    if (view !== "sets" && current && mayLeave()) location.hash = "sets";      // back to the set, to build it
    notice("Tour done. Learn has a lesson on each part of it, and the tour starts again from there.");
  } else if (at > 0 && at < TOUR.length - 1) {
    remember("tourAt", TOUR[at].id);
    showToast(alertBox("ready", "Tour paused", `At step ${at + 1} of ${TOUR.length}. Pick it up from Learn${tourTouch() ? "" : ", or press Ctrl+K and type “tour”"}.`), 6000);
  }
  if (view === "learn") render();         // the Learn page says where you are in it
}

// Wait (a few seconds at most) for what a step points at to be drawn, after going to its page.
async function tourTarget(step) {
  if (!step.target) return null;
  const find = () => {
    try { return typeof step.target === "function" ? step.target() : document.querySelector(step.target); }
    catch (e) { return null; }
  };
  for (let i = 0; i < 50; i++) {
    const t = find();
    if (t && t.getClientRects().length) return t;
    await new Promise(r => setTimeout(r, 80));
  }
  return null;
}

// The example set, added (when it isn't there) and opened.
async function tourUseExample() {
  const s = await api("/api/sets/example", "POST", {});
  current = s.id; remember("set", s.id);
  await load();
  return s;
}

// a step as a touch screen with no mouse shows it: its ``touch`` words in place of its own
const tourTouch = () => matchMedia("(pointer: coarse)").matches && !matchMedia("(any-pointer: fine)").matches;
function tourStep(i) { const s = TOUR[i]; return s && s.touch && tourTouch() ? { ...s, ...s.touch } : s; }

async function tourShow(i) {
  if (i < 0 || i >= TOUR.length) { endTour(i >= TOUR.length); return; }
  const step = tourStep(i);
  if (step.set && !current) {           // a set's page with no set: the example step first
    i = tourStepIndex("example");
    return tourShow(i);
  }
  if (tourAt !== i) tourStepAt = Date.now();       // (a step's Try it counts what is done from here)
  tourAt = i;
  remember("tourAt", step.id);
  document.body.classList.add("touring");
  if (!tourBox) {
    const spot = el("div", { className: "tour-spot", "aria-hidden": "true" });
    const card = el("div", { className: "tour-card", role: "dialog", "aria-modal": "false", "aria-labelledby": "tour-title", "aria-describedby": "tour-text" });
    document.body.append(spot, card);
    tourBox = { spot, card };
  }
  if (step.view && view !== step.view && !(step.view === "sets" && view === "model")) {
    if (!mayLeave()) { endTour(false); return; }
    location.hash = step.view;
  } else if (step.view === "sets" && view === "model") location.hash = "sets";
  if (location.hash.slice(1) !== view) await new Promise(r => setTimeout(r, 0));   // the page switched (and scrolled to its top) first
  tourDraw(step, null);
  const target = await tourTarget(step);
  if (tourAt !== i) return;             // moved on while it was being found
  if (target) {
    const r = target.getBoundingClientRect();
    const narrow = innerWidth <= 720;           // the card is docked at the foot: the target goes near the top
    const room = narrow ? innerHeight - tourBox.card.offsetHeight - 24 : innerHeight;
    if (narrow && (r.top < 64 || r.bottom > room)) scrollBy({ top: r.top - 72, behavior: glide() });
    else if (r.top < 0 || r.bottom > innerHeight) target.scrollIntoView({ behavior: glide(), block: r.height > innerHeight * .7 ? "start" : "center" });
  }
  tourBox.spot.classList.add("glide"); tourBox.card.classList.add("glide");
  tourDraw(step, target);
  tourKeepBeside(step, target);
  setTimeout(() => { if (tourBox && tourAt === i) { tourBox.spot.classList.remove("glide"); tourBox.card.classList.remove("glide"); } }, 350);
}

function tourDraw(step, target) {
  const { card } = tourBox;
  const i = tourAt, last = i === TOUR.length - 1;
  const back = el("button", { className: "btn small", type: "button", textContent: "Back", disabled: i === 0 });
  back.onclick = () => tourShow(i - 1);
  const next = el("button", { className: "btn small primary", type: "button" }, last ? "Finish" : i === 0 ? "Start the tour" : "Next", last ? null : ico("arrow"));
  next.onclick = () => tourShow(i + 1);
  const leave = el("button", { className: "btn small ghost", type: "button", textContent: i === 0 ? "Not now" : "Leave the tour" });
  leave.onclick = () => endTour(false);
  const extra = [];
  if (step.example) {
    const have = S.sets.find(s => s.id === "75895-1");
    const said = el("p", { className: "tour-said", role: "status" });
    const use = el("button", { className: "btn small primary", type: "button" }, ico(have ? "arrow" : "plus"), have ? "Open the example" : "Add the example set");
    use.onclick = once(use, async () => {
      said.textContent = have ? "Opening it…" : "Adding it…";
      try { await tourUseExample(); tourShow(i + 1); }
      catch (e) { said.textContent = e.message; }
    });
    extra.push(el("div", { className: "tour-actions" }, use, said));
    if (current && curSet()) next.replaceChildren(`Use ${curSet().name}`, ico("arrow"));
    else next.replaceChildren("Add it and go on", ico("arrow"));
    next.onclick = once(next, async () => {
      if (!current) { try { await tourUseExample(); } catch (e) { toast(e.message); return; } }
      tourShow(i + 1);
    });
    if (have && current === have.id) { extra.length = 0; next.replaceChildren("Next", ico("arrow")); }
  }
  clearInterval(tourBox.tryTimer);
  if (step.try) {           // something to do while the card shows: checked once it's done (it never holds the tour up)
    const done = () => (didAt[step.try.what] || 0) >= tourStepAt;
    const line = el("p", { className: "tour-try", role: "status" });
    const draw = () => {
      const ok = done();
      line.classList.toggle("done", ok);
      line.replaceChildren(ok ? ico("check") : ico("play"), ok ? step.try.done : step.try.ask);
      return ok;
    };
    if (!draw()) tourBox.tryTimer = setInterval(() => { if (draw()) clearInterval(tourBox.tryTimer); }, 250);
    extra.push(line);
  }
  const pct = Math.round((i / (TOUR.length - 1)) * 100);
  const more = step.more ? el("details", { className: "tour-more" }, el("summary", { textContent: "More detail" }), el("p", { textContent: step.more })) : null;
  if (more && recall("tourMore") === "1") more.open = true;          // kept open once you've asked for the detail
  if (more) more.addEventListener("toggle", () => remember("tourMore", more.open ? "1" : "0"));
  card.replaceChildren(
    el("div", { className: "tour-head" },
      el("span", { className: "tour-chapter", textContent: step.chapter }),
      el("span", { className: "tour-count num", textContent: `${i + 1} of ${TOUR.length}` })),
    el("div", { className: "tour-bar", role: "progressbar", "aria-label": "How far through the tour", "aria-valuemin": "0", "aria-valuemax": "100", "aria-valuenow": String(pct), style: `--p:${pct}` }),
    el("h2", { id: "tour-title", textContent: step.title }),
    el("p", { id: "tour-text", textContent: step.text }),
    more, ...extra,
    el("div", { className: "tour-foot" }, leave, el("span", { style: "flex:1" }), back, next));
  card.dataset.step = step.id;
  tourPlace(target);
  next.focus({ preventScroll: true });
}

// Light up ``target`` and put the card beside it: to its right, below, to its left or above, the first that fits on
// the screen; else at the foot of the screen. With no target, the card sits in the middle over a dimmed window.
function tourPlace(target) {
  if (!tourBox) return;
  const { spot, card } = tourBox;
  const pad = 6, gap = 14, vw = innerWidth, vh = innerHeight;
  const cw = card.offsetWidth, ch = card.offsetHeight;
  const r = target && target.isConnected ? target.getBoundingClientRect() : null;
  if (!r || (!r.width && !r.height)) {
    spot.classList.add("whole");
    spot.removeAttribute("style");
    card.style.left = Math.max(8, (vw - cw) / 2) + "px";
    card.style.top = Math.max(8, (vh - ch) / 2.4) + "px";
    card.classList.add("middle");
    return;
  }
  card.classList.remove("middle");
  const box = { l: Math.max(r.left - pad, 2), t: Math.max(r.top - pad, 2), r: Math.min(r.right + pad, vw - 2), b: Math.min(r.bottom + pad, vh - 2) };
  spot.classList.remove("whole");
  spot.style.left = box.l + "px"; spot.style.top = box.t + "px";
  spot.style.width = Math.max(0, box.r - box.l) + "px"; spot.style.height = Math.max(0, box.b - box.t) + "px";
  const clampY = y => Math.min(Math.max(8, y), vh - ch - 8), clampX = x => Math.min(Math.max(8, x), vw - cw - 8);
  const tries = [
    [box.r + gap, clampY(box.t), box.r + gap + cw <= vw - 8],
    [clampX(box.l), box.b + gap, box.b + gap + ch <= vh - 8],
    [box.l - gap - cw, clampY(box.t), box.l - gap - cw >= 8],
    [clampX(box.l), box.t - gap - ch, box.t - gap - ch >= 8],
  ];
  const ok = vw > 720 && tries.find(t => t[2]);
  const [x, y] = ok ? ok : [clampX(vw - cw - 16), vh - ch - 16];
  card.style.left = x + "px"; card.style.top = y + "px";
}

// Keep the light and the card on the target as the page scrolls, resizes or is drawn again (a render replaces it).
function tourKeepBeside(step, target) {
  if (tourFollow) tourFollow();
  let el_ = target, frame = 0;
  const again = () => {
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => {
      if (!tourBox) return;
      if (step.target && (!el_ || !el_.isConnected)) {
        try { el_ = typeof step.target === "function" ? step.target() : document.querySelector(step.target); } catch (e) { el_ = null; }
      }
      tourPlace(el_);
    });
  };
  const watch = new MutationObserver(again);
  watch.observe(document.getElementById("main"), { childList: true, subtree: true });
  watch.observe(document.getElementById("sidebar"), { childList: true, subtree: true });
  addEventListener("scroll", again, true);
  addEventListener("resize", again);
  tourFollow = () => { watch.disconnect(); removeEventListener("scroll", again, true); removeEventListener("resize", again); cancelAnimationFrame(frame); };
}

// Keys while the tour runs: → or Enter on the card goes on, ← goes back, Esc leaves (and keeps your place).
document.addEventListener("keydown", e => {
  if (tourAt < 0 || document.querySelector("dialog[open]") || e.ctrlKey || e.metaKey || e.altKey) return;
  const typing = e.target.closest && e.target.closest("input, textarea, select, [contenteditable]");
  if (e.key === "Escape") { e.preventDefault(); e.stopImmediatePropagation(); endTour(false); }
  else if (typing) return;
  else if (e.key === "ArrowRight" && !e.target.closest(".hero-view, canvas")) { e.preventDefault(); const b = tourBox && tourBox.card.querySelector(".tour-foot .primary"); if (b) b.click(); }
  else if (e.key === "ArrowLeft" && !e.target.closest(".hero-view, canvas") && tourAt > 0) { e.preventDefault(); tourShow(tourAt - 1); }
}, true);

// The offer, for someone new: a strip at the foot of the window, once, until the tour is taken or turned down.
function offerTour() {
  if (!S || recall("tourOffered") || tourAt >= 0 || document.getElementById("tour-offer") || view === "learn" || view === "start") return;
  const go = el("button", { className: "btn small primary", type: "button" }, ico("play"), "Take the tour");
  const no = el("button", { className: "btn small ghost", type: "button", textContent: "No thanks" });
  const bar = el("div", { className: "tour-offer", id: "tour-offer", role: "region", "aria-label": "The tour" },
    el("span", { className: "tour-offer-ico", "aria-hidden": "true" }, ico("sparkle")),
    el("div", {}, el("b", { textContent: "New to CXscale?" }), el("span", { textContent: " A three-minute tour shows you around, on a real set." })),
    go, no);
  go.onclick = () => { bar.remove(); startTour(0); };
  no.onclick = () => { remember("tourOffered", "1"); bar.remove(); notice("You'll find the tour under Learn whenever you want it."); };
  document.body.append(bar);
}
