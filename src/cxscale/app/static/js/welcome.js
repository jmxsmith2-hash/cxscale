// Getting started: shown once when something is missing (LDraw, Blender, or any set at all), and from the
// sidebar's Get started until everything is ready. Each step can be done right here.
"use strict";

let welcomeShown = false;
const welcomeSkipped = () => recall("welcomeSkipped") === "1";

// First visit with something missing: open on Getting started instead of a set that can't be built yet.
function startOnWelcome() {
  if (welcomeShown || welcomeSkipped() || location.hash) return false;
  welcomeShown = true;
  const st = S.setup;
  if (st.ldraw && st.blender && S.sets.length) return false;
  view = "start";
  history.replaceState(null, "", "#start");
  return true;
}

// The art: the same brick three times, each bigger than the last, standing on one line (the scale idea).
function growArt(cls) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 320 220"); svg.setAttribute("class", cls); svg.setAttribute("aria-hidden", "true");
  const brick = (x, w, fill, label) => {
    const h = w * .6, y = 190 - h, sw = w * .2, sh = w * .1;
    return `<g class="grow"><rect x="${x + w * .14}" y="${y - sh + 2}" width="${sw}" height="${sh + 4}" rx="${sw * .25}" fill="${fill}" opacity=".9"/>`
      + `<rect x="${x + w * .66}" y="${y - sh + 2}" width="${sw}" height="${sh + 4}" rx="${sw * .25}" fill="${fill}" opacity=".9"/>`
      + `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${w * .12}" fill="${fill}"/>`
      + `<rect x="${x}" y="${y + h * .72}" width="${w}" height="${h * .28}" rx="${w * .08}" fill="#000" opacity=".12"/>`
      + `<text x="${x + w / 2}" y="${y + h * .55}" text-anchor="middle" font-family="Outfit, sans-serif" font-weight="800" font-size="${w * .26}" fill="#fff">${label}</text></g>`;
  };
  svg.innerHTML = `<path d="M6 190.5h308" stroke="currentColor" stroke-opacity=".35" stroke-width="1.5" stroke-dasharray="4 5"/>`
    + brick(14, 56, "#B8860B", "1×") + brick(84, 84, "#1F5FA8", "2×") + brick(182, 124, "#C23B22", "3×");
  return svg;
}
function emptyArt() { return growArt("empty-art"); }

// The LDraw button's words: an earlier download that was cut off carries on, and a finished one is only unpacked
function ldrawLabel(fresh) {
  const kept = S.setup.ldraw_kept;
  if (!kept || kept.bytes < 1048576) return fresh;
  return kept.whole ? "Unpack the library (it's downloaded)" : `Carry on with the download (${mb(kept.bytes)} MB done)`;
}

// Blender downloaded by CXscale (Windows and Linux, where blender.org packs it to run from any folder): a button,
// then the download's progress in ``box``. ``again()`` gives what the box held, put back when it fails.
let blenderJob = null;
function blenderDownloadBtn(box, again, words = "Download Blender for me") {
  const d = S.setup.blender_download;
  if (!d) return null;
  const b = el("button", { className: "btn primary", type: "button" }, ico("download"), `${words} (${d.mb} MB)`);
  b.title = `Blender ${d.version} from blender.org, into CXscale's own folder: nothing is installed on the system`;
  b.onclick = async () => {
    b.disabled = true;
    try { watchBlender(box, (await api("/api/setup/blender-download", "POST")).job, again); }
    catch (e) { box.replaceChildren(alertBox("bad", "Couldn't start the download", e.message), ...again()); }
  };
  return b;
}
async function watchBlender(box, job, again) {
  blenderJob = job;
  for (;;) {
    let j;
    try { j = await api("/api/jobs/" + job); }
    catch (e) { blenderJob = null; box.replaceChildren(alertBox("bad", "Lost track of the download", e.message)); return; }
    if (!box.isConnected) return;               // the page was drawn again: the new one takes over (blenderJob)
    if (j.state === "running") {
      const what = j.message || "Downloading Blender";
      const detail = !j.total ? "Starting…" : what.startsWith("Downloading") ? `${mb(j.done)} of ${mb(j.total)} MB` : `${Math.round(100 * j.done / j.total)}%`;
      box.replaceChildren(progressBox(j.done, j.total, detail, what + "…"));
      await new Promise(r => setTimeout(r, 700));
    } else if (j.state === "failed") {
      blenderJob = null;
      box.replaceChildren(alertBox("bad", "Couldn't get Blender", j.error), ...again());
      return;
    } else { blenderJob = null; await load(); notice("Blender is ready: CXscale can build now."); return; }
  }
}

