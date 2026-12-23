// What a build, a fit test or a display made: the summary, the plates and every part's row.
"use strict";

// A message at the foot of the window for six seconds: something that went wrong (the default), something to wait
// for ("warn"), or something done ("ready", via notice).
// A click on it (not on its buttons) puts it away; it stays while the pointer is over it.
function showToast(node, ms) {
  const box = document.getElementById("toast");
  const away = () => { clearTimeout(toastTimer); box.replaceChildren(); };
  box.replaceChildren(node);
  toastClear();
  clearTimeout(toastTimer);
  toastTimer = setTimeout(away, ms);
  box.onclick = e => { if (!e.target.closest("button, a")) away(); };
  box.onmouseenter = () => clearTimeout(toastTimer);
  box.onmouseleave = () => { clearTimeout(toastTimer); if (box.firstChild) toastTimer = setTimeout(away, 2500); };
}
// A notice and an offer at the foot of the window (the tour's, What's new): the notice goes above the offer, not over it
function toastClear() {
  const box = document.getElementById("toast"), offer = document.querySelector(".tour-offer");
  // only an offer that shows (Get started and Learn hide it: they have their own tour button). The page gets as much
  // room at its foot, so its last button can still be scrolled clear of the offer.
  const above = offer && offer.getClientRects().length ? parseFloat(getComputedStyle(offer).bottom) + offer.offsetHeight + 12 : 0;
  box.style.bottom = above ? `${above}px` : "";
  document.body.style.paddingBottom = above ? `${above}px` : "";
}
new MutationObserver(toastClear).observe(document.body, { childList: true });
addEventListener("resize", toastClear);
function toast(msg, kind = "bad") {
  const title = { bad: "That didn't work", warn: "Not yet", ready: "Done" }[kind] || "That didn't work";
  showToast(alertBox(kind, title, msg), 6000);
}
function notice(msg) { toast(msg, "ready"); }

// Something done that can be taken back: the message with an Undo button, for twelve seconds.
function undoToast(msg, undo) {
  const btn = el("button", { className: "btn small", type: "button", textContent: "Undo" });
  btn.onclick = async () => {
    btn.disabled = true;
    try { await undo(); } catch (e) { toast(e.message); }
  };
  const alert = alertBox("ready", "Done", msg);
  alert.append(el("div", { className: "row", style: "margin-top:.5rem" }, btn));
  showToast(alert, 12000);
}

const FIG_PLATES = /\/minifigures(_\d+)?\.3mf$/;     // the minifigures' plates: in several files past 36 plates

function minifigureRow(r) {
  const plateFiles = r.minifigure_files.filter(f => FIG_PLATES.test(f));
  const n = r.minifigure_files.length - plateFiles.length;
  const both = plateFiles.length > 0;
  const row = folderRow(`Mini figures: ${n} part file${n === 1 ? "" : "s"}` + (both ? " and minifigures.3mf with every piece on plates" : ""),
    { set: r.set_id, scale: r.scale, clearance: r.clearance, minifigures: true });
  row.querySelector("button").textContent = "Open the minifigures folder";
  const bambu = !!(S && S.setup && S.setup.bambu_studio);
  if (both && bambu) row.append(...plateFiles.map(f => bambuButton(r, f, `Open ${f.split("/").pop()} in Bambu Studio`)));
  return row;
}

function instructionsRow(r) {
  const status = el("span", { className: "muted", style: "font-size:.8125rem", role: "status" });
  const btn = el("button", { className: "btn small", type: "button", textContent: "Open the building instructions" });
  btn.onclick = async () => {
    status.textContent = "";
    try { await api("/api/open", "POST", { set: r.set_id, scale: r.scale, clearance: r.clearance, instructions: true }); }
    catch (e) { status.textContent = e.message; }
  };
  return el("div", { className: "folder" }, btn, el("span", { className: "muted", textContent: "one picture per step of the model" }), status);
}

