// Learn (#learn): the tour (take it, pick it up, take it again), a checklist to a first good print, a short lesson on
// each idea in CXscale with a "Show me" that starts the tour at it, the words CXscale uses, and common questions.
// A lesson's words are its tour step's (tour.js), so the two always say the same.
"use strict";

// Each lesson: the tour step it shows (its title, text and detail), an icon, and a short name for its card
const LESSONS = [
  ["hello", "sparkle", "What CXscale does"], ["rail", "plus", "Adding a set"], ["scale", "ruler", "Scale"],
  ["clearance", "ruler", "Clearance"], ["fit", "test", "Fit tests"], ["plates", "plates", "Plates and colors"],
  ["order", "steps", "Building order"], ["build", "bolt", "Building"], ["builds", "folder", "Your files"],
  ["track", "track", "Tracking a print"], ["printer", "printer", "Your printer"], ["library", "library", "LDraw and Blender"],
  ["minifigures", "minifigure", "Mini figures"], ["keys", "star", "The keyboard"],
];

// The words, in plain English
// How a set becomes bricks in your hand: the whole of CXscale in five stages, each with the tour step that shows it
const FLOW = [
  ["sets", "A set", "Its parts list: from Rebrickable by its number, from a model file, or the example.", "rail"],
  ["library", "Each part's shape", "From LDraw's free library, repaired once in Blender and kept for every later build.", "library"],
  ["ruler", "Your size and fit", "Every part made at your scale, with clearance where parts meet so they still snap together.", "scale"],
  ["plates", "Plates", "The pieces packed onto your printer's bed, a color to a plate, as 3MF files for your slicer.", "plates"],
  ["track", "Print and build", "Print plate by plate, check each off, and build it from the instructions.", "track"],
];

const GLOSSARY = [
  ["3MF", "The file CXscale writes: a 3D model with its colors and settings, that slicers such as Bambu Studio, PrusaSlicer and OrcaSlicer open."],
  ["API key", "A free code a website gives you so programs can ask it for things. CXscale needs none: with your own Rebrickable key it asks its API first, and the key stays on this computer."],
  ["AMS", "Bambu Lab's Automatic Material System: a box holding several spools so one print can use several colors. CXscale can merge a print's colors to fit it."],
  ["Axle", "The cross-shaped rod in Technic sets. Axle holes get their own clearance, so wheels turn and gears mesh."],
  ["Bed", "The flat area your printer prints on. CXscale packs plates to fit it, and warns about parts too big for it."],
  ["Blender", "Free 3D software. CXscale runs it in the background to repair each part's shape once, before scaling it."],
  ["Brim", "A thin flat ring a slicer adds around a part's foot so it sticks to the bed. Space between parts leaves room for one."],
  ["Clearance", "The small gap CXscale adds where two parts meet, per wall, so they push together without forcing. 0.2 mm (Normal) suits most printers."],
  ["Draft", "A quicker, smaller build for a test print: curves a little less round, the same clearance."],
  ["Filament", "The plastic your printer melts, sold on spools. PLA is the usual one; TPU is a soft, bendy one CXscale uses for capes."],
  ["Fit test", "A small print of each joint at several clearances, numbered, to find the one your printer likes. Pick the number that fit best and every build uses it."],
  ["LDraw", "A free, community-made library of nearly every brick ever made, as 3D shapes. CXscale builds every part from it."],
  ["Mini figure", "The small brick people. CXscale makes them at any scale, painted from a photo, with smooth arms and hands."],
  ["Nozzle", "The tip your printer's plastic comes out of. 0.4 mm is the usual one; a smaller nozzle prints finer detail, slower. Set it on the Printer page."],
  ["Pin hold", "How far a Technic pin's snap lip stands past the hole: more holds tighter but pushes in harder."],
  ["Plate", "One print job: a bed full of pieces, all one color, ready to slice and print."],
  ["Press fit", "A clearance below zero (Grip, Wedge, Jam), for printers that print holes a little big: parts are pressed together."],
  ["Rebrickable", "A free website listing every set's parts. CXscale reads the files it publishes, so a set can be added by its number with no account."],
  ["Scale", "How many times bigger than the real brick. At 2× every part is twice as long, wide and tall, and takes about eight times the plastic."],
  ["Slicer", "The program that turns a 3D model into instructions for your printer, layer by layer: Bambu Studio, PrusaSlicer, OrcaSlicer, Cura."],
  ["Solid", "A part's shape after Blender has repaired it. Made once per part, then reused at every scale."],
  ["Step", "One page of building instructions: the pieces added at that point. CXscale can print in step order."],
  ["Stud", "The round bump on top of a brick. Tubes underneath grip it: the joint CXscale gets right at every scale."],
  ["Supports", "Scaffolding a slicer adds under parts that overhang, removed after printing. CXscale stands each part the way up that prints it best: studs and holes round first, then as little on supports as it can. Leave more space between parts for them."],
  ["Technic pin", "The small peg that joins Technic beams. CXscale shapes each pin to go in and still hold."],
];

