"""
Pokédex companion system.
Each mode has its own companion. Chat companion can be set via --meet quiz.
"""
import hashlib
import random
from dataclasses import dataclass

from tools.memory import load as mem_load, save as mem_save


@dataclass
class Companion:
    name: str
    number: str
    types: str
    emoji: str
    flavor: str
    art: str          # ASCII art, ~5 lines
    rarity: str = "★★  RARE"


# ── ASCII art ─────────────────────────────────────────────────────────────────

ART = {
    "Pikachu": (            # pointy ears, round cheeks, lightning bolt tail
        "  /\\    /\\  \n"
        " /  \\  /  \\ \n"
        "( o    o  ) \n"
        "(   <->   ) \n"
        " \\_|  |_/  \n"
        "   /    \\   \n"
    ),
    "Lucario": (            # ear spikes, snout, chest aura spike
        "  |\\    /|  \n"
        "  | \\  / |  \n"
        " ( o    o ) \n"
        "  | /\\/\\ |  \n"
        "   \\|  |/   \n"
        "   /|  |\\   \n"
    ),
    "Infernape": (          # flame crown, monkey face
        "  \\~~~~~~/  \n"
        "  | fire  |  \n"
        "  (^ .  ^)  \n"
        "  |  <>  |  \n"
        "   \\    /   \n"
        "   /|  |\\   \n"
    ),
    "Charizard": (          # dragon head, wings, fire tail
        "    /\\  />  \n"
        "  _(oo) \\/  \n"
        " ( <||> )   \n"
        "  \\    /    \n"
        "  /\\  /\\    \n"
        " /  \\/  \\~  \n"
    ),
    "Greninja": (           # frog face, tongue-scarf, ninja
        "  /~~~~~\\   \n"
        " (>     <)  \n"
        " ( ~~~~~ )  \n"
        "  \\_____/   \n"
        "  /|   |\\   \n"
        " ~~~~~~~~~~~\n"
    ),
    "Sceptile": (           # lizard, leaf blades on arms
        "  ~~\\|/~~   \n"
        "  (o   o)   \n"
        "  [>---<]   \n"
        "   |   |    \n"
        "  /|   |\\   \n"
        " ~ |   | ~  \n"
    ),
    "Espeon": (             # cat, forehead gem, forked tail
        "  /\\     /\\ \n"
        " (  .   .  )\n"
        "  \\  (*)  / \n"
        "   )     (  \n"
        "   ~     ~  \n"
        "  (       ) \n"
    ),
    "Mewtwo": (             # large dome head, narrow body, long tail
        " ,-------,  \n"
        "( o     o ) \n"
        " \\  ~v~  /  \n"
        "  (     )   \n"
        "   |   |    \n"
        "   ~-|-~    \n"
    ),
    "Alakazam": (           # pointed head, spoons, mustache
        "   /\\  /\\   \n"
        "  /  \\/  \\  \n"
        " ( o    o ) \n"
        "  \\ ==== /  \n"
        "  //    \\\\  \n"
        " //      \\\\ \n"
    ),
    "Rotom": (              # electric ghost, plasma body
        "  .~~~~~~.  \n"
        " ( o    o ) \n"
        "  \\  vv  /  \n"
        "   \\||||/   \n"
        "   ~~~~~~   \n"
        "  --------  \n"
    ),
}


# ── companion pool ────────────────────────────────────────────────────────────

RARITY = {
    "Pikachu":   "★★   RARE",
    "Greninja":  "★★★  EPIC",
    "Infernape": "★★   RARE",
    "Sceptile":  "★★   RARE",
    "Charizard": "★★★  EPIC",
    "Lucario":   "★★★  EPIC",
    "Espeon":    "★★   RARE",
    "Mewtwo":    "★★★★ LEGENDARY",
    "Alakazam":  "★★   RARE",
    "Rotom":     "★    COMMON",
}

def _make(name, number, types, emoji, flavor):
    return Companion(name, number, types, emoji, flavor,
                     ART.get(name, "  ( ? )  \n"),
                     RARITY.get(name, "★★   RARE"))


