<p align="center">
  <img src="docs/images/logo.png" width="112" alt="">
</p>

<h1 align="center">CXscale</h1>

<p align="center">
  <b>Print any brick set at any size from 1x to 10x, with parts that still snap together.</b>
</p>

<p align="center">
  <a href="https://github.com/jmxsmith2-hash/cxscale/actions/workflows/ci.yml"><img src="https://github.com/jmxsmith2-hash/cxscale/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://github.com/jmxsmith2-hash/cxscale/releases/latest"><img src="https://img.shields.io/github/v/release/jmxsmith2-hash/cxscale?color=c23b22" alt="Latest release"></a>
  <img src="https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-3776ab" alt="Python 3.11 to 3.13">
  <img src="https://img.shields.io/badge/runs%20on-Windows%20%7C%20macOS%20%7C%20Linux-555" alt="Windows, macOS, Linux">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-AGPL--3.0-0e7c86" alt="AGPL-3.0"></a>
</p>

<p align="center">
  <a href="#-quick-start">Quick start</a> ·
  <a href="#-your-first-build">First build</a> ·
  <a href="docs/guide.md">Guide</a> ·
  <a href="#-troubleshooting">Troubleshooting</a> ·
  <a href="https://github.com/jmxsmith2-hash/cxscale/discussions">Discussions</a>
</p>

<p align="center">
  <img src="docs/images/photos/vader.jpg" height="260" alt="A mini figure printed at 3.24x, holding its lightsaber, with its cape">
  <img src="docs/images/photos/car-side.jpg" height="260" alt="A racing car printed with CXscale: curved lime mudguards over a black wheel">
  <img src="docs/images/photos/lightsaber.jpg" height="260" alt="The lightsaber at 3.24x: a gray hilt with its clip and a red blade">
</p>
<p align="center"><sub>Printed on a Bambu Lab P2S, straight from CXscale's plates. The torso's print is filament too, not a sticker or
paint.</sub></p>

---

If you scale a brick part up 3x and print it, it won't fit. Your printer squeezes holes and fattens studs by a
fraction of a millimeter, and that fraction doesn't grow with the scale. CXscale scales every part exactly,
then adds back the clearance your printer needs on each joint: the studs, tubes, pin and axle holes, gear teeth,
clips and ball sockets.

Pick a set, choose a scale, press **Build**. You get print-ready plates, one color per plate, that open straight
in Bambu Studio (or any slicer that reads 3MF). It's free and everything runs on your own computer.

<p align="center">
  <img src="docs/images/build.gif" width="760" alt="The example Porsche 911 Turbo going together step by step in CXscale's 3D view, at 3.24x: 200 × 497 × 145 mm">
</p>
<p align="center"><sub>The example set at 3.24x in CXscale's 3D view, step by step: 168 pieces, 19 plates, about 2.6 kg of
filament.</sub></p>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/model-dark.png">
  <img src="docs/images/model-light.png" alt="The CXscale window: the sets, and the Porsche built in 3D at 3.24x, with the scale, the building step and things to put beside it">
</picture>

## ✨ What it does

- 🧱 **Every LDraw part, any scale.** 1x to 10x in steps of 0.5, plus 3.24x. That's about 10,600 shapes,
  printed and stickered parts included.
- 🎯 **Fit that's tuned to your printer.** Choose a clearance from -0.3 mm (a press fit) to 0.3 mm (loose), and
  give any part of a brick its own number if it likes it different: studs, tubes, inside walls, pin and axle holes,
  gear teeth, clips, bars and bar holes, a hand's grip, wheel pins, a mini figure's joints. A printable **fit test** finds the
  one your printer likes, and it is used for every build after that.
- 🖨️ **Plates ready to print.** Each plate holds one color, so there are no filament changes. Every part
  stands the best way up. Parts too big for the bed go on the diagonal or are cut into pinned pieces. Projects
  use your Bambu Lab printer's own presets.
- 🎨 **Prints and stickers painted on**, one color per filament, merged to fit your AMS when needed.
- 📖 **Print in building order.** Plates by color, in step order, or a file for each step: print step 1, build
  it, print step 2. The steps come from a model file, or are read from the set's instruction PDFs.
- ✅ **Print tracking.** Check plates off as they finish, reprint just the pieces that failed, and split the
  remaining plates between several printers.
- 🧑 **Mini figures at any scale**, with faces and torsos painted on from a photo, smooth arms and hands, and capes
  printed flat in TPU.
- ✨ **Extras**: your own logo engraved on every stud, and a shelf display of a 2x4 brick from 1x to 10x.

## 🚀 Quick start

