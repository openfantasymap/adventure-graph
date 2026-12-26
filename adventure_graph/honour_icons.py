"""The honour icons: a small, fixed set of medal icons for honours (the ``honour`` kind, MODEL.md §2.1).

Original drawings made for this project and dedicated to the public domain (CC0 1.0): simple
strokes on a medal, self-contained SVG with fixed colours, so a badge shows the same in a wallet,
on a light page and on a dark one. An honour names its icon by key (``data.icon``); a tool that
shows honours draws ``svg(key)`` or serves it. AOTM's API carries a copy of this file
(core/honour_icons.py) and serves them at ``/api/honour-icons/<key>.svg``.

    python -m adventure_graph.honour_icons web/icons/honours    # writes <key>.svg for each
"""

from __future__ import annotations

import sys
from pathlib import Path

# key -> (English name, Italian name, the glyph: SVG elements in a 24 x 24 box, stroked)
ICONS: dict[str, tuple[str, str, str]] = {
    "laurel": ("Laurel", "Alloro",
               '<g><path d="M12 21C7.5 19.5 4.5 15 5 8"/>'
               '<path d="M5.8 15.6c-1.6.2-2.8-.5-3.2-1.6 1.6-.2 2.8.5 3.2 1.6zM5 12.2c-1.5-.3-2.4-1.3-2.5-2.5 1.5.3 2.4 1.3 2.5 2.5z'
               'M5.1 8.6c-1.1-.8-1.5-2-1.2-3.1 1.1.8 1.5 2 1.2 3.1zM7.6 18.6c-.2-1.5.4-2.6 1.5-3.1.2 1.5-.4 2.6-1.5 3.1z"/></g>'
               '<g transform="matrix(-1 0 0 1 24 0)"><path d="M12 21C7.5 19.5 4.5 15 5 8"/>'
               '<path d="M5.8 15.6c-1.6.2-2.8-.5-3.2-1.6 1.6-.2 2.8.5 3.2 1.6zM5 12.2c-1.5-.3-2.4-1.3-2.5-2.5 1.5.3 2.4 1.3 2.5 2.5z'
               'M5.1 8.6c-1.1-.8-1.5-2-1.2-3.1 1.1.8 1.5 2 1.2 3.1zM7.6 18.6c-.2-1.5.4-2.6 1.5-3.1.2 1.5-.4 2.6-1.5 3.1z"/></g>'),
    "star": ("Star", "Stella",
             '<path d="M12 3.5l2.5 5.4 5.9.7-4.4 4 1.2 5.9L12 16.6l-5.2 2.9 1.2-5.9-4.4-4 5.9-.7z"/>'),
    "shield": ("Shield", "Scudo",
               '<path d="M12 3l7 3v5c0 5-3.5 8.5-7 10-3.5-1.5-7-5-7-10V6z"/><path d="M12 7v10M8.5 11.5h7"/>'),
    "key": ("Key", "Chiave",
            '<circle cx="8" cy="8.5" r="3.6"/><path d="M10.6 11.1 19.5 20M15.4 15.9l2-2M17.6 18.1l1.7-1.7"/>'),
    "lantern": ("Lantern", "Lanterna",
                '<path d="M10 4.5a2 2 0 0 1 4 0"/><path d="M8.5 7h7l-.5 10h-6z"/><path d="M8 17h8l-1 3H9z"/>'
                '<path d="M12 9.5c1.6 1.4 1.6 3.4 0 4.6-1.6-1.2-1.6-3.2 0-4.6z"/>'),
    "quill": ("Quill", "Penna",
              '<path d="M19.5 3.5C12.5 5 8.5 10 6.5 18"/><path d="M19.5 3.5C18 10 14 14.5 8 16.2"/>'
              '<path d="M6.5 18 5 21.5M11 11.5l3-1"/>'),
    "boot": ("Boot", "Stivale",
             '<path d="M8 3.5h6V12l4.8 2.6c1.4.8 1.7 1.8 1.7 3.4v1H7.5V3.5z"/><path d="M6.5 21h15M8 8h6"/>'),
    "candle": ("Candle", "Candela",
               '<path d="M9.5 10.5h5V20h-5z"/><path d="M12 3.5c2 2.3 2 4.5 0 5.8-2-1.3-2-3.5 0-5.8z"/><path d="M6.5 20.5h11"/>'),
    "compass": ("Compass", "Bussola",
                '<circle cx="12" cy="12" r="8.5"/><path d="M12 6.2l2.4 5.8-2.4 5.8-2.4-5.8z"/><path d="M12 2.5v1.5M12 20v1.5M2.5 12H4M20 12h1.5"/>'),
    "crown": ("Crown", "Corona",
              '<path d="M4 17 5 7.5l4.5 4.5L12 5l2.5 7L19 7.5 20 17z"/><path d="M4 20.5h16"/>'),
    "heart": ("Heart", "Cuore",
              '<path d="M12 20C5.5 15.5 3.5 12 3.5 9 3.5 6 5.7 4 8.2 4c1.8 0 3.1 1 3.8 2.3C12.7 5 14 4 15.8 4 18.3 4 20.5 6 20.5 9c0 3-2 6.5-8.5 11z"/>'),
    "eye": ("Eye", "Occhio",
            '<path d="M2.5 12C5 7.3 8.4 5 12 5s7 2.3 9.5 7c-2.5 4.7-5.9 7-9.5 7s-7-2.3-9.5-7z"/><circle cx="12" cy="12" r="3"/>'),
}
DEFAULT = "laurel"

GOLD, RIM, PAPER, INK = "#e3b94f", "#6e520c", "#fff8e8", "#3a2e12"


def keys() -> list[str]:
    return list(ICONS)


def names(key: str) -> dict[str, str]:
    en, it, _ = ICONS[key]
    return {"en": en, "it": it}


def svg(key: str) -> str:
    """The icon as a standalone SVG (64 x 64): the glyph on a gold medal."""
    en, _, glyph = ICONS[key]
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64" role="img" '
        f'aria-label="{en}"><title>{en}</title>'
        f'<circle cx="32" cy="32" r="30" fill="{GOLD}" stroke="{RIM}" stroke-width="2"/>'
        f'<circle cx="32" cy="32" r="24.5" fill="{PAPER}" stroke="{RIM}" stroke-width="1.5"/>'
        f'<g transform="translate(15.5 15.5) scale(1.375)" fill="none" stroke="{INK}" stroke-width="1.5" '
        f'stroke-linecap="round" stroke-linejoin="round">{glyph}</g></svg>\n'
    )


def write(out: Path) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for k in ICONS:
        p = out / f"{k}.svg"
        p.write_text(svg(k), encoding="utf-8")
        written.append(p)
    return written


if __name__ == "__main__":  # pragma: no cover
    for p in write(Path(sys.argv[1] if len(sys.argv) > 1 else "web/icons/honours")):
        print(p)
