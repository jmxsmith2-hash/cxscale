// The set as a 3D model (#model): every piece where the model file puts it (a parts list laid out on a tray), in
// the set's colours now, the pieces off the printer solid and the rest see-through, beside things you know the size
// of. The drawing is viewer.js's modelView.
"use strict";

const COMPARE = [["set1x", "The set at 1x"], ["brick", "2×4 brick"], ["figure", "Mini figure"], ["can", "Soda can"],
  ["card", "Bank card"], ["ruler", "30 cm ruler"]];
const UNPRINTED = [["ghost", "See-through"], ["solid", "Solid, like the rest"], ["hide", "Hidden"]];
const ARRANGE = [["packed", "Packed into a block"], ["tray", "Laid out in rows"]];

// the model's stickers, kept to be printed on their pieces (a parts list has the sheet, not each sticker)
function stuckOn(r) { return r.stickers ? `Its ${r.stickers} sticker${r.stickers === 1 ? "" : "s"} will be printed on the pieces they're stuck to.` : ""; }

// hidden, also where the element's class gives it a display of its own
function showIf(e, on) { e.hidden = !on; e.style.display = on ? "" : "none"; }

function modelPrefs() {
  const kept = (recall("modelCompare") ?? "set1x,brick,figure").split(",").filter(k => COMPARE.some(c => c[0] === k));
  const unprinted = UNPRINTED.some(u => u[0] === recall("modelUnprinted")) ? recall("modelUnprinted") : "ghost";
  const arrange = ARRANGE.some(u => u[0] === recall("modelArrange")) ? recall("modelArrange") : "packed";
  return { compare: new Set(kept), unprinted, arrange };
}

