"""``cxscale tour``: a walk through CXscale in the terminal, a step at a time, as many times as you like.

Each step says what one part of CXscale does, in plain words, and the commands for it. It looks at this computer as
it goes (are LDraw and Blender found? is the example set there?) and, at a terminal, offers to add the example set.
Nothing else is changed: building is left to you, with the command to do it. Enter goes on, b goes back, q stops;
``cxscale tour 5`` starts at step 5. Without a terminal (piped to a file, say) every step is printed at once.
"""

from __future__ import annotations

import argparse
import sys
import textwrap
from collections.abc import Callable

from cxscale.core import firstrun, report
from cxscale.core import settings as settings_mod
from cxscale.core.paths import home

EXAMPLE = "75895-1"
WIDTH = 92


def _have_example() -> bool:
    from cxscale.sets import store

    return any(s.id == EXAMPLE for s in store.list_sets())


def _ready() -> list[str]:
    """Whether LDraw and Blender are found here, and the command for what isn't."""
    st = settings_mod.load()
    ld, bl = settings_mod.ldraw_dir(st), settings_mod.blender_path(st)
    lines = [f"  LDraw:   {'found, ' + str(report.tidy(ld)) if ld else 'not found yet. cxscale setup downloads it.'}"]
    if bl:
        lines.append(f"  Blender: found, {report.tidy(bl)}")
    elif firstrun.portable_blender():
        lines.append("  Blender: not found yet. cxscale setup --blender downloads it into CXscale's folder.")
    else:
        lines.append("  Blender: not found yet. Install it from https://www.blender.org/download/, then run cxscale setup.")
    lines.append("  " + ("Both are there: you can build." if ld and bl else "Building needs both; everything else works now."))
    return lines


def _example_now(ask: Callable[[str], str] | None) -> list[str]:
    """At a terminal, add the example set if it isn't there and you say yes."""
    if _have_example():
        return [f"  The example ({EXAMPLE}) is already one of your sets."]
    if ask is None:
        return []                   # (cxscale example is listed under the step)
    if ask("  Add the example set now? [Y/n] ").strip().lower() in ("", "y", "yes"):
        from cxscale.sets import example

        s, _, _ = example.add_example()
        return [f"  Added {s.id}: {s.name}, {len(s.parts)} different parts, {len(s.steps)} building steps."]
    return ["  Not added. cxscale example adds it whenever you like."]