const FAQ = [
  ["Do I need a Bambu Lab printer?", "No. Bambu Lab printers get ready-made projects with their own presets, but every plate is a 3MF that PrusaSlicer, OrcaSlicer, Cura and most other slicers open. Give your printer's bed size on the Printer page."],
  ["Do I have to install Blender myself?", "On a Mac, yes (from blender.org, or with Homebrew). On Windows and Linux, the Parts library page can download it into CXscale's own folder for you: nothing is installed on the system. Blender you already have works just as well."],
  ["Why is my first build slow?", "The first time a part is built, Blender repairs its shape: a few seconds a part. That happens once per part; every later build of it, at any scale, reuses it. To get it done ahead of time, use Make the solids now on the Parts library page."],
  ["My parts are too tight (or too loose). What now?", "Print a fit test from the Test prints card and press the number that fit best. Or move one step: too tight, go up (Tight → Easy → Normal → Loose); falling apart, go down."],
  ["Does anything leave my computer?", "No. CXscale runs on your own computer. It only goes online to download the LDraw library, to download Blender if you ask it to, to get Rebrickable's parts lists or look in LDraw's library when you add a set by its number, and to send a phone alert if you set one up."],
  ["Can I stop a long build and carry on later?", "Yes. Pause, in the Build queue, stops it once the parts under way are done; Carry on picks it up from there, even after CXscale was closed. Every part already made is kept, so nothing is done twice."],
  ["Where are my files?", "In the builds folder of CXscale's own folder (.cxscale in your home folder): one folder per set and build. Open plates folder on a build takes you there."],
  ["How much filament will it take?", "The Build card estimates it before you build, from the parts' sizes. Compare every scale shows every scale side by side, with the cost at your spool price."],
  ["Can I print a set I only have the instructions for?", "Yes: add it by its number (its parts list comes from Rebrickable), then give CXscale the instruction PDFs from lego.com on the Building order card, and it reads each step's new pieces from them."],
  ["Can I undo things?", "Deleting a set, a recolor and a part swap each show an Undo button. On the command line, cxscale undelete and cxscale undo do the same."],
];

// Something wrong? What CXscale found here (as cxscale doctor --json gives it, the home folder written ~), copied
// for a problem report, and where to send one
const REPORT_URL = "https://github.com/jmxsmith2-hash/cxscale/issues/new/choose";
function reportCard() {
  const copy = el("button", { className: "btn small", type: "button" }, ico("check"), "Copy the details");
  const said = el("p", { className: "muted", role: "status" });
  copy.onclick = async () => {
    try {
      const text = JSON.stringify(await api("/api/report"), null, 1);
      try { await navigator.clipboard.writeText(text); said.textContent = "Copied: paste it where the form asks what CXscale found."; }
      catch (e) {             // no clipboard here: show it to copy by hand
        const box = el("textarea", { className: "report-text", readOnly: true, rows: 8, value: text });
        box.setAttribute("aria-label", "The details");
        said.replaceChildren("Select it and copy it:", box);
        box.select();
      }
    } catch (e) { said.textContent = e.message; }
  };
  return el("section", { className: "panel card", "aria-label": "Something wrong?" },
    cardTitle("bell", "Something wrong?", "A button that does nothing, a build that stops, a part that doesn't fit"),
    el("p", { textContent: "Tell us on GitHub: the form asks for what helps. Copy the details first: CXscale's version, your system, and whether LDraw and Blender are found. Nothing personal: your home folder is written ~." }),
    el("div", { className: "actions" }, copy, el("a", { className: "btn small", href: REPORT_URL, target: "_blank", rel: "noopener" }, "Report it")),
    said);
}

