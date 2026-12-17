// The app's frame, shared by every page: the icons, the brand mark and the sidebar (where you are, and whether
// LDraw, Blender and the printer are ready). It makes its own elements, so a page needs nothing else to use it.
"use strict";

const ICONS = {
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4"/>',
  moon: '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/>',
  contrast: '<circle cx="12" cy="12" r="8.5"/><path d="M12 3.5v17A8.5 8.5 0 0 0 12 3.5z" fill="currentColor"/>',
  sets: '<rect x="3.5" y="9" width="17" height="11" rx="2.5"/><path d="M7 9V6.5a1.5 1.5 0 0 1 1.5-1.5h1A1.5 1.5 0 0 1 11 6.5V9M13 9V6.5A1.5 1.5 0 0 1 14.5 5h1A1.5 1.5 0 0 1 17 6.5V9"/>',
  printer: '<path d="M6 9V4h12v5"/><rect x="3" y="9" width="18" height="8" rx="2"/><path d="M7 17v3h10v-3M7 13h2"/>',
  library: '<path d="M4 4.5h4v15H4zM10 4.5h4v15h-4z"/><path d="m16 6 3.5 1-3.4 12.5-3.5-1z"/>',
  minifigure: '<circle cx="12" cy="5.5" r="2.75"/><path d="M8 10.5h8l1 5.5H7z"/><path d="M9.5 16v4.5M14.5 16v4.5"/>',
  learn: '<path d="M2.5 9 12 4.5 21.5 9 12 13.5z"/><path d="M6.5 11v4.5c0 1.4 2.5 3 5.5 3s5.5-1.6 5.5-3V11M21.5 9v5"/>',
  start: '<path d="M12 3.5 14.4 9l5.6.6-4.2 3.8 1.2 5.6L12 16.2 7 19l1.2-5.6L4 9.6 9.6 9z"/>',
  ruler: '<path d="M3 17 17 3l4 4L7 21z"/><path d="m7 13 2 2M10 10l2 2M13 7l2 2"/>',
  steps: '<path d="M3.5 20h5v-5h5v-5h5V5h2"/><path d="M3.5 20v-3"/>',
  plates: '<rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M3 12h18M12 4v16"/>',
  build: '<path d="M5 12.5 9.5 17 19 7"/>',
  test: '<path d="M9 3h6M10 3v6l-5 9a2 2 0 0 0 2 3h10a2 2 0 0 0 2-3l-5-9V3"/>',
  track: '<path d="M4 12h4l2-6 4 12 2-6h4"/>',
  star: '<path d="M12 3l2.6 5.6 6 .7-4.5 4.1 1.2 6L12 16.5 6.7 19.4l1.2-6L3.4 9.3l6-.7z"/>',
  folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  cube: '<path d="m12 3 8 4.5v9L12 21l-8-4.5v-9z"/><path d="m4 7.5 8 4.5 8-4.5M12 12v9"/>',
  clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
  bolt: '<path d="M13 3 5 13.5h6L10 21l8-10.5h-6z"/>',
  layers: '<path d="m12 3 9 5-9 5-9-5z"/><path d="m3 13 9 5 9-5"/>',
  spool: '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="3"/><path d="M12 3.5v5M12 15.5v5"/>',
  download: '<path d="M12 4v11M7 10.5l5 5 5-5M5 19.5h14"/>',
  check: '<path d="M5 12.5 9.5 17 19 7"/>',
  arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  search: '<circle cx="11" cy="11" r="6.5"/><path d="m16 16 4 4"/>',
  rotate: '<path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 5v6h-6"/>',
  close: '<path d="M6 6l12 12M18 6 6 18"/>',
  pause: '<path d="M9 5v14M15 5v14"/>',
  play: '<path d="M7 4.5v15l12-7.5z"/>',
  edit: '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="m13.5 6.5 4 4"/>',
  trash: '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/>',
  sparkle: '<path d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5 18 18M18 6l-2.5 2.5M8.5 15.5 6 18"/>',
  bell: '<path d="M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 1.5h-15z"/><path d="M10 20.5a2 2 0 0 0 4 0"/>',
};
function ico(name) {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("fill", "none"); s.setAttribute("stroke", "currentColor");
  s.setAttribute("stroke-width", "1.8"); s.setAttribute("stroke-linecap", "round"); s.setAttribute("stroke-linejoin", "round");
  s.setAttribute("aria-hidden", "true"); s.innerHTML = ICONS[name] || "";
  return s;
}

