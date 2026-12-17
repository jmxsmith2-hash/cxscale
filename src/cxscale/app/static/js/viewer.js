// The window's 3D views, with three.js (bundled, so it works offline). Loaded only when a view is shown.
//   brickView(box, scale): a 2x4 brick at the chosen scale beside a faint 1x one, for the set page's hero.
//   partDialog({...}): one built part, fetched from the build as STL, in a dialog you can turn and zoom.
//   modelView(box, scene, opts): the whole set put together, printed pieces solid and the rest see-through, beside
//     things of known size, on its own page.
import * as THREE from "../vendor/three.module.min.js";

const still = matchMedia("(prefers-reduced-motion: reduce)").matches;

// ---- a small stage: renderer, lights, a soft shadow, and an orbit you drag ----
// zoom: the wheel zooms (``"far"``: much further both ways, for a whole model); pan: right-drag, shift-drag or two
// fingers move the view, and the arrow keys turn it (with shift, move it), + and - zoom. keep: when its box leaves
// the page the stage only stops, to be put in another box (``attach``), rather than thrown away: a new stage costs a
// WebGL context and its shaders compiled again, most of the time it takes to open a set.
function makeStage(box, { zoom = false, ground = true, pan = false, keep = false } = {}) {
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "low-power" });
  renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 2));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.05;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  box.prepend(renderer.domElement);

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(32, 1, 0.1, 5000);
  scene.add(new THREE.HemisphereLight(0xffffff, 0x8a93b8, 1.6));
  const key = new THREE.DirectionalLight(0xffffff, 2.4);
  key.castShadow = true;
  key.shadow.mapSize.set(pan ? 2048 : 1024, pan ? 2048 : 1024);
  key.shadow.radius = 6;
  scene.add(key, key.target);
  const rim = new THREE.DirectionalLight(0xbfd4ff, 1.1);
  scene.add(rim);
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.ShadowMaterial({ opacity: 0.22 }));
  floor.rotation.x = -Math.PI / 2;
  floor.receiveShadow = true;
  floor.visible = ground;
  scene.add(floor);

  const far = zoom === "far";
  const zoomMin = far ? 0.04 : 0.35, zoomMax = far ? 8 : 4;
  const START = { theta: -0.75, phi: 1.05 };
  const orbit = { theta: START.theta, phi: START.phi, zoom: 1, fit: 1.25, target: new THREE.Vector3(), home: new THREE.Vector3(), radius: 10, bounds: null };
  let auto = !still, dragging = false, panning = false, lastX = 0, lastY = 0, idle = 0;
  const el = renderer.domElement;
  const touches = new Map();
  let pinch = 0;
  const zoomBy = f => { orbit.zoom = Math.min(zoomMax, Math.max(zoomMin, orbit.zoom * f)); };
  // move the target across the screen by (dx, dy) pixels, at the distance the camera is from it
  function panBy(dx, dy) {
    const d = camera.position.distanceTo(orbit.target);
    const per = 2 * d * Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)) / (el.clientHeight || 1);
    const right = new THREE.Vector3().setFromMatrixColumn(camera.matrix, 0);
    const up = new THREE.Vector3().setFromMatrixColumn(camera.matrix, 1);
    orbit.target.addScaledVector(right, -dx * per).addScaledVector(up, dy * per);
  }
  el.setAttribute("role", "img");
  el.setAttribute("aria-label", pan ? "3D view. Arrow keys turn it, with shift they move it; + and - zoom; Home puts it back." : "3D view");
  if (pan) {
    el.tabIndex = 0;
    el.addEventListener("contextmenu", e => e.preventDefault());
    el.addEventListener("keydown", e => {
      const step = 0.08, px = 30;
      const moves = { ArrowLeft: [1, 0], ArrowRight: [-1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] };
      if (moves[e.key]) {
        const [x, y] = moves[e.key];
        if (e.shiftKey) panBy(-x * px, y * px);
        else { orbit.theta += x * step; orbit.phi = Math.min(1.55, Math.max(0.05, orbit.phi - y * step)); }
      } else if (e.key === "+" || e.key === "=") zoomBy(1 / 1.15);
      else if (e.key === "-" || e.key === "_") zoomBy(1.15);
      else if (e.key === "Home" || e.key === "0") { reset(); e.preventDefault(); return; }
      else return;
      e.preventDefault(); auto = false; idle = performance.now();
    });
  }
  el.addEventListener("pointerdown", e => {
    touches.set(e.pointerId, { x: e.clientX, y: e.clientY });
    dragging = true; auto = false; lastX = e.clientX; lastY = e.clientY;
    panning = pan && (e.button === 2 || e.button === 1 || e.shiftKey || touches.size > 1);
    if (touches.size === 2) { const [a, b] = [...touches.values()]; pinch = Math.hypot(a.x - b.x, a.y - b.y); lastX = (a.x + b.x) / 2; lastY = (a.y + b.y) / 2; }
    el.setPointerCapture(e.pointerId);
  });
  el.addEventListener("pointermove", e => {
    if (!dragging || !touches.has(e.pointerId)) return;
    touches.set(e.pointerId, { x: e.clientX, y: e.clientY });
    let x = e.clientX, y = e.clientY;
    if (touches.size === 2) {
      const [a, b] = [...touches.values()];
      const d = Math.hypot(a.x - b.x, a.y - b.y);
      if (zoom && pinch) zoomBy(pinch / d);
      pinch = d; x = (a.x + b.x) / 2; y = (a.y + b.y) / 2;
    }
    if (panning) panBy(x - lastX, y - lastY);
    else {
      orbit.theta -= (x - lastX) * 0.008;
      orbit.phi = Math.min(pan ? 1.55 : 1.5, Math.max(pan ? 0.05 : 0.15, orbit.phi - (y - lastY) * 0.008));
    }
    lastX = x; lastY = y;
  });
  const up = e => {
    touches.delete(e.pointerId);
    if (touches.size === 1) { const [a] = [...touches.values()]; lastX = a.x; lastY = a.y; panning = false; return; }
    if (touches.size) return;
    dragging = panning = false; idle = performance.now();
  };
  el.addEventListener("pointerup", up);
  el.addEventListener("pointercancel", up);
  if (zoom) el.addEventListener("wheel", e => { e.preventDefault(); zoomBy(1 + Math.sign(e.deltaY) * 0.1); auto = false; idle = performance.now(); }, { passive: false });

  // aim the camera so a sphere of ``radius`` round ``center`` fills the view; the light and shadow follow.
  // With ``bounds`` ({ lo, hi }, a box), the view fits that box instead, from every side it turns to: a long, low
  // model fills the view rather than sitting small in the middle of its sphere.
  function frame(center, radius, distance = 1.25, bounds = null) {
    orbit.target.copy(center);
    orbit.home.copy(center);
    orbit.radius = radius;
    orbit.fit = distance;
    orbit.bounds = bounds;
    fitAt = 0;
    floor.scale.set(radius * 12, radius * 12, 1);
    key.position.set(center.x + radius * 2, center.y + radius * 4, center.z + radius * 3);
    key.target.position.copy(center);
    const c = key.shadow.camera;
    c.left = c.bottom = -radius * 2.5; c.right = c.top = radius * 2.5; c.near = 0.1; c.far = radius * 12;
    c.updateProjectionMatrix();
    rim.position.set(center.x - radius * 3, center.y + radius, center.z - radius * 2);
    camera.near = Math.max(0.05, radius / 200);
    camera.far = Math.max(5000, radius * 60);
    camera.updateProjectionMatrix();
  }
  // back to where it started: the whole thing in view, turning
  function reset() {
    orbit.target.copy(orbit.home); orbit.theta = START.theta; orbit.phi = START.phi; orbit.zoom = 1;
    auto = !still;
  }

  // how far the camera must be for the box to fit, from the start's height, turned all the way round
  let fitAt = 0;
  function boxDistance() {
    const { lo, hi } = orbit.bounds, t = orbit.home;
    const tanV = Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)), tanH = tanV * camera.aspect;
    const corners = [];
    for (const x of [lo.x, hi.x]) for (const y of [lo.y, hi.y]) for (const z of [lo.z, hi.z]) corners.push([x - t.x, y - t.y, z - t.z]);
    const phi = START.phi, sp = Math.sin(phi), cp = Math.cos(phi);
    let d = 0;
    for (let i = 0; i < 36; i++) {
      const th = i * Math.PI / 18, st = Math.sin(th), ct = Math.cos(th);
      const back = [sp * st, cp, sp * ct];                 // from the target towards the camera
      const right = [ct, 0, -st];
      const up = [-cp * st, sp, -cp * ct];
      for (const c of corners) {
        const dot = v => c[0] * v[0] + c[1] * v[1] + c[2] * v[2];
        const z = dot(back);
        d = Math.max(d, z + Math.abs(dot(right)) / tanH, z + Math.abs(dot(up)) / tanV);
      }
    }
    return d;
  }

  function size() {
    const w = box.clientWidth || 300, h = box.clientHeight || 200;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    fitAt = 0;
  }
  const ro = new ResizeObserver(size);
  ro.observe(box);
  size();

  let visible = true, raf = 0, before = null, after = null;
  const io = new IntersectionObserver(es => { visible = es[0].isIntersecting; if (visible && !raf) raf = requestAnimationFrame(tick); });
  io.observe(box);
  // the stage moved to ``to`` (a stage kept for another page): seen from the start again
  function attach(to) {
    ro.disconnect(); io.disconnect();
    box = to;
    box.prepend(el);
    ro.observe(box); io.observe(box);
    size();
    reset();
    idle = 0; dragging = panning = false; touches.clear();
    if (!raf) raf = requestAnimationFrame(tick);
  }
  function tick(t) {
    raf = 0;
    if (!box.isConnected) { if (keep) { ro.disconnect(); io.disconnect(); } else dispose(); return; }
    if (!visible) return;
    if (!auto && !dragging && !still && t - idle > (pan ? 15000 : 4000)) auto = true;
    if (auto) orbit.theta += 0.0035;
    if (before) before(t);
    // far enough that the sphere fits both ways: a tall view is narrower across than up and down
    const half = Math.min(THREE.MathUtils.degToRad(camera.fov / 2), Math.atan(Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)) * camera.aspect));
    if (orbit.bounds && !fitAt) fitAt = boxDistance();
    const { theta, phi, target } = orbit, r = (orbit.bounds ? fitAt : orbit.radius / Math.sin(half)) * orbit.fit * orbit.zoom;
    camera.position.set(target.x + r * Math.sin(phi) * Math.sin(theta), target.y + r * Math.cos(phi), target.z + r * Math.sin(phi) * Math.cos(theta));
    camera.lookAt(target);
    camera.updateMatrixWorld();
    if (after) after();
    renderer.render(scene, camera);
    raf = requestAnimationFrame(tick);
  }
  function dispose() {
    cancelAnimationFrame(raf); ro.disconnect(); io.disconnect();
    scene.traverse(o => { if (o.geometry) o.geometry.dispose(); if (o.material) o.material.dispose(); });
    renderer.dispose();
  }
  raf = requestAnimationFrame(tick);
  return { scene, camera, canvas: el, frame, reset, dispose, attach, onFrame: f => { before = f; }, afterMove: f => { after = f; },
    stopSpin: () => { auto = false; idle = performance.now(); },
    moveTo: p => { orbit.target.copy(p); zoomBy(0.6); } };
}

