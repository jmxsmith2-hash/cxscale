// On a set's page: the builds it already has (shown again without building), about what a build at the chosen
// scale would take, its parts list, and renaming or deleting it.
"use strict";

const pastBuilds = {};       // set id -> its builds, newest first (GET /api/sets/{id}/builds), once fetched
const buildsAsked = {};      // set id -> the fetch in flight, so the card and the estimate share one

function loadBuilds(id, fresh = false) {
  if (!fresh && pastBuilds[id]) return Promise.resolve(pastBuilds[id]);
  if (!fresh && buildsAsked[id]) return buildsAsked[id];
  return buildsAsked[id] = api(`/api/sets/${encodeURIComponent(id)}/builds`)
    .catch(() => pastBuilds[id] || [])
    .then(list => {
      pastBuilds[id] = list;
      delete buildsAsked[id];
      const set = S.sets.find(s => s.id === id);
      if (set) set.builds = list.length;
      return list;
    });
}

// About the filament and time at ``sc``: a build at that scale gives its own numbers; else, with builds at two other
// scales, how filament and time grow between them is measured (the two either side of ``sc``, or the two nearest) and
// the nearer one is scaled by that; with one scale only, by its cube. At each scale a build of the same quality comes
// first, then the newest. The same rule as sets/history.py's ``estimate``. null when no build has every part made.
function estimateAt(builds, sc, draft) {
  const ok = (builds || []).filter(b => b.failed === 0 && b.parts > 0 && b.filament_g > 0);
  if (!ok.length) return null;
  const best = {};
  ok.slice().sort((a, b) => ((a.draft !== !!draft) - (b.draft !== !!draft)) || b.built_at - a.built_at)
    .forEach(b => { if (!(b.scale in best)) best[b.scale] = b; });
  if (best[sc]) return { grams: best[sc].filament_g, hours: best[sc].hours, from: best[sc], exact: true };
  const scales = Object.values(best).map(b => b.scale);
  const dist = s => Math.abs(s - sc) / Math.max(s, sc);
  const near = scales.slice().sort((a, b) => dist(a) - dist(b) || a - b);
  const below = scales.filter(s => s < sc), above = scales.filter(s => s > sc);
  const pair = below.length && above.length ? [Math.max(...below), Math.min(...above)] : near.length > 1 ? near.slice(0, 2) : null;
  const power = (a, b, sa, sb) => a > 0 && b > 0 && sa !== sb ? Math.min(Math.max(Math.log(b / a) / Math.log(sb / sa), 1.5), 3) : 3;
  let first = best[near[0]], also = null, pg = 3, ph = 3;
  if (pair) {
    const lo = best[pair[0]], hi = best[pair[1]];
    pg = power(lo.filament_g, hi.filament_g, lo.scale, hi.scale);
    ph = power(lo.hours, hi.hours, lo.scale, hi.scale);
    first = dist(lo.scale) <= dist(hi.scale) ? lo : hi;
    also = first === lo ? hi : lo;
  }
  const f = sc / first.scale;
  return { grams: first.filament_g * f ** pg, hours: first.hours * f ** ph, from: first, also, exact: false };
}

// Before building: the parts too big for the bed at a scale, and the model's size (GET /api/sets/{id}/fit), each
// asked for once per set and scale. ``forgetFit`` when the set's builds or the bed change.
const fitAsked = {};
function fitAt(id, sc) {
  const key = `${id}@${sc}`;
  return fitAsked[key] || (fitAsked[key] = api(`/api/sets/${encodeURIComponent(id)}/fit?scale=${sc}`).catch(() => { delete fitAsked[key]; return null; }));
}
function forgetFit(id) { Object.keys(fitAsked).filter(k => k.startsWith(id + "@")).forEach(k => delete fitAsked[k]); }

// "Bed fit" on the Build card: what doesn't lie straight on the bed, and what the build does with it.
const HOW = { cut: "cut into pieces that fit", across: "laid across at an angle", own: "too big: a file of its own" };
function fitLines(f) {
  if (!f) return null;
  const unsized = (f.unknown || []).length;
  // nothing to size the parts from: not "Every part fits"
  if (unsized && !f.from_build && !S.setup.ldraw)
    return { text: "Not known yet", short: "Not known", why: "No part could be sized: the LDraw library, which has each part's shape, isn't set up yet (Parts library).", model: null, warn: false };
  const count = how => f.oversize.filter(o => o.how === how).length;
  const bits = [count("cut") && `${count("cut")} cut to fit`, count("across") && `${count("across")} across`,
    count("own") && `${count("own")} too big`].filter(Boolean);
  const text = f.oversize.length ? bits.join(", ") : unsized ? "Every part it could size fits" : "Every part fits";
  const noSize = unsized ? ` ${unsized} part${unsized === 1 ? " has" : "s have"} no size (not in LDraw).` : "";
  const why = (f.oversize.length
    ? f.oversize.map(o => `${o.copies > 1 ? o.copies + " × " : ""}${o.name || o.id} (${o.dims_mm.map(d => Math.round(d)).join(" × ")} mm): ${HOW[o.how]}`).join(". ") + "."
      + (f.from_build ? "" : " Sizes from LDraw's parts: a build may stand a part up another way.")
    : "") + noSize;
  const model = f.model_mm ? `about ${f.model_mm.map(d => (d / 10).toFixed(d < 1000 ? 1 : 0)).join(" × ")} cm` : null;
  const short = f.oversize.length ? text : unsized ? "Fits, as far as known" : "Fits";     // the Compare table's
  return { text, short, why, model, warn: f.oversize.some(o => o.how !== "across") };
}

