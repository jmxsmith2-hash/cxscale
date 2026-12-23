// The Parts library page: LDraw and Blender, the pre-build, and the space builds take on disk.
"use strict";

function setupPanel() {
  const ld = S.setup.ldraw, bl = S.setup.blender, ready = !!(ld && bl);
  const row = (done, title, ...body) => el("li", { className: done ? "ok" : "" },
    el("span", { className: "mark", "aria-hidden": "true", textContent: done ? "✓" : "•" }),
    el("div", { className: "body" }, el("b", {}, title, el("span", { className: "sr", textContent: done ? " (ready)" : " (needed)" })), ...body));
  const ldBox = el("div", { className: "body", style: "width:100%", "aria-live": "polite" });
  const blBox = el("div", { className: "body", "aria-live": "polite" });
  const solBox = el("div", { className: "body", "aria-live": "polite" });

  async function watch(job) {                     // the LDraw download: bytes while downloading, then files
    ldrawJob = job;
    for (;;) {
      let j;
      try { j = await api("/api/jobs/" + job); }
      catch (e) { ldBox.replaceChildren(alertBox("bad", "Lost track of the download", e.message)); ldrawJob = null; return; }
      if (!ldBox.isConnected) return;     // the page was redrawn: the new panel takes over
      if (j.state === "running") {
        const unpack = j.message === "Unpacking";
        const box = progressBox(j.done, j.total, j.total ? (unpack ? `${j.done} of ${j.total} files` : `${mb(j.done)} of ${mb(j.total)} MB`) : (unpack ? "Unpacking…" : "Starting the download…"), unpack ? "Unpacking the library…" : "Downloading the LDraw library…");
        ldBox.replaceChildren(box);
        await new Promise(r => setTimeout(r, 700));
      } else if (j.state === "failed") {
        ldrawJob = null;
        ldBox.replaceChildren(alertBox("bad", "Couldn't get the LDraw library", j.error), startLdraw("Try again"));
        return;
      } else { ldrawJob = null; await load(); return; }
    }
  }
  function startLdraw(text) {
    const b = el("button", { className: "btn primary", type: "button", textContent: text });
    b.onclick = async () => {
      b.disabled = true;
      try { const r = await api("/api/setup/ldraw", "POST"); watch(r.job); }
      catch (e) { b.disabled = false; ldBox.replaceChildren(alertBox("bad", "Couldn't start the download", e.message), startLdraw("Try again")); }
    };
    return b;
  }
  const check = el("button", { className: "btn", type: "button", textContent: "Check again" });
  check.onclick = async () => {
    check.disabled = true;
    try {
      const r = await api("/api/setup/blender", "POST");
      if (r.blender) { await load(); return; }
      blBox.replaceChildren(el("p", { className: "muted", role: "status", textContent: "Still not found. Install Blender, then press Check again." }), ...blWays().slice(1));
    } catch (e) { blBox.replaceChildren(alertBox("bad", "Couldn't look", e.message), check); }
    check.disabled = false;
  };
  const link = el("a", { href: S.setup.blender_url, target: "_blank", rel: "noopener", textContent: "blender.org/download" });
  const blWays = () => S.setup.blender_download
    ? [el("p", { className: "muted" }, `Blender ${S.setup.blender_min} or later repairs the LDraw parts. It's free: CXscale can download Blender ${S.setup.blender_download.version} into its own folder (nothing is installed on the system), or get it from `, link, ", install it the usual way, then press Check again."),
      el("div", { className: "row" }, blenderDownloadBtn(blBox, () => blWays()), check)]
    : [el("p", { className: "muted" }, `Blender ${S.setup.blender_min} or later repairs the LDraw parts. It's free: get it from `, link, ", install it the usual way, then press Check again."), check];

  if (ld) ldBox.replaceChildren(el("span", { className: "path", textContent: ld }));
  else if (ldrawJob) watch(ldrawJob);
  else ldBox.replaceChildren(el("p", { className: "muted", textContent: `CXscale can download the official complete library (about 130 MB, done once) into ${S.setup.home}.` }), startLdraw(ldrawLabel("Download the LDraw library")));
  if (bl) blBox.replaceChildren(el("span", { className: "path", textContent: bl }));
  else if (blenderJob) watchBlender(blBox, blenderJob, () => blWays());
  else blBox.replaceChildren(...blWays());

  if (ready) {
    const go = el("button", { className: "btn primary", type: "button", textContent: "Make the solids now" });
    const later = el("button", { className: "btn", type: "button", textContent: "Not now" });
    go.onclick = async () => {
      go.disabled = later.disabled = true;
      try {
        const ch = (await api("/api/prebuild")).choice;
        await api("/api/prebuild", "PUT", { on: true, scale: ch.scale, clearance: ch.clearance, solids: true });
        remember("solidsOffer", "no"); render();
      } catch (e) { go.disabled = later.disabled = false; solBox.replaceChildren(alertBox("bad", "Couldn't start", e.message), go, later); }
    };
    later.onclick = () => { remember("solidsOffer", "no"); render(); };
    solBox.replaceChildren(el("p", { className: "muted", textContent: "Optional. Blender repairs each part the first time a set uses it, so you can build right away. This does it for every part ahead of time, in the background: two to four days on a laptop and about 40 GB of disk. After it, any set builds in seconds at any scale. You can stop it whenever you like and it carries on where it stopped." }),
      el("div", { className: "actions" }, go, later));
  }

  const both = bothButton("btn primary", {
    watch, failed: e => ldBox.replaceChildren(alertBox("bad", "Couldn't start the download", e.message), startLdraw("Try again")) }, {
    watch: job => watchBlender(blBox, job, () => blWays()), failed: e => blBox.replaceChildren(alertBox("bad", "Couldn't start the download", e.message), ...blWays()) },
    () => bothRow.remove());
  const bothRow = both ? el("div", { className: "actions both-row" }, both, el("span", { className: "muted", textContent: "or one at a time, below" })) : null;
  return el("section", { className: "panel setup", "aria-label": "Setup" },
    cardTitle("library", ready ? "You're set up" : "Setup needed before building",
      ready ? "CXscale found everything it needs." : "Two things CXscale needs. Each gets a check mark when it's ready."),
    bothRow,
    el("ul", {},
      row(!!ld, "The LDraw parts library", ldBox),
      row(!!bl, "Blender", blBox),
      ready && solidsOffered() ? row(false, "Make the solids", solBox) : null));
}

