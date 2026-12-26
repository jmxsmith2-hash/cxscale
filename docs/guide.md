# The CXscale guide

Everything the window and the command line can do, in one place. New here? Start with the
[README's quick start](../README.md#-quick-start), then come back.

- [The window](#the-window)
- [Building a set](#building-a-set)
- [What a build gives you](#what-a-build-gives-you)
- [Getting the fit right](#getting-the-fit-right)
- [Tracking a print](#tracking-a-print)
- [Pre-building the library](#pre-building-the-library)
- [A scale display](#a-scale-display)
- [Your emblem on the studs](#your-emblem-on-the-studs)
- [The command line](#the-command-line)
- [Which joints get clearance](#which-joints-get-clearance)

More in depth: [sets.md](sets.md) (plates, colors, clearance, importing), [minifigures.md](minifigures.md),
[development.md](development.md) (the code and the part pipeline).

## The window

`cxscale` on its own (or the desktop shortcut) opens it in your browser. It keeps running in the background
after you close the window: `cxscale stop` quits it, along with any pre-build and any Blender still working.

| Page | What's on it |
| --- | --- |
| **Sets** | Your sets down the left (with a search box once you have a few, and **+ Add a set**). The chosen set has a header with its pieces and colors, **3D model**, **Edit set** and **Parts list**, then the scale and clearance on the left and the **Build** card on the right (what it will make, about how much filament and time it will take, the build button, then **Your builds** and **Test prints**: the fit test, the test-fit print and the scale display). After a build: tiles with the parts, pieces, grams, hours and plates, the warnings, **Track printing**, and the plates as a grid of cards, one per plate, in the plate's color. Under it all, the **Parts list**. |
| **Printer** | The printers, their bed and AMS, the clearances their fit tests chose, and the stud emblem. |
| **Parts library** | The LDraw library and Blender (setup), and the pre-build. |
| **Mini figures** | The mini figure maker: see [minifigures.md](minifigures.md). |
| **Learn** | The tour, how CXscale works in five stages, a checklist to a first good print, a short lesson on each idea in CXscale (each with **Show me**, which starts the tour at it), the words CXscale uses, common questions, **Something wrong?** and what's new, with a **Go to** bar for each. |

**New to CXscale?** The **tour** walks you around the real window in 21 short steps, lighting up each thing it
talks about: the sections, a set's page, scale and clearance, fit tests, plates, building order, building, your
builds, tracking a print, your printer and the parts library. Each step has **More detail** for the numbers. It
is offered once, at the foot of the window, and can be taken again any time from **Learn**, **Get started** or
**Ctrl+K** ("tour"). → and ← go through it and Esc leaves it; leaving keeps your place, and Learn picks it up
there. The tour uses the **example set**, a 1974 Porsche 911 Turbo with its 70 building steps that ships with
CXscale: **Add the example set** (on Add a set, Get started, or in the tour) or `cxscale example` adds it, with no
set number, key or file needed.

Under a set's picture, **Go to** names its cards (Size and fit, Plates, Building order, Build, Your builds, Test
prints, the parts list); a click goes to one, and the bar stays at the top of the window as you scroll.

The harder words on a set's page have a small **?** beside them: it says what the control does, with **More
detail**, **Show me** (the tour at that step) and a link to Learn.

After CXscale is updated, a note at the foot of the window says **What's new in CXscale** once; **See what's new**
lists what came with the update. The same list is at the foot of **Learn** and in **Ctrl+K** ("what's new"). It is
read from `CHANGELOG.md`, which comes with a copy of CXscale from GitHub (the setup scripts install that way).

With four sets or more, **Order** above the list of sets sorts it by number, by name, by the sets opened lately or
with the ones printing first; the choice is kept.

**Something wrong?** On **Learn** (or **Ctrl+K**, "report a problem"), **Copy the details** copies what CXscale found
on this computer (the same as `cxscale doctor --json`: its version, Python and system, where LDraw and Blender are,
the bed, with your home folder written `~`), and **Report it** opens the report form on GitHub.

The window follows your system's light or dark theme; the **Theme** button at the foot of the sidebar sets it to
light or dark instead (and back).

The **System** panel at the foot of the sidebar shows whether LDraw, Blender and the printer are found. Until LDraw
and Blender both are, CXscale opens on **Get started** (with a button for each, and **Download both** when neither is
there yet), a set's page says what's missing, and the **Parts library** page has a check mark or a button for each:

- **Download the LDraw library** fetches the official complete library (a large download) into
  `~/.cxscale/ldraw`, with a progress bar, and remembers it. Bricklink Studio's `ldraw` folder works too.
- **Blender** is looked for in the usual places (Program Files on Windows, `/Applications` on a Mac, the PATH,
  snap and flatpak on Linux). If it isn't there, the page says to get Blender 4.0 or later from blender.org and has
  a **Check again** button. On Windows and Linux (64-bit) it also has **Download Blender for me**: Blender's
  long-term release (4.2) from blender.org, checked against the checksum blender.org publishes, unpacked into
  `~/.cxscale/blender` and remembered. Nothing is installed on the system and no administrator is needed; it takes
  about 1.3 GB unpacked. The same from a terminal: `cxscale setup --blender`. The setup scripts offer it too, and
  offer winget or Homebrew where those are there. When neither is set up yet, **Download both** at the top of Get
  started (or `cxscale setup --blender`) fetches LDraw and Blender side by side.
- **Make the solids now** (optional) does the one slow Blender step for every part ahead of time, in the background,
  so any set then builds in seconds at any scale: two to four days on a laptop and about 40 GB. Without it, a set's
  first build repairs just the parts it uses. The same from a terminal: `cxscale setup --solids`.

If LDraw or Blender is somewhere unusual, set `LDRAW_DIR` or `BLENDER`, or `ldraw_dir` / `blender_path` in
`~/.cxscale/settings.json`. `cxscale doctor` says what is found.

**Ctrl+K** (⌘K on a Mac) opens **Go to**: type part of a set's name or number, a page, a scale ("4x") or a thing
to do (Build, Track printing, Compare every scale, Make a fit test) and Enter goes there. It finds Learn's lessons
("lesson clearance") and words ("what is AMS") too. Without a keyboard (a phone or tablet), **Search everything**
at the top of **Learn** opens the same thing. A few more keys (**?**
lists them all): **/** goes to the sets' search box (once there is one), Enter there opens the first set found and Esc
clears it, ↑ and ↓ go through the list, Enter in a field does what its button does, and Esc puts away the message at
the foot of the window. Deleting a set, recoloring it or swapping a part says so with an **Undo** button. While a build runs, the window's title starts
with how far it is, so you can see it from the taskbar.

## Building a set

You work set by set. Pick a set, slide the scale, choose the clearance for that scale, and press **Build set**.

| Control | What it does |
| --- | --- |
| **Scale** | A slider from 1x to 10x in steps of 0.5, plus 3.24x. |
| **Clearance** | **Jam -0.3**, **Wedge -0.2**, **Grip -0.15**, **Firm -0.1** and **Press -0.05** (press fits: holes come out smaller and studs fatter, so parts grip), **Zero 0**, **Snug 0.05**, **Tight 0.1**, **Easy 0.15**, **Normal 0.2** or **Loose 0.3** mm per wall. Choose it just for this scale, or for every scale that has no choice of its own. The row of squares shows the clearance each scale will use. |
| **Build set** | Builds every part of the set at that scale and clearance. Parts you've built before come from the cache, and a new clearance at the same scale doesn't need Blender again. |
| **Draft quality** | In the **Plates** card (or `cxscale build --draft`): for test prints. Curves are rounded a little less finely (to 0.008 mm at 1x) and the solids aren't refined onto LDraw's shape after Blender's remesh; the clearance is the same. A first build of a 39 part set at 3x took 14 s instead of 65 s, and its files were 18 MB instead of 65 MB. Draft builds have their own folder (`3x-normal-draft`) and their own cache, so they never stand in for full ones. |
| **Building order** | Its own card, for a set with building steps (from a model file, or read from LEGO's instruction PDFs there): **By color**, **In step order** (one file, the first steps' pieces on the first plates, so you can build while the rest prints. Colors with only a few pieces share a plate printed one piece at a time (Bambu Studio's "by object"), so it changes filament once a color, not every layer) or **A file per step** (print a step, build it, print the next). The card shows the files the build will write and where the steps came from. See [sets.md](sets.md). |
| **Building instructions** | A set added from a model file (`.ldr`, `.mpd`, Studio `.io`) keeps the model's building steps. Each build then writes `instructions/`: a picture of the model after every step (the pieces added in color, earlier ones faded) and `index.html`, which lists each step's pieces with the plate they are printed on. **Open the building instructions** shows it: a bar at the top names the step in view, with **Previous**, **Next** (or ← →) and **One at a time**, and the page opens again at the step you were on. See [sets.md](sets.md). |
| **Printer** | On the **Printer** page: each printer (and filament) keeps its bed, its AMS slots, the price of a spool (optional: builds then say what they cost) and the clearances its fit tests chose. Add one, switch between them, or change the bed and AMS of the one in use. Choose which Bambu Lab printer it is (A1, A1 mini, P1S, X1 Carbon, H2S and the other one-nozzle models) and its plates open in Bambu Studio with that printer's own presets and G-code. |

### Adding a set

**+ Add a set** (above the list of sets), three ways:

- **By its number**: type it, pick a scale and press **Make plates** (the box is also at the top of every set's
  page). The set is added and built in one go, with no account or key. Its parts list (and its mini figures' parts)
  comes from the files [Rebrickable](https://rebrickable.com/downloads/) publishes, downloaded the first time and
  kept. A link to the set's page on Rebrickable, BrickLink or lego.com works as its number.
- **From a file**: a `.csv` parts list (Rebrickable or BrickLink style), a BrickLink wanted list (`.xml`), an
  `.ldr`/`.mpd` model, or a BrickLink Studio `.io` (if a newer Studio's file can't be opened, export it as `.ldr`).
  Or drop the file anywhere on the window. A file named for its set (`10019-1 Rebel Blockade Runner.io`) gives the
  set number.
- **Combine sets**: check two or more sets and give the new set a number; they become one set (the same part in the
  same color counted together) that prints on shared plates. `cxscale combine` does the same.

Parts LDraw doesn't have are listed and skipped. Parts too big for your bed are flagged.

### Before you build

- **Parts list** (in the set's header, or at the foot of its page): every part with its color, its count and its
  name from LDraw. Search by number or name, show one color, sort by count, color or number, and **Download .csv**
  (Part, Color, Quantity: it imports again as a set). A part your LDraw library doesn't have is marked; the build
  skips it.
- **Estimate** (in the **Build** card): about how much filament and time a build at the chosen scale takes, and
  what it costs when the printer has a spool price. It comes from a build of this set that made every part: that
  build's own numbers at its scale, else the build at the nearest scale, scaled by the cube of the scale (2x to 4x
  is eight times as much). It is rough, like every time and weight here; your slicer knows better. Until the set
  has a build, it says so.
- **Compare every scale** (in the **Build** card): every scale side by side, with the model's size, filament, time,
  cost and whether its parts fit the bed. Say the space it has to stand in (a shelf: width × depth × height in cm;
  it may be turned, not laid down) or the most hours you'll print, and the biggest scale that keeps to both is
  picked out, with **Use** to go to it. The model's size needs its model file (a parts list doesn't say how the
  pieces go together); filament and time need one build of the set at any scale.
- **About a size you want** (on the command line): `cxscale fit SET --height 30` gives the scales nearest a
  model 30 cm tall (or `--width`, `--depth`), the one just under and the one just over, each with how far off it is,
  then what fits the bed at the closer one. Handy for a helmet as big as a real one. Like the model's size, it needs
  the set's model file.
- **Any color** (in the **Plates** card, or `cxscale any-color SET`): print the whole set on one filament, any
  color you have, to use up old spools. With color left out, the plates are packed by size alone: fewer plates,
  one file (`any_color.3mf`), no spool swaps. Printed patterns are left off, as they need their own colors. The
  building steps and their pictures still show each piece's own color. It is kept with the set (and the build
  says so when it is on); `--any-color` or `--no-any-color` on `cxscale build` overrides it for one build.
- **Your builds**: each build the set already has (its scale and clearance, draft or not, plates, grams, hours and
  when). **Show** opens its results and plates again, with **Track printing**, without building; the square with
  its scale moves the slider there.
- **3D model** (in the set's header): the set put together at the scale you pick, on a page of its own. Drag to
  turn it, right-drag or shift-drag (two fingers on a touch screen) to move it, scroll or pinch to zoom, and double
  click a spot to look closer there; the arrow keys turn it too, and **Reset view** (or Home) puts it back. Pieces you've
  checked off in **Track printing** for the build at that scale are solid; the rest are see-through (**Not printed
  yet** can make them solid like the rest, or hide them). It is in the set's colors as they are now, so a recolor
  shows on it at once. **Beside it** puts things you know the size of next to it, each labeled: the set at 1x, a 2×4
  brick, a mini figure, a soda can, a bank card and a 30 cm ruler; the floor grid's squares are a stated size. Click a
  piece to see its part number, name and color; click a color under the model to pick it out of the rest. For a
  model with building steps, **Building step** shows it as it stands after each one. A set from a parts list (a
  set fetched from Rebrickable, say) doesn't say where each piece goes. **Find its model…** looks for the set's model by
  its number (read from its id or name, or the one you give): first on this computer, in the LDraw folders (BrickLink
  Studio's included; a file named after the set, like `8017-1.mpd` or `8017 - Darth Vader's TIE Fighter.ldr`, or a
  Studio .io), then in the LDraw library's official models online (library.ldraw.org, about 1,500 sets; only the
  number is sent). Its pieces then go where that model has them. For a set the library
  doesn't have, **Use its model file…** takes the set's model as an .ldr, .mpd or Studio .io: BrickLink Studio's
  gallery has many, or build it in Studio from LEGO's instructions. The set's parts list still counts: a piece in
  another color in the file is shown in the set's, the set's pieces the file doesn't have go beside the model, and
  the file's pieces the set doesn't have are left out. It is only for the 3D model, so builds don't change for it;
  **Forget the model file** takes it off. Until then the pieces are stacked into one block as big as they take up
  (the right size to compare, not the model's shape), or, with **Pieces with no place**, laid out in rows.
- **Edit set** changes a set's name and notes; the number stays, since it names the build folders. **Delete set**
  removes one you added (its build folders stay on disk). A built-in set you've changed (renamed, or given a
  clearance) has **Put back as shipped** instead.

## What a build gives you

Builds go in `~/.cxscale/builds/<set>/<scale>-<clearance>/`. After a build the window has **Open plates folder**
and, beside each plate file, **Open in Bambu Studio**.

- **`plates/yellow.3mf`**: every yellow piece of the set, as many of each as the set has, packed onto as many
  plates as they need, each standing the best way up. Every plate is one color, so nothing changes filament and
  there is no prime tower (only a printed part, whose print needs other filaments, gets plates of its own with room
  for one). `plates/all_colors.3mf` is the whole set in one project, the same plates in color order.
  `plates/plates.txt` says what is on each plate and ends with the count, for example "128 of 128 pieces on 9
  plates; 2 too big for the bed (own files)": the build stops with an error rather than lose or double a piece.
- **`yellow/32316_beam_5_yellow_x12.3mf`**: one part per file, in millimeters, in a folder for its color,
  with the color in the file and in the name, and the quantity in the name (print it 12 times in your slicer).
  Load a whole color folder into your slicer at once. `all_parts/` holds a copy of every part in one folder.
  Files open in Bambu Studio with the part on the filament of its color (settings for a Bambu Lab P2S, 0.4 nozzle,
  unless you chose another printer).

**Another slicer.** Every file is a standard 3MF, so PrusaSlicer, Cura and the rest open it: the parts come in at
their size and the right way up, on that slicer's own printer and filament. What only Bambu Studio reads (the
printer settings, each plate's layout, a printed part's colors, and each part's supports and brim) is left behind.
OrcaSlicer reads Bambu Studio projects and usually keeps more of it.
- **`instructions/`**: for a set added from a model file with steps, a picture of each building step and a page
  with every step's pieces (quantity, part, color and plates). Skip it with `--no-instructions`.
- **`minifigures/`**: every mini figure part of the set again (head, torso, hips, legs, arms, hands, and hair, helmets,
  capes and lightsabers), so they are easy to find, plus `minifigures.3mf`: the set's mini figure plates. They hold
  nothing but mini figure parts, one color to a plate, and come after the other plates in `all_colors.3mf`; the
  colors' own files in `plates/` don't have them (a cape is in its TPU file too).
- **`manifest.json`**: the scale, the clearance, each part's size, holes widened and quantity, the bed check, the
  totals and every warning.

**Spacing on the plates.** **Tight 3 mm**, **Normal 6 mm** or **Roomy 12 mm** (or your own, 2 to 30) beside the
build button, or `--gap`. Smaller fits more on a plate; brims and supports need more. Skip the plates folder with
`--no-plates`.

**Capes.** A cape or other cloth part prints flat in TPU, at least as thick as **Cape and cloth thickness** on the
Plates card (0.8 mm to start; 0 leaves it as thin as LDraw draws it, which tears), or `--cloth`.

**Big parts.** A part too long to lie straight on the bed (a 2x10 brick at 3.24x) goes across it on the diagonal,
on a plate of its own color ("across at 45°"). A part too big for the bed even then is cut into as few pieces
as fit, with pins to line them up. The pieces and pins of one copy are on one plate, side by side, or on as few plates
as can be, one after the other.

**Supports and brims.** Only a part that would start in mid-air somewhere, or reaches more than 6 mm out held at one
end (a clip, a hinge's finger), gets supports, and only a tall, narrow part gets a brim: each part carries its own
slicer settings, so plain bricks and slopes print with neither. Turn them on or off for a part in Bambu Studio as you
like.

**Which way up.** Every part is stood the way that makes the best part of the model, not the way with the fewest
supports. Fit first: studs, tubes and holes stand up, so they print round. Then strength: thin bars, pins and axles lie
down, so they don't snap between layers. Then looks: the face that shows goes on the plate (a tile, a print) and
away from supports. Last a steady base; supports only settle a tie. So a panel prints studs up though
it needs supports there. The report says how
each part stands ("studs up", "on its back", "upside down"). A mini figure's parts stand the way **Make a mini figure**
stands them.

**Printed and stickered parts.** A printed part (`3069bp01`, `32523p01`) or a stickered one (`3069bd01`) comes with
its print painted on, each color on its own filament. A print with more colors than your AMS holds (`ams_slots`,
4) has its closest colors merged until it fits, small details that stand out kept first, and the report says
which. Turn it off with **Fit prints to the AMS** in the window or `--no-merge`; Bambu Studio then asks for a spool
swap. A printed mini figure head is as round as a plain one.

**A model's stickers.** In a model file (.ldr, .mpd, .io) a sticker is a piece of its own, laid on another piece.
A build puts each one on the piece it's stuck to: that piece comes out with the sticker's print painted on (the
sticker's own color for its background, else the piece's), just as LDraw's own stickered parts do, so the sticker
prints with the part. The part is named after the plain one (`3001-st5ed160db`, "Brick 2 x 4 with Sticker ...") and
takes its shape, so a part you've built before isn't made again. A sticker that lies on no piece of the model is
left out, and the build says so. The 3D model shows the stickers, and printed parts' prints, too. This works for a
model with no STEP lines too, and for a model put with a parts list (**Find its model** or **Use its model file** on
the 3D model page): the parts list has the sticker sheet, but the model's stickers are kept and printed on the pieces
they're stuck to. Forget the model file and the parts list builds plain again.

**Accuracy.** Parts follow LDraw's shape closely: most are within a few thousandths of a millimeter of it at 2x (the
error grows with the scale), with curves rounded to a true circle. That makes the first build of a set about twice
as slow as a plain voxel remesh, and a new clearance or scale about four times; the files are about three times
bigger.

**Estimates.** Filament and time use the settings in `~/.cxscale/settings.json` (bed size, filament density, how
much of a solid part is printed, flow). They are rough: your slicer knows better.

## Getting the fit right

Scaling is exactly proportional; only the clearance is a fixed number of millimeters. Printers differ, so before a
big job find the clearance yours likes:

- **Make a fit test**: each joint (studs and a tube, a pin, an axle, a clip, a ball socket, a mini figure's arm, hip
  and neck joints) at several clearances side by side, numbered, at the chosen scale. Try them, press the number
  that fits best (or keep one for each joint), and every build at that scale uses it on this printer, unless a set
  has its own choice there. It says what it costs before you make it (choose fewer joints at big scales).
- **Test-fit print**: a small print at the chosen scale and clearance: a pin and an axle with a block each, a 2x2
  plate of studs with a 2x2 brick top that has a tube, a bar with a C-clip, and a ball with a ball socket. Print it
  before a big job. (Gears aren't on it: print an 8 tooth pair from your set.)

See [sets.md](sets.md#clearance) for how a build picks its clearance, and for mixing two.

## Tracking a print

**Track printing** (after a build): check each plate as it comes off the printer (Shift-click checks every plate since
the one before) and see what is left (plates,
pieces, filament, time, and the cost when the printer has a spool price). **Next: plate N** says which to print next:
the next in step order when the plates follow the steps, else the one needing the fewest colors loaded after the
plate just checked, so the AMS changes least. If a piece came out wrong, say which: it
goes on a reprint list, and **Make the reprint file** writes `reprint.3mf` with just those pieces. **Share between
printers** deals the plates left between your printers so the set finishes sooner, keeping each color on one
printer where it can. Kept per build, and kept if you build again.

## Pre-building the library

On the **Parts library** page. Pick a scale and a clearance, switch it on, and the computer builds every LDraw part
(about 10,600 distinct shapes, printed and stickered parts included) at that one scale and clearance, one part at a
time, in part-number order, in the background. Later sets that use those parts build in seconds.

It shows the disk space and time it needs before you start (roughly 40 GB and two days for one scale and
clearance), skips parts already built, stops by itself if less than 20 GB of disk is left, and carries on from
where it stopped when you switch it back on.

Just want the slow part out of the way? `cxscale setup --solids` (or **Make the solids now**) runs only Blender's
step, once for every scale.

**Fine solids for every scale** (`cxscale prebuild --fine`), a switch in the same card, is for printing big. A
part's solid is made at the detail its scale needs, and that serves every scale up to 3x; above 3x CXscale keeps
the detail finer, so a build at 4x or more makes a part's solid again in Blender the first time it needs it. With
the switch on, the pre-build makes each solid once at the detail 6x needs, which is the same solid 7x to 10x would
make, so no build at any scale makes a part again. Smaller scales use those solids too. The cost is Blender's time:
about three times as long a part (24 parts sampled: 325 s against 116 s at 2x). The files are no bigger: that
sample's solids came out a third smaller, and the whole library's would be about 40 to 55 GB against about 68 GB
at 2x. Parts LDraw already draws closed skip Blender and are the same either way. The card says how many solids it would make
again before you start.

## A scale display

`cxscale display` (or **Make a scale display** in the window) builds brick 3001, the 2x4 brick, at 1x, 2x ... 10x
and at 3.24x: the half steps are left out. Each brick has its scale (`1x`, `3.24x` ...) cut 0.6 mm into its long
front side (never more than 40% of the wall; `--no-labels` leaves the sides plain; only the display bricks get
this). Each brick is turned studs up and saved as its own 3MF, and `scale_display.3mf` has every brick that fits
your bed laid out on plates, ready for Bambu Studio. They go in
`~/.cxscale/builds/scale-display/<clearance>-<color>/`. Above 3x the studs carry your emblem, when one is set.

A 2x4 brick is 32 mm long at 1x, so 8x is 256 mm, a whole 256 mm bed with no margin, and 9x and 10x are longer than
the bed. Those still get their own files (for a bigger printer) but are left off `scale_display.3mf`, and the
report says so. Each new scale runs Blender once; after that a display in another color or clearance is quick.

## Your emblem on the studs

A real brick has its maker's logo on every stud; your prints can have yours. Give CXscale an SVG (on the **Printer** page, or
`cxscale emblem set logo.svg`) and every stud of every part, at every scale, gets it cut 0.6 mm into its top.
Below about 2x its lines are thinner than a 0.4 mm nozzle, so it comes out faint there; `cxscale emblem --from 2`
starts it at a bigger scale. It is engraved, not raised, and keeps at least 15% of the stud's radius clear at the
edge, so the fit doesn't change. The test-fit print's studs get it too: print that first to see it. **Plain studs**
turns it off.

- **Drawing it:** closed, filled shapes; lines on their own can't be cut, and a shape inside a shape is a hole (an
  O). Colors are ignored. The SVG's `viewBox` is the stud top, so the center of the box is the center of the stud
  and the box's width is the stud's width. Without a `viewBox` the drawing is centered and sized to fit.
- **Which way around:** the drawing reads the right way looking down at the studs; on a part, its right-hand side
  points along the part's own x (the long way on a 2x4 brick).
- **Left plain:** open (hollow) studs and studs with something built over them.
- **Changing it:** CXscale keeps a copy (`~/.cxscale/emblem.svg`), so set the file again after you edit it. Each
  emblem builds into its own cache folder, so switching re-cuts the parts but doesn't run Blender again.

## The command line

Every command takes `--json`, and `cxscale <command> --help` lists its options.

```bash
# Setup
cxscale setup                             # first time: download LDraw if it is missing, find Blender
cxscale setup --solids                    # ... and then make the solids of the whole library
cxscale setup --blender                   # ... and download Blender into CXscale's folder, alongside LDraw (Windows, Linux)
cxscale doctor                            # what is found and what isn't, and how to get what isn't
cxscale doctor --json                     # the same, for a problem report (your home folder written ~)
cxscale help build                        # what a command does and its options (as cxscale build -h)
cxscale tour                              # a walk through CXscale here in the terminal (cxscale tour 5: from step 5)
cxscale stop                              # stop the app, any pre-build (here or in the window) and Blender

# Sets
cxscale sets                              # the sets and the clearance chosen for each scale
cxscale example                           # add the example set: a Porsche 911 Turbo with its 70 building steps
cxscale import model.ldr --id my-model    # make a set from a model (.ldr, .mpd, .csv or a Studio .io)
cxscale fetch 42115-1                     # a set by number, its parts from Rebrickable (no key)
cxscale clearance 30434 loose --scale 7.5   # remember: loose at 7.5x
cxscale rename my-model "Shelf excavator" --notes "gray PETG"   # a new name (and notes)
cxscale builds 30434                      # the builds a set has: scale, clearance, plates, grams, hours, when
cxscale builds 30434 --at 5               # ... and about what a build at 5x would take
cxscale import wanted.xml --id my-moc     # a BrickLink wanted list (its own color numbers are read as BrickLink's)
cxscale parts 30434                       # the parts list with LDraw's names (--missing: only what LDraw lacks)
cxscale parts 30434 --csv parts.csv       # save it as Part, Color, Quantity (it imports again)
cxscale combine shelf 30434 my-moc        # two or more sets as one, to print them on shared plates
cxscale delete my-moc                     # delete a set you added (a built-in one goes back as it shipped)
cxscale undelete my-moc                   # changed your mind: it comes back as it was
cxscale clean                             # how much space each build takes, biggest first
cxscale clean --drafts --dry-run          # what deleting every draft build would free (then without --dry-run)
cxscale clean 30434 --keep 2              # keep the set's 2 newest builds, delete the rest
cxscale clean --orphans                   # the builds of sets you have deleted
cxscale export 30434 3x-normal            # a build as one .zip, to move it or send it
cxscale backup                            # your sets, printers, settings and progress in one .zip
cxscale restore cxscale-backup-2026-11-27.zip --dry-run   # what a backup holds (then without --dry-run)
cxscale where 3001                        # which sets use a part, and in which colors
cxscale fit 30434 --scale 7               # before building: the parts too big for the bed, and the model's size
cxscale fit 75328 --height 30             # the scales nearest a size you want (--width, --depth too), and the fit at the closest
cxscale recolor 30434 unknown light-bluish-gray   # print a color in another (--part 3001 for one part)
cxscale swap my-moc 9999 3001             # use another part instead of one LDraw doesn't have
cxscale undo my-moc                       # take back the last recolor or swap
cxscale copy 30434 30434-gray             # a copy to change without touching the first
cxscale place 6080-1 "6080-1 - King's Castle.mpd"   # its model file, so the 3D model is put together (--forget)
cxscale place 7611-1 --find               # ... or its official model from the LDraw library, found by its number
cxscale official 10019-1                  # add a set from its official LDraw model: parts, colors and building steps
cxscale filament red 1000                 # the filament you have (+1000 adds a spool); the tracker says what to buy

# Building
cxscale build 30434 --scale 3.5           # build at 3.5x with the set's clearance for 3.5x
cxscale build 30434 --scale 10 --clearance loose
cxscale build 30434 --scale 3 --draft     # quicker, smaller files for a test print
cxscale build 30434 --scale 3.5 --gap 3   # parts 3 mm apart on the plates (2 to 30; default 6)
cxscale build 8017 --scale 3.24 --cloth 1.2   # a cape at least 1.2 mm thick (0 to 3; default 0.8; 0: as drawn)
cxscale build 30434 --scale 3.5 --no-plates   # skip the plates folder
cxscale build 30434 --scale 3.5 --timings   # say how long each stage took (--force: build even if nothing changed)
cxscale part 3001 --scale 2               # one part: a 2x4 brick, 8 studs and 3 tubes eased
cxscale part 4019 --scale 2               # a 16 tooth gear: 16 teeth eased
cxscale part 61252 --scale 2              # a 1x1 plate with a clip: its bar bore widened
cxscale part 3001 --again                 # make its solid afresh from LDraw (and its finished parts)
cxscale solids                            # big parts' solids made before Blender's step was improved (--again: remake)
cxscale plain 8017 30366ps1              # print one part plain, its printed pattern left off (--off: print it again)
cxscale any-color 8017                   # print the set in any color: one filament, plates packed by size alone (--off)
cxscale phone https://ntfy.sh/your-topic --test   # a phone alert when a long build ends (--minutes 30, --off)

# Fit
cxscale coupon --scale 2 --clearance tight
cxscale fit-test --scale 3.24                 # each joint at five clearances, numbered
cxscale fit-test --scale 6 --joints studs,pin --clearances tight,easy,normal --plan   # what it would take
cxscale fit-test --scale 3.24 --pick 3        # number 3 fit best: keep it for this printer at 3.24x
cxscale fit-test --scale 3.24 --pick 4 --joint pin   # ... but pins fit best at 4: they get their own
cxscale fit-test --scale 3.24 --joints tubes,tubehole,walls,teeth,barhole,grip   # the parts with their own number, on your studs

# Printers
cxscale printer                               # the printers and what their fit tests chose
cxscale printer use "H2D PETG" --bed 350x320x325 --ams 8   # add or switch printers
cxscale printer --spool-price 21.99 --spool-g 1000      # costs as well as grams

# Printing
cxscale progress 30434 --scale 3.24 --done 1-3 5  # plates 1 to 3, and 5, came off the printer
cxscale progress 30434 --scale 3.24 --failed 3001 --color red --reprint   # one failed: reprint just it
cxscale share 30434 --scale 3.24 --printers P2S H2D   # deal the plates left between two printers

# The whole library
cxscale prebuild --plan --scale 2         # what a whole-library pre-build at 2x would cost
cxscale prebuild --scale 2 --clearance normal   # run it here (Ctrl+C stops; run again to carry on)
cxscale prebuild --solids                 # only Blender's solids, once for every scale: then any set builds in seconds
cxscale prebuild --solids --fine          # the solids at 6x detail: no build up to 10x ever makes one again

# Extras
cxscale minifigure figure.json               # a minifigure: see minifigures.md
cxscale display --color yellow            # a 2x4 brick at 1x to 10x and 3.24x, for a shelf
cxscale emblem set logo.svg               # engrave logo.svg in every stud (0.6 mm deep)
cxscale emblem set logo.svg --depth 0.8 --from 4    # deeper, and only from 4x up
cxscale emblem off                        # plain studs again
```

## Which joints get clearance

- **Pin and axle holes** are widened by the whole clearance on each wall.
- **Studs and tubes** each lose half the clearance from their outside, so a stud in a tube leaves a gap of the
  whole clearance whichever two parts they come from. Plain studs, open studs, studs with a logo, the studs of
  round 2x2 parts, the tubes under bricks (whole or split) and the solid post under 1xN bricks and plates are
  handled, and so are the tubes joined to a wall by fillets (the flat web of each fillet is left as it is) and the
  tubes under slopes, whose end is slanted (the cut follows the slant and leaves the slope above it alone). Large
  studs (open and closed) and the tubes under large bricks are eased the same way, and so are the half tubes
  (quarter, half and three-quarter arcs of a tube, `1-4stud4` to `3-4stud4`): only the arc is cut, never the wall
  it meets. Left alone: the other large shapes (hollow studs `stud11`, `stud27`, `stud28`, the baby and train
  connectors), sliced and square tubes, other stud sizes.
- **Gear teeth** lose half the clearance off each flank, so two gears meshing leave the whole clearance as
  backlash. Straight (spur) and bevel gears are handled, including double bevel; the thinning fades in from the
  root so the tooth stays strong. Gears are found by their tooth primitives (`tooth8`, `tooth16`, `tooth24`,
  `tooth40`, `toothb12`, `toothb14`, `toothb20`), racks by their rack tooth (`toothr`). Worm gears (4716, 27938,
  15457) and the 12 tooth bevel gear (6589) are drawn polygon by polygon, so they are listed in
  `data/fit_overrides.json`. The rack 2428, drawn without the rack tooth, is listed there too; the steering rack
  2790a, whose teeth are rings around it, is eased too (a rack with `"round": true` there).
- **Bearings** need nothing of their own: a bush, axle or pin that turns in a hole is the hole fit above, and the
  hole is the side that gets wider.
- **Ball sockets** (the Joint-8 sockets on plates, `joint8socket1` and `joint8socket2`) and **clip bores** (every
  clip primitive that draws a bar bore: the C-clips and U-clips, horizontal and vertical) are widened by the whole
  clearance. The ball and the bar are left at their real size, like a pin, so the fit comes from the socket side.
  Sockets LDraw builds from plain shapes can't be told from other geometry, so each is stated in
  `data/fit_overrides.json` (`ball_seats`: where the ball sits and its radius): 23 parts so far, among them the
  connector 32172, the bricks with a ball socket (62712, 92013, 57910), the towball sockets (3613, 3183,
  3491, the steering arm 6571) and the connectors with 10 mm sockets. The seat is cut only where
  that just skims its walls. The foot 32475 is among them (a 10 mm ball seat at its origin). Three
  more with a socket in their name are not eased because LDraw draws no ball cavity to measure: 41668 and 39370
  have no spherical hollow of a ball's size (only pin and axle holes), and 30396 draws only its hinge fingers.

Holes LDraw doesn't describe: see [sets.md](sets.md#holes-ldraw-doesnt-describe).
