// "Go to" (Ctrl+K, or ⌘K on a Mac): type part of a set's name, a page or a thing to do, and Enter goes there. The
// rows are the set list's own; ↑ and ↓ choose, Esc closes. With nothing typed it offers what fits the page you're on.
"use strict";

// what can be gone to: { icon or set, text, meta, words (also matched), run }
function paletteItems() {
  const s = S && current ? curSet() : null;
  const page = (icon, text, hash, words) => ({ icon, text, meta: "Page", words, run: () => { location.hash = hash; } });
  const items = [];
  if (s) {
    const on = (text, icon, words, fn) => items.push({ icon, text, meta: s.name, words, run: () => onSetPage(fn) });
    on("Build this set", "bolt", "make start", () => document.getElementById("build-btn").click());
    on("Track printing", "track", "plates progress check", () => { const b = document.getElementById("track-btn"); if (b) b.click(); });
    items.push({ icon: "cube", text: "See it in 3D", meta: s.name, words: "model view", run: () => { location.hash = "model"; } });
    on("Compare every scale", "ruler", "which size shelf cost hours", () => {
      const d = document.querySelector("details.compare");
      if (d) { d.open = true; d.scrollIntoView({ behavior: glide(), block: "start" }); }
    });
    on("Make a fit test", "test", "clearance try", () => document.getElementById("fit-btn").click());
    for (const sc of S.scales) {
      items.push({ icon: "ruler", text: `Scale ${sc.label}`, meta: s.name, words: `${sc.value} size`, scale: true,
        run: () => onSetPage(() => { scale = sc.value; remember("scale", sc.value); render(); }) });
    }
  }
  items.push(page("plus", "Add a set", "add", "new import fetch file"), page("sets", "Sets", "sets", "home"),
    page("printer", "Printer", "printer", "bed ams filament phone settings"), page("library", "Parts library", "library", "ldraw blender prebuild disk storage"),
    { icon: "minifigure", text: "Mini figures", meta: "Page", words: "figure", run: () => { if (mayLeave()) location.href = "/minifigure"; } },
    page("start", "Get started", "start", "setup help"),
    page("learn", "Learn", "learn", "help lessons glossary words questions faq how"),
    { icon: "play", text: tourSaved() > 0 ? "Pick up the tour" : "Take the tour", meta: "A walk around the window", words: "tour tutorial help show new guide", run: () => startTour(tourSaved() > 0 ? tourSaved() : 0) },
    ...Object.entries(THEMES).filter(([t]) => t !== themeNow()).map(([t, [icon, name]]) => ({ icon, text: `Theme: ${name.toLowerCase()}`, meta: "How the window looks", words: "theme dark light mode colors night day system appearance", run: () => setTheme(t) })),
    // Learn's lessons and words: found when typed for (never in the list offered before anything is typed)
    ...LESSONS.map(([id, icon, name]) => ({ icon, text: `Lesson: ${name}`, meta: "Learn", words: `learn lesson how ${id}`, typed: true,
      run: () => onLearn(() => {
        const card = document.getElementById("lesson-" + id);
        if (!card) return;
        card.scrollIntoView({ behavior: glide(), block: "center" });
        card.tabIndex = -1; card.focus({ preventScroll: true });
      }) })),
    ...GLOSSARY.map(([word]) => ({ icon: "library", text: `What is ${word}?`, meta: "Learn, words", words: `word meaning glossary ${word}`, typed: true,
      run: () => onLearn(() => {
        const find = document.getElementById("gloss-find");
        if (!find) return;
        find.value = word; find.dispatchEvent(new Event("input"));
        find.closest("section").scrollIntoView({ behavior: glide(), block: "start" });
        find.focus({ preventScroll: true });
      }) })),
    { icon: "sparkle", text: "What's new", meta: "What came with this CXscale", words: "news changes changelog update release notes", run: () => newsDialog() },
    { icon: "bell", text: "Report a problem", meta: "Copy the details for a report, on Learn", words: "bug issue problem report support broken error doctor help github",
      run: () => onLearn(() => {          // its Something wrong? card, the Copy button ready
        const card = document.querySelector('section[aria-label="Something wrong?"]');
        card.scrollIntoView({ behavior: glide(), block: "center" });
        card.querySelector("button").focus({ preventScroll: true });
      }) },
    { icon: "star", text: "Keys", meta: "What the keyboard does", words: "shortcuts keyboard help", run: () => keysDialog() });
  for (const x of S.sets) {
    items.push({ set: x.id, text: x.name || x.id, meta: `${x.id} · ${x.parts} part${x.parts === 1 ? "" : "s"}`, words: "set",
      run: () => { if (view !== "sets" && view !== "model" && !mayLeave()) return; current = x.id; remember("set", x.id); if (location.hash !== "#sets") location.hash = "sets"; else render(); } });
  }
  return items;
}

// to Learn (asking first if a change isn't saved), then ``fn`` once it is drawn
function onLearn(fn) {
  if (view !== "learn") {
    if (!mayLeave()) return;
    location.hash = "learn";
  }
  const t0 = Date.now();
  const go = () => {
    if (!document.querySelector('.learn section[aria-label="Something wrong?"]')) { if (Date.now() - t0 < 2000) requestAnimationFrame(go); return; }
    fn();
  };
  requestAnimationFrame(go);
}