// "Compare every scale" on the Build card: each scale's model size, filament, time, cost and bed fit side by side;
// given the space it must stand in (a shelf, W × D × H cm) or the most hours of printing, the biggest scale that
// keeps to them is picked out. A row's scale button goes to that scale. ``pick(scale)``; ``redraw()`` once open.
function parseSpace(text) {
  const n = String(text || "").replace(/(\d),(\d)/g, "$1.$2").match(/\d+(?:\.\d+)?/g);
  return n && n.length === 3 && n.every(x => +x > 0) ? n.map(Number) : null;
}
// stood on a shelf the model may turn (width and depth swap), but not lie down
function fitsSpace(dimsMm, cm) {
  if (!dimsMm || !cm) return null;
  const [w, d, h] = dimsMm.map(x => x / 10), [W, D, H] = cm;
  return h <= H && ((w <= W && d <= D) || (w <= D && d <= W));
}
function scaleCompare(s, pick, current) {
  const space = el("input", { type: "text", id: "cmp-space", placeholder: "80 × 30 × 40", autocomplete: "off", inputMode: "decimal", value: recall("space") || "" });
  const hours = el("input", { type: "number", id: "cmp-hours", min: 1, step: 1, placeholder: "Any", value: recall("maxHours") || "" });
  const body = el("div", { className: "tablewrap" }, el("p", { className: "muted", textContent: "Working out each scale's size…" }));
  const say = el("div", { className: "cmp-say", "aria-live": "polite" });
  const fits = {};
  let loaded = false, every = false;
  const more = el("button", { className: "btn small ghost", type: "button" });
  more.onclick = () => { every = !every; draw(); };
  const box = el("details", { className: "share compare" },
    el("summary", {}, "Compare every scale"),
    el("p", { className: "muted", textContent: "Which scale to print: each one's size, filament, time and cost. Say where it has to stand, or how long you'll print, and the biggest scale that keeps to it is picked out." }),
    el("div", { className: "pre-row" },
      el("div", { className: "field" }, el("label", { htmlFor: "cmp-space", textContent: "Space it must fit, cm (W × D × H)" }), space),
      el("div", { className: "field" }, el("label", { htmlFor: "cmp-hours", textContent: "Most hours of printing" }), hours)),
    say, body, el("div", { className: "actions" }, more));
  function draw() {
    const builds = pastBuilds[s.id] || [];
    const cm = parseSpace(space.value), maxH = Number(hours.value) > 0 ? Number(hours.value) : null;
    const now = current();
    const rows = S.scales.map(sc => {
      const f = fits[sc.value], fl = fitLines(f), e = estimateAt(builds, sc.value, S.setup.draft);
      const inSpace = fitsSpace(f && f.model_mm, cm), inTime = maxH && e ? e.hours <= maxH : null;
      return { sc, f, fl, e, inSpace, inTime, ok: (!cm || inSpace === true) && (!maxH || inTime === true) };
    });
    const best = cm || maxH ? rows.filter(r => r.ok).pop() : null;
    const dash = "—";
    // the whole scales, LDraw's own 3.24x and the ones in play; Show every scale for the halves
    const shown = every ? rows : rows.filter(r => Number.isInteger(r.sc.value) || r.sc.value === 3.24 || r.sc.value === now || r === best);
    more.textContent = every ? "Fewer scales" : `Show every scale (${rows.length})`;
    more.style.display = rows.length === shown.length && !every ? "none" : "";      // (a .btn outranks hidden)
    const costs = rows.some(r => r.e && money(r.e.grams));
    const cmText = d => d.map(x => x / 10).map(c => c < 10 ? c.toFixed(1) : String(Math.round(c))).join(" × ");
    const tag = (cls, text) => el("span", { className: "tag" + (cls ? " " + cls : ""), style: "margin-left:.375rem", textContent: text });
    const cell = (text, right) => el("td", { className: (right ? "r " : "") + "num", style: "white-space:nowrap", textContent: text });
    body.replaceChildren(el("table", {},
      el("thead", {}, el("tr", {}, ...["Scale", "Model, cm", "Filament", "Time", ...(costs ? ["Cost"] : []), "Bed"]
        .map((h, i) => el("th", { className: i > 1 && h !== "Bed" ? "r" : "", style: "white-space:nowrap", textContent: h })))),
      el("tbody", {}, ...shown.map(r => {
        const go = el("button", { className: "btn small ghost", type: "button", textContent: r.sc.label });
        go.setAttribute("aria-label", `Go to ${r.sc.label}`);
        go.onclick = () => pick(r.sc.value);
        const tr = el("tr", { className: (cm || maxH) && !r.ok ? "muted" : "" },
          el("td", { style: "white-space:nowrap" }, go,
            r.sc.value === now ? tag("", "chosen") : null,
            r === best ? tag("ok", "biggest that fits") : null,
            cm && r.inSpace === false ? tag("warn", "too big") : null,
            maxH && r.inTime === false ? tag("warn", "too long") : null),
          cell(r.f && r.f.model_mm ? cmText(r.f.model_mm) : dash),
          cell(r.e ? grams(r.e.grams) : dash, true),
          cell(r.e ? hoursText(r.e.hours) : dash, true),
          ...(costs ? [cell(r.e && money(r.e.grams) ? money(r.e.grams) : dash, true)] : []),
          el("td", { title: r.fl ? r.fl.why : "" },
            r.fl ? el("span", { className: r.fl.warn ? "tag warn" : "", textContent: r.fl.short }) : dash));
        if (r.sc.value === now) tr.setAttribute("aria-current", "true");
        return tr;
      }))));
    const lines = [];
    if (best) {
      const use = el("button", { className: "btn small primary", type: "button", textContent: `Use ${best.sc.label}` });
      use.onclick = () => pick(best.sc.value);
      const bits = [best.fl && best.fl.model, best.e && `${grams(best.e.grams)} and ${hoursText(best.e.hours)} of printing`].filter(Boolean).join(", ");
      lines.push(el("p", { className: "row" }, el("span", {}, el("b", { textContent: `${best.sc.label} is the biggest that fits` }), bits ? `: ${bits}.` : "."), best.sc.value === now ? null : use));
    } else if (cm || maxH) {
      lines.push(el("p", { className: "muted", textContent: rows.some(r => (cm && r.inSpace == null) || (maxH && r.inTime == null))
        ? "Not every scale can be checked yet: " + (maxH && !rows.some(r => r.e) ? "the hours come from a build of this set, so build it once at any scale."
          : !rows.some(r => r.f && r.f.model_mm) ? "a parts list doesn't say how big the model is. Give the set its model file (Find its model, on its 3D model page) and the sizes show here."
          : "some sizes aren't known (parts not in your LDraw library).")
        : "None fits: even the smallest scale is too big for that." }));
    }
    if (space.value.trim() && !cm) lines.push(el("p", { className: "muted", textContent: "Give the space as three numbers in cm: width, depth and height, like 80 × 30 × 40." }));
    if (!builds.some(b => b.failed === 0 && b.parts > 0 && b.filament_g > 0)) lines.push(el("p", { className: "note", textContent: "Filament, time and cost show once the set has a build at any scale; each scale is then worked out from it." }));
    say.replaceChildren(...lines);
  }
  async function load() {
    if (loaded) return;
    loaded = true;
    await Promise.all(S.scales.map(sc => fitAt(s.id, sc.value).then(f => { fits[sc.value] = f; })));
    if (box.isConnected) draw();
  }
  box.addEventListener("toggle", () => { if (box.open) { if (!loaded) load(); else draw(); } });
  space.oninput = () => { remember("space", space.value.trim()); if (loaded) draw(); };
  hours.oninput = () => { remember("maxHours", hours.value); if (loaded) draw(); };
  box.redraw = () => { if (box.open && loaded) draw(); };
  return box;
}