function folderRow(text, target) {
  const status = el("span", { className: "muted", style: "font-size:.8125rem", role: "status" });
  const btn = el("button", { className: "btn small", type: "button", textContent: "Open folder" });
  btn.onclick = async () => {
    status.textContent = "Opening…";
    try { await api("/api/open", "POST", target); setTimeout(() => { status.textContent = ""; }, 1500); }
    catch (e) { status.textContent = e.message; }
  };
  return el("div", { className: "folder" }, btn, el("span", { className: "path", textContent: text }), status);
}

function progressBox(done, total, msg, title) {
  const pct = total ? Math.round(100 * done / total) : 0;
  const bar = el("div", { className: "bar", role: "progressbar" }, el("div", { style: `width:${pct}%` }));
  bar.setAttribute("aria-valuemin", "0"); bar.setAttribute("aria-valuemax", String(total || 1)); bar.setAttribute("aria-valuenow", String(done));
  return el("div", { className: "panel progress" },
    el("div", { className: "row-between" },
      el("b", { textContent: title || "Building…" }), el("span", { className: "muted num", textContent: title ? "" : total ? `${done} of ${total}` : "" })),
    bar, el("div", { className: "muted", textContent: msg }));
}

function progressText(msg) {
  if (msg === "cache checked" || msg === "starting") return "Checking what's already built…";
  return msg.includes(" ") ? msg : "Building part " + msg;
}

// Follow a job until it ends, then show what it made; returns how it ended ("done", "failed", "paused" or "lost"). With a ``title`` (a set's build) the
// live view is the ring and its stages (progress.js), with a Pause button; otherwise a plain bar. A paused build shows a Carry on button, which
// calls ``onResume`` (or follows the build here again).
async function poll(job, out, show, title, onResume) {
  let startedAt = Date.now();
  let live = null;
  for (;;) {
    let j;
    try { j = await api("/api/jobs/" + job); }
    catch (e) { titlePct(null); out.replaceChildren(alertBox("bad", "Lost track of the build", e.message)); return "lost"; }
    if (j.state !== "running") titlePct(null);
    if (j.waiting) { startedAt = Date.now(); live = null; }     // on the queue: its clock starts when it does
    if (j.state === "running") {
      if (title) {
        if (!live || !live.isConnected) { live = buildProgress(j, startedAt, title, job); out.replaceChildren(live); }
        else live.update(j);
        titlePct(live.pct);
      } else out.replaceChildren(progressBox(j.done, j.total, progressText(j.message)));
      await new Promise(r => setTimeout(r, 700));
    } else if (j.state === "failed") {
      out.replaceChildren(alertBox("bad", "The build stopped", j.error)); return "failed";
    } else if (j.state === "paused") {
      out.replaceChildren(pausedBox(job, j, () => onResume ? onResume() : poll(job, out, show, title))); return "paused";
    } else { (show || showResult)(out, j.result); return "done"; }
  }
}

// A paused build: what it got to, and a button to carry on from there (the parts it finished are not made again).
function pausedBox(job, j, follow) {
  const go = el("button", { className: "btn", type: "button" }, ico("play"), "Carry on");
  go.onclick = async () => {
    go.disabled = true;
    try { await api(`/api/queue/${encodeURIComponent(job)}/resume`, "POST"); follow(); }
    catch (e) { go.disabled = false; toast(e.message); }
  };
  return el("div", { className: "panel" }, alertBox("warn", "Paused", j.message), el("div", { className: "row" }, go));
}

