"""Color names and codes. LDraw and Rebrickable agree on the common colors; a code that is not in the table is "unknown"."""

from __future__ import annotations

UNKNOWN = "unknown"
# a build printed in any color (``SetDef.any_color``): every piece is this one filament, whatever is loaded. Not
# in ``HEX`` (no part is this color, and it is no color to pick): it is drawn as ``unknown`` is.
ANY = "any-color"

# name -> hex: Rebrickable's color for each (checked against its colors.csv, 2026-11-28). LDraw's LDConfig.ldr
# gives the same colors slightly different values. These color the window's pictures and a 3MF's filament slots;
# the printer prints with whatever filament you load.
HEX: dict[str, str] = {
    "black": "#05131D",
    "blue": "#0055BF",
    "green": "#237841",
    "dark-turquoise": "#008F9B",
    "red": "#C91A09",
    "dark-pink": "#C870A0",
    "brown": "#583927",
    "light-gray": "#9BA19D",
    "dark-gray": "#6D6E5C",
    "light-blue": "#B4D2E3",
    "bright-green": "#4B9F4A",
    "light-turquoise": "#55A5AF",
    "salmon": "#F2705E",
    "pink": "#FC97AC",
    "yellow": "#F2CD37",
    "white": "#FFFFFF",
    "light-green": "#C2DAB8",
    "light-yellow": "#FBE696",
    "tan": "#E4CD9E",
    "light-violet": "#C9CAE2",
    "purple": "#81007B",
    "orange": "#FE8A18",
    "magenta": "#923978",
    "lime": "#BBE90B",
    "dark-tan": "#958A73",
    "bright-pink": "#E4ADC8",
    "medium-lavender": "#AC78BA",
    "lavender": "#E1D5ED",
    "trans-dark-blue": "#0020A0",
    "trans-green": "#84B68D",
    "trans-bright-green": "#D9E4A7",
    "trans-red": "#C91A09",
    "trans-dark-pink": "#DF6695",
    "trans-neon-orange": "#FF800D",
    "trans-very-light-blue": "#C1DFF0",
    "trans-black": "#635F52",
    "trans-medium-blue": "#559AB7",
    "trans-neon-green": "#F8F184",
    "trans-light-blue": "#AEEFEC",
    "trans-light-purple": "#96709F",
    "trans-yellow": "#F5CD2F",
    "trans-clear": "#FCFCFC",
    "trans-purple": "#A5A5CB",
    "trans-neon-yellow": "#DAB000",
    "trans-orange": "#F08F1C",
    "very-light-orange": "#F3CF9B",
    "reddish-brown": "#582A12",
    "light-bluish-gray": "#A0A5A9",
    "dark-bluish-gray": "#6C6E68",
    "medium-blue": "#5A93DB",
    "medium-green": "#73DCA1",
    "light-pink": "#FECCCF",
    "light-nougat": "#F6D7B3",
    "metallic-silver": "#A5A9B4",
    "metallic-gold": "#DBAC34",
    "medium-nougat": "#AA7D55",
    "dark-purple": "#3F3691",
    "dark-flesh": "#7C503A",
    "blue-violet": "#4C61DB",
    "nougat": "#D09168",
    "violet": "#4354A3",
    "medium-violet": "#6874CA",
    "medium-lime": "#C7D23C",
    "aqua": "#B3D7D1",
    "light-lime": "#D9E4A7",
    "light-orange": "#F9BA61",
    "pearl-light-gray": "#9CA3A8",
    "pearl-dark-gray": "#575857",
    "very-light-bluish-gray": "#E6E3E0",
    "flat-silver": "#898788",
    "pearl-white": "#F2F3F2",
    "bright-light-orange": "#F8BB3D",
    "bright-light-blue": "#9FC3E9",
    "rust": "#B31004",
    "bright-light-yellow": "#FFF03A",
    "sky-blue": "#7DBFDD",
    "rubber-black": "#212121",
    "dark-blue": "#0A3463",
    "dark-green": "#184632",
    "pearl-gold": "#AA7F2E",
    "dark-brown": "#352100",
    "dark-red": "#720E0F",
    "dark-azure": "#078BC9",
    "medium-azure": "#36AEBF",
    "light-aqua": "#ADC3C0",
    "yellowish-green": "#DFEEA5",
    "sand-red": "#D67572",
    "medium-dark-pink": "#F785B1",
    "earth-orange": "#FA9C1C",
    "sand-green": "#A0BCAC",
    "sand-blue": "#6074A1",
    "clay-brown": "#B67B50",
    "medium-orange": "#FFA70B",
    "dark-orange": "#A95500",
    "very-light-gray": "#E6E3DA",
    UNKNOWN: "#9BA19D",
}

