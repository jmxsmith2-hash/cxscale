// The Printer page: the printer and its bed, the fit tests it kept, and the stud emblem.
"use strict";

function printerPanel() {
  const pr = S.printer || { name: "", names: [], bed_mm: S.setup.bed_mm, ams_slots: S.setup.ams_slots, clearance_by_scale: {}, joint_clearance_by_scale: {} };
  const msg = el("p", { className: "muted", role: "status" });
  const pick = el("select", { id: "printer-pick" },
    ...(pr.name ? [] : [el("option", { value: "", textContent: "This printer (unnamed)" })]),
    ...pr.names.map(n => el("option", { value: n, textContent: n })),
    el("option", { value: "+new", textContent: "Add a printer…" }));
  pick.value = pr.name;
  const nameIn = el("input", { type: "text", id: "printer-name", placeholder: "H2D PETG", autocomplete: "off", maxLength: 40 });
  const newField = el("div", { className: "field", style: "display:none" }, el("label", { htmlFor: "printer-name", textContent: "Name it (printer and filament)" }), nameIn);
  const dims = pr.bed_mm.map((v, i) => el("input", { type: "number", min: 1, step: 1, value: v, id: "bed-" + i }));
  const models = pr.bambu_models || {};
  const model = el("select", { id: "printer-model" },
    el("option", { value: "", textContent: "Go by the bed" }),
    ...Object.keys(models).map(m => el("option", { value: m, textContent: "Bambu Lab " + m })));
  model.value = pr.bambu_model || "";
  const nozzle = el("select", { id: "printer-nozzle" },
    ...[0.2, 0.4, 0.6, 0.8].map(n => el("option", { value: String(n), textContent: n + " mm" + (n === 0.4 ? " (the usual one)" : "") })));
  nozzle.value = String(pr.nozzle_mm || 0.4);
  const modelNote = el("p", { className: "muted" });
  const noteModel = () => {
    const used = model.value || (pr.bambu_model ? "" : pr.bambu_model_used) || "P2S";
    const sizes = (pr.nozzles || {})[used] || [0.4];
    const n = Number(nozzle.value);
    modelNote.textContent = `Plates open in Bambu Studio with the ${used}'s printer, process and PLA presets` +
      (sizes.includes(n) ? ` for a ${n} mm nozzle.` : `; it has none for a ${n} mm nozzle, so they are the 0.4 mm ones.`) +
      (model.value ? "" : " A printer with two nozzles (H2D, H2C, X2D) isn't listed: it gets the P2S's, on its own bed.");
  };
  noteModel();
  model.onchange = () => { if (models[model.value]) models[model.value].forEach((v, i) => { dims[i].value = v; }); noteModel(); };
  nozzle.onchange = noteModel;
  const ams = el("input", { type: "number", min: 1, step: 1, value: pr.ams_slots, id: "printer-ams", "aria-describedby": "printer-ams-note" });
  const price = el("input", { type: "number", min: 0, step: 0.01, value: pr.spool_price || "", placeholder: "none", id: "spool-price" });
  const grams = el("input", { type: "number", min: 1, step: 1, value: pr.spool_g || 1000, id: "spool-g" });
  const cur = el("input", { type: "text", maxLength: 4, value: pr.currency || "$", id: "spool-cur", autocomplete: "off" });
  const save = el("button", { className: "btn primary", type: "button", textContent: "Save" });
  const remove = el("button", { className: "btn", type: "button", textContent: "Forget another printer…" });
  async function send(name) {
    const body = { name, bambu_model: model.value, nozzle_mm: Number(nozzle.value), bed_mm: dims.map(d => Number(d.value)), ams_slots: Number(ams.value),
      spool_price: Number(price.value || 0), spool_g: Number(grams.value), currency: cur.value.trim() || "$" };
    if (body.bed_mm.some(v => !(v > 0)) || !(body.ams_slots >= 1)) { msg.textContent = "The bed is in mm, more than 0, and the AMS holds 1 or more."; return; }
    if (!(body.spool_price >= 0) || !(body.spool_g > 0)) { msg.textContent = "A spool's price is 0 or more, and it holds more than 0 g."; return; }
    try {
      S.printer = await api("/api/printer", "PUT", body);
      unsaved.saved();
      await load();
      notice(`Saved ${name || "this printer"}: a ${body.bed_mm.map(mm).join(" × ")} mm bed, ${body.ams_slots} AMS slot${body.ams_slots === 1 ? "" : "s"}.`);
    }
    catch (e) { msg.textContent = e.message; }
  }
  let picked = pick.value;
  pick.onchange = async () => {
    if (pick.value === "+new") { newField.style.display = ""; nameIn.focus(); return; }
    if (unsaved.changed && !window.confirm(`Switch to ${pick.value || "this printer"}? The changes typed here for ${picked || "this printer"} aren't saved.`)) {
      pick.value = picked; return;
    }
    newField.style.display = "none";
    unsaved.saved();
    try { S.printer = await api("/api/printer", "PUT", { name: pick.value }); picked = pick.value; await load(); }
    catch (e) { msg.textContent = e.message; pick.value = picked; }
  };
  save.onclick = once(save, async () => {
    if (pick.value === "+new") { const n = nameIn.value.trim(); if (!n) { msg.textContent = "Give the new printer a name."; nameIn.focus(); return; } await send(n); }
    else await send(pr.name);
  });
  remove.onclick = async () => {
    const others = pr.names.filter(n => n !== pr.name);
    if (!others.length) { msg.textContent = "There is no other printer to forget."; return; }
    const which = el("select", { id: "forget-which" }, ...others.map(n => el("option", { value: n, textContent: n })));
    smallDialog("Forget a printer", `Its bed, AMS and the clearances its fit tests chose are forgotten. ${pr.name || "This printer"}, the one in use, stays.`,
      [dlgField("Printer", which)], "Forget it", async () => {
        S.printer = await api(`/api/printers/${encodeURIComponent(which.value)}`, "DELETE");
        const gone = which.value;
        await load();
        notice(`${gone} forgotten.`);
        return true;
      });
  };
  enterPresses(save, nameIn, ...dims, ams, price, grams, cur);
  const bedPic = el("span", {});
  bedPic.innerHTML = '<svg viewBox="0 0 80 56" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2"><path d="M10 40 40 52 70 40 40 28z"/><path d="M10 40V18L40 6l30 12v22" stroke-dasharray="3 3"/><path d="M40 28V6"/></svg>';
  const card = el("section", { className: "panel card", "aria-label": "Your printer" },
    cardTitle("printer", "Your printer", "Plates are packed for its bed; prints are fitted to its AMS."),
    el("div", { className: "printer-body" },
      el("div", { className: "field" }, el("label", { htmlFor: "printer-pick", textContent: "Printer and filament" }), pick),
      newField,
      el("div", { className: "field" }, el("label", { htmlFor: "printer-model", textContent: "Bambu Lab printer" }), model),
      el("div", { className: "field" }, el("label", { htmlFor: "printer-nozzle", textContent: "Nozzle" }), el("div", { style: "max-width:14rem" }, nozzle), modelNote),
      el("div", { className: "bed-pic" }, bedPic.firstChild,
        el("div", { className: "bed", style: "flex:1" }, ...dims.map((d, i) => el("div", { className: "field" },
          el("label", { htmlFor: d.id, textContent: ["Width, mm", "Depth, mm", "Height, mm"][i] }), d)))),
      el("div", { className: "field" }, el("label", { htmlFor: "printer-ams", textContent: "AMS slots" }), el("div", { style: "max-width:10rem" }, ams),
        el("p", { className: "muted", id: "printer-ams-note", textContent: "The colors your printer holds at once: 4 for one AMS, 8 for two, 1 with none." })),
      el("fieldset", { className: "spool" }, el("legend", { textContent: "Filament cost (optional)" }),
        el("div", { className: "spool-row" },
          el("div", { className: "field" }, el("label", { htmlFor: "spool-price", textContent: "A spool costs" }), price),
          el("div", { className: "field" }, el("label", { htmlFor: "spool-g", textContent: "It holds, g" }), grams),
          el("div", { className: "field cur" }, el("label", { htmlFor: "spool-cur", textContent: "Currency" }), cur)),
        el("p", { className: "muted", textContent: "With a price, builds and the tracker say what the filament costs. Leave it empty to show grams only." })),
      el("div", { className: "actions" }, save, pr.names.length > 1 ? remove : null),
      msg));
  const unsaved = watchUnsaved(card, "Your printer");
  return card;
}

