// A set's page: the scale, the clearance, the plates' settings, the Build card and the test prints.
"use strict";

// While a build runs (on this set's page or another's), the test prints wait and Build adds to the queue: one build
// runs at a time, and more wait their turn. Called again whenever the page is drawn.
function showBusy() {
  const b = document.getElementById("build-btn");
  if (b) b.replaceChildren(ico("build"), building ? "Add to the queue" : "Build this set");
  for (const id of ["fit-btn", "coupon-btn", "display-btn"]) {
    const x = document.getElementById(id);
    if (x) x.disabled = building;
  }
}

function render() {
  startOnWelcome();
  renderTop();
  renderRail();
  const main = document.getElementById("main");
  setTimeout(offerTour, 800);         // someone new: the tour, offered once
  setTimeout(offerNews, 1600);        // someone updated: what came with it, once
  if (view === "learn") { learnView(main); return; }
  if (view === "add") { addView(main); return; }
  if (view === "model" && current) { modelPage(main); return; }
  if (view === "printer") {
    main.replaceChildren(el("div", { className: "wrap" },
      el("div", { className: "page-head" }, el("span", { className: "page-kicker", textContent: "Settings" }), el("h1", { textContent: "Printer" }),
        el("p", { textContent: "Each printer (and filament) keeps its own bed, AMS and the clearances its fit tests chose." })),
      el("div", { className: "cards2" }, printerPanel(), el("div", { className: "stack" }, testedPanel(), filamentPanel(), emblemPanel(), phonePanel(), backupPanel()))));
    return;
  }
  if (view === "library") {
    main.replaceChildren(el("div", { className: "wrap" },
      el("div", { className: "page-head" }, el("span", { className: "page-kicker", textContent: "Setup" }), el("h1", { textContent: "Parts library" }),
        el("p", { textContent: "CXscale makes every part from the LDraw library, with Blender. Get both here, then build ahead so sets come out in seconds." })),
      setupPanel(), prebuildPanel(), S.setup.solids_kept ? oldSolidsPanel() : null, storagePanel()));
    return;
  }
  if (view === "start" || (!current && !welcomeSkipped())) { welcomeView(main); return; }
  if (!current) {
    main.replaceChildren(el("div", { className: "panel" }, el("div", { className: "empty" },
      emptyArt(),
      el("h2", { textContent: "Add your first set" }),
      el("p", { textContent: "Type its number, or add it from a parts list (.csv) or a model (.ldr, .mpd, .io). CXscale then builds every part at the scale and clearance you pick." }),
      quickBox(),
      el("div", { className: "actions", style: "justify-content:center" }, exampleBtn(), el("a", { className: "btn", href: "#add" }, ico("plus"), "Add a set")))));
    return;
  }
  const s = curSet();
  const needsSetup = !S.setup.ldraw || !S.setup.blender;

  const brickLabel = el("span", { className: "view-label num" });
  const heroView = el("div", { className: "hero-view", "aria-label": "A 2×4 brick at the chosen scale, in 3D", role: "img" },
    el("span", { className: "view-hint" }, ico("rotate"), "Drag to turn"), brickLabel);
  const hero = el("section", { className: "hero" },
    el("div", { className: "hero-copy" },
      el("div", { className: "eyebrow", textContent: s.name === s.id ? "Set" : "Set " + s.id }),
      el("h1", { textContent: s.name }),
      s.notes ? el("p", { className: "sub", textContent: s.notes }) : null,
      el("div", { className: "tiles" },
        el("div", { className: "tile" }, el("b", { textContent: s.parts }), el("span", { textContent: s.parts === 1 ? "part" : "different parts" })),
        el("div", { className: "tile" }, el("b", { textContent: s.pieces }), el("span", { textContent: "pieces" })),
        s.missing.length ? el("div", { className: "tile warn" }, el("b", { textContent: s.missing.length }), el("span", { textContent: "not in LDraw" })) : null),
      s.missing.length ? el("details", { className: "skipped" },
        el("summary", { textContent: `${s.missing.length} part${s.missing.length === 1 ? "" : "s"} LDraw doesn't have (skipped)` }),
        el("ul", {}, ...s.missing.map(m => el("li", { textContent: `${m.name || m.id}${m.note ? ": " + m.note : ""}` })))) : null,
      s.steps || s.placed ? null : el("p", { className: "no-model", role: "note" },
        el("b", { textContent: "No built model found. " }),
        "This set came as a list of its pieces, so its ", el("a", { href: "#model", textContent: "3D model" }),
        " shows them packed into a block, not put together. On that page, Find its model looks on this computer and in LDraw's official models; Use its model file takes a Studio .io or LDraw .ldr of the finished set."),
      el("div", { className: "hero-actions" },
        el("button", { className: "btn small glass", type: "button", onclick: () => editSetDialog(s) }, ico("edit"), "Edit set"),
        el("a", { className: "btn small glass", href: "#model", title: "The set put together in 3D: what's printed, and how big it is" }, ico("cube"), "3D model"),
        el("button", { className: "btn small glass", type: "button", onclick: () => { partsList.open = true; partsList.scrollIntoView({ behavior: glide(), block: "start" }); } }, ico("library"), "Parts list"))),
    heroView);
  let brick = null;
  viewer().then(v => { if (heroView.isConnected) { brick = v.brickView(heroView, scale); brickLabel.textContent = `2×4 brick at ${scale}x · ${mm(16 * scale)} × ${mm(32 * scale)} mm`; } }).catch(() => heroView.remove());

  const readout = el("div", { className: "readout num" });
  const meaning = el("p", { className: "meaning", "aria-live": "polite" });
  const measure = el("div", { className: "measure dims", "aria-hidden": "true" });
  const slider = el("input", { type: "range", min: 0, max: S.scales.length - 1, step: 1, value: S.scales.findIndex(x => x.value === scale), id: "scale" });
  slider.setAttribute("aria-label", "Scale, 1x to 10x");
  const ticks = el("div", { className: "ticks", "aria-hidden": "true" }, ...[1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map(n => el("span", { textContent: n + "×", style: `left:${S.scales.findIndex(x => x.value === n) / (S.scales.length - 1) * 100}%` })));
  const seg = el("div", { className: "seg", role: "radiogroup" });
  seg.setAttribute("aria-label", "Clearance per wall");
  // the press fits (0 mm and below) are for printers that print holes big: folded away, so the usual choices come first
  const pressSeg = el("div", { className: "seg", role: "radiogroup" });
  pressSeg.setAttribute("aria-label", "Press fits");
  const pressFits = el("details", { className: "every press-fits" },
    el("summary", { textContent: "Press fits, 0 mm and below" }),
    el("p", { className: "hint", textContent: "For a printer that prints holes a little big: parts are pressed together. Most printers want one of the choices above." }),
    pressSeg);
  const scopeSel = el("select", { id: "scope" },
    el("option", { value: "this", textContent: "Just this scale" }),
    el("option", { value: "all", textContent: "Every scale without its own" }));
  scopeSel.value = scope;
  // each part of a brick can have a clearance of its own, in mm a wall: in this set, or on the printer in use (the
  // set's comes first), at this scale or every scale as chosen above (``core.tolerance.JOINTS``)
  const FIT_GROUPS = [["Bricks", ["studs", "tubes", "tubehole", "walls"]], ["Technic", ["pin", "axle", "teeth"]],
    ["Clips, bars and balls", ["clip", "ball", "bar", "barhole", "grip"]], ["Wheels", ["wheelpin"]], ["Mini figures", ["minifigure", "hips", "neck"]]];
  const FIT_HINTS = {
    studs: "The studs on top. A stud takes off half its number, so it meets a tube or wall with the average of the two as its gap.",
    tubes: "The outside of the tubes and posts under a brick, which the studs push between.",
    tubehole: "The hole inside each tube, which a stud goes into under a round 1 x 1, a jumper, or half a stud off. It takes the tubes number unless you give one.",
    walls: "A brick's inside walls, which the studs press against too. They take the tubes number unless you give one.",
    pin: "Technic pin holes. Pins hard to push in want more; loose ones less.",
    axle: "Technic axle holes. Wheels that wobble want less.",
    teeth: "Gear teeth, racks and worms: two gears get this much play.",
    clip: "Clips that hold a bar.",
    ball: "Ball sockets.",
    bar: "Thin bars (lightsabers, antennas, handles), thinner by this on each side. As drawn unless you give a number.",
    barhole: "The holes bars go into, like a lightsaber's blade into its hilt.",
    grip: "A mini figure hand's grip, like a lightsaber's hilt in the hand.",
    wheelpin: "The pins small wheels snap onto, thinner by this on each side up to the lip at the tip, so a wheel still snaps on and then turns.",
    minifigure: "Shoulders and wrists. At least 0.2 mm unless you give a number.",
    hips: "The hip bar and the hips' posts. As the shoulders unless you give a number.",
    neck: "The neck in the head. As the shoulders unless you give a number."
  };
  const PART_LABEL = Object.fromEntries((S.parts || []).map(p => [p.name, p.label]));
  const OFF = new Set((S.parts || []).filter(p => p.off).map(p => p.name));
  const FOLLOW = Object.fromEntries((S.parts || []).filter(p => p.follows).map(p => [p.name, p.follows]));
  const [FIT_LO, FIT_HI, FIT_STEP] = S.fit_range || [-0.3, 0.3, 0.01];
  let fitWhere = recall("fitwhere") === "printer" ? "printer" : "set";
  const printerFits = () => ((S.printer || {}).joint_clearance_by_scale || {})[lab(scale)] || {};
  const setFits = () => ({ ...(s.fits || {}), ...((s.fits_by_scale || {})[lab(scale)] || {}) });
  // what a part gets at this scale, and why: "scale" (this set, this scale), "set", "printer", "drawn" or "rest"
  function partFit(j) {
    const own = (s.fits_by_scale || {})[lab(scale)] || {};
    if (j in own) return { mm: own[j], from: "scale" };
    if (j in (s.fits || {})) return { mm: s.fits[j], from: "set" };
    if (j in printerFits()) return { mm: printerFits()[j], from: "printer" };
    if (OFF.has(j)) return { mm: 0, from: "drawn" };
    if (FOLLOW[j]) return { mm: partFit(FOLLOW[j]).mm, from: "rest", as: FOLLOW[j] };    // (the walls: the tubes')
    const main = S.clearances.find(c => c.name === tone()).mm;
    return { mm: j === "minifigure" ? Math.max(main, S.min_figure_mm ?? 0.2) : main, from: "rest" };
  }
  const ownParts = () => (S.parts || []).map(p => p.name).filter(j => !["drawn", "rest"].includes(partFit(j).from));
  const FROM_TEXT = { scale: "this set, at this scale", set: "this set", printer: "your printer", drawn: "as drawn", rest: "as the rest" };
  const fitBox = el("div", { className: "more-fit-body" });
  const fitCount = el("span", { className: "more-fit-count" });
  const presetList = el("datalist", { id: "fit-presets" },
    ...S.clearances.map(c => el("option", { value: String(c.mm), label: `${NAMES[c.name]}, ${c.mm} mm` })));
  async function saveFit(j, mm) {
    try {
      if (fitWhere === "printer") {
        const r = await api("/api/printer/part-fit", "PUT", { scale, joint: j, mm, every: scope === "all" && mm !== null });
        S.printer = { ...(S.printer || {}), ...r.printer };
      } else {
        const upd = await api(`/api/sets/${s.id}/part-fit`, "PUT", { joint: j, mm, scale: scope === "this" ? scale : null });
        Object.assign(s, upd);
      }
    } catch (e) { toast(e.message); }
    drawAll();
  }
  function drawFits() {
    const whereSel = el("select", { id: "fit-where" },
      el("option", { value: "set", textContent: "In this set" }),
      el("option", { value: "printer", textContent: `On the printer${S.printer && S.printer.name ? " (" + S.printer.name + ")" : ""}, for every set` }));
    whereSel.value = fitWhere;
    whereSel.onchange = () => { fitWhere = whereSel.value; remember("fitwhere", fitWhere); drawFits(); };
    const here = fitWhere === "printer" ? printerFits() : (scope === "this" ? ((s.fits_by_scale || {})[lab(scale)] || {}) : (s.fits || {}));
    const row = j => {
      const f = partFit(j), id = "fit-" + j;
      const input = el("input", { type: "number", id, min: FIT_LO, max: FIT_HI, step: FIT_STEP, value: f.mm.toFixed(2), className: "num" });
      input.setAttribute("list", "fit-presets");
      input.setAttribute("aria-describedby", id + "-why");
      input.onchange = () => {
        const v = Math.round(parseFloat(input.value) * 100) / 100;
        if (!Number.isFinite(v) || v < FIT_LO || v > FIT_HI) { toast(`A clearance is ${FIT_LO} to ${FIT_HI} mm a wall.`); input.value = f.mm.toFixed(2); return; }
        saveFit(j, v);
      };
      const clear = j in here ? el("button", { type: "button", className: "btn small ghost", title: "Forget this number", onclick: () => saveFit(j, null) }, "Reset") : null;
      if (clear) clear.setAttribute("aria-label", `Forget the number for ${(PART_LABEL[j] || j).toLowerCase()}`);
      return el("div", { className: "more-fit-row" + (["drawn", "rest"].includes(f.from) ? "" : " own") },
        el("label", { htmlFor: id }, el("b", { textContent: PART_LABEL[j] || j }), el("small", { textContent: FIT_HINTS[j] || "" })),
        el("div", { className: "more-fit-value" }, input, el("span", { className: "unit", textContent: "mm" }), clear),
        el("small", { id: id + "-why", className: "more-fit-from", textContent: f.as ? `as the ${(PART_LABEL[f.as] || f.as).toLowerCase()}` : FROM_TEXT[f.from] }));
    };
    fitBox.replaceChildren(
      el("p", { className: "hint" }, ctlTitle("A clearance for each part of a brick", "morefit")),
      el("div", { className: "field", style: "max-width:22rem" }, el("label", { htmlFor: "fit-where", textContent: "Numbers you type are kept" }), whereSel),
      ...FIT_GROUPS.map(([title, parts]) => el("fieldset", { className: "more-fit-group" }, el("legend", { textContent: title }), ...parts.map(row))),
      presetList,
      el("p", { className: "hint", textContent: `Any number from ${FIT_LO} to ${FIT_HI} mm a wall; the list offers the named clearances. Below zero is a press fit. This set's own number comes before the printer's, and either one applies at this scale or every scale, as chosen above.` }));
    const n = ownParts().length;
    fitCount.textContent = n === 1 ? "1 part with a number of its own" : n ? `${n} parts with numbers of their own` : "every part as the clearance above";
  }
  // how hard a Technic pin's lip grips its hole, in mm, the same at every scale (a fit test can find its own per scale)
  const holdSeg = el("div", { className: "seg plain", role: "radiogroup" });
  holdSeg.setAttribute("aria-label", "Pin hold");
  const holdTested = () => ((S.printer || {}).pin_grip_by_scale || {})[lab(scale)];
  const holdNow = () => holdTested() ?? (S.printer || {}).pin_grip_mm ?? 0.12;
  const HOLD_NAMES = { light: "Light", normal: "Normal", strong: "Strong" };
  async function saveHold(mm) {
    try {
      const r = await api("/api/printer/pin-hold", "PUT", { scale, grip: mm });
      S.printer = { ...(S.printer || {}), ...r.printer };
    } catch (e) { toast(e.message); }
    drawAll();
  }
  function drawHold() {
    const now = holdNow(), tested = holdTested();
    const choices = [...(S.pin_holds || []).map(h => ({ ...h, label: HOLD_NAMES[h.name] || h.name }))];
    if (tested != null && !choices.some(h => h.mm === tested)) choices.push({ name: "tested", mm: tested, label: "Fit test" });
    holdSeg.replaceChildren(...choices.flatMap(h => {
      const id = "ph-" + h.name;
      const input = el("input", { type: "radio", name: "pinhold", id, value: h.mm, checked: Math.abs(h.mm - now) < 1e-6 });
      input.onchange = () => { if (h.name !== "tested") saveHold(h.mm); };
      return [input, el("label", { htmlFor: id }, el("span", { textContent: h.label }), el("small", { className: "num", textContent: h.mm + " mm" }))];
    }));
  }
  scopeSel.onchange = () => { scope = scopeSel.value; remember("scope", scope); drawFits(); };
  const strip = el("div", { className: "strip", role: "group" });
  strip.setAttribute("aria-label", "Clearance chosen for each scale");
  const sumList = el("dl", { className: "summary-list", "aria-live": "polite" });
  const estNote = el("p", { className: "note est-note" });
  const fitNote = el("p", { className: "note est-note", hidden: true });

  // (sizeCard is made further down; it is only needed once a scale is picked)
  const compare = scaleCompare(s, v => { setScale(v); sizeCard.scrollIntoView({ behavior: glide(), block: "nearest" }); }, () => scale);
  function drawSummary() {
    const t = tone(), cl = S.clearances.find(c => c.name === t);
    const pr = S.printer || {};
    const row = (k, ...v) => [el("dt", { textContent: k }), el("dd", {}, ...v)];
    sumList.replaceChildren(
      ...row("Scale", `${scale}x`),
      ...row("Stud spacing", `${mm(8 * scale)} mm`),
      ...row("Clearance", el("span", { className: "dot", style: `--tone:var(--${t})` }), `${NAMES[t]}, ${cl.mm} mm`),
      ...(ownParts().length ? row("Own clearances", ownParts().map(j => `${PART_LABEL[j] || j} ${partFit(j).mm} mm`).join(", ")) : []),
      ...row("Pin hold", `${holdNow()} mm past the hole`),
      ...row("Space on plates", `${gapMm} mm`),
      ...row("Fit prints to the AMS", S.setup.merge_prints !== false ? "On" : "Off"),
      ...row("Quality", S.setup.draft ? "Draft" : "Full"),
      ...row("Colors", s.any_color ? "Any color, one filament" : "The set's own"),
      ...row("Cloth", (S.setup.cloth_min_mm ?? 0.8) > 0 ? `${S.setup.cloth_min_mm ?? 0.8} mm or more` : "As drawn"),
      ...(s.steps ? row("Plates", { color: "By color", step: `In step order, ${s.steps} steps`, files: `A file per step, ${nFiles} files` }[stepMode()]) : []),
      ...row("Printer", [pr.name, pr.bambu_model_used && "Bambu Lab " + pr.bambu_model_used].filter(Boolean).join(", ") || "Unnamed"),
      ...row("Bed", `${(pr.bed_mm || S.setup.bed_mm).slice(0, 2).map(Number).join(" × ")} mm`));
    const est = estimateLine(s, scale);
    if (est) sumList.append(...row("Estimate", el("span", { className: est.text.startsWith("about") ? "" : "muted", textContent: est.text })));
    estNote.textContent = est ? est.why : "";
    estNote.hidden = !est;
    const at = scale;
    fitAt(s.id, at).then(f => {
      if (!sumList.isConnected || scale !== at || sumList.dataset.fit === `${s.id}@${at}`) return;
      const fl = fitLines(f);
      sumList.dataset.fit = `${s.id}@${at}`;
      fitNote.textContent = fl ? fl.why : "";
      fitNote.hidden = !fl || !fl.why;
      if (!fl) return;
      if (fl.model) sumList.append(...row("Model", fl.model));
      sumList.append(...row("Bed fit", el("span", { className: fl.warn ? "tag warn" : "", textContent: fl.text })));
    });
    delete sumList.dataset.fit;
    compare.redraw();
  }
  function drawAll() {
    const t = tone(), cl = S.clearances.find(c => c.name === t);
    readout.replaceChildren(String(scale), el("small", { textContent: "×" }));
    slider.style.setProperty("--fill", `${+slider.value / (S.scales.length - 1) * 100}%`);
    if (brick) { brick.setScale(scale); brickLabel.textContent = `2×4 brick at ${scale}x · ${mm(16 * scale)} × ${mm(32 * scale)} mm`; }
    meaning.replaceChildren(
      cl.mm < 0 ? `${NAMES[t]} is a press fit: holes come out ${-cl.mm} mm smaller on each wall and studs a little fatter, so parts grip hard (or won't go together without force).`
        : cl.mm === 0 ? "Zero clearance keeps the exact original sizes: no gap, so parts may need sanding to fit."
        : `${NAMES[t]} clearance leaves ${cl.mm} mm of gap on each wall.`,
      s.grid_from && s.grid_from[lab(scale)] === "printer" ? ` It is what your fit test chose${S.printer && S.printer.name ? " for " + S.printer.name : ""} at this scale.` : "",
      ownParts().length ? ` ${ownParts().map((j, i) => i ? (PART_LABEL[j] || j).toLowerCase() : PART_LABEL[j] || j).join(", ")} ${ownParts().length === 1 ? "has a number" : "have numbers"} of ${ownParts().length === 1 ? "its" : "their"} own (More fit settings).` : "",
      S.emblem && S.emblem.on && scale >= S.emblem.from_scale ? ` Your emblem is engraved ${S.emblem.depth_mm} mm into every stud top.` : "");
    measure.replaceChildren(
      el("span", {}, "Stud ", el("b", { className: "num", textContent: mm(4.8 * scale) + " mm" }), " across"),
      el("span", {}, "Studs ", el("b", { className: "num", textContent: mm(8 * scale) + " mm" }), " apart"),
      el("span", {}, "Brick ", el("b", { className: "num", textContent: mm(9.6 * scale) + " mm" }), " tall"),
      el("span", {}, "2×4 brick ", el("b", { className: "num", textContent: `${mm(16 * scale)} × ${mm(32 * scale)} mm` })));
    drawFits();
    drawHold();
    const button = c => {
      const id = "cl-" + c.name;
      const input = el("input", { type: "radio", name: "clearance", id, value: c.name, checked: c.name === t });
      input.onchange = async () => {
        try {
          const upd = await api(`/api/sets/${s.id}/clearance`, "PUT", { clearance: c.name, scale: scope === "this" ? scale : null });
          Object.assign(s, upd);
        } catch (e) { toast(e.message); }
        drawAll();
      };
      return [input, el("label", { htmlFor: id, className: CLASS[c.name] }, el("span", { textContent: NAMES[c.name] }), el("small", { className: "num", textContent: c.mm + " mm" }))];
    };
    seg.replaceChildren(...S.clearances.filter(c => c.mm > 0).flatMap(button));
    pressSeg.replaceChildren(...S.clearances.filter(c => c.mm <= 0).flatMap(button));
    if (S.clearances.some(c => c.name === t && c.mm <= 0)) pressFits.open = true;
    strip.replaceChildren(...S.scales.map(sc => {
      const tn = s.grid[sc.label], from = (s.grid_from || {})[sc.label];
      const b = el("button", { type: "button", className: "chip " + CLASS[tn] + (from === "printer" ? " tested" : "") }, el("b", { className: "num", textContent: String(sc.value) }), el("i", { textContent: LETTER[tn], "aria-hidden": "true" }));
      b.setAttribute("aria-pressed", String(sc.value === scale));
      const why = from === "printer" ? ", from your fit test" : from === "set" ? ", this set's own choice" : "";
      b.setAttribute("aria-label", `${sc.label}, ${NAMES[tn]} clearance${why}`);
      b.title = `${sc.label}: ${NAMES[tn]}${why}`;
      b.onclick = () => setScale(sc.value);
      return b;
    }));
    drawSummary();
  }
  function setScale(v) {
    did("scale"); scale = v; slider.value = S.scales.findIndex(x => x.value === v); remember("scale", v); drawAll();
    const box = document.getElementById("quick-scale"); if (box) box.value = v;
  }
  slider.oninput = () => setScale(S.scales[+slider.value].value);

  const GAPS = [[3, "Tight"], [6, "Normal"], [12, "Roomy"]];
  const gapRange = S.setup.plate_gap_range || [2, 30];
  gapMm = Number(S.setup.plate_gap_mm) || 6;
  const gapSeg = el("div", { className: "seg plain", role: "radiogroup" });
  gapSeg.setAttribute("aria-label", "Space between parts on a plate");
  const gapNum = el("input", { type: "number", id: "gap-mm", min: gapRange[0], max: gapRange[1], step: 0.5, value: gapMm });
  const gapField = el("div", { className: "field" }, el("label", { htmlFor: "gap-mm", textContent: "Custom, mm" }), gapNum);
  const gapNote = el("span", { className: "gap-note", id: "gap-note", "aria-live": "polite" });
  let gapCustom = !GAPS.some(g => g[0] === gapMm);
  async function saveGap(v) {
    try { await api("/api/settings/plate-gap", "PUT", { gap_mm: v }); gapMm = v; S.setup.plate_gap_mm = v; }
    catch (e) { toast(e.message); }
    drawGap();
  }
  function drawGap() {
    gapField.style.display = gapCustom ? "" : "none";
    gapNum.value = gapMm;
    gapSeg.replaceChildren(...[...GAPS.map(g => [String(g[0]), g[1], g[0] + " mm", !gapCustom && g[0] === gapMm]), ["custom", "Custom", "", gapCustom]].flatMap(([val, name, sub, on]) => {
      const id = "gap-" + val;
      const input = el("input", { type: "radio", name: "gap", id, value: val, checked: on });
      input.onchange = () => { if (val === "custom") { gapCustom = true; drawGap(); gapNum.focus(); } else { gapCustom = false; saveGap(Number(val)); } };
      return [input, el("label", { htmlFor: id }, el("span", { textContent: name }), el("small", { className: "num", textContent: sub || "2 to 30" }))];
    }));
    const n = lastPlates[s.id];
    gapNote.textContent = (n ? `Last build: ${n} plate${n === 1 ? "" : "s"}. ` : "") + "Smaller gaps fit more on a plate; brims and supports need more room.";
    drawSummary();
  }
  gapNum.onchange = () => {
    const v = Number(gapNum.value);
    if (!(v >= gapRange[0] && v <= gapRange[1])) { toast(`The space between parts is ${gapRange[0]} to ${gapRange[1]} mm.`); gapNum.value = gapMm; return; }
    saveGap(v);
  };

  const clothRange = S.setup.cloth_range || [0, 3];
  let clothMm = S.setup.cloth_min_mm ?? 0.8;
  const clothNum = el("input", { type: "number", id: "cloth-mm", min: clothRange[0], max: clothRange[1], step: 0.2, value: clothMm });
  const clothNote = el("span", { className: "gap-note", id: "cloth-note", "aria-live": "polite" });
  function drawCloth() {
    clothNum.value = clothMm;
    clothNote.textContent = clothMm > 0
      ? `Capes and other cloth print flat in TPU, at least ${clothMm} mm thick (${Math.round(clothMm / 0.2)} layers of 0.2 mm). A cape as LDraw draws it is 0.12 mm at 1x, too thin to print without tearing.`
      : "Capes and other cloth print flat in TPU, as thin as LDraw draws them (0.12 mm at 1x): thin enough to tear.";
    drawSummary();
  }
  clothNum.onchange = async () => {
    const v = Number(clothNum.value);
    if (!(v >= clothRange[0] && v <= clothRange[1])) { toast(`Cloth is made ${clothRange[0]} to ${clothRange[1]} mm thick (0: as drawn).`); clothNum.value = clothMm; return; }
    try { clothMm = (await api("/api/settings/cloth", "PUT", { mm: v })).cloth_min_mm; S.setup.cloth_min_mm = clothMm; }
    catch (e) { toast(e.message); }
    drawCloth();
  };

  const ams = Number(S.setup.ams_slots) || 4;
  const mergeSw = el("input", { type: "checkbox", id: "merge-prints", role: "switch", checked: S.setup.merge_prints !== false });
  const mergeNote = el("span", { className: "gap-note", id: "merge-note", "aria-live": "polite" });
  function drawMerge() {
    mergeNote.textContent = mergeSw.checked
      ? `A print with more than ${ams} colors has its closest merged, so it prints in one go. Details that stand out stay.`
      : `Every color stays. Over ${ams}, Bambu Studio asks for a spool swap.`;
    drawSummary();
  }
  mergeSw.onchange = async () => {
    try { S.setup.merge_prints = (await api("/api/settings/merge-prints", "PUT", { on: mergeSw.checked })).merge_prints; }
    catch (e) { toast(e.message); mergeSw.checked = !mergeSw.checked; }
    drawMerge();
  };

  const draftSw = el("input", { type: "checkbox", id: "draft", role: "switch", checked: !!S.setup.draft });
  const draftNote = el("span", { className: "gap-note", "aria-live": "polite" });
  function drawDraft() {
    draftNote.textContent = draftSw.checked
      ? "Quicker first builds and smaller files, for test prints: curves are a little less round (within 0.01 mm at 1x) and not refined onto LDraw's shape. The clearance is the same. Draft builds keep their own folder."
      : "Every part as close to the original shape as CXscale makes it.";
    drawSummary();
  }
  draftSw.onchange = async () => {
    try { S.setup.draft = (await api("/api/settings/draft", "PUT", { on: draftSw.checked })).draft; }
    catch (e) { toast(e.message); draftSw.checked = !draftSw.checked; }
    drawDraft();
  };

  // any color: every piece on one filament, plates packed by size alone (to use up old spools). Kept with the set.
  const anySw = el("input", { type: "checkbox", id: "any-color", role: "switch", checked: !!s.any_color });
  const anyNote = el("span", { className: "gap-note", "aria-live": "polite" });
  function drawAny() {
    anyNote.textContent = anySw.checked
      ? "Every piece goes on one filament, any color you have, so the plates are packed by size alone: fewer plates and no spool swaps. The building steps still show each piece's own color."
      : "Each piece in the set's own color, one color to a plate.";
    drawSummary();
  }
  anySw.onchange = async () => {
    try { s.any_color = (await api(`/api/sets/${encodeURIComponent(s.id)}/any-color`, "PUT", { on: anySw.checked })).any_color; }
    catch (e) { toast(e.message); anySw.checked = !anySw.checked; }
    drawAny();
  };

  // ---- building order: how a set with steps lays out its plates. One choice sets both settings, so they can't
  // disagree (by color; in step order, one file; a file for each step).
  const stepMode = () => S.setup.step_files ? "files" : S.setup.plates_by_step ? "step" : "color";
  const nFiles = (s.step_files || s.steps) + (s.unstepped ? 1 : 0);
  const pad3 = n => String(n).padStart(3, "0");
  const ORDER = [
    { mode: "color", name: "By color", line: "Fewest plates and filament swaps" },
    { mode: "step", name: "In step order", line: "One project, the first steps on the first plates" },
    { mode: "files", name: "A file per step", line: "Print a step, build it, print the next" }];
  // the pictures: build plates with studs, in files (a page with a folded corner) for the step layouts
  const STUDS = ["#C23B22", "#1F5FA8", "#E9B730", "#2F7D4A"];
  const plateArt = (x, y, studs, n) => `<rect x="${x}" y="${y}" width="26" height="22" rx="3" fill="var(--plate)"/>`
    + studs.map((c, i) => `<circle cx="${x + 8 + (i % 2) * 10}" cy="${y + 6.5 + Math.floor(i / 2) * 9}" r="3.1" fill="${c}"/>`).join("")
    + (n ? `<text x="${x + 13}" y="${y - 4}" text-anchor="middle" class="order-n">${n}</text>` : "");
  const pageArt = (x, w) => `<path d="M${x} 3h${w - 7}l7 7v35h-${w}z" class="order-page"/><path d="M${x + w - 7} 3v7h7" class="order-page"/>`;
  const MIXED = [[STUDS[0], STUDS[1], STUDS[2], STUDS[0]], [STUDS[1], STUDS[3], STUDS[1], STUDS[2]], [STUDS[2], STUDS[0], STUDS[3], STUDS[1]]];
  function orderArt(mode) {
    let body = "";
    if (mode === "color") body = [0, 1, 2].map(i => plateArt(6 + i * 41, 13, Array(4).fill(STUDS[i]))).join("");
    else if (mode === "step") body = pageArt(3, 114) + [0, 1, 2].map(i => plateArt(12 + i * 35, 19, MIXED[i], i + 1)).join("");
    else body = [0, 1, 2].map(i => pageArt(3 + i * 39, 36) + plateArt(8 + i * 39, 19, MIXED[i], i + 1)).join("");
    return `<svg viewBox="0 0 120 48">${body}</svg>`;
  }
  const orderSeg = el("div", { className: "order-opts", role: "radiogroup" });
  orderSeg.setAttribute("aria-label", "How the plates are laid out");
  const orderOut = el("div", { className: "order-out", "aria-live": "polite" });
  async function setOrder(mode) {
    try { Object.assign(S.setup, await api("/api/settings/step-plates", "PUT", { mode })); }
    catch (e) { toast(e.message); }
    drawOrder();
  }
  function drawOrder() {
    const cur = s.steps ? stepMode() : "color";
    orderSeg.replaceChildren(...ORDER.flatMap(o => {
      const id = "order-" + o.mode, off = o.mode !== "color" && !s.steps;
      const input = el("input", { type: "radio", name: "order", id, value: o.mode, checked: o.mode === cur, disabled: off });
      input.onchange = () => setOrder(o.mode);
      const art = el("span", { className: "order-art", "aria-hidden": "true" });
      art.innerHTML = orderArt(o.mode);
      return [input, el("label", { htmlFor: id }, art,
        el("span", { className: "order-name", textContent: o.name }),
        el("span", { className: "order-line", textContent: off ? "Needs the set's building steps" : o.line }))];
    }));
    const spare = s.unstepped ? `${s.unstepped} piece${s.unstepped === 1 ? " is" : "s are"} in no step, so ${s.unstepped === 1 ? "it comes" : "they come"} last.` : "";
    const path = (...parts) => el("code", { className: "order-path" }, ...parts);
    const say = t => el("p", { textContent: t });
    if (cur === "color") orderOut.replaceChildren(
      path("plates/", el("b", { textContent: "<color>.3mf" })),
      say(s.steps ? "Every piece of a color together, in no building order. Choose a step layout to build while the rest prints."
        : "Every piece of a color together. To print in building order, give CXscale the set's steps below."));
    else if (cur === "step") orderOut.replaceChildren(
      path("plates/", el("b", { textContent: "by_step.3mf" })),
      say(`${s.steps} steps on one project's plates, in order: build the first steps while the rest prints. A few small steps share a plate. ${spare}`));
    else {
      const n = s.step_files || s.steps;
      const names = n <= 4 ? Array.from({ length: n }, (_, i) => `step-${pad3(i + 1)}`)
        : ["step-001", "step-002", "step-003", "…", `step-${pad3(n)}`];
      orderOut.replaceChildren(
        path("plates/steps/", el("b", { className: "num", textContent: `${nFiles} files` })),
        el("ul", { className: "order-files", "aria-label": "The files" }, ...names.map(f => el("li", { className: f === "…" ? "gap" : "", textContent: f === "…" ? f : f + ".3mf" })),
          s.unstepped ? el("li", { className: "spare", textContent: "not_in_a_step.3mf" }) : null),
        say(`Each step's file has as many plates as that step needs: print step 1, build step 1, and so on. ${spare}`));
    }
    drawSummary();
  }

  const sizeCard = el("section", { className: "panel card", "aria-label": "Size and fit" },
    cardTitle("ruler", "Size and fit", "How big to print it, and how much room each joint gets"),
    el("div", {},
      ctlTitle("Scale", "scale"),
      el("div", { className: "scale-row" }, readout, el("div", { className: "slider" }, slider, ticks)),
      measure),
    el("hr", { className: "divider" }),
    el("div", { className: "clear-row" },        // which scales a choice is for, read before choosing
      el("div", { className: "field", style: "min-width:13rem" }, el("label", { htmlFor: "scope", textContent: "Clearance choices apply to" }), scopeSel),
      el("div", {}, ctlTitle("Clearance per wall", "clearance"), seg, pressFits)),
    el("details", { className: "every more-fit" },
      el("summary", {}, el("span", {}, "More fit settings ", fitCount)),
      fitBox),
    el("div", {}, ctlTitle("Pin hold", "pinhold"), holdSeg,
      el("p", { className: "hint", textContent: "How far a pin's snap lip stands past the hole, the same at every scale. Stronger holds tighter but is harder to push in. A fit test can find the one your printer likes." })),
    meaning,
    el("details", { className: "every" },
      el("summary", { textContent: "Clearance at every scale" }),
      el("div", { className: "legend", "aria-hidden": "true" },
        ...S.clearances.map(c => el("span", {}, el("i", { style: `background:var(--${c.name});color:var(--on-${c.name})`, textContent: LETTER[c.name] }), NAMES[c.name]))),
      strip,
      el("p", { className: "hint", textContent: "Click a square to jump to that scale. A ✓ is your printer's fit test; this set's own choice for a scale comes first." })));

  // the steps of the set's printed instructions (LEGO's PDFs), for a set with no model file of its own
  const bookBox = el("div", { className: "gap-note", "aria-live": "polite" });
  const pdfPick = el("input", { type: "file", id: "booklet-pdf", accept: ".pdf,application/pdf", multiple: true, style: "display:none" });
  const listPick = el("input", { type: "file", id: "booklet-csv", accept: ".csv,text/csv", style: "display:none" });
  const sid = encodeURIComponent(s.id);
  const b64 = async f => {
    const bytes = new Uint8Array(await f.arrayBuffer());
    let bin = "";
    for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    return btoa(bin);
  };
  function bookSaid(r, title) {
    const items = r.problems || [];
    bookBox.replaceChildren(alertBox(r.unsure || items.length ? "warn" : "ready", title, r.summary || "", items),
      r.review ? el("a", { href: r.review, target: "_blank", rel: "noopener", textContent: "Check the pieces read, picture beside part" }) : "");
  }
  pdfPick.onchange = async () => {
    const files = [...pdfPick.files].sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }));
    pdfPick.value = "";
    if (!files.length) return;
    let job;
    try { job = (await api(`/api/sets/${sid}/booklet/read`, "POST", { files: await Promise.all(files.map(b64)) })).job; }
    catch (e) { bookBox.replaceChildren(alertBox("bad", "Couldn't read the instructions", e.message)); return; }
    for (;;) {
      let j;
      try { j = await api("/api/jobs/" + job); }
      catch (e) { bookBox.replaceChildren(alertBox("bad", "Lost track of the reading", e.message)); return; }
      if (j.state === "running") {
        bookBox.replaceChildren(progressBox(j.done, j.total, j.message, "Reading the instructions…"));
        await new Promise(r => setTimeout(r, 600));
      } else if (j.state === "failed") {
        bookBox.replaceChildren(alertBox("bad", "Couldn't read the instructions", j.error));
        return;
      } else {
        await load();
        const box = document.querySelector("#booklet-said");
        if (box) { bookBox.id = ""; box.replaceWith(bookBox); }
        bookSaid(j.result, `${j.result.steps} steps read from the instructions`);
        return;
      }
    }
  };
  listPick.onchange = async () => {
    const f = listPick.files[0];
    listPick.value = "";
    if (!f) return;
    try {
      const r = await api(`/api/sets/${sid}/booklet`, "PUT", { text: await f.text() });
      await load();
      notice(`${r.booklet} steps loaded from ${f.name}.` + (r.problems.length ? " " + r.problems.join(" ") : ""));
    } catch (e) { bookBox.replaceChildren(alertBox("bad", "Couldn't load the step list", e.message)); }
  };
  bookBox.id = "booklet-said";
  const fromModel = !!s.steps && !s.booklet;
  const stepsSrc = el("div", { className: "order-src" + (s.steps ? "" : " none") },
    el("div", { className: "order-count" },
      el("b", { className: "num", textContent: s.steps || "0" }),
      el("div", {},
        el("span", { className: "order-count-name", textContent: s.steps ? (s.steps === 1 ? "building step" : "building steps") : "No building steps yet" }),
        el("span", { className: "order-count-from", textContent: fromModel ? "From the set's model file."
          : s.booklet ? "Read from the printed instructions."
          : "No model file? Give CXscale the instructions' PDFs from lego.com (every booklet), and each step's new pieces are read from them." }))),
    fromModel ? null : el("div", { className: "hero-actions" },
      el("button", { className: "btn small" + (s.steps ? "" : " primary"), type: "button", onclick: () => pdfPick.click() }, ico("library"), s.booklet ? "Read them again…" : "Read the instructions (PDF)…"),
      el("button", { className: "btn small", type: "button", title: "A CSV: step, part, color, qty (and bag, book, page)", onclick: () => listPick.click() }, "Load a step list…"),
      s.booklet ? el("a", { className: "btn small", href: `/api/sets/${sid}/booklet/review`, target: "_blank", rel: "noopener" }, "Review the pieces") : null,
      s.booklet ? el("a", { className: "btn small", href: `/api/sets/${sid}/booklet.csv`, download: `${s.id}-steps.csv` }, ico("download"), "Step list") : null),
    pdfPick, listPick, bookBox);

  const orderCard = el("section", { className: "panel card order-card", "aria-label": "Building order" },
    cardTitle("steps", "Building order", "Print the pieces in the order you build them"),
    el("div", {},
      ctlTitle("Plates", "order"), orderSeg,
      el("p", { className: "note order-note", textContent: "Kept for every set with building steps." })),
    orderOut,
    el("hr", { className: "divider" }),
    el("div", {}, ctlTitle("Steps", "steps"), stepsSrc));

  const platesCard = el("section", { className: "panel card", "aria-label": "Plates" },
    cardTitle("plates", "Plates", "Every piece of the set packed onto print plates, one color to a plate"),
    el("div", { className: "gap-row" },
      el("div", {}, ctlTitle("Space between parts", "gap"), gapSeg),
      gapField, gapNote),
    el("div", { className: "gap-row" },
      el("span", { className: "switch-row" }, el("label", { className: "switch", htmlFor: "merge-prints" }, mergeSw, el("span", { className: "track", "aria-hidden": "true" }), "Fit prints to the AMS"), helpTip("ams")),
      mergeNote),
    el("div", { className: "gap-row" },
      el("span", { className: "switch-row" }, el("label", { className: "switch", htmlFor: "draft" }, draftSw, el("span", { className: "track", "aria-hidden": "true" }), "Draft quality"), helpTip("draft")),
      draftNote),
    el("div", { className: "gap-row" },
      el("span", { className: "switch-row" }, el("label", { className: "switch", htmlFor: "any-color" }, anySw, el("span", { className: "track", "aria-hidden": "true" }), "Any color"), helpTip("anycolor")),
      anyNote),
    el("div", { className: "gap-row" },
      el("div", { className: "field" }, el("span", { className: "switch-row" }, el("label", { htmlFor: "cloth-mm", textContent: "Cape and cloth thickness, mm" }), helpTip("cloth")), clothNum),
      clothNote));

  const out = el("div", { className: "stack", id: "out", "aria-live": "polite" });
  const buildBtn = el("button", { className: "btn primary big", type: "button", id: "build-btn" }, ico("build"), "Build this set");
  const trackBtn = el("button", { className: "btn wide", type: "button", id: "track-btn" }, ico("track"), "Track printing");
  trackBtn.onclick = async () => { const box = el("div"); out.replaceChildren(box); await trackPanel(box, { set: s.id, scale, clearance: tone() }); box.scrollIntoView({ behavior: glide(), block: "start" }); };
  const fitBtn = el("button", { className: "btn small", type: "button", id: "fit-btn", textContent: "Make a fit test" });
  const couponBtn = el("button", { className: "btn small", type: "button", id: "coupon-btn", textContent: "Make it" });
  const displayBtn = el("button", { className: "btn small", type: "button", id: "display-btn", textContent: "Make it" });
  const colorSel = el("select", { id: "display-color" }, ...Object.keys(S.colors).filter(c => !c.startsWith("trans") && c !== "unknown")
    .map(c => el("option", { value: c, textContent: c.replace(/-/g, " ") })));
  colorSel.setAttribute("aria-label", "Scale display color");
  colorSel.value = recall("displayColor") || "red";
  colorSel.onchange = () => remember("displayColor", colorSel.value);
  const busy = on => { building = on; showBusy(); };
  fitBtn.onclick = () => { fitTestPanel(out); out.scrollIntoView({ behavior: glide(), block: "start" }); };

  // Watch a build here to its end; a paused one can be carried on from its Carry on button (or the queue).
  const follow = async (job, title) => {
    busy(true);
    const ended = await poll(job, out, null, title, () => { if (!building) follow(job, title); });
    if (ended !== "paused") buildDone(ended === "done" ? `${title} is built.` : `${title} stopped: see why in CXscale.`);
    if (ended === "paused") queueList.refresh();
    busy(false);
  };

  const startBuild = async (force = false) => {
    if (!S.setup.ldraw) {                    // nothing can be made without the parts' shapes
      toast("A build needs the LDraw parts library first: set it up under Parts library.", "warn");
      return;
    }
    if (!S.setup.blender && !window.confirm("Blender isn't set up, so only parts built before can be made; the others will fail. Build anyway?")) return;
    askToNotify();
    if (building) {
      try {
        await api("/api/build", "POST", { set: s.id, scale, gap_mm: gapMm, force });
        notice(`${s.name} at ${scale}x is on the queue: it starts when the builds before it finish.`);
        queueList.refresh();
      } catch (e) { toast(e.message); }
      return;
    }
    busy(true);
    out.replaceChildren(buildProgress(null, Date.now(), `${s.name} at ${scale}x`));
    out.scrollIntoView({ behavior: glide(), block: "start" });
    let job = null;
    try { job = (await api("/api/build", "POST", { set: s.id, scale, gap_mm: gapMm, force })).job; }
    catch (e) { out.replaceChildren(alertBox("bad", "The build didn't start", e.message)); }
    if (job) await follow(job, `${s.name} at ${scale}x`);
    busy(false);
    forgetFit(s.id);                // the build's own sizes are better than LDraw's boxes
    buildsList.refresh().then(() => { if (sumList.isConnected) { drawSummary(); renderRail(); } });
  };
  buildBtn.onclick = () => startBuild(false);
  window.forceBuild = () => startBuild(true);       // "Build again anyway", under a build that had nothing to do
  displayBtn.onclick = async () => {
    if (building) return;
    busy(true);
    out.replaceChildren(progressBox(0, 1, "Starting…"));
    try {
      const job = (await api("/api/display", "POST", { clearance: tone(), color: colorSel.value })).job;
      await poll(job, out, showDisplay);
    } catch (e) { out.replaceChildren(alertBox("bad", "The scale display didn't start", e.message)); }
    busy(false);
  };
  couponBtn.onclick = async () => {
    couponBtn.disabled = true;
    try {
      const r = await api("/api/coupon", "POST", { scale, clearance: tone() });
      out.replaceChildren(el("div", { className: "panel summary" }, el("h3", { textContent: `Test-fit print saved (${lab(scale)}, ${NAMES[tone()]})` }),
        el("p", { textContent: "A pin and axle, studs and a tube, a bar and clip, and a ball and socket. Print it before the big job." }),
        folderRow("Saved as " + r.file, {})));
    } catch (e) { out.replaceChildren(alertBox("bad", "Couldn't make the test-fit print", e.message)); }
    couponBtn.disabled = false;
  };

  const tool = (title, text, ...ctl) => el("div", { className: "tool" },
    el("div", { className: "row" }, el("b", { textContent: title }), el("span", { className: "row" }, ...ctl)), el("p", { textContent: text }));
  const buildsList = buildsCard(s, {
    onShow: b => { if (building) return; if (b.scale !== scale) setScale(b.scale); showPastBuild(s, b, out); },
    onScale: v => { setScale(v); sizeCard.scrollIntoView({ behavior: glide(), block: "nearest" }); },
    onDeleted: () => render() });
  loadBuilds(s.id).then(() => { if (sumList.isConnected) drawSummary(); });
  const queueList = queueCard(s, () => buildsList.refresh().then(() => { if (sumList.isConnected) { drawSummary(); renderRail(); } }));
  const partsList = partsPanel(s);
  const side = el("div", { className: "stack side" },
    el("section", { className: "panel build-card", "aria-label": "Build" },
      cardTitle("bolt", "Build", "Everything below goes into the files"),
      el("div", { className: "build-body" },
        sumList, estNote, fitNote, compare, buildBtn,
        el("p", { className: "note", textContent: "Parts you've built before are reused, so a repeat build is quick." }),
        trackBtn)),
    queueList,
    buildsList,
    el("section", { className: "panel card", "aria-label": "Test prints" },
      cardTitle("test", "Test prints", `At ${lab(scale)} before the big job`),
      el("div", { className: "tools" },
        tool("Fit test", "Each joint at several clearances; keep the one that fits best.", fitBtn),
        tool("Test-fit print", "A pin, axle, studs, tube, clip and ball at this clearance.", couponBtn),
        tool("Scale display", "One brick at every scale, side by side.", colorSel, displayBtn))));

  const jump = jumpBar([["Size and fit", sizeCard], ["Plates", platesCard], ["Building order", orderCard],
    ["Build", side.firstChild], ["Build queue", queueList], ["Your builds", buildsList], ["Test prints", side.lastChild],
    ["Results", out], ["Parts list", partsList]]);
  main.replaceChildren(el("div", { className: "wrap" },
    el("section", { className: "panel quick-panel", "aria-label": "Plates from a set number" },
      el("h2", { textContent: "Another set?" }), quickBox()),
    hero,
    jump,
    needsSetup ? setupBanner(S.setup) : null,
    el("div", { className: "cols" }, el("div", { className: "stack" }, sizeCard, platesCard, orderCard), side),
    out,                     // what a build, test print or tracker shows: before the (long) parts list
    partsList));
  showBusy();
  drawAll();
  drawGap();
  drawMerge();
  drawOrder();
  drawCloth();
  drawDraft();
  drawAny();
  if (makeNext && makeNext.id === current) {       // asked for by its number: build it now
    const made = makeNext;
    makeNext = null;
    if (made.report.length) out.before(alertBox("warn", `${made.name}: check these (${made.report.length})`, "", made.report.map(n => n.line)));
    buildBtn.click();
  }
}