let preTimer = null;
function prebuildPanel() {
  const scaleSel = el("select", { id: "pre-scale" }, ...S.scales.map(sc => el("option", { value: sc.value, textContent: sc.label })));
  const clSel = el("select", { id: "pre-cl" }, ...S.clearances.map(c => el("option", { value: c.name, textContent: `${NAMES[c.name]}, ${c.mm} mm` })));
  const sw = el("input", { type: "checkbox", id: "pre-on", role: "switch" });
  const solidsBox = el("input", { type: "checkbox", id: "pre-solids" });
  const solidsLabel = el("label", { htmlFor: "pre-solids", className: "muted", style: "display:flex;gap:.4rem;align-items:center" }, solidsBox,
    "Solids only, for every scale and clearance");
  const label = el("label", { className: "switch" }, sw, el("span", { className: "track", "aria-hidden": "true" }), "Pre-build");
  // fine solids: made once at 6x detail, which every scale to 10x makes the same, so no build makes a part again
  const fineBox = el("input", { type: "checkbox", id: "pre-fine", role: "switch", "aria-describedby": "pre-fine-what" });
  const fineWhat = el("p", { id: "pre-fine-what", className: "muted fine-what" });
  const fineLabel = el("label", { className: "switch" }, fineBox, el("span", { className: "track", "aria-hidden": "true" }),
    "Fine solids for every scale");
  function sayFine() {
    fineWhat.replaceChildren(...(fineBox.checked ? [
      el("b", { textContent: "On: no part is ever made again. " }),
      "Each part's solid is made once, at the detail 6x needs. 6x and every bigger scale would make the same one, so a build at any scale up to 10x uses it as it is. Smaller scales use it too. The cost is Blender's time now: about three times as long a part. The files are no bigger (a sample of 24 parts came out a third smaller).",
    ] : [
      el("b", { textContent: "Off: each solid has the detail this scale needs. " }),
      "That serves every scale up to 3x. A build at 4x or more stops to make a part's solid again in Blender, finer, the first time it needs it, and keeps the finer one.",
    ]), " Parts LDraw already draws closed don't go through Blender and are the same either way.");
  }
  sayFine();
  // until the first answer: the library's part list is worked out once (it opens every file), then kept
  const status = el("div", { className: "pre-status", "aria-live": "polite" },
    el("p", { className: "muted", textContent: "Counting the library's parts… The first time, this takes a minute or two." }));
  let v = null, first = true;
  const n = x => Number(x).toLocaleString();

  let busy = false;
  async function refresh() {
    if (busy) return;          // one ask at a time: a slow answer must not pile up more asks behind it
    busy = true;
    try {
      const q = first || (v && v.on) ? "" : `?scale=${scaleSel.value}&clearance=${clSel.value}&solids=${solidsBox.checked}&fine=${fineBox.checked}`;
      v = await api("/api/prebuild" + q);
    } catch (e) { status.replaceChildren(el("p", { className: "muted", textContent: e.message })); return; }
    finally { busy = false; }
    if (first || v.on) { scaleSel.value = String(v.on ? v.scale : v.choice.scale); clSel.value = v.on ? v.clearance : v.choice.clearance; solidsBox.checked = v.on ? v.solids : v.choice.solids; fineBox.checked = v.on ? v.fine : v.choice.fine; sayFine(); }
    first = false;
    draw();
  }
  function draw() {
    const stopping = v.state === "stopping";
    sw.checked = v.on && !stopping; sw.disabled = stopping;
    solidsBox.disabled = fineBox.disabled = v.on;
    scaleSel.disabled = clSel.disabled = v.on || solidsBox.checked;      // a solid serves every scale and clearance
    const parts = [];
    if (v.on) {
      const pct = v.total ? Math.round(100 * v.done / v.total) : 0;
      const bar = el("div", { className: "bar", role: "progressbar" }, el("div", { style: `width:${pct}%` }));
      bar.setAttribute("aria-valuemin", "0"); bar.setAttribute("aria-valuemax", String(v.total || 1)); bar.setAttribute("aria-valuenow", String(v.done));
      parts.push(el("div", { className: "row-between" },
        el("b", { textContent: stopping ? "Finishing the current part, then stopping…" : v.waiting ? "Waiting: your build comes first" : v.solids ? "Making the solids of the library, for every scale" : `Building the library at ${v.scale_label}, ${NAMES[v.clearance]}` }),
        el("span", { className: "muted num", textContent: `${n(v.done)} of ${n(v.total)}` })), bar);
      const bits = [];
      if (v.current && !v.waiting) bits.push(v.at_once > 1 ? `${v.at_once} parts at once, now ${v.current}` : `now on part ${v.current}`);
      bits.push(v.eta_seconds ? `about ${took(v.eta_seconds)} to go` : "working out the time…");
      bits.push(`${v.free_gb} GB free on the disk`);
      if (v.failed) bits.push(`${v.failed} could not be built`);
      parts.push(el("p", { className: "muted", textContent: bits.join(" · ") }));
    } else {
      if (v.state === "done") parts.push(el("b", { textContent: v.solids ? "Done: every part has its solid, so a set builds in seconds at any scale." : `Done: the library is built at ${v.scale_label}, ${NAMES[v.clearance]}.` }));
      else if (v.state === "stopped") parts.push(el("b", { textContent: `Stopped at ${n(v.done)} of ${n(v.total)}. Switch it on to carry on.` }));
      else if (v.state === "low_disk" || v.state === "failed") parts.push(alertBox("bad", v.state === "low_disk" ? "Stopped: the disk is nearly full" : "The pre-build stopped", v.error));
      if (v.failed) parts.push(el("p", { className: "muted", textContent: `${v.failed} part${v.failed === 1 ? "" : "s"} could not be built` + (v.failures[0] ? `, for example ${v.failures[0].part}: ${v.failures[0].why}` : "") }));
      const p = v.plan;
      parts.push(el("p", { className: p ? "" : "muted", textContent: !p ? "The LDraw library wasn't found, so there's nothing to build yet."
        : p.left === 0 ? (solidsBox.checked ? "Every part already has its solid." : `Every part is already built at ${scaleSel.value}x, ${NAMES[clSel.value]}.`)
        : `${n(p.left)} of ${n(p.parts)} parts still to build${p.remade ? ` (${n(p.remade)} of them made again in Blender, finer ${fineBox.checked ? "for every scale" : "for this scale"})` : ""}: about ${p.gb.toFixed(1)} GB of disk and ${p.hours.toFixed(1)} h of this computer. Parts already built are skipped.` }));
    }
    status.replaceChildren(...parts);
  }
  scaleSel.onchange = clSel.onchange = solidsBox.onchange = () => refresh();
  fineBox.onchange = () => { sayFine(); refresh(); };
  sw.onchange = async () => {
    const want = sw.checked;
    try { v = await api("/api/prebuild", "PUT", { on: want, scale: parseFloat(scaleSel.value), clearance: clSel.value, solids: solidsBox.checked, fine: fineBox.checked }); }
    catch (e) { sw.checked = !want; status.replaceChildren(alertBox("bad", want ? "Couldn't start" : "Couldn't stop", e.message)); return; }
    draw();
  };
  clearInterval(preTimer);
  preTimer = setInterval(() => { if (document.getElementById("pre-on")) refresh(); else clearInterval(preTimer); }, 3000);
  refresh();

  return el("section", { className: "panel prebuild", "aria-label": "Pre-build the parts library" },
    cardTitle("build", "Pre-build the parts library", "Build ahead, in the background, so sets come out in seconds"),
      el("p", { className: "lead", textContent: "Builds every LDraw part, in order, at one scale and one clearance, in the background. A set that uses them later builds in seconds. Switch it off whenever you like; it carries on from where it stopped. With solids only, it does just the slow step (Blender), once for every scale and clearance: a set then builds in seconds at any of them." }),
    el("div", { className: "pre-row" },
      el("div", { className: "field" }, el("label", { htmlFor: "pre-scale", textContent: "Scale" }), scaleSel),
      el("div", { className: "field" }, el("label", { htmlFor: "pre-cl", textContent: "Clearance" }), clSel),
      solidsLabel, label),
    el("div", { className: "fine-row" }, fineLabel, fineWhat),
    status);
}

