# Changelog

## Unreleased

### Added

- **A set by its number in one press, with no key.** Type the number, pick a scale and press **Make plates**, at the
  top of any set's page: the set is added and built in one go. The parts lists are the files Rebrickable publishes,
  downloaded the first time and kept; `cxscale fetch` needs no key either. A part your LDraw library doesn't have is
  swapped for the same brick from another mold, or its unprinted one, and said.

- **Small wheels turn on their wheel pins.** LDraw draws a wheel pin's shaft (the 2 x 2 plate with wheel pins 4600,
  car bases, 27 parts in all) exactly as wide as the hole in the wheel that snaps onto it (4624, 6014), so a printed
  wheel snapped on and then held fast, or didn't go on. The shaft is now made thinner by a clearance of its own,
  **Wheel pins** in More fit settings (the clearance for the rest unless given one), up to the lip at its tip, which is
  left as drawn so the wheel still snaps on and stays. Parts with wheel pins are cut again once.

### Fixed

- **No more thin walls inside holes, or a round dish over an axle hole.** Narrowing a hole to its size laid a whole
  ring round it, across any slot, pocket or neighbouring hole that opens into it, as a wall a few tenths of a mm thick
  (liftarms and angled beams most of all). It is now built only where the hole has a wall. An axle hole's lead-in
  follows the cross, so the four corners beside it stay level with the face. Parts are cut again once.
- **Jumpers, long tiles and slopes with no studs on top get their inside walls eased** where the studs below go, like
  every other brick. The places were looked for on a grid lined up with the part's own studs, so a jumper (3794b,
  87580, 15573), whose stud sits half a stud off, a 1 x 6 or 1 x 8 tile (6636, 4162) and a slope like 85984 sat
  tighter on the brick below than the rest. A part a whole number of studs wide now lines the grid up with its edges.
  Parts are cut again once.
- **Technic beams' pin holes are no longer cut lopsided at their mouths.** The inside walls' easing looked for the
  studs below a beam on a grid 1 LDU off (a beam is a little short of whole studs, by its beveled ends) and cut a
  stud's room just off each upright pin hole's axis: up to 1.1 mm extra into one side of the hole's mouth at 2x, so a
  pin held less there. A beam has no underside a stud presses on, and a hole has its own number: beams and liftarms
  (32524, 32316, 32523, 32140 ...) now ease no walls. Parts are cut again once.
- **Plates with a clip hanging below them get their inside walls eased.** The stud below was looked for from the
  part's lowest point, the clip's bottom, so a 1 x 1 plate with a clip (4081b, 6019) eased none, 61252 eased its
  walls from 1.6 LDU too low, and 63868 counted each place twice. The places are now looked for from the plate's own
  rim too, where its walls come down to, and each counts once. Parts are cut again once.
- **More fit settings shows the inside walls and tube holes with the tubes' number** when they have none of their
  own, as a build cuts them; it showed the clearance for the rest.
- **Combining sets keeps each scale's own part numbers** where every set agrees, as it does each scale's clearance.
- **One setting that can't be used no longer costs all the others.** A number out of range in `settings.json`
  (typed in by hand: a nozzle of 7 mm, a part's clearance of 0.9) made CXscale start from the defaults, and the next
  thing saved wrote them over the file: every printer, its fit-tested clearances and the paths to LDraw and Blender
  lost. Now only that setting is left out, CXscale says which, and the file as it was is kept as
  `settings.bad.json`. A file that isn't settings at all is kept there too before the defaults are used.
- **A set with a choice that can't be used stays in the list.** A part's number out of range in a set's file made
  the whole set vanish from the list without a word. Now only that choice is left out (a set's parts, steps and
  layout never are), CXscale says so, and the file as it was is kept as `<id>.json.bad`. A set whose parts can't be
  read is still left out, but said so.
- **The fit test's ball stands on its stem's flat end.** On its round side it touched the bed on a speck (0.6 mm² at
  1x, 3 mm² at 3x) and could come loose while printing; on the stem it has 8 mm² at 1x and 72 mm² at 3x. The stem
  is only a handle, so the fit it tests is the same. The same for the ball on the test coupon.
- `cxscale clearance SET 0.12` says that any number of mm goes to one part (`--part tubes`); `cxscale part` names a
  part LDraw doesn't have without a gap before the colon.

### Changed

- **A smoother first run.** Setup ends with "Ready to build": building every part's solid ahead of time (two to four
  days, about 40 GB) is said to be optional, and so does the Parts library page, where it was "recommended". A set's
  first build repairs only the parts it uses. Setup and the window say LDraw is about 130 MB (it was 100 MB once).
- **Get started begins with your printer**, linked to the Printer page, since the plates are packed for its bed.
- **The usual clearances first.** Size and fit shows Tight to Loose; zero and below (press fits) are folded under
  **Press fits**, which opens by itself when one is chosen.
- **A first build says what it's doing** once Blender is done and there's no time estimate yet ("Timing the first
  parts"), not a bare clock for minutes.
- **The results say why there are more parts than the set lists** when an assembly in it (a steering wheel on its
  stand) prints as separate pieces.
- The README and guide give the fit test's real place (the **Test prints** card) and name (**Test-fit print**), a
  printer step, press fits, More fit settings, what a first build takes, and the faster `.[dev,typing]` install.

## 1.2.0 · 2026-12-22

### Changed

- **American spelling everywhere.** The window, the command line, the files CXscale writes and the guides now say
  color, center, gray, millimeter, and check a plate off rather than tick it. Color names follow: `light-bluish-gray`,
  so plate files are named `light_bluish_gray.3mf`. Sets, builds, print tracking and filament on hand saved before
  are read as they are (`light-bluish-grey` is `light-bluish-gray`), and so is a parts or step list with a Colour
  column. A set's first build after updating builds it again (the solids are kept, so no part goes back to
  Blender).

### New