// LDraw and Blender both missing, and CXscale can fetch Blender here: one button starts the two downloads side by
// side (Get started, the Parts library page). ``ldraw`` and ``blender`` say where each one's progress goes:
// { watch(job), failed(error) }. Null when there's no such choice.
function bothButton(className, ldraw, blender, then = () => {}) {
  const st = S.setup;
  if (st.ldraw || st.blender || !st.blender_download || ldrawJob || blenderJob) return null;
  const b = el("button", { className, type: "button" }, ico("download"), `Download both (about ${100 + st.blender_download.mb} MB)`);
  b.title = "The LDraw library and Blender, side by side, into CXscale's own folder: nothing is installed on the system";
  b.onclick = async () => {
    b.disabled = true;
    then();
    await Promise.all([
      api("/api/setup/ldraw", "POST").then(r => ldraw.watch(r.job), ldraw.failed),
      api("/api/setup/blender-download", "POST").then(r => blender.watch(r.job), blender.failed)]);
  };
  return b;
}

// The tour's button on Get started: take it, or pick it up
function tourBtn() {
  const saved = tourSaved();
  const b = el("button", { className: "btn", type: "button" }, ico("play"), saved > 0 ? "Pick up the tour" : "Take the tour");
  b.onclick = () => startTour(saved > 0 ? saved : 0);
  return b;
}

// Add the example set and open it (Get started, the empty Sets page)
function exampleBtn() {
  const b = el("button", { className: "btn primary", type: "button" }, ico("plus"), "Add the example set");
  b.onclick = once(b, async () => {
    try { const s = await tourUseExample(); location.hash = "sets"; notice(`Added ${s.name}: ${s.parts} parts and ${s.steps} building steps.`); }
    catch (e) { toast(e.message); }
  });
  return b;
}