# (title, what it is, the commands for it with what each does, something to look at or do here)
STEPS: list[tuple[str, str, list[tuple[str, str]], Callable[..., list[str]] | None]] = [
    ("What CXscale does",
     "CXscale prints a brick set at any size from 1x to 10x. It takes each part's shape from the free LDraw library, "
     "repairs it once in Blender, makes it at your scale with a little clearance where parts meet (so they still "
     "push together), and packs the pieces onto plates, one colour to a plate, as 3MF files for your slicer.",
     [], None),
    ("Is everything ready?",
     "Two free things do the heavy lifting: LDraw (the shape of every part) and Blender (which repairs each shape "
     "once). Here is what CXscale finds on this computer:",
     [("cxscale doctor", "check again, any time"), ("cxscale setup", "download LDraw and find Blender")],
     lambda ask: _ready()),
    ("A set to try",
     f"The example set ships with CXscale: a 1974 Porsche 911 Turbo ({EXAMPLE}) with its 70 building steps. No set "
     "number, key or file needed. Your own sets come by their number from Rebrickable (a free key), or from a model "
     "file.",
     [("cxscale example", "add the example"), ("cxscale fetch 42115-1 --key YOUR_KEY", "a set by its number"),
      ("cxscale import model.ldr --id my-model", "a set from a model file (.ldr, .mpd, Studio .io or a .csv)")],
     _example_now),
    ("What's in a set",
     "A set is its parts list: each part's number, colour and how many. Parts LDraw doesn't have are named, so you "
     "can swap them for one it has.",
     [("cxscale sets", "your sets"), (f"cxscale parts {EXAMPLE}", "its parts, with LDraw's names"),
      (f"cxscale parts {EXAMPLE} --missing", "only what LDraw lacks")], None),
    ("How big",
     "The scale is how many times bigger than the real brick: at 2x every part is twice as long, wide and tall. That "
     "takes about eight times the filament, so the time and grams climb fast. 2x is a good first print.",
     [(f"cxscale fit {EXAMPLE} --scale 3", "does every part fit your printer's bed at 3x?"),
      ("cxscale printer --bed 256x256x256", "tell CXscale your printer's bed, in mm")], None),
    ("Clearance and a fit test",
     "Clearance is the tiny gap added where parts meet, per wall. Normal (0.2 mm) suits most printers. A fit test "
     "prints each joint at several clearances, numbered: keep the number that fits best, and every build at that "
     "scale uses it.",
     [("cxscale fit-test --scale 2", "make a fit test at 2x"), ("cxscale fit-test --scale 2 --pick 3", "keep number 3"),
      ("cxscale scales", "every scale and clearance there is")], None),
    ("Build it",
     "A build makes every part and packs the plates. The first time, Blender repairs each part: a few minutes for "
     "the example. After that, parts are reused, so a new scale or clearance takes seconds to a minute.",
     [(f"cxscale build {EXAMPLE} --scale 2", "build at 2x, the set's clearance"),
      (f"cxscale build {EXAMPLE} --scale 2 --draft", "a quicker draft, for a test print"),
      (f"cxscale builds {EXAMPLE}", "the builds it has, with grams and hours")],
     lambda ask: [_wrap(f"Files go in {report.tidy(home() / 'builds')}, a folder per set and build: plates/ "
                        "for your slicer, instructions/ for building.")]),
    ("Print and keep track",
     "Open the plates in your slicer and print them one at a time. Tell CXscale which are done, and it says what "
     "is left, what's next and how much filament that takes.",
     [(f"cxscale progress {EXAMPLE} --done 1 2", "plates 1 and 2 are printed"),
      (f"cxscale progress {EXAMPLE}", "what's done and what's left"),
      (f"cxscale progress {EXAMPLE} --failed 3001", "a piece came out wrong: put it on the reprint list")], None),
    ("Where to go next",
     "cxscale on its own opens the window, which has all of this and more: a tour over the real thing (its Learn "
     "page), a 3D view of each set, and help beside every hard word.",
     [("cxscale", "open the window"), ("cxscale help", "every command, in groups"),
      ("cxscale help build", "one command's options"), ("cxscale tour", "this tour again")], None),
]


def _wrap(text: str, indent: str = "  ") -> str:
    return textwrap.fill(text, WIDTH, initial_indent=indent, subsequent_indent=indent)


def _step(i: int, ask: Callable[[str], str] | None) -> str:
    title, text, commands, extra = STEPS[i]
    out = [f"\n{i + 1} of {len(STEPS)}. {title}", _wrap(text)]
    if extra:
        out.extend(extra(ask))
    if commands:
        pad = max(len(c) for c, _ in commands) + 2
        out.append("")
        out.extend(f"  {c:<{pad}}{what}" if len(c) < 44 else f"  {c}\n  {'':<{min(pad, 44)}}{what}"
                   for c, what in commands)
    return "\n".join(out)


def run(start: int = 1, ask: Callable[[str], str] | None = None, say: Callable[[str], None] = print) -> int:
    """Go through the steps from ``start`` (1 is the first). With ``ask`` (a terminal's input), wait after each:
    Enter goes on, b goes back, q stops. Returns the step it stopped at (0 when it ran to the end)."""
    i = max(0, min(len(STEPS) - 1, start - 1))
    while 0 <= i < len(STEPS):
        say(_step(i, ask))
        if ask is None:
            i += 1
            continue
        if i == len(STEPS) - 1:
            say("\nThat's the tour. cxscale tour takes it again; cxscale tour 5 starts at step 5.")
            return 0
        try:
            got = ask(f"\n[Enter] next  [b] back  [q] stop   ({i + 1} of {len(STEPS)}) ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            got = "q"
        if got in ("q", "quit", "stop", "exit"):
            say(f"\nStopped at step {i + 1}. Pick it up with: cxscale tour {i + 1}")
            return i + 1
        i = max(0, i - 1) if got in ("b", "back") else i + 1
    return 0


def cmd_tour(args: argparse.Namespace) -> int:
    at_terminal = sys.stdin is not None and sys.stdin.isatty() and sys.stdout is not None and sys.stdout.isatty()
    run(args.step, input if at_terminal else None)
    return 0