// ---- the 2x4 brick, drawn from its sizes (mm at 1x): no files needed ----
function brickGroup(material) {
  const g = new THREE.Group();
  const W = 16, L = 32, H = 9.6, wall = 1.2, top = 1.0;
  const add = (geo, x, y, z) => { const m = new THREE.Mesh(geo, material); m.position.set(x, y, z); m.castShadow = m.receiveShadow = true; g.add(m); };
  add(new THREE.BoxGeometry(W, top, L), 0, H - top / 2, 0);                           // the top
  add(new THREE.BoxGeometry(wall, H - top, L), -W / 2 + wall / 2, (H - top) / 2, 0);   // the long walls
  add(new THREE.BoxGeometry(wall, H - top, L), W / 2 - wall / 2, (H - top) / 2, 0);
  add(new THREE.BoxGeometry(W - 2 * wall, H - top, wall), 0, (H - top) / 2, -L / 2 + wall / 2);   // the ends
  add(new THREE.BoxGeometry(W - 2 * wall, H - top, wall), 0, (H - top) / 2, L / 2 - wall / 2);
  const stud = new THREE.CylinderGeometry(2.4, 2.4, 1.8, 40);
  for (const x of [-4, 4]) for (const z of [-12, -4, 4, 12]) add(stud, x, H + 0.9, z);
  // the tubes underneath: a ring, turned from its outline
  const tube = new THREE.LatheGeometry([new THREE.Vector2(2.4, 0), new THREE.Vector2(3.255, 0), new THREE.Vector2(3.255, H - top), new THREE.Vector2(2.4, H - top)], 40);
  for (const z of [-8, 0, 8]) add(tube, 0, 0, z);
  return g;
}