// Space on disk: "86 MB", "1.4 GB".
function diskSize(n) { return n >= 1e9 ? `${(n / 1e9).toFixed(n >= 1e10 ? 0 : 1)} GB` : n >= 1e6 ? `${Math.round(n / 1e6)} MB` : `${Math.max(1, Math.round(n / 1e3))} kB`; }

function grams(g) { return g >= 1000 ? `${(g / 1000).toFixed(g >= 10000 ? 0 : 1)} kg` : `${Math.round(g)} g`; }
function hoursText(h) { return h >= 48 ? `${Math.round(h / 24)} days` : h >= 10 ? `${Math.round(h)} h` : `${(Math.round(h * 10) / 10)} h`; }

function ago(sec) {
  const d = Date.now() / 1000 - sec;
  if (d < 90) return "just now";
  if (d < 3600) return `${Math.round(d / 60)} min ago`;
  if (d < 86400 * 1.5) return `${Math.round(d / 3600)} h ago`;
  if (d < 86400 * 45) return `${Math.round(d / 86400)} days ago`;
  return new Date(sec * 1000).toLocaleDateString();
}

// The "Estimate" line of the Build card: "about 840 g · 31 h · $18", and where it comes from.
function estimateLine(s, sc) {
  const builds = pastBuilds[s.id];
  if (!builds) return null;
  const e = estimateAt(builds, sc, S.setup.draft);
  if (!e) return { text: "Build once to see", why: builds.length ? "A build with every part made is needed to work it out from." : "Worked out from a build of this set, at any scale." };
  const cost = money(e.grams);
  const text = `about ${grams(e.grams)} · ${hoursText(e.hours)}` + (cost ? ` · ${cost}` : "");
  const why = e.exact ? `From your ${e.from.scale_label} ${NAMES[e.from.clearance] || e.from.clearance} build.`
    : e.also ? `Worked out from your ${[e.from, e.also].sort((a, b) => a.scale - b.scale).map(b => b.scale_label).join(" and ")} builds: how filament and time grew between them, carried on to ${sc}x. Rough: your slicer knows better.`
    : `Scaled from your ${e.from.scale_label} build by the cube of the scale, so ${sc}x is ${((sc / e.from.scale) ** 3).toFixed(sc > e.from.scale ? 1 : 2)} times as much. A build at a second scale makes it closer; your slicer knows better.`;
  return { text, why };
}

