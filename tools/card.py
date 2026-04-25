"""
Pokédex-style card renderer.
Layout matches the reference: border, rarity/type header, art, name, flavor, stats.
"""
import sys
import textwrap
from tools.sprites import render as render_sprite

# Card dimensions
CARD_W = 46   # total width including borders
INNER  = CARD_W - 2  # 44

# ANSI
RST    = "\033[0m"
BOLD   = "\033[1m"
DIM    = "\033[2m"
ITALIC = "\033[3m"
YEL    = "\033[93m"   # yellow  — borders + rarity stars
CYN    = "\033[96m"   # cyan    — art + type
WHT    = "\033[97m"   # white   — name
GRN    = "\033[92m"   # green   — stat bars (filled)
MAG    = "\033[95m"   # magenta — unused / accent


def _b(top: bool) -> str:
    tl, tr = ("┌", "┐") if top else ("└", "┘")
    return f"{DIM}{YEL}{tl}{'─' * INNER}{tr}{RST}"


def _blank() -> str:
    return f"{DIM}{YEL}│{RST}{' ' * INNER}{DIM}{YEL}│{RST}"


def _row(plain: str, colored: str) -> str:
    """
    plain  — exactly INNER chars (used only for length check/fallback)
    colored — same content with ANSI codes injected
    """
    plain = plain[:INNER].ljust(INNER)   # safety clamp
    return f"{DIM}{YEL}│{RST}{colored}{DIM}{YEL}│{RST}"


def _center(text: str, width: int = INNER) -> str:
    """Center plain text in given width."""
    return text.center(width)


def render_card(companion: dict, stats) -> None:
    """Print a full Pokédex card for a companion + today's stat card."""
    rarity = companion.get("rarity", "★  COMMON")
    types  = companion["types"]
    name   = companion["name"]
    number = companion["number"]
    flavor = companion["flavor"]
    art    = companion.get("art", "  ( ? )  \n").rstrip("\n")

    print()
    print(_b(top=True))

    # ── rarity (left) + type (right) ─────────────────────────────────────────
    rar_plain = f" {rarity}"
    typ_plain = f"{types} "
    gap = INNER - len(rar_plain) - len(typ_plain)
    gap = max(gap, 1)
    plain   = (rar_plain + " " * gap + typ_plain)[:INNER].ljust(INNER)
    colored = f" {YEL}{rarity}{RST}{' ' * gap}{CYN}{types}{RST} "
    print(_row(plain, colored))

    print(_blank())

    # ── sprite (chafa pixel art) or ASCII fallback ───────────────────────────
    SPRITE_W = 22
    sprite   = render_sprite(number, width=SPRITE_W)
    if sprite:
        lpad = (INNER - SPRITE_W) // 2
        rpad = INNER - SPRITE_W - lpad
        for line in sprite.splitlines():
            sys.stdout.write(
                f"{DIM}{YEL}│{RST}{' ' * lpad}{line}{' ' * rpad}{DIM}{YEL}│{RST}\n"
            )
    else:
        for line in art.splitlines():
            plain   = _center(line)
            colored = f"{CYN}{plain}{RST}"
            print(_row(plain, colored))

    print(_blank())

    # ── name (left) + number (right) ─────────────────────────────────────────
    n_plain  = f" {name}"
    nm_plain = f"{number} "
    gap = INNER - len(n_plain) - len(nm_plain)
    gap = max(gap, 1)
    plain   = (n_plain + " " * gap + nm_plain)[:INNER].ljust(INNER)
    colored = f" {BOLD}{WHT}{name}{RST}{' ' * gap}{DIM}{number}{RST} "
    print(_row(plain, colored))

    print(_blank())

    # ── flavor text (wrapped, italic) ─────────────────────────────────────────
    max_fw  = INNER - 4
    wrapped = textwrap.wrap(f'"{flavor}"', max_fw)
    for fline in wrapped:
        plain   = f"  {fline}".ljust(INNER)
        colored = f"  {ITALIC}{DIM}{fline}{RST}" + " " * (INNER - 2 - len(fline))
        print(_row(plain, colored))

    print(_blank())

    # ── stats ─────────────────────────────────────────────────────────────────
    stat_data = [
        ("DEBUGGING", stats.debugging),
        ("PATIENCE",  stats.patience),
        ("WISDOM",    stats.wisdom),
        ("SNARK",     stats.snark),
        ("CHAOS",     stats.chaos),
    ]
    for stat_name, val in stat_data:
        filled  = val // 10
        empty   = 10 - filled
        bar_str = "█" * filled + "░" * empty
        val_str = str(val)
        content = f"  {stat_name:<10} {bar_str}  {val_str}"
        plain   = content.ljust(INNER)
        colored = (f"  {DIM}{stat_name:<10}{RST} "
                   f"{GRN}{'█' * filled}{DIM}{'░' * empty}{RST}"
                   f"  {YEL}{val_str}{RST}"
                   + " " * (INNER - len(content)))
        print(_row(plain, colored))

    print(_blank())
    print(_b(top=False))
    print()