// one for the window: each set page takes it over (``makeStage``'s keep)
let hero = null;

export function brickView(box, scale) {
  if (hero) {
    hero.stage.attach(box);
    hero.jump(scale);
    return hero.view;
  }
  const stage = makeStage(box, { zoom: false, keep: true });
  const plastic = new THREE.MeshPhysicalMaterial({ color: 0xffffff, roughness: 0.32, clearcoat: 0.7, clearcoatRoughness: 0.25, sheen: 0.2 });
  const ghostMat = new THREE.MeshPhysicalMaterial({ color: 0xffd166, roughness: 0.4, clearcoat: 0.5, transparent: true, opacity: 0.9 });
  const big = brickGroup(plastic), small = brickGroup(ghostMat);
  stage.scene.add(big, small);
  let shown = scale, want = scale;
  function place(s) {
    big.scale.setScalar(s);
    small.position.set(8 * s + 14, 0, 16 * s - 16);           // the 1x one stands beside the big one's corner
    const width = 16 * s + 30, depth = 32 * s, height = 11.4 * s;
    const center = new THREE.Vector3(width / 2 - 8 * s - 4, height / 2.4, 0);
    stage.frame(center, Math.hypot(width, depth, height) / 2, 1.08);
  }
  place(shown);
  stage.onFrame(() => {
    if (Math.abs(shown - want) < 0.005) return;
    shown += (want - shown) * (still ? 1 : 0.14);           // grows to the new scale over a few frames
    place(shown);
  });
  const view = { setScale(s) { want = s; } };
  hero = { stage, view, jump(s) { shown = want = s; place(s); } };     // a new page: straight at its scale
  return view;
}