function showDisplay(out, r) {
  const rows = r.bricks.map(b => el("tr", {},
    el("td", { className: "num", textContent: b.label }),
    el("td", { className: "num", textContent: b.dims_mm ? b.dims_mm.map(mm).join(" × ") + " mm" : b.status }),
    el("td", { textContent: b.status !== "ok" ? (b.error || b.status) : b.on_plates ? "on the plates" : b.fits_bed ? "own file (fills the bed)" : "own file (too big for the bed)" }),
    el("td", { className: "num", textContent: b.studs_engraved ? `emblem on ${b.studs_engraved}` : "" })));
  out.replaceChildren(
    el("div", { className: "panel summary" },
      el("h3", { textContent: `Scale display saved (${NAMES[r.clearance]}, ${r.color.replace(/-/g, " ")})` }),
      el("p", { textContent: `scale_display.3mf has ${r.totals.on_plates} bricks laid out on plates, about ${r.totals.filament_g} g and ${r.totals.hours} h. Every brick also has its own file, studs up${r.bricks.some(b => b.labeled) ? ", with its scale cut into its side" : ""}.` }),
      el("table", {}, el("thead", {}, el("tr", {}, ...["Scale", "Size", "Where", ""].map(t => el("th", { textContent: t })))), el("tbody", {}, ...rows)),
      folderRow(r.out_dir, { display: r.color, clearance: r.clearance })),
    ...(r.warnings.length ? [alertBox("warn", "Worth knowing", "", r.warnings)] : []));
}

function fitText(p) {
  const bits = [];
  const add = (n, one, many) => { if (n) bits.push(n + " " + (n === 1 ? one : many)); };
  add(p.holes_cleared, "hole", "holes"); add(p.studs_eased, "stud", "studs"); add(p.tubes_eased, "tube", "tubes");
  add(p.tubeholes_eased, "tube hole", "tube holes");
  add(p.teeth_eased, "tooth", "teeth"); add(p.sockets_eased, "socket", "sockets"); add(p.clips_eased, "clip", "clips");
  add(p.walls_eased, "place on the inside walls", "places on the inside walls"); add(p.bars_eased, "bar", "bars"); add(p.wheelpins_eased, "wheel pin", "wheel pins");
  add(p.barholes_eased, "bar hole", "bar holes"); add(p.grips_eased, "hand grip", "hand grips");
  return bits.join(", ") || "none to ease";
}

function partTags(p) {
  const tags = [];
  if (p.material === "TPU") tags.push(["", "TPU", "Cloth: printed flat in TPU, on plates of its own. Load TPU for its filament slot."]);
  if (p.status === "ok" && p.watertight === false) tags.push(["warn", "no clearance", "The solid came out with holes in its surface, so it got no clearance: its holes, studs and joints are the original size. Check it in your slicer."]);
  if (p.across_deg != null) tags.push(["", `across at ${p.across_deg}°`, "Too long to lie straight: it lies across the plate"]);
  if (p.supports) tags.push(["warn", "supports", "Bambu Studio adds tree supports under this part only"]);
  if (p.brim) tags.push(["", "brim", "Bambu Studio adds a brim around this part only, so it stays put"]);
  return tags.map(([cls, text, title]) => el("span", { className: "tag ptag " + cls, textContent: text, title }));
}

function bambuButton(r, file, text) {
  const status = el("span", { className: "muted", style: "font-size:.8125rem", role: "status" });
  const btn = el("button", { className: "btn small", type: "button", textContent: text || "Open in Bambu Studio" });
  btn.onclick = async () => {
    status.textContent = "";
    btn.disabled = true;
    try { await api("/api/open-in-bambu", "POST", { set: r.set_id, scale: r.scale, clearance: r.clearance, file }); status.textContent = "Opening…"; }
    catch (e) { status.textContent = e.message; }
    finally { setTimeout(() => { btn.disabled = false; }, 1500); }
  };
  return el("span", { className: "folder" }, btn, status);
}

