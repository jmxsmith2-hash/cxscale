// Shared by every page: the state, talking to the server, making elements, icons, the tabs and the list of sets.
"use strict";

const H = { "X-CXscale": "1", "Content-Type": "application/json" };
const NAMES = { jam: "Jam", wedge: "Wedge", grip: "Grip", firm: "Firm", press: "Press", zero: "Zero", snug: "Snug", tight: "Tight", easy: "Easy", normal: "Normal", loose: "Loose" };
const LETTER = { jam: "J", wedge: "W", grip: "G", firm: "F", press: "P", zero: "Z", snug: "S", tight: "T", easy: "E", normal: "N", loose: "L" };
const CLASS = { jam: "j", wedge: "w", grip: "g", firm: "f", press: "p", zero: "z", snug: "s", tight: "t", easy: "e", normal: "n", loose: "l" };
let COLORS = { unknown: "#9BA19D" };
let S = null, current = null, scale = 2, scope = "this", building = false, gapMm = 6;
const lastPlates = {};      // set id -> how many plates its last build used

// Things done in the window, and when (for the tour's Try it: did you move the slider while it showed that step?)
const didAt = {};
function did(what) { didAt[what] = Date.now(); }

function remember(key, val) {
  try { localStorage.setItem("cxscale." + key, String(val)); } catch (e) { /* private window: fine */ }
  if (key === "set") noteOpened(val);      // a set picked (from the list, Ctrl+K, added): for Opened lately
}
function recall(key) { try { return localStorage.getItem("cxscale." + key); } catch (e) { return null; } }

async function api(path, method, body) {
  let r;
  try { r = await fetch(path, { method: method || "GET", headers: H, body: body ? JSON.stringify(body) : undefined }); }
  catch (e) { offline(true); throw new Error(`CXscale isn't answering. If its window was closed, ${startAgain()}.`); }
  offline(false);
  const j = await r.json().catch(() => ({}));
  if (!r.ok) {
    const said = typeof j.detail === "string" ? j.detail
      : Array.isArray(j.detail) ? j.detail.map(d => d.msg).filter(Boolean).join("; ") : "";
    const err = new Error(sentence(said) || r.statusText || `CXscale said no (${r.status})`);
    err.status = r.status;
    throw err;
  }
  return j;
}

// The server words its refusals as the end of a sentence ("give the set's number, like 10019-1"): shown on their own,
// they start with a capital and end with a full stop. A path or a part number at the start is left as it is.
function sentence(text) {
  const t = (text || "").trim();
  if (!t) return t;
  const first = /^[a-z][a-z' ]/.test(t) ? t[0].toUpperCase() + t.slice(1) : t;
  return /[.!?…)]$/.test(first) ? first : first + ".";
}

// CXscale stopped answering (closed, or restarting): say so once, at the foot of the window, until it answers again
function offline(on) {
  const bar = document.getElementById("offline");
  if (!on) { if (bar) bar.remove(); return; }
  if (bar) return;
  document.body.append(el("div", { id: "offline", className: "offline", role: "alert" },
    el("b", { textContent: "CXscale isn't answering." }),
    el("span", { textContent: `If its window was closed, ${startAgain()}. This page picks up again by itself.` })));
}

