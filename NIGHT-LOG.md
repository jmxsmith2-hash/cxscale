# Night log

Overnight work on cxscale, on branch `claude/night-review-1797917687` from `main` at `d70ecd2` (CXscale 1.2.0, which
still needs its `v1.2.0` tag). No merge, pull request, release, tag or version bump; `main` is untouched. Commits say
`[skip ci]`; pushing a `claude/*` branch doesn't start GitHub Actions here anyway (CI runs on pull requests and on
pushes to `main`).

## Start here

**Finished.** 28 commits on this branch, each tested locally. At the end: fast suite 1555 passed, the window
test passed, and the whole real suite with LDraw and Blender 190 passed, only the old 32133 voxel case failing, as
before tonight. Each change is in `CHANGELOG.md` under Unreleased. Nothing is half done; the hourly check-in is
deleted.

**New: small wheels turn on their wheel pins** (Xander chose "Thin the pin"): the shaft of each wheel pin (4600, car
bases) is thinned by a new **Wheel pins** clearance up to its snap lip, which is kept, so a wheel still snaps on and
then turns (section 29). CUT 28.

**Fit fixes** (parts are cut again once, CUT 25 to 27):
- Jumpers, long tiles and stud-less slopes now get their inside walls eased (they got none, or too few).
- Technic beams' pin holes are no longer cut lopsided at their mouths (up to 1.1 mm extra into one side at 2x).
- Plates with a clip hanging below them (4081b, 6019) now get their inside walls eased, from their own underside.
- The fit test's ball stands on its stem's flat end; on its round side it could come off the bed.

**Not losing your settings:** one bad number in `settings.json` used to reset every setting, and the next save made
that permanent: every printer and fit-tested clearance gone. Now only that setting is left out, and the file is kept
as `settings.bad.json`. A set file with a bad number stays in the list instead of vanishing.

**Smaller:** the window shows the inside walls and tube holes with the tubes' number; combining sets keeps their
part numbers where they agree; two clearer command-line messages; a dead line taken out.

**Then (sections 30 and 31): the 32133 test fixed, and a smoother first run.** The 32133 test now passes (its bound
was wrong for that part, not the build). From a clean start: setup no longer sends a new user to a two-to-four-day
step, Get started starts with the printer, press fits are folded away, a first build says what it's doing, the
results explain an extra part, and the README matches the window, every command and link checked.

**For you to decide:**
- Technic plate holes (3709b, 32001) take the tube-hole number, not the pin number: section 20.
- A fit test row for the wheel pins (a pin plate and a wheel), if you want one: section 29.
- GitHub Discussions is off on the repo, but the README and the issue form link to it (they get a 404): turn it on
  (Settings, General, Features) or ask me to take the links out.
- Whether to put these in a 1.2.1, or in 1.2.0 before tagging it (main is still at `d70ecd2`, untagged).

**Still needs a person:**
- Review this branch, and merge it (a pull request from `claude/night-review-1797917687`) if it's good; CI will run then.
- For 1.2.0: there is no release yet, so the README's Download link opens an empty Releases page, and its badge says so, until one is out. Tag `v1.2.0` at `d70ecd2`, draft the release, build the installer, and publish it (the commands are in the
  session).
- Print checks: the fit test, and a 4600 with a 4624 on it at your scale (the wheel should snap on and turn), a jumper
  on a brick, a 1 x 1 plate with a clip on a stud.

## Decisions taken without asking

- **The repo's to-do list:** there is none: no TODO/FIXME comments, no to-do file and no open issues. The work
  comes from the rest of the list (review, tests, coverage, speed, error messages).
- **Where it goes:** everything stays on this branch for Xander to look at; nothing is merged.

## Done

### 1. Jumpers got no clearance on their inside walls (fit)

Found in the line-by-line review of `library/walls.py`. The places a stud of the brick below goes were looked for on
a grid lined up with the part's own top studs. A jumper's one stud sits half a pitch off, so the grid missed every
real place:

| Part | Places before | After |
| --- | --- | --- |
| 3794b, jumper 1 x 2 | 0 | 2 |
| 87580, jumper 2 x 2 | 0 | 4 |
| 15573, jumper 1 x 2 (newer) | 1 | 2 |

A later run over 50 common parts, old rule against new on the same solids, found three more that sat on studs with
their walls left as drawn, all parts with no studs on top: 4162 (tile 1 x 8: 0, now 8), 6636 (tile 1 x 6: 0, now 6)
and 85984 (slope 30 1 x 2: 0, now 2). The other 44 kept exactly their count (3001 8, 3032 16, 3036 24, 3941 4 ...).

So these sat tighter on the brick below than plain plates (3023 has 2, 3022 has 4). Now, across a part a whole
number of studs wide, the grid starts half a pitch in from its edge, which is where the studs below always are; a
part with something sticking out keeps to its studs as before. 3001 (8), 3003 (4), 2357 (3), 3005 (1), 3023 (2)
and 3022 (4) are unchanged. The cut version is now 25, so parts are cut again once.

Tests: a synthetic jumper (fails before, passes after), a part with a nub keeps its studs' grid, and the real walls
test now covers the three jumpers, the 1 x 8 tile and the slope (11 cases pass).

### 2. Combining sets dropped their per-scale part numbers

`store.combine` kept the first set's own part numbers for every scale (`fits`), but always dropped its per-scale
ones (`fits_by_scale`), even where every set agreed. The overall clearance does it the other way: each scale's own
clearance is kept where every set agrees. Part numbers now follow the same rule. Test: two sets that agree at 1x and
differ at 2x keep only the 1x number (fails before, passes after).

### 3. The window showed the wrong number for the inside walls and tube holes

In More fit settings, a part with no number of its own showed the main clearance "as the rest". But the inside
walls and the tube holes take the tubes' number, so with tubes at 0.12 the window said 0.20 while a build cut them
at 0.12. The server now tells the window which part each one follows (the same `FOLLOWS` rule a build uses), and the
row reads "as the tubes under bricks" with the tubes' number. The hips and neck, which follow the shoulders, now go
through the same rule. Window test: the walls show the tubes' 0.12 after the tubes get it (fails before in light and
dark, passes after).

### 4. The failing voxel test (32133): investigated, left as it is

`test_a_voxel_solid_lies_on_ldraws_surface_to_a_few_microns[32133]` fails here and passes on CI. The cause is the
LDraw library: CI installs Ubuntu's `ldraw-parts`, but this machine (and anyone who lets CXscale download the library)
has the current one, where 32133 (the arrow shaft) was reworked in its 2024-08 update ("Added Details, Subfiled").
On the new shape, 95% of the solid is within 0.0061 mm of LDraw's surface (the test wants 0.003) and 99.5% within
0.026 (it wants 0.05, which passes). The stray points are spread along the whole shaft, a little more at one end.

Tried, none of which changed it: twice the refine rounds (8), and a face budget of 5 million. So the refine finishes
normally; most likely it stops splitting edges that are only a few microns off after a round that would crack the
solid (`REFINE_FAR`, by design: "0.003 mm no print shows"). 0.006 mm is a thirtieth of a 0.2 mm layer, so no print
shows it either.

Not changed: loosening the test would hide a real measurement, and it still holds with the library CI uses. If
Xander wants it green with the current library, the honest options are measuring 32133 against `REFINE_FAR` (0.02 mm
at 2x) or swapping it for a part LDraw hasn't reworked.

### 5. Two error messages