// The CX mark: a brick-red tile with its darker side, the C and the X, and three squares growing left to right (as in
// the app icon).
const BRAND_MARK = '<svg viewBox="0 0 32 32" aria-hidden="true">'
  + '<rect x="1" y="1" width="30" height="30" rx="6" fill="#C23B22"/><rect x="1" y="25" width="30" height="6" rx="3" fill="#8C2614"/>'
  + '<rect x="1" y="21" width="30" height="6" fill="#8C2614"/>'
  + '<g fill="none" stroke="#fff" stroke-width="3.04" stroke-linecap="round"><path d="M14.42 10.16A5.28 5.28 0 1 0 14.42 17.36"/>'
  + '<path d="M18.56 8.96L25.6 18.56M18.56 18.56L25.6 8.96"/></g><g fill="#fff" opacity=".85">'
  + '<rect x="9.6" y="24.48" width="2.24" height="2.24" rx=".7"/><rect x="14.4" y="23.52" width="3.2" height="3.2" rx=".7"/>'
  + '<rect x="19.2" y="22.56" width="4.16" height="4.16" rx=".7"/></g></svg>';

function shellEl(tag, props, ...kids) {
  const e = document.createElement(tag);
  if (props) for (const [k, v] of Object.entries(props)) {
    if (k.startsWith("aria-") || k === "role") e.setAttribute(k, v);
    else e[k] = v;
  }
  for (const kid of kids) if (kid != null && kid !== false) e.append(kid);
  return e;
}

// The theme: the system's (the default), or light or dark whatever the system says; kept in this browser. The page's
// <head> sets it before anything is drawn; this keeps it and the sidebar's button in step.
const THEMES = { system: ["contrast", "As the system"], light: ["sun", "Light"], dark: ["moon", "Dark"] };
function themeNow() { try { const t = localStorage.getItem("cxscale.theme"); return t in THEMES ? t : "system"; } catch (e) { return "system"; } }
function setTheme(t) {
  try { if (t === "system") localStorage.removeItem("cxscale.theme"); else localStorage.setItem("cxscale.theme", t); } catch (e) { /* private window */ }
  if (t === "system") delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = t;
  document.querySelectorAll(".theme-btn").forEach(drawThemeBtn);
}
function drawThemeBtn(b) {
  const t = themeNow(), keys = Object.keys(THEMES), next = keys[(keys.indexOf(t) + 1) % keys.length];
  b.replaceChildren(shellEl("span", { className: "nav-ico" }, ico(THEMES[t][0])), shellEl("span", { className: "nav-text", textContent: `Theme: ${THEMES[t][1].toLowerCase()}` }));
  b.title = `Theme: ${THEMES[t][1].toLowerCase()}. Click for ${THEMES[next][1].toLowerCase()}`;
  b.setAttribute("aria-label", b.title);
  b.onclick = () => setTheme(next);
}