function testedPanel() {
  const pr = S.printer || { clearance_by_scale: {}, joint_clearance_by_scale: {} };
  const perJoint = pr.joint_clearance_by_scale || {};
  const at = [...new Set([...Object.keys(pr.clearance_by_scale || {}), ...Object.keys(perJoint)])].sort((a, b) => parseFloat(a) - parseFloat(b));
  return el("section", { className: "panel card", "aria-label": "Fit tests kept" },
    cardTitle("test", "Fit tests kept", pr.name ? `What ${pr.name} fits best at each scale` : "What this printer fits best at each scale"),
    at.length ? el("ul", { className: "tested-list" }, ...at.map(k => el("li", {}, el("b", { className: "num", textContent: k }),
      el("span", { textContent: [pr.clearance_by_scale[k] ? `${NAMES[pr.clearance_by_scale[k]]} for every joint` : "",
        ...Object.entries(perJoint[k] || {}).map(([j, c]) => `${(((S.parts || []).find(p => p.name === j) || {}).label || j).toLowerCase()} ${c} mm`)].filter(Boolean).join("; ") }))))
      : el("p", { className: "lead", textContent: "None yet. Open a set, pick a scale and press Make a fit test: print it, try the joints, and press the number that fits best. Every build at that scale then uses it on this printer." }));
}