# LDraw color code -> name (checked against LDConfig.ldr, 2026-11-28). Rebrickable numbers its solid colors
# the same way, but some transparent ones differ (its 41 is Trans-Light Blue, LDraw's Trans-Medium Blue), so a
# set from Rebrickable is read by the LDraw code it gives for each color.
BY_CODE: dict[int, str] = {
    0: "black", 1: "blue", 2: "green", 3: "dark-turquoise", 4: "red", 5: "dark-pink", 6: "brown",
    7: "light-gray", 8: "dark-gray", 9: "light-blue", 10: "bright-green", 11: "light-turquoise", 12: "salmon",
    13: "pink", 14: "yellow", 15: "white", 17: "light-green", 18: "light-yellow", 19: "tan", 20: "light-violet",
    22: "purple", 25: "orange", 26: "magenta", 27: "lime", 28: "dark-tan", 29: "bright-pink",
    30: "medium-lavender", 31: "lavender", 33: "trans-dark-blue", 34: "trans-green", 35: "trans-bright-green",
    36: "trans-red", 37: "trans-dark-pink", 38: "trans-neon-orange", 39: "trans-very-light-blue",
    40: "trans-black", 41: "trans-medium-blue", 42: "trans-neon-green", 43: "trans-light-blue",
    44: "trans-light-purple", 46: "trans-yellow", 47: "trans-clear", 52: "trans-purple",
    54: "trans-neon-yellow", 57: "trans-orange", 68: "very-light-orange", 70: "reddish-brown",
    71: "light-bluish-gray", 72: "dark-bluish-gray", 73: "medium-blue", 74: "medium-green", 77: "light-pink",
    78: "light-nougat", 80: "metallic-silver", 82: "metallic-gold", 84: "medium-nougat", 85: "dark-purple",
    86: "dark-flesh", 89: "blue-violet", 92: "nougat", 110: "violet", 112: "medium-violet", 115: "medium-lime",
    118: "aqua", 120: "light-lime", 125: "light-orange", 135: "pearl-light-gray", 148: "pearl-dark-gray",
    151: "very-light-bluish-gray", 179: "flat-silver", 183: "pearl-white", 191: "bright-light-orange",
    212: "bright-light-blue", 216: "rust", 226: "bright-light-yellow", 232: "sky-blue", 256: "rubber-black",
    272: "dark-blue", 288: "dark-green", 297: "pearl-gold", 308: "dark-brown", 320: "dark-red",
    321: "dark-azure", 322: "medium-azure", 323: "light-aqua", 326: "yellowish-green", 335: "sand-red",
    351: "medium-dark-pink", 366: "earth-orange", 378: "sand-green", 379: "sand-blue", 450: "clay-brown",
    462: "medium-orange", 484: "dark-orange", 503: "very-light-gray",
}


# BrickLink's own color numbers -> name (checked against its color guide, 2026-11-28). BrickLink numbers its colors differently from LDraw and Rebrickable
# (BrickLink's 11 is black, LDraw's 11 light turquoise), so a BrickLink wanted list's numbers are read with this.
# A number that is not here (a chrome, glitter, speckle or glow color LDraw's table doesn't have) is "unknown".
BY_BRICKLINK: dict[int, str] = {
    1: "white", 2: "tan", 3: "yellow", 4: "orange", 5: "red", 6: "green", 7: "blue", 8: "brown",
    9: "light-gray", 10: "dark-gray", 11: "black", 12: "trans-clear", 13: "trans-black", 14: "trans-dark-blue",
    15: "trans-light-blue", 16: "trans-neon-green", 17: "trans-red", 18: "trans-neon-orange", 19: "trans-yellow",
    20: "trans-green", 23: "pink", 24: "purple", 25: "salmon", 27: "rust", 28: "nougat", 29: "earth-orange",
    31: "medium-orange", 32: "light-orange", 33: "light-yellow", 34: "lime", 35: "light-lime", 36: "bright-green",
    37: "medium-green", 38: "light-green", 39: "dark-turquoise", 40: "light-turquoise", 41: "aqua",
    42: "medium-blue", 43: "violet", 44: "light-violet", 47: "dark-pink", 48: "sand-green",
    49: "very-light-gray", 50: "trans-dark-pink", 51: "trans-purple", 55: "sand-blue", 56: "light-pink",
    58: "sand-red", 59: "dark-red", 62: "light-blue", 63: "dark-blue", 65: "metallic-gold",
    66: "pearl-light-gray", 67: "metallic-silver", 68: "dark-orange", 69: "dark-tan", 71: "magenta",
    73: "medium-violet", 74: "trans-medium-blue", 76: "medium-lime", 77: "pearl-dark-gray", 80: "dark-green",
    83: "pearl-white", 85: "dark-bluish-gray", 86: "light-bluish-gray", 87: "sky-blue", 88: "reddish-brown",
    89: "dark-purple", 90: "light-nougat", 94: "medium-dark-pink", 95: "flat-silver", 96: "very-light-orange",
    97: "blue-violet", 98: "trans-orange", 99: "very-light-bluish-gray", 103: "bright-light-yellow",
    104: "bright-pink", 105: "bright-light-blue", 106: "clay-brown", 108: "trans-bright-green",
    110: "bright-light-orange", 114: "trans-light-purple", 115: "pearl-gold", 120: "dark-brown",
    121: "trans-neon-yellow", 150: "medium-nougat", 152: "light-aqua", 153: "dark-azure", 154: "lavender",
    156: "medium-azure", 157: "medium-lavender", 158: "yellowish-green",
}


