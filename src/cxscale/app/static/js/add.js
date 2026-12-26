// Adding a set, by its number or from a file, or by combining sets.
"use strict";

// After a set is added the page is drawn again (the list of sets changed): say what was added, and what the import
// couldn't match, on the new page.
function afterLoad(id, text, report) {
  const box = document.getElementById(id);
  if (box) importMsg(box, text, report);
  else notice(text);
}

// POST a new set; when one with the same id is there already, ask before it takes that set's place.
async function addSet(path, body) {
  try { return await api(path, "POST", body); }
  catch (e) {
    if (e.status !== 409) throw e;
    if (!window.confirm(e.message)) throw new Error("Not added: the set that is there stays. Give this one another set number to keep both.");
    return api(path, "POST", Object.assign({}, body, { replace: true }));
  }
}

// The one box: a set's number, a scale, and its plates. The set is added if it isn't one of yours (no key or file
// needed), then its page opens and builds it, as Build this set would.
let makeNext = null;      // the set just asked for, until its page is drawn and has pressed Build
function quickBox() {
  const num = el("input", { type: "text", id: "quick-num", placeholder: "Set number, like 42115", autocomplete: "off", "aria-label": "Set number" });
  const at = el("select", { id: "quick-scale", "aria-label": "Scale" },
    ...S.scales.map(x => el("option", { value: x.value, textContent: lab(x.value) })));
  at.value = scale;
  const go = el("button", { className: "btn primary", type: "button", id: "quick-go" }, ico("bolt"), "Make plates");
  const msg = el("p", { className: "muted", role: "status", id: "quick-msg" });
  go.onclick = once(go, async () => {
    const number = num.value.trim();
    if (!number) { msg.textContent = "Type a set number first, like 42115."; num.focus(); return; }
    if (!mayLeave()) return;
    msg.textContent = `Looking up ${number}…`;
    let looking = true;
    const watch = setInterval(async () => {       // the first look-up downloads the lists: say how far it is
      try {
        const p = await api("/api/catalog");
        if (looking && p.file) msg.textContent = `Getting Rebrickable's parts lists (kept for next time): file ${p.index} of ${p.of}, ${Math.round(p.done / 1048576)} MB…`;
      } catch (e) { /* the look-up itself says what went wrong */ }
    }, 700);
    try {
      const s = await api("/api/sets/number", "POST", { number });
      looking = false;
      scale = +at.value; remember("scale", scale);
      current = s.id; remember("set", s.id);
      history.replaceState(null, "", "#sets"); view = "sets";
      makeNext = s;
      msg.textContent = "";
      await load();
    } catch (e) { looking = false; msg.textContent = sentence(e.message); }
    finally { clearInterval(watch); }
  });
  enterPresses(go, num);
  takesSetLinks(num);
  return el("div", { className: "quick" }, el("div", { className: "quick-row" }, num, at, go), msg);
}