function emblemPanel() {
  const em = S.emblem || { on: false };
  const msg = el("p", { className: "muted", role: "status" });
  const pick = el("input", { type: "file", accept: ".svg,image/svg+xml", id: "emblem-file" });
  pick.onchange = async () => {
    const f = pick.files[0];
    if (!f) return;
    msg.textContent = "Checking…";
    try { S.emblem = await api("/api/emblem", "PUT", { svg: await f.text(), filename: f.name }); render(); }
    catch (e) { msg.textContent = e.message; }
  };
  const off = el("button", { className: "btn", type: "button", textContent: "Back to plain studs" });
  off.onclick = async () => {
    try { S.emblem = await api("/api/emblem", "PUT", { svg: null }); render(); }
    catch (e) { msg.textContent = e.message; }
  };
  return el("section", { className: "panel card", "aria-label": "Stud emblem" },
    cardTitle("star", "Stud emblem", "Engrave your own logo in every stud top"),
    el("div", { className: "row" }, el("span", { className: "pill " + (em.on ? "ok" : ""), textContent: em.on ? "on" : "off" }),
      em.on ? (em.from_scale <= 1 ? "On every stud" : `On studs from ${em.from_scale}x`) : "Plain studs"),
    el("div", { className: "field" }, el("label", { htmlFor: "emblem-file", textContent: em.on ? "Replace it with another SVG" : "Choose an SVG" }), pick),
    em.on ? el("div", {}, off) : null, msg);
}