# other names parts lists use for a color of ours: one LDraw and Rebrickable name after a toy theme, and LEGO's own
# names (as LEGO's Pick a Brick and its instructions give them) where they differ from LDraw's
ALIASES: dict[str, str] = {
    "fabuland-brown": "clay-brown",
    "bright-red": "red", "bright-blue": "blue", "bright-yellow": "yellow", "bright-orange": "orange",
    "dark-green": "dark-green", "earth-green": "dark-green", "earth-blue": "dark-blue",
    "medium-stone-gray": "light-bluish-gray", "dark-stone-gray": "dark-bluish-gray", "gray": "light-gray",
    "brick-yellow": "tan", "sand-yellow": "dark-tan", "bright-yellowish-green": "lime",
    "bright-reddish-violet": "magenta", "bright-purple": "dark-pink", "light-purple": "bright-pink",
    "medium-lilac": "dark-purple", "warm-gold": "pearl-gold", "silver-metallic": "flat-silver",
    "flame-yellowish-orange": "bright-light-orange", "cool-yellow": "bright-light-yellow",
    "medium-azur": "medium-azure", "dark-azur": "dark-azure", "light-royal-blue": "bright-light-blue",
    "spring-yellowish-green": "yellowish-green", "bright-bluish-green": "dark-turquoise",
    "new-dark-red": "dark-red", "light-flesh": "light-nougat", "flesh": "nougat",
    "trans-clear": "trans-clear", "transparent": "trans-clear", "trans-blue": "trans-dark-blue",
    "trans-fluorescent-reddish-orange": "trans-neon-orange", "trans-fluorescent-green": "trans-neon-green",
    "trans-bright-orange": "trans-orange", "trans-brown": "trans-black", "trans-bright-green": "trans-bright-green",
    # LDraw's and Rebrickable's newer names, and BrickLink's, for the same color
    "light-brown": "dark-flesh", "royal-blue": "blue-violet", "medium-bluish-violet": "medium-violet",
    "rose-pink": "light-pink", "spud-orange": "light-orange", "pearl-silver": "flat-silver",
    "trans-bright-reddish-lilac": "trans-light-purple",
}


def of_code(code: int) -> tuple[str, str] | None:
    """(name, hex) of an LDraw color code: one from the table, or a color given directly (``0x2RRGGBB``)."""
    name = BY_CODE.get(code)
    if name in HEX:
        return name, HEX[name]
    if 0x2000000 <= code <= 0x2FFFFFF:
        rgb = f"{code & 0xFFFFFF:06X}"
        return f"rgb-{rgb.lower()}", f"#{rgb}"
    return None


def slug(name: str) -> str:
    return "-".join("".join(ch.lower() if ch.isalnum() else " " for ch in name).split()) or UNKNOWN


def normalize(color: str | int | None) -> str:
    """A color as one of our names: from a name (any case), or a color id; else ``unknown``."""
    if color is None or color == "":
        return UNKNOWN
    text = str(color).strip()
    if text.lstrip("-").isdigit():
        return BY_CODE.get(int(text), UNKNOWN)
    if text[:3].lower() in ("0x2", "0x3") and len(text) == 9:         # an LDraw color given directly: the nearest
        try:
            return nearest(f"#{text[3:]}", trans=text[2] == "3")
        except ValueError:
            return UNKNOWN
    s = slug(text).replace("grey", "gray")     # British spellings too: grey, light-bluish-grey
    if s == ANY:
        return ANY
    for long, short in (("transparent-", "trans-"), ("tr-", "trans-")):
        if s.startswith(long):
            s = short + s[len(long):]
    if s in HEX:
        return s
    s = ALIASES.get(s, s)
    return s if s in HEX else UNKNOWN


def renamed(name: str) -> str:
    """A color name as CXscale spells it now. Sets, builds and settings saved before it spelled colors the American
    way say ``light-bluish-grey``: that is read as ``light-bluish-gray``. Any other name comes back as it is."""
    new = name.replace("grey", "gray")
    return new if new != name and new in HEX else name


def nearest(hex_: str, trans: bool = False) -> str:
    """The color of ours nearest ``#RRGGBB`` (a transparent one when ``trans``; else a plain one)."""
    rgb = [int(hex_.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)]
    best, gap = UNKNOWN, float("inf")
    for name, h in HEX.items():
        if name == UNKNOWN or name.startswith("trans-") != trans or name.startswith(("metallic", "pearl", "chrome")):
            continue
        c = [int(h[i:i + 2], 16) for i in (1, 3, 5)]
        d = sum((a - b) ** 2 for a, b in zip(rgb, c, strict=True))
        if d < gap:
            best, gap = name, d
    return best


def of_bricklink(color: str | int | None) -> str:
    """A color from a BrickLink wanted list: BrickLink's own number, or a name; else ``unknown``."""
    text = "" if color is None else str(color).strip()
    if text.isdigit():
        return BY_BRICKLINK.get(int(text), UNKNOWN)
    return normalize(text)


def hex_of(name: str) -> str:
    return HEX.get(name, HEX[UNKNOWN])