function platesPanel(r) {
  if (!r.plates || !r.plate_summary) return null;
  const bambu = !!(S && S.setup && S.setup.bambu_studio);
  const byStep = r.plates.some(pl => (pl.steps || []).length);
  const rows = r.plates.map(pl => {
    const cols = plateColors(pl);
    return el("details", { className: "plate", style: "--pc:" + (COLORS[pl.color] || COLORS.unknown) },
    el("summary", {},
      el("span", { className: "n" }, `Plate ${pl.number}`),
      cols.length > 1
        ? el("span", {}, ...cols.map(c => el("span", { className: "swatch", style: "background:" + (COLORS[c] || COLORS.unknown), title: c.replace(/-/g, " ") })), `${cols.length} colors`)
        : el("span", {}, el("span", { className: "swatch", style: "background:" + (COLORS[pl.color] || COLORS.unknown), title: pl.color }), pl.color.replace(/-/g, " ")),
      el("span", { className: "muted num", textContent: `${pl.pieces} piece${pl.pieces === 1 ? "" : "s"}` }),
      (pl.steps || []).length ? el("span", { className: "tag", textContent: stepsText(pl.step_labels && pl.step_labels.length ? pl.step_labels : pl.steps) }) : null,
      pl.minifigure ? el("span", { className: "tag", title: "Only mini figure parts are on this plate", textContent: "mini figures" }) : null,
      pl.by_object ? el("span", { className: "tag", title: "Printed one piece at a time, color by color: Bambu Studio's print sequence “by object”", textContent: "by object" }) : null,
      ...[...new Set(pl.parts.flatMap(p => partTags(p).map(t => t.textContent)))].map(t => el("span", { className: "tag", textContent: t }))),
    el("ul", {}, ...pl.parts.map(p => el("li", { className: "num" },
        p.color ? el("span", { className: "swatch", style: "background:" + (COLORS[p.color] || COLORS.unknown), title: p.color.replace(/-/g, " ") }) : null,
        `${p.copies} × ${p.id} ${p.name}${p.piece ? ` (${p.piece})` : ""}`, ...partTags(p))),
      el("li", { className: "plate-file" }, `In ${pl.file}, plate ${pl.file_plate}`, bambu ? bambuButton(r, pl.file) : null)));
  });
  const a = r.accounting || {};
  const whole = a.on_plates + a.too_big + a.not_printable === a.pieces;
  const files = [...new Set(r.plates.map(pl => pl.file))];
  const status = el("span", { className: "muted", style: "font-size:.8125rem", role: "status" });
  const folderBtn = el("button", { className: "btn small", type: "button", textContent: "Open plates folder" });
  folderBtn.onclick = async () => {
    status.textContent = "";
    try { await api("/api/open", "POST", { set: r.set_id, scale: r.scale, clearance: r.clearance, plates: true }); }
    catch (e) { status.textContent = e.message; }
  };
  const SHOWN = 24;
  const grid = el("div", { className: "plate-grid" }, ...rows.slice(0, SHOWN));
  const more = rows.length > SHOWN ? el("button", { className: "btn small", type: "button", textContent: `Show all ${rows.length} plates` }) : null;
  if (more) more.onclick = () => { grid.replaceChildren(...rows); more.remove(); };
  const byColor = {};
  for (const pl of r.plates) for (const c of plateColors(pl)) byColor[c] = (byColor[c] || 0) + 1;
  const shared = r.plates.filter(pl => pl.by_object).length;
  return el("section", { className: "panel plates" },
    cardTitle("plates", "Plates", `${r.plates.length} plate${r.plates.length === 1 ? "" : "s"}, ${byStep ? "in building order" : "one color to a plate"}`),
    el("p", { textContent: (whole ? "Every piece is accounted for: " : "") + r.plate_summary + ". "
      + (byStep ? `In building order: print them in turn and build each step as its plates come off. ${shared ? `${shared} plate${shared === 1 ? " shares" : "s share"} a few colors, printed one piece at a time (by object), ` : ""}` : "One color to a plate, ")
      + r.plate_gap_mm + " mm between parts." }),
    el("div", { className: "folder" }, folderBtn,
      ...(bambu ? everyPlateButtons(r, files) : []), status),
    el("div", { className: "measure" }, ...Object.entries(byColor).map(([c, n]) => el("span", {},
      el("span", { className: "swatch", style: "background:" + (COLORS[c] || COLORS.unknown) }), `${c.replace(/-/g, " ")}: `, el("b", { className: "num", textContent: n })))),
    grid, more ? el("div", {}, more) : null);
}