COMPANIONS = {
    "chat": [
        _make("Pikachu",   "#0025", "Electric",        "⚡", "The ultimate partner. Beats legendaries on raw loyalty."),
    ],
    "plan": [
        _make("Lucario",   "#0448", "Fighting / Steel","🔵", "Reads the aura of every architecture before you draw a box."),
        _make("Alakazam",  "#0065", "Psychic",         "🥄", "IQ 5000. Still asks Socratic questions."),
    ],
    "debug": [
        _make("Infernape", "#0392", "Fire / Fighting", "🔥", "Blaze activates when things get hard. Finds the root cause."),
        _make("Rotom",     "#0479", "Electric / Ghost","👻", "Haunts your stack traces. Loves a good error log."),
    ],
    "review": [
        _make("Charizard", "#0006", "Fire / Flying",   "🐉", "Defeated Elite Four members. Your code won't scare it."),
    ],
    "solve": [
        _make("Sceptile",  "#0254", "Grass",           "🌿", "Took down Tobias's Darkrai. If it's 'unsolvable', that's its cue."),
    ],
    "pair": [
        _make("Greninja",  "#0658", "Water / Dark",    "💧", "Ash-Greninja: becomes one with its trainer. Pair programming incarnate."),
    ],
    "fetch": [
        _make("Espeon",    "#0196", "Psychic",         "🔮", "Senses what you need before you finish asking."),
    ],
    "fallback": [
        _make("Mewtwo",    "#0150", "Psychic",         "🌀", "Engineered to be the strongest. Reserved for when all else fails."),
    ],
}

WEIGHTS = {
    "Pikachu": 6, "Greninja": 4, "Infernape": 5, "Sceptile": 5,
    "Charizard": 5, "Lucario": 6, "Espeon": 4, "Mewtwo": 3,
}


def _pick(pool: list, seed_str: str) -> Companion:
    weights = [WEIGHTS.get(c.name, 1) for c in pool]
    return random.Random(seed_str).choices(pool, weights=weights, k=1)[0]


def _seed(owner: str, mode: str) -> str:
    return hashlib.md5(f"{owner}:{mode}:v3".encode()).hexdigest()


# ── public API ────────────────────────────────────────────────────────────────

def get_companions() -> dict:
    data = mem_load()
    if "companions" not in data:
        data["companions"] = _assign("Saketh")
        mem_save(data)
        _print_first_run(data["companions"])
    return data["companions"]


def _assign(owner: str) -> dict:
    assigned = {}
    for mode in ["chat", "plan", "debug", "review", "solve", "pair", "fetch"]:
        c = _pick(COMPANIONS[mode], _seed(owner, mode))
        assigned[mode] = _companion_to_dict(c)
    assigned["fallback"] = _companion_to_dict(COMPANIONS["fallback"][0])
    return assigned


def _companion_to_dict(c: Companion) -> dict:
    return {"name": c.name, "number": c.number, "types": c.types,
            "emoji": c.emoji, "flavor": c.flavor, "art": c.art,
            "rarity": c.rarity}


def get_companion_obj(name: str) -> Companion:
    """Look up a Companion dataclass by name across all pools."""
    for pool in COMPANIONS.values():
        for c in pool:
            if c.name == name:
                return c
    return COMPANIONS["fallback"][0]


def set_chat_companion(name: str) -> None:
    """Overwrite the chat companion (used after --meet quiz)."""
    data = mem_load()
    if "companions" not in data:
        data["companions"] = _assign("Saketh")
    c = get_companion_obj(name)
    data["companions"]["chat"] = _companion_to_dict(c)
    mem_save(data)


def companion_for_mode(mode: str, is_fallback: bool = False) -> dict:
    companions = get_companions()
    if is_fallback:
        return companions["fallback"]
    return companions.get(mode, companions["chat"])


def companion_header(c: dict) -> str:
    return f"{c['emoji']}  {c['name']}  {c['number']}"


def all_chat_companions() -> list:
    """Return all Companion objects available for chat/main buddy."""
    return COMPANIONS["chat"]


def _print_first_run(companions: dict) -> None:
    BOLD = "\033[1m"; DIM = "\033[2m"; RESET = "\033[0m"
    Y = "\033[93m"; C = "\033[96m"; G = "\033[92m"; M = "\033[95m"; R = "\033[91m"
    line = f"{DIM}{'━' * 50}{RESET}"

    rows = [
        ("💬  chat  ", "chat",     C),
        ("🧠  plan  ", "plan",     M),
        ("🔥  debug ", "debug",    R),
        ("🐉  review", "review",   R),
        ("🌿  solve ", "solve",    G),
        ("💧  pair  ", "pair",     C),
        ("🔮  fetch ", "fetch",    Y),
        ("🌀  fallbk", "fallback", DIM),
    ]

    print(f"\n{Y}✨  First encounter — your companions have been chosen!{RESET}")
    print(line)
    for label, key, color in rows:
        c = companions[key]
        print(f"  {label}  →  {BOLD}{color}{c['name']}{RESET}  "
              f"{DIM}{c['number']}  {c['types']}{RESET}")
    print(line)
    for _, key, _ in rows:
        c = companions[key]
        print(f"  {DIM}{c['name']:12} \"{c['flavor']}\"{RESET}")
    print(line)
    print(f"  {G}Try it:{RESET}  buddy \"hey who are you?\"")
    print(f"  {G}Meet your main buddy:{RESET}  buddy --meet\n")