// A phone alert when a long build finishes or stops, through ntfy: its app on the phone, a topic of your own.
function phonePanel() {
  const pr = S.printer || {};
  const msg = el("p", { className: "muted", role: "status" });
  const url = el("input", { id: "phone-url", type: "url", placeholder: "https://ntfy.sh/a-long-name-of-your-own", value: pr.phone_alert_url || "", spellcheck: false });
  const mins = el("input", { id: "phone-min", type: "number", min: 0, step: 1, value: pr.phone_alert_minutes ?? 5, style: "width:5rem" });
  async function save(test) {
    msg.textContent = test ? "Sending a test…" : "";
    try {
      const r = await api("/api/settings/phone", "PUT", { url: url.value.trim(), minutes: +mins.value, test });
      S.printer = r.printer;
      unsaved.saved();
      msg.textContent = !url.value.trim() ? "No alerts." : test ? "Saved, and a test was sent: it should be on your phone now." : "Saved.";
    } catch (e) { msg.textContent = e.message; }
  }
  const saveBtn = el("button", { className: "btn primary", type: "button", textContent: "Save" });
  saveBtn.onclick = once(saveBtn, () => save(false));
  const testBtn = el("button", { className: "btn", type: "button", textContent: "Save and send a test" });
  testBtn.onclick = once(testBtn, () => save(true));
  enterPresses(saveBtn, url, mins);
  const card = el("section", { className: "panel card", "aria-label": "Phone alert" },
    cardTitle("bell", "Phone alert", "When a long build finishes or stops"),
    el("p", { className: "note" }, "Install the ntfy app on your phone, subscribe to a topic with a long name only you know (anyone who knows it can read it), and put its address here. Only the build's name and how it ended are sent. ",
      el("a", { href: "https://ntfy.sh", target: "_blank", rel: "noopener", textContent: "ntfy.sh" })),
    el("div", { className: "field" }, el("label", { htmlFor: "phone-url", textContent: "Topic address" }), url),
    el("div", { className: "field" }, el("label", { htmlFor: "phone-min", textContent: "For builds of at least (minutes)" }), mins),
    el("div", { className: "actions" }, saveBtn, testBtn), msg);
  const unsaved = watchUnsaved(card, "Phone alert");
  return card;
}

// Back up your sets, settings, printers and tracker progress in one file, and put a backup back.
function backupPanel() {
  const msg = el("p", { className: "muted", role: "status" });
  const pick = el("input", { type: "file", accept: ".zip,application/zip", id: "restore-file" });
  const go = el("button", { className: "btn small", type: "button", textContent: "Restore it" });
  go.onclick = async () => {
    const f = pick.files[0];
    if (!f) { msg.textContent = "Choose a backup (.zip) first."; return; }
    if (go.disabled) return;
    go.disabled = true;
    msg.textContent = "Reading " + f.name + "…";
    const bytes = new Uint8Array(await f.arrayBuffer());
    let bin = "";
    for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    const data = btoa(bin);
    msg.textContent = "";
    try {
      const look = await api("/api/backup/restore", "POST", { data, dry_run: true });
      const what = `${look.sets.length} set${look.sets.length === 1 ? "" : "s"}, ${look.progress} tracker file${look.progress === 1 ? "" : "s"}${look.settings ? ", your printers and settings" : ""}`;
      if (!window.confirm(`Put back ${what} from the backup made ${look.made_at || "earlier"}? Sets with the same number and your settings are replaced; this computer's LDraw and Blender stay as they are.`)) { go.disabled = false; return; }
      await api("/api/backup/restore", "POST", { data });
      await load();
      notice(`Put back ${what}.` + (look.skipped.length ? ` Left out, as they can't be read: ${look.skipped.join(", ")}.` : ""));
    } catch (e) { msg.textContent = e.message; }
    go.disabled = false;
  };
  const get = el("a", { className: "btn small", href: "/api/backup", download: "" }, ico("download"), "Download a backup");
  return el("section", { className: "panel card", "aria-label": "Backup" },
    cardTitle("folder", "Backup", "Your sets, printers and progress in one file"),
    el("p", { className: "note", textContent: "Your sets, printers with their fit-tested clearances and spool prices, what you checked while printing, your emblem and mini figure photos. Not the builds: they are made again from these. Your Rebrickable key stays out of it." }),
    el("div", { className: "actions" }, get),
    el("div", { className: "field" }, el("label", { htmlFor: "restore-file", textContent: "Restore from a backup" }), pick),
    el("div", {}, go), msg);
}