// Bambu Studio opens at most 36 plates (more crash it), so a build of more has its plates in several files: a
// button for each, with the plates it holds
const PER_FILE = 36;
function everyPlateButtons(r, files) {
  const all = r.plate_files && r.plate_files.length ? r.plate_files : [files.length > 1 ? "plates/all_colors.3mf" : files[0]];
  if (all.length > 1 && all.every(f => f.startsWith("plates/steps/"))) {      // a file for each step: pick one
    const stepOf = f => { const m = f.match(/(step|minifigure)-0*(\d+)(?:_(\d+))?\.3mf$/); return m ? `${m[1] === "step" ? "Step" : "Minifigure"} ${m[2]}${m[3] ? ` (part ${m[3]})` : ""}` : "Pieces in no step"; };
    const pick = el("select", { id: "step-file", "aria-label": "Step file" }, ...all.map(f => el("option", { value: f, textContent: stepOf(f) })));
    const holder = el("span", { className: "folder" }, pick, bambuButton(r, all[0], "Open this step in Bambu Studio"));
    pick.onchange = () => holder.replaceChildren(pick, bambuButton(r, pick.value, "Open this step in Bambu Studio"));
    return [holder];
  }
  if (all.length === 1) return [bambuButton(r, all[0], files.length > 1 ? "Open every plate in Bambu Studio" : "Open the plates in Bambu Studio")];
  return all.map((f, k) => {
    const first = k * PER_FILE + 1, last = Math.min((k + 1) * PER_FILE, r.plates.length);
    return bambuButton(r, f, `Open plates ${first} to ${last} in Bambu Studio`);
  });
}

function plateColors(pl) { return pl.colors && pl.colors.length ? pl.colors : [pl.color]; }
// what steps a plate is for, by their names (run.steps_text): "Minifigure 1, steps 1–3", "step 7"
function stepsText(steps) {
  if (!steps || !steps.length) return "";
  const names = steps.map(String), figs = names.filter(n => n.startsWith("Minifigure")), rest = names.filter(n => !n.startsWith("Minifigure"));
  const said = !rest.length ? "" : rest.length === 1 ? `step ${rest[0]}` : `steps ${rest[0]}–${rest[rest.length - 1]}`;
  return [...figs, ...(said ? [said] : [])].join(", ");
}

function secs(t) { return t < 60 ? `${Math.round(t)} s` : `${Math.floor(t / 60)} min ${Math.round(t % 60)} s`; }

// what grams of filament cost at the printer's spool price, as "$3.20", or "" when no price is given
function money(grams) {
  const pr = S.printer || {};
  if (!(pr.spool_price > 0) || !(pr.spool_g > 0)) return "";
  return (pr.currency || "$") + (grams * pr.spool_price / pr.spool_g).toFixed(2);
}

// "3D" under a built part: opens it in a dialog you can turn (viewer.js)
function viewButton(r, p) {
  const b = el("button", { className: "part-view-btn", type: "button" }, ico("cube"), "3D");
  b.setAttribute("aria-label", `See ${p.id} ${p.name} in 3D`);
  b.onclick = () => viewer().then(v => v.partDialog({ set: r.set_id, scale: r.scale, clearance: r.clearance, clearanceName: NAMES[r.clearance],
    file: p.file_3mf, id: p.id, name: p.name, color: COLORS[p.color] || COLORS.unknown, dims: p.dims_mm }))
    .catch(e => toast("The 3D view didn't load: " + e.message));
  return b;
}