// ---- a built part, from its STL ----
function readStl(buf) {
  const dv = new DataView(buf);
  const n = dv.getUint32(80, true);
  if (84 + n * 50 !== buf.byteLength) throw new Error("not a binary STL");
  const pos = new Float32Array(n * 9), nor = new Float32Array(n * 9);
  for (let i = 0; i < n; i++) {
    const o = 84 + i * 50;
    const nx = dv.getFloat32(o, true), ny = dv.getFloat32(o + 4, true), nz = dv.getFloat32(o + 8, true);
    for (let v = 0; v < 3; v++) {
      const k = i * 9 + v * 3, p = o + 12 + v * 12;
      // the file is Z up (as it prints); three.js is Y up
      pos[k] = dv.getFloat32(p, true); pos[k + 1] = dv.getFloat32(p + 8, true); pos[k + 2] = -dv.getFloat32(p + 4, true);
      nor[k] = nx; nor[k + 1] = nz; nor[k + 2] = -ny;
    }
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  geo.setAttribute("normal", new THREE.BufferAttribute(nor, 3));
  return { geo, triangles: n };
}

function node(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }

// opts: set, scale, clearance, file (the part's file in the build), id, name, color (hex), dims (mm)
export function partDialog(opts) {
  const dlg = node("dialog", "viewer-dialog");
  dlg.setAttribute("aria-label", `${opts.id} ${opts.name} in 3D`);
  const head = node("div", "vd-head");
  const icon = node("span", "set-mark");
  icon.style.cssText = `--b1:${opts.color};--b2:${opts.color};width:2.5rem;height:2.5rem;border-radius:12px`;
  const titles = node("div");
  titles.append(node("h2", null, `${opts.id} ${opts.name}`), node("p", null, `${opts.scale}x · ${opts.clearanceName || opts.clearance} clearance · drag to turn, scroll to zoom`));
  const close = node("button", "btn small", "Close");
  close.type = "button";
  close.onclick = () => dlg.close();
  head.append(icon, titles, close);
  const stageBox = node("div", "vd-stage");
  const msg = node("div", "vd-msg", "Loading the part…");
  stageBox.append(msg);
  const foot = node("div", "vd-foot");
  if (opts.dims) foot.append(node("span", null, opts.dims.join(" × ") + " mm"));
  dlg.append(head, stageBox, foot);
  dlg.addEventListener("close", () => dlg.remove());
  dlg.addEventListener("click", e => { if (e.target === dlg) dlg.close(); });
  document.body.append(dlg);
  dlg.showModal();

  const q = new URLSearchParams({ set: opts.set, scale: opts.scale, clearance: opts.clearance, file: opts.file });
  fetch("/api/part-mesh?" + q, { headers: { "X-CXscale": "1" } })
    .then(async r => { if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText); return r.arrayBuffer(); })
    .then(buf => {
      const { geo, triangles } = readStl(buf);
      geo.computeBoundingBox();
      const bb = geo.boundingBox, c = bb.getCenter(new THREE.Vector3());
      geo.translate(-c.x, -bb.min.y, -c.z);                  // stand it on the floor, in the middle
      const stage = makeStage(stageBox, { zoom: true });
      const mesh = new THREE.Mesh(geo, new THREE.MeshPhysicalMaterial({ color: new THREE.Color(opts.color), roughness: 0.38, clearcoat: 0.5, clearcoatRoughness: 0.3 }));
      mesh.castShadow = mesh.receiveShadow = true;
      stage.scene.add(mesh);
      const size = bb.getSize(new THREE.Vector3());
      stage.frame(new THREE.Vector3(0, size.y / 2, 0), size.length() / 2, 1.2);
      msg.remove();
      foot.append(node("span", null, triangles.toLocaleString() + " triangles"));
    })
    .catch(e => { msg.textContent = "Couldn't show this part: " + e.message; });
}