// Scroll smoothly, unless the computer asks for less motion
function glide() { return matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth"; }
/** "1 part", "3 parts": a number with its word. */
function count(n, one, many = one + "s") { return `${n} ${n === 1 ? one : many}`; }

function el(tag, props, ...kids) {
  const e = document.createElement(tag);
  if (props) for (const [k, v] of Object.entries(props)) {
    if (k.startsWith("aria-") || k.startsWith("data-") || k === "role") e.setAttribute(k, v);
    else e[k] = v;
  }
  for (const kid of kids) if (kid != null && kid !== false) e.append(kid);
  return e;
}
const lab = v => v + "x";
const curSet = () => S.sets.find(s => s.id === current);
const tone = () => curSet().grid[lab(scale)];
const mm = n => (Math.round(n * 10) / 10).toString();

async function load() {
  if (typeof fitAsked !== "undefined") Object.keys(fitAsked).forEach(k => delete fitAsked[k]);     // the bed may have changed
  try { S = await api("/api/state"); COLORS = S.colors || COLORS; }
  catch (e) {
    document.getElementById("main").replaceChildren(alertBox("bad", "Can't reach CXscale", e.message));
    setTimeout(load, 3000);                     // and once it answers, the page loads
    return;
  }
  const saved = recall("set");
  if (!current || !curSet()) current = (saved && S.sets.some(s => s.id === saved)) ? saved : (S.sets[0] && S.sets[0].id) || null;
  if (["this", "all"].includes(recall("scope"))) scope = recall("scope");
  const sv = parseFloat(recall("scale"));
  if (S.scales.some(s => s.value === sv)) scale = sv;
  render();
}

// A file to send: its text, or (a Studio .io, which is a zip) its bytes as base64 in ``data``
async function fileBody(f) {
  if (!f.name.toLowerCase().endsWith(".io")) return { filename: f.name, text: await f.text() };
  const bytes = new Uint8Array(await f.arrayBuffer());
  let bin = "";
  for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  return { filename: f.name, data: btoa(bin) };
}

// The pages' fields aren't in <form>s, so Enter does nothing by itself: in any of ``inputs`` it presses ``button``
// (unless the button is busy, or an input method is still composing a character).
function enterPresses(button, ...inputs) {
  for (const input of inputs) input.addEventListener("keydown", e => {
    if (e.key !== "Enter" || e.isComposing || e.shiftKey || e.altKey || e.ctrlKey || e.metaKey) return;
    e.preventDefault();
    if (!button.disabled) button.click();
  });
}

// A set number field takes a pasted link too (rebrickable.com/sets/42115-1/..., BrickLink's ?S=10019-1): the number
// in it is kept, and the rest dropped as it is pasted.
function takesSetLinks(input) {
  input.addEventListener("input", () => {
    const v = input.value.trim();
    if (!/[/?=]/.test(v)) return;
    const m = v.match(/(?<![\d.])(\d{3,7}-\d{1,3})(?![\d.])/) || v.match(/-(\d{3,7})\/?(?:[?#].*)?$/);   // lego.com: ...-42115
    if (m) input.value = m[1];
  });
}

// ``button.onclick = once(button, async () => ...)``: the button can't be pressed again until the work is done, so a
// double click doesn't send it twice.
function once(button, work) {
  return async (...args) => {
    if (button.disabled) return;
    button.disabled = true;
    try { return await work(...args); }
    finally { if (button.isConnected) button.disabled = false; }
  };
}

// Changes typed into a card with a Save button aren't lost by going to another page without saving: leaving asks
// first. ``watchUnsaved(card, "Your printer")`` marks the card changed on any edit; ``.saved()`` marks it saved.
const unsavedCards = new Set();
function watchUnsaved(card, name) {
  const w = { card, name, changed: false, saved() { w.changed = false; } };
  const mark = e => { if (e.target.matches("input, select, textarea") && e.target.type !== "file") w.changed = true; };
  card.addEventListener("input", mark);
  card.addEventListener("change", mark);
  unsavedCards.add(w);
  return w;
}
function unsavedNames() {
  for (const w of [...unsavedCards]) if (!w.card.isConnected) unsavedCards.delete(w);
  return [...unsavedCards].filter(w => w.changed).map(w => w.name);
}
// True when nothing typed would be lost, or you say it may go
function mayLeave() {
  const names = unsavedNames();
  if (!names.length) return true;
  const ok = window.confirm(`${names.join(" and ")}: your changes aren't saved. Leave without saving them?`);
  if (ok) unsavedCards.clear();
  return ok;
}
window.addEventListener("beforeunload", e => { if (unsavedNames().length) { e.preventDefault(); e.returnValue = ""; } });

function alertBox(kind, title, text, items) {
  return el("div", { className: "alert " + kind, role: kind === "bad" ? "alert" : "status" },
    el("h3", { textContent: title }),
    text ? el("div", { textContent: text }) : null,
    items && items.length ? el("ul", {}, ...items.map(t => el("li", { textContent: t }))) : null);
}

// (the icons, ico() and the sidebar are in shell.js)
// The 3D views (viewer.js, with three.js): loaded the first time one is shown.
let viewerModule = null;
function viewer() { return viewerModule || (viewerModule = import("/static/js/viewer.js")); }

function cardTitle(icon, title, sub) {
  return el("div", { className: "card-title" }, el("span", { className: "ico ico-" + icon }, ico(icon)),
    el("div", {}, el("h2", { textContent: title }), sub ? el("p", { textContent: sub }) : null));
}
// A set's mark: a 1x2 brick in a colour picked from its number (so each set keeps its own), with the number's first
// characters. Brick colours, a little muted, all dark enough for white letters (4.5:1, tests/test_colours.py).
const SWATCHES = ["#C23B22", "#1F5FA8", "#946C08", "#2F7D4A", "#AE541A", "#7A5B3A", "#4E4A44", "#1F7F86", "#6B4B8F", "#557459"];
function swatchFor(id) {
  let h = 0;
  for (const c of String(id)) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  const a = SWATCHES[h % SWATCHES.length];
  const short = (String(id).match(/[A-Za-z0-9]/g) || ["?"]).slice(0, 2).join("").toUpperCase();
  return el("span", { className: "set-mark", style: `--b1:${a}`, "aria-hidden": "true", textContent: short });
}

// ---- where you are: #sets (a set), #model (the set in 3D), #add, #printer, #library, #start (getting started), #learn ----
const VIEWS = ["sets", "model", "add", "printer", "library", "start", "learn"];
let view = "sets";
function route() {
  const h = location.hash.replace("#", "");
  const next = VIEWS.includes(h) ? h : "sets";
  if (next !== view && !mayLeave()) {            // stay, with what was typed: the address goes back to this page
    history.replaceState(null, "", "#" + view);
    return;
  }
  const moved = next !== view;
  view = next;
  if (S) render();
  if (moved) scrollTo(0, 0);                    // another page starts at its top, not where the last was left
  pageTitle();
}

// Blender missing: coming back to the window (after installing it, say) looks for it again, as Check again does, at most
// every 5 seconds, and the page picks it up when it's found.
let blenderLooked = 0;
async function lookForBlender() {
  if (!S || !S.setup || S.setup.blender || Date.now() - blenderLooked < 5000 || unsavedNames().length) return;
  blenderLooked = Date.now();
  try { if ((await api("/api/setup/blender", "POST")).blender) { await load(); notice("Found Blender: CXscale can build now."); } }
  catch (e) { /* not answering: the offline bar says so */ }
}
window.addEventListener("focus", lookForBlender);
document.addEventListener("visibilitychange", () => { if (!document.hidden) lookForBlender(); });

// The window's title says where you are (the taskbar, the Back button's list); a build's ✓ stays in front of it,
// and while a build is followed its percentage does ("37% · Sets · CXscale"), so a window in the background shows it.
const APP_TITLE = "CXscale";
let buildPct = null;
function titlePct(p) {
  const was = buildPct;
  buildPct = p == null ? null : Math.round(p);
  if (buildPct !== was) pageTitle();
}
function pageTitle() {
  const s = S && current ? curSet() : null;
  const here = { printer: "Printer", library: "Parts library", add: "Add a set", start: "Get started", learn: "Learn",
    model: s ? `${s.name} in 3D` : null, sets: s ? s.name : null }[view];
  const t = (buildPct != null ? `${buildPct}% · ` : "") + (here ? `${here} · ${APP_TITLE}` : APP_TITLE);
  if (typeof titleWas !== "undefined" && titleWas !== null) { titleWas = t; document.title = "✓ " + t; }
  else document.title = t;
}
window.addEventListener("hashchange", route);

function renderTop() {
  const under = view === "add" || view === "model" ? "sets" : view;
  renderSidebar(under, S);
  document.body.dataset.view = under;
  if (typeof toastClear === "function") toastClear();   // the tour's offer shows or waits with the page: room for it, or none
  pageTitle();
}

// A set's badge on the list: a build of it paused (waiting to carry on) comes first, then "built"
function setBadge(s) {
  const held = (S.paused || []).filter(p => p.set === s.id);
  if (held.length) {
    const at = held.map(p => p.scale_label).join(", ");
    return el("span", { className: "set-badge paused", textContent: "paused", title: `Paused at ${at}: carry on from the set's Build queue` });
  }
  const pr = s.printing;
  if (pr && pr.done < pr.total) {
    const what = `Printing at ${pr.scale_label}: ${pr.done} of ${pr.total} plates off the printer`;
    return el("span", { className: "set-badge printing num", textContent: `${pr.done}/${pr.total}`, title: what, "aria-label": what });
  }
  if (pr) return el("span", { className: "set-badge", textContent: "printed", title: `Every plate at ${pr.scale_label} is off the printer` });
  return lastPlates[s.id] || s.builds ? el("span", { className: "set-badge", textContent: "built" }) : null;
}

// The tracker ticked or unticked a plate: the list of sets shows the print as it now stands
function notePrinting(setId, view) {
  const s = S && S.sets.find(x => x.id === setId);
  if (!s || !view || !view.plates) return;
  const done = view.plates.filter(p => p.done).length;
  const was = JSON.stringify(s.printing || null);
  s.printing = done ? { scale: view.scale, scale_label: view.scale_label, clearance: view.clearance, done, total: view.plates.length } : null;
  if (JSON.stringify(s.printing) !== was) renderRail();
}

// The queue changed (builds.js reads it): when the paused builds are not the ones shown, show them on the list and sidebar
function notePaused(q) {
  const now = q.filter(e => e.state === "paused").map(e => ({ job: e.job, set: e.set, scale_label: e.scale_label }));
  const key = list => list.map(p => p.job).join("|");
  if (!S || key(now) === key(S.paused || [])) return;
  S.paused = now;
  renderTop();
  renderRail();
}

// The sets opened lately, newest first (kept in this browser). The order shown is the one when the window was
// opened, so the list doesn't jump about under the pointer as sets are opened.
function openedLately() { try { return JSON.parse(recall("opened") || "[]"); } catch (e) { return []; } }
const OPENED_AT_LOAD = openedLately();
function noteOpened(id) {
  if (!id) return;
  const was = openedLately();
  if (was[0] === id) return;
  remember("opened", JSON.stringify([id, ...was.filter(x => x !== id)].slice(0, 60)));
}

// The list in the order picked: by number (as CXscale keeps them), by name, opened lately, or printing first
// (a print under way, the furthest from done first; then those printed; then the rest)
const SET_ORDERS = {
  id: () => 0,
  name: (a, b) => (a.name || a.id).localeCompare(b.name || b.id, undefined, { numeric: true, sensitivity: "base" }),
  recent: (a, b) => {
    const at = s => { const i = OPENED_AT_LOAD.indexOf(s.id); return i < 0 ? Infinity : i; };
    return at(a) - at(b);
  },
  printing: (a, b) => {
    const rank = s => !s.printing ? 2 : s.printing.done >= s.printing.total ? 1 : 0;
    const left = s => s.printing ? s.printing.done / Math.max(1, s.printing.total) : 0;
    return rank(a) - rank(b) || left(a) - left(b);
  },
};
function setOrder() { const o = recall("setOrder"); return SET_ORDERS[o] ? o : "id"; }

function renderRail() {
  const box = document.getElementById("set-list");     // not "sets": the address's #sets would scroll to it
  const search = document.getElementById("set-search");
  search.hidden = S.sets.length < 7;
  const sortRow = document.getElementById("set-sort-row"), sort = document.getElementById("set-sort");
  sortRow.hidden = S.sets.length < 4;
  sort.value = setOrder();
  sort.onchange = () => { remember("setOrder", sort.value); renderRail(); };
  const q = search.value.trim().toLowerCase();
  document.getElementById("sets-title").replaceChildren("Sets", el("span", { className: "count num", textContent: S.sets.length ? String(S.sets.length) : "" }));
  const shown = S.sets.filter(s => !q || (s.id + " " + s.name).toLowerCase().includes(q));
  if (!sortRow.hidden) shown.sort(SET_ORDERS[setOrder()]);      // (a stable sort: ties stay by number)
  box.replaceChildren(...(q && !shown.length ? [el("p", { className: "muted set-none", role: "status", textContent: `No set matches “${search.value.trim()}”. Esc clears the search.` })] : []), ...shown.map(s => {
    const b = el("button", { className: "set", type: "button" },
      swatchFor(s.id),
      el("span", { className: "id", textContent: s.name || s.id }),
      el("span", { className: "meta", textContent: `${s.id} · ${s.parts} part${s.parts === 1 ? "" : "s"}` }),
      setBadge(s));
    b.setAttribute("aria-current", String(s.id === current && (view === "sets" || view === "model")));
    b.onclick = () => {          // on the 3D model page, another set's model; else its page
      if (view !== "sets" && view !== "model" && !mayLeave()) return;
      const other = s.id !== current;
      current = s.id; remember("set", s.id);
      const to = view === "model" ? "model" : "sets";
      if (location.hash !== "#" + to) location.hash = to; else { render(); if (other) scrollTo(0, 0); }
    };
    return el("div", { role: "listitem", style: "display:contents" }, b);    // a list's item; laid out as the button
  }));
  search.oninput = renderRail;
  // the search: Enter opens the first set it shows, Esc clears it, ↓ goes down the list; in the list, ↑ and ↓
  search.onkeydown = e => {
    const first = box.querySelector("button.set");
    if (e.key === "Enter" && first) { e.preventDefault(); first.click(); }
    else if (e.key === "Escape" && search.value) { e.preventDefault(); e.stopPropagation(); search.value = ""; renderRail(); }
    else if (e.key === "ArrowDown" && first) { e.preventDefault(); first.focus(); }
  };
  box.onkeydown = e => {
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    const all = [...box.querySelectorAll("button.set")], at = all.indexOf(document.activeElement);
    if (at < 0) return;
    e.preventDefault();
    if (at === 0 && e.key === "ArrowUp" && !search.hidden) search.focus();
    else (all[at + (e.key === "ArrowDown" ? 1 : -1)] || all[at]).focus();
  };
}

// "/" finds a set (where the list has its search box); Esc puts away the message at the foot of the window.
document.addEventListener("keydown", e => {
  if (document.querySelector("dialog[open]") || e.ctrlKey || e.metaKey || e.altKey) return;
  const typing = e.target.closest && e.target.closest("input, textarea, select, [contenteditable]");
  const search = document.getElementById("set-search");
  if (e.key === "/" && !typing && search && !search.hidden) { e.preventDefault(); search.focus(); search.select(); }
  if (e.key === "?" && !typing) { e.preventDefault(); keysDialog(); }
  const box = document.getElementById("toast");
  if (e.key === "Escape" && box && box.firstChild) { clearTimeout(toastTimer); box.replaceChildren(); }
});

// "?": the window's keys, in a table like the others
const KEYS = [["/", "Find a set (on Sets)"], ["Enter", "In the search: open the first set found. In a field: what its button does"],
  ["↑ ↓", "Go through the list of sets"], ["Esc", "Clear the search, or put away the message at the foot of the window"],
  ["Shift-click", "Track printing: tick every plate since the one ticked before"],
  ["Arrows", "3D view: turn it (with Shift, move it)"], ["+ −", "3D view: zoom"], ["Home", "3D view: put it back"],
  ["Ctrl+K", "Go to a set, a page or a thing to do, by typing (⌘K on a Mac)"],
  ["→ ← Esc", "The tour: next step, the step before, leave it (it keeps your place)"], ["?", "This list"]];
function keysDialog() {
  const table = el("div", { className: "tablewrap" }, el("table", {},
    el("thead", {}, el("tr", {}, el("th", { textContent: "Key" }), el("th", { textContent: "Does" }))),
    el("tbody", {}, ...KEYS.map(([k, d]) => el("tr", {}, el("td", { className: "num", style: "white-space:nowrap", textContent: k }), el("td", { textContent: d }))))));
  const dlg = smallDialog("Keys", "What the keyboard does in the window.", [table], "Done", async () => true);
  const cancel = [...dlg.querySelectorAll("button")].find(b => b.textContent === "Cancel");
  if (cancel) cancel.hidden = true;
  dlg.querySelector('button[type="submit"]').focus();
}