// What a part's printed pattern costs on each plate it's on (rough, worked out before slicing), and a switch to
// print it plain: in its own color, the pattern left off, from the next build
const COSTLY_HOURS = 1;
function printCost(r, p) {
  if (!p.print_changes && !p.plain) return null;
  const hrs = h => h < 1 ? `${Math.max(1, Math.round(h * 60))} min` : `${h.toFixed(h < 10 ? 1 : 0)} h`;
  const say = el("span");
  const btn = el("button", { className: "btn small", type: "button" });
  let plain = !!p.plain;
  const draw = (changed) => {
    say.textContent = plain
      ? (p.print_changes ? "Its print is left off from the next build. " : "Printed plain: its print is left off. ")
      : `Its print: about ${p.print_changes.toLocaleString()} filament change${p.print_changes === 1 ? "" : "s"}, ${Math.round(p.print_purge_g)} g purged and ${hrs(p.print_hours)} of changing on each plate it's on. `;
    btn.textContent = plain ? "Print its pattern" : "Print it plain";
    btn.title = plain ? "Print it with its pattern again, from the next build" : "Print it in its own color, its pattern left off, from the next build";
    if (changed) say.textContent += "Build again to make its plates so.";
  };
  btn.onclick = async () => {
    btn.disabled = true;
    try { await api(`/api/sets/${encodeURIComponent(r.set_id)}/plain`, "PUT", { part: p.id, plain: !plain }); plain = !plain; draw(true); }
    catch (e) { toast(e.message); }
    finally { btn.disabled = false; }
  };
  draw(false);
  const costly = !plain && p.print_hours >= COSTLY_HOURS;
  return el("div", { className: "why " + (costly ? "warn" : "muted") }, say, btn);
}

// What to do about the parts that failed, in plain words, for the reasons CXscale can name
function failHints(failed) {
  const hints = [];
  if (failed.some(p => /Blender was not found|could not run Blender/.test(p.error || "")))
    hints.push("Blender isn't set up, so new parts can't be made: the Parts library page finds it, or downloads it for you. Then build again.");
  if (failed.some(p => p.status === "missing"))
    hints.push("A part that isn't in your LDraw library is left out: the Parts list has Swap… beside it, to print a part that is in its place.");
  if (failed.some(p => /LDraw library not found/.test(p.error || "")))
    hints.push("CXscale can't find the LDraw library: the Parts library page downloads it.");
  return hints;
}

// a set's assembly (a part LDraw draws as several, like a steering wheel on its stand) prints as its separate pieces,
// so a build has more parts than the set's page counts: say why, or the two numbers look like a mistake
function split(r) {
  const s = (S.sets || []).find(x => x.id === r.set_id);
  const more = s ? r.parts.length - s.parts : 0;
  return more > 0 ? el("p", { className: "muted", style: "font-size:.8125rem", textContent:
    `The set lists ${s.parts} parts: ${more} more here because ${more === 1 ? "an assembly in it prints" : "assemblies in it print"} as separate pieces (like a steering wheel and its stand).` }) : null;
}