function learnView(main) {
  const note = document.getElementById("news-offer");      // Learn lists what's new itself
  if (note) note.remove();
  const done = tourFinished(), saved = tourSaved();
  const tourMsg = saved > 0 ? `You stopped at step ${saved + 1} of ${TOUR.length}: ${TOUR[saved].title}.`
    : done ? `You've taken it ${done === 1 ? "once" : done + " times"}. Take it again any time.`
    : `${TOUR.length} short steps, about three minutes, on a real set.`;
  const go = el("button", { className: "btn light", type: "button" }, ico("play"), saved > 0 ? "Pick up where I left off" : done ? "Take the tour again" : "Take the tour");
  go.onclick = () => startTour(saved > 0 ? saved : 0);
  const over = saved > 0 ? el("button", { className: "btn", type: "button", textContent: "Start over" }) : null;
  if (over) over.onclick = () => startTour(0);

  // the road to a first good print, checked off from what CXscale can see
  const anyBuild = S.sets.some(s => s.builds);
  const fitDone = !!(S.printer && Object.keys(S.printer.clearance_by_scale || {}).length);
  const roads = [
    [!!S.setup.ldraw, "Get the LDraw parts library", "The shapes of every part.", "#library"],
    [!!S.setup.blender, S.setup.blender_download ? "Get Blender" : "Install Blender", S.setup.blender_download ? "Free; it repairs each part once. CXscale can download it for you." : "Free; it repairs each part once.", "#library"],
    [S.sets.length > 0, "Add a set", "The example Porsche is one press away.", "#add"],
    [fitDone, "Print a fit test", "Ten minutes that save a big print.", "#sets"],
    [anyBuild, "Build a set", "Plates ready for your slicer.", "#sets"],
    [done > 0, "Take the tour", "See every part of the window.", null],
  ];
  const checked = roads.filter(r => r[0]).length;
  const road = el("section", { className: "panel card", "aria-label": "Your first print" },
    cardTitle("check", "Your first print", checked === roads.length ? "All done: you know your way around." : `${checked} of ${roads.length} done`),
    el("div", { className: "tour-bar", role: "progressbar", "aria-label": "Steps to a first print done", "aria-valuemin": "0", "aria-valuemax": String(roads.length), "aria-valuenow": String(checked), style: `--p:${Math.round(checked / roads.length * 100)}` }),
    el("ol", { className: "road" }, ...roads.map(([ok, title, text, href]) => el("li", { className: ok ? "ok" : "" },
      el("span", { className: "road-tick", "aria-hidden": "true" }, ok ? ico("check") : null),
      el("div", {}, el("b", {}, href && !ok ? el("a", { href, textContent: title }) : title), el("span", { textContent: (ok ? " Done. " : " ") + text })),
      ok ? el("span", { className: "sr-only", textContent: "done" }) : null))));
  if (S.sets.length === 0) {
    const ex = el("button", { className: "btn small primary", type: "button" }, ico("plus"), "Add the example set");
    ex.onclick = once(ex, async () => { try { const s = await tourUseExample(); notice(`Added ${s.name}: ${count(s.parts, "part")}, ${count(s.steps, "building step")}.`); location.hash = "sets"; } catch (e) { toast(e.message); } });
    road.append(el("div", { className: "actions" }, ex));
  }

  const flow = el("section", { className: "panel card how", "aria-labelledby": "how-title" },
    el("h2", { id: "how-title", className: "how-title", textContent: "How it works, from a set to bricks in your hand" }),
    el("ol", { className: "how-flow" }, ...FLOW.map(([icon, name, text, step], i) => {
      const show = el("button", { className: "link-btn", type: "button", textContent: "Show me" });
      show.setAttribute("aria-label", `Show me: ${name}`);
      show.onclick = () => startTour(step);
      return el("li", {},
        el("span", { className: "how-num", "aria-hidden": "true", textContent: String(i + 1) }),
        el("span", { className: "ico ico-" + icon, "aria-hidden": "true" }, ico(icon)),
        el("b", { textContent: name }), el("span", { textContent: text }), show);
    })));

  const lessons = el("div", { className: "lessons" }, ...LESSONS.map(([id, icon, name]) => {
    const step = TOUR[tourStepIndex(id)];
    const show = el("button", { className: "btn small", type: "button" }, ico("play"), "Show me");
    show.onclick = () => startTour(id);
    show.setAttribute("aria-label", `Show me: ${name}`);
    return el("article", { className: "panel lesson", id: "lesson-" + id },
      el("div", { className: "lesson-head" }, el("span", { className: "ico ico-" + icon }, ico(icon)), el("h3", { textContent: name })),
      el("p", { textContent: step.text }),
      step.more ? el("details", { className: "tour-more" }, el("summary", { textContent: "More detail" }), el("p", { textContent: step.more })) : null,
      el("div", { className: "lesson-foot" }, show));
  }));

  const find = el("input", { type: "search", className: "search", id: "gloss-find", placeholder: "Find a word", autocomplete: "off" });
  find.setAttribute("aria-label", "Find a word");
  const words = el("dl", { className: "gloss" });
  const none = el("p", { className: "muted", role: "status" });
  const drawWords = () => {
    const q = find.value.trim().toLowerCase();
    const hits = GLOSSARY.filter(([w, d]) => !q || w.toLowerCase().includes(q) || d.toLowerCase().includes(q));
    words.replaceChildren(...hits.flatMap(([w, d]) => [el("dt", { textContent: w }), el("dd", { textContent: d })]));
    none.textContent = hits.length ? "" : `No word with “${find.value.trim()}” in it.`;
  };
  find.oninput = drawWords;
  drawWords();

  const hero = el("section", { className: "welcome-hero learn-hero", "aria-label": "The tour" },
    el("div", {},
      el("span", { className: "eyebrow", textContent: "The tour" }),
      el("h2", { textContent: "A walk around the window" }),
      el("p", { textContent: tourMsg }),
      el("div", { className: "actions" }, go, over)),
    growArt("welcome-art"));
  const lessonsHead = el("div", { className: "page-head", id: "lessons" }, el("span", { className: "page-kicker", textContent: "Lessons" }), el("h2", { textContent: "One idea at a time" }));
  const wordsCard = el("section", { className: "panel card", "aria-label": "Words" },
    cardTitle("library", "Words CXscale uses", "From 3MF to Technic pin"), find, none, words);
  const faqCard = el("section", { className: "panel card", "aria-label": "Questions" },
    cardTitle("star", "Common questions", "Quick answers"),
    el("div", { className: "faq" }, ...FAQ.map(([q, a]) => el("details", {}, el("summary", { textContent: q }), el("p", { textContent: a })))));
  const report = reportCard();
  const news = el("section", { className: "panel card", id: "whats-new", "aria-label": "What's new" },
    cardTitle("sparkle", "What's new", `What came with CXscale ${S.version}`), newsSection());
  // the search (Ctrl+K's): sets, pages, lessons, words and things to do. A button, so a phone or tablet reaches it too
  const searchBtn = el("button", { className: "btn small", type: "button", id: "learn-search" }, ico("search"), "Search everything");
  searchBtn.onclick = () => paletteDialog();
  const searchAll = el("div", { className: "row learn-search" }, searchBtn,
    tourTouch() ? null : el("span", { className: "muted", textContent: "or press Ctrl+K (⌘K on a Mac) anywhere" }));
  // Go to: Learn is long, so a button for each of its parts, as on a set's page
  const jump = jumpBar([["The tour", hero], ["How it works", flow], ["First print", road], ["Lessons", lessonsHead],
    ["Words", wordsCard], ["Questions", faqCard], ["Something wrong?", report], ["What's new", news]]);

  main.replaceChildren(el("div", { className: "wrap learn" },
    el("div", { className: "page-head" }, el("span", { className: "page-kicker", textContent: "Help" }), el("h1", { textContent: "Learn CXscale" }),
      el("p", { textContent: "Every idea in CXscale, in plain words. Open More detail for the numbers, or press Show me to see it in the window." }),
      searchAll),
    jump, hero, flow, road, lessonsHead, lessons,
    el("div", { className: "cards2" }, wordsCard, faqCard),
    report, news));
}