// The sidebar. ``active`` is the page (sets, printer, library, minifigure, learn or start); ``state`` is /api/state
// (or null while it loads). On the mini figures page the links go back to the main window.
function renderSidebar(active, state) {
  const box = document.getElementById("sidebar");
  if (!box) return;
  const here = location.pathname === "/" ? "" : "/";
  const setup = state ? state.setup : null;
  const needs = setup ? (!setup.ldraw) + (!setup.blender) + (state.sets.length ? 0 : 1) : 0;
  const items = [
    ...(needs ? [["start", "Get started", here + "#start", "start"]] : []),
    ["sets", "Sets", here + "#sets", "sets"],
    ["printer", "Printer", here + "#printer", "printer"],
    ["library", "Parts library", here + "#library", "library"],
    ["minifigure", "Mini figures", "/minifigure", "minifigure"],
    ["learn", "Learn", here + "#learn", "learn"],
  ];
  const held = state && state.paused ? state.paused.length : 0;          // builds paused, waiting to carry on
  const heldTitle = `${held} build${held === 1 ? "" : "s"} paused: carry on from the set's Build queue`;
  const nav = shellEl("nav", { className: "nav", "aria-label": "Sections" }, ...items.map(([v, text, href, icon]) => {
    const a = shellEl("a", { href, title: text, className: "nav-item" + (v === "start" ? " nav-start" : "") },   // the title: a tooltip when only the icons show
      shellEl("span", { className: "nav-ico" }, ico(icon)), shellEl("span", { className: "nav-text", textContent: text }),
      v === "start" ? shellEl("span", { className: "nav-badge", textContent: String(needs) })
        : v === "sets" && held ? shellEl("span", { className: "nav-badge paused", textContent: String(held), title: heldTitle, "aria-label": heldTitle }) : null);
    if (v === active) a.setAttribute("aria-current", "page");
    return a;
  }));

  const status = shellEl("div", { className: "status", "aria-label": "Status", role: "group" });
  if (setup) {
    const pr = state.printer || {};
    const row = (ok, label, value, href, title) => shellEl(href ? "a" : "div", { className: "status-row" + (ok ? " ok" : " bad"), href: href || undefined, title: title || "" },
      shellEl("i", { "aria-hidden": "true" }), shellEl("span", { className: "status-k", textContent: label }),
      shellEl("span", { className: "status-v", textContent: value }));
    status.append(
      shellEl("div", { className: "status-head", textContent: "System" }),
      row(!!setup.ldraw, "LDraw", setup.ldraw ? "Ready" : "Missing", setup.ldraw ? null : here + "#library", setup.ldraw || "The LDraw parts library: set it up under Parts library"),
      row(!!setup.blender, "Blender", setup.blender ? "Ready" : "Missing", setup.blender ? null : here + "#library", setup.blender || "Blender repairs the parts: set it up under Parts library"),
      row(true, pr.name || "Printer", (pr.bed_mm || setup.bed_mm).map(Number).join("×"), here + "#printer", "The printer the plates are made for"));
  } else status.append(shellEl("div", { className: "skeleton", style: "width:70%" }), shellEl("div", { className: "skeleton", style: "width:50%" }));

  const brand = shellEl("a", { className: "brand", href: here + "#sets",       // the name read out starts with what it shows
    "aria-label": state && state.version ? `CXscale v${state.version}, home` : "CXscale, home" });
  brand.innerHTML = BRAND_MARK;
  brand.append(shellEl("span", { className: "brand-name" }, "CX", shellEl("b", { textContent: "scale" })), " ",   // (not drawn: it's a flex box)
    state && state.version ? shellEl("span", { className: "brand-ver", textContent: "v" + state.version }) : null);
  const theme = shellEl("button", { type: "button", className: "theme-btn nav-item" });
  drawThemeBtn(theme);
  box.replaceChildren(brand, nav, shellEl("div", { className: "sidebar-fill" }), theme, status);
}

// LDraw or Blender missing: a banner saying so, with a button to where they're set up (a set's page, Mini figures).
// Null when both are there.
function setupBanner(setup, href = "#library") {
  if (!setup || (setup.ldraw && setup.blender)) return null;
  const what = !setup.ldraw && !setup.blender ? "The LDraw parts library and Blender are" : !setup.ldraw ? "The LDraw parts library is" : "Blender is";
  return shellEl("div", { className: "banner", role: "status" },
    shellEl("span", {}, shellEl("b", { textContent: "Setup needed. " }), `${what} missing, so nothing can be built yet.`),
    shellEl("a", { className: "btn primary small", href, textContent: "Set it up" }));
}

// How to start CXscale again on this computer: what setup added (a shortcut on Windows, an app or menu entry
// elsewhere), or the starter in CXscale's folder
function startAgain() {
  const win = /Win/.test(navigator.userAgentData ? navigator.userAgentData.platform : navigator.platform || navigator.userAgent);
  return win ? "start it again from its shortcut (or CXscale.bat in CXscale's folder)"
    : "start it again from your applications (or ./CXscale.sh in CXscale's folder)";
}