// ---- the whole set, put together ----
// A part's shape from the server (see sets/model3d.py): "CXG1", corner and triangle counts, corners, triangles;
// then, for a printed part or one with stickers, "PNT1", the print's triangle count, corners and colours.
// Drawn with each corner's normal the average of the faces round it that meet at under 35° (so studs look round
// and box edges stay sharp). Returns { geo, print } (print: null when the part has none).
function readGeometry(buf) {
  const dv = new DataView(buf);
  if (buf.byteLength < 12 || dv.getUint32(0, true) !== 0x31475843) throw new Error("not a part shape");
  const nv = dv.getUint32(4, true), nt = dv.getUint32(8, true);
  const v = new Float32Array(buf, 12, nv * 3), f = new Uint32Array(buf, 12 + nv * 12, nt * 3);
  const fn = new Float32Array(nt * 3);              // each face's normal, as long as twice its area
  for (let t = 0; t < nt; t++) {
    const a = f[t * 3] * 3, b = f[t * 3 + 1] * 3, c = f[t * 3 + 2] * 3;
    const ux = v[b] - v[a], uy = v[b + 1] - v[a + 1], uz = v[b + 2] - v[a + 2];
    const wx = v[c] - v[a], wy = v[c + 1] - v[a + 1], wz = v[c + 2] - v[a + 2];
    fn[t * 3] = uy * wz - uz * wy; fn[t * 3 + 1] = uz * wx - ux * wz; fn[t * 3 + 2] = ux * wy - uy * wx;
  }
  const deg = new Uint32Array(nv + 1);              // the faces round each corner
  for (let i = 0; i < nt * 3; i++) deg[f[i] + 1]++;
  for (let i = 0; i < nv; i++) deg[i + 1] += deg[i];
  const round = new Uint32Array(nt * 3), fill = deg.slice(0, nv);
  for (let i = 0; i < nt * 3; i++) round[fill[f[i]]++] = (i / 3) | 0;
  const len = t => Math.hypot(fn[t * 3], fn[t * 3 + 1], fn[t * 3 + 2]) || 1;
  const crease = Math.cos(THREE.MathUtils.degToRad(35));
  const pos = new Float32Array(nt * 9), nor = new Float32Array(nt * 9);
  for (let t = 0; t < nt; t++) {
    const lt = len(t);
    for (let k = 0; k < 3; k++) {
      const vi = f[t * 3 + k], o = t * 9 + k * 3;
      pos[o] = v[vi * 3]; pos[o + 1] = v[vi * 3 + 1]; pos[o + 2] = v[vi * 3 + 2];
      let nx = 0, ny = 0, nz = 0;
      for (let j = deg[vi]; j < deg[vi + 1]; j++) {
        const g = round[j];
        const dot = (fn[t * 3] * fn[g * 3] + fn[t * 3 + 1] * fn[g * 3 + 1] + fn[t * 3 + 2] * fn[g * 3 + 2]) / (lt * len(g));
        if (g === t || dot > crease) { nx += fn[g * 3]; ny += fn[g * 3 + 1]; nz += fn[g * 3 + 2]; }
      }
      const l = Math.hypot(nx, ny, nz) || 1;
      nor[o] = nx / l; nor[o + 1] = ny / l; nor[o + 2] = nz / l;
    }
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  geo.setAttribute("normal", new THREE.BufferAttribute(nor, 3));
  let at = 12 + nv * 12 + nt * 12, print = null;
  if (buf.byteLength >= at + 8 && dv.getUint32(at, true) === 0x31544e50) {        // "PNT1"
    const np = dv.getUint32(at + 4, true);
    at += 8;
    const corners = new Float32Array(buf.slice(at, at + np * 36));
    const rgb = new Uint32Array(buf.slice(at + np * 36, at + np * 40));
    const cols = new Float32Array(np * 9), c = new THREE.Color();
    for (let t = 0; t < np; t++) {
      c.setHex(rgb[t]);
      for (let k = 0; k < 3; k++) cols.set([c.r, c.g, c.b], t * 9 + k * 3);
    }
    print = new THREE.BufferGeometry();
    print.setAttribute("position", new THREE.BufferAttribute(corners, 3));
    print.setAttribute("color", new THREE.BufferAttribute(cols, 3));
    print.computeVertexNormals();
  }
  return { geo, print };
}

const shapes = new Map();       // part -> a promise of its geometry, kept while the window is open
function shapeOf(pid) {
  if (!shapes.has(pid)) {
    shapes.set(pid, fetch("/api/part-geometry/" + encodeURIComponent(pid), { headers: { "X-CXscale": "1" } })
      .then(r => { if (!r.ok) throw new Error(r.statusText); return r.arrayBuffer(); })
      .then(readGeometry)
      .catch(e => { shapes.delete(pid); throw e; }));
  }
  return shapes.get(pid);
}

// things everyone knows the size of, in millimetres, each standing on the floor round its own middle
function minifigure(col) {
  const g = new THREE.Group();
  const mat = hex => new THREE.MeshPhysicalMaterial({ color: new THREE.Color(hex), roughness: 0.35, clearcoat: 0.5 });
  const skin = mat(col("yellow")), shirt = mat(col("red")), trousers = mat(col("blue"));
  const add = (geo, m, x, y, z, rz = 0) => { const o = new THREE.Mesh(geo, m); o.position.set(x, y, z); o.rotation.z = rz; o.castShadow = o.receiveShadow = true; g.add(o); return o; };
  for (const x of [-3.9, 3.9]) add(new THREE.BoxGeometry(7.4, 12, 7.8), trousers, x, 6, 0);           // legs
  add(new THREE.BoxGeometry(15.6, 3.2, 7.8), trousers, 0, 13.6, 0);                                   // hips
  add(new THREE.CylinderGeometry(6.2 * Math.SQRT2, 7.8 * Math.SQRT2, 12.8, 4, 1).scale(1, 1, 0.5).rotateY(Math.PI / 4), shirt, 0, 21.6, 0);
  for (const s of [-1, 1]) {
    add(new THREE.CylinderGeometry(2.1, 2.4, 10.5, 16), shirt, s * 8.4, 22, 0, s * 0.12);            // arms
    add(new THREE.CylinderGeometry(1.6, 1.6, 3, 16), skin, s * 9.2, 15.6, 1.2);                       // hands
  }
  add(new THREE.CylinderGeometry(2.6, 2.6, 1, 20), skin, 0, 28.5, 0);                                  // neck
  add(new THREE.CylinderGeometry(4.8, 4.8, 8.8, 32), skin, 0, 33.4, 0);                                // head
  add(new THREE.CylinderGeometry(2.4, 2.4, 1.7, 24), skin, 0, 38.65, 0);                               // its stud
  return { group: g, size: [15.6, 7.8, 39.5], label: "Mini figure · 4 cm" };
}
function sodaCan(col) {
  const outline = [[0, 0], [26, 0], [30, 2], [33, 9], [33, 111], [28, 120], [27, 122], [0, 122]].map(([x, y]) => new THREE.Vector2(x, y));
  const m = new THREE.Mesh(new THREE.LatheGeometry(outline, 48), new THREE.MeshStandardMaterial({ color: new THREE.Color(col("light-bluish-gray")), metalness: 0.75, roughness: 0.28 }));
  m.castShadow = m.receiveShadow = true;
  const g = new THREE.Group(); g.add(m);
  return { group: g, size: [66, 66, 122], label: "Soda can · 12.2 cm" };
}
function bankCard(col) {
  const m = new THREE.Mesh(new THREE.BoxGeometry(85.6, 0.76, 53.98), new THREE.MeshPhysicalMaterial({ color: new THREE.Color(col("dark-blue")), roughness: 0.3, clearcoat: 0.6 }));
  m.position.y = 0.38; m.castShadow = m.receiveShadow = true;
  const g = new THREE.Group(); g.add(m);
  return { group: g, size: [85.6, 53.98, 0.76], label: "Bank card · 8.6 cm" };
}
function ruler(col) {
  const g = new THREE.Group();
  const body = new THREE.Mesh(new THREE.BoxGeometry(300, 2, 30), new THREE.MeshStandardMaterial({ color: new THREE.Color(col("tan")), roughness: 0.6 }));
  body.position.y = 1; body.castShadow = body.receiveShadow = true; g.add(body);
  const tick = new THREE.BoxGeometry(0.6, 0.2, 1);
  const marks = new THREE.InstancedMesh(tick, new THREE.MeshBasicMaterial({ color: new THREE.Color(col("black")) }), 301);
  const m = new THREE.Matrix4();
  for (let i = 0; i <= 300; i++) {
    const long = i % 10 === 0 ? 9 : i % 5 === 0 ? 6 : 3.5;
    m.makeScale(1, 1, long).setPosition(i - 150, 2.1, -15 + long / 2);
    marks.setMatrixAt(i, m);
  }
  g.add(marks);
  return { group: g, size: [300, 30, 2], label: "30 cm ruler" };
}

// scene: the server's ModelScene. opts: colors (name -> hex), onProgress(done, total), onPick(piece | null)
// Returns { ready (a promise), update({ unprinted: "ghost"|"solid"|"hide", step, focus, compare: Set }), reset() }
export function modelView(box, data, opts = {}) {
  const col = name => (opts.colors && opts.colors[name]) || "#9BA19D";
  const stage = makeStage(box, { zoom: "far", pan: true });
  const k = data.mm_per_ldu;
  // both sides: LDraw doesn't wind every face the same way round (its primitives turn some over)
  const solid = new THREE.MeshPhysicalMaterial({ color: 0xffffff, roughness: 0.34, clearcoat: 0.55, clearcoatRoughness: 0.25, side: THREE.DoubleSide });
  const glass = new THREE.MeshPhysicalMaterial({ color: 0xffffff, roughness: 0.08, clearcoat: 1, transparent: true, opacity: 0.55, depthWrite: false, side: THREE.DoubleSide });
  const ghost = new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.6, transparent: true, opacity: 0.16, depthWrite: false, side: THREE.DoubleSide });
  const faint = ghost.clone(); faint.opacity = 0.05;
  const mats = { solid, glass, ghost, faint };
  // a print or sticker: on the part's own surface, drawn just in front of it
  const paint = new THREE.MeshPhysicalMaterial({ vertexColors: true, roughness: 0.34, clearcoat: 0.55, side: THREE.DoubleSide,
    polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2 });

  // the model's box in LDraw units, every piece (so it doesn't move as the steps go by)
  const lo = new THREE.Vector3(Infinity, Infinity, Infinity), hi = new THREE.Vector3(-Infinity, -Infinity, -Infinity);
  const mats4 = data.pieces.map(p => new THREE.Matrix4().set(...p.matrix));
  data.pieces.forEach((p, i) => {
    const [a, b] = data.parts[p.part];
    for (const x of [a[0], b[0]]) for (const y of [a[1], b[1]]) for (const z of [a[2], b[2]]) {
      const c = new THREE.Vector3(x, y, z).applyMatrix4(mats4[i]);
      lo.min(c); hi.max(c);
    }
  });
  if (!data.pieces.length) lo.set(0, 0, 0), hi.set(0, 0, 0);
  const W = (hi.x - lo.x) * k, D = (hi.z - lo.z) * k, Hh = (hi.y - lo.y) * k;
  // LDraw's y is down: turned over about x, the model's top is up, its middle over the origin and its bottom on the floor
  function place(group, at, x0 = 0) {
    group.scale.setScalar(at);
    group.rotation.x = Math.PI;
    group.position.set(x0 - (lo.x + hi.x) / 2 * at, hi.y * at, (lo.z + hi.z) / 2 * at);
  }
  const model = new THREE.Group(), small = new THREE.Group();
  place(model, k);
  stage.scene.add(model, small);

  const geos = {};
  let state = { unprinted: "ghost", step: Infinity, focus: "", compare: new Set() };
  const meshes = [];
  function printed(part, list) {
    const im = new THREE.InstancedMesh(geos[part].print, paint, list.length);
    list.forEach((i, n) => im.setMatrixAt(n, mats4[i]));
    im.userData.pieces = list;
    im.computeBoundingSphere();
    meshes.push(im);
    return im;
  }
  function draw() {
    for (const m of meshes.splice(0)) { m.parent.remove(m); m.dispose(); }
    const groups = new Map();         // "part|material" -> the pieces drawn so
    data.pieces.forEach((p, i) => {
      if (!geos[p.part] || p.step >= state.step) return;
      const off = state.focus && p.color !== state.focus;
      if (!p.printed && state.unprinted === "hide" && !off) return;
      const kind = off ? "faint" : (!p.printed && state.unprinted === "ghost") ? "ghost" : p.trans ? "glass" : "solid";
      const key = p.part + "|" + kind;
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(i);
    });
    const c = new THREE.Color();
    for (const [key, list] of groups) {
      const [part, kind] = key.split("|");
      const im = new THREE.InstancedMesh(geos[part].geo, mats[kind], list.length);
      list.forEach((i, n) => { im.setMatrixAt(n, mats4[i]); im.setColorAt(n, c.set(data.pieces[i].hex)); });
      im.castShadow = kind === "solid" || kind === "glass";
      im.receiveShadow = kind === "solid";
      im.userData.pieces = list;
      im.renderOrder = kind === "solid" ? 0 : 1;
      im.computeBoundingSphere();
      model.add(im); meshes.push(im);
      if (geos[part].print && (kind === "solid" || kind === "glass")) model.add(printed(part, list));
    }
    if (state.compare.has("set1x") && data.scale !== 1) {
      const per = new Map();
      data.pieces.forEach((p, i) => { if (geos[p.part]) { if (!per.has(p.part)) per.set(p.part, []); per.get(p.part).push(i); } });
      for (const [part, list] of per) {
        const im = new THREE.InstancedMesh(geos[part].geo, solid, list.length);
        list.forEach((i, n) => { im.setMatrixAt(n, mats4[i]); im.setColorAt(n, c.set(data.pieces[i].hex)); });
        im.castShadow = im.receiveShadow = true;
        im.computeBoundingSphere();
        small.add(im); meshes.push(im);
        if (geos[part].print) small.add(printed(part, list));
      }
    }
  }

  // the things beside it
  const things = {};
  const brick = brickGroup(new THREE.MeshPhysicalMaterial({ color: new THREE.Color(col("red")), roughness: 0.32, clearcoat: 0.7, clearcoatRoughness: 0.25 }));
  things.brick = { group: brick, size: [16, 32, 11.4], label: "2×4 brick at 1x" };
  things.figure = minifigure(col);
  things.can = sodaCan(col);
  things.card = bankCard(col);
  things.ruler = ruler(col);
  const k1 = 0.4;
  things.set1x = { group: small, size: [W / k * k1, D / k * k1, Hh / k * k1], label: `The set at 1x · ${mm1(W / k * k1)} × ${mm1(D / k * k1)} × ${mm1(Hh / k * k1)} mm` };
  for (const [name, t] of Object.entries(things)) { if (name !== "set1x") stage.scene.add(t.group); t.group.visible = false; }
  const grid = new THREE.Group();
  stage.scene.add(grid);

  const labels = new Map();
  function label(name, text) {
    let e = labels.get(name);
    if (!e) {
      e = document.createElement("span");
      e.className = "view-label num";
      e.style.cssText = "bottom:auto;left:0;top:0;transform:translate(-50%,-100%);white-space:nowrap";
      box.append(e); labels.set(name, e);
    }
    e.textContent = text;
    return e;
  }

  // lay the chosen things out in a row to the model's right (the ruler in front of it), then frame them all
  let gridStep = 10;
  function arrange() {
    const gap = Math.max(12, Math.min(W, D) * 0.08);
    let x = W / 2 + gap * 1.5, far = { x: W / 2, z: D / 2, h: Hh };
    for (const name of ["set1x", "brick", "figure", "can", "card"]) {
      const t = things[name], on = state.compare.has(name) && !(name === "set1x" && data.scale === 1);
      t.group.visible = on;
      if (!on) continue;
      const [w, d, h] = t.size;
      if (name === "set1x") place(small, k1, x + w / 2);
      else t.group.position.set(x + w / 2, 0, 0);
      t.top = new THREE.Vector3(x + w / 2, h, 0);
      x += w + gap;
      far = { x: Math.max(far.x, x), z: Math.max(far.z, d / 2), h: Math.max(far.h, h) };
    }
    const r = things.ruler, ron = state.compare.has("ruler");
    r.group.visible = ron;
    if (ron) {
      r.group.position.set(-W / 2 + 150, 0, D / 2 + gap + 15);
      r.top = new THREE.Vector3(-W / 2 + 150, 2, D / 2 + gap + 15);
      far = { x: Math.max(far.x, -W / 2 + 300), z: Math.max(far.z, D / 2 + gap + 30), h: far.h };
    }
    const left = -W / 2, span = Math.max(far.x - left, 2 * far.z);
    const center = new THREE.Vector3((left + far.x) / 2, far.h / 3, 0);
    // the light and shadow from a sphere round it all; the view fits its box, from all the way round
    stage.frame(center, Math.max(far.x - left, Math.hypot(2 * far.z, far.h) * 1.2) / 2, 1.04,
      { lo: new THREE.Vector3(left, 0, -far.z), hi: new THREE.Vector3(far.x, far.h, far.z) });
    // a grid on the floor, in squares of a round size
    const steps = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000];
    gridStep = steps.find(s => span / s <= 30) || 1000;
    const n = Math.ceil(span * 1.6 / gridStep / 2) * 2;
    for (const o of grid.children.splice(0)) { o.geometry.dispose(); o.material.dispose(); }
    const g = new THREE.GridHelper(n * gridStep, n, 0xffffff, 0xffffff);
    g.material.transparent = true; g.material.opacity = 0.12; g.material.depthWrite = false;
    g.renderOrder = -1;             // under the see-through pieces, not over them
    g.position.set(Math.round(center.x / gridStep) * gridStep, 0.01, 0);
    grid.add(g);
    for (const [name, e] of labels) if (name !== "model") e.hidden = !things[name] || !things[name].group.visible;
  }
  const modelLabel = () => `At ${data.scale_label} · ${mm1(W)} × ${mm1(D)} × ${mm1(Hh)} mm`;
  label("model", modelLabel());
  for (const [name, t] of Object.entries(things)) label(name, t.label).hidden = true;

  // each label over the top of its thing; one that would cover another goes up above it
  const v = new THREE.Vector3();
  stage.afterMove(() => {
    const w = box.clientWidth, h = box.clientHeight, placed = [];
    for (const [name, e] of labels) {
      if (e.hidden) continue;
      const top = name === "model" ? v.set(0, Hh, 0) : things[name].top ? v.copy(things[name].top) : null;
      if (!top) continue;
      top.project(stage.camera);
      const out = top.z > 1 || top.x < -1.1 || top.x > 1.1 || top.y < -1.1 || top.y > 1.1;
      e.style.visibility = out ? "hidden" : "";
      if (out) continue;
      // kept inside the view: a thing near the edge (on a narrow screen, most of them) no longer has its label cut off
      const lw = e.offsetWidth, lh = e.offsetHeight + 4, x = Math.min(Math.max((top.x + 1) / 2 * w, lw / 2 + 4), Math.max(lw / 2 + 4, w - lw / 2 - 4));
      let y = (1 - top.y) / 2 * h - 6;
      for (let moved = true; moved;) {
        moved = false;
        for (const r of placed) {
          if (Math.abs(r.x - x) < (r.w + lw) / 2 && y > r.y - lh && y < r.y + r.h) { y = r.y - lh; moved = true; }
        }
      }
      placed.push({ x, y, w: lw, h: lh });
      e.style.left = `${x}px`;
      e.style.top = `${y}px`;
    }
  });

  // a click (not a drag) on a piece says what it is; a double click moves the view's middle to where you clicked
  const ray = new THREE.Raycaster(), at = new THREE.Vector2();
  function hit(e) {
    const r = stage.canvas.getBoundingClientRect();
    at.set((e.clientX - r.left) / r.width * 2 - 1, -(e.clientY - r.top) / r.height * 2 + 1);
    ray.setFromCamera(at, stage.camera);
    return ray.intersectObjects(meshes.filter(m => m.parent === model), false)[0] || null;
  }
  let down = null;
  stage.canvas.addEventListener("pointerdown", e => { down = { x: e.clientX, y: e.clientY }; });
  stage.canvas.addEventListener("pointerup", e => {
    if (!down || Math.hypot(e.clientX - down.x, e.clientY - down.y) > 4 || e.button !== 0) return;
    const h = hit(e);
    if (opts.onPick) opts.onPick(h ? data.pieces[h.object.userData.pieces[h.instanceId]] : null);
  });
  stage.canvas.addEventListener("dblclick", e => {
    const h = hit(e);
    if (h) { stage.stopSpin(); stage.moveTo(h.point); }
  });

  const need = Object.keys(data.parts);
  let done = 0;
  const ready = Promise.all(need.map(pid => shapeOf(pid).then(g => { geos[pid] = g; }).catch(() => {}).finally(() => {
    done++;
    if (opts.onProgress) opts.onProgress(done, need.length);
  }))).then(() => { draw(); arrange(); return { drawn: Object.keys(geos).length, size: [W, D, Hh], grid: () => gridStep }; });
  arrange();
  return {
    ready,
    update(change) {
      const compareChanged = change.compare && [...change.compare].sort().join() !== [...state.compare].sort().join();
      state = { ...state, ...change };
      draw();
      if (compareChanged) arrange();
    },
    reset: () => stage.reset(),
    gridStep: () => gridStep,
  };
}
function mm1(n) { return n >= 100 ? String(Math.round(n)) : String(Math.round(n * 10) / 10); }
