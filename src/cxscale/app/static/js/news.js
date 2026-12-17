"use strict";
// What's new: after CXscale is updated, a note at the foot of the window names what came with it, once; the list
// itself is on the Learn page and in Ctrl+K. Someone opening CXscale for the first time gets no list of changes.

// Nothing of CXscale's kept in this browser yet: someone new (read before anything is remembered)
const NEWS_FRESH = (() => { try { return !Object.keys(localStorage).some(k => k.startsWith("cxscale.")); } catch (e) { return false; } })();
if (NEWS_FRESH) remember("newsFresh", "1");     // kept, in case the window is left before the list is read
let newsCache = null;

async function newsList() {
  if (!newsCache) {
    try { newsCache = (await api("/api/whats-new")).versions || []; } catch (e) { return []; }
  }
  return newsCache;
}

const newsId = (v, it) => `${it.kind}|${it.title}`;     // not the version: "Unreleased" gets a number when released
function newsSeen() { try { return JSON.parse(recall("newsSeen") || "null"); } catch (e) { return null; } }
function newsMarkSeen(versions) {
  const ids = versions.flatMap(v => v.items.map(it => newsId(v, it)));
  remember("newsSeen", JSON.stringify([...new Set([...(newsSeen() || []), ...ids])].slice(-400)));
}

// What hasn't been seen, kept in versions (newest first); the first time, everything is taken as seen
async function newsUnseen() {
  const all = await newsList();
  if (!all.length) return [];             // no changelog to read (or it couldn't be): nothing to say, nothing kept
  const seen = newsSeen();
  if (seen === null) {
    if (NEWS_FRESH || recall("newsFresh")) { newsMarkSeen(all); return []; }
    // someone updating to the first CXscale that keeps this: the newest entry is new to them, the older ones not
    newsMarkSeen(all.slice(1));
    return all.slice(0, 1);
  }
  const has = new Set(seen);
  return all.map(v => ({ ...v, items: v.items.filter(it => !has.has(newsId(v, it))) })).filter(v => v.items.length);
}

// The note at the foot of the window: not with the tour's offer, the tour, or on Learn (which lists them)
async function offerNews() {
  if (!S) return;
  const unseen = await newsUnseen();      // (someone new: everything taken as seen, before any other note can wait)
  if (view === "learn") return;
  const n = unseen.reduce((k, v) => k + v.items.length, 0);
  if (!n || tourAt >= 0 || document.getElementById("tour-offer") || document.getElementById("news-offer")) return;
  const names = unseen.flatMap(v => v.items).filter(it => it.kind !== "Fixed").map(it => it.title);
  const see = el("button", { className: "btn small primary", type: "button" }, ico("sparkle"), "See what's new");
  const no = el("button", { className: "btn small ghost", type: "button", textContent: "Not now" });
  const lead = names.length ? `${names.slice(0, 3).join(", ")}${names.length > 3 ? ` and ${count(n - 3, "more thing")}` : ""}.` : `${count(n, "fix", "fixes")}.`;
  const bar = el("div", { className: "tour-offer news-offer", id: "news-offer", role: "region", "aria-label": "What's new in CXscale" },
    el("span", { className: "tour-offer-ico", "aria-hidden": "true" }, ico("sparkle")),
    el("div", {}, el("b", { textContent: "What's new in CXscale: " }), el("span", { textContent: lead })),
    see, no);
  see.onclick = () => { bar.remove(); newsDialog(unseen); newsMarkSeen(unseen); };
  no.onclick = () => { newsMarkSeen(unseen); bar.remove(); notice("What's new is on the Learn page whenever you want it."); };
  document.body.append(bar);
}

// One version's entries, as a list (New first, then Faster, Changed, Fixed)
const NEWS_ORDER = ["New", "Faster", "Changed", "Fixed"];
function newsBlock(v, opts = {}) {
  const items = [...v.items].sort((a, b) => NEWS_ORDER.indexOf(a.kind) - NEWS_ORDER.indexOf(b.kind));
  const shown = opts.most ? items.slice(0, opts.most) : items;
  const say = it => opts.fold && it.text      // folded (Learn): the title, opening to the rest
    ? el("details", { className: "news-item" }, el("summary", {}, el("b", { textContent: it.title })), el("p", { textContent: it.text }))
    : el("div", {}, el("b", { textContent: it.title }), it.text ? el("p", { textContent: it.text }) : null);
  return el("ul", { className: "news-list" + (opts.fold ? " folded" : "") }, ...shown.map(it => el("li", {},
    el("span", { className: `news-kind k-${it.kind.toLowerCase()}`, textContent: it.kind }), say(it))));
}

// Learn's list: titles only, each opening to its text; past ``most`` of them, a button shows the rest
const NEWS_FIRST = 8;
function newsFolded(v) {
  const list = newsBlock(v, { fold: true });
  const rows = [...list.children];
  if (rows.length <= NEWS_FIRST + 2) return [list];        // (not a button for one or two more)
  rows.slice(NEWS_FIRST).forEach(li => { li.hidden = true; });
  const more = el("button", { className: "btn small", type: "button", textContent: `Show all ${rows.length}` });
  more.onclick = () => { rows.forEach(li => { li.hidden = false; }); more.remove(); const next = rows[NEWS_FIRST].querySelector("summary") || rows[NEWS_FIRST]; next.tabIndex = next.tabIndex < 0 ? -1 : next.tabIndex; next.focus(); };
  return [list, more];
}

const newsHeading = v => v.version === "Unreleased" ? "Since the last release" : `${v.version}${v.date ? ` · ${v.date}` : ""}`;

async function newsDialog(versions) {
  versions = versions || await newsList();
  const body = versions.length
    ? versions.map(v => el("section", { className: "news-version" }, el("h3", { textContent: newsHeading(v) }), newsBlock(v)))
    : [el("p", { textContent: "This copy of CXscale has no changelog to read (CHANGELOG.md comes with a copy from GitHub)." })];
  const dlg = smallDialog("What's new", `CXscale ${S ? S.version : ""}: what came with it.`, [el("div", { className: "news-scroll", tabIndex: 0, role: "region", "aria-label": "What came with it" }, ...body)], "Done", async () => true);
  dlg.classList.add("news-dialog");
  const cancel = [...dlg.querySelectorAll("button")].find(b => b.textContent === "Cancel");
  if (cancel) cancel.hidden = true;
  dlg.querySelector('button[type="submit"]').focus();
}

// On the Learn page: the newest version's entries, the older ones folded away
function newsSection() {
  const box = el("div", { className: "news-learn" }, el("p", { className: "muted", textContent: "Reading what's new…" }));
  newsList().then(all => {
    if (!all.length) { box.replaceChildren(el("p", { className: "muted", textContent: "This copy of CXscale has no changelog to read." })); return; }
    newsMarkSeen(all.slice(0, 1));
    box.replaceChildren(
      el("h3", { textContent: newsHeading(all[0]) }), ...newsFolded(all[0]),
      ...all.slice(1).map(v => el("details", { className: "news-older" }, el("summary", { textContent: newsHeading(v) }), ...newsFolded(v))));
  });
  return box;
}