// "Your builds": each build of the set, newest first, with Show (its results, from its manifest), its scale, and
// Delete to free the space it takes.
function buildsCard(s, { onShow, onScale, onDeleted }) {
  const list = el("div", { className: "build-list", role: "list" });
  const card = el("section", { className: "panel card builds-card", "aria-label": "Your builds", hidden: true },
    cardTitle("layers", "Your builds", "Open one again without building"), list);
  const draw = builds => {
    card.hidden = !builds.length;
    list.replaceChildren(...builds.slice(0, 8).map(b => {
      const show = el("button", { className: "btn small", type: "button", textContent: "Show" });
      show.setAttribute("aria-label", `Show the ${b.scale_label} ${NAMES[b.clearance] || b.clearance} build`);
      show.onclick = () => onShow(b);
      const scaleBtn = el("button", { className: "chip build-chip " + (CLASS[b.clearance] || ""), type: "button", title: `Go to ${b.scale_label}` },
        el("b", { className: "num", textContent: b.scale_label }), " ", el("i", { textContent: LETTER[b.clearance] || "?", "aria-hidden": "true" }));
      scaleBtn.setAttribute("aria-label", `${b.scale_label} ${LETTER[b.clearance] || "?"}: go to ${b.scale_label}`);
      scaleBtn.onclick = () => onScale(b.scale);
      const what = `${b.scale_label} ${NAMES[b.clearance] || b.clearance}${b.draft ? " draft" : ""}`;
      const zip = el("a", { className: "btn small ghost", href: `/api/sets/${encodeURIComponent(s.id)}/builds/${encodeURIComponent(b.folder)}/zip`,
        download: `${s.id}-${b.folder}.zip`, title: "Download this build as one .zip: to move it, or send it to someone with a printer", style: "padding:.25rem .375rem" }, ico("download"));
      zip.setAttribute("aria-label", `Download the ${what} build as a .zip`);
      const del = el("button", { className: "btn small ghost danger", type: "button", title: "Delete this build to free its space", style: "padding:.25rem .375rem" }, ico("trash"));
      del.setAttribute("aria-label", `Delete the ${what} build`);
      del.onclick = async () => {
        if (building) { toast("Wait for the build to finish first.", "warn"); return; }
        const size = b.bytes ? ` It frees ${diskSize(b.bytes)}.` : "";
        if (!window.confirm(`Delete the ${what} build of ${s.name}?${size} What you ticked on the tracker is kept, and comes back if you build it again.`)) return;
        del.disabled = show.disabled = true;
        try {
          const r = await api(`/api/sets/${encodeURIComponent(s.id)}/builds/${encodeURIComponent(b.folder)}`, "DELETE");
          await loadBuilds(s.id, true);
          if (onDeleted) onDeleted(b); else card.refresh();
          notice(`Deleted the ${what} build` + (r.bytes ? `, freed ${diskSize(r.bytes)}.` : "."));
        } catch (e) { del.disabled = show.disabled = false; toast(e.message); }
      };
      return el("div", { className: "build-row", role: "listitem" },
        scaleBtn,
        el("div", { className: "build-what" },
          el("b", {}, `${NAMES[b.clearance] || b.clearance}, ${b.clearance_mm} mm`, b.draft ? el("span", { className: "tag", textContent: "draft" }) : null,
            b.failed ? el("span", { className: "tag warn", textContent: `${b.failed} failed` }) : null),
          el("span", { className: "muted num", textContent: [b.plates ? `${b.plates} plate${b.plates === 1 ? "" : "s"}` : `${b.pieces} pieces`, grams(b.filament_g), hoursText(b.hours), ago(b.built_at), b.bytes ? diskSize(b.bytes) : null].filter(Boolean).join(" · ") })),
        el("span", { style: "display:grid;gap:.25rem;justify-items:center" }, show,
          el("span", { className: "row", style: "gap:.125rem;flex-wrap:nowrap" }, zip, del)));
    }));
  };
  loadBuilds(s.id).then(draw);
  card.refresh = () => loadBuilds(s.id, true).then(draw);
  return card;
}

// A build that ends while the window is in the background says so: a notification (when allowed) and a tick in the
// tab's title until you look. ``askToNotify`` asks once, on a press of Build (browsers ask only after a click).
let titleWas = null;
function askToNotify() {
  try { if ("Notification" in window && Notification.permission === "default") Notification.requestPermission(); }
  catch (e) { /* an old browser: the tick in the title is enough */ }
}
function buildDone(text) {
  if (!document.hidden) return;
  try { if ("Notification" in window && Notification.permission === "granted") new Notification("CXscale", { body: text }); }
  catch (e) { /* no notifications here */ }
  if (titleWas === null) {
    titleWas = document.title;
    document.title = "✓ " + titleWas;
    document.addEventListener("visibilitychange", function back() {
      if (document.hidden) return;
      document.title = titleWas; titleWas = null;
      document.removeEventListener("visibilitychange", back);
    });
  }
}

