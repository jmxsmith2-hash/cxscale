# Development

```bash
pip install -e ".[dev,typing]"
ruff check src tests
mypy src               # about 20 seconds the first time, a second after
pytest -q -n auto --dist worksteal   # every core: about a minute on four (no Blender or LDraw needed)
pytest -q              # the same on one core
pytest -m real -n auto --dist worksteal   # the real LDraw library and Blender (about a quarter of an hour on four cores; an hour on one)
pytest -m "real and smoke" -n auto   # one case of the main real checks (a minute or two)
```

The `typing` extra holds numpy below 2.5 for mypy: numpy 2.5's types make mypy take minutes over each index
inside an index (`a[b[:, 0]]`), over half an hour for `src`, where with 2.4's it takes 20 seconds and finds the
same. The tests run on the newest numpy all the same (CI). The slowest test files start first (`SLOW_FIRST` in
`tests/conftest.py`), so with `-n auto` the quick ones fill in around them; `--dist worksteal` lets a worker that
runs out take over another's queue. A new test file that takes more than a few seconds belongs in that list.

The tests never touch your real `~/.cxscale`: each gets an empty folder (`tests/conftest.py`). The
pipeline tests use a tiny LDraw library and a stand-in for Blender (`tests/helpers.py`). A `real` test finds
LDraw and Blender through `LDRAW_DIR` and `BLENDER` (or the usual install folders); the other tests never see them.