// ---- help where the question comes up: a small "?" beside a control's name, with a short answer ----

// key: { title, text, more, show (the tour step Show me starts at) }; tour steps lend their words where they fit
const TIPS = {
  scale: { from: "scale" },
  clearance: { from: "clearance" },
  morefit: { title: "More fit settings", show: "clearance",
    text: "Each part of a brick can have a clearance of its own, in mm: the studs, the tubes under bricks, the inside walls, pin and axle holes, gear teeth, clips, thin bars and the holes they go in, a hand's grip, and a mini figure's joints. Pins that are hard to push in want more; wheels that wobble want less.",
    more: "Keep a number in this set, or on the printer for every set; this set's comes first. A fit test has rows for most of them, so you can try them side by side and keep the one that fits." },
  pinhold: { title: "Pin hold", show: "fit",
    text: "How far a Technic pin's snap lip stands past the hole it goes through. More holds tighter but is harder to push in; less pushes in easily but comes out easily too.",
    more: "It is the same at every scale, since it is about your printer, not the part's size. 0.12 mm suits most printers. The fit test's pin hold row has five pins from 0.05 to 0.2 mm to try in one hole." },
  order: { from: "order" },
  steps: { title: "Building steps", show: "order",
    text: "The steps of the set's instructions: which pieces go on at each point. A set from a model file has them already; for any other set, CXscale can read them from the instruction PDFs on lego.com.",
    more: "With steps, plates can follow the order you build in, and a build draws a picture of each step. Review the pieces shows each step's parts beside the instruction page, to check what was read." },
  gap: { title: "Space between parts", show: "plates",
    text: "The room left between pieces on a plate. 6 mm suits most prints. Less fits more pieces on each plate; more leaves room for brims and supports.",
    more: "Brims (a thin ring around a part's foot, to stop it lifting) need about 5 mm around each part. Tall thin parts printed with supports want 8 mm or more." },
  ams: { title: "Fit prints to the AMS", show: "plates",
    text: "A printed pattern (a face, a sticker) can have more colors than your printer holds at once. This merges its closest colors until it fits your AMS, so a plate never asks for a spool swap.",
    more: "Set how many colors your printer holds on the Printer page (an AMS holds 4). Off keeps every color: Bambu Studio then asks for a spool swap part way through." },
  draft: { title: "Draft quality", show: "plates",
    text: "A quicker, smaller build for a test print: curves come out a little less round, and the clearance is just the same. Drafts go in a folder of their own, so a full build isn't replaced.",
    more: "Good for checking the size and the fit of a few parts before the full set. Build again with Draft off for the parts you keep." },
  anycolor: { title: "Any color", show: "plates",
    text: "Prints the whole set on one filament, whatever color you have, to use up old spools. With color left out, the plates are packed by size alone, so there are fewer of them and no spool swaps.",
    more: "It is kept with the set, so the next build does the same. Printed patterns are left off, as they need their own colors. The building steps and their pictures still show each piece's own color." },
  apikey: { title: "Rebrickable API key",
    text: "Not needed to add a set by its number. It lets CXscale ask Rebrickable's live API instead of its published lists. Make an account at rebrickable.com, then open Settings, API and copy the key shown there.",
    more: "It is kept on this computer for next time, and only sent to Rebrickable. Use its official model needs no key: it reads the set's LDraw model instead, where there is one." },
  cloth: { title: "Cape and cloth thickness", show: "minifigures",
    text: "A mini figure's cape or skirt is drawn paper-thin. CXscale makes it at least this thick, so it prints in enough layers (in a soft filament, TPU) not to tear.",
    more: "0.8 mm is four layers of 0.2 mm. 0 leaves it as LDraw draws it." },
};