// "Older solids": the big parts' solids Blender made before its step was last improved. Looked for when asked (it
// reads every solid's note), then made again in the background, each at the scale it was made at; builds come first.
let oldTimer = null;
function oldSolidsPanel() {
  const body = el("div", { className: "pre-status", "aria-live": "polite" });
  const n = x => Number(x).toLocaleString();
  const parts = k => `${n(k)} big part${k === 1 ? "" : "s"}`;
  const took = s => s < 3600 ? `${Math.max(1, Math.round(s / 60))} min` : `${(s / 3600).toFixed(s < 36000 ? 1 : 0)} h`;
  let v = null;

  async function act(action, btn) {
    if (btn) btn.disabled = true;
    try { v = await api("/api/solids/old", "POST", { action }); draw(); }
    catch (e) { body.replaceChildren(alertBox("bad", action === "make" ? "Couldn't start" : action === "stop" ? "Couldn't stop" : "Couldn't look", e.message)); }
    finally { if (btn) btn.disabled = false; }
  }
  const button = (text, icon, action, primary) => {
    const b = el("button", { className: "btn" + (primary ? " primary" : ""), type: "button" }, ico(icon), text);
    b.onclick = () => act(action, b);
    return b;
  };
  function bar(done, total) {
    const b = el("div", { className: "bar", role: "progressbar" }, el("div", { style: `width:${total ? Math.round(100 * done / total) : 0}%` }));
    b.setAttribute("aria-valuemin", "0"); b.setAttribute("aria-valuemax", String(total || 1)); b.setAttribute("aria-valuenow", String(done));
    return b;
  }
  function draw() {
    const out = [];
    if (v.state === "checking") {
      out.push(el("div", { className: "row-between" }, el("b", { textContent: "Looking at every solid…" }),
        el("span", { className: "muted num", textContent: v.notes ? `${n(v.read)} of ${n(v.notes)}` : "" })), bar(v.read, v.notes));
    } else if (v.state === "making" || v.state === "stopping") {
      out.push(el("div", { className: "row-between" },
        el("b", { textContent: v.state === "stopping" ? "Finishing the parts in Blender now, then stopping…" : `Making them again${v.scale_label ? ` at ${v.scale_label}` : ""}` }),
        el("span", { className: "muted num", textContent: `${n(v.done)} of ${n(v.total)}` })), bar(v.done, v.total));
      out.push(el("p", { className: "muted", textContent: [v.eta_seconds ? `about ${took(v.eta_seconds)} to go` : "working out the time…",
        "a build you start goes first", v.failed ? `${v.failed} could not be made` : ""].filter(Boolean).join(" · ") }));
      if (v.state === "making") out.push(el("div", { className: "actions" }, button("Stop", "pause", "stop")));
    } else {
      if (v.state === "failed") out.push(alertBox("bad", "It stopped", v.error));
      if (v.state === "done" && v.made) out.push(el("b", { textContent: `Done: ${parts(v.made)} made again. Each set's parts are cut from them at its next build.` }));
      if (v.state === "stopped") out.push(el("b", { textContent: `Stopped after ${n(v.made)}. The rest keep their old solid until you carry on.` }));
      if (v.failed) out.push(el("p", { className: "muted", textContent: `${v.failed} could not be made, for example ${v.failures[0]}. They keep working as before and are tried again at their next build.` }));
      if (v.found === null) {
        out.push(el("p", { className: "muted", textContent: "Not looked for yet. The first look reads every solid, so it takes a few minutes; after that it's quick." }),
          el("div", { className: "actions" }, button("Look for them", "search", "check")));
      } else if (v.found === 0) {
        out.push(el("p", { textContent: "None: every big part's solid is up to date." }));
      } else {
        out.push(el("p", {}, el("b", { className: "num", textContent: parts(v.found) }),
          ` can come out closer to LDraw's shape. Making them again takes about ${took(v.seconds)} of this computer, in the background; you can stop and carry on whenever you like.`),
          el("div", { className: "actions" }, button(v.state === "stopped" ? "Carry on" : "Make them again", "rotate", "make", true), button("Look again", "search", "check")));
      }
    }
    body.replaceChildren(...out);
  }
  async function refresh() {
    try { v = await api("/api/solids/old"); } catch (e) { body.replaceChildren(alertBox("bad", "Couldn't ask", e.message)); return; }
    draw();
  }
  clearInterval(oldTimer);
  oldTimer = setInterval(() => {
    if (!body.isConnected) { clearInterval(oldTimer); return; }
    if (v && ["checking", "making", "stopping"].includes(v.state)) refresh();
  }, 3000);
  refresh();
  return el("section", { className: "panel prebuild", "aria-label": "Older solids" },
    cardTitle("rotate", "Older solids", "Big parts made before Blender's step was improved"),
    el("p", { className: "lead", textContent: "Big parts, like baseplates, hulls and wings, are remeshed with coarser cubes than small ones, and Blender's step for them has been improved since. Made again, their solids come out closer to LDraw's shape. Small parts aren't affected." }),
    body);
}