// "On this page": a row of the set page's cards, each a button that goes to it; the one being read is marked. A card
// that is hidden (no builds yet, nothing in the queue, nothing shown below) has its button hidden too.
let jumpWatch = null;
function jumpBar(targets) {
  if (jumpWatch) jumpWatch.disconnect();
  const nav = el("nav", { className: "jump", "aria-label": "On this page" });
  const empty = t => t.hidden || (t.classList.contains("out") || t.id === "out") && !t.firstChild;
  const items = targets.map(([name, t]) => {
    const b = el("button", { type: "button", className: "jump-link", textContent: name });
    b.onclick = () => {
      did("jump");
      if (t.tagName === "DETAILS") t.open = true;
      t.scrollIntoView({ behavior: glide(), block: "start" });
      if (!t.hasAttribute("tabindex")) t.tabIndex = -1;
      t.focus({ preventScroll: true });             // the keyboard carries on from the card
      items.forEach(([o]) => o.removeAttribute("aria-current"));
      b.setAttribute("aria-current", "location");
      held = Date.now() + 1500;                     // (while it scrolls there, and when the page ends before it)
    };
    return [b, t];
  });
  const sync = () => items.forEach(([b, t]) => { b.hidden = empty(t); });
  const seen = new Map();
  let held = 0;
  const io = new IntersectionObserver(entries => {
    for (const e of entries) seen.set(e.target, e.isIntersecting ? e.boundingClientRect.top : null);
    if (Date.now() < held) return;
    const shown = items.filter(([b, t]) => !b.hidden && seen.get(t) != null);
    const at = shown.sort((x, y) => Math.abs(seen.get(x[1])) - Math.abs(seen.get(y[1])))[0];
    items.forEach(([b]) => b.removeAttribute("aria-current"));
    if (at) at[0].setAttribute("aria-current", "location");
  }, { rootMargin: "-15% 0px -55% 0px" });
  const mo = new MutationObserver(sync);
  items.forEach(([, t]) => { io.observe(t); mo.observe(t, { attributes: true, attributeFilter: ["hidden"], childList: true }); });
  jumpWatch = { disconnect() { io.disconnect(); mo.disconnect(); } };
  sync();
  nav.append(el("span", { className: "jump-label", textContent: "Go to" }), ...items.map(([b]) => b));
  return nav;
}