// to the set's page (asking first if a change isn't saved), then ``fn`` once its Build card is there
async function onSetPage(fn) {
  if (view !== "sets") {
    if (!mayLeave()) return;
    location.hash = "sets";
  }
  for (let i = 0; i < 60 && !document.getElementById("build-btn"); i++) await new Promise(r => setTimeout(r, 50));
  if (document.getElementById("build-btn")) fn();
}

// how well ``q`` matches: 0 the start of the text, 1 the start of a word, 2 within it, 3 its letters in order; null not at all
function paletteScore(item, q) {
  if (!q) return 0;
  const text = item.text.toLowerCase(), all = `${text} ${item.meta} ${item.words || ""}`.toLowerCase();
  const words = q.split(/\s+/).filter(Boolean);
  if (text.startsWith(q)) return 0;
  if (words.every(w => all.includes(w))) return words.every(w => new RegExp(`(^|[^a-z0-9])${w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}`).test(all)) ? 1 : 2;
  let i = 0;
  for (const ch of all) if (ch === q[i]) i++;
  return i === q.length ? 3 : null;
}

function paletteDialog() {
  if (!S || document.querySelector("dialog[open]")) return;
  did("palette");
  const items = paletteItems();
  const dlg = el("dialog", { className: "edit-dialog palette", style: "margin-top:12vh" });      // (held up there: it doesn't jump as the list changes)
  dlg.setAttribute("aria-label", "Go to");
  const input = el("input", { type: "text", id: "pal-q", placeholder: "A set, a page or a thing to do", autocomplete: "off", spellcheck: false });
  input.setAttribute("role", "combobox"); input.setAttribute("aria-expanded", "true");
  input.setAttribute("aria-controls", "pal-list"); input.setAttribute("aria-autocomplete", "list");
  input.setAttribute("aria-label", "Go to");
  const list = el("div", { id: "pal-list", role: "listbox", className: "sets", style: "max-height:min(24rem,60vh);overflow:auto" });
  list.setAttribute("aria-label", "Found");
  const none = el("p", { className: "muted", role: "status" });
  let shown = [], at = 0;
  function pick(i) {
    at = Math.max(0, Math.min(shown.length - 1, i));
    [...list.children].forEach((b, k) => { b.setAttribute("aria-selected", String(k === at)); b.setAttribute("aria-current", String(k === at)); });
    const b = list.children[at];
    if (b) { input.setAttribute("aria-activedescendant", b.id); b.scrollIntoView({ block: "nearest" }); }
    else input.removeAttribute("aria-activedescendant");
  }
  function go(i) {
    const it = shown[i];
    if (!it) return;
    dlg.close();
    it.run();
  }
  function draw() {
    const q = input.value.trim().toLowerCase();
    // nothing typed: what you can do here, the pages, then the sets; a scale only when asked for
    shown = items.map((it, k) => ({ it, k, sc: q ? paletteScore(it, q) : it.scale || it.typed ? null : 0 }))
      .filter(x => x.sc !== null).sort((a, b) => a.sc - b.sc || a.k - b.k).slice(0, 40).map(x => x.it);
    list.replaceChildren(...shown.map((it, k) => {
      const b = el("button", { className: "set", type: "button", id: `pal-${k}`, tabIndex: -1 },
        it.set ? swatchFor(it.set) : el("span", { className: "set-mark", "aria-hidden": "true" }, ico(it.icon)),
        el("span", { className: "id", textContent: it.text }),
        el("span", { className: "meta", textContent: it.meta }));
      b.setAttribute("role", "option");
      b.onclick = () => go(k);
      b.onmousemove = () => { if (at !== k) pick(k); };
      return b;
    }));
    none.textContent = shown.length ? "" : `Nothing called “${input.value.trim()}”. Try part of a set's name or number, a page, or Build.`;
    pick(0);
  }
  input.oninput = draw;
  input.onkeydown = e => {
    if (e.key === "ArrowDown") { e.preventDefault(); pick(at + 1); }
    else if (e.key === "ArrowUp") { e.preventDefault(); pick(at - 1); }
    else if (e.key === "Home" && e.ctrlKey) { e.preventDefault(); pick(0); }
    else if (e.key === "Enter") { e.preventDefault(); go(at); }
  };
  dlg.append(el("div", { className: "edit-form" },
    input, none, list,
    el("p", { className: "note", textContent: tourTouch() ? "Type a few letters, then tap what you want." : "↑ and ↓ choose, Enter goes, Esc closes. Ctrl+K (⌘K) opens this anywhere." })));
  dlg.addEventListener("close", () => dlg.remove());
  dlg.addEventListener("click", e => { if (e.target === dlg) dlg.close(); });     // a click outside it
  document.body.append(dlg);
  dlg.showModal();
  draw();
  input.focus();
}

document.addEventListener("keydown", e => {
  if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === "k") {
    e.preventDefault();
    const open = document.querySelector("dialog.palette[open]");
    if (open) open.close(); else paletteDialog();
  }
});