function tipFor(key) {
  const t = TIPS[key];
  if (!t) return null;
  if (!t.from) return t;
  const step = TOUR[tourStepIndex(t.from)];
  return { title: step.title, text: step.text, more: step.more, show: t.from };
}

let tipOpen = null;
function closeTip(back) {
  if (!tipOpen) return;
  const { pop, btn, off } = tipOpen;
  tipOpen = null;
  off();
  pop.remove();
  btn.setAttribute("aria-expanded", "false");
  if (back && btn.isConnected) btn.focus();
}

// A "?" button for ``key`` (one of TIPS), to put after a control's name
function helpTip(key, label) {
  const t = tipFor(key);
  if (!t) return null;
  const btn = el("button", { className: "help-tip", type: "button", "aria-label": `What is ${label || t.title}?`, "aria-expanded": "false", textContent: "?" });
  btn.onclick = e => {
    e.stopPropagation();
    const was = tipOpen && tipOpen.btn === btn;
    closeTip(false);
    if (was) return;
    const show = t.show ? el("button", { className: "btn small", type: "button" }, ico("play"), "Show me") : null;
    if (show) show.onclick = () => { closeTip(false); startTour(t.show); };
    const more = t.more ? el("details", { className: "tour-more" }, el("summary", { textContent: "More detail" }), el("p", { textContent: t.more })) : null;
    if (more && recall("tourMore") === "1") more.open = true;
    const pop = el("div", { className: "help-pop", role: "dialog", "aria-label": t.title, tabIndex: -1 },
      el("h3", { textContent: t.title }), el("p", { textContent: t.text }), more,
      el("div", { className: "help-foot" }, el("a", { href: "#learn", textContent: "All lessons" }), show));
    pop.addEventListener("click", ev => ev.stopPropagation());
    document.body.append(pop);
    const place = () => {          // under its "?" (above, where there's no room below); gone once the ? is off the screen
      const r = btn.getBoundingClientRect(), w = pop.offsetWidth, h = pop.offsetHeight;
      if (!btn.isConnected || r.bottom < 0 || r.top > innerHeight) { closeTip(false); return; }
      pop.style.left = Math.min(Math.max(8, r.left - 12), innerWidth - w - 8) + "px";
      pop.style.top = (r.bottom + 8 + h > innerHeight - 8 ? Math.max(8, r.top - h - 8) : r.bottom + 8) + "px";
    };
    place();
    btn.setAttribute("aria-expanded", "true");
    const away = () => closeTip(false);
    const key_ = ev => { if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); closeTip(true); } };
    document.addEventListener("click", away);
    document.addEventListener("keydown", key_, true);
    addEventListener("scroll", place, { passive: true, capture: true });
    addEventListener("resize", place);
    addEventListener("hashchange", away);
    tipOpen = { pop, btn, off: () => {
      document.removeEventListener("click", away); document.removeEventListener("keydown", key_, true);
      removeEventListener("scroll", place, { capture: true }); removeEventListener("resize", place); removeEventListener("hashchange", away);
    } };
    pop.focus({ preventScroll: true });
  };
  return btn;
}

// A control's name with its "?" (set.js's cards)
function ctlTitle(text, key) {
  return el("span", { className: "ctl-title" }, text, helpTip(key, text));
}