const JOINT_NAMES = { studs: "Studs and tube", tubes: "Tubes, on your studs", tubehole: "Tube holes, on a 1 x 1 stud", walls: "Inside walls, on your studs", teeth: "Gear teeth", barhole: "Bar holes (lightsaber blade)", grip: "Hand grips (lightsaber hilt)", pin: "Pin", axle: "Axle", clip: "Clip and bar", ball: "Ball and socket", minifigure: "Mini figure arms and hands", hips: "Mini figure hips", neck: "Mini figure neck", hold: "Pin hold" };
const FIT_STEPS = { 5: ["snug", "tight", "easy", "normal", "loose"], 3: ["tight", "easy", "normal"] };
async function fitTestPanel(out) {
  let info;
  try { info = await api(`/api/fit-test?scale=${scale}`); }
  catch (e) { out.replaceChildren(alertBox("bad", "Couldn't plan a fit test", e.message)); return; }
  const chosen = new Set(scale >= 5 ? ["studs", "pin", "hold"] : (info.default_joints || info.joints));
  let steps = scale >= 5 ? 3 : 5;
  const cost = el("p", { className: "muted", "aria-live": "polite" });
  const go = el("button", { className: "btn primary", type: "button", textContent: "Make it" });
  async function replan() {
    go.disabled = !chosen.size;
    if (!chosen.size) { cost.textContent = "Choose at least one joint."; return; }
    try {
      const p = (await api(`/api/fit-test?scale=${scale}&joints=${[...chosen].join(",")}&clearances=${FIT_STEPS[steps].join(",")}`)).plan;
      cost.textContent = `${p.pieces} pieces, about ${p.filament_g} g and ${p.hours} h of printing.`;
    } catch (e) { cost.textContent = e.message; }
  }
  const boxes = info.joints.map(j => {
    const cb = el("input", { type: "checkbox", id: "fj-" + j, checked: chosen.has(j) });
    cb.onchange = () => { cb.checked ? chosen.add(j) : chosen.delete(j); replan(); };
    return el("label", { htmlFor: "fj-" + j }, cb, JOINT_NAMES[j] || j);
  });
  const stepSel = el("select", { id: "fit-steps", style: "width:auto" },
    el("option", { value: 5, textContent: "5: Snug to Loose (0.05 to 0.3 mm)" }),
    el("option", { value: 3, textContent: "3: Tight to Normal (0.1 to 0.2 mm)" }));
  stepSel.value = String(steps);
  stepSel.onchange = () => { steps = Number(stepSel.value); replan(); };
  go.onclick = async () => {
    go.disabled = true; cost.textContent = "Making it…";
    try { showFitTest(out, await api("/api/fit-test", "POST", { scale, joints: [...chosen], clearances: FIT_STEPS[steps] })); }
    catch (e) { cost.textContent = e.message; go.disabled = false; }
  };
  const last = info.fit_test;
  out.replaceChildren(el("div", { className: "panel summary" },
    el("h3", { textContent: `Fit test at ${lab(scale)}${S.printer && S.printer.name ? " for " + S.printer.name : ""}` }),
    el("p", { textContent: "Each joint at several clearances side by side, numbered. Try them, pick the number that fits best, and every build at this scale uses it on this printer." }),
    el("div", { className: "fit-joints", role: "group", "aria-label": "Joints to test" }, ...boxes),
    el("div", { className: "field", style: "max-width:22rem" }, el("label", { htmlFor: "fit-steps", textContent: "Clearances to try" }), stepSel),
    cost,
    el("div", { className: "actions" }, go, last ? (() => { const b = el("button", { className: "btn", type: "button", textContent: "Pick from the last one" }); b.onclick = () => showFitTest(out, last); return b; })() : null)));
  replan();
}

