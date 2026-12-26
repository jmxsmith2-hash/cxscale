# Sets

A set is a JSON file: the parts it needs, how many of each and in what color, the parts LDraw
doesn't have, and the clearance you chose.

```json
{
  "id": "42233-6",
  "name": "42233 Excavator",
  "parts": [{ "id": "32316", "qty": 2, "color": "yellow" }],
  "missing": [{ "id": "bucket-a", "name": "Excavator bucket half A", "note": "new 2026 element" }],
  "tolerance": "normal",
  "tolerance_by_scale": { "3.5x": "loose", "10x": "loose" }
}
```

- Part ids are LDraw part numbers (`32316`, `32123a`). The same part in the same color is counted once.
- Colors are names (`yellow`, `light-bluish-gray`, `dark-red` ...) or LDraw color numbers (Rebrickable uses the same numbers for solid colors, not for every transparent one);
  anything else is `unknown` (gray).
- `tolerance` is the clearance for every scale without its own entry in `tolerance_by_scale`. Both use
  `jam` (-0.3 mm), `wedge` (-0.2), `grip` (-0.15), `firm` (-0.1), `press` (-0.05), `zero` (0), `snug` (0.05),
  `tight` (0.1), `easy` (0.15), `normal` (0.2) or `loose` (0.3); the five below zero are press fits. Scales are `1x` to `10x` in steps of 0.5, plus `3.24x`.
- `missing` parts are listed in every build report and skipped.

Your sets live in `~/.cxscale/sets/`. (CXscale can also ship sets of its own, though none ship yet: one of
yours with the same id replaces it, and deleting yours brings the original back.)

## Colors and filament slots

A build gives the set one list of filaments. The color with the most pieces is slot 1, then the next most,
and colors with the same count go by name. Every 3MF of the build uses that list, so a color is the same
slot in the part files and in `plates/`. Every plate holds one color, so a plate never changes filament, however
many colors the set has.

### Cloth parts print flat, in TPU

A cloth part (a cape, a skirt, a sail: LDraw's "Sheet Fabric", or a "Cape Cloth" it files as neckwear) is printed
flat, as it comes in the box, in TPU so it drapes like the real one. LDraw also draws most of them as they hang on a
figure ("Minifig Cape Cloth (Formed)", 50231c01), and an old number can be one of those (522, the cape BrickLink and
older inventories list): the build uses the flat sheet instead (50231) and says so in the warnings
(`Library.flat_cloth`, `run.flat_cloth`).

Cloth gets a TPU slot of its own for each of its colors, after the PLA ones, so black PLA and black TPU are two
slots and the PLA colors keep their numbers. In Bambu Studio that slot is the printer's own Generic TPU (240 °C,
slow, `tpu` in `data/bambu_printers.json`, from `scripts/bambu_printers.py --tpu`), not its Generic PLA. Its parts go
on plates of their own (`plates/black_tpu.3mf`, and their own plates in `all_colors.3mf`), named "... (TPU)" in
Bambu Studio, with "TPU" beside them in the window and in `plates.txt`. A printer Bambu Studio has no Generic TPU
for (the P3C) keeps PLA settings on that slot, with a warning to choose a TPU before slicing.

LDraw draws its cape 0.3 LDU thick: 0.12 mm at 1x, 0.39 mm at 3.24x, two layers that tear. A cloth part thinner
than the cloth thickness setting (`cloth_min_mm`, 0.8 mm to start: four 0.2 mm layers) is stretched through its
thin side to it, so its outline and neck hole stay as they are (`run.thicken_cloth`), and the warnings say so. Set
it under **Cape and cloth thickness** on the Plates card (0 to 3 mm; 0 leaves cloth as drawn), or for one build
with `cxscale build SET --cloth MM`.

## Plates

`plates/` holds every piece of the set in its real quantity. Each color's pieces are packed onto plates of their
own (`plates/<color>.3mf`), and `plates/all_colors.3mf` has all of them, color after color. Copies of one part
are instances of one object, so forty 2x4 bricks cost one mesh. The packing puts the biggest footprints down first
and turns a part a quarter turn where that fits it better (MaxRects, `outputs/packing.py`). A part bigger than the
bed straight or turned but inside it on the diagonal goes across the bed at the angle with the most room (45°
first, in 0.5° steps), on a plate of its own color, and the corners are filled with smaller parts of that color;
the gap and the margin are checked between the parts' outlines, not their boxes.