// "Filament on hand": the grams you have of each color, so the tracker says which colors to buy before printing.
function filamentPanel() {
  const stock = Object.assign({}, (S.printer && S.printer.filament_on_hand) || {});
  const msg = el("p", { className: "muted", role: "status" });
  const body = el("tbody");
  const nice = c => c.replace(/-/g, " ");
  async function put(color, grams) {
    try {
      const r = await api("/api/filament", "PUT", { color, grams });
      Object.keys(stock).forEach(k => delete stock[k]);
      Object.assign(stock, r.filament_on_hand);
      if (S.printer) S.printer.filament_on_hand = r.filament_on_hand;
      msg.textContent = "";
      draw();
    } catch (e) { msg.textContent = e.message; }
  }
  function draw() {
    const rows = Object.entries(stock).map(([c, g]) => {
      const id = "fh-" + c;
      const grams = el("input", { type: "number", id, min: 0, step: 50, value: g, style: "width:7rem" });
      grams.setAttribute("aria-label", `Grams of ${nice(c)}`);
      grams.onchange = () => { const v = Number(grams.value); if (v >= 0) put(c, v); };
      const spool = el("button", { className: "btn small", type: "button", textContent: "+ spool", title: `Add a ${S.printer && S.printer.spool_g || 1000} g spool` });
      spool.onclick = () => put(c, Number(stock[c]) + Number((S.printer && S.printer.spool_g) || 1000));
      const drop = el("button", { className: "btn small ghost danger", type: "button", title: "Stop counting this color", style: "padding:.25rem .375rem" }, ico("close"));
      drop.setAttribute("aria-label", `Stop counting ${nice(c)}`);
      drop.onclick = () => put(c, null);
      return el("tr", {},
        el("td", { style: "text-transform:capitalize" }, el("span", { className: "swatch", style: "background:" + (COLORS[c] || COLORS.unknown) }), nice(c)),
        el("td", { style: "text-align:right" }, el("span", { className: "row", style: "justify-content:flex-end;flex-wrap:nowrap" }, grams, el("span", { className: "muted", textContent: "g" }), spool, drop)));
    });
    body.replaceChildren(...(rows.length ? rows : [el("tr", {}, el("td", { colSpan: 2, className: "muted", textContent: "No color counted yet." }))]));
  }
  const pick = el("select", { id: "fh-color", style: "width:auto" }, el("option", { value: "", textContent: "Choose a color" }),
    ...Object.keys(COLORS).filter(c => c !== "unknown").sort().map(c => el("option", { value: c, textContent: nice(c) })));
  pick.setAttribute("aria-label", "Color");
  const amount = el("input", { type: "number", id: "fh-grams", min: 0, step: 50, value: (S.printer && S.printer.spool_g) || 1000, style: "width:7rem" });
  amount.setAttribute("aria-label", "Grams");
  const add = el("button", { className: "btn small", type: "button" }, ico("plus"), "Add");
  add.onclick = () => {
    const v = Number(amount.value);
    if (!pick.value) { msg.textContent = "Choose the color first."; pick.focus(); return; }
    if (!(v > 0)) { msg.textContent = "Give the grams to add, more than 0."; amount.focus(); return; }
    put(pick.value, (stock[pick.value] || 0) + v);
  };
  enterPresses(add, amount);
  draw();
  return el("section", { className: "panel card", "aria-label": "Filament on hand" },
    cardTitle("spool", "Filament on hand", "What you have, so the tracker says what to buy"),
    el("div", { className: "tablewrap" }, el("table", {}, body)),
    el("div", { className: "row" }, pick, amount, el("span", { className: "muted", textContent: "g" }), add),
    el("p", { className: "note", textContent: "The tracker compares each color still to print with what you have here." }),
    msg);
}