- **A clearance for each part of a brick.** Studs, the tubes under bricks, the holes inside the tubes, the inside
  walls, pin holes, axle holes, gear teeth, clips, ball sockets, thin bars (a lightsaber's blade), bar holes (its
  hilt), hand grips and a mini figure's joints can each have their own number, any mm from -0.30 to 0.30. They are
  in a folded **More fit settings** section on a set's Size and fit card, and `cxscale clearance SET MM --part
  PART`. The printer keeps one per scale; a set can keep its own for every scale or for one scale, and the set's
  number comes first. The tube holes and the inside walls take the tubes' number until given their own, so square
  1 x 1s fit like the rest; thin bars are as drawn until given one. Numbers saved before as preset names are read
  as mm.
- **Fit test rows for those parts.** Asked for (`cxscale fit-test --joints tubes,tubehole,walls,teeth,barhole,grip`
  or the boxes in the window), the fit test also prints numbered tube caps, tube holes, 1 x 1 wall cups, pairs of
  gears, bar holes for a blade and hand grips for a hilt. Each is tried with a piece cut with the number in use now
  for its other side.
- **Hands that click into the arms and turn there.** From 2x up a mini figure's hand gets a barb on its post and the
  arm's bore a groove for it, so a printed hand turns but doesn't slide out. A hand whose arm couldn't be cut for it
  is left as LDraw draws it, with a warning.
- **Round 1 x 1s take the stud below.** The hole a round 1 x 1 plate, brick or tile sits on a stud with is widened
  too, so it isn't tighter than the rest. Every tube hole a stud has room in is widened the same way.
- **A Windows installer.** `CXscale-Setup-VERSION.exe` brings its own Python, so nothing has to be installed
  first. It installs for one user with no administrator rights, adds CXscale to the Start menu and the desktop, and
  can be removed from Settings → Apps; sets and builds stay in `%USERPROFILE%\.cxscale`. It holds the package
  versions the tests passed with (`packaging/windows/constraints.txt`). Double-click `build-installer.bat` on a
  Windows PC to make it. It isn't code-signed, so Windows asks once before running it.
- **Any color.** A set can be printed on one filament, whatever color you have, to use up old spools: every
  piece is packed by size alone, so there are fewer plates, all in one file (`any_color.3mf`), and no spool swaps.
  A switch in the **Plates** card, or `cxscale any-color SET` (`--off` to go back); it is kept with the set, and
  `cxscale build --any-color` / `--no-any-color` overrides it for one build. Printed patterns are left off, and the
  building steps still show each piece's own color. A set that was built before keeps its builds as they are.
- **The scale for a size you want.** `cxscale fit SET --height 30` (or `--width`, `--depth`, in cm) gives the
  scales nearest that size, the one under and the one over with how far off each is, then the fit at the closer
  one: a helmet as big as a real one, say. The window's `/api/sets/SET/fit` takes the same sizes.
- **The tour.** A walk around the real window in 21 short steps, each with a card beside the thing it shows, that
  thing lit up and the rest dimmed: the sections, whether LDraw and Blender are ready, your sets, a set's page and its Go to bar,
  its 3D model, scale, clearance, fit tests, plates, building order, building, your builds, tracking a print, your
  printer, the parts library, mini figures and the keyboard. Plain words first, and **More detail** for the numbers
  (kept open once you ask for it). A few steps ask you to **try it** (move the scale slider, press a card in Go to,
  open Ctrl+K) and check it off when you do; they never hold the tour up. Offered once to someone new; taken again any time from **Learn**, **Get
  started** or **Ctrl+K**. → ← and Esc go through it; leaving keeps your place. It works on a phone too (the card at
  the foot of the screen), and with reduced motion.
- **Learn.** A new page in the sidebar: the tour (take it, pick it up where you left it, take it again), **Your
  first print** (a checklist checked off from what CXscale can see: LDraw, Blender, a set, a fit test, a build, the
  tour), **How it works** (a set to bricks in your hand in five stages, each with **Show me**), a lesson on each
  idea with **Show me** to see it in the window, a glossary you can search (3MF, AMS,
  clearance, slicer, stud and the rest) and answers to common questions.
- **Help where the question comes up.** A small **?** beside the harder words on a set's page (scale, clearance,
  Technic pins and axles, pin hold, plates, steps, space between parts, fitting prints to the AMS, draft quality,
  cape thickness), and beside the Rebrickable API key on Add a set (with where to get one, free), says what it is in a sentence or two, with **More detail**, **Show me** (the tour, at that
  step) and a link to every lesson.
- **A quicker first setup.** The setup scripts ask about the LDraw library first and download it in the background
  while CXscale installs, instead of after; they use [uv](https://docs.astral.sh/uv/) for the install when it is
  there (several times quicker than pip). A download that is cut off is kept, and the next try (the setup script,
  `cxscale setup` or the window's button, which then says **Carry on with the download**) carries on from where it
  stopped instead of starting again; one that finished is only unpacked. The library unpacks on several threads.
- **The example set ships with CXscale.** **Add the example set** (on Add a set, Get started, an empty Sets page
  and the tour) or `cxscale example` adds the 1974 Porsche 911 Turbo with its 70 building steps: no set number,
  key or file needed. Already there, it is left as you have it (`--replace` puts it back as it ships).
- **Download Blender for me.** On Windows and Linux, where Blender isn't found, Get started and the Parts library
  offer to download Blender's long-term release (4.2) from blender.org into CXscale's own folder: checked against
  the checksum blender.org publishes, nothing installed on the system, no administrator needed, and a cut-off
  download carried on from. `cxscale setup --blender` does the same, and the setup scripts offer it.
- **The list of sets shows a print under way**: **6/14** beside a set while its plates are coming off the printer
  (the tracker touched last), **printed** once they all have.
- **Going through the building instructions while you build.** A bar at the top of the instructions page names the
  step in view, with **Previous** and **Next** (and ← →); **One at a time** shows a step on its own; the page
  opens again at the step you were on. Printed, it is every step as before.
- **Something wrong?** A card on Learn copies what CXscale found here (its version, Python and system, where LDraw
  and Blender are, the bed) for a problem report, and links to the report form. `cxscale doctor --json` gives the
  same, now with Python and the system too; both write the home folder as `~`, so a report doesn't show your
  account's name. **Ctrl+K**, *Report a problem*, goes straight to it.
- **Put the list of sets in order**: by number, by name, opened lately or printing first, once there are four sets or
  more. The order is kept, and Opened lately doesn't reshuffle the list while you click through it.
- **What's new.** After CXscale is updated, a note at the foot of the window names what came with it, once, and
  **See what's new** lists it (new things, what's quicker, what was fixed). The list is on the Learn page and in
  **Ctrl+K** too. Someone opening CXscale for the first time isn't shown a list of changes.
- **Go to, on a set's page.** A row under the set's picture names its cards (Size and fit, Plates, Building order,
  Build, Your builds, Test prints, the results, the parts list): a click goes there, and the one you're reading is
  marked. It stays at the top of the window as you scroll.
- **Search everything, at the top of Learn**: the Ctrl+K search (sets, pages, lessons, words, things to do) as a
  button, so a phone or tablet with no keyboard reaches it too. On a touch screen it says to tap, not to press keys.
- **Light or dark, whatever the system says.** A theme button at the foot of the sidebar goes from the system's
  theme to light to dark, kept in this browser; **Ctrl+K** has them too ("dark").
- **Get started says what comes after setup**: choose a scale, print a fit test, build the set, print it plate by
  plate, with a link to Learn's checklist.
- **The command line knows what you meant.** `cxscale help` (and `cxscale help build`) is the help; words people
  try are pointed at the command they mean (`cxscale check` → `doctor`, `install` → `setup`, `list` → `sets`,
  `start` → `app`, `tutorial` → `tour` and others).
- **`cxscale tour`: the tour, in the terminal.** Nine short steps, from what CXscale does to printing and keeping
  track, each with the commands for it. It checks LDraw and Blender as it goes and offers to add the example set;
  Enter goes on, b goes back, q stops, and `cxscale tour 5` starts at step 5. Piped to a file, it prints them all.
- **`cxscale sets` with no sets** says how to add one (`cxscale example`, `fetch`, `import`, or the window) instead
  of only "no sets"; `--json` still gives `[]`.
- **`cxscale fit` without LDraw** says no part could be sized and that `cxscale setup` downloads it (it said "every
  part fits" over a list of every part). `progress`, `share` and `builds` of a set not built yet give the command
  that builds it.
- **Bed fit on the Build card** says *Every part it could size fits* when some parts have no size (and which), and
  *Not known yet* without the LDraw library, instead of *Every part fits*.
- **A part LDraw has moved to a new number** has the new part's name, in the instructions, parts lists and the
  window and a build's plate list (3023 said "Moved to 3023b" instead of "Plate 1 x 2"). A part already cut takes
  its name from LDraw as it is now, not as it was when it was cut.
- **The building instructions on a phone**: Previous and Next are their arrows alone, so the bar is one row.
- **The tour on a phone**: *Is everything ready?* lights up Get started, which shows what's left to set up (the
  System panel it pointed at is hidden on a phone, so it lit up nothing after a 4-second wait).
  On a touch screen the keyboard step says what Ctrl+K does with a keyboard plugged in, with nothing to try, and a
  paused tour points to Learn alone.
- **The search on a phone** lists its results one under another, each whole (they ran off to the side, as the set
  list does on a phone, and a row was squeezed to 44px with its words spilling out).
- **A set search that says when nothing matches**, with Esc to clear it, and "1 part" instead of "1 parts".

### Faster

- **Type checks in under a minute, not over half an hour.** mypy is very slow on numpy 2.5's type stubs, so the
  new `typing` extra (`pip install -e ".[dev,typing]"`) keeps numpy under 2.5 for checking. Tests run the slowest
  first, so a run with `-n auto` ends sooner. CI uses fewer Actions minutes: ruff and mypy run once, installs go
  through uv, there is no macOS job, and the library check runs monthly, not weekly (from PR 14).
- **Building instructions are drawn over ten times quicker.** Each triangle of the model is filled once, instead of
  again for every step after it; the pictures are finished on several threads and packed at zlib's usual level
  (files about 1% bigger); and the outline of each part they are drawn from is kept between builds (read again
  when its LDraw file changes). The 70 steps of the example set took 20 s, now about 2 s, and 1.5 s on a repeat
  build. The pictures are the same, pixel for pixel.

- Blender's part repair splits only the faces that need it into triangles, not every face of the part each round,
  and skips a needless pass over the part's normals. A small saving on a first build; every part comes out byte
  for byte the same (checked on all 69 parts of the example set).

- **First-time setup gets LDraw and Blender side by side.** `cxscale setup --blender` downloads the two together
  when both are missing, and **Get started** has one **Download both** button for them, so setup takes about as
  long as the longer download instead of both in turn (and Blender unpacks while LDraw is still coming). The
  **Parts library** page has the same button.

- **Commands answer about four times quicker to start**: `cxscale --version`, `help`, `sets`, `doctor`, `tour`,
  `scales` and the like take about 0.17 s instead of 0.8 s. Making the command line (its help names the Bambu Lab
  printers) no longer loads the 3D libraries.
- **The window opens as soon as CXscale is ready**, instead of after a fixed 1.2 seconds: sooner on most computers,
  and never before CXscale answers on a slow one.

### Fixed

- **Restoring a backup stays inside CXscale's folder on Windows.** A backup holding a file name with a backslash or
  a drive letter (none of CXscale's own do) could have put that file elsewhere on the computer; such a name is now
  left out, and every path is checked once more before anything is written.
- **A backup doesn't choose the programs this computer runs.** The Bambu Studio path is kept from this computer, as
  the LDraw and Blender ones already were, and so is the emblem when the backup's is somewhere on another computer.
- **The Windows installer:** the embedded Python's download is checked (against `PYTHON_SHA256`, or else the
  checksum of the first download), an open CXscale is closed before an upgrade or an uninstall replaces its files,
  and pymupdf's layout and LLM add-ons (with their ONNX runtime, about 80 MB), which CXscale never uses, are left out.
- `cxscale fit SET --height` without the LDraw library says it needs it, rather than showing 2x.
- Blender's messages are read as UTF-8 on Windows, so a name with letters outside the code page can't stop a remesh.
- `setup.bat` offers the Blender CXscale is tested with (4.2, downloaded into its folder) before the newest from winget.
- Opening another page, or another set from the list, starts at its top instead of where the last page was
  scrolled to (adding the example from Get started opened its page half way down).
- A notice no longer covers the tour's offer at the foot of the window: it sits above it. On a phone a notice uses
  the screen's width instead of a narrow column.
- The **Parts library** page shows **Older solids** only once there are solids to look at: someone new was offered
  a few minutes' search through nothing.
- **Ctrl+K finds Learn's lessons and words**: type "lesson clearance" or "what is AMS" and Enter opens it on Learn
  (they're only listed once you type, so the first list stays short).
- **Learn has a Go to bar**, as a set's page does: the tour, How it works, your first print, the lessons, the words,
  the questions, Something wrong? and What's new, one press away (it stays at the top as you scroll).
- **What's new** on Learn lists titles, each opening to its few lines, with the first eight shown and **Show all**
  for the rest, instead of every entry in full (the What's new window from Ctrl+K still has them all).
- The set list's **Order** picker shows only from four sets, as meant (with fewer it showed anyway).
- Adding a set by its number no longer undoes a setting changed while the set was downloading (the new
  Rebrickable key was saved over the settings as they were before the download). The window's other settings save
  the same careful way.
- **Add a set** has a **Get a free key** link beside the Rebrickable API key, to Rebrickable's page for it. Once a
  key is kept, **Use another key** brings the field back (there was no way to change it in the window), and it
  comes back by itself when Rebrickable refuses the kept key.
- **Mini figures** says above Build when LDraw or Blender is missing, as a set's page does (it let you press
  Build regardless), and says that every photo is optional. Its color picker is named for screen readers.
- **Mini figures on a phone**: each part is a small card, its name over its color and LDraw number, each labeled.
  The color menus were cut to three letters ("yel", "rec").
- **On a small phone** the top bar's tabs and theme button all fit across it (the theme button was past the edge),
  and the 3D view's labels stay inside it instead of running off the side.
- **The tour's offer** waits off Get started and Learn, which have their own tour button (on a phone it covered the
  setup cards there), and is back on any other page.
- While the tour's offer shows, a page has room at its foot to scroll its last button clear of it (on a phone it
  covered *Combine the sets* and *Restore it*).
- On a touch screen the **?** help buttons are a finger's size (the one beside the API key sat too close to *Get a
  free key*), and the 3D model view has a name for screen readers while it loads, or if it can't.
- **Filament on hand** starts on *Choose a color* instead of the first color in the list (aqua), so pressing Add
  without looking doesn't count spools of a color you don't have.
- Two things saving the settings at the same moment (the LDraw and Blender downloads finishing together) no
  longer risk one undoing the other, or both writing the same temporary file.
- When parts can't be built, the note above them says what to do, where CXscale knows the reason: set up Blender
  (or LDraw) on the Parts library page, or **Swap…** a part that isn't in LDraw from the Parts list.
- `cxscale doctor` says how to fix what's missing, one line each: `cxscale setup` for LDraw, and `cxscale setup
  --blender` for Blender (or blender.org, on a Mac). It said to run `cxscale setup`, which doesn't fetch Blender.
- `cxscale` (or `cxscale app`) started at a terminal says where to begin: the tour on Learn, and `cxscale help`.
- Learn's glossary explains API key, nozzle and supports, and its questions say how to pause a long build and carry
  on later.
- The Printer page says what **AMS slots** means (4 for one AMS, 8 for two, 1 with none), and the note on the
  nozzle and Bambu Studio presets uses the card's width instead of a narrow column.
- **A download that was cut off part way is no longer taken as finished.** The connection closing early (Python's
  web reader doesn't always say so) now counts as a failed download, kept to carry on from, instead of an
  unreadable zip.

## 1.1.0 · 2026-12-10

### New

- **Compare every scale.** On a set's Build card: every scale side by side, with the model's size, the filament,
  time and cost, and whether its parts fit the bed. Give the space it has to stand in (a shelf, W × D × H cm) or the
  most hours you'll print, and the biggest scale that keeps to them is picked out, with **Use 6x** to go there.
- **Go to (Ctrl+K, ⌘K).** Type part of a set's name, a page, a scale or a thing to do (Build, Track printing,
  Compare every scale, Make a fit test) and Enter goes there; ↑ and ↓ choose.
- **Which plate next.** Track printing says which plate to print next: the next in step order when the plates
  follow the steps, else the one that needs the fewest colors loaded after the plate just checked, so the AMS
  changes least. **Show it** goes to that plate.
- **Undo deleting a set.** Deleting a set (or putting a built-in one back as shipped) says so with an **Undo** button,
  and `cxscale undelete SET` brings back the set last deleted under that number, as it was.
- **Undo a recolor or a swap.** The message that says what changed has an **Undo** button too, and `cxscale undo
  SET` takes back a set's last recolor or swap.
- **Drop a set's file on the window.** A parts list (.csv, .xml), a model (.ldr, .mpd) or a Studio .io dropped
  anywhere on the window opens **Add a set** with it chosen, and the set number its name gives filled in.
- **A set's link works as its number.** `cxscale fetch`, `cxscale official` and the window take a Rebrickable,
  BrickLink or lego.com link to the set as well as its number.
- **Technic pins that go in, and still hold.** Every pin end is shaped for printing (`library/pins.py`): its lip
  stands a set **pin hold** proud of the hole as cut (0.12 mm unless chosen, the same at every scale; LDraw's is 0.65 mm
  at 3.24x), its back hooks behind the hole's square-edged far end so it stays in, its collar is smaller than the hole's recess
  so it seats, a fillet takes away the corner where pins snap, and the tip has a lead-in. Holes print round: a
  pointed top on a hole printed on its side (no sag, no supports), notched corners and beveled mouths in axle holes,
  and a small bevel only where a pin hole opens on the plate. A pin end LDraw draws by hand is listed in the overrides (`pin_ends`) and
  shaped too: 61184, the pin with a bar. Loose pins and axle pins lie on a flat with their slots
  open to the plate (layers along the pin, no supports), and print solid (6 walls, 100% infill). **Pin hold** on the
  Size and fit card (`cxscale printer pin-hold`). Finished parts are cut again (CUT 20); solids are kept.
- **A fit test that tells the truth about pins.** The pin and axle holes are beam slices with the hole on its side,
  cut as a set's are, the pin is a real Technic pin end, and a new **pin hold** row has five pins from 0.05 to 0.2 mm
  of hold to try in one hole (`--joint hold`).
- **Three tighter clearances: Grip -0.15, Wedge -0.2 and Jam -0.3 mm.** The press fits now go as far below zero as
  the loose ones go above it (Jam mirrors Loose, Wedge Normal, Grip Easy), for a printer or filament that
  prints holes big. Everywhere a clearance is chosen: the set page, Technic pins and axles, the fit test,
  `--clearance jam` and the rest. Each has a color of its own (plum, slate teal and brown) on the tiles and the scale strip.
- **What a printed part's pattern costs, on its card.** A part with a printed pattern (a minifig face, a canopy's
  frame) now says, before slicing, about how many filament changes its print takes, the grams purged and the hours
  spent changing. Past an hour it is marked. Worked out layer by layer from the painted solid (within 2% of Bambu
  Studio's slice for 8017's canopy, which is 1,289 changes; rough for small parts but it picks out the costly ones).
- **Print it plain**, a button on that card (`cxscale plain SET PART`, `--off`, `PUT /api/sets/{id}/plain`): that
  part prints in its own color with its pattern left off, from the next build. The other parts keep theirs.
- **A phone alert when a long build ends.** A set's build or the pre-build that finishes or stops says so on your
  phone through ntfy (ntfy.sh, or a server of your own): a Phone alert card on the Printer page, with a test button
  (`cxscale phone https://ntfy.sh/your-own-topic --minutes 5 --test`, `--off`). Builds shorter than the minutes
  stay quiet. Only the build's name and how it ended are sent, and nothing until you give an address.
- **Making a solid again.** `cxscale part ID --again` forgets a part's solid and its finished parts and makes them
  afresh from LDraw. `cxscale solids` lists the big parts whose solids were made before Blender's step was improved
  (3c645f7: big parts keep the snap and the refine), and `cxscale solids --again` makes them afresh, each at the
  scale it was made at, a batch at a time. Each solid's note now says which Blender step made it, so this costs no
  pipeline change and no 68 GB rebuild. The first look reads each old big solid's size once (a few minutes).
- **Older solids, on the Parts library page.** A card that looks for those big solids and makes them again in the
  background, a batch at a time at the scale each was made at, with how far it got and about how long is left. A
  build goes first, as with the pre-build; Stop keeps what it made and the rest carry on next time; a phone alert
  says when it ends. (`GET` and `POST /api/solids/old`.)

### Changed