A part that does not fit even across is cut (`outputs/split.py`; with `split_big` off it stays out of the plates and
keeps its own file). Of all the ways of cutting it tried (even grids, the biggest piece that fits cut off one side again
and again, single cuts at 48 places and 12 angles), the one kept has the fewest pieces; then no sliver under 12 mm;
then all of it on the fewest plates; then the most cuts with room for a pin. A cut that leaves loose bits counts each
as a piece. The packing keeps a copy's pieces and pins together (`packing._clustered`): on one plate if they fit one,
else on plates one after the other, with the room left filled with other parts of the color.

Mini figure parts go on plates with nothing else on them, after the others (`run.FIGURES`).

Each part on a plate carries its own slicer settings (`orient.needs_support`, `needs_brim`; written into
`model_settings.config` as per-object keys). Supports (normal, not tree: trees reached into the next part) go to a
part of which something would print in mid-air, found layer by layer (`library/overhang.py`): a piece of a layer with
nothing under it (over 0.5 mm²), or one that reaches more than 6 mm past what holds it, held at one end (a ceiling or a
bridge is held at both). Or a slope underneath, flatter than 30° but not flat, that runs more than 12 mm out
(and is 100 mm² or more): held all along its foot, each layer of it stands out less than a line's width, but it sags
all the same, and Bambu Studio calls it a floating cantilever (58846's tapered edge, the inverted slope 3747a, an
upside-down dish; the top of a hole across runs out 6 mm at most). A part that is not a solid has no layers to look at: it gets them when more than 8% of its
footprint, and more than 4 mm² × scale², faces down at less than 30° from flat, leaving out flat ceilings. A 5 mm outer brim goes to a part at least three times as tall as its
narrow side, or taller than wide on a small base; the packing keeps that 5 mm clear. The report tags each.

`plates/plates.txt` and `manifest.json` (`plates`, `accounting`) list each plate's parts, and the build checks that
the copies on plates, plus those too big for the bed, plus those that could not be built, add up to the set's
piece count; if not, it fails instead of handing you a set with a piece missing.

The space between parts (`plate_gap_mm`, 6 by default, 2 to 30) is set beside the build button or with
`cxscale build SET --gap MM`. A mini figure's plates keep at least 15 mm for their tree supports.