function addView(main) {
  const quick = quickBox(), fetchNum = quick.querySelector("#quick-num");
  const fetchKey = el("input", { type: "password", id: "fetch-key", autocomplete: "off" });
  const fetchGo = el("button", { className: "btn", type: "button", textContent: "Fetch with my key" });
  const fetchMsg = el("p", { className: "muted", role: "status", id: "fetch-msg" });
  const officialGo = el("button", { className: "btn", type: "button", textContent: "Use its official model",
    title: "The set's model from the LDraw library (library.ldraw.org): its parts and colors, and its building steps for instructions" });
  officialGo.onclick = once(officialGo, async () => {
    const num = fetchNum.value.trim();
    if (!num) { fetchMsg.textContent = "Give the set number first, like 10019-1."; return; }
    fetchMsg.textContent = "Looking it up in the LDraw library…";
    try {
      const s = await addSet("/api/sets/official", { number: num });
      current = s.id; remember("set", s.id); await load();
      afterLoad("fetch-msg", `Added ${s.id}: ${s.name}, ${count(s.parts, "part")}, ${count(s.steps, "building step")}, from ${s.found && s.found.where === "computer" ? "its model on this computer" : "the LDraw library's official model"}.`, s.report);
    } catch (e) {
      fetchMsg.textContent = e.status === 404 ? e.message.replace(/\.$/, "") + ". Press Make plates for its parts list instead, or add its model with From a file." : e.message;
    }
  });
  fetchGo.onclick = once(fetchGo, async () => {
    const num = fetchNum.value.trim(), key = fetchKey.value.trim();
    if (!num) { fetchMsg.textContent = "Give the set number first, like 42115-1."; return; }
    fetchMsg.textContent = "Asking Rebrickable…";
    try {
      const s = await addSet("/api/sets/fetch", { number: num, key: key || null });
      current = s.id; remember("set", s.id);
      fetchKey.value = ""; await load();
      afterLoad("fetch-msg", `Added ${s.id}: ${s.name}, ${count(s.parts, "part")}.`, s.report);
    } catch (e) {
      fetchMsg.textContent = e.message;
      if (/refused the API key/.test(e.message) && keyField.hidden) showKey();     // the kept key: let another be given
    }
  });
  enterPresses(fetchGo, fetchKey);
  // Rebrickable's API, for when its published lists can't be had: the key is kept once one has worked
  const keyField = el("div", { className: "field" },
    el("div", { className: "label-row" }, el("label", { htmlFor: "fetch-key", textContent: "Rebrickable API key (free; kept for next time)" }), helpTip("apikey", "a Rebrickable API key"),
      el("a", { className: "label-link", href: "https://rebrickable.com/api/", target: "_blank", rel: "noopener", textContent: "Get a free key" })), fetchKey);
  const keyKept = el("p", { className: "note key-kept" }, "Your Rebrickable key is kept. ",
    el("button", { className: "link-btn", type: "button", textContent: "Use another key" }));
  function showKey() { keyField.hidden = false; keyKept.hidden = true; fetchKey.focus(); }
  keyKept.querySelector("button").onclick = showKey;
  keyField.hidden = !!S.setup.rebrickable_key;
  keyKept.hidden = !S.setup.rebrickable_key;
  const withKey = el("details", { className: "with-key" },
    el("summary", { textContent: "Use Rebrickable's API instead (needs your own key)" }),
    el("div", { className: "with-key-body" }, keyField, keyKept, el("div", {}, fetchGo)));
  const impId = el("input", { type: "text", id: "imp-id", placeholder: "42233-2", autocomplete: "off" });
  const impName = el("input", { type: "text", id: "imp-name", placeholder: "The model's own title, or the file's name", autocomplete: "off" });
  const impFile = el("input", { type: "file", id: "imp-file", accept: ".csv,.xml,.ldr,.mpd,.io" });
  const impGo = el("button", { className: "btn primary", type: "button", textContent: "Add the set" });
  const impMsg = el("p", { className: "muted", role: "status", id: "imp-msg" });
  // a file named for its set (42115-1.ldr, 10019-1 Rebel Blockade Runner.io) gives the number, unless one is typed
  impFile.onchange = () => {
    const f = impFile.files[0];
    const m = f && f.name.match(/(?<![\d.])(\d{3,7}-\d{1,3})(?!\d)/);
    if (m && !impId.value.trim()) impId.value = m[1];
    impMsg.textContent = "";
  };
  impGo.onclick = once(impGo, async () => {
    const f = impFile.files[0], id = impId.value.trim();
    if (!id) { impMsg.textContent = "Give the set a number first."; return; }
    if (!f) { impMsg.textContent = "Choose a file first."; return; }
    impMsg.textContent = "Reading " + f.name + "…";
    try {
      const body = { ...await fileBody(f), id, name: impName.value.trim() };   // no name: the model's own title, else the file's
      const s = await addSet("/api/sets/import", body);
      current = s.id; remember("set", s.id); await load();
      afterLoad("imp-msg", `Added ${s.id}: ${count(s.parts, "part")}.`, s.report);
    } catch (e) { impMsg.textContent = e.message; }
  });
  enterPresses(impGo, impId, impName);
  const combine = S.sets.length >= 2 ? combineCard() : null;
  // the example: a set to try things on, with no key and no file (shown until it's one of your sets)
  const hasExample = S.sets.some(s => s.id === "75895-1");
  const exGo = el("button", { className: "btn primary", type: "button" }, ico("plus"), "Add the example set");
  exGo.onclick = once(exGo, async () => {
    try {
      const s = await tourUseExample();
      location.hash = "sets";
      notice(`Added ${s.name}: ${count(s.parts, "part")}, ${count(s.pieces, "piece")} and ${count(s.steps, "building step")}. Choose a scale and build it.`);
    } catch (e) { toast(e.message); }
  });
  const exampleCard = hasExample ? null : el("section", { className: "panel card example-card", "aria-label": "The example set" },
    cardTitle("sparkle", "Just trying it out?", "Add the example: a 1974 Porsche 911 Turbo, built, with its 70 building steps"),
    el("p", { className: "note", textContent: "No set number, key or file needed. 68 different parts, 168 pieces. Delete it any time." }),
    el("div", {}, exGo));
  main.replaceChildren(el("div", { className: "wrap" },
    el("div", { className: "page-head" }, el("span", { className: "page-kicker", textContent: "New set" }), el("h1", { textContent: "Add a set" }),
      el("p", { textContent: "Every part of the set is then built at the scale and clearance you pick, and packed onto plates one color at a time." })),
    el("div", { className: "add-grid" },
      exampleCard,
      el("section", { className: "panel card", "aria-label": "By set number" },
        cardTitle("sets", "By its set number", "Type it and press Make plates. The parts lists are Rebrickable.com's: no account or key"),
        quick,
        el("div", {}, officialGo),
        el("p", { className: "note", textContent: "Use its official model adds the set from its LDraw model instead, where there is one (on this computer or in the LDraw library online), with its building steps, so builds draw instructions." }),
        withKey, fetchMsg),
      el("section", { className: "panel card", "aria-label": "From a file" },
        cardTitle("folder", "From a file", "A .csv parts list (Rebrickable or BrickLink), a BrickLink wanted list (.xml), an .ldr / .mpd model, or a Studio .io"),
        el("div", { className: "field" }, el("label", { htmlFor: "imp-id", textContent: "Set number" }), impId),
        el("div", { className: "field" }, el("label", { htmlFor: "imp-name", textContent: "Name" }), impName),
        el("div", { className: "field" }, el("label", { htmlFor: "imp-file", textContent: "File" }), impFile),
        el("p", { className: "note", textContent: "A model file keeps its building steps: each build then draws building instructions too. Or drop the file anywhere on the window." }),
        el("div", {}, impGo), impMsg),
      combine)));
}

