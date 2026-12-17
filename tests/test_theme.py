"""The window's theme: dark as the system says, or set to light or dark. The dark colours are written twice in
app.css (for the system's dark, and for the window set to dark): they must stay the same."""

import re
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "src" / "cxscale" / "app" / "static"


def _vars(block: str) -> dict[str, str]:
    return dict(re.findall(r"(--[\w-]+):\s*([^;]+);", block))


def test_the_dark_colours_are_the_same_for_the_system_and_for_the_button():
    css = (STATIC / "app.css").read_text(encoding="utf-8")
    system = re.search(r'@media \(prefers-color-scheme: dark\) \{\s*:root:not\(\[data-theme="light"\]\) \{(.*?)\n  \}\n\}',
                       css, re.S)
    chosen = re.search(r':root\[data-theme="dark"\] \{(.*?)\n\}', css, re.S)
    assert system and chosen
    a, b = _vars(system.group(1)), _vars(chosen.group(1))
    assert len(a) > 30 and a == b
    light = _vars(re.search(r":root \{(.*?)\n\}", css, re.S).group(1))
    assert set(a) <= set(light)          # every colour dark changes has a light one


def test_every_page_sets_the_theme_before_it_draws():
    for page in ("index.html", "minifigure.html"):
        head = (STATIC / page).read_text(encoding="utf-8").split("</head>")[0]
        assert 'localStorage.getItem("cxscale.theme")' in head, page
