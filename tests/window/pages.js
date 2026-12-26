// The window in a real browser (Playwright's Chromium): each page in light and dark, with no script errors, and the
// things on them that only a browser shows working. Run by tests/test_window_pages.py, which seeds the sets and
// builds and starts the server; the address comes as the first argument. Exits 1 with each failure on a line.
"use strict";

const { chromium } = require("playwright");

const base = process.argv[2];
// axe-core, where it is installed (CI installs it): every page is scanned for accessibility in both schemes
let AXE = null;
try { AXE = require("fs").readFileSync(require.resolve("axe-core/axe.min.js"), "utf8"); } catch (e) { /* no scan */ }
const failures = [];
const check = (ok, what) => { if (!ok) failures.push(what); };

async function page(browser, scheme) {
  const p = await browser.newPage({ viewport: { width: 1280, height: 900 }, colorScheme: scheme });
  p.errors = [];
  p.on("pageerror", e => p.errors.push(String(e)));
  p.on("console", m => { if (m.type() === "error") p.errors.push(m.text() + (m.location().url ? ` (${m.location().url})` : "")); });
  p.dialogs = [];
  p.on("dialog", d => { p.dialogs.push(d.message()); d.accept(); });   // the window's confirms ("Delete ...?") say yes
  return p;
}

async function onSet(p, id, offer = false) {
  await p.goto(base + "/#sets");
  await p.evaluate(([v, o]) => { localStorage.setItem("cxscale.set", v); if (!o) localStorage.setItem("cxscale.tourOffered", "1"); }, [id, offer]);
  await p.reload();
  await p.waitForSelector("#build-btn");
}

