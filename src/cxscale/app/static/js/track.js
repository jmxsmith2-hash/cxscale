// Tracking printing: plates checked off, failed pieces, reprints and sharing between printers.
"use strict";

async function trackPanel(box, ref) {
  const q = `set=${encodeURIComponent(ref.set)}&scale=${ref.scale}&clearance=${ref.clearance}`;
  let v;
  try { v = await api("/api/progress?" + q); }
  catch (e) { box.replaceChildren(alertBox("warn", "Nothing to track yet", e.message)); return; }
  const status = el("p", { className: "muted", role: "status" });
  // One change at a time, in the order made (checking plates quickly can't show an older answer last); the tracker
  // is drawn again after each, with the focus back where it was. A change that fails is undone on screen too.
  let queue = Promise.resolve();
  // Shift-clicking a plate checks (or unchecks) every plate from the one checked before to this one, as in a file list.
  let lastPlate = null, shifted = false;
  function act(fn) {
    queue = queue.then(async () => {
      const focused = document.activeElement && box.contains(document.activeElement) ? document.activeElement.id : "";
      try { const r = await fn(); draw(r.progress || r, r); status.textContent = ""; }
      catch (e) { draw(v); status.textContent = e.message; }
      const again = focused && document.getElementById(focused);
      if (again) again.focus({ preventScroll: true });
    });
    return queue;
  }
  function draw(nv, extra) {
    v = nv;
    notePrinting(ref.set, v);
    const done = v.plates.length - v.plates_left;
    const pct = v.pieces_on_plates ? Math.round(100 * v.pieces_printed / v.pieces_on_plates) : 0;
    const meter = el("div", { className: "meter", role: "progressbar" }, el("div", { style: `width:${pct}%` }));
    meter.setAttribute("aria-valuemin", "0"); meter.setAttribute("aria-valuemax", String(v.pieces_on_plates)); meter.setAttribute("aria-valuenow", String(v.pieces_printed));
    meter.setAttribute("aria-label", "Pieces printed");
    const rows = v.plates.map(pl => {
      const id = `tp-${pl.number}`;
      const cb = el("input", { type: "checkbox", id, checked: pl.done });
      cb.onclick = e => { shifted = e.shiftKey; };
      cb.onkeydown = e => { if (e.key === " ") shifted = e.shiftKey; };
      cb.onchange = () => {
        const want = cb.checked, from = lastPlate, range = shifted && from !== null && from !== pl.number;
        lastPlate = pl.number; shifted = false;
        const nums = range ? v.plates.map(x => x.number).filter(n => n >= Math.min(from, pl.number) && n <= Math.max(from, pl.number)) : [pl.number];
        const change = v.plates.filter(x => nums.includes(x.number) && (x.number === pl.number || x.done !== want));
        let last = null;
        change.forEach(x => { last = act(() => api("/api/progress/plate", "PUT", { ...ref, number: x.number, done: want })); });
        if (change.length > 1) last.then(() => { if (!status.textContent) status.textContent = `${want ? "Checked" : "Unchecked"} plates ${Math.min(from, pl.number)} to ${Math.max(from, pl.number)}.`; });
      };
      const failBtn = el("button", { className: "btn small", type: "button", textContent: "A piece failed…", disabled: !pl.done });
      if (!pl.done) failBtn.title = "Check the plate first";
      const form = el("div", { className: "fail-form", style: "display:none" });
      failBtn.onclick = () => {
        const partSel = el("select", { id: `fp-${pl.number}` }, ...pl.parts.map((p, n) => el("option", { value: String(n), textContent: `${p.id} ${p.name}${p.color ? " (" + p.color.replace(/-/g, " ") + ")" : ""}${p.piece ? ", " + p.piece : ""}` })));
        const count = el("input", { type: "number", min: 1, step: 1, value: 1, id: `fc-${pl.number}` });
        const go = el("button", { className: "btn small", type: "button", textContent: "Put on the reprint list" });
        go.onclick = once(go, async () => {
          const p = pl.parts[Number(partSel.value)], n = Number(count.value);
          if (!(n >= 1)) { status.textContent = "How many failed: 1 or more."; count.focus(); return; }
          await act(() => api("/api/progress/failed", "POST", { ...ref, id: p.id, color: p.color || pl.color, piece: p.piece || "", count: n }));
        });
        enterPresses(go, count);
        form.replaceChildren(el("div", { className: "field" }, el("label", { htmlFor: partSel.id, textContent: "Which piece" }), partSel),
          el("div", { className: "field" }, el("label", { htmlFor: count.id, textContent: "How many" }), count), go);
        form.style.display = ""; partSel.focus();
      };
      return el("div", { className: "track-row" + (pl.done ? " done" : "") },
        el("label", { htmlFor: id }, cb, `Plate ${pl.number}`),
        el("span", { className: "what" }, ...plateColors(pl).map(c => el("span", { className: "swatch", title: c.replace(/-/g, " "), style: "background:" + (COLORS[c] || COLORS.unknown) })),
          `${plateColors(pl).length > 1 ? plateColors(pl).length + " colors" : pl.color.replace(/-/g, " ")}${pl.material === "TPU" ? " TPU" : ""}, ${pl.pieces} piece${pl.pieces === 1 ? "" : "s"}${(pl.steps || []).length ? ", " + stepsText(pl.step_labels && pl.step_labels.length ? pl.step_labels : pl.steps) : ""}${pl.by_object ? ", by object" : ""}`),
        el("span", { className: "muted", textContent: `${pl.file}, plate ${pl.file_plate}` }), failBtn, form);
    });
    const reprintBox = [];
    if (v.failed.length) {
      const make = el("button", { className: "btn small", type: "button", textContent: "Make the reprint file" });
      make.onclick = once(make, () => act(() => api("/api/progress/reprint", "POST", ref)));
      const doneBtn = el("button", { className: "btn small", type: "button", textContent: "The reprint came out fine" });
      doneBtn.onclick = once(doneBtn, () => act(() => api("/api/progress/reprinted", "POST", ref)));
      const own = (extra && extra.own_files) || [];
      reprintBox.push(el("div", { className: "alert warn" },
        el("h3", { textContent: "To print again" }),
        el("ul", {}, ...v.failed.map(f => el("li", { textContent: `${f.count} × ${f.id} ${f.name} (${f.color.replace(/-/g, " ")})` }))),
        own.length ? el("p", { textContent: "These have a print, so print their own file instead: " + own.join(", ") }) : null,
        v.reprint_file ? el("div", { className: "folder" }, el("span", { className: "path", textContent: v.reprint_file }),
          S && S.setup && S.setup.bambu_studio ? bambuButton({ set_id: ref.set, scale: ref.scale, clearance: ref.clearance }, "reprint.3mf") : null) : null,
        el("div", { className: "actions" }, make, doneBtn)));
    }
    const reset = el("button", { className: "btn small", type: "button", textContent: "Start again" });
    reset.onclick = () => { if (window.confirm("Forget every checked plate and the reprint list for this build?")) act(() => api("/api/progress?" + q, "DELETE")); };
    box.replaceChildren(el("section", { className: "panel tracker", "aria-label": "Printing progress" },
      cardTitle("track", "Printing", `${done} of ${v.plates.length} plates done`),
      meter,
      el("p", {}, el("b", { className: "num", textContent: v.pieces_printed }), ` of ${v.pieces_on_plates} pieces printed. Left: `,
        el("b", { className: "num", textContent: v.pieces_left }), " pieces, about ", el("b", { className: "num", textContent: v.filament_g_left + " g" }),
        v.cost_left != null ? ` (${v.currency}${v.cost_left.toFixed(2)})` : "",
        " and ", el("b", { className: "num", textContent: v.hours_left + " h" }), "."),
      v.hours_left > 0 ? finishLine(v.hours_left) : null,
      nextLine(v, lastPlate),
      v.colors_left && v.colors_left.length ? el("div", {},
        el("p", { className: "muted", textContent: "Still to load in the AMS:" }),
        el("ul", { className: "left-colors measure" }, ...v.colors_left.map(c => el("li", {},
          el("span", { className: "swatch", style: "background:" + (c.hex || COLORS[c.color] || COLORS.unknown) }),
          `${c.color.replace(/-/g, " ")}${c.material === "TPU" ? " TPU (from the spool holder, not the AMS)" : ""}: ${c.grams} g${c.cost != null ? ` (${v.currency}${c.cost.toFixed(2)})` : ""}, ${c.pieces} piece${c.pieces === 1 ? "" : "s"}, ${c.plates} plate${c.plates === 1 ? "" : "s"}`,
          c.on_hand == null ? null : c.short_g > 0
            ? el("span", { className: "tag warn", style: "margin-left:.375rem", textContent: `have ${c.on_hand} g: buy ${c.spools_to_buy} spool${c.spools_to_buy === 1 ? "" : "s"}` })
            : el("span", { className: "tag ok", style: "margin-left:.375rem", textContent: `have ${c.on_hand} g` })))),
        v.colors_left.some(c => c.on_hand == null) ? el("p", { className: "note", textContent: "Say what you have of each color under Filament on hand on the Printer page, and this says what to buy." }) : null) : null,
      el("p", { className: "muted", textContent: "Check a plate as it comes off the printer (Shift-click checks every plate since the last one). If a piece came out wrong, say which and it goes on a reprint list: print just those, not the whole plate. It is kept if you build again." }),
      ...reprintBox,
      v.plates_left > 1 ? sharePanel(ref) : null,
      ...rows,
      v.too_big.length ? el("p", { className: "muted", textContent: "Too big for the plates, printed from their own files: " + v.too_big.map(t => `${t.count} × ${t.file}`).join(", ") }) : null,
      el("div", { className: "actions" }, reset), status));
  }
  draw(v);
}