// Two or more sets as one new set, so they print on shared plates.
function combineCard() {
  const boxes = S.sets.map(s => {
    const box = el("input", { type: "checkbox", id: "comb-" + s.id, value: s.id });
    return el("label", { htmlFor: "comb-" + s.id, style: "display:flex;gap:.4rem;align-items:center" }, box, `${s.name}`,
      el("span", { className: "muted num", textContent: s.name === s.id ? "" : s.id }));
  });
  const list = el("div", { role: "group", "aria-labelledby": "comb-label", style: "display:grid;gap:.375rem;max-height:14rem;overflow:auto" }, ...boxes);
  const id = el("input", { type: "text", id: "comb-id", placeholder: "shelf-1", autocomplete: "off" });
  const name = el("input", { type: "text", id: "comb-name", placeholder: "The sets' names, joined", autocomplete: "off", maxLength: 80 });
  const go = el("button", { className: "btn primary", type: "button", textContent: "Combine the sets" });
  const msg = el("p", { className: "muted", role: "status", id: "comb-msg" });
  go.onclick = once(go, async () => {
    const sets = boxes.map(l => l.querySelector("input")).filter(b => b.checked).map(b => b.value);
    if (sets.length < 2) { msg.textContent = "Check two or more sets first."; return; }
    if (!id.value.trim()) { msg.textContent = "Give the new set a number first."; return; }
    try {
      const s = await addSet("/api/sets/combine", { id: id.value.trim(), sets, name: name.value.trim() });
      current = s.id; remember("set", s.id); await load();
      afterLoad("comb-msg", `Added ${s.id}: ${s.name}, ${count(s.parts, "part")}.`, []);
    } catch (e) { msg.textContent = e.message; }
  });
  enterPresses(go, id, name);
  return el("section", { className: "panel card", "aria-label": "Combine sets" },
    cardTitle("layers", "Combine sets", "Two or more sets as one, printed on shared plates"),
    el("div", { style: "display:grid;gap:.375rem" },
      el("span", { id: "comb-label", style: "font-size:.8125rem;font-weight:650;color:var(--ink-2)", textContent: "Sets to combine" }), list),
    el("div", { className: "field" }, el("label", { htmlFor: "comb-id", textContent: "New set number" }), id),
    el("div", { className: "field" }, el("label", { htmlFor: "comb-name", textContent: "Name" }), name),
    el("p", { className: "note", textContent: "The same part in the same color is counted together, so the plates fill up. Models keep their building steps, one after another; the sets themselves stay as they are." }),
    el("div", {}, go), msg);
}

// A set's file dropped anywhere on the window (but on another file field) goes into From a file on this page, with
// the set number its name gives; then Add, or the number, has the focus. On a set's 3D model, while it offers
// Use its model file, a model file dropped is that set's model instead.
const SET_FILE = /\.(csv|xml|ldr|mpd|io)$/i;
const carriesFiles = e => !!(e.dataTransfer && [...e.dataTransfer.types].includes("Files"));
document.addEventListener("dragover", e => {
  if (carriesFiles(e) && !e.target.closest('input[type="file"]')) { e.preventDefault(); e.dataTransfer.dropEffect = "copy"; }
});
document.addEventListener("drop", async e => {
  if (!carriesFiles(e) || e.target.closest('input[type="file"]')) return;
  e.preventDefault();
  const f = e.dataTransfer.files[0];
  if (!f) return;
  if (!SET_FILE.test(f.name)) {
    toast(`${f.name} isn't a set's file: a .csv or .xml parts list, an .ldr / .mpd model or a Studio .io adds a set.`, "warn");
    return;
  }
  const place = document.getElementById("model-file");
  if (view === "model" && place && place.dataset.takes && /\.(ldr|mpd|io)$/i.test(f.name)) {
    const dt = new DataTransfer();
    dt.items.add(f);
    place.files = dt.files;
    place.dispatchEvent(new Event("change"));
    return;
  }
  if (view !== "add") {
    if (!mayLeave()) return;
    location.hash = "add";
    for (let i = 0; i < 40 && !document.getElementById("imp-file"); i++) await new Promise(r => setTimeout(r, 50));
  }
  const input = document.getElementById("imp-file");
  if (!input) return;
  const dt = new DataTransfer();
  dt.items.add(f);
  input.files = dt.files;
  input.dispatchEvent(new Event("change"));
  const num = document.getElementById("imp-id");
  input.closest("section").scrollIntoView({ behavior: glide(), block: "center" });
  (num && !num.value.trim() ? num : input.closest("section").querySelector("button.primary")).focus();
});