// "Build queue": the builds asked for and not finished, the one building first. Shown while builds wait their turn
// (or one runs that this page isn't following); each waiting one can be taken off. ``onFinished`` when one ends.
let queueTimer = null;
function queueCard(s, onFinished) {
  const list = el("div", { className: "build-list", role: "list" });
  const card = el("section", { className: "panel card builds-card", "aria-label": "Build queue", hidden: true },
    cardTitle("clock", "Build queue", "One build at a time, in the order you asked"), list);
  let seen = [];
  let named = {};
  const draw = q => {
    const ids = q.map(e => e.job);
    const ended = seen.filter(j => !ids.includes(j));
    if (ended.length) {
      onFinished();
      buildDone(ended.map(j => named[j]).filter(Boolean).join(", ") + " finished.");
    }
    named = Object.fromEntries(q.map(e => [e.job, `${e.name} at ${e.scale_label}`]));
    notePaused(q);
    seen = ids;
    card.hidden = !(q.length > 1 || (q.length === 1 && !building));
    list.replaceChildren(...q.map((e, i) => {
      const chip = el("span", { className: "chip build-chip " + (CLASS[e.clearance] || "") },
        el("b", { className: "num", textContent: e.scale_label }), el("i", { textContent: LETTER[e.clearance] || "?", "aria-hidden": "true" }));
      const pct = e.total ? Math.floor(100 * e.done / e.total) : 0;
      const ahead = q.slice(0, i).filter(o => o.state !== "paused").length;
      const state = e.state === "paused" ? (e.message || "Paused")
        : e.state === "building" ? (e.pausing ? "Pausing: finishing what is under way" : `Building · ${pct}%` + (e.left_s != null ? ` · about ${clock(e.left_s)} left` : ""))
        : ahead === 1 ? "Next" : `Waiting · ${ahead} ahead`;
      const what = `${e.name} at ${e.scale_label}`;
      const button = (icon, label, title, path, method, extra = "") => {
        const b = el("button", { className: "btn small ghost " + extra, type: "button", title, style: "padding:.25rem .375rem" }, ico(icon));
        b.setAttribute("aria-label", `${label} ${what}`);
        b.onclick = async () => {
          b.disabled = true;
          if (method === "DELETE") delete named[e.job];       // taken off, not finished
          try { await api(path, method); refresh(); }
          catch (err) { b.disabled = false; toast(err.message); }
        };
        return b;
      };
      const at = `/api/queue/${encodeURIComponent(e.job)}`;
      const acts = [];
      if (e.state === "paused") acts.push(button("play", "Carry on with", "Carry on from where it stopped", at + "/resume", "POST"));
      if (e.state !== "paused" && !e.pausing) acts.push(button("pause", "Pause", e.state === "building" ? "Stop once the parts under way are done; carry on later from there" : "Hold it back until you carry on", at + "/pause", "POST"));
      if (e.state !== "building") acts.push(button("close", "Take off the queue:", "Take it off the queue", at, "DELETE", "danger"));
      return el("div", { className: "build-row", role: "listitem" }, chip,
        el("div", { className: "build-what" },
          el("b", {}, e.name, e.draft ? el("span", { className: "tag", textContent: "draft" }) : null),
          el("span", { className: "muted num", textContent: `${NAMES[e.clearance] || e.clearance} · ${state}` })),
        el("span", { className: "row", style: "gap:.25rem" }, ...acts));
    }));
  };
  async function refresh() {
    clearTimeout(queueTimer);
    if (!card.isConnected) return;                          // the page moved on: its own card carries on
    try { draw(await api("/api/queue")); } catch (e) { /* the server is busy or gone: try again shortly */ }
    queueTimer = setTimeout(refresh, seen.length ? 2000 : 6000);
  }
  card.refresh = refresh;
  setTimeout(refresh, 0);
  return card;
}

// Show one past build's results in ``out``, as the build itself showed them.
async function showPastBuild(s, b, out) {
  out.replaceChildren(progressBox(0, 1, "Opening the build…"));
  try { showResult(out, await api(`/api/sets/${encodeURIComponent(s.id)}/builds/${encodeURIComponent(b.folder)}`)); }
  catch (e) { out.replaceChildren(alertBox("bad", "Couldn't open that build", e.message)); }
  out.scrollIntoView({ behavior: glide(), block: "start" });
}