A printed or stickered part brings the colors of its print. Those that no part of the set has as its own
color get the slots after the part colors, by name. A print in the part's own color is not painted at all.
A part whose print needs more filaments than the AMS holds (`ams_slots`, its own color included) has its print
colors merged down to fit (`sets/print_colors.py`). Colors within ΔE 1 are one filament anyway; after that the
cheapest merge goes first, where the cost is the color distance (CIE Lab) times the square root of the smaller
color's painted area (`AREA_POWER`). With the area itself small details always went first: Vader's torso lost its
red buttons, and with the square root it merges metallic silver into pearl gray instead. The report names each
merge. `merge_prints` off (the window's **Fit prints to the AMS**, `--no-merge`) keeps every color and warns
instead; **Make a mini figure** follows the same setting.

### Plates by building step

A set from a model file with steps (`.ldr`, `.mpd`, Studio `.io`) can have its plates in building order instead:
**In step order** in the window's **Building order** card (kept for every such set), or `cxscale build SET
--by-step` (`--no-by-step` for once without it), `plates_by_step` in the settings. The first plates then hold the
first steps' pieces, so you can start building while the rest prints. Each plate says the steps it is for, in
the window, `plates.txt` and the manifest (`steps`); the tracker and the building instructions use these plates.
Everything goes in one file, `plates/by_step.3mf`, plate after plate in order (no color files: they would be
another numbering of the same pieces).

The steps are taken a few at a time, about two plates' worth of pieces each (`sets/stepplates.py`), and each
batch's pieces go on plates of one color, as always, so those plates never change filament. A piece no step
places goes after the last step. A model has many colors with only a few pieces each in a batch, though, and each
would be a plate nearly empty. Those are put together on one plate printed **by object** (Bambu Studio's print
sequence, set on that plate alone in the 3MF): each piece is printed whole before the next, a color's pieces one
after another, so the plate changes filament once per color instead of on every layer, and no prime tower is
needed. Printing by object has rules Bambu Studio checks, and the plate keeps them: the pieces stand the
toolhead's clearance radius apart (`extruder_clearance_max_radius`, 72 mm on the saved P2S project), so such a
plate holds only about nine small pieces; at most one piece is taller than the clearance under the gantry's rod
(32.5 mm), and it is printed last; and no more colors than the AMS holds. A printed part, which changes
filament itself, keeps to plates of its own. Colors that can't share stay on plates of their own. On the
13-step example model at 2x: 8 plates instead of 10, two of them by object.

**A file per step** (the third choice in the Building order card, `cxscale build SET --step-files`, `step_files` in
the settings) gives every step a 3MF of its own instead: `plates/steps/step-001.3mf`, `step-002.3mf` ..., each with
as many plates as that step needs, and `not_in_a_step.3mf` for the pieces no step adds (spares).
The card's three choices (`PUT /api/settings/step-plates` with `color`, `step` or `files`) set `plates_by_step`
and `step_files` together, so they can't disagree; it lists the files the build will write. Print step 1's
file, build step 1, and so on. Inside a step the same rules hold: one color a plate, a step's few-piece colors
sharing a plate printed by object, printed parts and mini figure parts apart. The plates are still numbered through
the whole set, and the window's "Open this step in Bambu Studio" picks the file.

### Steps from the printed instructions (no model file)

A set with only a parts list can get its steps from LEGO's instruction PDFs (lego.com, every booklet): **Read the
instructions (PDF)** in the Building order card, or `cxscale steps SET book1.pdf book2.pdf`. `sets/booklet.py` reads each
step's box of new pieces (each picture and its "2x" under it), the step numbers (sub-assembly steps count as the main
step they're in), and the parts list at the back (count and element id). Each kind of piece is then given a part
and color of the set's parts list, by its count, its color and its outline against the part's own. The steps are
kept in the set's JSON (`booklet`: number, book, page, bag, parts) and plates by step follow them.

Reading is not always right, so check it: **Review** (and the path `cxscale steps` prints) shows each kind of piece's
picture beside the part it was given, the unsure ones first, and what didn't add up. To fix one, **Download the step
list** (a CSV: `step,part,color,qty,bag,book,page`), change it, and **Load a step list** (`cxscale steps SET --list
steps.csv`). A list that uses more of a piece than the set has, or a piece it hasn't got, is refused; pieces no step
uses are listed and go after the last step. The PDFs are kept in `~/.cxscale/booklets/<set>/` with the review.

Older booklets (before about 2010) are scanned pictures: no text, no parts boxes, so there is nothing to read.
Reading one is refused with that reason and the set keeps the steps it had. Their steps are written by hand as a step
list, reading each step's new pieces off its picture and checking the totals against the parts list; step labels can
be any text ("B5", "G7-2"), and a part built twice (a pair of wings) is the step's quantity doubled.

## Building instructions

A set added from an LDraw model (`.ldr`, `.mpd`) or a Studio `.io` keeps the model's steps in the set's JSON
file as `steps`: for each step the pieces it adds, each with its part id, its color as the set uses it and its
4x4 placement in the model (`SetDef.steps`, `sets/model.py`). A set from Rebrickable or a CSV has none, and a set
saved before this existed loads without the field. A model that has no `0 STEP` line is one picture, so
its steps are not kept.

How the steps are read (`parse_steps` in `sets/importers.py`):

- A `0 STEP` or `0 ROTSTEP` ends a step; the pieces after the last one make a last step.
- In an .mpd, a sub-model is built where the main model places it: its own steps come first, in its own order, as
  steps of their own, then the step that places it carries on with its other pieces. Every time the main model
  places it, its steps come again. Placements are multiplied through, so every piece's matrix is in the main
  model's space. A color of 16 takes the color of whoever placed it, as in the parts count.
- Pieces with no LDraw part number (custom or Studio-only parts) are left out, as in the parts count.

Each build of such a set writes `instructions/` in the build's folder: `step-001.png` and so on, and
`index.html`, one page that opens in any browser with the pictures inside it. A step's section lists its new
pieces: quantity, part, name, color and the plate numbers (those of `plates.txt`) it is printed on, or says it is
only in its own file when it fit no plate. The pictures (`sets/instructions.py`) are isometric views of the model
so far, drawn with Pillow: each part's triangles from the LDraw library placed by the step's matrices, sorted back
to front, filled with the color shaded by the face's angle to a light. The pieces a step adds are drawn in full
color and the earlier ones faded. A part is drawn from its largest 2,500 triangles at most, and fewer in a big
model (about 90,000 triangles in all), so a 400 piece model takes about ten seconds. The instructions come with
the plates: `--no-plates` skips them, and `--no-instructions` (or `instructions=False` to `build_set`) skips just
them. The build's report has `instructions`, the page's path from the build's folder, and the window shows
**Open the building instructions** beside the files.

## Tracking a print

`cxscale progress SET` (or **Track printing** in the window) checks plates off as they come off the printer
(`--done N`, `--undo N`), puts a failed piece on a reprint list (`--failed ID --color C`) and shows what is left:
pieces, grams and hours, and `colors_left`, the filament still to print by color (grams, pieces and plates
each), so you know what to load in the AMS for the remaining plates. The same list is in the JSON.

**Costs.** Give the printer's filament a price (`cxscale printer --spool-price 21.99 --spool-g 1000 --currency
"$"`, or **Filament cost** on the **Printer** page) and a build's results and the tracker say what the filament
costs as well as its grams (on the command line, `fit-test --plan` and `display` do too) (`cost_left`, and `cost` for each color). With no price (the default)
only grams are shown. Each printer keeps its own price, as it keeps its own filament.

**Sharing between printers.** `cxscale share SET --printers P2S H2D` (or **Share between printers** under
Track printing) deals the plates not yet checked between those printers, so the set finishes sooner: which plates
each prints (file and plate number), its hours and grams, and the spools it needs. `--count 3` shares them between
three printers like the one in use. Each printer's time is worked out at its own speed (`flow_mm3_per_s`), and a
printer whose bed is smaller than the one the plates were packed for is left out, with the reason. Each color is
kept on one printer where that keeps them even (each extra spool counts as 10 minutes), and plates of a color are
split only to bring the end sooner. Nothing is saved: share again after checking plates and it deals what is left.

## Clearance

The clearance is a gap in millimeters, whatever the scale.

- **Holes** (pin and axle): each wall moves out by the whole clearance. Pins and axles stay at their
  real size.
- **Studs and tubes**: a stud and a tube always meet, and you can't tell which parts they come from, so each
  loses half the clearance from its outside (0.1 mm Tight takes 0.05 mm off each). The gap is the whole clearance
  either way. A stud or tube is only trimmed when it is really there and has free air around it, so a wall
  right against a stud is never carved. See "Mixing two clearances" below for what happens when the two parts
  were built with different clearances.
- **Gear teeth**, and the teeth of racks and the thread of a worm: each flank moves in by half the clearance, so
  two gears meshing (or a gear on a rack or a worm) have the whole clearance as backlash. The thinning fades in over the first quarter of the tooth from the root, and
  never takes more than 0.4 of a tooth's half-width off one flank (which only matters for the thin
  ends of small bevel teeth at 1x and 2x).
- **Ball sockets and clip bores**: the socket or bore widens by the whole clearance, and the ball or bar
  stays at its real size (like a pin). A ball and a bar can come from any part, so the clearance goes on
  the side we can always find. The socket's radius is measured from the part (rays from its center), and
  a socket or bore is only cut if it is really there: free space in the middle, walls found around it.
  Ones with a slit to snap the ball or bar in are fine.
- **Bearings**: nothing separate. An axle, bush or pin that turns in a hole is covered by the hole fit.
- **Mini figure folder**: a set's mini figure parts are also copied into `minifigures/`: the body parts found by name or
  number (`minifigures.slots_of`), anything LDraw names "Mini figure ..." (hair, helmets, capes, accessories) and lightsaber
  blades (`is_minifigure_part`). `minifigures/minifigures.3mf` holds every copy of them packed on plates, one color to a
  plate; these are the set's own plates for them (and a cape's, which is also in its color's TPU file), so the set's
  accounting counts each piece once. Each of those plates has `minifigure` set in the manifest, and the
  manifest lists the folder's files under `minifigure_files`.
- **Mini figure joints**: a set's mini figure parts are found by their LDraw names (torso, hips, legs, arms, hands,
  head), placed where they sit in a figure, and each plug (shoulder pin, hip bar, wrist, neck), grown by the
  clearance, is taken out of its socket, as **Make a mini figure** does (`sets/minifigures.py`). Only the part of a
  plug that goes into the socket gets room; faces that only touch are left as LDraw draws them. A joint gets the set's
  clearance but never less than Normal (0.2 mm), so it turns and comes apart in a zero or press set too. An
  LDraw shortcut such as `73200b-f1` (hips and legs drawn in one file) is split into its parts first.

Tight is for a snug push fit, Loose for parts that must spin freely or come apart easily; print a fit test
at your scale before a big job.

### Technic pins and holes

A clearance alone can't make a scaled-up Technic pin go in. LDraw draws each pin end with a lip at its tip 0.5 LDU
wider than the hole, which is 0.2 mm on a real pin and 0.65 mm a side at 3.24x. Real LEGO gets away with that
because its thin prongs flex, but a pin printed 3.24 times as thick is far stiffer, and Loose only takes back
0.3 mm. The pin's collar is also exactly the size of the hole's recess, so it never seats. So the cut
(`library/pins.py`, run from `fits.cut_clearance`) shapes every pin end LDraw places (`connect*`, `confric*`):

- **Lip**: as wide as the pin hole as cut (the shaft plus the pin clearance) plus the **pin hold**, in mm and the same at
  every scale (0.12 mm unless chosen), never wider than LDraw draws it (so 1x is unchanged). Its tip side slopes in
  at 45 degrees and its back at 75, hooking behind the square far edge of the hole's bore, so pulling it out takes
  several times the push that put it in. Friction ridges are trimmed to the same.
- **Collar**: smaller than its recess by the pin clearance (at least 0.1 mm), and as much shorter at its front, so it
  seats. A fillet where the shaft meets it takes away the sharp corner where pins snap; it is no wider than the hole
  as cut, so the collar still seats against a square edge.
- **Tip**: a small 45 degree lead-in.
- The shaft, its wall, the hollow and the slots stay as LDraw draws them, so nothing is thinner.
- A pin end LDraw draws by hand, without its pin primitive, is listed in `data/fit_overrides.json` (`pin_ends`: the
  primitive it matches and where it sits, as an LDraw type 1 line) and shaped the same: the pin with a bar 61184
  (8017's guns) so far. A few rarer ones are drawn that way too (2705, 24375, 44225, 45575, 79505) and are not listed yet.

Holes are made to print round (`fits.ease_holes`): a pin hole's edges stay square, as they are what a pin's lip
hooks behind, except one that opens on the plate, beveled 0.2 mm so the first layer's squeeze doesn't close it; an
axle hole's mouths are beveled (nothing hooks behind them); a round hole printed on its side gets a 45 degree
pointed top cut flat 0.4 mm above the bore (it prints without sagging or supports; the pin still rests on the round
part), and an axle hole gets a small notch in each inside corner (in one on its side, only the corners below the
middle). How a part will stand is worked out before the cut (`orient.choose`) and kept beside it (`.stand.json`), so
its plates stand it the same way.

Loose pins and axle pins (`pins.lie_down`) are laid on their side, on a flat cut a tenth of the shaft's radius deep:
their layers run along the pin (a pin printed standing up snaps between its layers) and they need no supports. A pin
lies with the slots at its tips open to the plate, so each prong stands on the plate. Which way that is comes from
the part's own shape, since LDraw's primitives disagree. An axle pin lies with its cross turned 45 degrees. A pin
like 2780, with a second slot through its middle, then has that slot lying flat: it prints as a bridge, held at both
ends, though Bambu Studio warns of a "floating cantilever". Pins and axles print solid (6 walls and 100% infill, as
their objects' own settings), and a part with a pin on it gets the 6 walls.

**Pin hold** (Size and fit card, or `cxscale printer pin-hold light|normal|strong|MM|clear`): Light 0.08, Normal 0.12,
Strong 0.18 mm, or the fit test's number. It is part of the finished parts' folder name (`-g0.12`), so changing it
cuts the parts again and never mixes holds.

### Which clearance a build uses

A build at one scale takes, in this order: the clearance given for that build (`--clearance`), the set's own
choice for that scale, the printer's fit-tested choice for that scale, and last the set's clearance for every
scale. The window's row of squares shows the answer for each scale, with a ✓ on those that come from the printer.

### Printers and fit tests

Each printer (really a printer with a filament: "P2S PLA" and "P2S PETG" fit differently) keeps its bed,
its AMS slots, its estimate rates and the clearance its fit tests chose at each scale (`printers` and
`clearance_by_scale` in `settings.json`). Switching swaps all of these; a new printer starts as a copy of the
one in use with no fit tests. The bed is also what plates are packed to, and the 3MF's project settings carry it (`printable_area`,
`printable_height` and the nozzle camera's strip on the back edge), so Bambu Studio opens it with that plate size.

Each printer also says which **Bambu Lab printer** it is (`cxscale printer --model "A1 mini"`, or **Bambu Lab
printer** on the **Printer** page; choosing one fills in its bed). Its projects then carry that printer's own
system presets, as Bambu Studio would save them on it: its printer name, its start, end and filament-change
G-code, its speeds and limits, its `0.20mm Standard` process and its Generic PLA. The A1, A1 mini, A2L, H2S,
H3C, P1P, P1S, P2S, P3C, X1, X1 Carbon and X1E are known. With none chosen, a bed only one of them has (the A1
mini's 180 mm, the H2S's 340 x 320) picks it, and any other bed gets the P2S's presets, which is what the saved
project is. A printer with two nozzles (H2D, H2D Pro, H2C, X2D) keeps a filament map and two of every extruder
setting that CXscale has no saved example of, so it gets the P2S's presets on its own bed, and Bambu Studio
may ask to switch the printer when it opens the file. `data/bambu_printers.json` holds the presets; it is
made from Bambu Studio's own profiles by `scripts/bambu_printers.py`.

In the window it is on the **Printer** page; on the command line, `cxscale printer`.

**Make a fit test** (`cxscale fit-test --scale 3.24`) prints each joint once per clearance, numbered: a
one-hole slice of a beam for the pin and one for the axle (the hole lying on its side, with its recesses, cut as a
set's are), a thin 2x2 plate of studs and a short 2x2 brick top with its
tube (try plate N on cap N), a C-clip, a ball socket and three mini figure sockets (the arm pin's, the hip bar's
and the neck's). The pin (a real Technic pin end on a small block, shaped and laid down as a set's are, with
its lip no wider than the hole: this row is for the bore and the collar), axle, bar, ball, mini figure pin, hip bar and
neck post are printed once, at their real size. The **pin hold** row (joint `hold`) has numbered pins whose lips stand
0.05, 0.08, 0.12, 0.16 and 0.2 mm proud of one hole, cut with the pin clearance builds use now: push each in and pull it
out five times, then bend it by hand, and keep the strongest that clicks in, stays in and didn't crack
(`cxscale fit-test --scale 3.24 --pick N --joint hold`, or **Holds best** in the window; it goes in
`pin_grip_by_scale`). Pick the pin clearance first. A piece with something that would print in mid-air
(`overhang.hanging`: at 10x, the ceiling over an axle hole's arm) gets supports. The numbers are cut into each piece's front, or under the plate and
the cap, which are too thin in front. Five clearances (Snug to Loose) is the default, or three (Tight to
Normal), or any you list. Pick the lowest number where everything fits, and that preset is kept for the
printer at that scale.

Joints often fit best at different numbers: studs at 2 and pins at 3, say. Then keep a number for each
(`cxscale fit-test --scale 3.24 --pick 3 --joint pin`, or **Or a number for each joint** in the window). Each
of those joints is then cut with its own clearance (the stud plate and tube cap's number goes to both the studs and
the tubes). Everything else gets the number for every joint (`joint_clearance_by_scale` in `settings.json`, in mm).
Picking one number for every joint again forgets the tested joints' own.

The parts with a number of their own have rows too, made only when asked for
(`--joints tubes,tubehole,walls,teeth,barhole,grip`, or their boxes in the window): numbered tube caps on a stud
plate, numbered tubes on a thin square (only the hole inside cut) for a 1 x 1 stud, numbered 1 x 1 wall cups (a brick's underside with
only its walls cut) on a 1 x 1 stud, two numbered 8 tooth gears (the number on a knob on top) on a board with two
posts one stud apart, numbered bar holes (a hollow stud's bore) for a blade and numbered hand grips for a hilt. What
is tried in them is cut with the number builds use now for its other side: the stud plate and the 1 x 1 studs with
your studs number, the blade and the hilt with your bar number, the board's posts your pin number thinner than a
gear's hole so the gears turn. So pick the studs (and set the bar, if you thin it) first; then `--pick N --joint walls`
keeps the number for the walls alone.

A build with a clearance given (`--clearance`) uses that one clearance for everything but the parts the set gives a number of its own (the printer's
are left out). A set with its own choice at that scale uses it for everything
but the parts that have a number of their own: so a set at Firm, on a printer with Loose pins, gets Firm studs and
Loose Technic holes.

**A clearance for each part of a brick.** Any of these can have its own number, in mm a wall from -0.3 to 0.3 in
steps of 0.01, on the printer at a scale or in a set (the set's comes first, its number for one scale before its
number for every scale): the `studs`, the `tubes` and posts under bricks, the hole inside each tube (`tubehole`: a stud goes into it under a
round 1 x 1 or a jumper's middle, or when a brick sits half a stud off; and a round 1 x 1's antistud), the brick's
inside `walls` the studs press against, `pin` and `axle` holes, gear `teeth` (and racks and worms), `clip` bores, `ball` sockets, thin `bar`s (a
lightsaber, an antenna), the `barhole`s they go in (a blade into its hilt), a hand's `grip` (a hilt in the hand), and a
mini figure's shoulders and wrists (`minifigure`), `hips` and `neck`. Studs, tubes, tube holes and walls each take
half their number off their side, so a stud has the average of its number and the tube's or wall's as its gap; teeth take half
off each flank; holes widen by the whole number and a bar thins by it. A bar is thinned only along the stretch
it stands free (not where a part holds it), a hollow stud's bore as far into the part as it runs, and the walls
only round the places under a part a stud goes, with the tubes left to their own number. The tube holes and walls take the
tubes' number until given one of their own (so a square 1 x 1, which has no tube, fits like the rest), and the bars are as
LDraw draws them; the rest follow the clearance for everything. In the window it is **More fit settings** on
the **Size and fit** card; on the command line `cxscale clearance SET 0.12 --part tubes [--scale 3.24]` for a set
(`clear` forgets it) and `cxscale printer clearance 0.12 --scale 3.24 --joint tubes` for the printer.

The mini figure sockets are cut the way a set's mini figure joints are (`minifigure.figure.make_room`): a plug grown by
the clearance is taken out of a block. There are three, as LDraw draws them: the arm pin (2.5 LDU round, the
shoulder's and the wrist's, joint `minifigure`), the hip bar the legs turn on (3 LDU round, joint `hips`, which also
covers the hips' posts in the torso) and the torso's neck post that the head sits on (a stud, 6 LDU round, joint
`neck`). A number kept for one of them is used as it is for those joints; the hips and the neck take the
`minifigure` number when they have none of their own (as everything did before they were on the fit test).
Without any, a set's mini figure joints get its clearance but never less than Normal (0.2 mm).

It costs what the scale costs: about 6 g at 1x, 215 g and 8 h at 3.24x and over 6 kg at 10x for every joint at
five clearances. Choose fewer joints (`--joints studs,pin`; the window starts with those two from 5x) or three
clearances at big scales; `--plan` says what it would take before you make it. The pieces come from
`outputs/coupon.py`, made leaner in `outputs/fittest.py`.

The remesh voxel is 0.06 mm per scale step: 0.12 mm at 2x and 0.6 mm at 10x, which is more than the
clearance itself. The fits still come out right, and it is measured: on finished parts at 1x, 4x and 10x, a
pin hole, studs and a tube, gear flanks, a ball socket and a clip bore are all within 0.02 mm of their target.
Two things make that so. The remesh reproduces a flat face exactly wherever it is (only edges and corners
are rounded by about a voxel), and gear flanks and the facets of a socket are flat. Holes, studs and tubes,
whose narrow facets the remesh does blur, are rebuilt to their exact size after the cut. `pytest -m real`
runs these measurements (`tests/test_real_fits.py`).

## Mixing two clearances

Holes, ball sockets and clip bores carry the whole clearance on one side, so mixing builds changes nothing
for them: a pin from any build fits a hole with the hole's clearance. Studs and tubes, and the two flanks of
meshing gear teeth, split it half and half. Put a part from a Normal build (0.2 mm) on one from a Loose build
(0.3 mm) and the gap is half of each, 0.25 mm: the average of the two, not either one.

The split was kept on purpose, and the mixed case is made visible instead:

- The other choice was to take the whole clearance off the stud and leave tubes alone. The gap would then be
  whatever the stud's part was built with, which is easier to say. But a stud also sits against the inside of
  the wall, where the gap is only the stud's own share, so that change would loosen every brick: at Normal the
  play across a stud would go from 0.3 mm to 0.4 mm, and every clearance already tested on printed parts would
  fit differently. Half and half is also the fairest answer to a mix: the average sits between the two builds,
  whichever part carries the stud.
- Every build already records its clearance: in `manifest.json` (`clearance`, `clearance_mm`), in the folder
  name (`2x-normal`) and in each 3MF (`Clearance`). When a set is built at a scale it is already built at with
  another clearance, the build report now says so and gives the gap a stud, tube or gear tooth from one build
  gets against the other.

## Holes LDraw doesn't describe

Some parts build their holes from shapes LDraw doesn't name as holes. `data/fit_overrides.json` states
them (an axis, offsets along the part's length in LDraw units, or an absolute position). Put your own
in `~/.cxscale/fit_overrides.json`; it is merged over the built-in file, part by part. A hole that is
not really there is rejected: a stated hole is cut only where the part has no material on the axis.

The same file states the gears and worms that LDraw draws polygon by polygon, with nothing to find them by:

```json
"gears": { "6589": { "teeth": 12, "root": 10.0, "center": [0, 0, 3], "axle": [0, 0, 1], "first": [1, 0, 0] } },
"worms": { "4716": { "center": [0, 0, 0], "axle": [0, 0, 1], "lead": 8.0, "root": 7.0 } }
```

A gear needs its tooth count, the radius its teeth stand on, a point on its axle, the axle's direction and the
direction of one tooth. A worm needs a point on its axle, the axle's direction, how far the thread climbs in
one turn (`lead`) and the radius the thread stands on. All in LDraw units. A worm whose thread is not found at
that lead is left alone.

## Importing

- **CSV**: columns `Part` (or `Part Num`), `Color`, `Quantity`; spare parts are skipped.
- **BrickLink wanted list (.xml)**: the `<INVENTORY>` BrickLink and Studio save, one `<ITEM>` per part with its
  `ITEMID`, `COLOR` and `MINQTY` (or `QTY`). BrickLink numbers its colors its own way (its 11 is black, LDraw's 11
  light turquoise), so the numbers are read as BrickLink's; a chrome, glitter, speckle or glow color LDraw has no
  match for is left as unknown and said. Mini figures, sets and gear in the list are left out and said: add their
  parts instead, or fetch the set by number.
- **.ldr / .mpd**: every part is counted, sub-models included, and a part keeps the color of the
  model line that placed it.
- **Studio .io**: a zip with the model inside (`model.ldr`, or `model2.ldr`), read as an `.ldr`. Studio locks the
  zip with a password every copy of Studio shares, which is tried after none; a file locked another way (a
  newer Studio's encryption, which Python's zip reader can't open) says to export as `.ldr`.
- **By number, from Rebrickable** (`cxscale fetch 42115-1`, or **Make plates** in the window): the set's parts and
  its mini figures' parts, spares left out. A part or color is taken by its LDraw number when Rebrickable gives one,
  else by Rebrickable's own. No account or key: the CSV files Rebrickable publishes
  (rebrickable.com/downloads, free to use with Rebrickable named as the source, and to be downloaded by a program at
  most once a day) are downloaded the first time and kept in `~/.cxscale/cache/rebrickable`. They are downloaded
  again when a number isn't in them and they are over a day old, or when they are a month old. A part your LDraw
  library doesn't have is swapped for the same brick from another mold, or its unprinted one, and said. With a key
  kept (`cxscale fetch --key`, or on the Add a set page), Rebrickable's API is asked first.

Nothing is dropped or guessed without saying. After an import the command line and the window list what could
not be matched: parts left out (not a part number CXscale can look up, a Studio-only or custom part, an unusable
CSV row), Rebrickable parts with no LDraw number that your LDraw library doesn't have either (Rebrickable only
gives an LDraw number where the two differ, so its own is usually LDraw's), Rebrickable colors with no LDraw
match (and the color used, from Rebrickable's color name), and colors left as `unknown` (an LDraw color code or
CSV color not in the table). With `--json` they are the `report` list; the window's import and fetch answers carry
the same `report`. Any other part missing from the library is listed when the set is built.