// "Builds on disk": the space builds take, the biggest first, and freeing it from draft builds and from the builds
// of sets that were deleted. One build is deleted from its set's page (Your builds).
function storagePanel() {
  const body = el("div", { className: "pre-status", "aria-live": "polite" }, el("p", { className: "muted", textContent: "Looking at the build folder…" }));
  const msg = el("p", { className: "muted", role: "status" });
  async function refresh() {
    let r;
    try { r = await api("/api/storage"); }
    catch (e) { body.replaceChildren(alertBox("bad", "Couldn't look at the build folder", e.message)); return; }
    if (!body.isConnected && !first) return;
    first = false;
    if (!r.builds.length) { body.replaceChildren(el("p", { className: "muted", textContent: "No builds yet: each build of a set keeps its plates and parts here." })); return; }
    const sum = rows => rows.reduce((n, b) => n + b.bytes, 0);
    const drafts = r.builds.filter(b => b.draft), orphans = r.builds.filter(b => b.set_deleted);
    const names = Object.fromEntries(S.sets.map(s => [s.id, s.name]));
    const clean = (rows, text, what) => {
      if (!rows.length) return null;
      const b = el("button", { className: "btn small", type: "button" }, ico("trash"), `${text} · ${diskSize(sum(rows))}`);
      b.onclick = async () => {
        if (!window.confirm(`Delete ${rows.length} ${what}? It frees ${diskSize(sum(rows))}. What you checked on the tracker is kept.`)) return;
        b.disabled = true;
        try {
          const done = await api("/api/storage/clean", "POST", { drafts: what.includes("draft"), orphans: what.includes("deleted") });
          msg.textContent = `Deleted ${done.removed.length} build${done.removed.length === 1 ? "" : "s"}, freed ${diskSize(done.bytes)}.` + (done.busy.length ? ` Not deleted: ${done.busy.join("; ")}` : "");
          Object.keys(pastBuilds).forEach(k => delete pastBuilds[k]);
          await refresh();
        } catch (e) { b.disabled = false; msg.textContent = e.message; }
      };
      return b;
    };
    const top = r.builds.slice(0, 8);
    body.replaceChildren(...[
      el("p", {}, el("b", { className: "num", textContent: diskSize(r.bytes) }), ` in ${r.builds.length} build${r.builds.length === 1 ? "" : "s"}, in `, el("span", { className: "muted", style: "overflow-wrap:anywhere", textContent: r.folder })),
      el("div", { className: "tablewrap" }, el("table", {},
        el("thead", {}, el("tr", {}, ...["Set", "Build", "Size"].map((h, i) => el("th", { className: i === 2 ? "r" : "", textContent: h })))),
        el("tbody", {}, ...top.map(b => el("tr", {},
          el("td", {}, names[b.set] || b.set, b.set_deleted ? el("span", { className: "tag warn", textContent: "set deleted", style: "margin-left:.375rem" }) : null),
          el("td", { className: "num" }, b.build.replace(/-draft$/, ""), b.draft ? el("span", { className: "tag", textContent: "draft", style: "margin-left:.375rem" }) : null),
          el("td", { className: "r num", textContent: diskSize(b.bytes) })))))),
      r.builds.length > top.length ? el("p", { className: "note", textContent: `And ${r.builds.length - top.length} smaller.` }) : null,
      (drafts.length || orphans.length) ? el("div", { className: "actions" },
        clean(drafts, "Delete draft builds", `draft build${drafts.length === 1 ? "" : "s"}`),
        clean(orphans, "Delete builds of deleted sets", `build${orphans.length === 1 ? "" : "s"} of deleted sets`)) : null,
      msg,
      el("p", { className: "note", textContent: "To delete one build, use Your builds on its set's page. A build deleted is made again by building it." })].filter(Boolean));
  }
  let first = true;
  refresh();
  return el("section", { className: "panel prebuild", "aria-label": "Builds on disk" },
    cardTitle("folder", "Builds on disk", "Each build keeps its plates, parts and instructions"), body);
}

let toastTimer = null;
