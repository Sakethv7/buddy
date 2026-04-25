"""
Pokémon sprite renderer — pure Python, no external tools needed.

Uses the ▀ half-block trick:
  foreground color = top pixel
  background color = bottom pixel
  → each terminal character represents a 1×2 pixel block
  → double the vertical resolution of plain block art

Sprites downloaded from PokéAPI and cached in ~/.buddy/sprites/.
"""
import urllib.request
from pathlib import Path
from typing import Optional

SPRITE_BASE = "https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon"
CACHE_DIR   = Path.home() / ".buddy" / "sprites"

RST = "\033[0m"


def sprite_id(number: str) -> int:
    """'#0448' → 448"""
    digits = number.lstrip("#").lstrip("0") or "0"
    return int(digits)


def _fetch(number: str) -> Optional[Path]:
    sid  = sprite_id(number)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = CACHE_DIR / f"{sid}.png"
    if not path.exists():
        try:
            urllib.request.urlretrieve(f"{SPRITE_BASE}/{sid}.png", path)
        except Exception:
            return None
    return path


def _fg(r: int, g: int, b: int) -> str:
    return f"\033[38;2;{r};{g};{b}m"

def _bg(r: int, g: int, b: int) -> str:
    return f"\033[48;2;{r};{g};{b}m"


def render(number: str, width: int = 22) -> Optional[str]:
    """
    Return a coloured ▀-art string for the sprite, or None if unavailable.
    Output is `width` chars wide and `width//2` lines tall.
    Requires Pillow.
    """
    path = _fetch(number)
    if not path:
        return None
    try:
        from PIL import Image
        img = Image.open(path).convert("RGBA")

        # Resize to width × (width) pixels; the ▀ trick halves line count
        px_h = width      # pixels tall before ▀ compression
        img  = img.resize((width, px_h), Image.NEAREST)

        lines = []
        for y in range(0, px_h, 2):
            line = ""
            for x in range(width):
                r1, g1, b1, a1 = img.getpixel((x, y))
                r2, g2, b2, a2 = img.getpixel((x, y + 1)) if y + 1 < px_h else (0, 0, 0, 0)

                t = a1 < 64   # top pixel transparent?
                b_ = a2 < 64  # bottom pixel transparent?

                if t and b_:
                    line += " "                          # both transparent → space
                elif t:
                    line += f"\033[49m{_fg(r2,g2,b2)}▄{RST}"  # only bottom
                elif b_:
                    line += f"\033[49m{_fg(r1,g1,b1)}▀{RST}"  # only top
                else:
                    line += f"{_fg(r1,g1,b1)}{_bg(r2,g2,b2)}▀{RST}"  # both
            lines.append(line)
        return "\n".join(lines)

    except Exception:
        return None


def prefetch_all(companions: dict) -> None:
    """Warm the sprite cache for all companions (silent, best-effort)."""
    for c in companions.values():
        _fetch(c.get("number", ""))