- **The window does what you'd expect of it.** Enter submits a field (adding a set, your printer, the phone
  alert, filament on hand, a failed piece, sharing plates); a button can't be pressed twice while it works, so a
  set isn't added twice; going to another page with a printer or phone alert change not saved asks first, and
  switching printers does too; Save says what it saved. A model file named for its set (`10019-1 Rebel Blockade
  Runner.io`) fills in the set number, and a Rebrickable or BrickLink link pasted as the number leaves just the number.
  What CXscale says no with reads as a sentence. The window's title names the page or set you're on, and "Apply the
  choice to" is remembered, and placed before the clearance choices it applies to; a build's result shows above the
  long parts list. Forgetting a printer picks it from a list of the others. Build with no LDraw library says why and
  starts nothing; with Blender missing it asks first, and coming back to the window (after installing it) looks
  for Blender again by itself. A message at the foot of the window goes away when clicked and stays while the
  pointer is over it, or on Esc. Keys for the list of sets: **/** finds a set, Enter opens the first found, Esc
  clears the search, and ↑ and ↓ go through the list. While a build runs the window's title starts with how far it
  is ("37% · …"), Shift-click in **Track printing** checks every plate since the one before, and Home puts the
  3D view back; **?** lists the window's keys. A model file dropped on a set's 3D model is put with that set (it used to open Add a set). On the command line, `cxscale progress SET --done 1-5 8` (and `--undo`) takes runs of plates.
  A screen reader hears the list of sets as a list, and the brand and a build's scale chip by the words they show
  (an accessibility scan of every page, light and dark, now finds nothing).
- **The tracker keeps up with quick checks.** Checks are saved one at a time in the order made, so checking several
  plates quickly can't end with an older answer showing; a check that couldn't be saved is put back; the focus stays
  on the plate you checked.
- **A cleaner window.** The clearance tiles, plates and notes show their color as a small tile, not a band down
  the side; an off switch reads as off; the Printer page's web address field and Save buttons match the rest; paths
  break at their spaces; the build's figures fill their rows; a part's size stays on one line; the scale's ruler no
  longer shrinks to a sliver beside the readout at laptop widths. The 3D view says what it is to a screen reader,
  the start page has one main heading, the welcome bricks stand still, scrolling respects reduced motion, and on a
  touch screen every control is at least a fingertip high. When CXscale stops answering, a bar at the foot of the
  window says so and goes once it answers again; a page that couldn't load loads by itself.
- **`cxscale -h` lists the commands by what they are for** (adding a set, your sets, building and printing, your
  printer, mini figures, the parts library, the window and your data), and a mistyped command gets the nearest
  real one ("Did you mean cxscale build?"). `cxscale solids` says so when nothing needs making again.
- **A big part Blender leaves cracked or unsnapped is made again finer.** A part too long for the usual voxel
  (`max_voxels_across`) that comes out of Blender with cracks, or only without the snap onto LDraw's surface, is
  remeshed again at twice the voxels across, and the better of the two is kept. On a sample of 30 parts at 2x this
  brought 208c01 from 0.22 mm off LDraw's shape to 0.02 and 65143c01 from 0.11 to 0.01. Parts that came out well
  are not touched, and parts that would need over 8 GB are not tried. Making every big part at 1400 across instead
  took twice the time and made 4 of 20 worse, so `max_voxels_across` stays 700. `cxscale solids` now lists the big
  solids made before this too.

### Fixed

- **Ready for the next trimesh.** Measuring a Technic pin's slot used a trimesh call that trimesh is taking out;
  it uses the one that replaces it, there since trimesh 5.0.
- **The fit test, mini figure arms, hands, hips and necks, and printed parts work with manifold3d 4.** A fresh
  install gets manifold3d 4 (the clearance's boolean engine), which renamed or dropped three things CXscale used and
  no longer welds a mesh's matching corners by itself: the fit test, the arm's pin knob and the mini figure sockets
  stopped with an error, and a printed part's paint fell back. They now work with manifold3d 3.2 to 4 (the tests
  pass on 3.2, 3.5 and 4.0). Its simplify also let the arm's side against the torso and the hand's cuff drift up to
  0.0007 LDU off flat; they are put back flat.
  Cutting a mini figure's joints no longer runs away with manifold3d 4: room for a hand in an arm took 9 GB and
  didn't finish (the union of the plug moved 26 ways, which manifold3d 4 cuts into ever smaller pieces where faces
  lie in one plane); it is now a Minkowski sum, under a second for that arm and at most about 35 s a joint. It leaves
  up to 6% more room than before, filling in between the 26 directions, never more than the clearance.
  The whole real-part suite (`pytest -m real`: 164 checks with the LDraw library and Blender) passes with manifold3d
  4.0 and trimesh 5.2. `pyproject.toml` now stops below trimesh 6 and
  manifold3d 5, so the next major version is tried before an install gets it.
- **The oldest library versions CXscale says it works with now really do.** It said manifold3d 2.5 and trimesh 4.0,
  with which it didn't start; it now asks for manifold3d 3.2, trimesh 5.0 and pymupdf 1.24.3, and the tests pass with
  exactly those (and numpy 1.26, Python 3.11). CI checks the oldest versions on every push, and runs weekly.
- **A ball socket that the clearance cut takes nothing from builds again with trimesh 5.2** (47325, a ball
  joint's open socket, stopped with "zero-size array"): trimesh 5.2 no longer gives an empty mesh's volume as 0.
- **Starting the pre-build, or making older solids again, just as the last run ends is no longer refused as busy.**
  A run says it is done a moment before it has closed Blender and sent its phone alert; one started in between waits
  for that now.
- An emblem SVG with nothing to fill (an empty path) says so again, rather than "need at least one array to
  concatenate" (trimesh 5).
- **Every piece on a plate printed by object slices in Bambu Studio's window.** Copies of one part were written as
  instances of one object, and in "by object" mode Bambu Studio's window gives only an object's first instance a place
  in the print order, so the other copies were left out (8017's step 12 at 3.24x: four pieces, three sliced). On
  those plates each copy is now an object of its own. Bambu Studio's command line sliced them all, which is why
  CXscale's own slice checks missed it. Build again to remake the step files.
- The worm 4716 was thinned 0.088 mm at 2x with BrickLink Studio's library: it passes now (checked again,
  2026-12-06).

## 1.0.0 · 2026-12-05

The first public release.

- Every LDraw part at 1x to 10x, with clearance added back on every joint, tuned to your printer with a fit test.
- Print-ready Bambu Studio projects: one color per plate, the best way up, supports and brims only where needed,
  big parts cut into pinned pieces.
- Building instructions and plates in building order, from a model file or a set's instruction PDFs.
- Mini figures from photos, capes in TPU, smooth arms and hands.
- Print tracking, reprints of failed pieces, and a window that works with a keyboard and meets WCAG AA in light
  and dark.

### New

- **Fine solids for every scale**, a switch in the Parts library's pre-build (`cxscale prebuild --fine`). Each
  part's solid is made once at the detail 6x needs, the same solid 7x to 10x would make, so no build at any scale
  makes a part again in Blender. Smaller scales use them too. It costs about three times Blender's time for each
  part made; the files are no bigger (a sample of 24 parts came out a third smaller). The card says what happens
  either way, and how many solids it would make again.

- **The example is a built model**: `examples/75895-1.mpd`, a 1974 Porsche 911 Turbo with its 70 building steps,
  LDraw's official model by Magnus Forsberg (CC BY 2.0). Its 3D model shows the car put together.

- **A clearance for Technic pins and axles apart from the studs.** The Size and fit card has a "Technic pins and
  axles" choice under the clearance: pin and axle holes get it, studs and tubes keep theirs, also within one piece
  (a 2x2 brick with a pin and an axle hole). It is kept for the printer in use at that scale, or at every scale
  without its own. `PUT /api/printer/technic-clearance`, `cxscale printer clearance easy --scale 3.24 --joint
  technic`. A set's own clearance for a scale no longer turns off the printer's per-joint numbers there.
- **One bed temperature for every print.** Setting `bed_temp_c` (in settings.json) sets the bed's temperature for every
  filament on every plate type, first layer included, in every project CXscale writes. Unset, each filament keeps
  its preset's own (Generic PLA: 55 C on the textured PEI plate).
- **A 3MF for each building step.** Plates by building step can now give every step a file of its own
  (`plates/steps/step-001.3mf` ...), with as many plates as that step needs: print a step, build it, print the
  next. `cxscale build --step-files`, setting `step_files`.
- **A Building order card** on the set page: one choice of By color, In step order or A file per step, each with a
  picture, the files the build will write (`plates/steps/step-001.3mf` ... and `not_in_a_step.3mf`), and where the
  steps came from (the model file, or the instructions' PDFs, with reading, review and the step list beside it).
  It replaces the two switches in the Plates card, which could disagree. `PUT /api/settings/step-plates`.
- **Steps from LEGO's instruction PDFs** for a set with no model file (`sets/booklet.py`, `cxscale steps`, "Read the
  instructions (PDF)" in the window). Each step's new pieces are read from the booklet and matched to the set's parts
  list; a review page shows each match, and a step list (CSV) can be downloaded, fixed and loaded again. Older
  booklets that are scanned pictures only are refused with that reason, keeping the set's steps; their step list is
  written by hand.

- **License and credits.** CXscale is AGPL-3.0-or-later ([LICENSE](LICENSE)). The README credits the LDraw.org
  Parts Library (CC BY 4.0), Bambu Studio's printer profiles, three.js, the fonts, Rebrickable and Blender, and
  every 3MF says where its brick shapes come from (`Designer` and `LicenseTerms` in its metadata).
- **[CONTRIBUTING.md](CONTRIBUTING.md)** (what to send with a problem, how to run the checks) and
  **[SECURITY.md](SECURITY.md)** (how to report a vulnerability privately).
- **[RELEASING.md](RELEASING.md)**: putting CXscale in a new repository and making a release.
  `python scripts/set_repo.py OWNER/NAME` points every link at the new repository.
- **A redesigned window.** A sidebar for Sets, Printer, Parts library and Mini figures, with LDraw, Blender and
  the printer's status at its foot; bold type (Outfit and Figtree, bundled, so it works offline); and the same look in
  light and dark. It fits a narrow window and a phone.
- **A workshop look.** The window reads like a build sheet: warm drafting paper with a build plate's dot grid, ink
  type, one brick red for what you act on, and every number in a monospaced face. Each set sits on a dark build plate
  with its name on a strip of label tape and its numbers on a spec label. The scale slides along a ruler with a 1×1
  brick for a handle, sizes are drawn as dimension lines, each scale's clearance square is a little brick with its
  stud, and the Build button is a brick with studs along its top. Buttons have a brick's side under them and press
  down when clicked; "Setup needed" has a strip of caution tape. The clearance colors keep their meanings.
- Opening **Sets** no longer scrolls the page down a little (the list of sets had the same name as the address).
- **A 2×4 brick in 3D** in each set's header, at the scale you pick, beside a 1× one for comparison. Drag to turn it.
- **See a built part in 3D**: **3D** under any built part in the results opens it, from its file in the build, to turn
  and zoom (three.js, bundled). The server gives a part's shape only for a file of that build (`/api/part-mesh`).
- **Build progress you can read**: a ring with the percentage, the stages (checking, building parts, fitting joints,
  writing files, instructions), the part it is on, the time taken and about how long is left.
- **Getting started**: when LDraw or Blender is missing, the window opens on three steps (download LDraw, get
  Blender, add a set), each done right there; **Get started** stays in the sidebar until they are.
- The mini figures page has the same sidebar, header and controls as the rest of the window.
- **Your builds.** A set's page lists the builds it already has (scale, clearance, draft or not, plates, grams, hours
  and when), and **Show** opens one's results, plates and **Track printing** again without building. A set with a
  build keeps its **built** badge after the window is closed. `cxscale builds SET` lists them too.
- **An estimate before you build.** The **Build** card says about how much filament and time (and money, with a spool
  price) a build at the chosen scale takes, from the set's build at that scale, else the nearest one scaled by the
  cube of the scale. `cxscale builds SET --at 5` does the same.
- **The parts list in the window.** **Parts list** on a set's page: each part with its color, count and LDraw name,
  a search, a filter by color, three sorts, and **Download .csv** (it imports again as a set). Parts your LDraw
  library doesn't have are marked before you build.
- **Edit a set.** **Edit set** renames a set and keeps notes on it (`cxscale rename SET "Name" --notes "..."`), and
  deletes one you added, or puts a built-in set you changed back as it shipped. The window could not delete a set
  before.

- **Official models from the LDraw library.** **Find its model…** on the 3D model page (`cxscale place SET --find`)
  looks for the set's model by its number, first in the LDraw folders on your computer (BrickLink Studio's too: a
  file named after the set), then in the LDraw library's official models online (library.ldraw.org, about 1,500
  sets), and puts a parts list's pieces where that model has them. **Use its official model** beside **Fetch the set** on the
  Add page (`cxscale official 10019-1`) adds a set from one: its parts and colors, with building steps for the
  instructions and its stickers printed on. Only the set number is sent. Sets looked up are remembered, so the next
  is quick; the library doesn't have every set, and says so.
- **A model's stickers print with their parts.** In a model file a sticker is a piece of its own, laid on another
  piece; on its own it can't be printed. A build now finds the piece each sticker is stuck to and paints the
  sticker's print onto that piece in the 3MF (its background in the sticker's own color, each color on its
  filament), as LDraw's own stickered parts are, so it prints with the part. The part takes the plain part's shape
  (built before, it isn't made again). A sticker on no piece is left out, with a warning, rather than printed as a
  paper-thin slab. The 3D model shows stickers and printed parts' prints too.
- **Stickers print from any model, not only one with building steps.** A model file with no STEP lines (many MOCs)
  used to lose where its pieces go, so its stickers were left out and the 3D model was a packed block. Its pieces
  now keep their places: the 3D model shows it put together, and its stickers print on their pieces. A model put with
  a parts list (Find its model, or Use its model file) keeps its stickers too, though a parts list has the sticker
  sheet rather than each sticker, and a build of the list prints them on their pieces; forget the model file and
  the list builds plain again.
- **The set in 3D.** **3D model** in a set's header opens a page with the whole set put together at the scale you
  pick, to turn (drag), move (right-drag, shift-drag or two fingers), zoom (wheel or pinch) and look closer (double
  click). Pieces you have printed are solid and the rest see-through (or solid, or hidden), from **Track printing** of
  the build at that scale; a piece printed and then recolored still counts. It is in the set's colors as they are
  now, so a recolor shows at once (**Recolor…** is on the page too). Beside it, to show how big it is: the set at
  1x, a 2×4 brick, a mini figure, a soda can, a bank card and a 30 cm ruler, each labeled, on a floor grid of a
  stated size. A slider goes through a model's building steps, and a color can be picked out of the rest. A set from
  a parts list (from Rebrickable, say) gets its pieces put together by **Use its model file…** (or `cxscale place SET
  FILE`): the set's model as an .ldr, .mpd or Studio .io, such as an official one from the LDraw library. The parts
  list still counts (a piece of another color in the file shows in the set's; pieces the file doesn't have go
  beside it), and builds don't change for it. Without one, the pieces are stacked into one block as big as they take
  up, each set down where it sits lowest, or laid out in rows. Each part's shape is LDraw's own, kept in the cache after the first look.
- **Recolor a set.** **Recolor…** in the parts list (or `cxscale recolor SET OLD NEW`, `--part ID` for one part)
  prints one of a set's colors in another, in the parts list and the building steps alike: the built-in excavator,
  whose parts list gives no colors, can come out light bluish gray, or a red model blue.
- **Swap a part.** A part your LDraw library doesn't have has **Swap…** in the parts list (or `cxscale swap SET OLD
  NEW`): give the number of one it does have, and it is used instead, in every color.
- **Copy a set.** **Make a copy…** in **Edit set** (or `cxscale copy SET NEW_ID`) makes a set of its own from one you
  have, to recolor or change without touching the first. Its builds stay with the first.
- **Told when it's done.** A build that finishes while the window is in the background says so in a notification
  (the first press of **Build** asks whether it may) and with a check mark in the tab's title until you look.
- **Know before you build what won't fit the bed.** The **Build** card says, at the scale you pick, which parts are too
  big to lie straight on your printer's bed and what the build does with each: laid across at an angle, cut into
  pieces that fit, or (with `split_big` off) a file of its own. For a set from a model file with steps it also says
  how big the finished model is. Sizes come from the set's newest build, as it stood each part to print, else from
  LDraw's own parts (`cxscale fit SET --scale 7` on the command line). On the example excavator at 7x it names the
  same three parts the build cuts.
- **Filament on hand.** Keep count of the filament you have, color by color (**Filament on hand** on the Printer page,
  or `cxscale filament red 1000`, `+1000` for a new spool), and the tracker says, for each color still to print,
  whether you have enough or how many spools to buy (`cxscale progress` too).
- **Faster.** Every command starts in about a fifth of the time (0.13 s instead of 0.61 s: the sets no longer load
  the 3D library just to check a part number). Plates with a part laid across them are packed up to 9 times faster
  (at 7x, the example excavator's plates took 0.9 s instead of 8.2), with every part in the same place: most spots
  on the plate are now ruled in or out by a quick test against each side of a part, and only the rest measured.
- **Download a build as one .zip**: the download button under each of **Your builds**, or `cxscale export SET
  [BUILD]`. To move a build to another computer, or send it to someone with a printer.
- **Back up and restore.** The **Backup** card on the Printer page (or `cxscale backup`, `cxscale restore FILE`)
  keeps your sets, printers with their fit-tested clearances and spool prices, what you checked while printing, your
  emblem and mini figure photos in one .zip; not the builds, which are made again from these. Restoring keeps the
  computer's own LDraw and Blender, and its Rebrickable key unless the backup has one (`--with-key`).
- **When it's done.** The tracker says when the plates left will be done at the hours a day you print ("At 8 h of
  printing a day, done about Tue 3 Dec").
- **`cxscale where PART`**: the sets that use a part, in which colors, its printed versions included.
- **A build queue.** While a set is building, **Build this set** reads **Add to the queue**: press it on any set's
  page, at any scale, and the builds run one after another, in the order you asked, while you're away. A **Build
  queue** card lists them (the one building, what's next) and takes a waiting one off. Before, a second build had to
  wait until the first was done, and builds asked for together could start in any order.
- **Estimates that count walls and infill.** A part's walls and top and bottom skins are printed solid to the same
  depth at every scale (about 0.9 mm), and only the inside is infill (15%, as Bambu Studio's standard process). So a 1x
  part is nearly solid and a 10x one mostly infill: filament no longer goes with the cube of the scale. Parts built before keep their files and have their surface measured once. And with
  builds at two scales, the estimate for a third is worked out from how filament and time grew between them, not from
  the cube of the scale (`shell_mm` and `sparse_infill` in the settings).
- **Combined sets keep their building steps**: each model's steps one after the other, each model standing beside the
  last in the instructions' pictures, so plates by building step and the building instructions work for them too.
- **Adding a set never replaces another without asking.** Importing or fetching a set with the number of one you
  have asks first; before, the old set was replaced without a word.
- **The window says what was added.** After an import, a fetch or a combine, the page was drawn again and lost the
  "Added ..." line and the list of what couldn't be matched; it now stays.
- `cxscale part` says when a part came out open and got no clearance, as a build does; it didn't say so before.
- Good news looks like good news: a message such as "Demo deleted." showed in red under "That didn't work".
- **Free space from the window.** Each build under **Your builds** says how much space it takes and has a delete
  button. The **Parts library** page has **Builds on disk**: every build's size, the biggest first, with **Delete draft
  builds** and **Delete builds of deleted sets**. What you checked on the tracker is kept. A build that is running can't
  be deleted.
- **Combine sets in the window.** **Add a set** has a **Combine sets** card: check two or more sets, give the new set a
  number, and they become one set that prints on shared plates.
- **Missing** in the parts list shows only the parts your LDraw library doesn't have.
- **BrickLink wanted lists.** `cxscale import wanted.xml --id ID`, or **From a file** in the window, reads
  the `<INVENTORY>` BrickLink and Studio save. Its color numbers are read as BrickLink's own, which differ from
  LDraw's (BrickLink's 11 is black, LDraw's 11 light turquoise); mini figures, sets and gear in the list are left out
  and listed in the import's report.
- **The parts list on the command line.** `cxscale parts SET` lists each part with its color, count and LDraw name,
  marks the parts your LDraw library doesn't have (`--missing` for only those, `--color` for one color), and
  `--csv FILE` saves the same Part, Color, Quantity file as the window's **Download .csv**.
- **Combine sets.** `cxscale combine NEW SET SET ...` makes one set of two or more, the same part in the same color
  counted together, so they print on shared plates (fewer half-empty ones). The first set's clearance is kept, and a
  scale's own clearance where every set agrees on it.
- **Free the space builds take.** `cxscale clean` lists every build's size on disk, biggest first, and deletes the
  builds you name (`--build 3x-normal`), every draft (`--drafts`), all but each set's newest N (`--keep N`), the
  builds of sets you have deleted (`--orphans`) or all of them (`--all`); `--dry-run` says what would go first. What
  you checked on the progress tracker is kept and comes back when the build is made again. `cxscale builds` says how
  much space each build takes too.
- **`cxscale delete SET`** deletes a set you added, or puts a built-in one you changed back as it shipped, as **Edit
  set** does in the window. Its builds are kept until `cxscale clean`.
- `cxscale import` says when the set it adds takes the place of one with the same id.

- **Projects for two-nozzle printers: H2D, H2D Pro, X2D and H2C.** A project for one keeps both extruders' settings
  and a filament map as Bambu Studio saves them (read from projects Bambu Studio 02.09.01.70 saved on an H2D and an
  H2C, the H2C with its rack of six hotends on the right), the H2D Pro and X2D with what their own presets change.
  Every filament starts on the first nozzle with Bambu Studio's "Auto For Flush" map, so it splits the colors
  between the nozzles where they purge least when it slices; each extruder gets its own purge table. Checked by
  slicing a three-color plate for each printer and nozzle size in Bambu Studio, and by opening one in it.
  `cxscale printer --model H2D` picks one.
- **Nozzle sizes.** The printer's nozzle (**Nozzle** on the **Printer** page, or `cxscale printer --nozzle 0.8`):
  0.2, 0.4 (the default), 0.6 or 0.8 mm. Projects then carry that nozzle's own machine, process (0.10 mm layers for a
  0.2, 0.40 mm for a 0.8 ...) and Generic PLA presets, for every printer Bambu Studio has them for, so Bambu Studio
  doesn't ask to adapt each plate. The time and filament estimate follows the nozzle too: fitted to Bambu Studio
  slicing a 2 x 4 brick, a 2 x 4 plate and a round 1 x 1 at 1x, 2.5x and 5x with each nozzle (a 0.2 takes about four
  times as long as a 0.4; a 0.8 puts down more plastic, faster, in thicker layers). The fit-tested clearances are a
  0.4 mm nozzle's: print a fit test with another one.
- **Projects for the Bambu Lab H3C.** Its one extruder takes a rack of nine hotends (the eighth a TPU one), and a
  project for it now says so as Bambu Studio does: read from a project Bambu Studio saved on an H3C, and checked by
  slicing a three-color plate in it. `cxscale printer --model H3C` picks it.

### Changed

- **The pre-build counts the parts made again finer above 3x.** "Build the whole library" at 4x and up now counts
  the solids made for a smaller scale that Blender makes again (`PartBuilder.fine_enough`) and says so ("10,653 of
  them made again"), so its time is no longer far too low. The notes it reads are kept, so asking again, or at
  another scale, stays quick. While the library's parts are counted the first time, the card says so.
- **Paused builds are easy to find.** A set with a paused build has a "paused" badge on the Sets list (its scales
  in the tooltip), and the sidebar's Sets shows how many builds are waiting to carry on. `/api/state` gives them
  as `paused`.
- **The 3D model starts filling its view.** It fits the model's box from every side it turns to, not a sphere
  around it, so a long, low car no longer sits small in the middle.
- **A model's minifigure steps are named apart, so the building steps line up with the booklet.** A step of only
  minifigure pieces is "Minifigure 1" in the instructions (picture `minifigure-1.png`, plate file
  `plates/steps/minifigure-1.3mf`) and the other steps count from 1 without it (`SetDef.step_labels`). Plates name
  their steps the same way; a set with no minifigure step builds as before.
- **Which way up a part prints goes by what is best for the model, not by the least to support.** Fit, then strength,
  then looks (`library/orient.py`): panels, Duplo and tall bricks print studs up, bars, pins, swords and blades lie down, wheels lie on
  their side, tiles and prints show the face that was on the plate.
- **Minifigure arms and hands are smooth** (`library/smooth.py`): LDraw draws them with flat faces 1 to 3 mm wide at 3x.
  The standard arm (all 49 versions, left and right) is made afresh from its true curves and the hand from its own shape
  with the cuff made round; the pin, the hand's hole, the grip, the gap between the fingers, the post and the side
  against the torso are cut exactly. Other arms and hands (hooks, wings, giant arms) stay as LDraw draws them.
- **A part too big for the bed is cut into as few pieces as can be, and they print together.** Cuts no longer go
  right across the part in an even grid: each is made where it leaves the fewest pieces (at an angle, where that saves
  one), and of those, where all of them fit one plate. Set 8017's 58846 at 3.24x was four pieces and is now two; its
  3028 (6x12 plate) is cut 78 mm from one end, not in the middle, so both pieces fit one plate. A copy's pieces and
  pins go on one plate, side by side, or on as few plates as can be one after the other (8017's two 58846 and two 3028
  were spread over 10 plates, pins apart, and are now a plate each). The tracker counts uneven pieces by their size.
- **Mini figure parts are on plates of their own.** They used to fill the gaps on the bricks' plates, with extra
  copies in `minifigures/minifigures.3mf`. Now those plates are the set's own: numbered after the bricks', with
  nothing else on them, one color a plate, marked "mini figures" in the window and `plates.txt`. Plates by building
  step keep them apart too. A color's own file (`plates/black.3mf`) no longer has them.
- **A set's build comes before the pre-build, and the window stays quick while it runs.** The pre-build built its parts
  in the window's own process and could start its next part ahead of a build that was waiting. A build waited for minutes
  on one huge part (385ap01, 670,000 faces), with the window frozen. Now the pre-build has a process of its own, at a
  low priority; it is cut off at once when a build is asked for, and carries on after. A part that takes over 20
  minutes is given up and reported, and parts that failed before are tried last, not first at every start.
- **The pre-build is about four times quicker.** It built one part at a time, on one core. Now the window builds as many
  at once as three quarters of the computer's threads and its memory allow (16 on a 22 thread computer, where a
  part takes 2.3 s instead of 9.6; `CXSCALE_PREBUILD` sets it), and a printed part that needs Blender takes its plain part's solid when the two are the same shape all over.
- **Mini figure joints are cut side by side.** They were cut one after another, two thirds of a first build's time for
  8017 (84 s, now 22 s).
- The window says how far it is while the parts are got ready for the plates (it kept saying it was cutting joints).
- **Capes are made thick enough to print.** LDraw's cape is a sheet 0.12 mm thick at 1x (0.39 mm, two layers, at
  3.24x), which tears. A cloth part thinner than the new cloth thickness setting (0.8 mm, four layers, to start) is
  made that thick; its outline and neck hole stay as they are. **Cape and cloth thickness** on the Plates card,
  `--cloth MM` for one build, 0 for as drawn. See [docs/sets.md](docs/sets.md#cloth-parts-print-flat-in-tpu).

- **CXscale ships no sets of its own.** The half-identified excavator it came with is now only a test set; the
  window opens on getting started, and the guide's examples use set 30434.
- **Builds are quicker, with the same files.** On a 126-part set on 4 cores: a new clearance 61 s to 43 s, a new
  scale 81 s to 51 s, the same build again 22 s to 9 s. Each output file was checked byte for byte against the
  old build's. Run `setup.bat` or `./setup.sh` again to install the two new libraries this needs (threadpoolctl and
  xxhash).
- **A time left you can trust.** It's worked out from each part's size and what it still needs, and learned on your
  computer from each build, rather than counted from the parts done. While new parts are in Blender (once ever for
  each part, and impossible to time beforehand) it says how many instead. It goes away again if a step runs well
  over. The ring follows the time, so half way through the time is about 50%, and the queue shows each build's
  time left. The time left also shows in `cxscale build`.
- **A finished build stays finished.** Building a set again with the same settings is instant, as it was meant to be,
  even after settings that change nothing in the files: the filament you have (which **Track printing** changes as you
  print), spool prices and currency, where programs are, your other printers, and clearances for other scales. Each of
  these used to make the next build of every set start over. A build that is made again now says why ("Built again
  because of the space between parts on a plate").
- While a big build makes parts again finer for its scale, the build's progress says so ("12 parts in Blender (all
  made again finer for this bigger scale)") instead of calling them new parts made once ever, and a build on one
  worker counts those parts as waiting for Blender, not as ready to cut, so its time left is no longer too short.
- **No more Blenders than the memory holds.** Before it starts another Blender, a build works out about how much
  memory each part's remesh takes (from its surface and voxel: gears take five times more) and starts it only if
  that fits in what was free, else a smaller part goes first; one Blender always runs. A computer with little memory
  builds a big set more slowly instead of having Blender killed part way.
- **One bad part no longer fails its whole group.** When a Blender working through several parts stops (it crashed,
  or ran out of memory), each of its parts is tried again in a Blender of its own, so only the part that brought it
  down is reported as failed.
- **Pause a build and carry on later.** The build's progress has a **Pause** button, and the **Build queue** card
  has one for each build: a waiting build is held back, and a building one stops as soon as the parts already in
  Blender are done. Those parts are kept, so **Carry on** starts where it stopped instead of at the beginning. Builds
  that were building, waiting or paused when CXscale closed come back paused in the queue, with what they were asked
  to build, so a closed window no longer loses them.
- **Smoother big prints.** Above 3x the parts are now made with a finer voxel, so curves and edges stay within a
  few tenths of a mm of the real shape: at 6x the worst spots of curved parts went from about 0.7 mm off to 0.16 mm,
  and at 10x to 0.28 mm. A part that comes out worse at the finer voxel is made the old way. Very big or toothed
  parts are kept to what Blender can make in a few GB of memory. The
  first build above about 4x remakes the parts that were made in Blender at a smaller scale, once; if Blender
  can't, the part is made as before. Builds at 3x and below are unchanged.
- **Prints come out closer to size.** Every project now turns on two of Bambu Studio's settings: **precise Z
  height**, so each part's top is at its own height rather than the nearest whole layer (a stud at 3x is 25.5
  layers tall), and **precise outer walls**, so walls are laid at the model's edge rather than half a line
  outside it. Neither adds print time. Studs and holes fit a little looser than before, so if you tuned your
  clearance with a fit test, print a new fit test and pick again.
- **First builds are quicker, with the same files.** Building a set whose parts are new to your computer took 307 s
  and now takes 230 s (the 126-part set on 4 cores). Blender used to work out each part's remesh and decimate
  twice; it now does each once, and the steps before Blender are quicker too. Each Blender is given more parts
  as it comes free, rather than a fixed share queued up front, so the last minute of a build no longer runs on
  one core while the others wait. The solids and each part Blender made
  were checked byte for byte against the old ones.
- **The same build gives the same files.** One check on a part's solid used a random number that changed from run to
  run. For a part on the edge of that check (4032 at 3x), one build would use LDraw's own shape and the next would
  send it to Blender. That number is now the same every time.
- **A quicker window.** A set opens in half the time: the 3D brick at its top is made once and moved from set to
  set, rather than made again with its shaders each time. A set's 3D model shows its parts three times sooner the
  first time (10.6 s to 3.6 s for a 98-part set): their shapes are read from LDraw with one library, one part at a
  time, rather than six at once each on its own. The list of a set's builds and the storage page measure the
  builds from the folders' listings, about 100 times quicker. The browser keeps the window's scripts and checks
  them, instead of loading them all again each time the window opens.
- **The program is now CXscale.** The command is `cxscale`, the launchers are `CXscale.bat` and
  `CXscale.sh`, the settings and build folder is `~/.cxscale`, and the environment variables are `CXSCALE_HOME`,
  `CXSCALE_WORKERS` and `CXSCALE_BLENDERS`. Run `setup.bat` or `./setup.sh` again to install the new command and
  shortcut.
- **Mini figures.** The page, the `cxscale minifigure` command, the fit test's joint and a build's `minifigures/`
  folder have the new name. Parts lists and LDraw files that use the old words for these parts are read as before.
- **A new look**: a CX icon on a brick-red tile, and a little brick in its own color, with its number, beside each set.
- The color LDraw calls after a toy theme is now **clay brown**; parts lists that use the old name still match it.
- **Print times are closer to Bambu Studio's.** Fitted to Bambu Studio's own estimate for three parts at three
  scales on a P2S: time is the plastic at **9 mm³ a second** (it was 6) plus **0.19 min for each mm of a part's
  height** (layer changes), and **7.5 min to start each plate** (heating, leveling). The estimates were a third out
  on average and are now about a sixth: Bambu Studio gives a 2×4 brick at 5x 3.7 h, which CXscale put at 5.4 h and now
  puts at 3.8 h. Settings saved with the old 6 move to 9 once; a rate you set yourself is kept (`minutes_per_mm`
  and `plate_start_minutes` set the new parts).

### Fixed

- **Big parts with thin walls lost the step that makes a solid true to LDraw's shape.** Blender's crack count was
  stricter than the build's own cleanup, so a solid the cleanup would close counted as cracked. Blender then made the
  part again without snapping it onto LDraw's surface and without the refine. The snap could also pinch a thin wall
  itself, and one bad split stopped the refine for the whole part. Now cracks are counted the way the build cleans a
  solid. Corners that would pinch a wall stay where the voxels put them while the rest of the part is snapped. A big
  part's refine goes on past a crack, splitting only where it is still more than 0.02 mm off. At 2x, 30187c03 went
  from 0.09 mm off to 0.04 (and now comes out closed), and 84637bp07 from 0.13 to 0.002. At 6x detail, 95658 went
  from 0.14 to 0.035. A sample of 32 parts takes 16% more disk, mostly those two; small parts are the same size.
  Solids already in the cache stay as they were.
- **The pre-build's disk space was too low.** It counted 2 MB a part for its solid and its cut part each; a
  library's solids are about 3.3 MB each (68 GB at 2x). It now goes by the average size of the files already in
  the cache, once there are 30 to go by, and doesn't count a solid made again, which takes the old one's place.
- **A model from LDraw's library was named "main".** Its first file's title is just "main": that now counts as
  no title, so the set takes the file's name (or the name you give it).
- **Find its model missed most sets in LDraw's library.** The library lists its sets in number order (9396, 10133,
  75895) and the search compared them as text, where 75895 comes before 9396, so it looked on the wrong pages
  and said there was no model. And the library's set pages no longer link the model file (they have a Download
  button): the file is now found beside the model's picture.

- A cape's own file (`black/50231_..._tpu_x1.3mf`) put it on the PLA slot of its color, not the TPU one (the plate
  files had it right), and a set whose only part in a color was cloth could not be built.
- A torso's bottom is left as LDraw draws it: for some torsos (973psz) the whole top of the hips was cut room for, not
  just the posts, so the torso sat 0.3 mm loose on them. The same for a hand in an arm (3819).
- Working out the faces drawn over each other of a huge part took minutes and 4 GB; now seconds (`overlaps._choose`).
- Mini figure arms push into a printed torso: the shoulder pin's barb, 0.35 to 0.65 mm too wide for its hole at 3.24x and
  made to be squeezed in as molded ABS, now stands out 0.1 mm, on three thin fingers that bend (`minifigure/knob.py`).
- Supports go by what would print in mid-air, found layer by layer (`library/overhang.py`): a piece that starts with
  nothing under it, or one that reaches more than 6 mm out held at one end. A clip, a hinge finger or an inverted slope
  that had none now has them, and Technic bricks, plain inverted slopes and legs that had them don't.
- **A shallow slope underneath gets supports.** An underside flatter than 30° that runs more than 12 mm out, held all
  along its foot, was printed in mid-air: its layers each stand out less than a line's width, so the layer check never
  saw it. In set 8017 that was 58846's tapered edge (Bambu Studio warned of a floating cantilever on both pieces), the
  inverted 3 x 2 slope 3747a (26°) and the upside-down TIE dish 3960ps2 (`overhang.slope_run`).
- The pre-build runs fewer parts at once (a quarter of the threads) while somebody is at the computer: folders opened
  2 to 3 times slower beside it.
- A part's solid whose notes file was damaged (the power went off) is made again; parts cut from it could come out the
  wrong size.
- A build stopped while it was writing a part's solid can no longer leave half a file in the cache.
- **Capes and other cloth parts print flat, in TPU.** Set 8017's cape (522) was built as LDraw's formed cape, the
  shape it has hanging on a figure, which prints as a stiff shell. A cloth part is now built as its flat sheet (522
  as 50231 "Minifig Cape Cloth"), on a TPU filament slot of its own that Bambu Studio opens as the printer's Generic
  TPU, on plates of its own (`plates/black_tpu.3mf`), marked "TPU" in the window, in Bambu Studio and in
  `plates.txt`. See [docs/sets.md](docs/sets.md#cloth-parts-print-flat-in-tpu).

- **Opening every plate of a big set in Bambu Studio crashed it.** Bambu Studio can't open a project of more than
  36 plates (37 crash it), and set 8017 at 3.24x has 39. A plate file of more than 36 plates is now written as
  several (`all_colors.3mf` holds plates 1 to 36, `all_colors_2.3mf` the next 36 ...), each with only its own
  plates' parts, and the window has a button for each. Each plate's "In ..., plate ..." says which file it is in.
- **The solids pre-build stopped for good on one bad part** ("'Scene' object has no attribute 'merge_vertices'"):
  a Blender run that left an empty file. That part is now reported as failed and the pre-build carries on; only
  five batches failing in a row stop it.
- A test undid the setting that keeps tests out of `~/.cxscale`, and wrote a ten-part list into the real cache
  (harmless: the window works the real list out again, which takes a couple of minutes once).

- **The window's colors meet WCAG 2.2 AA in light and dark.** Gray text is a touch darker on the sidebar and
  sunken panels, the edges of fields, switches and choices are clear against their panel (3:1), the Easy and
  Loose clearance colors are deeper so their letters read, and the marks on green and red icons read in dark.
  Three of the set marks' colors are darker for their white letters. `tests/test_colors.py` checks every pair.
- **Brick colors match the standards.** Seven colors' values had drifted from Rebrickable's (magenta, medium
  blue, medium nougat, bright light blue, sky blue, trans-yellow, trans-neon green). LDraw's newer names (Light
  Brown, Spud Orange, Pearl Silver, Trans Bright Reddish Lilac) and BrickLink's (Rose Pink, Royal Blue) now read
  as the same colors. Every LDraw code and BrickLink number was checked against LDraw's color file and
  BrickLink's color guide.
- **The Technic connector 47325 and the ball sockets 5 x 2 (47296, 61053, 61054) come out whole, with their
  clearances.** Blender's remesh took the inside of their walls for outside: 47325 came out at 1,850 mm³ at 2x, its
  axle end as sheets, open and with no clearance. These parts (listed under `winding` in fit_overrides.json) are now
  filled by winding number instead (`library/winding.py`): LDraw's faces are read the way LDraw says they point
  (BFC: a file's `CERTIFY CCW` or `CW`, `INVERTNEXT`, a mirrored placement), a grid is counted inside or out along
  rays, and the closed solid it gives is remeshed in Blender and snapped onto LDraw's surface like any part. 47325
  (which LDraw leaves open where 47326's rubber insert covers it) closes where the insert sits: 6,300 mm³, and with
  the insert it matches 47326 to 1.5%. Its ball seat is eased like 47326's. Built and checked with Blender 5.3 at 2x;
  a solid already cached for one of these parts is made again.

- **Found on Windows** (the bug hunt above ran on Linux):
  - **Saving a build as a .zip failed.** The temporary file was left open, so Windows couldn't delete it once sent
    (and every download leaked a file handle).
  - **`ABC` took the place of set `abc` without asking.** Windows (and macOS) keep them in one file. A set id is now
    one set whatever its case: adding, copying or combining under another case of an id there asks or refuses.
  - **Set ids Windows can't keep as folders are refused**: one ending in `.` (Windows drops the dot, so `abc.` shared
    `abc`'s builds) and its device names (`con`, `nul`, `aux`, `prn`, `com1`-`com9`, `lpt1`-`lpt9`: a `nul` set couldn't
    hold a build). An id made from a file's name gets `-set` added when it would be one.
  - **The Parts library page was wider than a phone**: a long Windows path (`C:\Program Files\...`) and the "Make the
    solids now" button wouldn't wrap.
  - **The curved-top brick's tubes stood loose** (6192, 30337) with BrickLink Studio's LDraw library: it draws them
    whole, but a fifth of a millimeter (at 2x) short of the ceiling, touching it along a line. They are now joined
    up to it, as the tubes LDraw.org's library draws open are put back.
  - **The ball foot's socket was loose** (32475) with Studio's library, which draws its cavity wider than the ball:
    0.45 mm too wide at 4x, 1.4 mm at 10x. A stated ball seat drawn wider than the ball is now built in to the ball
    plus the clearance, a true sphere where its walls are, with its opening left as drawn.
  - `pytest -m real` on Windows with Studio's LDraw library and Blender 5.3: tests now allow for parts Studio
    draws closed, a hundredth of a millimeter differently, or not at all. Four still fail there (the Technic ball
    sockets 5 x 2 come out open, and the worm 4716 is thinned a hundredth short), all where Studio's library draws a
    part differently from LDraw.org's, with which they pass.
- **The scale slider jumped near 3.24×.** The big number beside it grew for "3.24×" and pushed the slider out from
  under the pointer, which then picked 3×, and back. The number now keeps one width.
- **A set with no built model says so** on its page, and how to get one on its 3D model page.
- **A set could vanish.** Two rows of one part adding up past 10,000 saved a set that couldn't be read back. The
  limit is now 1,000,000 pieces of a part in a color, a set is checked before it's written, and it's written whole
  or not at all. Settings are too.
- **Nothing is replaced unasked.** `import`, `fetch`, `official` and `combine` refuse to take the place of a set
  with the same id without `--replace`; combining in the window asks first. `import` takes its id from the file.
- **Restoring a backup changes nothing unless all of it can be read.** A broken settings file stops it (it used to
  read back as the defaults, losing every printer), and a damaged set's file is left out, said, rather than
  replacing a good set.
- **Odd files import, or say why not.** Spreadsheet CSVs with semicolons or tabs, blank lines or extra columns;
  wanted lists with an XML namespace; LEGO's own color names (Bright Red, Medium Stone Gray); LDraw's direct
  colors; quantities like `inf` or 1e12; model lines with unreadable or infinite numbers; damaged Studio files.
- Swapping to a part LDraw doesn't have is refused. A bed is 20 to 2,000 mm each way. `progress --failed` finds
  the part's color itself and no longer suggests the wrong part; `share` says when nothing is left. Counts read
  "1 part", not "1 parts".

## 0.9.1 · 2026-11-26

### New

- **Setup does the whole job.** After installing, `setup.sh` and `setup.bat` offer to download the LDraw library, check for Blender (and offer to install it with winget on Windows or Homebrew on a Mac, or print the command for Linux), and open CXscale. Every step asks first; `--yes` (`-Yes` on Windows) says yes to all, and with no one at the terminal (as in CI) it asks nothing. CI runs `setup.bat` on Windows too.
- **A new README**: a quick start from clone to first print, what a build writes, troubleshooting, and screenshots. The full reference moved to [docs/guide.md](docs/guide.md).

## 0.9.0 · 2026-11-26

### New

- **Draft quality** (**Draft quality** in the Plates card, or `cxscale build --draft`): for test prints, curves are rounded a little less finely and the solids aren't refined onto LDraw's shape after the remesh, with the same clearance. On a 39 part set at 3x with 4 cores, a first build took 14 s instead of 65 s and its files were 18 MB instead of 65 MB, with every part closed and the same studs and tubes eased. Draft builds and their parts are kept apart from full ones (`3x-normal-draft`, `solids-draft`). The mini figure maker and the scale display always build in full.

- **Set up on a Mac or Linux**: `./setup.sh` makes `.venv`, installs CXscale and adds it to `~/Applications` on a Mac or to the applications menu on Linux; `./CXscale.sh` opens it from a terminal. CXscale also looks for the LDraw library where Studio puts it on a Mac and where Linux packages put it (`/usr/share/ldraw`), and for Bambu Studio installed from Flathub. CI runs the tests on macOS too, and runs `setup.sh` on macOS and Linux.

- **Projects for your Bambu Lab printer, not only the P2S.** Choose the printer (**Bambu Lab printer** on the **Printer** page, or `cxscale printer --model "A1 mini"`) and every 3MF carries its own presets: its printer name and preset, its start, end and filament-change G-code, its speeds and limits, its `0.20mm Standard` process and its Generic PLA, as Bambu Studio saves a project on that printer. Choosing one fills in its bed. The one-nozzle printers are known: A1, A1 mini, A2L, H2S, H3C, P1P, P1S, P2S, P3C, X1, X1 Carbon and X1E. With none chosen, the A1 mini's and the H2S's beds pick them, and other beds get the P2S's presets as before. Two-nozzle printers came later (above). The presets come from Bambu Studio's own profiles (`scripts/bambu_printers.py`).
- **Axle holes drawn with a reduced rim get their clearance.** LDraw draws some axle holes with a reduced, semi-reduced, two-toothed or rounded rim (`axl2hole`, `axl3hol8`, `axl5ho10` ...): the same cross, which CXscale didn't read as a hole, so those holes were printed at the original size with no clearance. 158 parts draw their axle holes only that way, among them the 1L worm gear 27938, the 8 tooth timing wheel 32060 and round bricks with an axle hole; 187 more draw some holes that way. Each part is cut again once (`CUT` 16).
- **The curved-top brick 6192 (30337) has its tubes.** The remesh always lost the three tubes under it; the clearance step now puts back any plain tube LDraw draws that the solid has lost entirely, from the brick's bottom up to its ceiling, and eases it like the others (`fits.restore_tubes`).
- **Four more ball sockets are eased**: the foot 41668, the H-beam 39370 (a 20 mm ball), the locking hinge 30396 with a towball socket, and the connector 47326. Each part is cut again once (`CUT` 15).
- **A set from a model file is named by the model's title** (its first line, as LDraw, Studio and LDCad write it), unless you give a name; an untitled model takes the file's name, as before.
- The scale's chips say how wide a stud is as well as how far apart studs are, and the **Build** card says "Stud spacing" rather than "One stud", and names the Bambu Lab printer the plates are for.

- **The mini figure's hips and neck on the fit test.** Beside the arm pin's socket, the fit test now has one cut around the hip bar the legs turn on (3 LDU round) and one around the torso's neck post that the head sits on (a stud, 6 LDU round), each with its plug printed once at real size. Each can keep its own number (`--joint hips`, `--joint neck`, or **Or a number for each joint**): a set's hip joints (the legs on the bar, the hips in the torso) and its neck are then cut with it, and the arm pin's number still covers the shoulders and wrists. A number kept for the mini figure joint before is used for the hips and neck until they have their own. The fit test is two joints bigger: about 6 g at 1x and 215 g at 3.24x for every joint at five clearances.
- **Parts a decimal place closer to the original shape.** Each part's solid is refined onto LDraw's surface after Blender's remesh (new corners on its sharp edges, and faces split where a curve or a rim is still off), and LDraw's curves are rounded ten times closer to a true circle, as are the cutters that make the clearance. On an 80-part sample at 2x, half the parts are within 0.0025 mm of the true shape over 95% of their surface, against 0.018 mm before; 2 of 82 are more than 0.01 mm off (the 16 x 16 quarter-circle brick 33230 and a 288 mm part), against 61. It is always on. Builds take longer and their files are bigger: on that sample with 4 cores, a first build about 860 s instead of 440 and the 3x build folder 364 MB instead of 128; a new clearance or scale about 100 s instead of 80. Every solid is made again once (pipeline 8). The curved-top bricks 30337 and 10314 keep straight-sided curves, and come out without the tubes under them, as before (see docs/development.md).
- **Large studs and tubes, half tubes and one more ball socket are eased.** Large studs (`stud7`, `stud7a`, the closed `stud20`) and the tubes under large bricks (`stud8`, `stud8a`) lose half the clearance from their outside like the standard ones; the half tubes (`1-4stud4`, `2-4stud4`, `3-4stud4` and the other arcs) are cut along their arc only, so the wall they meet is untouched. The foot 32475 has its ball seat stated. Measured on finished parts at 1x, 4x and 10x: the studs and tube of the large brick 3437 and the quarter tubes of 67810 are within 0.05 mm of their target, and the socket of 32475 is no closer than the ball plus the clearance. 41668, 39370 and 30396 have no ball cavity in LDraw and are not eased.
- **Plates by building step.** A set from a model file with steps can have its plates in building order (**Plates by building step** in the Plates card, or `cxscale build SET --by-step`): the first plates hold the first steps' pieces, so you can start building while the rest prints, and each plate says which steps it is for. Plates stay one color each; the colors with only a few pieces in a batch of steps share a plate printed by object (set on that plate in the 3MF), one piece at a time and a color at a time, so it changes filament once per color instead of every layer. Those plates keep Bambu Studio's by-object rules: the toolhead's clearance between pieces, one tall piece at most and printed last, no more colors than the AMS. On the 13-step example model at 2x: 8 plates instead of 10, two by object.
- **Share the plates between printers.** **Share between printers** under Track printing (or `cxscale share SET --printers P2S H2D`, or `--count 3` for printers like the one in use) deals the plates not yet printed between them, so a big set finishes sooner: which plates each prints, its hours and grams, and the spools it needs. Each printer runs at its own speed, one with a smaller bed than the plates were packed for is left out, and each color stays on one printer where that keeps them even. On a 187-plate test set: about 508 hours on two printers instead of 1013 on one, with 5 and 8 spools.
- **What a set costs.** Give a printer's filament a spool price (**Filament cost** on the Printer page, or `cxscale printer --spool-price 21.99 --spool-g 1000`) and a build's results and the tracker say what the filament costs as well as its grams, in total and for each color (on the command line, `fit-test --plan` and `display` do too). Each printer keeps its own price.
- **Photo prints on the arms and the torso's sides.** Four more print areas on **Make a mini figure**: the outer side of each arm and the left and right sides of the torso, each with its own plain-English instructions for the four corners and a diagram. They are used the same way as the face and torso (`arm_left`, `arm_right`, `torso_left`, `torso_right` in a figure's .json), and only the faces turned to that side are painted.
- **Your own model on a mini figure.** For hair, a hat or an accessory LDraw doesn't have: **Add your own model (STL)** on the mini figure page, or `"models"` in the figure's .json, takes an STL, 3MF or OBJ for the head or a hand, in its own color. It is taken as millimeters at 1x (or LDraw units with `ldu`), grows with the figure, is checked (a closed solid under 200 mm, with a plain message if not) and printed on the plates with the other parts, as it is, with no room cut in it. See [docs/minifigures.md](docs/minifigures.md).
- **A reorganized window.** Tabs along the top for Sets, Printer, Parts library and Mini figures (and an Add a set page from the list of sets), with chips that show whether LDraw, Blender and the printer are ready. A set's page has a header with its pieces and colors, the scale and clearance beside a **Build** card that says what it will make, the test prints together under it, result tiles (parts, pieces, grams, hours, plates) and the plates as a grid of cards in each plate's color. Setup and the pre-build are on the Parts library page, printers and the emblem on the Printer page. It works on a phone and in dark mode.
- **Parts too big for the bed are cut into pieces.** A part bigger than the bed (wider, deeper or taller) is cut flat into as few even pieces as fit a plate, and each piece goes on the plates with the rest of the set. Where a cut goes through solid enough material, both sides get a round hole and a loose pin (printed standing up, in the part's color) lines the pieces up when you glue them; a cut too thin for a hole is only glued. The pieces and pins are also in `<color>/<part>_pieces.3mf`, the whole part keeps its own file, and the tracker counts each piece. Turn it off with `split_big` in the settings.
- **Easy first-time setup.** The window's **Setup** box shows the LDraw library and Blender with a check mark or a button. **Download the LDraw library** gets the official complete library into `~/.cxscale/ldraw` (unpacked safely, with a progress bar) and remembers it; Blender is looked for in the usual places on Windows, macOS and Linux and remembered, or the box says where to get it (blender.org, 4.0 or later) with **Check again**. When both are ready, **Make the solids now (recommended)** starts the solids pre-build. `cxscale setup` does the same from a terminal (`--solids` starts the solids too), and `cxscale doctor` points to it when something is missing.
- **Building instructions.** A set added from an `.ldr`, `.mpd` or Studio `.io` model keeps its steps (`0 STEP`, a sub-model's steps first), and every build writes `instructions/`: a picture of the model after each step, the new pieces in color and the earlier ones faded, and `index.html` listing each step's pieces with the plates they are printed on. **Open the building instructions** in the window shows it; `--no-instructions` skips it. Sets without steps (Rebrickable, CSV, sets saved before) build as before.
- **Printers.** Each printer (and filament) keeps its own bed, AMS slots, estimate rates and fit-tested clearances. Add and switch them under **Printer** in the window, or with `cxscale printer use NAME` (`--bed WxDxH`, `--ams N`). A new printer starts as a copy of the one in use. Your settings carry on as they are until you name a printer.
- **A fit test.** **Make a fit test** (`cxscale fit-test --scale S`) prints each joint (studs and a tube, a pin, an axle, a clip, a ball socket) once per clearance, Snug to Loose, with its number cut into it; the pin, axle, bar and ball are printed once at real size. Press the number that fits best (`--pick N`) and it is kept for the printer at that scale: a build uses the set's own choice for a scale first, then the printer's, then the set's clearance for every scale. The squares under the clearance show a ✓ where the printer's choice is used. It says what it costs before you make it; choose fewer joints (`--joints`) or three clearances at big scales.
- **A clearance for each joint.** Studs, pins and clips often fit best at different numbers. Under **Or a number for each joint** after a fit test (or `--pick N --joint pin`), keep a number for one joint: studs (with their tubes and posts), pin holes, axle holes, clip bores, ball sockets or a mini figure's joints. Each is then cut with its own clearance and everything else, gear teeth among them, with the number for every joint. Picking one number for every joint again forgets the joints' own. The finished parts' cache folder names the mix, the build's report says it, and **Printer** lists what each scale was tested at. A clearance given to a build, or a set's own choice at a scale, is still for everything.
- **A mini figure joint on the fit test.** A socket cut around a mini figure's arm pin the way a set's mini figure joints are cut, and the pin at its real size to try in it. A number kept for it is used as it is; without one, mini figure joints still get at least Normal.

- **Track printing.** **Track printing** in the window (and under every build's plates), or `cxscale progress SET --scale S`: check plates as they come off the printer and see the plates, pieces, filament and time left. A piece that came out wrong goes on a reprint list, and `reprint.3mf` holds just those pieces, one color to a plate (a printed part keeps its own file, so its print isn't lost). What is counted is pieces of each part and color, so rebuilding with other plates keeps your progress. Kept in `~/.cxscale/progress/`.

- **Add a set by its number.** **Fetch the set** under Add a set (or `cxscale fetch 42115-1`) gets the parts list from Rebrickable, with the parts of its mini figures and without the spares, LDraw's part and color numbers where they differ. It needs a free Rebrickable API key, given once (`--key`, or `REBRICKABLE_API_KEY`) and kept in `settings.json`.
- **Studio `.io` files import directly.** The model inside is read, Studio's lock included. A file a newer Studio locks another way says to export as `.ldr`, as before.
- **Imports say what they couldn't match.** After adding a set (any file, or by number) the window and the command line list parts left out (Studio-only or custom parts, unusable rows), Rebrickable parts your LDraw library doesn't have, colors matched by name and colors left as unknown, with the pieces each affects. With `--json` it is the `report` list.
- **Filament left in each color.** **Track printing** (and `cxscale progress`) lists what is still to load in the AMS: each color with its grams, pieces and plates left.
- **Plates for your printer's bed.** Plates are packed to the bed of the printer in use, not the P2S's 256 mm, and the 3MF says that bed (printable area and height), so a bigger bed holds more on each plate.

- **The post under 1xN bricks and plates is eased.** The solid post between the studs of a 1x2 brick, a 1x4 plate and the like (LDraw's `stud3`, about 780 parts) loses half the clearance from its outside, as a tube does, so a stud pushed in beside it has the whole gap. Measured on real parts at 1x, 4x and 10x: within 0.01 mm. Parts in the cache are cut again (no Blender).

- **Rack 2428 and 22 parts' ball sockets drawn from plain shapes are eased.** `fit_overrides.json` takes `racks` (teeth stated by their first root, step and count, then thinned like any rack) and `ball_seats` (a ball's center and radius, cut to the radius plus the clearance, and only where that skims the seat's walls). Listed so far: the rack 1x20 2428, and the sockets of 22 parts (the connector 32172, the bricks with a ball socket, the towball sockets and the connectors), each measured and checked on a real build. 18940, listed before as a rack without teeth primitives, has no teeth.

- **Sloped tubes are eased.** The tubes under slope bricks (LDraw's `stud4s` and `stud4s2`), whose bottom end is slanted, lose half the clearance from their outside along their whole slanted length, and the cut stops at the slope above them. Measured on real parts at 1x, 4x and 10x. Parts in the cache are cut again (no Blender).

- **The steering rack 2790a is eased.** Its teeth are rings around its length, so `racks` in `fit_overrides.json` takes `"round": true` with the root radius, and each flank loses half the clearance measured out from the rack's axis; the end caps keep their outer faces. Measured on real builds at 1x, 4x and 10x.

- **Tubes with fillets are eased.** The tubes under bricks that are joined to the wall by flat webs (LDraw's `stud4f*`, about 45 parts) lose half the clearance from their outside like any tube, except in a sector of about 30 degrees either side of each web, which is never cut or thickened, so the web stays whole. Measured on real parts at 1x, 4x and 10x away from the webs. Parts in the cache are cut again (no Blender).

- **Much faster builds.** Each part's solid (the slow Blender step) is now made once for every scale, so building a set at a new scale or clearance needs no Blender at all: on a 4-core PC a small set's rebuild at another scale went from 38 s to about 5 s. Parts are cut, and their files made, side by side on every core, and more Blenders run at once (two cores each). Solids you have already made at any scale are reused. A build with nothing changed since the last one keeps its files and says so (**Build again anyway**, or `cxscale build --force`); `--timings` says where the time went.
- **Big sets build faster and use far less memory.** Parts go to Blender in small groups as soon as they are ready, and each is cut the moment its solid is made, so a slow part no longer holds up the rest and no core sits idle. The biggest parts start first. Every part's file and every plate file is written at the same time as the others. The meshes wait on disk rather than in memory. The copies in `all_parts` and `minifigures` are links to the same file where the disk allows, so they take no extra space.
- **Pre-build the solids for every scale.** **Solids only** in the pre-build panel (or `cxscale prebuild --solids`) runs Blender once over the whole library. After that, any set builds in seconds at any scale and clearance.

### Changed

- **More parts are made exactly, and Blender gives the same part every time.** Where LDraw's pieces of a part meet along a line but are cut into different corners there (a stud's circle on the circle of the hole under it, one long edge against several short ones), the crack is now stitched without moving anything, and holes that touch at a corner are told apart, so 47 more of 404 parts tested skip the voxel remesh and are made from LDraw's own rounded surface (95 before), each within 0.11% of its Blender volume, among them 3245c, 14413, 2454, 30181 and 3754. Blender now runs on one thread, one per core: on several threads it made a slightly different solid on every build. On the 80-part sample on 4 cores, a first build takes 654 s instead of 809, a new clearance 72 s instead of 95, a new scale 91 s instead of 111, and the 3x build folder is 279 MB instead of 364. Every solid is made again once (pipeline 10).
- **Even more parts are made exactly.** Faces lying on each other in one plane (a face drawn twice, an inside wall where two of LDraw's pieces touch, a face running on under a stud, and above all the thin slivers the rounding adds between a rounded edge and a straight one) used to send a part to Blender. They are now sorted out, each piece of such a plane kept once or not at all so the surface closes, and a part is also tried without the slivers. Of 400 parts tested, 173 skip the voxel remesh against 142, among them 4588, 17485, 2397, 3491 and 50903; the 31 new ones are within 0.11% of their Blender volume, apart from the tread link 680, which Blender made broken. A part this can't close goes to Blender as before. On the 80-part sample on 4 cores, a first build takes 540 s instead of 654, a new clearance 63 s instead of 72, a new scale 80 s instead of 91. Every solid is made again once (pipeline 11).
- **Long bricks with a row of tubes skip Blender.** Where a brick's underside ends against its ceiling round several tubes at once (the 4 x 12 brick 4202), the opening is now closed with one flat face with a hole for each tube, where only a single tube's ring was closed before: 232 of 400 parts tested skip the voxel remesh, within 0.016% of their Blender volume. Every solid is made again once (pipeline 17). With pipelines 12 to 17 together, on the 80-part sample on 4 cores a first build takes 524 s (540 at pipeline 11), a new clearance 66 s and a new scale 83 s (63 and 80, the same within a run's spread), and the 3x build folder is 217 MB (279 at pipeline 10), as exact parts have far fewer faces. On the 400-part set at 2x: 2882 s from nothing, 501 s for a new clearance.
- **Curved slopes skip Blender.** The tubes under a curved slope (13548, 3045, 3684a) end against the curve, so no flat ring closes them; each now gets a strip of triangles from its outer rim to its inner one, and the part skips the voxel remesh: 230 of 400 parts tested, within 0.004% of their Blender volume and on LDraw's surface. Every solid is made again once (pipeline 16).
- **Fewer parts refused for a sliver, and big closed parts closer to the original shape.** Where a part's pieces are joined, a flat face can be left with long, hair-thin triangles that the cleanup can't keep. Such a face is now triangulated afresh from its own corners, so 11 more of 400 parts skip the voxel remesh (227 against 216), among them the round 2 x 2 brick 3941. A closed part with more faces than the cap, which Blender only decimates, is now refined back onto LDraw's surface as a remeshed part is: the 6 x 14 plate 3456 is 0.006 mm off at 2x against 0.027. Every solid is made again once (pipeline 15).
- **Flat holes that aren't convex are capped.** An L-shaped or notched flat hole was only capped when its rim happened to run one way around; the other way, it was left open and the part went to Blender. Now it is capped either way: of 400 parts tested, 216 skip the voxel remesh against 206, among them 2850a, 4590, 41862 and 48914, all within 0.014% of their Blender volume and on LDraw's surface. Every solid is made again once (pipeline 14).
- **Slopes skip Blender.** The tubes under a slope brick end open against a ceiling folded where the flat part meets the slant, so they weren't closed. Each tube now gets a ring that is flat on both sides of the fold, from the tube's own corners, and the part skips the voxel remesh. Of 400 parts tested, 206 skip it against 198: the slopes 3037, 3039, 303926, 3041, 3297, 3299, 4287a and 4445, all within 0.08% of their Blender volume and on LDraw's surface. Every solid is made again once (pipeline 13).
- **A patch LDraw leaves out is filled.** Some parts have a small hole that is not flat, where two walls stop short of the corner they should meet in (the inside corner of brick 2357) or a floor and a wall stop short of their fold. Such a hole is now filled with the smallest surface over it when that is one or two flat pieces, and the part skips Blender. Of 400 parts tested, 198 skip the voxel remesh against 173, among them 2357, 3755b, 30157, 49311 and 4211807; all 25 new ones are within 0.03% of their Blender volume and on LDraw's surface. A hole the fill can't make from two flat pieces goes to Blender as before. Every solid is made again once (pipeline 12).
- A long Blender group no longer stops the cut workers mid-build: they stopped after five idle minutes even while the build was waiting on Blender, and the rest of the build then ran one part at a time.
- `pytest -m "real and smoke"` runs one case of each main real-part check in a few minutes; pull requests that change how parts are built run it, and the weekly run keeps the full set.
- **Rebuilds about three times quicker.** A new clearance or scale of the 80-part sample on 4 cores takes 95 s instead of 287 s, and 111 s instead of 320 s, with the same parts: printed parts find their print through a grid instead of trying every pair of faces (the paint is the same face for face), the clearance cut keeps its solid from one boolean to the next, the 3MF files are written 3.6 times quicker (byte for byte the same), and the orientation no longer reads LDraw a second time.
- More bricks skip the voxel remesh: a tube under a brick, open against its ceiling, is closed with a flat ring, so 3003, 3006, 3110, 18603 and about one voxel part in twelve are now made exactly from LDraw's surface, with its round curves, in a fraction of the faces. Every solid is made again once (pipeline 9).
- 3MF files are compressed at the fastest level: written three times quicker, about a quarter bigger.
- Builds work with Blender 4.0 (Ubuntu's), as well as 4.2 and later.
- CI also runs on Windows, and `pytest -m real` runs weekly on GitHub with the LDraw library and Blender (`.github/workflows/real.yml`).
- `Cube.3mf` moved to `docs/reference/` and `30434.ldr` to `examples/`.

### Fixed

- A part whose solid came out open now says what that means: it got no clearance, so its holes, studs and joints are the original size and may not fit. The parts table tags it **no clearance**. (It used to say only "not watertight".)
- On a Mac, two overlapping rims of a part were read as apart, so a crack got capped shut and the tubes under bricks didn't get their rings (those bricks went to Blender instead): macOS's matrix math rounds a rim's closing corner differently from its first. Only the corners are mapped now.
- A part Blender leaves with a big flat open sheet lying on its surface is now mended: the sheet is dropped as debris, as smaller ones were. A sheet that reaches past the rest of the solid is part of the part come out paper thin, and the part is still reported open rather than closed short. A solid already in the cache that came out open is mended when it is next cut, under the same rule.
- The tests no longer warn that Starlette's test client wants `httpx2` (it is a dev dependency now).

## 0.8.0 · 2026-11-20

### New

- **Mini figures, from your own photos.** **Make a mini figure** in the window (or `cxscale minifigure figure.json`) builds a whole mini figure at any scale. The body comes from LDraw and is built from its 48-sided curves, so a scaled-up head is round. Every joint (neck, shoulders, wrists, hips) gets your clearance, cut by taking the grown plug out of its socket in the assembled figure. Prints come from photos: click the four corners of each printed side, see it flattened in your filaments, and it is painted onto the part as Bambu paint. LDraw's own printed parts (`973p01`) and molded heads such as C-3PO's (`30480ps0`) work too, and hair, hats and accessories go in as LDraw part numbers. `cxscale photo-colors` lists the filaments a print wants. See `docs/minifigures.md`. New dependency: Pillow.
- **High-resolution parts (`PartBuilder(hires=True)`).** These use LDraw's 48-sided primitives and up to 4x the triangles, in a cache of their own. Sets are unchanged.
- **A 3.24x scale.** It sits between 3x and 3.5x in the scale list, the slider, the CLI (`--scale 3.24`), set files (`"3.24x"` in `tolerance_by_scale`) and the pre-build. Other scales still go in steps of 0.5.
- **A scale display.** `cxscale display` (or **Make a scale display** in the window, with a color picker beside it) builds the 2x4 brick at every whole scale, 1x to 10x, and at 3.24x, studs up, with its scale cut 0.6 mm into its front side (`--no-labels` leaves it plain), one 3MF each, plus `scale_display.3mf` with every brick that fits the bed laid out on plates. Bricks too long for the bed (8x and up on a 256 mm bed) keep their own files and are left off the plates file, with a warning. `--color` and `--clearance` choose the color (default red) and clearance (default normal).
- **Your emblem on every stud.** `cxscale emblem set logo.svg` (or the file picker under Setup in the window) engraves an SVG into the top of every stud of every part, at every scale, 0.6 mm deep (below about 2x its lines are thinner than a 0.4 mm nozzle and come out faint). The SVG's `viewBox` is the stud top, so the drawing lands where you drew it; nothing comes nearer the stud's side than 15% of its radius, so the fit is unchanged. Open studs and covered studs stay plain. The test-fit coupon's studs get it too. `--from` (a scale to start at) and `--depth` change where it goes and how deep; `cxscale emblem off` goes back to plain studs. Each emblem has its own cache folder, so changing it rebuilds the parts but not Blender's solids. New dependencies: shapely, svg.path, lxml, mapbox-earcut.
- **Plates hold the whole set.** `plates/` now has every piece in its real quantity: forty 2x4 bricks are forty bricks on the plates, not one named "x40". Every plate is one color, so nothing changes filament and no plate needs a prime tower (a printed part, whose print needs other filaments, gets plates of its own that keep the tower's corner). Parts are packed tighter (MaxRects: biggest first, a quarter turn where it fits better), and copies of one part are instances of one object, so the files stay small. `plates/plates.txt` says what is on each plate and ends with the count ("128 of 128 pieces on 9 plates; 2 too big for the bed (own files)"); the build fails rather than lose or double a piece. The window lists the plates after a build. Checked by slicing in Bambu Studio: every plate slices and its filament weight matches its copies.
- **Space between parts, your choice.** **Tight 3 mm**, **Normal 6 mm**, **Roomy 12 mm** or your own (2 to 30 mm) beside the build button, or `cxscale build SET --gap MM`. It is kept as `plate_gap_mm` in your settings. Smaller fits more on a plate; brims and supports need more room. A mini figure's plates keep at least 15 mm.
- **Parts stand the best way up.** Each part is put on the plate on whichever of its six flat sides leaves the least to support and the steadiest base, and bricks and plates print studs up; the report says how each one stands. A set's mini figure parts stand as **Make a mini figure** stands them. Only the files change: the cache is the same.
- **Long parts go across the bed.** A part too long to lie straight on the bed, like the 2x10 brick with holes 3832 (259 mm at 3.24x), now goes on the diagonal, at whichever angle leaves the most room (45° first), one plate of its own color per copy with the corners filled by smaller parts of the same color. Outlines, not boxes, are checked against the gap and the margin. Set 8017 at 3.24x went from 8 pieces too big for the bed to 4. `plates.txt` and the window say "across at 45°".
- **Supports and brims only where they are needed.** Each part on a plate gets its own slicer settings: supports (normal, not tree, which reached into neighbors) only for a part with more than 8% of its footprint facing down at less than 30° from flat, not counting the flat ceilings inside bricks, and a 5 mm brim only for a part that is tall and narrow or stands on very little. Plain bricks, plates and slopes get neither. The report tags each part, and the packing keeps a brim's room clear. All 33 plates of set 8017 slice in Bambu Studio.
- **Open the plates from the window.** After a build, **Open plates folder** opens the folder, and each plate file (and the all-colors file) has **Open in Bambu Studio**. Bambu Studio is found where it installs itself, or set `bambu_studio_path` in `settings.json`.
- **A print with more colors than the AMS holds is merged down to fit.** A printed part whose print needs more filaments than your AMS slots (`ams_slots`, 4) has its closest colors merged until it fits, and the report says which colors were merged. A color's weight is how far it stands from its nearest color times the square root of its area, so a small detail that stands out (Vader's red chest buttons) is kept ahead of a bigger shade next to a near twin (metallic silver beside pearl gray), and a merged color takes the color nearest it. **Fit prints to the AMS** in the window (or `--no-merge`, or `merge_prints` in `settings.json`) turns it off: every color stays, and Bambu Studio asks for a spool swap.
- **A set's mini figures in a folder of their own.** Every set build now has a `minifigures/` folder with a copy of each mini figure part (body, hair, helmets, capes, lightsabers) and `minifigures.3mf`, every mini figure piece packed on plates, so a figure is easy to find and print on its own. The window has **Open mini figures folder** (and **Open minifigures.3mf in Bambu Studio**) after a build. Set 8017's folder holds the whole Darth Vader.
- **A set's mini figure goes together.** In a set, a mini figure's parts are built one by one, so a shoulder pin and its socket, or the hip bar and a leg, were the same size and did not fit, at zero clearance least of all. A set build now finds the torso, hips, legs, arms, hands and head by their LDraw names, places them where they sit in a figure and cuts room for every joint (arms into the torso, hips onto it, legs on the hip bar, hands into the wrists, the head on the neck), as **Make a mini figure** does. The joints get the set's clearance, but never less than Normal (0.2 mm), so they turn and come apart even in a zero or press set; the report says so. The build report lists, for each cut part, the parts it was cut for. The cut parts are kept in the cache beside the plain ones.

### Fixed

- **A build no longer fails because a program has the last build's folder open.** On Windows a folder that an Explorer window or Bambu Studio has open can't be removed, and that stopped the whole build part way, after the old files were half deleted. Such a folder is now only emptied and the build goes on in it; a file another program still holds open stops the build with a message naming it and saying to close it there. Sets, mini figures and the scale display all clear their folder this way.
- **Painting a print onto a big part is much faster.** Faces are matched to the print through a grid instead of one by one, and split level by level. The result is the same face for face; a big printed tile at 4x went from 183 s to 12 s, and the Vader torso from 27 s to 6 s.
- **No arm-shaped groove in the torso.** The joint cut grew the whole arm by the clearance and took it out of the torso, so the flat side of the torso, where the arm only rests, got a shallow groove in the arm's outline that looked nothing like the original. Now only what goes into a socket gets room (the shoulder pin, the hip posts, the neck); faces that only touch are left alone. The pins keep their clearance (0.14 mm or more at 3.24x with Normal). Cut mini figure parts in the cache are redone the next time a set is built.
- **Round edges are crisp, and more curves are round.** A part whose LDraw surface is already closed (about a fifth of all parts; 28% to 40% of the pieces in the two sets tried) no longer goes through Blender's voxel remesh, which left sharp rims about 0.2 mm ragged: its own surface is the solid, so a round brick's rim is a clean edge, and the clearance cut is 2 to 10 times faster on it. Mini figure heads, hoses and wheel rims are now round around their tube as well as along it, and curves drawn by hand in a part file (not from LDraw's circle pieces) are rounded too when that leaves the part closed. Printed faces on a round surface (a mini figure head's face, a printed round tile) are wrapped onto the true curve too, so a printed head at 3.24x is as round as a plain one; before, its sides were flat where the print was. The cache moves to `cache/v7`; `cache/v5` and `cache/v6` can be deleted.
- **Five parts that always came out open are closed.** 18895p02, 459b, 47224c01-f1 and 58846 (the 10 x 10 round corner brick) came out of Blender with loose scraps and a slit or two, so the clearance cut skipped them and the slicer had to repair them. The scraps are now removed and the slits patched (the surface moves by less than a thousandth of a percent), and 58846 has a coarser voxel of its own. The hose end 759, which LDraw leaves open on purpose, gets a flat cap.
- **Round parts are round.** LDraw draws every circle as 16 straight sides, so scaled up a round 1x1 brick, a stud, a dish or a mini figure head printed as a prism with flats several millimeters wide, and the remesh left their rims lumpy. Circles are now cut to the true curve (within 0.02 LDU, finer for bigger circles) wherever the part places them, and after Blender's remesh every corner is snapped back onto that surface (setting `remesh_snap_voxels`, 1.5; 0 turns it off). Fits are unchanged: the full real-LDraw test suite passes. About one big part in fifty that the snap or the rounding would leave cracked is made the old way instead, so nothing comes out worse. The cache moves to `cache/v5`, so every part is rebuilt the first time it is used (the pre-build redoes the library); `cache/v4` can be deleted once you are happy.
- **A mini figure head is easy to find again.** Studio's own parts (such as `3626cps2`, Darth Vader's head) start with a `0 FILE` line, which was taken as the part's name, so the head came out as `3626cps2_file_3626cps2_dat_...`. The name is now read from the line after it.
- **No more slits in a few finished parts.** Blender can leave a sliver triangle whose corners are in a line; the clean-up after it dropped those, which opened a slit in a solid that was closed (the left arm 3819 at 2x and 4x). They now stay when dropping them would open a closed part. Blender also checks every part it makes and, if its decimate pinched two surfaces into one edge (the round 2x2 brick 3941 at 2x), does it again with 25%, then 50% more faces; if none comes out closed, the try with the fewest cracks is kept (58846, the 10x10 round corner brick, had a few at 3.24x until its own voxel, above). Finished parts are cut again once; a solid already in the cache with a pinch is only redone if you delete it.
- **Mini figure hips and legs come out as three parts, not one lump.** A set that lists an LDraw shortcut (an assembly drawn in one file, such as `73200b-f1` or `970c00`, Mini figure Hips and Legs) now builds its separate parts: the hips and each leg, in the set's color unless LDraw gives a piece its own. The same goes for wheels with tires, doors in frames and the other assemblies LDraw draws this way. A shortcut with a sticker stays whole (the sticker is painted on its part), and so does one drawn from many short segments, like a cable or a chain.
- **3MF files come out closed in every slicer.** A part could be closed in CXscale but open, with edges shared by four faces, in a program that joins corners by position (61% of the cached parts tried). Three causes, all fixed in the writer: corners less than a micron apart were written as the same point (they now get every decimal place they need; the rest keep 6), edges of no length left flat triangles behind (their ends are joined and the triangles dropped, but never where that would make a pinch), and two pieces of surface touching at a point shared a spot (one corner moves at most a tenth of a micron into its own surface). Rebuild a set to get the new files; the cache is unchanged.
- **Sets build several times faster.** A 39-part set (30434) at 3.24x, from nothing in the cache, took 268 s and now takes 79 s (both measured back to back on the same laptop). Blender spent 95% of its time decimating each part: the remesh now uses Blender's adaptivity (setting `remesh_adaptivity`, 0.05; gears, racks and worms get none, so their flanks stay exact), which leaves big faces where a part is flat, so the decimate starts from a fraction of the faces. Triangles of no area are dissolved in Blender, and a part that comes out with a crack is done again the full way, so every part stays watertight. New parts are shared between up to four Blenders at once, and the checks that find solid stud tops, holes and sockets use Intel Embree through the new `embreex` dependency (a part with nine studs went from 18 s to 1.2 s to cut, with the same result). Keeping 60,000 triangles a part instead of 20,000 was tried and made every step after Blender slower (129 s). Run `setup.bat` again to install `embreex`.
- **The window no longer slows the whole app down.** The pre-build panel asks how much of the library is left every 3 seconds, and each answer checked about 24,000 files one by one, reading the emblem SVG again for each (about 35 s on Windows). The asks piled up and kept three CPU cores busy, so set builds crawled. It now lists each cache folder once (5 ms), keeps the library's part list in the cache between starts (it took about 2 minutes to work out), and the window waits for one answer before asking again.

## 0.7.0 · 2026-11-14

### New

- **`cxscale stop`.** One command stops the CXscale app, its pre-build, a pre-build running in another terminal (it finishes the part it is on first) and any Blender still working. It says what it stopped, or "nothing running". A pre-build stopped this way is saved as switched off, like the switch in the window, so the app does not start it again by itself.
- **A `plates` folder in every build.** `plates/yellow.3mf` holds every yellow part of the set, one of each with its quantity in its name (for example `32316 Beam 5 x12`), as separate objects laid out on as many plates as they need. Open it in Bambu Studio and the parts are already on plates. When the set has two or more colors, `plates/all_colors.3mf` does the same for the whole set. A file that uses more than one color keeps the back right corner of every plate clear for the prime tower. `cxscale build SET --no-plates` skips the folder.
- **One filament list per set.** The color with the most pieces is filament 1, then the next, and ties go by name. Every file of a build uses that list, so a color is the same filament in all of them.
- **A warning when `all_colors.3mf` needs more filaments than your AMS holds.** The number is the new `ams_slots` setting (default 4) in `~/.cxscale/settings.json`; the warning says to print the color plates one at a time instead.
- **Racks, worm gears and the 12 tooth bevel gear are eased.** Each flank loses half the clearance, like any gear tooth, so a gear on a rack or a worm has the whole clearance as backlash. A rack's teeth are found by LDraw's rack tooth (`toothr`), row by row, so a rack with teeth on two sides has both rows done; a tooth on its own around the end of a rack is left. A worm's thread is one tooth wound around the axle, so its flanks move along the axle; which way it winds and where it sits are read from the part. LDraw draws the worms (4716, 27938, 15457) and the 12 tooth bevel gear (6589) polygon by polygon with nothing to find them by, so they are listed in `data/fit_overrides.json` (`worms`, `gears`); add your own to `~/.cxscale/fit_overrides.json`. Measured on real parts at 2x, the rack, the bevel gear and the worms are thinned by 0.1 mm of a 0.1 mm target. Racks drawn without the rack tooth (the steering rack 2790a, the old 2428, 18940) are not eased.
- **Round 2x2 parts and the other plain studs are eased.** The studs of round 2x2 bricks and plates (a stud of their own in LDraw), studs with a logo, open studs for round and octagonal parts, and tubes that are split or have no base edges now get the clearance like any other stud or tube: 25 kinds of stud and 6 of tube, each checked against its own LDraw file for the same size (radius 6 or 8, 4 long). A round 2x2 brick or plate gets its four studs and its center tube eased. Still left alone: tubes joined to a wall by a fillet (cutting around them would sever the fillet), half and sloped tubes, the solid post under 1xN bricks, and large-stud sizes. A part's fits are now read from LDraw each time it is cut, so parts already in the cache pick this up without Blender running again.
- **A warning when one set has two clearances at the same scale.** A stud and its tube, and two meshing gear teeth, each give half of their own build's clearance, so parts from a Normal build and a Loose build meet with the average, 0.25 mm. The build report now says which other clearances the set is built at and what gap mixing them gives. The half and half split itself is unchanged: `docs/sets.md` ("Mixing two clearances") explains why it was kept.
- **Printed patterns come out in color.** LDraw's printed parts (a printed tile such as `3069bp01`, a printed beam such as `32523p01`) are built with their print painted on the 3MF, each color on its own filament, ready for the AMS. The edge of a color is as fine as 0.2 mm at any scale, however coarse the mesh, because a face that crosses the edge is painted in pieces instead of being cut. A stickered part such as `3069bd01` is the plain part with the sticker's print on it. The print's colors join the set's filament list after the part colors, and a build warns when one part needs more filaments than the AMS holds. Not painted: the 33 parts LDraw decorates with a picture file instead of polygons. A sticker's background takes the part's color, because that is how LDraw draws it. Parts come out the way LDraw turns them, so a print can face sideways or down: turn the part in your slicer.

### Changed

- **`docs/sets.md` lists all eight clearance presets** (firm -0.1 to loose 0.3 mm) where it named only tight, normal and loose.
- **More of the app is tested**: `cxscale doctor` and `cxscale part`, the window opener, finding LDraw and Blender, `cxscale stop`, and press fits (Firm and Press) measured on real parts.
- **The pre-build now includes printed parts, stickered parts, aliases and sub-parts**: about 10,600 parts for the current LDraw library instead of 5,900, so a whole-library pre-build takes roughly twice as long. Old numbers that only point at a part's new number, and stickers on their own, are still left out.
- **Finished parts are cut again once**, the first time each is asked for, to pick up the prints and the fit changes above. The solids are kept, so Blender does not run again. `networkx` is a new dependency (`pip install -e .` picks it up).
- **A single part now sits centered on the plate**, with its underside on the bed, instead of wherever the model put it.

### Fixed

- **Every 3MF mesh is closed.** A finished part was kept only as an STL, which stores rounded numbers; the rounding flattened the hair-thin slivers a cut leaves, so about one part in fifteen reached its 3MF with a few edges shared by four faces (a slicer usually mends that by itself, and may flag the part). A finished part is now also kept exactly, beside its STL, and that is what the 3MF is written from: all 60 parts in the cache come out closed. A mesh that does need mending (an STL from an older cache) also loses the folded-over triangles that the mending could leave. The cache grows by about a fifth.
- **The newest Blender is found by its number.** With Blender 4.2 and 4.10 both installed, 4.2 was picked, because the names were sorted as text.
- **Quitting no longer leaves Blender behind.** If CXscale is stopped or closed while a part is being repaired, the Blender doing it is ended too, instead of running on in the background. Ctrl+C in `cxscale prebuild` ends it at once; the part it was on is built again next time.
- **A pre-build started from the command line is remembered.** `cxscale prebuild` now saves its choice the way the window's switch does, so the app carries on with it after a crash or a restart. Finishing, Ctrl+C and `cxscale stop` leave it switched off.
- **The excavator set (42233-6) is tidied.** The two bucket halves are off its missing list (they are not wanted). The black ball-joint pin is now LDraw 6628, Pin Towball with Friction, matched on its description. The yellow open frame is identified as design 7944, which LDraw does not have. The plain yellow wedge and the small lever are still unidentified and still listed as missing.
- **Gear flanks are thinned by the exact amount along the whole tooth.** The thinning used to scale with how wide the tooth measured at each point, so it fell short where that measurement was off: 0.08 mm instead of 0.1 near the tip of a 40 tooth gear, and about half at the ends of a bevel tooth. Now everything around a flank moves by the whole amount. Measured at 10x on the 40 tooth gear (the largest), the flank is thinned by 0.094 to 0.117 mm against a target of 0.1 along the whole tooth; bevel and crown gears are closer than before too. The tooth is split as finely as its height needs, limited by the size of the part rather than by a fixed number of faces. Finished parts are cut again once.
- **Checked: the clearance survives the remesh at every scale.** At 10x the remesh voxel is 0.6 mm, several times the clearance, so each fit was measured on finished real parts at 1x, 4x and 10x: a pin hole, the studs and tube of a 2x2 brick, the flanks of an 8 and a 40 tooth gear, a ball socket and a clip bore. All are within 0.02 mm of their target (the tests allow 0.05). The voxel is not the limit because the remesh reproduces flat faces exactly (gear flanks, the facets of a socket), and holes, studs and tubes are rebuilt to size afterward. Nothing had to be added, so builds take no longer. These checks now run with `pytest -m real`. A big part, which is remeshed with a coarser voxel, now has its holes and studs rebuilt over that voxel rather than the usual one.
- **Colors in Bambu Studio.** Files now open as a Bambu Studio project with each part on the filament of its color, and the filament shows the part's color. Before, only the color in the 3MF standard was written, which Bambu Studio ignores, so every part came out as the first filament. Other slicers read the same color as before. The project settings are for a Bambu Lab P2S with a 0.4 mm nozzle and Generic PLA; switch the printer in Bambu Studio as usual.

## 0.6.2 · 2026-11-03

### New

- A build also writes an **`all_parts`** folder with every part's 3MF in it, beside the color folders (the same files, so you can load the whole set into your slicer at once). The manifest still points at the color folders.

## 0.6.1 · 2026-11-02

### Changed

- **Many more colors.** CXscale knows about 95 LDraw colors now (transparent, pearl, metallic, sand, pastel and the rest of the usual ones), up from 19, so a part is far less likely to land in "unknown" and be merged with other colors. Re-import a model to pick them up. The window reads the color list from the app instead of keeping its own copy.

## 0.6.0 · 2026-11-01

### New

- Clearances **below zero**, for a press fit: **Press** (-0.05 mm) and **Firm** (-0.1 mm). Pin and axle holes come out smaller on each wall, studs and tubes fatter (half each, so a stud in a tube is tighter by the full amount), gear teeth fatter on each flank, ball sockets and clip bores smaller. Material is only added where the wall is, so the air inside a hollow brick is not filled, and open slits and snap-in openings stay open. They show as P and F on the scale strip and work with `--clearance press|firm`, the pre-build and the cache like the others.

### Fixed

- **Studs, tubes and pin holes now come out at the original size plus or minus the clearance, however coarse the remesh.** The remesh leaves studs and tubes up to about half a voxel too thin (0.05 to 0.07 mm at 2x) and holes too wide, so a part's real clearance was that much looser than the name said: a 2x brick's studs measured 4.746 mm against the original 4.8 at Zero. After the clearance is cut, whatever is still on the wrong side of the target is built up to it (measured at 2x: studs 4.795, tubes 6.395 at Zero; 4.694 and 6.295 at Normal, within 0.006 mm of the target). This also makes Zero a true zero and Snug a true 0.05. Parts built before this change are rebuilt (their solids are kept, so only the quick cutting step repeats). Ball sockets, clip bores and gear teeth are still sized from the remeshed part as before.

## 0.5.0 · 2026-11-01

### New

- **Easy**, a clearance of 0.15 mm, so the choices are now Zero 0, Snug 0.05, Tight 0.1, Easy 0.15, Normal 0.2 and Loose 0.3 mm (the 0 to 0.2 range in steps of 0.05, with Normal and Loose kept as they were). Built parts are now cached by their gap in mm, so the cache can never mix up two clearances.

## 0.4.9 · 2026-11-01

### Changed

- The pre-build works on **one part at a time** (it was ten). Switching it off now stops after the current part, and a set build waits for one part instead of ten. Each part costs one extra Blender start, so the whole-library estimate went up a little (about 27 h for one scale and clearance).

## 0.4.8 · 2026-11-01

### New

- Two tighter clearances: **Zero** (0 mm: the exact scaled original sizes, so parts may need sanding) and **Snug** (0.05 mm per wall), beside Tight, Normal and Loose. They show in the window (Z and S on the scale strip) and work in the CLI (`--clearance zero|snug`) and the pre-build. Zero skips the easing step, so it is also the quickest.

## 0.4.7 · 2026-11-01

### New

- **Pre-build the parts library**: a switch in the window (and `cxscale prebuild`) that builds every LDraw part, in part-number order, at one scale and one clearance that you pick, in the background. Parts already built are skipped, so you can switch it off and on again and it carries on. It shows what is left and roughly the disk space and time it needs, then progress with a time estimate, and it stops by itself when less than 20 GB of disk is free (`prebuild_min_free_gb` in settings.json). It switches itself off when it finishes, and carries on if the app is restarted while it is on. Set builds still run while it works (they wait for the current batch of ten parts).
- Printed-pattern and sticker variants, aliases and sub-parts are not built: a set asking for one is built from the plain part.

## 0.4.6 · 2026-11-01

### Fixed

- The 3MF files no longer need repairing in Bambu Studio. They were written as loose triangles with nothing shared between them, so a slicer saw every edge as open. Corners are now shared, collapsed triangles are dropped, and a part that is inside out is flipped. Rebuild a set to get the fixed files.

## 0.4.5 · 2026-11-01

### New

- A new icon for the desktop shortcut. `scripts/make_icon.py` redraws it.

## 0.4.4 · 2026-11-01

### Changed

- A build now puts its 3MF files in **one folder per color** (`yellow/`, `dark_bluish_gray/`, ...). The manifest lists each file with its folder. Rebuilding clears the whole build folder, so no old color folder is left behind.

## 0.4.3 · 2026-11-01

### New

- An **Open folder** button under a finished build (and under a test-fit print) opens its folder in Explorer.

## 0.4.2 · 2026-11-01

### Changed

- A new look for the window: warm paper colors with a brick-red accent, a set list on the left, the scale as a slider with what it means (a stud's size and a brick's height in mm), Tight, Normal and Loose as one clear choice, and a strip showing the clearance for every scale (marked T, N and L as well as colored). It follows your Windows light or dark setting and works on a narrow window.
- The results are a calmer table: what each part is, how many, its size, what was eased, and whether it was built, reused, too big for your bed, missing or failed, with the reason under any problem.
- The progress bar now covers writing the files too, and says what it is working on. CXscale remembers the last set and scale you used.
- Empty and setup states explain what to do (add a first set; where to point CXscale at LDraw or Blender if it can't find them).

## 0.4.1 · 2026-11-01

### Fixed

- Parts whose number differs from LDraw's (a version letter such as `43722b`, or a printed variant such as `3626bpb0001`) were reported "missing". CXscale now tries LDraw's number without the suffix, builds that part and warns you which one it used. A part that still can't be found says which numbers were tried.
- Large parts (doors, baseplates) took minutes and could use tens of gigabytes of memory. They are now remeshed no finer than 700 voxels along their longest side: a door builds in about 25 seconds instead of over three minutes.
- A part that could not be built shows its reason under it in the window, with a note above the table, instead of only a line at the bottom. Repeated warnings for the same part in different colors are shown once.

## 0.4.0 · 2026-11-01

### New

- Ball sockets and clips now get the clearance: a Joint-8 socket widens by the whole clearance, and so does the bar bore of every clip (C-clips and U-clips, horizontal and vertical). The ball and the bar stay at their real size. The set report and the window show how many sockets and clips each part had eased.
- The test-fit coupon now has a bar with a C-clip and a ball with a ball socket.

### Changed

- Parts built before this version are rebuilt once (they have no sockets or clips recorded).
- `setup.bat` adds a CXscale shortcut to your desktop, and works when the `py` launcher doesn't know your Python.

### Fixed

- Opening CXscale from the shortcut (no terminal window) failed to start the server; it now logs to `~/.cxscale/cxscale.log`.

## 0.3.0 · 2026-11-01

### New

- Gear teeth now get the clearance: each flank moves in by half of it, so two meshing gears leave the whole clearance as backlash. Straight and bevel gears (8, 12, 16, 20, 24 and 40 tooth, and the double bevel ones) are handled, and the set report and the window show how many teeth were eased.

### Changed

- Parts built before this version are rebuilt once (they have no gear teeth recorded).

## 0.2.0 · 2026-11-01

### New

- Studs and tubes now get the clearance: each loses half of it from its outside, so a stud in a tube leaves the whole gap. The set report and the window show how many studs and tubes each part had eased.
- The test-fit coupon now has a 2x2 plate of studs and a 2x2 brick top with a tube.

### Changed

- Parts built before this version are rebuilt once (they have no studs or tubes recorded).

### Fixed

- Large scales cut slightly tight holes: the cutter circles had too few sides (0.05 mm short at 10x). They now stay within 0.01 mm of round at every scale.

## 0.1.0 · 2026-11-01

### New

- A library of every LDraw part, built on demand at any scale from 1x to 10x in steps of 0.5 and kept in a cache.
- Three clearance presets, Tight 0.1, Normal 0.2 and Loose 0.3 mm per wall, chosen per set and per scale.
- Sets: the excavator (42233-6) comes with the app, and you can add your own from a `.csv` parts list or an `.ldr`/`.mpd` model.
- Building a set writes one colored 3MF per part (quantity in the name), a manifest, a rough filament and time estimate, and warnings for parts that don't fit your bed or that LDraw doesn't have.
- A test-fit coupon with a pin and an axle at the chosen scale and clearance.
- A window (`cxscale`) and a command line (`cxscale build`, `sets`, `clearance`, `import`, `part`, `coupon`, `doctor`).