function modelPage(main) {
  const s = curSet();
  if (!s) { location.hash = "sets"; return; }
  const prefs = modelPrefs();
  let at = scale, clearance = null, mv = null, focus = "", step = Infinity;

  const scaleSel = el("select", { id: "model-scale" }, ...S.scales.map(x => el("option", { value: x.value, textContent: x.label })));
  scaleSel.value = String(at);
  const buildSel = el("select", { id: "model-build" });
  const buildField = el("div", { className: "field" }, el("label", { htmlFor: "model-build", textContent: "Printed from" }), buildSel);
  showIf(buildField, false);
  const unprintedSel = el("select", { id: "model-unprinted" }, ...UNPRINTED.map(([v, t]) => el("option", { value: v, textContent: t })));
  unprintedSel.value = prefs.unprinted;
  const arrangeSel = el("select", { id: "model-arrange" }, ...ARRANGE.map(([v, t]) => el("option", { value: v, textContent: t })));
  arrangeSel.value = prefs.arrange;
  const arrangeField = el("div", { className: "field" }, el("label", { htmlFor: "model-arrange", textContent: "Pieces with no place" }), arrangeSel);
  showIf(arrangeField, false);
  // a parts list doesn't say where its pieces go: its model file does
  const placeFile = el("input", { type: "file", id: "model-file", accept: ".ldr,.mpd,.io", style: "display:none" });
  const placeBtn = el("button", { className: "btn small primary", type: "button", title: "The set's model as an .ldr, .mpd or Studio .io: each piece then goes where it does in the real model" }, ico("cube"), "Use its model file…");
  const forgetBtn = el("button", { className: "btn small", type: "button" }, "Forget the model file");
  const findBtn = el("button", { className: "btn small", type: "button", title: "Look the set up in the LDraw library's official models and put its pieces where that has them" }, "Find its model…");
  showIf(placeBtn, false); showIf(forgetBtn, false); showIf(findBtn, false);
  findBtn.onclick = () => {
    const m = `${s.id} ${s.name}`.match(/(?<!\d)(\d{3,7})(-\d{1,3})?(?!\d)/);
    const num = el("input", { type: "text", id: "find-num", autocomplete: "off", placeholder: "10019-1", value: m ? m[1] + (m[2] || "-1") : "" });
    takesSetLinks(num);
    smallDialog("Find its model", `Look for ${s.name}'s model in this computer's LDraw folders (BrickLink Studio's too), then in the LDraw library's official models (library.ldraw.org: only the set number is sent).`,
      [dlgField("Set number", num)], "Find it", async msg => {
        if (!num.value.trim()) { msg.textContent = "Give the set's number, like 10019-1."; return false; }
        msg.textContent = "Looking it up…";
        try {
          const r = await api(`/api/sets/${encodeURIComponent(s.id)}/placed/find`, "POST", { number: num.value.trim() });
          const n = (k, one) => `${r[k]} piece${r[k] === 1 ? "" : "s"} ${one}`;
          const where = r.found.where === "computer" ? "on this computer" : "in the LDraw library";
          notice([`Found ${r.found.number} ${r.found.name} ${where}: ${n("pieces", "put where it has them")}.`,
            r.left ? `${n("left", "it doesn't have")} are beside it.` : "", stuckOn(r)].filter(Boolean).join(" "));
          show();
          return true;
        } catch (e) {
          if (e.status === 404) throw new Error(e.message.replace(/\.$/, "") + ". Not every set has one: BrickLink Studio's gallery may, or build it in Studio, then Use its model file.");
          throw e;
        }
      });
  };
  placeBtn.onclick = () => placeFile.click();
  placeFile.onchange = async () => {
    const f = placeFile.files[0];
    placeFile.value = "";
    if (!f) return;
    try {
      const r = await api(`/api/sets/${encodeURIComponent(s.id)}/placed`, "POST", await fileBody(f));
      const n = (k, one) => `${r[k]} piece${r[k] === 1 ? "" : "s"} ${one}`;
      notice([`${n("pieces", "put where the model has them")}.`, r.left ? `${n("left", "it doesn't have")} are beside it.` : "",
        r.dropped ? `${n("dropped", "of the model")} aren't in the set and are left out.` : "", stuckOn(r)].filter(Boolean).join(" "));
      show();
    } catch (e) { toast("Couldn't use that model: " + e.message); }
  };
  forgetBtn.onclick = async () => {
    try { await api(`/api/sets/${encodeURIComponent(s.id)}/placed`, "DELETE"); notice("The model file is forgotten."); show(); }
    catch (e) { toast(e.message); }
  };
  const stepIn = el("input", { type: "range", id: "model-step", min: 1, max: 1, step: 1, value: 1, style: "min-width:12rem" });
  const stepOut = el("span", { className: "muted num", "aria-live": "polite" });
  const stepField = el("div", { className: "field" }, el("label", { htmlFor: "model-step" }, "Building step ", stepOut), stepIn);
  showIf(stepField, false);
  const resetBtn = el("button", { className: "btn small", type: "button", disabled: true }, ico("rotate"), "Reset view");
  const recolourBtn = el("button", { className: "btn small", type: "button", title: "Print one of the set's colours in another: the model shows it at once" }, "Recolour…");
  recolourBtn.onclick = async () => {
    try { recolorDialog(s, (await api(`/api/sets/${encodeURIComponent(s.id)}/parts`)).parts, focus || null); }
    catch (e) { toast(e.message); }
  };

  const chips = el("div", { className: "colour-chips", role: "group" });
  chips.setAttribute("aria-label", "Show beside the model");
  function drawChips() {
    chips.replaceChildren(...COMPARE.filter(([k]) => !(k === "set1x" && at === 1)).map(([k, t]) => {
      const b = el("button", { type: "button", className: "colour-chip", textContent: t, style: "text-transform:none" });
      b.setAttribute("aria-pressed", String(prefs.compare.has(k)));
      b.onclick = () => {
        if (prefs.compare.has(k)) prefs.compare.delete(k); else prefs.compare.add(k);
        remember("modelCompare", [...prefs.compare].join(","));
        drawChips();
        if (mv) mv.view.update({ compare: new Set(prefs.compare) });
      };
      return b;
    }));
  }
  drawChips();

  const hint = el("span", { className: "view-hint" }, ico("rotate"), "Drag to turn");
  const box = el("div", { className: "hero-view", id: "model-view", role: "img", "aria-label": `${s.name} in 3D`, style: "height:min(68vh, 44rem)" }, hint);
  const status = el("div", { className: "vd-msg", textContent: "Loading the model…" });
  box.append(status);
  const legend = el("div", { className: "legend", "aria-live": "polite" });
  const picked = el("p", { className: "note", "aria-live": "polite", textContent: "Click a piece to see what it is. Double-click to look closer there." });
  const colours = el("div", { className: "colour-chips", role: "group" });
  colours.setAttribute("aria-label", "Pick out one colour");
  const source = el("p", { className: "note" });

  main.replaceChildren(el("div", { className: "wrap" },
    el("div", { className: "page-head" },
      el("span", { className: "page-kicker", textContent: s.name === s.id ? "Set · 3D model" : `Set ${s.id} · 3D model` }),
      el("h1", { textContent: s.name }),
      el("p", { textContent: "The set put together at the scale you pick, beside things you know the size of. Pieces you've printed are solid; the rest are see-through until they come off the printer. Recolour a part and it shows here." }),
      el("div", { className: "row" }, el("a", { className: "btn small", href: "#sets" }, "Back to the set"), recolourBtn, placeBtn, findBtn, forgetBtn, placeFile)),
    el("section", { className: "panel card", "aria-label": "3D model" },
      cardTitle("cube", "The model in 3D", "Drag to turn · right-drag or shift-drag to move · scroll or pinch to zoom · arrow keys turn it"),
      el("div", { className: "parts-tools" },
        el("div", { className: "field" }, el("label", { htmlFor: "model-scale", textContent: "Scale" }), scaleSel),
        buildField,
        el("div", { className: "field" }, el("label", { htmlFor: "model-unprinted", textContent: "Not printed yet" }), unprintedSel),
        arrangeField,
        stepField,
        resetBtn),
      el("div", { className: "field" }, el("label", { textContent: "Beside it" }), chips),
      box, legend, picked,
      el("div", { className: "field" }, el("label", { textContent: "Colours (click one to pick it out)" }), colours),
      source)));

  const niceC = c => c.replace(/-/g, " ");
  function pickedText(p) {
    if (!p) { picked.textContent = "Click a piece to see what it is. Double-click to look closer there."; return; }
    const name = mv && mv.data.names[p.part];
    picked.replaceChildren(el("span", { className: "swatch", style: "background:" + p.hex }),
      `${p.part}${name ? " " + name : ""} · ${niceC(p.color)} · ${p.printed ? "printed" : "not printed yet"}` +
      (mv && mv.data.steps && p.step < mv.data.steps ? ` · step ${p.step + 1}` : mv && mv.data.steps ? " · not in the building steps" : ""));
  }

  function describe(d) {
    const total = d.pieces.length;
    const sq = mv ? mv.view.gridStep() : 10;
    legend.replaceChildren(...[
      el("span", {}, el("i", { style: "background:var(--ink)" }), `Printed: ${d.printed} of ${total} piece${total === 1 ? "" : "s"}`),
      el("span", {}, el("i", { style: "border:1.5px dashed var(--muted)" }), `Not printed yet: ${total - d.printed}`),
      el("span", { className: "num", textContent: `Floor grid: ${sq >= 10 ? sq / 10 + " cm" : sq + " mm"} squares` }),
      d.missing.length ? el("span", { className: "tag warn", textContent: `${d.missing.length} part${d.missing.length === 1 ? "" : "s"} not in LDraw (not drawn)` }) : null].filter(Boolean));
    source.textContent = !d.build ? `There's no build at ${d.scale_label} yet, so nothing shows as printed. Build it, then tick plates off in Track printing.`
      : !d.tracked ? `From the build ${d.build}: nothing is ticked off in Track printing yet.`
      : `What's printed comes from Track printing for the build ${d.build}.`;
    const loose = d.loose ? ` ${d.loose} piece${d.loose === 1 ? "" : "s"} it doesn't place ${d.loose === 1 ? "is" : "are"} beside it.` : "";
    const how = "Find its model looks it up in the LDraw library's official models; or Use its model file (.ldr, .mpd or Studio .io, from BrickLink Studio, say; or drop it here) to see it put together.";
    source.textContent += d.layout === "placed" ? " Where each piece goes comes from the model file you put with the set." + loose
      : d.layout === "model" ? loose
      : d.layout === "packed" ? " A parts list doesn't say where each piece goes, so they're packed into one block as big as they take up: the right size, not the model's shape. " + how
      : " A parts list doesn't say where each piece goes, so they're laid out in rows. " + how;
    const count = {};
    d.pieces.forEach(p => { count[p.color] = (count[p.color] || 0) + 1; });
    colours.replaceChildren(...Object.keys(count).sort((a, b) => count[b] - count[a] || a.localeCompare(b)).map(c => {
      const hex = (d.pieces.find(p => p.color === c) || {}).hex;
      const b = el("button", { type: "button", className: "colour-chip" },
        el("span", { className: "swatch", style: "background:" + hex }), niceC(c), el("b", { className: "num", textContent: String(count[c]) }));
      b.setAttribute("aria-pressed", String(focus === c));
      b.onclick = () => { focus = focus === c ? "" : c; describe(d); if (mv) mv.view.update({ focus }); };
      return b;
    }));
  }

  async function show() {
    const want = at;
    showIf(status, true);
    status.textContent = "Loading the model…";
    resetBtn.disabled = true;
    const list = (await loadBuilds(s.id)).filter(b => b.scale === at);
    const tones = [...new Set(list.map(b => b.clearance))];
    if (!tones.includes(clearance)) clearance = tones.includes(s.grid[lab(at)]) ? s.grid[lab(at)] : tones[0] || null;
    buildSel.replaceChildren(...tones.map(t => el("option", { value: t, textContent: `${NAMES[t] || t} clearance` })));
    if (clearance) buildSel.value = clearance;
    showIf(buildField, tones.length > 1);
    let d;
    try {
      const q = new URLSearchParams({ scale: at, arrange: arrangeSel.value });
      if (clearance) q.set("clearance", clearance);
      d = await api(`/api/sets/${encodeURIComponent(s.id)}/model?${q}`);
    } catch (e) { status.textContent = "Couldn't make the model: " + e.message; return; }
    if (!box.isConnected || at !== want) return;
    showIf(placeBtn, d.layout === "packed" || d.layout === "tray");
    placeFile.dataset.takes = placeBtn.hidden ? "" : "1";       // a model file dropped on the window is this set's
    showIf(findBtn, d.layout === "packed" || d.layout === "tray");
    showIf(forgetBtn, d.layout === "placed");
    showIf(arrangeField, d.layout !== "model" && d.layout !== "placed" || d.loose > 0);
    if (!d.pieces.length) { status.textContent = "None of this set's parts are in your LDraw library, so there's nothing to draw."; describe(d); return; }
    const top = d.steps + (d.pieces.some(p => p.step >= d.steps) ? 1 : 0);
    showIf(stepField, d.steps > 0);
    stepIn.max = top;
    stepIn.value = Math.min(step, top);
    const stepText = () => { stepOut.textContent = +stepIn.value >= top ? "(all)" : `${stepIn.value} of ${d.steps}`; };
    stepText();
    let v;
    try { v = await viewer(); } catch (e) { status.textContent = "Couldn't load the 3D view: " + e.message; return; }
    if (!box.isConnected || at !== want) return;
    for (const old of box.querySelectorAll("canvas, .view-label")) old.remove();
    let view;
    try {
      view = v.modelView(box, d, {
        colors: COLORS,
        onProgress: (n, of) => { status.textContent = `Loading the parts… ${n} of ${of}`; },
        onPick: pickedText,
      });
    } catch (e) { status.textContent = "This computer can't draw 3D here (no WebGL): " + e.message; describe(d); return; }
    mv = { view, data: d };
    view.update({ unprinted: unprintedSel.value, compare: new Set(prefs.compare), focus, step: d.steps && +stepIn.value < top ? +stepIn.value : Infinity });
    describe(d);
    pickedText(null);
    await view.ready;
    if (!box.isConnected || mv.view !== view) return;
    showIf(status, false);
    resetBtn.disabled = false;
    describe(d);
    stepIn.oninput = () => { step = +stepIn.value; stepText(); view.update({ step: +stepIn.value >= top ? Infinity : +stepIn.value }); };
    box.setAttribute("aria-label", `${s.name} at ${d.scale_label} in 3D: ${d.printed} of ${d.pieces.length} pieces printed`);
  }
  scaleSel.onchange = () => { at = parseFloat(scaleSel.value); drawChips(); show(); };
  buildSel.onchange = () => { clearance = buildSel.value; show(); };
  unprintedSel.onchange = () => { remember("modelUnprinted", unprintedSel.value); if (mv) mv.view.update({ unprinted: unprintedSel.value }); };
  arrangeSel.onchange = () => { remember("modelArrange", arrangeSel.value); show(); };
  resetBtn.onclick = () => { if (mv) mv.view.reset(); };
  show();
}