### On Windows: the installer

Download **CXscale-Setup-*version*.exe** from the
[latest release](https://github.com/jmxsmith2-hash/cxscale/releases/latest) and run it. It brings its own Python,
so there is nothing else to install first. It installs for you alone, with no administrator rights, and adds
CXscale to the Start menu and the desktop. The first time CXscale opens, its **Get started** page downloads the
LDraw parts library and Blender for you.

> [!NOTE]
> The installer isn't code-signed, so the first time you run it Windows may say **Windows protected your PC**.
> Press **More info**, then **Run anyway**. To remove CXscale, use **Settings → Apps**. Your sets and builds are
> kept in `%USERPROFILE%\.cxscale`, so a new version or an uninstall leaves them as they are.

The rest of this section runs CXscale from its source instead, on Windows, macOS or Linux.

### What you need

| | |
| --- | --- |
| **Python 3.11+** | From [python.org](https://www.python.org/downloads/), Homebrew or your package manager. |
| **Blender 4.0+** | Free, from [blender.org](https://www.blender.org/download/). CXscale uses it to repair LDraw's meshes. The setup script can install it for you with winget (Windows) or Homebrew (Mac), and on Windows and Linux CXscale can download it into its own folder (`cxscale setup --blender`, or **Download Blender for me** in the window), with nothing installed on the system. |
| **The LDraw parts library** | The setup script downloads it for you. If you have BrickLink Studio, its `ldraw` folder is found automatically. |
| **A 3D printer** | Bambu Lab printers get ready-made projects. Any slicer can open the 3MF files. |

### 1. Get CXscale

```bash
git clone https://github.com/jmxsmith2-hash/cxscale.git
cd cxscale
```

No git? Use **Code → Download ZIP** on GitHub and unzip it anywhere.

### 2. Run the setup

| Windows | macOS / Linux |
| --- | --- |
| Double-click **`setup.bat`** | Run **`./setup.sh`** in a terminal |

The setup script:

1. offers to download the LDraw library, and fetches it in the background while the rest installs,
2. installs CXscale into its own `.venv` folder (your system Python is left alone; with
   [uv](https://docs.astral.sh/uv/) installed, it's used, and the install is several times quicker),
3. adds a **CXscale** shortcut: on the desktop on Windows, in `~/Applications` on a Mac, in the apps menu on Linux,
4. checks for Blender, and gets it if you say yes: with winget (Windows) or Homebrew (Mac), or downloaded into
   CXscale's own folder (Windows and Linux, no administrator needed),
5. offers to open CXscale.

Each step asks before it does anything. Press **Enter** to say yes. Run `./setup.sh --yes` (or `setup.bat -Yes`)
to say yes to everything, and run the script again any time something was missing.

### 3. Open it

Use the shortcut, or `CXscale.bat` / `./CXscale.sh`. CXscale opens in a window of its own (or in your browser).
The first time, it opens on **Get started**: if LDraw or Blender is still missing, a button there gets it
(**Download both** gets the two side by side), and **Take the tour** shows you round. The **System** panel at the
foot of the sidebar goes green as each is found.

> [!TIP]
> You don't have to wait for anything: a set only repairs the parts it uses, the first time it builds them. To get
> the slow Blender step out of the way for every part, press **Make the solids now** on the **Parts library**
> page (or run `cxscale setup --solids`). For the whole library that takes two to four days on a laptop and about
> 40 GB of disk. It runs in the background, can be paused, and picks up where it left off.

## 🧱 Your first build

1. **Tell it your printer.** On the **Printer** page, pick yours (or type in its bed), and how many colors its AMS
   holds. Plates are packed for that bed. Until you do, CXscale plans for a Bambu Lab P2S (256 mm bed).
2. **Add a set.** To start, add the example: a 1974 Porsche 911 Turbo, built (68 different parts, 168 pieces,
   70 building steps): **+ Add a set → Add the example set** (or `cxscale example`). New to CXscale? **Learn → Take
   the tour** walks you around the window on it, step by step. You can add any set by its number
   by typing it and pressing **Make plates** (no account or key; the parts lists are
   [Rebrickable](https://rebrickable.com/)'s), or from a BrickLink Studio, LDraw or CSV file.
   If LDraw's library has a built model of your set, **Find its model** gets it for you.
3. **Choose a scale.** Under the slider you can see what that scale means: at 2x a stud is 9.6 mm across and a
   2x4 brick is 32 × 64 mm. The brick beside it is the real size next to a 1x one.

   <img src="docs/images/scale.gif" width="640" alt="Dragging the scale slider from 1x to 10x: the stud, spacing and brick sizes update, and the 3D brick grows next to a 1x one">

4. **Choose a clearance.** **Normal (0.2 mm)** is a good place to start. To tune it, see
   [Getting a good fit](#-getting-a-good-fit).
5. **Press Build this set.** You get the pieces, grams, hours and plates, and a warning for any part that LDraw
   doesn't have or that won't fit your bed. The first build of a set takes a few minutes while Blender repairs its
   parts (each only once, ever); after that, builds take seconds to a minute.

   <picture>
     <source media="(prefers-color-scheme: dark)" srcset="docs/images/results-dark.png">
     <img src="docs/images/results-light.png" width="640" alt="The Porsche built at 3.24x: 69 of 69 parts, 169 pieces, about 2,616 g and 80 hours on 19 plates, one color to a plate">
   </picture>

6. **Print.** Press **Open in Bambu Studio** next to a plate, or **Open plates folder** and load the files into
   your own slicer.

<p align="center">
  <img src="docs/images/photos/car-front.jpg" height="280" alt="The racing car printed, from the front">
  <img src="docs/images/photos/car-top.jpg" height="280" alt="The racing car from above">
</p>
<p align="center"><sub>A racing car (set 30434), printed at 2x and at 3x.</sub></p>

You can do the same from a terminal:

```bash
cxscale example                            # or: cxscale import examples/75895-1.mpd --id 75895-1
cxscale build 75895-1 --scale 3.24 --clearance normal
```

> [!NOTE]
> `cxscale` lives in `.venv`. Activate it first (`source .venv/bin/activate`, or `.venv\Scripts\activate`
> on Windows), or call it by its full path (`.venv/bin/cxscale`).

## 🎯 Getting a good fit

Every printer is a little different, so spend ten minutes on this before a big print:

1. **Fit test.** On a set's page, the **Test prints** card has **Make a fit test**: each joint at several
   clearances, side by side and numbered. Print it, try them, and press the number that fits best. Every build at
   that scale then uses it on this printer.
2. **Test-fit print.** In the same card: a small check print at the clearance you chose, with a pin, an axle, studs
   and a tube, a clip and a ball socket. Print it before a big job.

Too tight? Go up a step (Snug → Tight → Easy → Normal → Loose). Parts falling apart? Go down a step. If only one kind
of joint is off (say the studs, or the pins), give just that one its own number under **More fit settings**. You can
choose a different clearance for each scale. Below zero are press fits, for printers that print holes a little big:
they're under **Press fits**.

The 3MF files turn on Bambu Studio's **precise Z height** and **precise outer walls**, so parts print closer to
their size. Print your fit test with those on (as the files have them) and the clearance it picks matches.

## 📦 What you get

```
~/.cxscale/builds/75895-1/3.24x-normal/
├── plates/
│   ├── red.3mf               ← every red piece, packed onto plates, ready to print
│   ├── yellow.3mf
│   ├── all_colors.3mf       ← the whole set in one Bambu Studio project
│   └── plates.txt            ← what's on each plate: "128 of 128 pieces on 9 plates"
├── red/ yellow/ …            ← one 3MF per part, quantity in the name (…_x12.3mf)
├── minifigures/                 ← the set's mini figure parts, on their own plates
├── instructions/index.html   ← step-by-step pictures (sets made from a model file)
└── manifest.json             ← sizes, clearances, totals and every warning
```

## ⌨️ Command line

Everything you can do in the window also works from a terminal. Add `--json` to any command for machine-readable
output.

```bash
cxscale                                    # open the window
cxscale doctor                             # is everything found?
cxscale sets                               # your sets
cxscale example                            # add the example set (a Porsche 911 Turbo) to try things on
cxscale fetch 42115-1                      # add a set by number (parts from Rebrickable, no key)
cxscale import model.ldr --id my-model     # add a set from .ldr, .mpd, .io, .csv or a BrickLink .xml
cxscale build 42115-1 --scale 3            # build it
cxscale build 42115-1 --scale 3 --draft    # quicker, smaller build for a test print
cxscale fit-test --scale 3                 # print the joints at several clearances
cxscale fit-test --scale 3 --pick 2        # number 2 fit best: use it from now on
cxscale progress 42115-1 --scale 3 --done 1 2   # plates 1 and 2 are printed
cxscale clean                              # how much space builds take (--drafts, --keep N to free it)
cxscale backup                             # your sets, printers and progress in one .zip
cxscale stop                               # quit CXscale and anything it's running
```

All the commands are in the [guide](docs/guide.md#the-command-line).

## 🩺 Troubleshooting

| Problem | Fix |
| --- | --- |
| **"Python 3.11 or newer is needed"** | Install it from [python.org](https://www.python.org/downloads/) (or `brew install python` / your package manager), then run the setup again. |
| **"Could not make .venv"** (Debian/Ubuntu) | `sudo apt install python3-venv`, then run `./setup.sh` again. |
| **LDraw: NOT FOUND** | Run `cxscale setup`, or press **Download the LDraw library** on the **Parts library** page. A download that was cut off carries on from where it stopped. Is your library somewhere else? Set `LDRAW_DIR`. |
| **Blender: NOT FOUND** | Install Blender 4.0 or newer and press **Check again**, or (Windows and Linux) press **Download Blender for me** / run `cxscale setup --blender`. If it's in an unusual place, set `BLENDER` to the program's path. |
| **The first build is slow** | That's Blender repairing each part (a few seconds each), and it only happens once per part, for every scale after. `cxscale setup --solids` does it for the whole library ahead of time: two to four days and about 40 GB. |
| **"port 8765 is busy"** | CXscale is already running, maybe in the background. Open the shortcut again, or run `cxscale stop` first. |
| **Parts too tight or too loose** | Print a [fit test](#-getting-a-good-fit) and pick the number that fits best. |
| **A newer Studio `.io` won't open** | In Studio, export the model as `.ldr` and import that instead. |

`cxscale doctor` shows what CXscale can find. Settings are in `~/.cxscale/settings.json`.

## 📚 Docs

| | |
| --- | --- |
| [**Guide**](docs/guide.md) | Every page, button and command, what a build writes, and which joints get clearance |
| [**Sets**](docs/sets.md) | Plates, colors, building steps, tracking a print, choosing clearances, importing |
| [**Mini figures**](docs/minifigures.md) | Making a mini figure, painting it from photos, adding your own hair and accessories |
| [**Development**](docs/development.md) | How the code is laid out, the part pipeline, and running the tests |
| [**Changelog**](CHANGELOG.md) | What's new in each version |

## 🛠️ Contributing

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev,typing]"                      # typing: a numpy mypy reads in seconds, not half an hour
ruff check src tests && mypy src && pytest -q -n auto   # no Blender or LDraw needed
```

See [CONTRIBUTING.md](CONTRIBUTING.md), and [docs/development.md](docs/development.md) for the real-library tests
and how the code fits together. Everyone is welcome: see the [code of conduct](CODE_OF_CONDUCT.md).

- **Printed something?** Show it in [Discussions](https://github.com/jmxsmith2-hash/cxscale/discussions), with the
  scale and clearance you used.
- **A part that came out wrong or doesn't fit?** [Open an issue](https://github.com/jmxsmith2-hash/cxscale/issues/new/choose):
  the form asks for what helps.
- **A security problem?** Report it privately: see [SECURITY.md](SECURITY.md).

## License and credits

CXscale is free software under the **GNU Affero General Public License v3.0 or later** ([LICENSE](LICENSE)).

CXscale is an independent project. It is not affiliated with, sponsored or endorsed by the LEGO Group or any other
toy maker; LEGO® is a trademark of the LEGO Group. Brick shapes, colors and part numbers come from the community
libraries below.

| What | From | License |
| --- | --- | --- |
| Every part's shape | The [LDraw.org Parts Library](https://library.ldraw.org), downloaded by the setup (not bundled) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The files CXscale makes are built from these parts, so each 3MF says so in its `LicenseTerms`. Credit LDraw.org if you share them. |
| The example model, `examples/75895-1.mpd` | LDraw.org's [Official Model Repository](https://library.ldraw.org/omr/sets/1118), modeled by Magnus Forsberg | [CC BY 2.0](https://creativecommons.org/licenses/by/2.0/) (the file says so in its `!LICENSE` line) |
| Bambu Lab printer presets and start G-code | [Bambu Studio](https://github.com/bambulab/BambuStudio)'s printer profiles (`scripts/bambu_printers.py`) | AGPL-3.0 |
| The 3D views | [three.js](https://threejs.org) (`app/static/vendor`) | MIT |
| The window's type | [Outfit](https://github.com/Outfitio/Outfit-Fonts) and [Figtree](https://github.com/erikdkennedy/figtree) (`app/static/fonts`) | SIL Open Font License 1.1 |
| Sets by number | [Rebrickable](https://rebrickable.com/downloads/)'s published parts lists (or its API, with your own key) | Free with Rebrickable named as the source; [its terms](https://rebrickable.com/terms/) |
| Repairing meshes | [Blender](https://www.blender.org), installed separately and run as a program | GPL-3.0 |