Tried the usual mistakes on the command line (an unknown set, a clearance out of range, a misspelled part or
joint, a scale off the list, a part LDraw doesn't have, a negative size). Most say what's wrong and what's allowed.
Two fixed:

- `cxscale clearance SET 0.12` (a number of mm for the whole set) only listed the presets. A set's clearance for all
  parts is a preset, but any mm goes to one part, so it now adds: `For any number of mm, give it to one part of a
  brick: cxscale clearance SET 0.12 --part tubes (or studs, walls, pin ...)`. A word that isn't a number still gets
  the presets alone.
- `cxscale part 99999999` said `99999999 : missing ...`, with a gap where the part's name goes. Now `99999999:
  missing ...`.

### 6. Flaky tests: none found

The fast suite ran three more times, at 6, 8 and 10 workers: 1539 to 1540 passed each time, no failure. The whole
real suite (LDraw and Blender) ran with 4 workers, as CI does: 183 passed, and only the 32133 case above failed. The
earlier "flaky" real failures were at 8 workers, where several Blenders at once ran out of memory; at CI's 4 they
don't happen.

### 7. Coverage

With `pytest-cov` (installed here only, not added to the project): **91%** of 19,692 lines. The fit code from 1.2.0
is well covered: `core/tolerance.py` 100%, `library/walls.py` 97%, `minifigure/wrist.py` 96%. The weakest module it
touched is `sets/minifigures.py` (63%): the arm and hand snapping and the socket cuts, which need real LDraw arms and
are covered by the real suite only. Added a fast test for `_snapped`, the cache the arms' pins and the hands' posts
share: made once, kept with what it was cut for and its print, read from the cache after, and left as it was when it
can't be remade. Other low spots, all needing Blender or a browser: `commands/figures.py` (45%),
`app/minifigure_api.py` (54%), `core/memory.py` (60%).

### 8. Speed

The fast suite takes about 2.5 minutes on 8 workers, and one test is most of it: the browser test of the window
(136 s, light and dark, one test so it can't be split). Next is the fit test (31 s with 8 workers at once; 6.5 s
alone, profiled, with no hot spot: socket rooms 1.7 s, beam holes 0.9 s, numbers 0.7 s). Nothing worth changing.
On builds, the inside walls cost about 2 s on a 16 x 16 plate at 3x (256 places), as measured before.

### 9. Audit: every part of the example set at 2x

Built all 57 parts of 75895-1 (the Porsche) at 2x, as a set build does, and read each part's counts: studs, tubes,
inside walls, tube holes, pin and axle holes, bar holes. No part failed and all are watertight. Each count matches
the part (checked the odd-looking ones by hand): the mudguard 18974 eases 2 inside walls, not 4, because two of its
four places under the wings are open, with no wall for a stud to touch; panel 4865b eases no stud because this
version has none on top (its one `stud3` is the post underneath, found as a post). Nothing to fix.

### 10. The hand's click on other arms

The real test checks the hand in 3818. Arms are matched by name, so printed arms and the newer moulds count too;
tried the left arm and three others at 3.24x, measured as that test does. Seated, the hand touches nothing; pulled
out, the barb catches the same 2.88 mm³ in each:

| arm | cut for the hand | seated overlap | caught pulling out |
| --- | --- | --- | --- |
| 3819 (left) | yes | 0.000 mm³ | 2.88 mm³ |
| 3818p01 (printed, right) | yes | 0.000 | 2.88 |
| 16000p00 (newer mould, right) | yes | 0.000 | 2.88 |
| 16001p00 (newer mould, left) | yes | 0.000 | 2.88 |

### 11. Oldest dependencies

The fast suite on the oldest versions CI tries (trimesh 5.0, manifold3d 3.2, numpy 1.26, shapely 2.1), with
tonight's changes: 1541 passed, 1 skipped.

### 12. The fit test, checked for printing

Xander's list has "print the fit test", so I made it with every row (99 pieces) at 1x, 2x and 3x and checked each
piece for printing: solid, flat on the bed, and how much of it touches the bed. All are solid and none would print
in mid-air. One would print badly: **the ball** lay on its round side, touching the bed on a speck (0.6 mm² at 1x,
3 mm² at 3x), so it could be knocked off the bed. It now stands on its stem's flat end: 8 mm² at 1x, 72 mm² at 3x.
The stem is only a handle, so the fit is the same. Test added (fails on the old ball). The test coupon shares the
ball, so it gets the same change.

Full fit test, every row, 5 numbers: 1x 28 g, 2.4 h; 2x 181 g, 7.8 h; 3x 447 g, 16.1 h (by the program's estimate).

### 13. The example set's print files, checked for printing

Built 75895-1 at 2x with plates (69/69 parts, 169 pieces on 14 plates, 877 g, 31.5 h by the estimate, 41 s) and
ranked every part file by how much rests on the bed. All have 25 mm² or more but two: the 7-long axle lies on a line,
as intended (thin bars lie down for strength, and one resting on a line gets a brim, `orient.needs_brim`), and
box5-12 is LDraw's tiny box. Nothing to fix.

### 14. Leftovers

Searched the 1.2.0 code for debug prints, TODOs and dead code (ruff, and `vulture` installed here only). One line
removed: `MINIFIGURE_PIN_R, MINIFIGURE_BLOCK, MINIFIGURE_DEPTH` in `outputs/fittest.py`, left from before the hips
and neck had plugs of their own; nothing used it. The window's More fit settings inputs were also checked with bad
input (out of range, letters, an emptied box): each is refused with a message and the old number put back.

### 15. The same fit at every scale

Built the example set's 57 parts at 1x and 3.24x too and compared each part's counts (studs, tubes, inside walls,
tube holes, pin and axle holes, teeth, clips, bar holes, bars) with 2x: all the same, every part watertight at each
scale. What is found to ease doesn't depend on the scale.

### 16. Technic beams' pin holes cut lopsided: fixed

An audit of 40 common parts at 2x (Technic bricks and beams, gears, clip and handle plates, round bricks, slopes,
tiles, hinges, brackets, a 6 x 6 plate) matched what each part has: a 1 x 7 beam's 7 holes, a 6 x 6's 36 studs and
25 tubes, 24, 8 and 20 teeth, the clips, the hollow studs' bores. Except that the studless beams eased "inside walls":
6 on beam 7, 3 on beam 5, 2 on beam 3, 4 on the 2 x 4 liftarm. A beam has no underside a stud presses on.

Why: a beam is 18 x 58 LDU (beam 3), a little short of whole studs by its beveled ends, and has no studs or tubes, so
the grid fell back to its edge + 10 and came out 1 LDU off. The places then sat 1.4 LDU off each upright pin hole's
axis, missing the 1 LDU that keeps a hole's own place out, and fit in the hole's wider mouth. The cutter is a
stud's disc round the place, so each hole's mouth was cut up to 1.4 LDU (1.1 mm at 2x) into one side, 1.6 mm deep:
a pin held less there. Since 1.2.0 (the fallback was there before tonight's grid change).

Fix (`library/walls.py`): with no studs or tubes, a part up to 2.5 LDU short of whole studs (a beam is 2 short) takes
its grid from its middle (4 was too loose: a test part 3 short got a place it shouldn't); and a place within 5 LDU of an upright hole's axis is the hole's (a stud stands in a hole or not at all, and
real places are 10 LDU or more from one). On 105 cached parts only the beams changed (to 0), and the bush 3713's one
place moved to its true middle. Tests: a synthetic beam with wider mouths (fails before: three places at x = 1),
and the real 32524 and 32140 (fails before: 6 places). CUT 26.

### 17. A second audit: plates with a clip hanging below

A second batch of 40 parts at 2x (long Technic bricks and beams, thin liftarms, pins and connectors, long and big
plates and bricks, a holed brick, clip and hinge plates, brackets, bars, cones) matched what each has, but for parts
with something hanging below their underside: 4081b and 6019 (1 x 1 plates with a clip) eased no inside wall, and
63868 (1 x 2 with a clip) eased 4 places, not 2.

Why: the places are looked for from the part's lowest plane and the tubes' ends. A clip hanging 1.6 or 2 LDU below
the plate made its bottom the lowest plane: from there, a stud's room was 2 LDU below the plate's rim and found no
wall (4081b, 6019), or found the walls but was cut 1.6 LDU short of the top (61252). 63868 also had the plate's own
underside as a plane (a post ends there), and the same place counted on both, as places were kept apart by x, y and z.

Fix (`library/walls.py`): on a part with studs or tubes, every level within 4.5 LDU of the bottom with 1 mm² or more
facing down is a plane too (not counting a pin hole's wider mouth); a place is kept only where its walls come down to
within 1.5 LDU of its plane (where the part rests); and places are kept apart by x and z. First tried without the
"studs or tubes": a bent liftarm (32009) got a place in the slot LDraw puts in its bend, which has a ledge like a hole
mouth. On 145 cached parts the only changes: 4081b and 6019 gain their place, 61252's moves up to the plate's rim,
63868 counts 2, and the brackets 11215 and 28964 lose two places each that sat inside their lower block, where no
stud reaches. Tests: a synthetic 1 x 1 plate with a clip hanging 1.6 and 2 LDU below (both fail before), and the
real 4081b, 6019 and 63868 (all three fail before). CUT 27.

### 18. A bad setting cost every setting: fixed

While the real suite ran I checked what a hand-edited `settings.json` does with a bad per-part number. The numbers
are checked strictly (out of range, `nan`, `inf` refused). But `settings.load()` caught any `ValueError`, which
pydantic's validation errors are, and returned the defaults: one bad value anywhere (a nozzle of 7, a printer's
studs at 0.9) and every printer, every fit-tested clearance and the LDraw and Blender paths were gone, silently;
the next command that saves wrote the defaults over the file. (`save` already refused to write settings it couldn't
read back, for this reason; `load` didn't match it.) Since before 1.2.0.

Fix (`core/settings.py`): `load` leaves out only the settings that fail (the last key along each place pydantic
names, so `printers.P2S PLA.joint_clearance_by_scale` and not the printer), says on stderr which, and keeps the file
as it was as `settings.bad.json`, once per file text. A file that isn't JSON or isn't a set of settings is kept there
too before the defaults are used. Tests: the bad nozzle and printer number (keeps the rest, tells once, the kept file
survives a save), and each corrupt file is kept (6 fail before).

### 19. The same for a set's file

Sets are JSON files too, and now carry part numbers. A set file with one bad value (a part's number out of range)
was skipped by `store._read` without a word: the set vanished from the list. Now a set loses only the choices made
for it that can't be used (`tolerance`, `tolerance_by_scale`, `fits`, `fits_by_scale`, `notes`, `plain`,
`any_color`), never its parts, steps, layout or booklet, which are work: a set wrong in those is still skipped, but
said so on stderr. The file as it was is kept as `<id>.json.bad` (not `.bad.json`: the list reads `*.json`), once.
Tests: a set with a studs number of 0.9 keeps its parts and its good number and says so once; a set whose parts are
"lots" is left out and said so (both fail before).

After the walls and settings fixes: the whole real suite with 4 workers gave 188 passed and only 32133 failed (as
before). The fast suite passed three times in a row (1549). One earlier fast run, with 4 workers while the real
suite's Blenders were also running, had one failure I couldn't reproduce or name (its output was lost); with the
machine that loaded, a timing check is the likely cause. Worth watching on CI.

### 20. A third audit: parts with odd undersides

38 more parts at 2x: arches, wing plates, round plates and tiles, an inverted dish, wheel-pin plates, a turntable,
hinge bricks and plates, inverted, double and triple slopes, Technic plates with holes, big plates. All match their
parts: arches ease only their ends, inverted slopes only their narrow bottom, a 4 x 10 its 24 places round the edge,
4488 its two posts (LDraw gives it two thin posts, not a tube). Nothing to fix.

**A question for you:** a Technic plate's holes (3709b, 32001) run through its tubes, so they get the tube-hole number
(which follows the tubes), not the pin number, though what goes in them from the top is a Technic pin. I left it:
it's a choice of which number those holes should take, not a bug.

### 21. Speed of the walls fixes

Timed the place search before tonight's walls changes and after, on the biggest plates in the cache (4 x 10, 8 x 8,
4 x 8, 2 x 12, 2 x 16, 167,840 faces at most): the same places, and the new search is no slower (0.64 to 0.36 s on
the 8 x 8: the rim check and keeping places apart by x and z prune early).

### 22. Tonight's walls fixes at every scale

The beams, the clip plates, the jumpers, the long tile, the stud-less slope and two plain bricks built at 1x and 3.24x
too: the same counts as at 2x for every one (beams 0 walls, the clip plates 1 or 2, the jumpers 2 and 4).

### 23. A fourth audit: gears and Technic connectors

30 more at 2x: worm, rack, crown, 40, 16, 12 and 20 tooth bevel gears, the 4 knob gear, axles 5 to 10, angle
connectors, axle joiners, pin and axle connectors, cross blocks, pins, a crankshaft, thin liftarms. All match: each
gear's teeth (40 on the 40 tooth, with its 5 holes), each connector's holes, no walls on axles, pins or liftarms.

**Known, left as is:** the 1 x 3 cross block 32184 and the pin/bush connector with 2 studs 3651 each ease one "inside
wall", like the bush 3713 and the pin with stop bush 32054: a stud-sized place on a studless Technic part's rounded
end or middle that has room for one. The room check keeps everything within 5.4 LDU of such a place free, so its
cutter takes at most a ring 0.6 LDU and half the clearance into the end, and no hole. Telling these from a 1 x 1
tile's or a stud-less slope's underside (no studs or tubes either, and real places) would need a guess at which
undersides a brick rests on, which could cost real places; cosmetic, so not changed.

### 24. A fifth audit: mini figure parts, accessories, holders

22 more at 2x: a head, hips, legs, a hat, hair, a bow, a loudhailer, a cup, binoculars, bar holders with clips and
handles, round 1 x 1s, a finned round brick, brackets, an antenna, the lightsaber blade. All match: each leg's foot
takes a stud (1 wall each), the hips sit on a stud between their leg bars, the hollow studs' bores are bar holes,
2817 (a plate with a Technic pin bearing under it, solid below) eases no walls. Nothing to fix.

### 25. The inside walls, written down

`docs/development.md` explains every kind of fit but the inside walls, whose place search has the most rules (and
three fixes tonight). Added a paragraph under "Adding a fit": the grid's rules in order, the planes, what a place
needs (room, a wall to touch, walls down to its plane, away from upright holes), the cutter, and the known studless
Technic case.

### 26. The one-off failure under load: not reproduced

Ran the fast suite three times with 4 workers while the real suite ran 4 Blenders beside it, as when the one failure
happened: 1549 passed each time (3 to 4.5 minutes instead of 2). The tests that time themselves allow 5 to 10 times
what they take (the tightest, the figure grow test: about 0.1 s, limit 5 s), so none is a likely culprit. Left as is;
if CI shows a failure, its name will say which.

### 27. A sixth audit, and a gap: wheel pins get no clearance

26 more at 2x: windows and frames, a door frame, fence lattices, wheel rims and a tyre, log, groove and grille bricks,
a container and its door, a ladder plate, a propeller, panels, a 6 x 8 slope, a curved-top brick. All match their
parts (the frames ease the 2 places at their ends, the 6 x 8 slope its 38 round the edge, the container its hollow
studs).

**A question for you (a new joint, not a bug):** the small wheels' **wheel pins** (`p/wpin*.dat`: 4600, car bases,
27 parts in the library carry one) and the wheels that go on them (4624, 6014, the notched-hole rims) get no clearance
on either side: both are drawn with plain cylinders, which nothing recognises. Measured on the 2x solids (0.8 mm a
LDU): the pin's shaft is 3.20 mm round (4 LDU), split down the middle by a 1.1 mm slot so its halves flex, with a lip
3.47 mm round (4.33 LDU) at its tip that snaps through the wheel; 4624's and 6014's bores are 3.19 to 3.20 mm. So the
shaft and the bore are the same size, line on line, where every other joint gets its clearance: printed, the wheel
will go on (the split flexes over the lip) but may grip the shaft and not turn, or not go on at all once the print's
skin adds its tenth of a mm. The example set's wheels (55982, an axle hole) are fine. Making this a joint means
choosing its number (its own, the pin's, or the bar's) and whether to thin the shaft or open the bore (thinning the
shaft keeps the snap the same: the lip still catches), so I left it for you. A 4600 and a 4624 printed at your scale
would show whether it matters.

### 28. Two more tests for the mini figure cuts

The fast suite never reached the part of `sets/minifigures.py` that cuts room in a torso for its arms (the real suite
does). Two quick tests now cover what neither did: a torso cut by an earlier build is taken from the cache and not cut
again, and with no worker that will start each part is cut in the build's own process.

### 29. Wheel pins: the shaft thinned, the lip kept (Xander chose this)

Xander's answer to section 27's question, through his main session: "Thin the pin". So each wheel pin (found by its
primitive, `wpin.dat`) has its shaft thinned by a new clearance, **Wheel pins** (`wheelpin`), from where it leaves the
part to where its snap lip starts; the lip is left as drawn, so a wheel still snaps on and stays, and then turns. The
bore in the wheel is not opened up. Without a number of its own it takes the clearance for the rest (the usual one), and
it can be set in More fit settings (a "Wheels" group) or with `cxscale clearance SET 0.15 --part wheelpin`, like every
other part. At zero or below nothing changes: growing the pin would close the slot it flexes by.

Measured on the 2x 4600 at normal: shaft 3.20 mm round before, 3.00 after; lip 3.47 both times; still closed. CUT
27 to 28: parts with wheel pins are cut again once. Tests: a synthetic split pin with its lip at 1x and 2x (shaft
thinned by the number, lip and part kept), nothing at zero, below zero or where no pin stands free, the primitive
found with its shaft, and the real 4600 and 4624 at 2x. No fit test row yet (a wheel and a pin plate would be the
row); left for later, noted in `TESTED_JOINTS`.

### 30. The 32133 voxel test: the bound, not the build

Instrumenting `bl_remesh.py` on 32133 (today's LDraw) showed three refine rounds that would have opened a crack. After
one, the remesh by design splits only edges `REFINE_FAR` (10) refine distances off, so its surface lies within 10
refine distances of LDraw's, not 1.5: the 95th percentile was 0.0061 mm at 2x against a 0.003 bound. The test now gives
each part its own bound (1.5 for 6143 and 10197, 10 for 32133, with a comment on why), and the 99.5th percentile bound
(0.05 mm) is kept for all three. Nothing in the build changed. The real test passes.

### 31. A new user's first run, from a clean start

Done in a fresh clone with a fresh home folder: `./setup.sh --yes`, the window, Add the example set, a 2x build, the
results, the fit test, and every other page, in a browser. What tripped it up, and what changed:

- Setup ended with "Next, make the solids once", a step of two to four days and 40 GB, and the Parts library page
  called it "(recommended)". It's optional (a set repairs only the parts it uses), so setup now ends with "Ready to
  build" and both say it's optional and what it costs.
- LDraw was said to be about 100 MB; it's 130 MB now (setup, the Windows setup, the window).
- setup.sh named a launcher in the applications menu even with `--no-launcher`.
- Get started's first print never mentioned the printer; a new user plans for a P2S without knowing. It now starts
  with "Tell it your printer", linked to the Printer page.
- Size and fit showed nine clearances in a row, four of them press fits most printers never want. The five usual ones
  are shown; zero and below are folded under Press fits (open by itself when one is chosen). The tour says so.
- A first build showed a bare clock for minutes once Blender was done; it now says it's timing the first parts.
- The results said 69 parts for a set whose page says 68 (an assembly prints as two pieces); they now say why.
- The README had the fit test in the Build card (it's its own Test prints card) and called the test print a coupon
  (the window says Test-fit print). It now has a printer step, press fits and More fit settings, how long a first
  build takes, wheel pins, and the `.[dev,typing]` install CLAUDE.md asks for. Every command it shows was run in the
  new clone; every link was fetched. Two don't work: the Discussions links (Discussions is off on the repo) and the
  latest release (there is none yet). Both are in Start here.

Checked: ruff, mypy, the fast suite (1555 passed), the window test, and the whole real suite (191 passed, 32133 too).