function showResult(out, r) {
  lastPlates[r.set_id] = r.plates ? r.plates.length : 0;
  const gn = document.getElementById("gap-note");
  if (gn && r.plates && r.plates.length) gn.textContent = `Last build: ${r.plates.length} plate${r.plates.length === 1 ? "" : "s"}. Smaller gaps fit more on a plate; brims and supports need more room.`;
  const failed = r.parts.filter(p => p.status !== "ok");
  const rows = r.parts.map(p => {
    const ok = p.status === "ok";
    const state = !ok ? ["bad", p.status === "missing" ? "Missing" : "Failed"]
      : p.fits_bed === false ? ["warn", "Too big for bed"] : p.cached ? ["", "Reused"] : ["ok", "Built"];
    return el("tr", { className: ok ? "" : "failed" },
      el("td", {}, el("span", { className: "swatch", style: "background:" + (COLORS[p.color] || COLORS.unknown), title: p.color }), p.id,
        ok && p.file_3mf ? el("div", {}, viewButton(r, p)) : null),
      el("td", {}, p.name,
        p.material === "TPU" ? el("span", { className: "tag", style: "margin-left:.375rem", title: "Cloth: printed flat in TPU, on plates of its own. Load TPU for its filament slot.", textContent: "TPU" }) : null,
        ok && p.orientation ? el("div", { className: "why muted", textContent: "Prints " + p.orientation
          + (p.across_deg != null ? `, across the plate at ${p.across_deg}°` : "")
          + (p.supports && p.brim ? ", with supports and a brim" : p.supports ? ", with supports" : p.brim ? ", with a brim" : "") }) : null,
        p.ldraw_id ? el("div", { className: "why muted", textContent: "Built from LDraw " + p.ldraw_id }) : null,
        ok ? printCost(r, p) : null,
        !ok && p.error ? el("div", { className: "why bad", textContent: p.error }) : null),
      el("td", { className: "r num", textContent: "×" + p.qty }),
      el("td", { className: "r num size", textContent: p.dims_mm ? p.dims_mm.join(" × ") : "" }),
      el("td", { textContent: ok ? fitText(p) : "" }),
      el("td", {}, el("span", { className: "tag " + state[0], textContent: state[1] })));
  });
  const head = ["Part", "Name", "Qty", "Size (mm)", "Eased for fit", "Result"];
  const table = el("table", {}, el("thead", {}, el("tr", {}, ...head.map((h, i) => el("th", { className: i === 2 || i === 3 ? "r" : "", textContent: h })))), el("tbody", {}, ...rows));
  const tot = r.totals;
  const others = r.warnings.filter(w => !failed.some(p => w.startsWith(p.id + ":")));
  out.replaceChildren(...[      // (replaceChildren writes a null as the word "null": the missing panels are left out)
    el("section", { className: "panel summary" },
      el("h3", { textContent: `${r.set_name}, ${r.scale_label}, ${NAMES[r.clearance]} clearance (${r.clearance_mm} mm)${r.draft ? ", draft" : ""}` }),
      el("div", { className: "stats" },
        el("span", {}, el("b", { className: "num", textContent: `${tot.parts} / ${r.parts.length}` }), "parts built"),
        el("span", {}, el("b", { className: "num", textContent: tot.pieces }), "pieces"),
        el("span", {}, el("b", { className: "num", textContent: `${Math.round(tot.filament_g).toLocaleString()} g` }), "of filament, about"),
        el("span", {}, el("b", { className: "num", textContent: `${tot.hours} h` }), "of printing, about"),
        money(tot.filament_g) ? el("span", {}, el("b", { className: "num", textContent: money(tot.filament_g) }), "of filament cost, about") : null,
        r.plates && r.plates.length ? el("span", {}, el("b", { className: "num", textContent: r.plates.length }), "plates") : null),
      el("p", { className: "muted", style: "font-size:.8125rem", textContent: "Time and filament are rough: your slicer knows better." }),
      split(r),
      r.unchanged ? el("p", { className: "muted" }, "Already built, and nothing has changed since, so the files were kept as they are. ",
        el("button", { className: "btn", type: "button", textContent: "Build again anyway", onclick: () => window.forceBuild && window.forceBuild() }))
        : r.timings && r.timings.total != null ? el("p", { className: "muted", style: "font-size:.8125rem", textContent: `Built in ${secs(r.timings.total)}.` +
            ((r.built_again_for || []).length ? ` Built again because of ${r.built_again_for.join(", ")}.` : "") }) : null,
      folderRow("Files: " + r.out_dir, { set: r.set_id, scale: r.scale, clearance: r.clearance }),
      ...(r.instructions ? [instructionsRow(r)] : []),
      ...((r.minifigure_files || []).length ? [minifigureRow(r)] : [])),
    platesPanel(r),
    r.plates && r.plates.length ? (() => { const box = el("div"); trackPanel(box, { set: r.set_id, scale: r.scale, clearance: r.clearance }); return box; })() : null,
    failed.length ? alertBox("bad", failed.length === 1 ? "1 part could not be built" : `${failed.length} parts could not be built`, "The rest of the set was built. The reason is under each part below.", failHints(failed)) : null,
    others.length ? alertBox("warn", others.length === 1 ? "1 thing to check" : `${others.length} things to check`, "", others) : null,
    el("section", { className: "panel tablewrap" }, table)].filter(Boolean));
}