// Which plate to print next. With plates in step order, the next in that order (the model goes together as they
// come off); else the one that needs the fewest colors the plate just checked didn't have, so the AMS changes least
// (the lower number first when they tie). ``after``: the plate checked last, else the highest checked.
function nextPlate(v, after) {
  const left = v.plates.filter(p => !p.done).sort((a, b) => a.number - b.number);
  if (!left.length) return null;
  if (v.plates.some(p => (p.steps || []).length)) return { pl: left[0], why: "steps" };
  const ref = v.plates.find(p => p.number === after && p.done) || v.plates.filter(p => p.done).sort((a, b) => b.number - a.number)[0];
  if (!ref) return { pl: left[0], why: "first" };
  const have = new Set(plateColors(ref));
  const fresh = p => plateColors(p).filter(c => !have.has(c));
  const pl = left.slice().sort((a, b) => fresh(a).length - fresh(b).length || a.number - b.number)[0];
  return { pl, ref, fresh: fresh(pl), why: left.length === 1 ? "last" : "colors", left: left.length };
}
function nextLine(v, after) {
  const nx = nextPlate(v, after);
  if (!nx) return null;
  const n = nx.pl.number, nice = c => c.replace(/-/g, " ");
  const show = el("button", { className: "btn small ghost", type: "button", textContent: "Show it" });
  show.onclick = () => {
    const cb = document.getElementById(`tp-${n}`);
    if (cb) { cb.closest(".track-row").scrollIntoView({ behavior: glide(), block: "center" }); cb.focus({ preventScroll: true }); }
  };
  const why = nx.why === "steps" ? ", the next in step order, so the model goes together as the plates come off."
    : nx.why === "first" ? ", to start with."
    : nx.why === "last" ? `, the last one${nx.fresh.length ? `: load ${nx.fresh.map(nice).join(", ")} for it` : ", on the filament already in"}.`
    : !nx.fresh.length ? `: the same filament as plate ${nx.ref.number}, so nothing to change in the AMS.`
    : `: after plate ${nx.ref.number} it needs only ${nx.fresh.map(nice).join(", ")} loaded, the fewest changes of the ${nx.left} plates left.`;
  return el("p", { className: "next-plate row" }, el("span", {}, el("b", { textContent: `Next: plate ${n}` }), why), show);
}