async function run() {
  const browser = await chromium.launch();
  for (const scheme of ["light", "dark"]) {
    const p = await page(browser, scheme);
    const tag = `[${scheme}]`;

    // a set's page: its builds with their size on disk, and the parts list
    await onSet(p, "demo");
    await p.waitForSelector('section[aria-label="Your builds"]:not([hidden]) .build-row');
    const rows = await p.locator('section[aria-label="Your builds"] .build-row').allTextContents();
    check(rows.length === 3, `${tag} Your builds lists 3 builds, not ${rows.length}`);
    check(rows.every(r => /\d+ (kB|MB|GB)/.test(r)), `${tag} each build says its size: ${JSON.stringify(rows)}`);
    const est = await p.locator(".est-note, .build-body").first().textContent();
    check(/Estimate(Build once to see|about )/.test(est), `${tag} the Build card has its estimate line: ${est}`);

    await p.waitForFunction(() => /Bed fit/.test(document.querySelector('section[aria-label="Build"]').textContent));
    check(/Every part (it could size )?fits/.test(await p.locator('section[aria-label="Build"]').textContent()), `${tag} the Build card says every part fits`);
    // parts it couldn't size: never "Every part fits"; with no LDraw at all, not known yet
    const fitSays = await p.evaluate(() => {
      const f = { oversize: [], unknown: ["x1", "x2"], from_build: null, model_mm: null }, had = S.setup.ldraw;
      const some = fitLines(f);
      S.setup.ldraw = null;
      const none = fitLines(f);
      S.setup.ldraw = had;
      return [some.text, some.short, /2 parts have no size/.test(some.why), none.text, none.short];
    });
    check(JSON.stringify(fitSays) === JSON.stringify(["Every part it could size fits", "Fits, as far as known", true, "Not known yet", "Not known"]),
      `${tag} the bed fit says what it couldn't size: ${fitSays}`);
    const zipHref = await p.locator('section[aria-label="Your builds"] a[download]').first().getAttribute("href");
    check(/\/builds\/[^/]+\/zip$/.test(zipHref || ""), `${tag} each build has a .zip download: ${zipHref}`);
    if (scheme === "light") {
      const got = await p.request.get(base + zipHref);
      check(got.ok() && (got.headers()["content-type"] || "").includes("zip"), `${tag} the build's .zip downloads`);
      // the tracker says when the plates left are done, at the hours a day you print
      await p.click('button:has-text("Track printing")');
      await p.waitForSelector('section[aria-label="Printing progress"]');
      const finish = await p.locator('section[aria-label="Printing progress"]').textContent();
      check(/of printing a day, done about/.test(finish), `${tag} the tracker has a finish date`);
      await p.selectOption("#per-day", "24");
      check(await p.evaluate(() => localStorage.getItem("cxscale.perDay")) === "24", `${tag} the hours a day are kept`);
      // a click, then a Shift-click, checks every plate between; the tracker is drawn again with them checked
      const plates = await p.locator('section[aria-label="Printing progress"] input[id^="tp-"]').count();
      if (plates >= 2) {
        check(/Next: plate 1, to start with/.test(await p.locator(".tracker").textContent()), `${tag} the tracker says which plate to start with`);
        await p.click("#tp-1");
        await p.waitForFunction(() => document.querySelector("#tp-1").checked && /1 of/.test(document.querySelector(".tracker").textContent));
        check(await p.textContent('#set-list button[aria-current="true"] .set-badge') === `1/${plates}`, `${tag} the list of sets shows the print under way`);
        const next = await p.locator(".tracker .next-plate").textContent();
        check(/Next: plate \d+(: the same filament as plate 1|: after plate 1 it needs|, the last one|, the next in step order)/.test(next), `${tag} after a plate, the tracker says which next: ${next}`);
        await p.click(`#tp-${plates}`, { modifiers: ["Shift"] });
        const all = await p.waitForFunction(n => new RegExp(`${n} of ${n} plates done`).test(document.querySelector(".tracker").textContent), plates, { timeout: 10000 }).then(() => true, () => false);
        check(all, `${tag} Shift-click checks every plate between`);
        await p.click('.tracker button:has-text("Start again")');
        await p.waitForFunction(() => !document.querySelector("#tp-1").checked);
        check(await p.textContent('#set-list button[aria-current="true"] .set-badge') === "built", `${tag} and as built again when the tracker starts again`);
      } else check(false, `${tag} the demo build has ${plates} plate(s): the Shift check needs 2`);
    }

    await p.click(".parts-panel > summary");
    await p.waitForSelector(".parts-body table tbody tr");
    if (scheme === "light") {           // (the light pass then swaps nosuch99 for a part LDraw has)
      const missing = p.locator(".parts-tools .color-chip");
      check(await missing.count() === 1, `${tag} the parts list has a Missing chip`);
      await missing.click();
      const shown = await p.locator(".parts-body tbody tr").allTextContents();
      check(shown.length === 1 && shown[0].includes("nosuch99"), `${tag} Missing shows only nosuch99: ${JSON.stringify(shown)}`);
    }

    // change the parts: swap the one LDraw lacks, recolor one color, and copy the set
    if (scheme === "light") {
      await p.click('.parts-body button:has-text("Swap…")');
      await p.fill("#sw-new", "cube");
      await p.click('dialog button:has-text("Swap")');
      await p.waitForFunction(() => !document.querySelector("dialog"));
      check((await p.locator("#toast").textContent()).includes("nosuch99 now cube"), `${tag} a part swaps for another`);
      await p.click(".parts-panel > summary");
      await p.waitForSelector(".parts-body table tbody tr");
      check(await p.locator(".parts-tools .color-chip").count() === 0, `${tag} nothing is missing once it is swapped`);
      await p.click('.parts-tools button:has-text("Recolor")');
      await p.selectOption("#rc-from", "yellow");
      await p.selectOption("#rc-to", "blue");
      await p.click('dialog button:has-text("Recolor")');
      await p.waitForFunction(() => !document.querySelector("dialog"));
      check((await p.locator("#toast").textContent()).includes("now blue"), `${tag} a color is printed in another`);
      // Undo, in the message, takes the recolor back; then recolor again for the checks after
      await p.click('#toast button:has-text("Undo")');
      await p.waitForFunction(() => /Taken back/.test(document.getElementById("toast").textContent));
      const back = await p.evaluate(() => api("/api/sets/demo/parts").then(r => r.parts.map(x => x.color)));
      check(back.includes("yellow"), `${tag} Undo puts the color back: ${JSON.stringify(back)}`);
      if (!(await p.isVisible('.parts-tools button:has-text("Recolor")'))) {
        await p.click(".parts-panel > summary");
        await p.waitForSelector(".parts-body table tbody tr");
      }
      await p.click('.parts-tools button:has-text("Recolor")');
      await p.selectOption("#rc-from", "yellow");
      await p.selectOption("#rc-to", "blue");
      await p.click('dialog button:has-text("Recolor")');
      await p.waitForFunction(() => !document.querySelector("dialog"));
      await p.click('button:has-text("Edit set")');
      await p.click('dialog button:has-text("Make a copy")');
      await p.fill("#cp-id", "demo-copy");
      await p.click('dialog button:has-text("Make the copy")');
      await p.waitForFunction(() => !document.querySelector("dialog"));
      check(await p.locator("#set-list").textContent().then(t => t.includes("Demo crane (copy)")), `${tag} the copy is in the list`);
      // deleting a set can be undone from the message that says so; a click puts a message away
      await onSet(p, "demo-copy");
      await p.click('button:has-text("Edit set")');
      await p.click('dialog button:has-text("Delete set")');
      await p.waitForFunction(() => /deleted\./.test(document.getElementById("toast").textContent));
      check(!(await p.locator("#set-list").textContent()).includes("Demo crane (copy)"), `${tag} the deleted set leaves the list`);
      await p.click('#toast button:has-text("Undo")');
      await p.waitForFunction(() => /is back/.test(document.getElementById("toast").textContent));
      check(await p.locator("#set-list").textContent().then(t => t.includes("Demo crane (copy)")), `${tag} Undo brings the set back`);
      await p.click("#toast h3");
      check((await p.textContent("#toast")) === "", `${tag} a click puts the message away`);
      await onSet(p, "demo");
    }

    // the set in 3D: its own page, from the set's hero; the light pass's recolor (yellow to blue) shows on it
    await p.click('.hero-actions a:has-text("3D model")');
    await p.waitForFunction(() => location.hash === "#model");
    await p.waitForSelector("#model-view canvas");
    await p.waitForFunction(() => document.querySelector("#model-view .vd-msg").hidden, null, { timeout: 30000 });
    const legend = await p.locator("section[aria-label='3D model'] .legend").textContent();
    check(/Printed: 0 of 7 pieces/.test(legend), `${tag} the model counts what's printed: ${legend}`);
    const shades = await p.locator("[aria-label='Pick out one color'] button").allTextContents();
    check(shades.some(t => /blue/i.test(t)) && !shades.some(t => /yellow/i.test(t)), `${tag} the model is in the set's colors now: ${JSON.stringify(shades)}`);
    const can = p.locator("[aria-label='Show beside the model'] button:has-text('Soda can')");
    await can.click();
    check(await can.getAttribute("aria-pressed") === "true", `${tag} a soda can stands beside the model`);
    await p.selectOption("#model-unprinted", "hide");
    await p.click("[aria-label='Pick out one color'] button >> nth=0");
    const box = await p.locator("#model-view canvas").boundingBox();
    await p.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    await p.mouse.down({ button: "right" });
    await p.mouse.move(box.x + box.width / 2 + 40, box.y + box.height / 2 + 20);
    await p.mouse.up({ button: "right" });
    await p.mouse.wheel(0, -300);
    await p.click("section[aria-label='3D model'] button:has-text('Reset view')");
    // a parts list is packed into a block (or laid out in rows), until its model file puts each piece in place
    check(/packed into one block/.test(await p.locator("section[aria-label='3D model']").textContent()), `${tag} a parts list is packed into a block`);
    await p.selectOption("#model-arrange", "tray");
    await p.waitForFunction(() => /laid out in rows/.test(document.querySelector("section[aria-label='3D model']").textContent));
    await p.selectOption("#model-arrange", "packed");
    if (scheme === "light") {
      const model = "0 Two cubes\n1 4 0 0 0 1 0 0 0 1 0 0 0 1 cube.dat\n0 STEP\n1 1 0 -20 0 1 0 0 0 1 0 0 0 1 cube.dat\n0 STEP\n";
      // dropped on the window, on a set's 3D model a model file is that set's (not a set to add)
      await p.waitForFunction(() => document.getElementById("model-file").dataset.takes === "1");
      await p.evaluate(text => {
        const dt = new DataTransfer();
        dt.items.add(new File([text], "demo.ldr", { type: "text/plain" }));
        document.getElementById("main").dispatchEvent(new DragEvent("drop", { dataTransfer: dt, bubbles: true, cancelable: true }));
      }, model);
      await p.waitForFunction(() => /model file you put with the set/.test(document.querySelector("section[aria-label='3D model']").textContent), null, { timeout: 30000 });
      check(/2 pieces put where the model has them\. 5 pieces it doesn't have are beside it/.test(await p.textContent("#toast")), `${tag} a model file puts the pieces in place: ${await p.textContent("#toast")}`);
      check(await p.isVisible("#model-step"), `${tag} the model file's steps can be gone through`);
      check(await p.evaluate(() => location.hash) === "#model", `${tag} a model file dropped on the 3D model stays there`);
      await p.click("button:has-text('Forget the model file')");
      await p.waitForFunction(() => /packed into one block/.test(document.querySelector("section[aria-label='3D model']").textContent));
    }
    await p.click('a:has-text("Back to the set")');
    await p.waitForSelector("#build-btn");

    // add a set: the BrickLink wanted list is offered, and two sets combine
    await p.goto(base + "/#add");
    await p.waitForSelector("#imp-file");
    check((await p.getAttribute("#imp-file", "accept")).includes(".xml"), `${tag} From a file takes a BrickLink .xml`);
    if (scheme === "light") {
      await p.check("#comb-demo");
      await p.check("#comb-tower");
      await p.fill("#comb-id", "shelf");
      await p.click('section[aria-label="Combine sets"] .btn.primary');
      await p.waitForFunction(() => location.hash === "#add" && document.querySelector('section[aria-label="Combine sets"] [role=status]').textContent.startsWith("Added"));
      check(await p.locator("#set-list").textContent().then(t => t.includes("Demo crane + Tower")), `${tag} the combined set is in the list`);
    }

    // the parts library page: the space builds take, and freeing it
    await p.goto(base + "/#library");
    await p.waitForSelector('section[aria-label="Builds on disk"] table');
    const before = await p.locator('section[aria-label="Builds on disk"] tbody tr').count();
    const want = scheme === "light" ? 4 : 3;           // the light pass deletes the deleted set's build
    check(before === want, `${tag} Builds on disk lists ${want} builds, not ${before}`);
    if (scheme === "light") {
      await p.click('section[aria-label="Builds on disk"] button:has-text("Delete builds of deleted sets")');
      await p.waitForFunction(() => document.querySelectorAll('section[aria-label="Builds on disk"] tbody tr').length === 3);
    }

    // the build queue: a second and third build wait their turn, and one can be taken off
    if (scheme === "light") {
      await onSet(p, "demo");
      // with Blender missing, Build asks first (here: no, so nothing starts); with no LDraw library it says why and stops
      const asked = await p.evaluate(async () => {
        const was = { ...S.setup }, confirmWas = window.confirm, seen = [];
        window.confirm = m => { seen.push(m); return false; };
        S.setup.blender = null;
        document.getElementById("build-btn").click();
        await new Promise(r => setTimeout(r, 300));
        S.setup.ldraw = null;
        document.getElementById("build-btn").click();
        await new Promise(r => setTimeout(r, 300));
        Object.assign(S.setup, was); window.confirm = confirmWas;
        const said = { seen, toast: document.getElementById("toast").textContent, label: document.getElementById("build-btn").textContent };
        document.getElementById("toast").replaceChildren();        // read: out of the way of Build's button
        return said;
      });
      check(asked.seen.length === 1 && /Blender isn't set up/.test(asked.seen[0]), `${tag} Build without Blender asks first: ${JSON.stringify(asked.seen)}`);
      check(/LDraw parts library first/.test(asked.toast) && asked.label.includes("Build this set"), `${tag} Build without LDraw says why and starts nothing: ${JSON.stringify(asked)}`);
      // (Blender is missing here, so Build asks each time: said yes in the page, the clicks come quickly enough for a queue)
      await p.evaluate(() => { window.confirmWas = window.confirm; window.confirm = () => true; });
      await p.click("#build-btn");
      await p.waitForFunction(() => document.getElementById("build-btn").textContent.includes("Add to the queue"));
      await p.click("#build-btn");
      await p.click("#build-btn");
      const queue = p.locator('section[aria-label="Build queue"]');
      await p.waitForFunction(() => document.querySelectorAll('section[aria-label="Build queue"] .build-row').length === 3);
      check((await p.locator("#toast").textContent()).includes("on the queue"), `${tag} adding to the queue says so`);
      await queue.locator("button").last().click();
      await p.waitForFunction(() => document.querySelectorAll('section[aria-label="Build queue"] .build-row').length === 2);
      await p.waitForFunction(() => document.querySelector('section[aria-label="Build queue"]').hidden, null, { timeout: 30000 });
      check((await p.textContent("#build-btn")).includes("Build this set"), `${tag} Build is itself again once the queue is done`);
      await p.waitForFunction(() => !/%/.test(document.title));
      await p.evaluate(() => { window.confirm = window.confirmWas; });
    }

    // the printer page: filament on hand, and a backup to download
    await p.goto(base + "/#printer");
    if (scheme === "light") {
      await p.waitForSelector('section[aria-label="Filament on hand"]');
      await p.click('section[aria-label="Filament on hand"] button:has-text("Add")');     // no color chosen yet: it asks
      check(/Choose the color/.test(await p.textContent('section[aria-label="Filament on hand"]')), `${tag} filament on hand asks for the color first`);
      await p.selectOption("#fh-color", "yellow");
      await p.fill("#fh-grams", "2");
      await p.click('section[aria-label="Filament on hand"] button:has-text("Add")');
      await p.waitForSelector("#fh-yellow");
      check(await p.inputValue("#fh-yellow") === "2", `${tag} the filament on hand is kept`);
    }
    await p.waitForSelector('section[aria-label="Backup"] a[href="/api/backup"]');
    if (scheme === "light") {
      const got = await p.request.get(base + "/api/backup");
      check(got.ok() && (await got.body()).length > 100, `${tag} the backup downloads`);
    }

    // a build that ends while the window is in the background puts a check mark in its title, until you look
    if (scheme === "light") {
      const titles = await p.evaluate(() => {
        const was = document.title;
        Object.defineProperty(document, "hidden", { configurable: true, get: () => true });
        buildDone("Demo at 2x is built.");
        const checked = document.title;
        Object.defineProperty(document, "hidden", { configurable: true, get: () => false });
        document.dispatchEvent(new Event("visibilitychange"));
        return [was, checked, document.title];
      });
      check(titles[1] === "✓ " + titles[0] && titles[2] === titles[0], `${tag} a finished build puts a check mark in the title: ${JSON.stringify(titles)}`);
      // and a build being followed puts how far it is in front
      const pct = await p.evaluate(() => { titlePct(37.4); const t = document.title; titlePct(null); return [t, document.title]; });
      check(pct[0] === "37% · " + pct[1], `${tag} a build's percentage leads the title: ${JSON.stringify(pct)}`);
    }

    if (scheme === "light") {
      // the window's title says where you are
      await p.goto(base + "/#printer");
      await p.waitForSelector("#printer-ams");
      check(await p.title() === "Printer · CXscale", `${tag} the Printer page's title: ${await p.title()}`);
      // leaving the Printer page with a change not saved asks first; saved (Enter saves), it doesn't
      p.dialogs.length = 0;
      await p.fill("#printer-ams", "6");
      await p.click('nav a[href="#library"]');
      await p.waitForTimeout(300);
      check(p.dialogs.some(m => /aren't saved/.test(m)), `${tag} leaving with a printer change unsaved asks: ${JSON.stringify(p.dialogs)}`);
      await p.goto(base + "/#printer");
      await p.waitForSelector("#printer-ams");
      p.dialogs.length = 0;
      await p.fill("#printer-ams", "6");
      await p.press("#printer-ams", "Enter");
      await p.waitForFunction(() => /Saved/.test(document.getElementById("toast").textContent));
      await p.click('nav a[href="#library"]');
      await p.waitForTimeout(300);
      check(p.dialogs.length === 0 && /#library$/.test(p.url()), `${tag} once saved, leaving doesn't ask: ${JSON.stringify(p.dialogs)}`);
      // forgetting a printer: pick it from a list of the others
      await p.goto(base + "/#printer");
      await p.waitForSelector("#printer-ams");
      for (const n of ["Spare P1S", "Main X1C"]) await p.evaluate(n => api("/api/printer", "PUT", { name: n, bed_mm: [256, 256, 256], ams_slots: 4 }), n);
      await p.evaluate(() => load());
      await p.click("button:has-text('Forget another printer')");
      await p.waitForSelector("#forget-which");
      const choices = await p.locator("#forget-which option").allTextContents();
      check(choices.includes("Spare P1S") && !choices.includes("Main X1C"), `${tag} Forget lists the other printers, not the one in use: ${JSON.stringify(choices)}`);
      await p.selectOption("#forget-which", "Spare P1S");
      await p.click("dialog button:has-text('Forget it')");
      await p.waitForFunction(() => /Spare P1S forgotten/.test(document.getElementById("toast").textContent));
      check(!(await p.evaluate(() => S.printer.names)).includes("Spare P1S"), `${tag} the forgotten printer is gone`);
      // keys: "/" finds a set, Enter opens the first it shows, ↓ goes down the list; Esc puts a message away
      await onSet(p, "demo");
      await p.evaluate(() => { S.sets = S.sets.concat([1, 2, 3, 4, 5, 6, 7].map(i => ({ ...S.sets[0], id: "extra" + i, name: "Extra " + i }))); renderRail(); });
      await p.locator("#main").click({ position: { x: 5, y: 5 } });
      await p.keyboard.press("?");                                  // "?" lists the keys; Done puts the list away
      await p.waitForSelector("dialog[open] table");
      check(/Find a set/.test(await p.textContent("dialog[open]")), `${tag} "?" lists the window's keys`);
      check(!(await p.isVisible("dialog[open] button:has-text('Cancel')")), `${tag} the keys list has just Done`);
      await p.keyboard.press("Enter");
      await p.waitForFunction(() => !document.querySelector("dialog[open]"));
      // Ctrl+K: type part of a set's name and Enter opens it; Compare every scale opens that on the set's page
      await p.keyboard.press("Control+k");
      await p.waitForSelector("dialog.palette[open] #pal-q");
      await p.keyboard.type("towe");
      check((await p.locator("#pal-list [role=option]").first().textContent()).includes("Tower"), `${tag} Ctrl+K finds a set by part of its name`);
      await p.keyboard.press("Enter");
      await p.waitForFunction(() => current === "tower" && !document.querySelector("dialog[open]"));
      await onSet(p, "demo");
      await p.keyboard.press("Control+k");
      await p.keyboard.type("compare");
      await p.keyboard.press("Enter");
      await p.waitForSelector("details.compare[open] table tbody tr");
      const rowsShown = await p.locator("details.compare tbody tr").count();
      check(rowsShown === 11, `${tag} Compare shows the whole scales, 3.24x and the chosen one: ${rowsShown} rows`);
      await p.click("details.compare button:has-text('Show every scale')");
      check(await p.locator("details.compare tbody tr").count() === (await p.evaluate(() => S.scales.length)), `${tag} Show every scale shows them all`);
      check(await p.locator("details.compare tbody tr[aria-current=true]").count() === 1, `${tag} the chosen scale is marked`);
      await p.fill("#cmp-space", "big");
      check(/three numbers in cm/.test(await p.textContent("details.compare .cmp-say")), `${tag} a space that isn't three numbers says how to give it`);
      await p.fill("#cmp-space", "");
      await p.click("details.compare tbody tr:nth-child(1) button");
      await p.waitForFunction(() => scale === S.scales[0].value);
      await p.evaluate(() => { S.sets = S.sets.concat([1, 2, 3, 4, 5, 6, 7].map(i => ({ ...S.sets[0], id: "extra" + i, name: "Extra " + i }))); renderRail(); });
      await p.locator("#main").click({ position: { x: 5, y: 5 } });
      await p.locator("#main").click({ position: { x: 5, y: 5 } });
      await p.keyboard.press("/");
      check(await p.evaluate(() => document.activeElement.id) === "set-search", `${tag} "/" goes to Find a set`);
      await p.keyboard.type("tow");                                 // Demo crane + Tower (shelf), Tower
      await p.keyboard.press("Enter");
      await p.waitForFunction(() => current === "shelf");      // the first it shows: "Demo crane + Tower", then Tower
      await p.evaluate(() => { document.getElementById("set-search").value = ""; renderRail(); });
      await p.locator("#set-list button.set").first().focus();
      await p.keyboard.press("ArrowDown");
      check(await p.evaluate(() => document.activeElement === document.querySelectorAll("#set-list button.set")[1]), `${tag} ↓ goes down the list of sets`);
      await p.evaluate(() => notice("Something done."));
      await p.keyboard.press("Escape");
      check((await p.textContent("#toast")) === "", `${tag} Esc puts the message away`);
      await p.goto(base + "/#library");
      await p.reload();
      await p.waitForSelector('section[aria-label="Builds on disk"]');
      // a set's file dropped on any page goes to From a file, with the number its name gives
      await p.evaluate(() => {
        const dt = new DataTransfer();
        dt.items.add(new File(["Part,Color,Quantity\ncube,4,1\n"], "60401-1 Crane.csv", { type: "text/csv" }));
        document.getElementById("main").dispatchEvent(new DragEvent("drop", { dataTransfer: dt, bubbles: true, cancelable: true }));
      });
      await p.waitForFunction(() => location.hash === "#add" && (document.getElementById("imp-id") || {}).value === "60401-1");
      check(await p.evaluate(() => document.getElementById("imp-file").files[0].name) === "60401-1 Crane.csv", `${tag} the dropped file is the one to add`);
      // adding a set: a file named for its set gives the number; Enter in the number fetches (here: asks for one)
      await p.goto(base + "/#add");
      await p.waitForSelector("#imp-file");
      await p.fill("#imp-id", "");
      await p.setInputFiles("#imp-file", { name: "10019-1 Rebel Blockade Runner.csv", mimeType: "text/csv", buffer: Buffer.from("Part,Color,Quantity\ncube,4,1\n") });
      check(await p.inputValue("#imp-id") === "10019-1", `${tag} the file's name gives the set number: ${await p.inputValue("#imp-id")}`);
      await p.fill("#quick-num", "https://rebrickable.com/sets/42115-1/lamborghini-sian/");
      check(await p.inputValue("#quick-num") === "42115-1", `${tag} a pasted Rebrickable link leaves its set number: ${await p.inputValue("#quick-num")}`);
      await p.fill("#quick-num", "");
      await p.press("#quick-num", "Enter");
      check(/Type a set number first/.test(await p.textContent("#quick-msg")), `${tag} Enter in the set number presses Make plates`);
      // a kept key (folded away): the field is put away, and Use another key brings it back
      const keyed = await p.evaluate(() => {
        S.setup.rebrickable_key = true; render();
        document.querySelector(".with-key").open = true;
        const field = document.getElementById("fetch-key").closest(".field"), before = !field.getClientRects().length;
        document.querySelector(".key-kept button").click();
        const after = !!field.getClientRects().length && document.activeElement.id === "fetch-key";
        S.setup.rebrickable_key = false; render();
        return before && after;
      });
      check(keyed, `${tag} a kept Rebrickable key can be replaced`);
      // the one box: a number, a scale and one press end in plates (here a set that is there, so nothing goes online)
      await onSet(p, "demo");
      await p.fill("#quick-num", "tower");
      await p.selectOption("#quick-scale", "2.5");
      const [built] = await Promise.all([
        p.waitForRequest(r => r.url().endsWith("/api/build") && r.method() === "POST", { timeout: 30000 }),
        p.click("#quick-go"),
      ]);
      const sent = built.postDataJSON();
      check(sent.set === "tower" && sent.scale === 2.5, `${tag} Make plates builds the set asked for at the box's scale: ${built.postData()}`);
      await p.waitForFunction(() => !building, null, { timeout: 60000 });
      await p.evaluate(() => localStorage.setItem("cxscale.scale", "2"));
    }

    // the tour: offered once to someone new, walks the whole window with no errors, Esc leaves it and keeps the place,
    // Learn picks it up; the example set is added from it; a lesson's Show me starts it at that lesson
    await p.evaluate(() => { localStorage.clear(); localStorage.setItem("cxscale.newsFresh", "1"); });   // someone new
    await onSet(p, "demo", true);
    await p.waitForSelector("#tour-offer");
    // a notice shown while the offer is up sits above it, not over its words
    const apart = await p.evaluate(async () => {
      notice("A notice beside the offer");
      await new Promise(r => setTimeout(r, 450));           // (it rises into place)
      const t = document.querySelector("#toast > *").getBoundingClientRect(), o = document.getElementById("tour-offer").getBoundingClientRect();
      document.getElementById("toast").replaceChildren();
      return (t.bottom <= o.top || t.right <= o.left || t.left >= o.right) || JSON.stringify([t, o, document.getElementById("toast").style.bottom]);
    });
    check(apart === true, `${tag} a notice doesn't cover the tour's offer: ${apart}`);
    // Get started and Learn have their own tour button: the offer waits off them, and is back on a set's page
    for (const v of ["start", "learn"]) {
      await p.evaluate(v => { location.hash = v; }, v);
      await p.waitForTimeout(300);
      check(await p.evaluate(() => !document.getElementById("tour-offer").getClientRects().length), `${tag} the tour's offer waits off #${v}`);
    }
    await p.evaluate(() => { location.hash = "sets"; });
    await p.waitForTimeout(300);
    check(await p.evaluate(() => document.getElementById("tour-offer").getClientRects().length > 0), `${tag} the tour's offer is back on a set's page`);
    // on a phone, a page's last button can still be scrolled clear of the offer
    await p.setViewportSize({ width: 390, height: 844 });
    await p.evaluate(() => { location.hash = "printer"; });
    await p.waitForTimeout(500);
    const under = await p.evaluate(async () => {
      scrollTo(0, 1e6); await new Promise(r => setTimeout(r, 200));
      const o = document.getElementById("tour-offer").getBoundingClientRect();
      const all = [...document.querySelectorAll("#main button, #main input, #main select")].filter(e => e.getClientRects().length);
      const last = all[all.length - 1].getBoundingClientRect();
      return last.bottom <= o.top || JSON.stringify([Math.round(last.bottom), Math.round(o.top)]);
    });
    check(under === true, `${tag} the tour's offer doesn't cover a page's last button on a phone: ${under}`);
    await p.setViewportSize({ width: 1280, height: 900 });
    await p.evaluate(() => { location.hash = "sets"; });
    await p.waitForTimeout(300);
    await p.click("#tour-offer .btn.primary");
    await p.waitForSelector('.tour-card[data-step="hello"]');
    check(await p.evaluate(() => document.activeElement.closest(".tour-card") !== null), `${tag} the tour's card has the focus`);
    if (AXE) {
      await p.addScriptTag({ content: AXE });
      const found = await p.evaluate(async () => (await axe.run(document, { resultTypes: ["violations"] })).violations
        .map(v => `${v.id} (${v.nodes.map(n => n.target.join(" ")).slice(0, 3).join(", ")})`));
      check(found.length === 0, `${tag} the tour passes the accessibility scan: ${found.join("; ")}`);
    }
    const stepIs = id => p.waitForSelector(`.tour-card[data-step="${id}"]`, { timeout: 8000 }).then(() => true, () => false);
    for (const id of ["sections", "status", "rail", "example"]) { await p.keyboard.press("ArrowRight"); check(await stepIs(id), `${tag} → goes on to the tour's ${id} step`); }
    if (scheme === "light") {
      await p.click(".tour-actions .btn.primary");                 // Add the example set
      check(await stepIs("set"), `${tag} adding the example goes on to its page`);
      check(await p.evaluate(() => current === "75895-1" && /Porsche/.test(document.querySelector(".hero h1").textContent)), `${tag} the tour opens the example set`);
      await p.keyboard.press("ArrowRight");
      check(await stepIs("jump"), `${tag} → again`);
      await p.keyboard.press("ArrowLeft");
      check(await stepIs("set"), `${tag} ← goes back`);
      await p.keyboard.press("Escape");
      await p.waitForFunction(() => !document.querySelector(".tour-card"));
      check(await p.evaluate(() => localStorage.getItem("cxscale.tourAt")) === "set", `${tag} leaving the tour keeps its place`);
      await p.goto(base + "/#learn");
      await p.waitForSelector(".learn .lesson");
      check(/You stopped at step 6 of \d+: A set's page/.test(await p.textContent(".learn-hero")), `${tag} Learn says where the tour was left`);
      await p.click('.learn-hero button:has-text("Pick up where I left off")');
      check(await stepIs("set"), `${tag} Learn picks the tour up where it was left`);
      let steps = 0;
      while (await p.locator(".tour-card").count() && steps++ < 40) {
        await p.click(".tour-foot .btn.primary");
        await p.waitForTimeout(150);
      }
      check(await p.evaluate(() => localStorage.getItem("cxscale.tourDone")) === "1", `${tag} Finish counts the tour as taken`);
      await p.waitForFunction(() => location.hash === "#sets");
      await p.goto(base + "/#learn");
      await p.waitForSelector(".learn .lesson");
      check(/taken it once/.test(await p.textContent(".learn-hero")), `${tag} Learn says the tour has been taken`);
      check(await p.locator(".road li.ok").count() >= 3, `${tag} Your first print checks off what's done`);
      await p.click('#lesson-clearance button:has-text("Show me")');
      check(await stepIs("clearance"), `${tag} a lesson's Show me starts the tour at it`);
      check(await p.waitForFunction(() => location.hash === "#sets" && !!document.querySelector('section[aria-label="Size and fit"]'), null, { timeout: 5000 }).then(() => true, () => false), `${tag} Show me goes to the page it's on`);
      await p.keyboard.press("Escape");
      await p.goto(base + "/#learn");
      await p.waitForSelector("#gloss-find");
      await p.fill("#gloss-find", "ams");
      check(await p.locator(".gloss dt").allTextContents().then(t => t.includes("AMS")), `${tag} the glossary finds a word`);
      await p.fill("#gloss-find", "zzzz");
      check(/No word/.test(await p.textContent(".learn [role=status]")), `${tag} the glossary says when nothing matches`);
      // Ctrl+K finds a lesson and a word: before anything is typed they're not offered; "what is ams" opens the word
      await p.keyboard.press("Control+k");
      check(!/Lesson:|What is/.test(await p.textContent("#pal-list")), `${tag} Go to doesn't offer every lesson and word untyped`);
      await p.fill("#pal-q", "lesson clearance");
      check(/Lesson: Clearance/.test(await p.textContent("#pal-list")), `${tag} Go to finds a lesson`);
      await p.fill("#pal-q", "what is ams");
      check((await p.textContent("#pal-list > :first-child")).includes("What is AMS?"), `${tag} Go to finds a word first`);
      await p.keyboard.press("Enter");
      check(await p.waitForFunction(() => document.activeElement.id === "gloss-find" && document.getElementById("gloss-find").value === "AMS"
        && [...document.querySelectorAll(".gloss dt")].some(d => d.textContent === "AMS"), null, { timeout: 4000 }).then(() => true, () => false), `${tag} and opens it on Learn`);
      await p.fill("#gloss-find", "");
      // Learn's Go to bar: one button for each part of the page, which goes there and is marked
      const learnJumps = await p.locator(".learn .jump-link").allTextContents();
      check(["The tour", "How it works", "Lessons", "Words", "Questions", "What's new"].every(n => learnJumps.includes(n)), `${tag} Learn's Go to bar names its parts: ${learnJumps}`);
      await p.click('.learn .jump-link:has-text("Questions")');
      check(await p.evaluate(() => document.activeElement.getAttribute("aria-label") === "Questions"
        && document.querySelector(".learn .jump-link[aria-current]").textContent === "Questions"), `${tag} Learn's Go to goes to the part and marks it`);
      // Something wrong? copies the details (or, with no clipboard, shows them to copy by hand)
      await p.click('section[aria-label="Something wrong?"] button:has-text("Copy the details")');
      check(await p.waitForFunction(() => { const st = document.querySelector('section[aria-label="Something wrong?"] [role=status]');
        return /Copied/.test(st.textContent) || /"version"/.test((st.querySelector("textarea") || {}).value || ""); }, null, { timeout: 5000 }).then(() => true, () => false),
        `${tag} Something wrong? copies the details`);
      // How it works: five stages, each with a Show me that starts the tour at its step
      check(await p.locator(".how-flow li").count() === 5, `${tag} How it works has five stages`);
      await p.click('.how-flow button[aria-label="Show me: Plates"]');
      check(await stepIs("plates"), `${tag} How it works' Show me starts the tour at its step`);
      await p.keyboard.press("Escape");
      // a "?" beside a control's name answers what it is; Esc puts it away, back to the "?"; Show me starts the tour there
      await onSet(p, "demo");
      const tip = p.locator('section[aria-label="Size and fit"] .help-tip[aria-label="What is Pin hold?"]');
      await tip.click();
      await p.waitForSelector('.help-pop[aria-label="Pin hold"]');
      check(/snap lip/.test(await p.textContent(".help-pop")) && await tip.getAttribute("aria-expanded") === "true", `${tag} Pin hold's ? says what it is`);
      if (AXE) {
        await p.addScriptTag({ content: AXE });
        const found = await p.evaluate(async () => (await axe.run(document, { resultTypes: ["violations"] })).violations.map(v => v.id));
        check(found.length === 0, `${tag} an open help tip passes the accessibility scan: ${found.join("; ")}`);
      }
      await p.keyboard.press("Escape");
      check(await p.locator(".help-pop").count() === 0 && await p.evaluate(() => document.activeElement.classList.contains("help-tip")), `${tag} Esc puts the tip away and goes back to its ?`);
      await p.click('.help-tip[aria-label="What is Draft quality?"]');
      check(!(await p.isChecked("#draft")), `${tag} Draft quality's ? doesn't flip the switch`);
      await p.click('.help-pop button:has-text("Show me")');
      check(await stepIs("plates"), `${tag} a tip's Show me starts the tour at it`);
      await p.keyboard.press("Escape");
      // Ctrl+K offers the tour
      await p.keyboard.press("Control+k");
      await p.fill("#pal-q", "tour");
      check(/tour/i.test(await p.textContent("#pal-list")), `${tag} Go to finds the tour`);
      await p.keyboard.press("Escape");
      // someone updating: What's new names what came with it, once; someone new gets no such note (every check
      // above); it's on Learn and in Ctrl+K too
      await p.evaluate(() => { localStorage.clear(); localStorage.setItem("cxscale.set", "demo"); localStorage.setItem("cxscale.tourOffered", "1"); });
      await p.reload();
      check(await p.waitForSelector("#news-offer", { timeout: 8000 }).then(() => true, () => false), `${tag} someone updating is told what's new`);
      await p.click("#news-offer .btn.primary");
      await p.waitForSelector(".news-dialog .news-list li");
      await p.waitForTimeout(400);                        // the dialog's way in
      check(/Since the last release|\d+\.\d+/.test(await p.textContent(".news-dialog")), `${tag} What's new lists the newest entry`);
      if (AXE) {
        await p.addScriptTag({ content: AXE });
        const found = await p.evaluate(async () => (await axe.run(document, { resultTypes: ["violations"] })).violations.map(v => v.id));
        check(found.length === 0, `${tag} What's new passes the accessibility scan: ${found.join("; ")}`);
      }
      await p.keyboard.press("Escape");
      await p.reload();
      await p.waitForSelector("#build-btn");
      await p.waitForTimeout(2500);
      check(await p.locator("#news-offer").count() === 0, `${tag} What's new is said once`);
      await p.keyboard.press("Control+k");
      await p.fill("#pal-q", "what's new");
      check(/What's new/.test(await p.textContent("#pal-list")), `${tag} Go to finds What's new`);
      await p.keyboard.press("Escape");
      // on Learn, the list is titles that open to their text, the first few shown and a button for the rest
      await p.goto(base + "/#learn");
      await p.waitForSelector(".news-learn .news-list");
      const folded = await p.evaluate(() => {
        const box = document.querySelector(".news-learn"), rows = box.querySelectorAll(":scope > .news-list > li");
        const more = [...box.querySelectorAll(":scope > .btn")].find(b => /^Show all/.test(b.textContent));
        const shownBefore = [...rows].filter(li => !li.hidden).length;
        if (more) more.click();
        return { all: rows.length, shownBefore, shownAfter: [...rows].filter(li => !li.hidden).length, more: !!more,
                 opens: !!box.querySelector(".news-item summary") };
      });
      check(folded.opens && (folded.all <= 10 ? !folded.more && folded.shownBefore === folded.all
        : folded.more && folded.shownBefore === 8 && folded.shownAfter === folded.all), `${tag} Learn's What's new is folded: ${JSON.stringify(folded)}`);
    } else {
      await p.keyboard.press("Escape");
      await p.waitForFunction(() => !document.querySelector(".tour-card"));
    }

    // the other pages draw; with axe-core, no page has an accessibility problem it can find
    await onSet(p, "demo");
    // a set's page has a Go to bar: a button for each card, which goes there and is marked
    const jumps = await p.locator(".jump-link:visible").allTextContents();
    check(["Size and fit", "Plates", "Build", "Test prints", "Parts list"].every(n => jumps.includes(n)), `${tag} the Go to bar names the set page's cards: ${jumps}`);
    await p.click('.jump-link:has-text("Test prints")');
    check(await p.evaluate(() => document.activeElement.getAttribute("aria-label") === "Test prints"
      && document.querySelector(".jump-link[aria-current]").textContent === "Test prints"), `${tag} Go to goes to the card and marks it`);
    await p.click('.jump-link:has-text("Parts list")');
    check(await p.evaluate(() => document.querySelector(".parts-panel").open), `${tag} Go to opens the parts list`);
    await p.evaluate(() => { document.querySelector(".parts-panel").open = false; scrollTo(0, 0); });
    // More fit settings: a number typed for one part is kept in the set, marked as its own, and can be forgotten
    await p.click("details.more-fit > summary");
    await p.selectOption("#fit-where", "set");
    await p.fill("#fit-tubes", "0.12");
    await p.press("#fit-tubes", "Enter");
    check(await p.waitForFunction(() => S.sets && document.querySelector("#fit-tubes")?.closest(".more-fit-row").classList.contains("own")
      && /1 part with a number of its own/.test(document.querySelector(".more-fit-count").textContent)
      && document.getElementById("fit-tubes-why").textContent.startsWith("this set"), null, { timeout: 5000 }).then(() => true, () => false),
      `${tag} More fit settings keeps a part's number in the set`);
    check(await p.evaluate(() => document.getElementById("fit-walls").value === "0.12"
      && document.getElementById("fit-walls-why").textContent === "as the tubes under bricks"),
      `${tag} and the inside walls, without a number of their own, show the tubes' as a build cuts them`);
    const kept = await p.evaluate(() => fetch("/api/state").then(r => r.json()).then(j => j.sets.find(x => x.id === "demo")));
    check(JSON.stringify(kept.fits) === '{"tubes":0.12}' || JSON.stringify(kept.fits_by_scale).includes('"tubes":0.12'), `${tag} and the server has it: ${JSON.stringify([kept.fits, kept.fits_by_scale])}`);
    await p.click('.more-fit-row:has(#fit-tubes) button:has-text("Reset")');
    check(await p.waitForFunction(() => !document.querySelector("#fit-tubes").closest(".more-fit-row").classList.contains("own"), null, { timeout: 5000 }).then(() => true, () => false),
      `${tag} and Reset forgets it`);
    await p.evaluate(() => { document.querySelector("details.more-fit").open = false; scrollTo(0, 0); });
    // the tour's Try it: asks, then checks once it is done (here: moving the scale slider)
    await p.evaluate(() => startTour("scale"));
    await p.waitForSelector('.tour-card[data-step="scale"] .tour-try:not(.done)');
    await p.focus('section[aria-label="Size and fit"] input[type=range]');
    await p.keyboard.press("ArrowRight");
    check(await p.waitForSelector(".tour-try.done", { timeout: 3000 }).then(() => true, () => false), `${tag} the tour's Try it checks once it is done`);
    await p.keyboard.press("ArrowLeft");
    await p.keyboard.press("Escape");
    // parts that failed: a plain next step for the reasons CXscale can name, none for others
    check(await p.evaluate(() => failHints([{ status: "missing" }]).length === 1
      && /Parts library page/.test(failHints([{ status: "failed", error: "RemeshError: Blender was not found: set it" }])[0])
      && failHints([{ status: "failed", error: "ValueError: odd" }]).length === 0), `${tag} failed parts get a plain next step`);
    // the list's order: by name (numbers in order), printing first; the picker only once there are four sets or more
    check(await p.evaluate(() => {
      const xs = [{ id: "b", name: "Set 10" }, { id: "a", name: "set 9" }, { id: "c", name: "Mid", printing: { done: 1, total: 4 } }, { id: "d", name: "Done", printing: { done: 4, total: 4 } }];
      return [...xs].sort(SET_ORDERS.name).map(x => x.id).join() === "d,c,a,b"
        && [...xs].sort(SET_ORDERS.printing).map(x => x.id).join() === "c,d,b,a"
        && (() => {             // seen with four sets or more, and not with fewer (not only marked hidden)
          const all = S.sets, seen = () => document.getElementById("set-sort-row").getClientRects().length > 0;
          S.sets = all.slice(0, 1); renderRail(); const one = seen();
          S.sets = all; renderRail();
          return !one && seen() === (all.length >= 4);
        })();
    }), `${tag} the list of sets sorts by name and printing first`);
    // CXscale not answering: the bar names this computer's starter (the tests run on Linux). Shown and read in one
    // go: the window's next answer from CXscale takes the bar away, and one can come in between two evaluates
    check(await p.evaluate(() => {
      offline(true);
      const text = document.getElementById("offline").textContent;
      offline(false);
      return /CXscale\.sh/.test(text) && !/\.bat/.test(text);
    }), `${tag} the offline bar names ./CXscale.sh here`);
    // the theme button: as the system, then light, then dark whatever the system says; kept; back to the system
    const bg = () => p.evaluate(() => getComputedStyle(document.body).backgroundColor);
    const asSystem = await bg();
    await p.click(".theme-btn");
    await p.click(".theme-btn");
    check(await p.evaluate(() => document.documentElement.dataset.theme === "dark" && localStorage.getItem("cxscale.theme") === "dark")
      && (scheme === "light" ? await bg() !== asSystem : await bg() === asSystem), `${tag} the theme button sets the window dark`);
    await p.click(".theme-btn");
    check(await p.evaluate(() => !document.documentElement.dataset.theme && !localStorage.getItem("cxscale.theme")) && await bg() === asSystem, `${tag} and back to the system's`);
    // another page starts at its top, not where the last one was left
    await p.goto(base + "/#learn");
    await p.waitForTimeout(400);
    await p.evaluate(() => scrollTo(0, document.body.scrollHeight));
    await p.evaluate(() => { location.hash = "printer"; });
    await p.waitForTimeout(300);
    check(await p.evaluate(() => scrollY) === 0, `${tag} a page opened from another starts at its top`);
    for (const view of ["start", "sets", "model", "add", "printer", "library", "learn"]) {
      await p.goto(base + "/#" + view);
      // drawn: something in #main, and the same a moment later (what it fetches has come in)
      const drawn = await p.waitForFunction(async () => {
        const now = document.getElementById("main").innerHTML;
        await new Promise(r => setTimeout(r, 150));
        return now.trim().length > 0 && now === document.getElementById("main").innerHTML;
      }, null, { timeout: 5000 }).then(() => true, () => false);
      check(drawn, `${tag} #${view} draws`);
      const shown = await p.evaluate(() => [...document.querySelectorAll("[hidden]")].filter(e => e.getClientRects().length).map(e => e.id || e.className));
      check(shown.length === 0, `${tag} #${view}: nothing marked hidden shows: ${shown.join(", ")}`);
      if (!AXE) continue;
      await p.addScriptTag({ content: AXE });
      const found = await p.evaluate(async () => (await axe.run(document, { resultTypes: ["violations"] })).violations
        .map(v => `${v.id} (${v.nodes.map(n => n.target.join(" ")).slice(0, 3).join(", ")})`));
      check(found.length === 0, `${tag} #${view} passes the accessibility scan: ${found.join("; ")}`);
    }
    // the Mini figures page: it draws, says what's missing before Build (Blender, here), and passes the scan
    await p.goto(base + "/minifigure");
    await p.waitForSelector("#body .panel");
    check(/Blender is missing/.test(await p.textContent("#body")), `${tag} Mini figures says Blender is missing before Build`);
    if (AXE) {
      await p.addScriptTag({ content: AXE });
      const found = await p.evaluate(async () => (await axe.run(document, { resultTypes: ["violations"] })).violations
        .map(v => `${v.id} (${v.nodes.map(n => n.target.join(" ")).slice(0, 3).join(", ")})`));
      check(found.length === 0, `${tag} Mini figures passes the accessibility scan: ${found.join("; ")}`);
    }
    // on a phone each part is a small card: its color menu wide enough to read, labeled, and nothing runs off the side
    if (scheme === "light") {
      await p.setViewportSize({ width: 390, height: 844 });
      await p.waitForTimeout(200);
      const phone = await p.evaluate(() => {
        const sel = document.querySelector(".fig-parts select"), td = sel.closest("td");
        return { w: sel.getBoundingClientRect().width, label: getComputedStyle(td, "::before").content, wide: document.documentElement.scrollWidth };
      });
      check(phone.w >= 110 && phone.label === '"Color"' && phone.wide <= 390,
        `${tag} Mini figures parts read on a phone: ${JSON.stringify(phone)}`);
      // the top bar's tabs and theme button all fit across a phone; the 3D view's labels stay inside it
      await p.setViewportSize({ width: 360, height: 800 });
      await p.goto(base + "/#model");
      await p.waitForTimeout(1500);
      const bar = await p.evaluate(() => { const s = document.querySelector("#sidebar"); return [s.scrollWidth, s.clientWidth, Math.round(document.querySelector(".theme-btn").getBoundingClientRect().right)]; });
      check(bar[0] <= bar[1] && bar[2] <= 360, `${tag} the top bar fits a 360px phone: ${bar}`);
      const outside = await p.evaluate(() => [...document.querySelectorAll(".view-label")]
        .filter(e => !e.hidden && e.style.visibility !== "hidden" && e.getClientRects().length)
        .filter(e => { const b = e.getBoundingClientRect(), v = e.parentElement.getBoundingClientRect(); return b.left < v.left - 1 || b.right > v.right + 1; })
        .map(e => e.textContent));
      check(outside.length === 0, `${tag} the 3D view's labels stay inside it on a phone: ${outside.join(", ")}`);
      await p.setViewportSize({ width: 1280, height: 900 });
      // a touch screen: the pages with the small controls pass the scan, a finger's size (target-size) included
      if (AXE) {
        const ph = await browser.newPage({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
        await ph.addInitScript(() => localStorage.setItem("cxscale.tourOffered", "1"));
        for (const v of ["/#add", "/#model", "/#printer", "/minifigure"]) {
          await ph.goto(base + v);
          await ph.waitForTimeout(800);
          await ph.addScriptTag({ content: AXE });
          const found = await ph.evaluate(async () => (await axe.run(document, { resultTypes: ["violations"], rules: { "target-size": { enabled: true } } }))
            .violations.map(x => `${x.id} (${x.nodes.map(n => n.target.join(" ")).slice(0, 3).join(", ")})`));
          check(found.length === 0, `${tag} ${v} passes the scan on a touch screen: ${found.join("; ")}`);
        }
        // the tour's "Is everything ready?" step: the System panel is hidden on a phone, so Get started is lit up
        await ph.goto(base + "/#sets");
        await ph.waitForTimeout(500);
        const ready = await ph.evaluate(async () => {
          startTour(TOUR.findIndex(s => s.id === "status"));
          const t0 = performance.now();
          while (!document.querySelector(".tour-spot") || performance.now() - t0 < 600) await new Promise(r => setTimeout(r, 50));
          const lit = document.querySelector(".tour-spot"), r = lit.getBoundingClientRect();
          const start = document.querySelector('#sidebar a[href$="#start"]').getBoundingClientRect();
          const out = !lit.classList.contains("whole") && Math.abs(r.left - start.left) < 20 && performance.now() - t0 < 2500;
          endTour(false);
          return out || JSON.stringify([lit.className, r.left, start.left, performance.now() - t0]);
        });
        check(ready === true, `${tag} on a phone the tour's ready step lights up Get started: ${ready}`);
        // and its keyboard step doesn't ask a phone to press Ctrl+K
        const keys = await ph.evaluate(async () => {
          startTour(TOUR.findIndex(s => s.id === "keys"));
          await new Promise(r => setTimeout(r, 800));
          const out = [document.querySelector(".tour-card").textContent.includes("With a keyboard plugged in"), !document.querySelector(".tour-try")];
          endTour(false);
          return out;
        });
        check(keys.every(Boolean), `${tag} on a phone the tour's keyboard step has nothing to try: ${keys}`);
        // Learn's Search everything: the Ctrl+K search without a keyboard, its results one under another, each whole
        await ph.goto(base + "/#learn");
        await ph.tap("#learn-search");
        await ph.waitForSelector("dialog.palette[open]");
        await ph.keyboard.type("clear");
        await ph.waitForTimeout(300);
        const pal = await ph.evaluate(() => {
          const rows = [...document.querySelectorAll("dialog.palette [role=option]")].slice(0, 4).map(o => o.getBoundingClientRect());
          const spilt = [...document.querySelectorAll("dialog.palette [role=option]")].filter(o => o.scrollHeight > o.clientHeight + 1).length;
          return { n: rows.length, stacked: rows.every((r, i) => i === 0 || r.top >= rows[i - 1].bottom - 1), spilt,
            touchWords: /tap what you want/.test(document.querySelector("dialog.palette").textContent) };
        });
        check(pal.n > 1 && pal.stacked && pal.spilt === 0 && pal.touchWords, `${tag} on a phone the search lists its results whole: ${JSON.stringify(pal)}`);
        await ph.close();
      }
    }
    // Nothing set up yet, and Blender can be fetched here: Get started's one button starts both downloads at once
    if (scheme === "light") {
      await p.goto(base + "/#start");
      await p.waitForTimeout(400);
      const canFetch = await p.evaluate(() => { if (!S.setup.blender_download) return false; S.setup.ldraw = null; S.setup.blender = null; render(); return true; });
      if (canFetch) {
        const running = what => ({ json: { state: "running", done: 20e6, total: 100e6, message: what } });
        await p.route("**/api/setup/ldraw", r => r.fulfill({ json: { job: "fakeld" } }));
        await p.route("**/api/setup/blender-download", r => r.fulfill({ json: { job: "fakebl2" } }));
        await p.route("**/api/jobs/fakeld", r => r.fulfill(running("Downloading the LDraw library")));
        await p.route("**/api/jobs/fakebl2", r => r.fulfill(running("Downloading Blender")));
        await p.click('button:has-text("Download both")');
        check(await p.waitForFunction(() => document.querySelectorAll(".step-card [role=progressbar]").length === 2, null, { timeout: 5000 }).then(() => true, () => false),
          `${tag} Download both starts the LDraw and Blender downloads side by side`);
        await p.reload();          // the page stops asking after the fake downloads before they go (a hash change wouldn't:
        await p.waitForTimeout(300);   // a poll after the routes were gone met a real 404, now and then)
        for (const u of ["**/api/setup/ldraw", "**/api/setup/blender-download", "**/api/jobs/fakeld", "**/api/jobs/fakebl2"]) await p.unroute(u);
      }
    }
    // Blender downloaded for you (where CXscale can): progress, then a failure says why and offers it again
    await p.goto(base + "/#library");
    const dl = p.locator('button:has-text("Download Blender for me")');
    if (await dl.count()) {
      let polls = 0;
      await p.route("**/api/setup/blender-download", r => r.fulfill({ json: { job: "fakebl" } }));
      await p.route("**/api/jobs/fakebl", r => r.fulfill({ json: polls++ < 2
        ? { state: "running", done: 100e6, total: 350e6, message: "Downloading Blender" }
        : { state: "failed", error: "couldn't download Blender (no network)" } }));
      await dl.click();
      check(await p.waitForSelector('[role=progressbar]', { timeout: 5000 }).then(() => true, () => false)
        && /100 of 350 MB/.test(await p.textContent("#main")), `${tag} the Blender download shows its progress`);
      await p.waitForSelector('text=Couldn\'t get Blender', { timeout: 8000 });
      check(/no network/.test(await p.textContent("#main")) && await p.locator('button:has-text("Download Blender for me")').count() === 1, `${tag} a failed Blender download says why and can be tried again`);
      await p.unroute("**/api/setup/blender-download");
      await p.unroute("**/api/jobs/fakebl");
    }
    check(p.errors.length === 0, `${tag} no script errors: ${JSON.stringify(p.errors)}`);
    await p.close();
  }
  await browser.close();
}

run().then(() => {
  if (failures.length) { console.error(failures.join("\n")); process.exit(1); }
  console.log("ok");
}).catch(e => { console.error(e.stack || String(e)); process.exit(1); });