function welcomeView(main) {
  const st = S.setup;
  const hasSets = S.sets.length > 0;
  const allDone = !!(st.ldraw && st.blender && hasSets);

  const ldBody = el("div", { className: "body", "aria-live": "polite" });
  function watchLdraw(job) {
    ldrawJob = job;
    (async () => {
      for (;;) {
        let j;
        try { j = await api("/api/jobs/" + job); }
        catch (e) { ldBody.replaceChildren(alertBox("bad", "Lost track of the download", e.message)); ldrawJob = null; return; }
        if (!ldBody.isConnected) return;
        if (j.state === "running") {
          const unpack = j.message === "Unpacking";
          ldBody.replaceChildren(progressBox(j.done, j.total, j.total ? (unpack ? `${j.done} of ${j.total} files` : `${mb(j.done)} of ${mb(j.total)} MB`) : "Starting…", unpack ? "Unpacking…" : "Downloading…"));
          await new Promise(r => setTimeout(r, 700));
        } else if (j.state === "failed") {
          ldrawJob = null; ldBody.replaceChildren(alertBox("bad", "Couldn't get the LDraw library", j.error), ldButton("Try again")); return;
        } else { ldrawJob = null; await load(); return; }
      }
    })();
  }
  function ldButton(text) {
    const b = el("button", { className: "btn primary", type: "button" }, ico("download"), text);
    b.onclick = async () => {
      b.disabled = true;
      try { watchLdraw((await api("/api/setup/ldraw", "POST")).job); }
      catch (e) { b.disabled = false; ldBody.replaceChildren(alertBox("bad", "Couldn't start the download", e.message), ldButton("Try again")); }
    };
    return b;
  }
  if (st.ldraw) ldBody.replaceChildren(el("span", { className: "path", textContent: st.ldraw }));
  else if (ldrawJob) watchLdraw(ldrawJob);
  else ldBody.replaceChildren(ldButton(ldrawLabel("Download it (about 130 MB)")));

  const blBody = el("div", { className: "body", "aria-live": "polite" });
  const check = el("button", { className: "btn", type: "button" }, ico("rotate"), "Check again");
  check.onclick = async () => {
    check.disabled = true;
    try {
      if ((await api("/api/setup/blender", "POST")).blender) { await load(); return; }
      blBody.replaceChildren(el("p", { className: "note", role: "status", textContent: "Still not found. Install it, then check again." }), actionsRow());
    } catch (e) { blBody.replaceChildren(alertBox("bad", "Couldn't look", e.message), actionsRow()); }
    check.disabled = false;
  };
  const actionsRow = () => el("div", { className: "actions" },
    blenderDownloadBtn(blBody, () => [actionsRow()], "Download it"),
    el("a", { className: st.blender_download ? "btn" : "btn primary", href: st.blender_url, target: "_blank", rel: "noopener" }, ico(st.blender_download ? "arrow" : "download"), st.blender_download ? "From blender.org" : "Get Blender"), check);
  if (st.blender) blBody.replaceChildren(el("span", { className: "path", textContent: st.blender }));
  else if (blenderJob) watchBlender(blBody, blenderJob, () => [actionsRow()]);
  else blBody.replaceChildren(actionsRow());

  const step = (done, icon, title, text, body) => el("section", { className: "panel step-card" + (done ? " done" : "") },
    el("span", { className: "step-ico" }, ico(done ? "check" : icon)),
    el("span", { className: "step-state", textContent: done ? "Ready" : "To do" }),
    el("h3", { textContent: title }), el("p", { textContent: text }), body);

  const skip = el("button", { className: "btn", type: "button", textContent: allDone ? "Go to my sets" : "Skip for now" });
  skip.onclick = () => { remember("welcomeSkipped", "1"); location.hash = "sets"; };
  const toSteps = () => document.getElementById("steps").scrollIntoView({ behavior: glide() });
  const blender = () => [actionsRow()];
  let first = bothButton("btn light", {
    watch: watchLdraw, failed: e => ldBody.replaceChildren(alertBox("bad", "Couldn't start the download", e.message), ldButton("Try again")) }, {
    watch: job => watchBlender(blBody, job, blender), failed: e => blBody.replaceChildren(alertBox("bad", "Couldn't start the download", e.message), ...blender()) }, toSteps);
  if (!first) {
    first = !st.ldraw || !st.blender
      ? el("a", { className: "btn light", href: "#steps" }, ico("arrow"), "Set it up")
      : el("a", { className: "btn light", href: "#add" }, ico("plus"), "Add a set");
    first.onclick = e => { if (first.getAttribute("href") === "#steps") { e.preventDefault(); toSteps(); } };
  }

  main.replaceChildren(el("div", { className: "wrap welcome" },
    el("section", { className: "welcome-hero" },
      el("div", {},
        el("span", { className: "eyebrow", textContent: allDone ? "All set" : "Welcome to CXscale" }),
        el("h1", { style: "margin-top:1rem", textContent: "Print any brick set, at any size." }),
        el("p", { textContent: "From 1× to 10×, with every hole, stud and joint given the clearance your printer needs, so the parts still snap together." }),
        el("div", { className: "actions" }, first, tourBtn(), skip)),
      growArt("welcome-art")),
    el("div", { className: "page-head", id: "steps" },
      el("span", { className: "page-kicker", textContent: "Three steps" }),
      el("h2", { style: "font-size:1.75rem", textContent: allDone ? "You're ready to build" : "Get ready to build" })),
    el("div", { className: "steps-grid" },
      step(!!st.ldraw, "library", "The LDraw parts library", "The shape of every part, from the free LDraw library. Downloaded once.", ldBody),
      step(!!st.blender, "cube", "Blender", `Free 3D software (${st.blender_min} or later) that repairs each part's mesh before it is scaled.`, blBody),
      step(hasSets, "sets", "Your first set", "Start with the example (a Porsche 911 Turbo, built), or add one by its number or from a file.",
        el("div", { className: "body" }, hasSets
          ? el("span", { className: "path", textContent: `${S.sets.length} set${S.sets.length === 1 ? "" : "s"} ready` })
          : el("div", { className: "actions" }, exampleBtn(), el("a", { className: "btn", href: "#add" }, ico("plus"), "Another set"))))),
    el("section", { className: "panel then", "aria-label": "Then" },
      el("h2", { textContent: "Then, your first print" }),
      el("ol", {}, ...[
        ["Tell it your printer", "On the Printer page: plates are packed for its bed, and colors fitted to its AMS.", "#printer"],
        ["Choose a scale", "On the set's page: 2× doubles every side."],
        ["Print a fit test", "A few small pieces that find the clearance your printer needs, before the big job."],
        ["Build the set", "CXscale makes every part and packs them onto plates, ready for your slicer."],
        ["Print it, plate by plate", "Track printing says which plate is next and what's left."],
      ].map(([b, t, href]) => el("li", {}, href ? el("a", { href }, el("b", { textContent: b })) : el("b", { textContent: b }), el("span", { textContent: t })))),
      el("p", { className: "muted" }, "Learn has a checklist that checks these off as you go. ",
        el("a", { href: "#learn", textContent: "Open Learn" })))));
}