// "At 8 h of printing a day, done about Tue 3 Dec": when the plates left are done, at the hours a day you print
// (kept for next time).
function finishLine(hours) {
  const per = el("select", { id: "per-day", style: "width:auto;display:inline-block" },
    ...[4, 8, 12, 16, 20, 24].map(h => el("option", { value: String(h), textContent: `${h} h` })));
  per.setAttribute("aria-label", "Hours of printing a day");
  per.value = ["4", "8", "12", "16", "20", "24"].includes(recall("perDay")) ? recall("perDay") : "8";
  const when = el("b", { className: "num" });
  const show = () => {
    const days = Math.ceil(hours / Number(per.value));
    const date = new Date(Date.now() + Math.max(0, days - 1) * 86400000);
    when.textContent = days <= 1 ? "today" : date.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });
    when.title = `${days} day${days === 1 ? "" : "s"} of printing`;
  };
  per.onchange = () => { remember("perDay", per.value); show(); };
  show();
  return el("p", { className: "muted" }, "At ", per, " of printing a day, done about ", when, ".");
}

// Deal the plates still to print between printers: the named ones checked here, or a number like this one.
function sharePanel(ref) {
  const pr = S.printer || { name: "", names: [] };
  const named = pr.names || [];
  const out = el("div", { className: "share-out" });
  const msg = el("p", { className: "muted", role: "status" });
  const boxes = named.map((n, i) => el("input", { type: "checkbox", id: `sh-${i}`, value: n, checked: true }));
  const count = el("input", { type: "number", min: 2, max: 50, step: 1, value: 2, id: "sh-count" });
  const useNamed = named.length > 1;
  const go = el("button", { className: "btn small", type: "button", textContent: "Share the plates left" });
  enterPresses(go, count);
  go.onclick = once(go, async () => {
    const body = { ...ref };
    if (useNamed) {
      body.printers = boxes.filter(b => b.checked).map(b => b.value);
      if (!body.printers.length) { msg.textContent = "Check at least one printer."; return; }
    } else {
      body.count = Number(count.value);
      if (!(body.count >= 1 && body.count <= 50)) { msg.textContent = "Share between 1 and 50 printers."; return; }
    }
    msg.textContent = "";
    try {
      const s = await api("/api/progress/share", "POST", body);
      out.replaceChildren(
        el("p", {}, "Done in about ", el("b", { className: "num", textContent: s.hours + " h" }),
          ` on ${s.printers.length} printer${s.printers.length === 1 ? "" : "s"}, instead of about `,
          el("b", { className: "num", textContent: s.hours_alone + " h" }), " on one."),
        el("div", { className: "share-grid" }, ...s.printers.map(p => el("div", { className: "share-card" },
          el("h4", { textContent: p.name }),
          el("p", { className: "muted", textContent: `${p.plates.length} plate${p.plates.length === 1 ? "" : "s"}, about ${p.hours} h and ${p.grams} g${money(p.grams) ? " (" + money(p.grams) + ")" : ""}` }),
          el("div", { className: "measure" }, ...p.colors.map(c => el("span", {},      // ("black TPU": a TPU spool)
            el("span", { className: "swatch", style: "background:" + (COLORS[c.replace(/ TPU$/, "")] || COLORS.unknown) }), c.replace(/-/g, " ")))),
          el("ol", {}, ...p.plates.map(x => el("li", { textContent: `Plate ${x.number}: ${x.file}, plate ${x.file_plate} (${x.hours} h)` })))))),
        ...s.left_out.map(w => el("p", { className: "muted", textContent: "Left out: " + w })));
    } catch (e) { msg.textContent = e.message; }
  });
  return el("details", { className: "share" },
    el("summary", {}, "Share between printers"),
    el("p", { className: "muted", textContent: "The plates not yet checked are dealt out so the last printer finishes as soon as it can. Each printer keeps to as few spools as it can. Share again whenever you like." }),
    useNamed
      ? el("fieldset", { className: "share-pick" }, el("legend", { textContent: "Printers" }),
          ...boxes.map(b => el("label", { htmlFor: b.id }, b, b.value)))
      : el("div", { className: "field", style: "max-width:14rem" },
          el("label", { htmlFor: "sh-count", textContent: "Printers like this one" }), count),
    el("div", { className: "actions" }, go), msg, out);
}

let ldrawJob = null;
const solidsOffered = () => recall("solidsOffer") !== "no";
const mb = n => (n / 1e6).toFixed(n < 1e7 ? 1 : 0);