function showFitTest(out, r, said) {
  const status = el("p", { className: "muted", role: "status", textContent: said || "" });
  const clearing = r.joints.filter(j => j !== "hold");
  const holds = r.holds_mm || [];
  const holdSel = el("select", { id: "fit-hold", style: "width:auto" },
    ...holds.map((g, i) => el("option", { value: i + 1, textContent: `${i + 1}: ${g} mm proud` })));
  const holdKeep = el("button", { className: "btn small", type: "button", textContent: "Keep" });
  holdKeep.setAttribute("aria-label", "Keep this pin hold");
  holdKeep.onclick = async () => {
    try {
      const p = await api("/api/fit-test/pick", "POST", { scale: r.scale, number: Number(holdSel.value), joint: "hold" });
      await load();
      showFitTest(document.getElementById("out"), r, `Kept: pins hold ${p.hold_mm} mm at ${r.scale_label}${p.printer.name ? " for " + p.printer.name : ""}.`);
    } catch (e) { status.textContent = e.message; }
  };
  const picks = r.clearances.map((c, i) => {
    const b = el("button", { className: "btn", type: "button", textContent: `${i + 1} fits best` });
    b.setAttribute("aria-label", `Number ${i + 1}, ${NAMES[c]} ${r.clearances_mm[i]} mm, fits best`);
    b.onclick = async () => {
      try {
        const p = await api("/api/fit-test/pick", "POST", { scale: r.scale, number: i + 1 });
        await load();            // the clearance squares change; the page is drawn again, so show this again
        showFitTest(document.getElementById("out"), r, `Kept: ${NAMES[p.clearance]} at ${r.scale_label}${p.printer.name ? " for " + p.printer.name : ""}. A set with its own choice at this scale keeps it.`);
      } catch (e) { status.textContent = e.message; }
    };
    return b;
  });
  const bambu = el("button", { className: "btn small", type: "button", textContent: "Open in Bambu Studio" });
  bambu.onclick = async () => { try { await api("/api/fit-test/open-in-bambu", "POST", { scale: r.scale }); status.textContent = "Opening…"; } catch (e) { status.textContent = e.message; } };
  out.replaceChildren(el("div", { className: "panel summary" },
    el("h3", { textContent: `Fit test saved (${r.scale_label}): ${r.pieces.length} pieces, about ${r.filament_g} g and ${r.hours} h` }),
    ...(clearing.length ? [
      el("ol", { className: "fit-steps" }, ...r.clearances.map((c, i) => el("li", { textContent: `${NAMES[c]}, ${r.clearances_mm[i]} mm a wall` }))),
      el("p", { textContent: "Each number is cut into its piece (under the stud plate and the tube cap). Try stud plate N on tube cap N, and the pin, axle, bar, ball, mini figure pin, hip bar and neck post (printed once, real size) in every number. Pick the lowest number where they all fit:" }),
      el("div", { className: "fit-pick" }, ...picks)] : []),
    ...(clearing.length > 1 ? [el("details", { className: "fit-each" },
      el("summary", { textContent: "Or a number for each joint" }),
      el("p", { className: "muted", textContent: "When the joints fit best at different numbers, keep one for each: those joints are cut with their own, and everything else (gear teeth too) with the number for every joint." }),
      ...clearing.map(j => {
        const sel = el("select", { id: "fit-each-" + j, style: "width:auto" },
          ...r.clearances.map((c, i) => el("option", { value: i + 1, textContent: `${i + 1}: ${NAMES[c]}` })));
        const keep = el("button", { className: "btn small", type: "button", textContent: "Keep" });
        keep.setAttribute("aria-label", `Keep this number for ${JOINT_NAMES[j] || j}`);
        keep.onclick = async () => {
          try {
            const p = await api("/api/fit-test/pick", "POST", { scale: r.scale, number: Number(sel.value), joint: j });
            await load();
            showFitTest(document.getElementById("out"), r, `Kept: ${NAMES[p.clearance]} for ${(JOINT_NAMES[j] || j).toLowerCase()} at ${r.scale_label}.`);
          } catch (e) { status.textContent = e.message; }
        };
        return el("div", { className: "row fit-each-row" }, el("label", { htmlFor: "fit-each-" + j, textContent: JOINT_NAMES[j] || j, style: "min-width:9rem" }), sel, keep);
      }))] : []),
    ...(holds.length ? [el("h4", { textContent: "Pin hold" }),
      el("p", { textContent: `The numbered pins each stand a little more proud of their hole (cut with the pin clearance builds use now, ${r.hold_pin_mm} mm). Push each into the pin hold hole and pull it out 5 times, then bend it by hand. Keep the number that clicks in, won't fall out and didn't crack.` }),
      el("div", { className: "row fit-each-row" }, el("label", { htmlFor: "fit-hold", textContent: "Holds best", style: "min-width:9rem" }), holdSel, holdKeep)] : []),
    status,
    ...(r.warnings.length ? [alertBox("warn", "Check these", "", r.warnings)] : []),
    folderRow(r.file_3mf, { fit_test: r.scale }), el("div", {}, bambu)));
}

// The message after adding a set, with what the import could not match (nothing is dropped or guessed unsaid).
function importMsg(msg, text, report) {
  const notes = report || [];
  msg.replaceChildren(text, ...(notes.length ? [el("br"), `Check these (${notes.length}):`,
    el("ul", {}, ...notes.map(n => el("li", { textContent: n.line })))] : []));
}
