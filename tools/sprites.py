"""
Pokémon sprite renderer — pure Python, no external tools needed.

Uses the ▀ half-block trick:
  foreground color = top pixel
  background color = bottom pixel
  → each terminal character represents a 1×2 pixel block
  → double the vertical resolution of plain block art

Sprites downloaded from PokéAPI and cached in ~/.buddy/sprites-home/.
"""
import urllib.request
from pathlib import Path
from typing import Optional

SPRITE_BASE = "https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon/other/home"
CACHE_DIR   = Path.home() / ".buddy" / "sprites-home"

RST = "\033[0m"


def sprite_id(number: str) -> int:
    """'#0448' → 448"""
    digits = number.lstrip("#").lstrip("0") or "0"
    return int(digits)


def _fetch(number: str) -> Optional[Path]:
    sid  = sprite_id(number)
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
    except Exception:
        return None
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
        img = _portrait_crop(img, Image)

        # Resize to width × (width) pixels; the ▀ trick halves line count
        px_h = width      # pixels tall before ▀ compression
        resample = getattr(Image, "Resampling", Image).LANCZOS
        img  = img.resize((width, px_h), resample)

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


def _portrait_crop(img, image_module):
    """Crop transparent padding and bias toward the face/upper body for icon use."""
    alpha = img.getchannel("A")
    bbox = alpha.getbbox()
    if not bbox:
        return img

    cropped = img.crop(bbox)
    w, h = cropped.size
    portrait_h = min(h, max(w, int(h * 0.72)))
    cropped = cropped.crop((0, 0, w, portrait_h))

    side = max(cropped.size)
    square = image_module.new("RGBA", (side, side), (0, 0, 0, 0))
    x = (side - cropped.width) // 2
    y = max(0, (side - cropped.height) // 3)
    square.paste(cropped, (x, y), cropped)
    return square


def prefetch_all(companions: dict) -> None:
    """Warm the sprite cache for all companions (silent, best-effort)."""
    for c in companions.values():
        _fetch(c.get("number", ""))