// The set's parts list, fetched when first opened: search, a filter by colour, and a .csv that imports again.
function partsPanel(s) {
  const body = el("div", { className: "parts-body" }, el("p", { className: "muted", textContent: "Loading…" }));
  const panel = el("details", { className: "panel parts-panel" },
    el("summary", {}, el("span", { className: "parts-title" }, ico("library"), "Parts list"),
      el("span", { className: "muted num", textContent: `${s.parts} part${s.parts === 1 ? "" : "s"}, ${s.pieces} piece${s.pieces === 1 ? "" : "s"}` })),
    body);
  let loaded = false;
  panel.ontoggle = async () => {
    if (!panel.open || loaded) return;
    loaded = true;
    let r;
    try { r = await api(`/api/sets/${encodeURIComponent(s.id)}/parts`); }
    catch (e) { loaded = false; body.replaceChildren(alertBox("bad", "Couldn't read the parts list", e.message)); return; }
    drawParts(s, r, body);
  };
  return panel;
}

function drawParts(s, r, body) {
  const byColour = {};
  r.parts.forEach(p => { byColour[p.color] = (byColour[p.color] || 0) + p.qty; });
  const colours = Object.keys(byColour).sort((a, b) => byColour[b] - byColour[a] || a.localeCompare(b));
  let only = null, sortKey = "qty", missingOnly = false;
  const missing = r.parts.filter(p => p.in_ldraw === false).length;
  const search = el("input", { type: "search", id: "parts-search", placeholder: "Part number or name", autocomplete: "off" });
  search.setAttribute("aria-label", "Search the parts");
  const chips = el("div", { className: "colour-chips", role: "group" });
  chips.setAttribute("aria-label", "Show one colour");
  const count = el("p", { className: "muted parts-count", "aria-live": "polite" });
  const tbody = el("tbody");
  const nice = c => c.replace(/-/g, " ");
  const csv = el("button", { className: "btn small", type: "button" }, ico("download"), "Download .csv");
  csv.title = "Part, Color, Quantity: the same file imports again as a set";
  csv.onclick = () => {
    const rows = [["Part", "Color", "Quantity"], ...r.parts.map(p => [p.id, p.color, p.qty])];
    const text = rows.map(row => row.map(v => /[",\n]/.test(String(v)) ? `"${String(v).replace(/"/g, '""')}"` : v).join(",")).join("\n") + "\n";
    const a = el("a", { href: URL.createObjectURL(new Blob([text], { type: "text/csv" })), download: `${s.id}-parts.csv` });
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  };
  const recolorBtn = el("button", { className: "btn small", type: "button", title: "Print one of the set's colours in another" }, "Recolour…");
  recolorBtn.onclick = () => recolorDialog(s, r.parts, only);
  const sortSel = el("select", { id: "parts-sort" },
    el("option", { value: "qty", textContent: "Most pieces first" }),
    el("option", { value: "color", textContent: "By colour" }),
    el("option", { value: "id", textContent: "By part number" }));
  sortSel.setAttribute("aria-label", "Sort the parts");
  sortSel.onchange = () => { sortKey = sortSel.value; draw(); };
  const missingBtn = missing ? el("button", { type: "button", className: "colour-chip", title: "Only the parts your LDraw library doesn't have" },
    "Missing", el("b", { className: "num", textContent: String(missing) })) : null;
  if (missingBtn) {
    missingBtn.setAttribute("aria-label", `Only the ${missing} part${missing === 1 ? "" : "s"} not in your LDraw library`);
    missingBtn.onclick = () => { missingOnly = !missingOnly; draw(); };
  }

  function draw() {
    chips.replaceChildren(...colours.map(c => {
      const b = el("button", { type: "button", className: "colour-chip" },
        el("span", { className: "swatch", style: "background:" + (COLORS[c] || COLORS.unknown) }), nice(c), el("b", { className: "num", textContent: String(byColour[c]) }));
      b.setAttribute("aria-pressed", String(only === c));
      b.onclick = () => { only = only === c ? null : c; draw(); };
      return b;
    }));
    if (missingBtn) missingBtn.setAttribute("aria-pressed", String(missingOnly));
    const q = search.value.trim().toLowerCase();
    const shown = r.parts.filter(p => (!only || p.color === only) && (!missingOnly || p.in_ldraw === false) && (!q || `${p.id} ${p.name} ${nice(p.color)}`.toLowerCase().includes(q)));
    const cmp = { qty: (a, b) => b.qty - a.qty || a.id.localeCompare(b.id, undefined, { numeric: true }),
      color: (a, b) => a.color.localeCompare(b.color) || b.qty - a.qty,
      id: (a, b) => a.id.localeCompare(b.id, undefined, { numeric: true }) || a.color.localeCompare(b.color) }[sortKey];
    shown.sort(cmp);
    const pieces = shown.reduce((n, p) => n + p.qty, 0);
    count.textContent = shown.length === r.parts.length ? `${r.parts.length} parts, ${pieces} pieces`
      : `${shown.length} of ${r.parts.length} parts, ${pieces} pieces`;
    tbody.replaceChildren(...shown.map(p => el("tr", { className: p.in_ldraw === false ? "failed" : "" },
      el("td", { className: "num" }, p.id),
      el("td", {}, p.name || el("span", { className: "muted", textContent: r.ldraw ? "" : "no name" }),
        p.in_ldraw === false ? el("div", { className: "why bad" }, "Not in your LDraw library: it will be skipped. ",
          el("button", { className: "btn small", type: "button", textContent: "Swap…", onclick: () => swapDialog(s, p) })) : null),
      el("td", {}, el("span", { className: "swatch", style: "background:" + (COLORS[p.color] || COLORS.unknown) }), nice(p.color)),
      el("td", { className: "r num", textContent: "×" + p.qty }))));
    if (!shown.length) tbody.replaceChildren(el("tr", {}, el("td", { colSpan: 4, className: "muted", textContent: "No part matches." })));
  }
  search.oninput = draw;
  body.replaceChildren(...[      // (replaceChildren writes a null as the word "null")
    el("div", { className: "parts-tools" }, el("div", { className: "search-field" }, ico("search"), search), sortSel, missingBtn, recolorBtn, csv),
    chips,
    r.ldraw ? null : el("p", { className: "note", textContent: "Names come from the LDraw library, once it is set up." }),
    count,
    el("div", { className: "tablewrap" }, el("table", {},
      el("thead", {}, el("tr", {}, ...["Part", "Name", "Colour", "Qty"].map((h, i) => el("th", { className: i === 3 ? "r" : "", textContent: h })))),
      tbody))].filter(Boolean));
  draw();
}

// Rename (and notes) in a small dialog; delete, or put a built-in set back as it shipped.
function editSetDialog(s) {
  const dlg = el("dialog", { className: "edit-dialog" });
  dlg.setAttribute("aria-labelledby", "edit-title");
  const name = el("input", { type: "text", id: "edit-name", value: s.name, maxLength: 80, required: true, autocomplete: "off" });
  const notes = el("textarea", { id: "edit-notes", maxLength: 500, rows: 3, placeholder: "Where it's for, which filament, anything to remember" });
  notes.value = s.notes || "";
  const msg = el("p", { className: "why bad", "aria-live": "polite" });
  const save = el("button", { className: "btn primary", type: "submit", textContent: "Save" });
  const cancel = el("button", { className: "btn", type: "button", textContent: "Cancel" });
  cancel.onclick = () => dlg.close();
  const origin = s.origin || "own";
  const gone = origin === "builtin" ? null : el("button", { className: "btn ghost danger", type: "button" }, ico("trash"), origin === "changed" ? "Put back as shipped" : "Delete set");
  if (gone) gone.onclick = async () => {
    const ask = origin === "changed" ? `Put ${s.id} back as CXscale ships it? Your name, notes and clearances for it are forgotten.`
      : `Delete ${s.name}? Its parts list goes; its build folders stay on disk.`;
    if (!window.confirm(ask)) return;
    try {
      await api(`/api/sets/${encodeURIComponent(s.id)}`, "DELETE");
      dlg.close();
      if (origin !== "changed") current = null;
      await load();
      undoToast(origin === "changed" ? `${s.id} is back as shipped.` : `${s.name} deleted.`, async () => {
        await api(`/api/sets/${encodeURIComponent(s.id)}/undelete`, "POST");
        current = s.id;
        remember("set", s.id);
        await load();
        notice(origin === "changed" ? `Your changes to ${s.id} are back.` : `${s.name} is back.`);
      });
    } catch (e) { msg.textContent = e.message; }
  };
  const copy = el("button", { className: "btn ghost", type: "button", title: "A copy under another number, to change without touching this one" }, "Make a copy…");
  copy.onclick = () => { dlg.close(); copyDialog(s); };
  const form = el("form", { method: "dialog", className: "edit-form" },
    el("h2", { id: "edit-title", textContent: "Edit set" }),
    el("p", { className: "muted", textContent: `Set ${s.id}. The number stays; it names the build folders.` }),
    el("div", { className: "field" }, el("label", { htmlFor: "edit-name", textContent: "Name" }), name),
    el("div", { className: "field" }, el("label", { htmlFor: "edit-notes", textContent: "Notes" }), notes),
    msg,
    el("div", { className: "edit-actions" }, el("span", { className: "row" }, gone, copy), el("span", { className: "row" }, cancel, save)));
  form.onsubmit = async ev => {
    ev.preventDefault();
    save.disabled = true;
    try {
      const upd = await api(`/api/sets/${encodeURIComponent(s.id)}`, "PATCH", { name: name.value, notes: notes.value });
      Object.assign(s, upd);
      dlg.close();
      render();
    } catch (e) { msg.textContent = e.message; }
    save.disabled = false;
  };
  dlg.append(form);
  dlg.addEventListener("close", () => dlg.remove());
  document.body.append(dlg);
  dlg.showModal();
  name.select();
}

// A small dialog like Edit set's: a title, a line under it, some fields, and one action. ``act`` gets the dialog's
// message line; it returns true when done (the dialog closes), and throws to say what went wrong there.
function smallDialog(title, sub, fields, label, act) {
  const dlg = el("dialog", { className: "edit-dialog" });
  const id = "dlg-" + Math.random().toString(36).slice(2, 8);
  dlg.setAttribute("aria-labelledby", id);
  const msg = el("p", { className: "why bad", "aria-live": "polite" });
  const go = el("button", { className: "btn primary", type: "submit", textContent: label });
  const cancel = el("button", { className: "btn", type: "button", textContent: "Cancel" });
  cancel.onclick = () => dlg.close();
  const form = el("form", { method: "dialog", className: "edit-form" },
    el("h2", { id, textContent: title }), el("p", { className: "muted", textContent: sub }),
    ...fields, msg, el("div", { className: "edit-actions" }, el("span"), el("span", { className: "row" }, cancel, go)));
  form.onsubmit = async ev => {
    ev.preventDefault();
    go.disabled = true;
    try { if (await act(msg)) dlg.close(); }
    catch (e) { msg.textContent = e.message; }
    go.disabled = false;
  };
  dlg.append(form);
  dlg.addEventListener("close", () => dlg.remove());
  document.body.append(dlg);
  dlg.showModal();
  const first = form.querySelector("input, select");
  if (first) first.focus();
  return dlg;
}

const niceColour = c => c.replace(/-/g, " ");
const dlgField = (label, input) => el("div", { className: "field" }, el("label", { htmlFor: input.id, textContent: label }), input);

// Recolour: one of the set's colours (of every part, or one) printed in another.
function recolorDialog(s, parts, from) {
  const byColour = {};
  parts.forEach(p => { byColour[p.color] = (byColour[p.color] || 0) + p.qty; });
  const fromSel = el("select", { id: "rc-from" }, ...Object.keys(byColour).sort((a, b) => byColour[b] - byColour[a])
    .map(c => el("option", { value: c, textContent: `${niceColour(c)} (${byColour[c]} piece${byColour[c] === 1 ? "" : "s"})` })));
  if (from) fromSel.value = from;
  const toSel = el("select", { id: "rc-to" }, ...Object.keys(COLORS).filter(c => c !== "unknown").sort()
    .map(c => el("option", { value: c, textContent: niceColour(c) })));
  toSel.value = fromSel.value === "light-bluish-grey" ? "dark-bluish-grey" : "light-bluish-grey";
  const partSel = el("select", { id: "rc-part" });
  const fillParts = () => partSel.replaceChildren(el("option", { value: "", textContent: "Every part" }),
    ...parts.filter(p => p.color === fromSel.value).map(p => el("option", { value: p.id, textContent: `${p.id} ${p.name || ""} (${p.qty})` })));
  fromSel.onchange = fillParts;
  fillParts();
  smallDialog("Recolour", `Print one of ${s.name}'s colours in another. Plates are one colour each, so this changes which plate a piece is on.`,
    [dlgField("Colour now", fromSel), dlgField("Print it in", toSel), dlgField("Parts", partSel)], "Recolour", async () => {
      const r = await api(`/api/sets/${encodeURIComponent(s.id)}/recolor`, "POST",
        { from_color: fromSel.value, to_color: toSel.value, part: partSel.value || null });
      await load();
      if (r.changed) undoToast(`${r.changed} piece${r.changed === 1 ? "" : "s"} of ${niceColour(fromSel.value)} now ${niceColour(toSel.value)}.`, () => undoEdit(s));
      else notice(`${niceColour(fromSel.value)} is ${niceColour(toSel.value)} already: nothing changed.`);
      return true;
    });
}

// Undo, after a recolour or swap: the set as it was before it
async function undoEdit(s) {
  await api(`/api/sets/${encodeURIComponent(s.id)}/undo`, "POST");
  await load();
  notice("Taken back: the set is as it was.");
}

// Swap: a part (one LDraw doesn't have, say) replaced by another part number.
function swapDialog(s, part) {
  const input = el("input", { type: "text", id: "sw-new", autocomplete: "off", placeholder: "3001", required: true });
  smallDialog(`Swap ${part.id}`, `${part.name ? part.name + ": " : ""}use another part instead, in every colour of it in ${s.name}. Find its number on ldraw.org or BrickLink.`,
    [dlgField("Part number to use", input)], "Swap", async () => {
      const r = await api(`/api/sets/${encodeURIComponent(s.id)}/swap`, "POST", { old: part.id, new: input.value.trim() });
      await load();
      undoToast(`${r.changed} piece${r.changed === 1 ? "" : "s"} of ${part.id} now ${input.value.trim().toLowerCase()}.`, () => undoEdit(s));
      return true;
    });
}

// Copy: the set under another number, to change (recolour, say) without touching the first.
function copyDialog(s) {
  const id = el("input", { type: "text", id: "cp-id", autocomplete: "off", value: `${s.id}-b`, required: true });
  const name = el("input", { type: "text", id: "cp-name", autocomplete: "off", maxLength: 80, value: `${s.name} (copy)` });
  smallDialog("Make a copy", `A copy of ${s.name}: its parts, steps, notes and clearances. Its builds stay with the first.`,
    [dlgField("Set number", id), dlgField("Name", name)], "Make the copy", async () => {
      const c = await api(`/api/sets/${encodeURIComponent(s.id)}/copy`, "POST", { id: id.value.trim(), name: name.value });
      current = c.id; remember("set", c.id);
      await load();
      notice(`Added ${c.id}: ${c.name}.`);
      return true;
    });
}
