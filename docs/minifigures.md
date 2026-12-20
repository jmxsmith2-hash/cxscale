# Mini figures

Any mini figure at 1x to 10x, printed in filament, with no 3D model of your own needed.

- **The body is exact.** Head, torso, arms, hands, hips and legs come from LDraw, which models the original
  parts. They are built from LDraw's 48-sided curves rather than its usual 16, so a head at 6x is round, not a
  prism with 12 mm flats.
- **It snaps together.** Every joint gets your clearance: the neck, both shoulders, both wrists, the hips'
  posts in the torso, and the hip bar and shroud on the legs. CXscale assembles the figure, then takes each
  plug, grown by the clearance, out of its socket. Only what goes *into* the socket gets room: the pin, the
  hip posts, the neck. Faces that only rest against each other, like an arm's flat side on the torso, are
  left alone, as on the original figures, so the torso's sides are not carved with the arm's outline. On a test build at
  3.24x with Normal (0.2 mm) every pin and post kept 0.14 mm or more (0.18 mm over 99% of it), and faces
  that only touch are as close as LDraw draws them (within 0.05 mm).
- **Arms that snap in.** LDraw draws the arm's pin as it is molded, with a barb only thin ABS can squeeze through the
  torso's hole. The printed pin's barb is 0.1 mm over its hole, on three fingers that bend (`minifigure/knob.py`): push
  the arm straight in until it clicks; it turns and stays in.
- **Hands that click in.** LDraw's hand has a plain post in a bore of the same size, which a printed hand slides
  straight out of. From 2x up, the post gets a barb 0.1 mm over the arm's bore after a long taper from its tip, on four
  fingers that bend, and the arm's bore a groove for it (`minifigure/wrist.py`): push the hand in until it clicks; it
  turns all the way round and doesn't fall out.
- **Arms and hands without flats.** LDraw draws them by hand with flat faces, which show when they are scaled up. The
  standard arm is made afresh from its true curves, and the hand from its own shape blurred smooth with a round cuff
  (`library/smooth.py`); the pin, the hand's hole, the grip, the gap between the fingers, the post and the side against
  the torso are then cut exactly. Other arms and hands are left as LDraw draws them.
- **Prints come from your photos.** Photograph each printed side and click its four corners. CXscale reads
  the print straight from the photo through those corners, snaps every pixel to the filaments you have, drops
  specks thinner than the nozzle, and paints it onto the part's faces (as Bambu Studio paint, so the AMS does
  the colors).

## In the window

**Make a mini figure** (top left in CXscale) opens the mini figure page.

1. **Figure:** name, scale and joint clearance.
2. **Filaments:** what you have loaded. Every print is snapped to these colors, so add what the prints need.
   Under each photo, the colors it holds are listed; click one to add it.
3. **Parts:** a color for each part. To use a printed part LDraw already has, type its number (LDraw has
   hundreds of printed torsos and faces, such as `973p01`); its print comes with it. **Add hair, a hat or an
   accessory** takes any LDraw part number.
   Molded heads work too, such as C-3PO's `30480ps0` (with its eyes) and its torso `973psr`. The head sits on
   the neck by its own shape, the neck joint gets your clearance, and a photo of it is clicked as the box round
   the whole head.
4. **Prints:** there are nine areas: face, back of head, torso front, torso back, the torso's left and right
   sides, the left and right arms (their outer sides), and hips and legs. For each one, add a photo and click its four corners in the order the little diagram shows. Drag a corner to adjust
   it; a loupe shows the spot close up. The panel beside it shows the print flattened in your filaments,
   exactly as it will be painted, and the finest line the photo holds at your scale.
5. **Your own models:** **Add your own model (STL)** takes a file for hair, a hat or an accessory LDraw doesn't
   have (see below), with its own color.
6. **Build:** the first build at a scale takes a few minutes (Blender rebuilds each part); after that it is
   quick. The result is one 3MF with every part on plates, standing up, each on the filament of its color.

Everything you set is kept, so the page comes back as you left it.

## How the file is laid out for printing

- **Parts of one color share plates**: torso and arms, head and hands, hips and legs. Every layer of a plate
  goes through every color any part needs at that height, so keeping colors apart means filament only changes
  where something is printed on. On the 4x test figure, hips and legs had no changes and the torso 15, against
  681 with everything on one plate.
- **A torso, hips or legs printed on the front only are laid on their backs**, so the print is in the top few
  layers instead of changing filament all the way up. Everything else stands up.
- **0.12 mm layers, tree supports on, and purges go into each part's own infill.** These are set in the file,
  so your set builds keep their settings. Parts are 15 mm apart, so supports and brims don't run into each other.