The window has its own test in a real browser: `tests/test_window_pages.py` starts the server with a few sets and
builds and runs `tests/window/pages.js` (Playwright's Chromium). It opens every page in light and dark, fails on any
script error, and works the parts list's Missing chip, Combine sets, Builds on disk and the build queue. It is
skipped unless Node has Playwright: `npm install --no-save playwright` and `npx playwright install chromium` once.
With `npm install --no-save axe-core` too it also scans every page, light and dark, for accessibility problems,
and fails on any it finds.
CI's `window` job runs it.

A change to the part pipeline is checked against real parts with `scripts/check.py` (LDraw and Blender as for a
build):

```bash
python scripts/check.py compare HOME_A HOME_B     # two CXscale folders' builds and parts, file by file
python scripts/check.py shape 32054 SOLID.stl --scale 6   # how far a solid is from LDraw's surface
python scripts/check.py blender 3649 6            # one part through Blender: voxel, peak memory, time
python scripts/check.py time m1 3 --log steps.json    # build a set and time its steps
```

For a change meant to keep the outputs the same, build a few sets in two empty folders (`CXSCALE_HOME`), one
with the change and one without (`PYTHONPATH=<a checkout without it>/src`); `compare` must say "0 differ". Copying
`cache/v17/solids` into both first skips Blender, for a change to the clearance step or the files.

CI (`.github/workflows/ci.yml`) runs ruff and mypy once, and the tests on Linux with Python 3.11 to 3.13 and on
Windows with 3.12, on every push and pull request and monthly (a library's new release is tried within the
month). There is no macOS job: GitHub counts a Mac's minutes ten times over against the account's allowance. It installs with uv, from a cache kept between runs. Its
`oldest` job runs the tests with the oldest versions `pyproject.toml` allows, so a floor that stops holding shows
there; the same on your own computer:

```bash
uv venv -p 3.11 .venv-oldest && VIRTUAL_ENV=.venv-oldest uv pip install --resolution lowest-direct -e ".[dev]"
.venv-oldest/bin/python -m pytest -q
```

The geometry libraries are held below their next major version (trimesh 6, manifold3d 5): manifold3d 4 renamed
what CXscale used, and `library/geometry.py` (`compose`, `nonzero_section`, `solid_of`) is where both versions
are met. `.github/workflows/real.yml` runs `pytest -m real` monthly and from the Actions tab (**Run
workflow**), and the smoke set on a pull request that touches how parts are built, with Ubuntu's `ldraw-parts` (the official library) and `blender` (4.0) packages; the same two
packages are enough to run it on any Ubuntu machine (`LDRAW_DIR=/usr/share/ldraw BLENDER=/usr/bin/blender`).
Studio's own parts aren't in the official library, so a test built on one would fail there.

`docs/reference/bambu-studio-cube.3mf` is a project saved from Bambu Studio (two cubes, a painted face, two
filaments): the reference for how Bambu stores colors (`outputs/bambu.py`). `examples/75895-1.mpd` is the
example set, a built model with steps (LDraw's official model, CC BY 2.0); `examples/30434.ldr` is a small parts
layout, quick to build: `cxscale import examples/30434.ldr --id 30434`.

## Layout

```
src/cxscale/
  core/      scale (1x-10x, plus 3.24x), tolerance presets, settings, paths
  library/   ldraw.py   read parts; fits.py   find holes and cut the clearance;
             remesh.py  Blender repair;  build.py  the cached part pipeline;
             voxel.py   how fine a part's remesh is at a scale;  notes.py  the note beside each solid;
             solids.py  LDraw's surface closed into a solid, and Blender's mended;
             paint.py   put a printed pattern's colors back on the finished mesh;
             rounding.py cut LDraw's circles true;  orient.py  which way up a part prints;  smooth.py  arms and hands without flats;  overhang.py  what would print in mid-air;
             measure.py size a bore, stud, cavity or gear tooth with rays and slices
  sets/      model, store, importers, colors, run (build a whole set) with buildinfo (its report, folder and files'
             names) and pieces (each part oriented, cut to fit and written), history (a set's past builds and the
             estimate from them)
  outputs/   threemf (3MF files and plates), packing (parts onto plates), bambu (Bambu Studio project files),
             estimate, coupon
  app/       server (FastAPI, 127.0.0.1 only: the build queue, jobs and pre-build) with the routes of sets_api,
             settings_api (printer, fit tests, plates' settings), minifigure_api and progress_api, and common
             (what they share); window;
             static/index.html with app.css and js/ (one script per page, base.js first, main.js last)
  cli.py     the one command: its parser, main, and the window's and parts library's commands
  commands/  the other commands, by what they are for: sets, printing, printer, figures (and common)
  data/      the built-in sets and fit overrides
  blender/   the script Blender runs
```

## The part pipeline

`ldraw .dat -> mm at the scale -> Blender voxel remesh (watertight) -> clearance cut -> cache`.

1. **Repair first, then clearance.** Hole detection is a point-in-mesh test, which only means
   something on a closed mesh. LDraw parts are never closed, so they are remeshed first.
2. **The voxel grows with the scale** (`voxel_mm_per_scale` x scale, 0.12 mm at 2x), so a wall keeps
   about the same number of samples at every scale, up to 3x. Above, it would grow past what a print shows (0.36 mm
   at 6x, 0.6 at 10x: the worst spots of curved parts were 0.7 mm off LDraw's surface at both), so `base_voxel`
   holds it at its 3x size (0.18 mm) to 6x, then grows it at half the rate (0.3 mm at 10x); the big-part cap
   (`max_across`) rises with it, to 1,400 voxels across. On 8 curved parts (3895 32525 6629 32278 4185 3702 6558
   2780), the worst spot went from 0.68 mm to 0.16 at 6x (on average) for 17% more Blender time, and from 0.69 mm to
   0.28 at 10x for 3%. Holding 0.18 mm all the way to 10x took 2.7 times as long (6629 came out of the remesh with
   6.4 million faces), and a finer refine or more faces made no difference. Nothing changes at 3x and below.
   Blender's memory follows the faces of the remesh, about area / voxel^2: an adaptive remesh took about 0.3 GB a
   million (32526 at 6x, 3.2 million: 0.9 GB), a gear's, which has none, 1.5 GB a million. Gear 3649 would be 6.7
   million at 6x, and its Blender was killed at 7 GB. So `fine_voxel` keeps a part above 3x to `MOST_SURFACE` (4
   million) voxels over its surface, or `MOST_SURFACE_GEARED` (2 million; 3649 is 1.7 million at 3x), and never
   coarser than before.
   A finer voxel can also see a gap a coarser one bridged: at 6x, 32054's rounded curves came out with 52 cracks
   (Blender fell back to the straight-sided shape, 0.4 mm off), and 3894 kept a cavity inside its end wall. So above
   3x Blender is also given the old voxel (`coarse.json`), measures what it made against LDraw's surface, and when
   the finer voxel leaves cracks, or more than 0.25% of the surface over a voxel off LDraw's (`STRAY_SHARE`), makes
   the part at the old voxel too and keeps the better (`finer_or_old`; `<name>.coarse` in the output says it was
   the old one, and the note then has `"fine_mm"`, the voxel that was tried). On the medium set at 6x, 30 of the 34
   remeshed parts came out closer to LDraw's surface (the share over 0.1 mm off: 0.09% to 0.02%, the median part),
   and 2 went back to the old voxel. A part made at 6x at the old voxel is not quite one made at 3x and stretched
   (Blender's welds and cleanups are in mm), and 3 of the 34 were a little further off than the stretched solid they
   replaced (32054: 0.13% to 1.2% over 0.1 mm). So a part made again is kept only if no more of it is over
   `VISIBLE_MM` (0.1 mm) off LDraw's surface than of the old solid stretched (`_finer_wins`, 5,000 points each);
   otherwise the old solid stays, and its note gets `"finer_tried"` so it is not tried again for about that scale.
   The remesh is adaptive (`remesh_adaptivity`, 0.05; parts with gear teeth, racks or worms get none: at 10x it
   flattened their flanks past the 0.05 mm the fit tests allow, and 0.1 did the same to a press-fit pin hole): big faces where the part is flat, so Blender's decimate down to
   `max_triangles` starts from a fraction of the faces (it was 95% of the remesh time). 20,000 stays the limit:
   60,000 made the cut, the emblem and the 3MF slower than the decimate it saved.
   Adaptive output, and a decimate, has faces with three corners in a line;
   `bl_remesh.py` triangulates and dissolves them in Blender, because dropping the zero-area triangles after the
   STL is read back opened slits (93595 adaptive at 3.24x, gear 3647 decimated to 60,000 at 2x).
   Undoing the dissolve where it cracks the solid was tried: the curved-top bricks 30337 (6192) and 10314 then kept
   their rounded curve (they fall back to straight-sided curves, 0.3 mm inside it at 2x), but 10314 lost the ribs
   along its inside wall, so it is not done. 6192 (30337) also comes out of the remesh without the tubes under it:
   LDraw draws each tube (`stud4a`) open at the top and reaching up into the curved shell, so the shell's inside
   surface crosses the tube wall, and the remesh, which takes inside and outside from the nearest surface's facing,
   reads the wall as empty. The clearance step puts them back (`fits.restore_tubes`, `CUT` 15): a plain tube LDraw
   draws whose wall is nowhere in the solid, standing free in the brick's cavity, is added from its open end up
   until it meets the part, clipped to the part's convex hull, and then eased like any tube. (10314 has no tubes.)
   A part Blender still finds open is remeshed again without adaptivity.
3. **Round curves are round** (`library/rounding.py`, pipeline 5). LDraw draws circles as 16 straight sides,
   which scaled up print as prisms (a 1 x 1 round brick at 3x has flats 3 mm wide). As a part loads, its circle
   primitives (cylinders, cones, rings, discs, tori along their big circle, ndis/chord/tangent pieces, spheres)
   are cut by polar interpolation until they sit within `rounding.SAG_LDU` (0.002 LDU since pipeline 8; it was
   0.02) of the true circle where the part places them, in up to `MAX_SPLIT` (64) pieces a side. The number of cuts comes from each edge's own radius, so two
   primitives sharing a circle cut it alike; `rounding.join` merges cut points a hair apart (tori are stored a
   little off the circle), and `rounding.seams` puts a flat sliver between an arc and LDraw's old straight side
   wherever a face drawn by hand (or an unrounded primitive such as an axle cross) still ends on that side.
   Without the slivers the round 2 x 2 brick 3941 leaked in the remesh and came out a tenth of its volume.
   After the remesh and decimate, `bl_remesh.py` snaps every corner onto the nearest point of that rounded
   LDraw surface within `remesh_snap_voxels` (1.5) voxels that faces its way, so the voxel lumps go too.
   Snapping before the decimate as well looked the same and cost more; pulling corners near a sharp edge onto
   the edge line made rims more ragged and left the pin 6558 cracked, so neither is done. Corners the snap lands
   on one point are joined in Blender, so a pinch shows in its crack count. About one big part in fifty (6059,
   823, 32080 at 4x) still cracks with the snap or the rounding: `bl_remesh.tries` then does it without the snap,
   and then from the straight-sided shape the build leaves in `raw/flat/` (the way parts were made before).

   Pipeline 8 **refines the snapped solid onto LDraw's surface** (`remesh_refine_mm_per_scale`, 0.001 x scale: 0.002
   mm at 2x). The snap leaves each face's corners on the surface but not its middle: a chord across a curve, and the
   bevel the voxels leave on a sharp edge. `crease` adds corners on each sharp edge (where the two LDraw planes a
   face's corners snapped to meet), and `refine` splits each edge whose middle is still more than the tolerance off
   and snaps the new corner on, four rounds and then two more after a second crease. A move is made only where it
   keeps the solid closed and clean (`_split_ok` before the split, `_move` after it: no face turned past 90 degrees,
   none thinner than `TINY_MM`, no corner within `REFINE_GAP` of one it shares an edge with); a corner landing
   within `REFINE_NEAR` of another is put back (`_crowded`), a new corner that can't move is taken out again
   (`_unsplit`), and a round that cracks the solid is undone. A part stops at `REFINE_BUDGET` (8) times the face cap,
   the edges furthest off first: the 16 x 16 quarter-circle brick 33230 went to a million faces. On 82 parts of an
   80-part, 516-piece sample at 2x, measured against true circles, the median part's 95th percentile went from
   0.018 mm to 0.0025 mm and its 99.5th from 0.048 to 0.0069 (against LDraw's own rounded surface: 0.0006 and 0.0053);
   2 parts are more than 0.01 mm off at the 95th, against 61 (33230 at 0.07, 30400 at 0.02). `tests/test_real.py`
   checks three parts to a few microns. Prints are wrapped at the fine rounding when they can be; a print that leaves seams there (the wrap
   does with 8 or more cuts a side) is tried at `rounding.WRAP_SAG_LDU` (0.01, then 0.02), and the part and its
   paint keep the first that wraps (`ldraw._sag`).

   Pipeline 6 rounds two more kinds of curve. **Tori around their tube** (`rounding._torus`): `tNNxRRRR` covers
   1/NN of the big circle (01 whole, 04 a quarter); `o` is the outer quarter of the tube (outer equator to +Y), `i`
   the inner quarter (+Y to the inner equator), `q` the whole tube; RRRR/10000 is the tube's radius with the big
   circle at radius 1 (checked on all 291 such files, within 8e-4). Each segment is cut into a grid, the big-circle
   edges as before and the tube edges by angle around the tube's center, so a mini figure head's top and bottom edges
   are round. **Curves drawn by hand** in a part's own file (`rounding.circle_runs`, `hand_curves`): a chain of at
   least four corners that turn by the same angle (to 0.5 degrees, steps of 22.5 degrees at most) and lie on one
   circle (to 0.01 LDU) is cut like a primitive's arc of the same radius. An arc edge that is also the edge of a
   primitive's straight face stays straight (41659: a sliver laid flat on the rounded face leaked in the remesh),
   and a part keeps its hand-drawn rounding only if its open seams grow by no more than 1% and its volume changes by
   less than 5%. Over 704 parts no part has more open seam than with pipeline 5, triangles grow 6% and loading
   takes 4% longer.
   Pipeline 7 wraps **prints drawn on a round surface** onto it (`rounding.Surface`, `locate`, `wrap`;
   `ldraw._wrap`). A printed head's face is hand-drawn polygons lying on the facets of the head's cylinder and
   tori, so it stayed flat while the plain part around it went round (wall sag 0.25 LDU against 0.016 plain). Each
   such polygon is located on its facet (to `WRAP_LDU`, 0.01, since print files are often a digit off), cut where
   the primitive's own rounding cuts, and moved onto the true surface; eyes drawn with flat primitives are lifted
   onto it first. The paint (`load_painted`) uses the same wrap. The part keeps the wrap only under the same 1% seam
   and 5% volume rule; of 256 printed heads, 225 are wrapped and 30, with corners off by more than the tolerance,
   are left as drawn. Plain parts with hand-drawn polygons on facets are wrapped too (about 40 of 544), and loading
   a plain part takes about 23% longer.
4. **A part LDraw already closes skips the voxel remesh** (`solids.closed_solid`, pipeline 6). The remesh is right to
   about half a voxel, so sharp rims came out about 0.2 mm ragged. When every shell of a part's loaded surface is
   closed, consistently wound and free of slivers, the shells are joined with manifold3d (which settles a stud sunk
   into a brick, or one primitive inside another) and that is the solid, with the meta file's `"solid": "exact"`.
   A sliver with long sides (the join leaves a few where a round stud meets the brick under it, and LDraw's own
   faces have three corners in a line where a rounded arc meets a straight side) is flipped away first
   (`_flipped`); with curves rounded to 0.002 LDU, 3009, 3067a, 18605 and 301021 went to the voxel remesh without it.
   Holes whose rim is a flat simple loop are capped first (`cap_flat_holes`: LDraw leaves the end of hose segment
   759 open on purpose). A tube under a brick (`stud4`) ends open against the ceiling: its outer and inner circle,
   one inside the other in one plane, get a flat ring between them (pipeline 9), which made 30 more of the 355 voxel
   parts in the cache exact, among them the 2 x 2 brick 3003 (3,052 faces against 151,106) and 3006, 3110, 18603
   and 32952, each within 0.5% of its voxel volume. The ring is made only for two rims of one connected piece; any
   other two rims that overlap in one plane are the two ends of a real hole, and neither is capped. Before the
   caps, cracks are stitched (`stitch_cracks`, pipeline 10): LDraw's primitives often meet along a line without
   sharing corners there (one long edge against several short ones, a stud's circle against the circle of the hole
   in the face under it, each with its own corners). Those are cracks of no area that no cap can close. Each open
   edge is split at the open corners lying on it, within `STITCH_LDU` (0.0025 LDU, just over the rounding's sag),
   so the faces on both sides share their corners and no corner moves. Holes that touch at a corner are told apart
   by the faces' winding (`_touching_rims`: a hole that comes in along one fan of faces around the corner goes on
   along the other). Of 404 parts (the big and sample sets) 95 were exact; this made 47 more, among them 3245c,
   14413, 2454, 30181 and 3754, and the 46 compared are within 0.11% of their voxel volume. Of the 257 still
   remeshed, 180 had edges with three or more faces. Those are mostly faces lying on each other in one plane, and
   most of them are the rounding's own seam slivers (`rounding.seams`), which fill the gap between a rounded edge
   and a straight one so the remesh can't leak, and lie over the faces beside them. Pipeline 11 resolves them
   (`overlaps.resolve_overlaps`): each such plane is cut into cells along every edge drawn in it (the faces' own,
   and the bottoms of the walls standing on it), and each cell is kept once or not at all so that every edge ends
   up between two faces: one equation per edge, mod 2, solved for all cells at once. The faces' winding can't
   be trusted here (the loader ignores BFC), so the count decides: a face drawn twice has one wall at its rim and
   is kept once, an inside wall between two primitives has walls on both sides and goes, the face under a stud
   goes while the face around it stays. No solution, or more than one, and the part is left to the remesh, as it
   is past `MAX_PLANES` planes or when the cells or the splitting grow the faces too much (on the survey, the
   parts it closes stay far inside those, and the rest no longer take minutes). A part still not closed is loaded
   again without the seams (`Library.load_part(seams=False)`) and tried once more; Blender still gets it with
   them. A solid made either way must not be folded through itself (`_folded`: its volume and the share of points
   in its box it holds by counting crossings must agree), which turned the plate 33291 back to the remesh. Of the
   400 parts surveyed, 173 are now exact against 142: the 31 new ones, among them 4588, 17485, 2397, 3491 and
   50903, are within 0.11% of their voxel volume and within 0.001 mm of LDraw's surface, and the tread link 680
   (hand drawn, crossed quads) is exact where Blender's version is broken. Pipeline 12 fills holes whose rim is not
   flat (`cap_bent_holes`, tried when the flat caps leave the part open): 78 of the 400 were open only for want of
   such a fill. Most are a patch LDraw leaves out: two walls that stop 1.1 mm short of the inside corner they
   should meet in (2357), a floor and a wall that each stop short of their fold (1748). The triangles of least area
   over the rim (dynamic programming over its corners) rebuild that patch, and the fill is used only when it is one
   or two flat pieces: on the survey, those fills were within 0.03% of Blender's volume, and the six fills more
   than 0.9% off it (30337, 3049a, 3045, 10314, 13548, 3037: curved patches, where the least surface is a chord)
   all had more. A hole with more than `BENT_CORNERS` corners is left, and so is a part with a flat hole the flat
   caps chose not to close (a crack's two ends). That made 25 more parts exact, 198 of the 400, among them 2357,
   3755b, 30157, 49311 and 4211807, all within 0.03% of their voxel volume and on LDraw's surface. What is left is
   long-tailed, each part its own oddity. Pipeline 13 rings the tubes under slopes (`cap_folded_rings`, tried after
   `cap_bent_holes`): a tube's outer and inner rim end against a ceiling folded where the flat part under the top
   meets the slant, so each rim lies on two planes, and the rounding moves a round rim's corners up to 0.06 mm (0.45%
   of its size) off the slant. Each pair of rims of one piece, one inside the other, on one or two planes within
   `RING_FLAT` of the rim's size, gets a ring flat on each plane from the rims' own corners: on each plane the outer
   and inner rims' runs make one outline, closed across the fold. Every hole must be one of such a pair. That made 8
   more parts exact, 206 of the 400: the slopes 3037, 3039, 303926, 3041, 3297, 3299, 4287a and 4445, within 0.08% of
   their voxel volume and on LDraw's surface (Blender's 4445 is 0.03 mm off it). A stud only touching the body along
   a line (3660a) still goes to the remesh. Pipeline 14 fixes the flat caps: a rim was flattened into its plane
   whichever way around it ran, and manifold3d's triangulate, given a clockwise outline that isn't convex, covers more
   than it, so the cap's area was wrong and the hole was left open. Turned counter-clockwise first, 10 more parts are
   exact, 216 of the 400 (among them 2850a, 4590, 41862, 48914 and 14419), within 0.014% of their voxel volume and on
   LDraw's surface. Pipeline 15 takes away the slivers the join leaves on a flat face where its outline has corners
   almost in a line (the bottom of 22888, 30182): flipping one there only makes another, so the flat patch around it
   (the faces within `TINY_MM / 2` of the plane of the face beside it) is triangulated afresh over its own corners,
   constrained Delaunay, which keeps the triangles as fat as the outline allows (`_refilled`, after `_flipped`). That
   closed 11 more parts, 227 of the 400: 7 are exact (the round 2 x 2 brick 3941, 2465, 30275, 44237, 30182, 379523,
   4113993), within 0.03% of their voxel volume and on LDraw's surface, and 4 are big enough to be decimated (22888,
   3058a, 47376, 33230: below), within 0.07% but for 47376 and 33230, 0.20% and 0.42% over their voxel volume. Once
   in the 2-worker survey 17485 came out not exact, and no rerun (24 at once, or after the same parts) did it again.
   Pipeline 16 closes the tubes under curved slopes (13548, 3045, 3684a), whose rims no plane holds: each pair is
   joined by a strip of triangles from rim to rim (`cap_curved_rings`, tried last), which runs straight across the
   curve between them (on a test tube against a curve that is 0.8% over the true volume between the rims, but on the
   parts it is within 0.004% of the voxel volume, the strip being 1.6 mm wide). That made 230 of the 400. `_flipped`
   also no longer makes a side that some face already has (it left 3684a with edges of four faces). Pipeline 17 lets
   `cap_flat_holes` close a flat rim with several rims of its piece inside it, each overlapping only it, with one
   face that has those holes (the underside of the 4 x 12 brick 4202 around its five tubes, which all end against its
   ceiling; before, only a rim with exactly one inside it got a ring): 4202 and 30076, 232 of the 400, within 0.016%
   of their voxel volume (both big enough to be decimated, and 0.002 mm off LDraw's surface at p95 against the voxel
   solids' 0.004). Of the 111 parts where the
   overlap equations have no solution, only 2 (3137, 3137c02) are the kind of tiny crack a snap closes. 37 have a
   wall standing across a face that goes on both sides of it, which the cells can't express; letting such walls be
   dropped too closed 2412a and 2462 but also took out the web of 53586 (2.1% under Blender), so it was left out.
   A check that every dropped piece ends on the solid's surface or inside it would have caught that one, and is
   the way in if it is tried again. A later look at all 117 parts the step leaves (90 reach the equations, the rest
   stop at the limits or the split): the smallest contradiction mostly has a wall drawn as one sheet meeting
   another over the plane, a T of walls whose solid sides disagree (2462), which no choice of cells closes; in 23
   the contradiction is one edge, two hair-thin triangles of one cell either side of a wall's foot, their corners
   just the reach apart. Snapping the cells to an eighth of the reach closed none of the 117, and letting the
   fixed faces at a crowded edge be kept or dropped none of 7 tried, so those parts stay with Blender. trimesh's
   `split` must be called with `repair=False`, or it quietly fills one-triangle holes. A closed part with more than
   `max_triangles` faces goes to Blender to be decimated only (`exact/<file>`, listed under `decimate`), and is
   remeshed the usual way if that cracks it. Since pipeline 15 the decimated solid is snapped and refined back onto
   its own surface like a remeshed one (`onto` in bl_remesh.py), within the same face budget: of the 10 decimated
   parts in the 400, 3456 went from 0.027 mm off at p95 to 0.006, 3033 from 0.013 to 0.004, and their volume from
   0.14% to 0.04% under; 33230 (a 16 x 16 quarter circle, 224,924 faces to 20,000) is still 0.10 mm off, where its
   voxel solid was 0.074. On the 221-part sample at 4x, 46 parts (21%) qualify, and 40% of
   set 30434's pieces; 44 of the 45 that could be compared are within 0.5% of the voxel solid's volume (the chain
   link 209 is 0.67% bigger, because the voxel version thins its rods). Exact solids have far fewer faces (a 1 x 2
   tile, 3069b: 44 against 32,000), so the clearance cut is 2 to 10 times faster. A printed part's long faces are
   split to about 6 mm (`for_paint`): the paint looks for the print face by face, and a sticker's two huge faces
   took 210 s (004490g at 4x), against 9 s split.
5. **What Blender leaves open is mended** (`solids.mend_solid`). Four parts came out open at every try (18895p02,
   459b, 47224c01-f1, 58846). Their walls are not too thin: what is left open is debris from the decimate and tidy,
   hundreds of loose flaps of one to three faces and pairs of faces back to back lying on the solid, so its edges
   there have four faces, and now and then a slit. The debris is dropped (`_debris`: less than 16 square voxels, a
   closed piece of less than 8 cubic voxels, or a small piece thinner than half a voxel), each slit is patched
   (faces around it taken out a ring at a time, up to `MEND_RINGS`, until the holes are simple and at most
   `MEND_REACH` voxels wide; each filled with a fan from a middle that lies within a voxel of the old surface),
   and the shells are joined. The volume moves by less than 0.001%; the meta file says `"mended": true`. 58846
   (the 10 x 10 round corner brick) at 3.24x is too much for that: its voxel is 0.37 mm (the 700-across cap) and
   LDraw has surfaces 0.02 to 0.26 mm apart along its bottom rim, which pinch into holes hundreds of voxels long.
   A coarser voxel merges them, so it has its own in `fit_overrides.json` under `voxels` (0.39 LDU, which scales with
   it; `build.voxel_overrides` reads it, since `fits.load_overrides` keeps only the keys the fits use).
6. **Cache.** `cache/v<PIPELINE>/solids/` holds each part's solid once, for every scale: the voxel is a fixed
   size in LDU (0.15), and the big-part cap, the snap and the triangle cap are relative to the part, so a solid
   made at one scale is the same shape at another, up to 3x. The meta file says the scale it was made at (`"scale"`),
   and for a voxel solid its usual voxel there (`"voxel_mm"`), and `_cut` scales it to the build's. Above 3x the
   voxel is finer than that (pipeline 2), so `fine_enough` has a voxel solid made again when, stretched, its voxel
   would be more than `REMAKE` (1.25) times the one it would get there (`"voxel"` in the note holds its voxel,
   longest side, surface and whether it is geared, to work that out): a part first built at 3x or less is made
   again at 4x and up, once, and that solid then serves every scale (one made at 6x serves 7.5x). Exact and
   decimated solids are LDraw's own surface and are never made again, nor is a part with its own voxel in LDU.
   While a part is made again, its new note waits beside the old (`.meta.next.json`) and replaces it once Blender
   has made the solid; if Blender fails, the old solid and note stay and serve, stretched, as before
   (`_old_serves`), and it is tried again next build. A cut part above 3x is cut again when its solid was made
   again since (`PartResult.solid_scale`), and a set's fingerprint above 3x includes the rule. Solids from the old per-scale folders (`watertight/<scale>/`) are moved in
   the first time a part needs one, so nothing has to be remeshed again. `cache/v<PIPELINE>/parts/<scale>/<clearance>/`
   holds the cut parts (and `.orient.json`, how each stands on the plate). A new scale or clearance only re-cuts,
   with no Blender. Bump `PIPELINE` in `library/build.py` when the solids change, and `CUT` when the cut does:
   both are in the cache path.
7. **Speed.** A set build is three stages, timed in `SetBuild.timings` (`cxscale build --timings`):
   - **solids** and **cut**, as one stream (`PartBuilder._stream`) on a pool of worker processes
     (`library/cutpool.py`, one per core up to 8; `CXSCALE_WORKERS=1` does it all in-process, one part after
     another, as the unit tests do). A part whose solid is cached is cut at once. The others are staged in the
     workers (`_stage`), biggest LDraw file first, and go to Blender as each Blender comes free (`feed`), biggest
     staged part first, in groups of `remesh.group_size` of the parts not yet sent (at most 6, down to one as they
     run out; a Blender starts in about half a second) (`remesh.workers_for` at once: one core each,
     at most `MAX_WORKERS`; `CXSCALE_BLENDERS` overrides it). Each Blender runs on one thread (`-t 1`,
     `remesh.BLENDER_THREADS`): on several, the voxel remesh came out a little different on every build (30400's
     shape error 0.0232 mm in one run, 0.0145 in the next), and on one, five parts built twice were byte for byte
     the same. A group takes about 1.5 times as long, but four Blenders on 4 cores get through more than two on all
     threads (the sample's solids 966 s against 1,049, both before the pool fix below). The shape is the same on
     average (the sample's 41 voxel parts' 95th-percentile distance to true round averages the same to 0.0001 mm);
     a part is now fixed at one value from the scatter the threads gave it (2458: 0.0063 mm on one thread, 0.0030
     to 0.0044 on several in four runs; 3067p01 a little better). When a group comes back its parts are finished
     (`_finish`: mended if open, moved to the cache) and cut in the workers. One slow part holds up only its own
     group, and no core waits for the whole set's solids. The pool is kept between builds, and stopped after five
     idle minutes; a build holds it while it runs (`cutpool.held`), since all its parts can be in Blender for
     longer than that (the curved-top bricks' group takes over seven minutes), and a pool stopped then sent the
     rest of the build through one process;
   - **files**: each part's mesh for the 3MF (`run.prepare_part`) is made in the same pool, biggest first, and kept
     in a file in the build's `.work` folder, not in memory (a big set's meshes come to gigabytes). Each part's own
     3MF is written from a thread pool, with hard links (or copies, where a disk has none) in `all_parts` and
     `minifigures`. Each plate file writes its parts in a thread of its own (`Plate(background=True)`), so they are
     compressed side by side; zips are written at deflate level 1. Packing 2,600 pieces takes under a second.

   A build whose inputs are unchanged (`run._fingerprint`: the set, scale, clearances, settings, LDraw folders
   and the step versions) and whose files are all there returns the last `manifest.json` as it is, marked
   `unchanged`; `--force` (or `force` in the window's request) builds anyway. `cxscale prebuild --solids`
   makes only the solids of the whole library, after which any set builds without Blender at any scale.
   On 4 cores, `examples/30434.ldr` (30 parts): cold 39 s to 21 s, a new clearance 17 s to 6 s, a new scale
   38 s to 6 s, the same build again 10 s to none.
   Pipeline 8's refined solids have about four times the faces, and the cut and the files take time in proportion:
   on the 80-part sample on 4 cores, cold 440 s to 952 s, a new clearance 72 s to 358 s, a new scale 85 s to 388 s,
   and the 3x build folder 128 MB to 393 MB (the solids cache 105 MB to 408 MB). The cutters' finer circles
   (`geometry.SAG_MM`, 0.01 to 0.001 mm) are about 10% of the new clearance's time.
   Profiling a new clearance in one process (`CXSCALE_WORKERS=1`, with `LDRAW_DIR` set: without it the fits are
   not read and the printed parts not painted, and the cut looks five times quicker than it is) found the time
   elsewhere, and four changes took it back, each checked part by part against the build before:
   - `paint.touching` tried every face against every pattern triangle: two thirds of the cut, 148 s for
     4193528 alone. It now looks in a grid; the paint is the same face for face.
   - `geometry.boolean` replaces `trimesh.boolean.*(engine="manifold")` in the cut: trimesh made a manifold3d
     solid and checked `is_volume` for every boolean, several times the boolean itself on a big part, and the
     result now keeps its solid for the next. The first boolean is byte for byte trimesh's; later ones start
     from the solid rather than a float32 copy, so the shape is the same (Hausdorff under 0.00005 mm) with a
     few faces fewer. The stud and tube rings are made once for each size (`geometry.tube`).
   - The 3MF writer (`threemf._unique_rows`, `_sorted_rows`, `_rows_text`) writes the same bytes 3.6 times
     quicker.
   - The cut keeps a part's fits and where its studs point (`<pid>.fits.json`, `<pid>.studs.json`), so the orientation doesn't read LDraw again.
   With pipeline 9's exact tube bricks as well, on the 80-part sample on 4 cores: cold 939 s to 857 s (819 s of
   it Blender's), a new clearance 287 s to 95 s, a new scale 320 s to 111 s, the 3x build folder 393 MB to
   364 MB. Caching the clearance-free part of the cut (`candidates`, `validated`) was not worth it: under 1%.
   Pipeline 10 (cracks stitched, one-thread Blenders, the pool held), the same sample on the same machine: cold
   809 s to 654 s, a new clearance 95 s to 72 s, a new scale 111 s to 91 s, the 3x build folder 364 MB to
   279 MB; 19 of its 84 parts no longer go to Blender. Pipeline 11 (overlaps resolved, seams left out when that
   closes a part): cold 654 s to 540 s, a new clearance 72 s to 63 s, a new scale 91 s to 80 s, the 3x build
   folder 279 MB to 262 MB; 4 more of the 84 parts are exact (46).
   Then, with every output file checked byte for byte against the build before (4,810 files; only paths and the
   "made" stamps differ):
   - **One math thread in each worker** (`cutpool.one_thread`, threadpoolctl). numpy's OpenBLAS started a thread
     for every core in every worker, and they fought over the cores: preparing the parts took twice as long.
   - **The cut keeps what it reads from LDraw** (`Library.cut_facts`: a part's holes and print, in
     `cache/v17/ldraw/<pid>.ldraw.json` and `.npz`, kept while the files it read are unchanged), and notes a
     Blender solid found closed (`<pid>.closed` beside it), so it isn't mended again. The exact mesh is saved at
     zlib level 1 (4.4 times quicker, 2% bigger), and trimesh hashes with xxhash.
   - **Each part's mesh for the files is kept** (`.block.z` and `.block.json` beside its cut part, for a part with
     no print), so a build at the same scale and clearance doesn't make it again.
   - **Parts too big for the bed are cut into pieces in the pool** (`run._cut_all`), biggest first, before the
     files need them; **the plates are packed in the pool too** (`run._pack_ahead`), each different packing once
     (`packing.pack_key`, remembered by `packing.remember`).
   - `gears._split` works on all the faces at once.
   On the medium sample on 4 cores: a new clearance 61 s to 43 s, a new scale 81 s to 51 s, the same build again
   (`--force`) 22 s to 9 s; `30434` again 4.2 s to 2.7 s.
   Then for a cold build, again with every file the same byte for byte (the solids cache, and each Blender
   group's output run with the old script and the new on the same input):
   - **Blender works each modifier out once** (`bl_remesh.apply_modifier`). `bpy.ops.object.modifier_apply`
     updates the scene first, which works out the modifier just added (the voxel remesh, the decimate), and then
     works it out again. The mesh is now taken from the scene's own working-out (`new_from_object`): the slowest
     group 181 s to 121 s, all of Blender's time 12.5 to 10.3 CPU-minutes.
   - The refine asks LDraw's surface about an edge's middle once (`asked`), and stops scanning once the face
     budget is spent; `triangulate` is handed the mesh's own face sequence (it splits only faces of more than
     three corners) rather than a Python list.
   - `geometry.fix_winding` stands in for `trimesh.repair.fix_winding` (and `fix_normals`): the same walk and
     the same faces flipped, the flip of a plain pair worked out for all pairs at once. It was most of the time
     spent before Blender (`_touching_rims`, `exact_solid`, the cut).
   - `geometry._read_stl` reads a binary STL straight into its arrays, as `trimesh.load(..., process=False)`
     does, about nine times quicker: a new clearance or scale reads every solid of the set.
   Both stand-ins are checked against trimesh's own in `tests/test_quick_geometry.py`.
   On the medium sample on 4 cores, cold 307 s to 248 s; a new clearance is unchanged (34 s, the booleans).
   That A/B also found one part built differently from run to run, with the old code as with the new: `_folded`
   counts crossings with trimesh's `contains`, which retries a doubtful point along a direction from trimesh's
   process-wide generator, seeded from the OS. 4032 without its seams sits on the edge of the check, and was kept
   about one run in five. `solids._steady_rays` gives those retries a generator seeded the same each time.
   The groups were then of a fixed size, queued as the parts were staged: the last six parts went to one Blender
   while three cores had nothing to do (50 s on one core), and a group of six sent just before the end did the same.
   Feeding each Blender as it comes free, in groups that shrink as the parts run out, keeps the cores busy to the
   end: cold 248 s to 230 s, every file the same (each part run alone in Blender comes out byte for byte as in its
   group).

   **The time left** (`core/eta.py`, `BuildClock`) is worked out from each part's size (the megabytes of its solid)
   and what it still needs: cut, prepared, written, packed. While any part is in Blender there is none: that can
   take seconds or minutes and can't be told beforehand. Each stage's rate in seconds per megabyte is learned on
   this computer (`cache/build_rates.json`) and the cut's is measured as it goes, from the first part done (the
   parts are cut several at once). A stage that runs a quarter over what was worked out withdraws the number. On
   the medium sample, a 40 s build said 39 s at its start, and its estimate stayed within a few seconds of the
   real end; with no rates learned, it shows after about 8 s and is within a quarter.
8. **Real holes only.** Candidates (hole primitives and overrides) must sit in free space and,
   unless stated outright, be enclosed by material all the way around. LDraw reuses `axlehol*` to build
   solid axles and `beamhol*` for the scallop between holes: neither is a hole.

### Adding a fit

There are four kinds. A **hole** (pin, axle) is a new entry in `CUTTERS`: it gets the millimeters per LDU, the
clearance and a length, and its candidates are checked for free space and an enclosing ring of material. A
**surface** (stud, tube) is a new entry in `SURFACE_KINDS` and in `ldraw.SURFACE_PRIMS`: the loader records
its radius and length, and `validated_surfaces` / `surface_cutter` trim a ring off its outside, starting one voxel
from the base so the surface it stands on is never touched. Ball joints and clips go the same way.
The cache, the 3MF output and the window don't change.

**Gear teeth** are a third kind (`library/gears.py`). LDraw places one tooth primitive per tooth, which gives
the axle, center, root radius and tooth count; the mesh is sliced at a few heights to read the tooth
half-width at each radius; then the flanks are moved in by warping vertices sideways toward the tooth's
center line. Everything from half way out from the center line to half way across the gap moves by the whole
amount, so a flank moves by exactly that even where the measured half-width is off; the stretches either side
take up the slack, so the mesh can't tear or fold. A decimated mesh has long flat flanks, so edges that climb
the tooth are split first (red-green refinement, which keeps the mesh closed): without that the flank moves
only a third of the way. The splitting stops at `MAX_GROWTH` times the part's own faces, not at a fixed count. Add a tooth primitive to `ldraw.TOOTH_PRIMS`
to support another gear.

Cutter circles are drawn with enough sides that the flats sit within 0.01 mm of round (`sections_for`):
a fixed 48 sides loses 0.05 mm at 10x, half of the smallest clearance.

**Ball sockets and clips** (`library/joints.py`) are the fourth. A socket is a spherical cavity centered on the
origin of `joint8socket1/2.dat`; its radius is measured with rays and the cavity is cut to that plus the
clearance. A clip is found by name (`clip<number>.dat`): the loader reads the clip primitive's own file for the
cylinder of radius 4 and length 8 that draws its bar bore, and places it where the clip is. Only the socket
side is cut; balls (`joint8ball.dat`) and bars are plain shapes on other parts. Sockets built from raw
triangles in a part (the connector blocks) have nothing to find them by.

That last gap was looked at closely (November 2026) and is not a matter of fitting a sphere. LDraw does not
draw those sockets as spherical hollows. The connector block 32172 holds the ball between two flat jaws
16 LDU apart and two quarter cylinders; 62712 and 92013 are bores with lips; 3730 is a bore of radius 8 with a
slot. A sphere fitted to LDraw's triangles finds every ball and the `joint8socket` primitives and none of
these. Looking instead for the place where a ball of radius 8 is held (the largest free sphere, on the
remeshed solid) finds the primitive sockets (drawn at radius 7.6: a snap fit) and 3730, but an open-jawed
socket has no such place: the ball slides in along a channel. So a general finder would be guesswork. The
route that works is the one holes already have: the ball's seat for a part is stated in `fit_overrides.json`
(`ball_seats`: center and radius, fitted to the part's cavity) and the sphere is cut there (`joints.seat_cutter`),
but only when it takes no more than a thin shell (so a jaw inside the ball's radius is never carved). A rack drawn
without `toothr` is stated the same way (`racks`: first root, step, count, direction; `fits._stated_rack`). The steering rack
2790a has rings around its length for teeth, not teeth standing on a face: its entry is `"round": true`, with `first` the
middle of the first ring on the rack's axis, and `root` the radius the rings stand on (4 LDU; they rise 6 to a tip of 10,
the same slope as the rack tooth, 8 apart).

**Racks and worms** (`library/gears.py`) reuse the gear move in other directions. A rack's teeth repeat along
a line: `toothr.dat` gives each tooth's root, direction and size, the teeth are grouped into rows, and the
flanks move along the row (`ease_rack`; the tooth is LDraw's own trapezoid, so nothing is measured). A round rack's
rings are the same trapezoid with its height taken outwards from the axis, and what lies beyond its end rings (the
rack's ends, which are no flank) stays put. A worm's
thread is one tooth wound around the axle: at any angle the flanks are a fixed distance apart along the axle,
so they move along the axle (`ease_worm`). The lead and root radius come from `fit_overrides.json` (`worms`);
the hand of the thread and its place are read from slices through the axle (`measure.worm_crossings`,
`worm_phase`). A gear drawn without tooth primitives (6589) is stated in `gears`: tooth count, root radius,
center, axle and the direction of one tooth, from which the tooth roots are made up.

**Wheel pins** (`joints.ease_wheel_pins`) are found by their primitive, `wpin.dat`: a shaft of radius 4 running 11
LDU from its base along -Y, split down its middle by a slot, then a snap lip 4.33 round and 1 long. The shaft is thinned
by a ring from where it stands free (material a little way in from its side, the slot allowed for, and air just outside)
to where the lip starts; the lip, which holds the wheel on, is left. At zero or below nothing is done: the pin would
have to grow, which closes its slot.

**Inside walls** (`library/walls.py`) have no primitive to find them by: LDraw draws a brick's underside as boxes. So
the places a stud of the brick below goes are looked for on the solid (`stud_spots`), on a 20 LDU grid. The grid starts
half a pitch in from the edge of a part a whole number of studs wide (within 0.75 LDU), since the studs below a brick
are always there, wherever its own studs are (a jumper's sits half a pitch off); else on its upright studs, else half a
pitch off its tubes or posts; else, for a part a little short of whole studs (a beam, 2 LDU short by its bevels; up to
2.5) from its middle; else half a pitch in from its edge. Each place is tried from each plane of the underside: the
part's lowest, where each tube ends, and, on a part with studs or tubes, each level within a stud's reach of the
bottom with 1 mm² or more facing down (a plate's rim, with a clip hanging below it; a pin hole's wider mouth doesn't
count). A place is kept where a stud has room (nothing on its axis or within 0.9 of its radius for at least 2 LDU up),
a wall stands where the stud would touch it (6.6 LDU out), the walls come down to within 1.5 LDU of the plane (the part
rests there), and it is more than 5 LDU from an upright pin or axle hole's axis (a stud goes in a hole or not at all,
and the hole has its own number); once for each x, z. The cutter is the stud's disc grown by half the clearance, less
the tubes beside it (their own number), from just below the plane to the top of the room; below zero, a ring narrows
the room only where a wall stands. A studless Technic part's rounded end can have room for a place (32184, 3713):
the room check keeps such a cut to a thin ring, and telling those from a 1 x 1 tile's underside would cost real places.

**Printed patterns** (`library/paint.py`) come last, after the cut. LDraw draws a print as colored polygons on
the part's surface, and the remesh loses them. `Library.load_painted` reads the polygons that are not in the
main color (16), and every point of the finished surface takes the color of the pattern triangle it lies on,
within two voxels and facing the same way. A face that crosses the edge of a color is not cut: it is stored as
a tree of ever smaller triangles (split in four, down to 0.2 mm), which is how Bambu Studio keeps painted faces
(`bambu.paint_code`). The result is `<part>.paint.json` beside the part's STL, in LDraw color codes; a set
build turns the codes into its own filament slots. A sticker (a file whose description starts with `Sticker`)
gives its colors but not its paper-thin slab.

A model's own stickers (pieces of their own in a model file) become such parts before a build (`sets/stickers.py`):
each sticker goes on the piece whose box its middle is in and nearest a face of, and that piece becomes
`<part>-st<8 hex>`, written to `cache/stuck/` as the part with the sticker placed on it (the hex from what is in
the file, so the same stickers in the same places are one part). `Library.resolve` finds those files there,
`Library.shape_of` names the plain part, and `PartBuilder` takes the plain part's solid for it when it has one,
split for the paint (`_adopt_shape`). `stick` works on a set's steps, or else its `placed` pieces: a model with no
STEP lines keeps its one step there (`placed_own`, so the window shows it as the set's own model and offers no
"Forget"), and `store.place` keeps a placed model's stickers though the parts list doesn't have them. `placed` is
left out of a build's fingerprint, but the stickered parts it makes change the parts list, which is in it.

The stream holds Blenders back to the memory: `remesh.peak_gb` estimates each part's peak from the voxels over its
surface (about 0.3 GB a million for an adaptive remesh, 1.5 GB for one without adaptivity, measured at 6x), a group's
peak is its biggest part's (its parts go one after another), and `feed` starts another group only while the running
groups' peaks and its own fit in what `core.memory.available_gb` said was free at the start, less `RESERVE_GB`; else
the biggest staged part that fits goes first, and with none running one always starts. A group whose Blender fails
puts its parts back (`"alone"`), each to go again in a group of one, so a part that crashes Blender fails by itself.

A build pauses at safe points only. `PartBuilder.build(stop=...)` checks `stop()` between parts: in the stream it
then cancels the stagings and Blender groups not started, lets those under way finish (their solids and notes are
kept as usual) and raises `BuildPaused`; `build_set` checks it again between the steps after the parts (each file,
the plates, the instructions). Nothing paused writes `manifest.json`, so the next build of the same set starts over
from the cache: the parts made are not made again. With one worker (`cutpool.workers` 1) the solids are made in one
go, so a pause there takes effect after them. The window's server keeps its queue, paused builds included, in
`build_queue.json` in CXscale's folder; on start every build there comes back paused, and **Carry on**
(`POST /api/queue/{job}/resume`) puts it at the back of the queue under the same job.

## Releases

Each version has a section in `CHANGELOG.md`, newest first (`## 0.1.0 · 2026-11-01`). Set the
version in `pyproject.toml` and `src/cxscale/__init__.py`, write its section, merge, then tag `v0.1.0`.

## The Windows installer

`build-installer.bat` (or `python packaging/windows/build_installer.py`) makes `build/windows/CXscale-Setup-VERSION.exe`:
Python's embeddable package from python.org, CXscale's wheel and its packages as 64-bit Windows wheels at the
versions in `packaging/windows/constraints.txt`, and `packaging/windows/cxscale.nsi` compiled with NSIS (from the
PATH, or NSIS's zip, downloaded and checked). The packages are fetched for Windows whatever the build runs on, so
`--stage-only` (just the folder) and, with `makensis` installed, the whole installer can be made on Linux too.
When the tests pass on newer package versions, update `constraints.txt` to match.