- On the 4x test figure (two prints, five colors), Bambu Studio sliced all three plates cleanly: about 200 g
  and 13.6 hours in all.

## Your own model for hair, a hat or an accessory

A model of your own (an STL, 3MF or OBJ) goes on the figure for what LDraw doesn't have.

- **Units:** the file is taken as millimeters at 1x, the original size, and grows with the figure: a 20 mm hat is
  80 mm at 4x. A file drawn in LDraw units (1 LDU is 0.4 mm) is checked as such in the window, or has
  `"ldu": true` in the .json.
- **Where it goes:** `head` or a hand (`hand_left`, `hand_right`), per model. It takes that slot's own placement
  in the figure, as LDraw's hats and lightsabers do. Model it the usual way for printing, z up and the front
  toward -y, with its origin (0, 0, 0) where it is held: for the head, the center of the top of the head, under
  the stud; for a hand, the middle of the grip. If the model lands nowhere near, the build says so.
- **It must be usable:** the file loads, has faces, is a closed solid (small holes are filled in, bigger ones are
  refused) and is under 200 mm at 1x. Anything else is refused with a plain explanation, before the slow part of
  the build, and the window checks it as soon as you add it. A file that looks too big may be in LDraw units.
- **No room is cut for it.** It is printed as it is, standing the way CXscale finds best for any part, on the
  plates with the figure's parts, in its own color. A hat that must sit on the stud needs its own socket drawn
  in; allow for your clearance when you draw it.

## Taking the photos

- Straight on, as square to the face as you can. The four corners undo the perspective of a flat face (torso,
  legs). A head is curved, so a straight-on photo of the face matters most there.
- As close as the camera focuses, in soft, even light. Glare reads as white, and a shadow reads as a darker
  filament.
- Under the photo, the page tells you how fine a line it holds. With a 0.4 mm nozzle, anything finer than
  0.4 mm at your scale cannot be printed anyway.

## What it can't do

- **Only the filaments you load.** Shading, gradients and skin tones become flat areas of the nearest
  filament, so the result looks like a clean poster version of the print. Each extra color adds filament
  changes. With more colors than AMS slots, Bambu Studio asks you to swap spools.
- **Fine lines need scale.** A mini figure's finest printed lines are about 0.1 mm, which is 0.4 mm at 4x: the
  width of a 0.4 mm nozzle. At 6x and up, line detail is fine. A 0.2 mm nozzle keeps it from 2x.
- **Hands, the inside of the arms and the soles of the feet** have no photo areas. The arm areas cover its outer
  side only, and the torso's sides are for what is printed on them. **Hair, hats and accessories** LDraw doesn't
  have need your own model (above); they are not painted from a photo.
- Prints on a part that also has LDraw's own print are painted on top of it.

## From the command line

```
cxscale minifigure figure.json [--scale 6] [--clearance normal]
cxscale photo-colors torso.jpg --corners "700,420 1640,470 1890,1430 520,1380"
```

`figure.json`:

```json
{
  "name": "astronaut",
  "scale": 6,
  "clearance": "normal",
  "filaments": ["white", "black", "#C91A09", "yellow"],
  "colors": {"head": "yellow", "torso": "white", "arm_left": "white", "arm_right": "white",
             "hand_left": "white", "hand_right": "white", "hips": "white", "leg_left": "white", "leg_right": "white"},
  "parts": {"head": "3626c"},
  "prints": {
    "torso_front": {"photo": "torso.jpg", "corners": [[700, 420], [1640, 470], [1890, 1430], [520, 1380]]},
    "head_front": {"photo": "face.jpg", "corners": [[800, 500], [1600, 520], [1580, 1150], [790, 1140]]}
  },
  "extras": [{"id": "3842b", "color": "white"}],
  "models": [{"file": "wizard-hat.stl", "name": "wizard hat", "color": "blue", "on": "head"},
             {"file": "staff.stl", "color": "#8B5A2B", "on": "hand_right", "ldu": false}]
}
```

The side areas are photographed square on from that side, hand down. From the figure's left its front is on your
left; from its right, on your right. The window's diagram shows which corner is which.

Corners are photo pixels in the order top left, top right, bottom right, bottom left, as you look at the
photo. A photo path without a folder is found next to the .json. The print areas are `head_front`,
`head_back`, `torso_front`, `torso_back`, `torso_left`, `torso_right`, `arm_left`, `arm_right` and
`legs_front`. A model's file without a folder is found next to the .json. Output goes to
`~/.cxscale/builds/minifigures/<name>-<scale>-<clearance>/`: the 3MF, a flattened preview of each print in
`prints/`, `minifigure.json` (what was asked for) and `manifest.json` (what was made).
