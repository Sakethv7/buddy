"""
Personality quiz to find your main Buddy companion.
Randomly samples 5 from a larger pool each run → different experience every time.
"""
import random

BOLD = "\033[1m"; DIM = "\033[2m"; RESET = "\033[0m"
Y = "\033[93m"; C = "\033[96m"; G = "\033[92m"; M = "\033[95m"
R = "\033[91m"; W = "\033[97m"

# Pool of 12 questions — 5 are randomly picked each run
QUESTION_POOL = [
    {
        "q": "You hit a wall on a hard problem. What do you actually do?",
        "options": [
            ("Brute force it until something breaks",                   {"Infernape": 3, "Charizard": 2}),
            ("Sketch the whole system and find the real cause",         {"Lucario": 3, "Mewtwo": 2}),
            ("Try something completely sideways",                       {"Greninja": 3, "Sceptile": 2}),
            ("Search docs and ask around until it clicks",              {"Espeon": 3, "Pikachu": 2}),
        ],
    },
    {
        "q": "Pick your ideal coding session:",
        "options": [
            ("Deep focus — one hard thing, done right",                 {"Lucario": 3, "Mewtwo": 2}),
            ("Fast loops — ship, break, fix, repeat",                   {"Pikachu": 3, "Greninja": 2}),
            ("Wild experiments — half might fail and that's fine",      {"Sceptile": 3, "Charizard": 2}),
            ("Slow warmup then a full blaze once locked in",            {"Infernape": 3, "Espeon": 2}),
        ],
    },
    {
        "q": "How do teammates usually describe you?",
        "options": [
            ("Reliable — always shows up, never drops the ball",        {"Pikachu": 3, "Lucario": 2}),
            ("Intense — once committed, nothing stops you",             {"Infernape": 3, "Charizard": 2}),
            ("Creative — you see angles nobody else does",              {"Greninja": 3, "Sceptile": 2}),
            ("Calm and sharp — you think three moves ahead",            {"Mewtwo": 3, "Espeon": 2}),
        ],
    },
    {
        "q": "Which achievement fits you best?",
        "options": [
            ("Shipped the thing everyone said was impossible",          {"Sceptile": 3, "Infernape": 2}),
            ("Built a system still running cleanly years later",        {"Lucario": 3, "Mewtwo": 2}),
            ("Solved it faster than anyone expected",                   {"Greninja": 3, "Pikachu": 2}),
            ("Understood something deeply that stumped everyone else",  {"Mewtwo": 3, "Espeon": 2}),
        ],
    },
    {
        "q": "What matters most when you build something?",
        "options": [
            ("Elegance — the solution should feel inevitable",          {"Lucario": 3, "Espeon": 2}),
            ("Speed — working now beats perfect later",                 {"Greninja": 3, "Pikachu": 2}),
            ("Resilience — it should survive the worst inputs",         {"Infernape": 3, "Sceptile": 2}),
            ("Power — when it scales, it should dominate",              {"Charizard": 3, "Mewtwo": 2}),
        ],
    },
    {
        "q": "Your debugging style:",
        "options": [
            ("Add logs everywhere, trace every step",                   {"Infernape": 3, "Pikachu": 2}),
            ("Read the error, form a hypothesis, test once",            {"Lucario": 3, "Mewtwo": 2}),
            ("Rubber duck it — talk through the problem out loud",      {"Espeon": 3, "Greninja": 2}),
            ("Delete stuff until it works, then add back",              {"Charizard": 3, "Sceptile": 2}),
        ],
    },
    {
        "q": "Someone drops a huge urgent task on you mid-sprint. You:",
        "options": [
            ("Drop everything, handle it right now",                    {"Infernape": 3, "Charizard": 2}),
            ("Triage it calmly, slot it in where it fits",              {"Lucario": 3, "Espeon": 2}),
            ("Finish your current thing first, then tackle it",         {"Pikachu": 3, "Sceptile": 2}),
            ("Reroute around it creatively",                            {"Greninja": 3, "Mewtwo": 2}),
        ],
    },
    {
        "q": "Your relationship with documentation:",
        "options": [
            ("Write it as you go — future you will thank present you",  {"Lucario": 3, "Espeon": 2}),
            ("Ship first, document when people ask",                    {"Greninja": 3, "Charizard": 2}),
            ("Only the interesting edge cases deserve docs",            {"Mewtwo": 3, "Sceptile": 2}),
            ("The code IS the documentation if it's clean enough",     {"Pikachu": 3, "Infernape": 2}),
        ],
    },
    {
        "q": "A project keeps failing. How long do you keep going?",
        "options": [
            ("Until it works — I don't quit",                          {"Infernape": 3, "Sceptile": 2}),
            ("Until I understand WHY it's failing",                    {"Mewtwo": 3, "Lucario": 2}),
            ("Until I find a fundamentally different approach",        {"Greninja": 3, "Espeon": 2}),
            ("Cut losses early, redirect the energy",                  {"Charizard": 3, "Pikachu": 2}),
        ],
    },
    {
        "q": "Pick the vibe that matches how you feel on your best days:",
        "options": [
            ("Unstoppable — everything just clicks",                   {"Infernape": 3, "Charizard": 2}),
            ("Clear — you see exactly what needs to happen",           {"Lucario": 3, "Mewtwo": 2}),
            ("Fluid — moving fast without friction",                   {"Greninja": 3, "Pikachu": 2}),
            ("Curious — every problem feels like a puzzle",            {"Espeon": 3, "Sceptile": 2}),
        ],
    },
    {
        "q": "How do you handle a codebase you've never seen before?",
        "options": [
            ("Find the entry point and trace the flow top-down",       {"Lucario": 3, "Espeon": 2}),
            ("Run it, break it, learn from what explodes",             {"Charizard": 3, "Infernape": 2}),
            ("Search for the one file that explains everything",       {"Mewtwo": 3, "Greninja": 2}),
            ("Ask someone, get the tour, then explore",                {"Pikachu": 3, "Sceptile": 2}),
        ],
    },
    {
        "q": "Your honest relationship with deadlines:",
        "options": [
            ("Pressure activates me — I do my best work under fire",   {"Infernape": 3, "Charizard": 2}),
            ("I hit them by planning — no surprises",                  {"Lucario": 3, "Pikachu": 2}),
            ("I negotiate them — a bad deadline produces bad work",    {"Mewtwo": 3, "Espeon": 2}),
            ("I treat them as targets, not walls",                     {"Greninja": 3, "Sceptile": 2}),
        ],
    },
]


def _print_companion_card(c) -> None:
    """Print a full reveal card using the Pokédex card renderer."""
    from tools.card import render_card
    from persona import roll_stats
    from companions import _companion_to_dict
    render_card(_companion_to_dict(c), roll_stats())


def _ask_choice(question: dict, index: int) -> dict:
    """Display one question, get one or more answers. Returns merged score dict."""
    print(f"\n  {BOLD}{Y}Q{index}){RESET} {question['q']}\n")
    for i, (text, _) in enumerate(question["options"], 1):
        print(f"    {DIM}[{i}]{RESET}  {text}")
    print(f"  {DIM}(pick one or more, e.g. 1  or  1,3){RESET}")
    while True:
        raw = input(f"\n  {G}→{RESET} ").strip().replace(" ", ",")
        picks = [p.strip() for p in raw.split(",") if p.strip() in ("1","2","3","4")]
        if not picks:
            print(f"  {DIM}Enter one or more of 1–4, e.g. 2  or  1,3{RESET}")
            continue
        merged: dict = {}
        for p in picks:
            for name, pts in question["options"][int(p) - 1][1].items():
                # Primary pick = full points, extra picks = half points
                weight = 1.0 if p == picks[0] else 0.5
                merged[name] = merged.get(name, 0) + pts * weight
        return merged


def run_quiz(all_companions: list) -> str:
    """
    Run personality quiz, return the chosen companion name.
    all_companions: list of Companion objects (the chat pool).
    """
    from companions import get_companion_obj

    print(f"\n{Y}{'━' * 46}{RESET}")
    print(f"  {BOLD}🔍  Who is your Buddy?{RESET}")
    print(f"  {DIM}5 questions. No wrong answers.{RESET}")
    print(f"{Y}{'━' * 46}{RESET}")

    questions = random.sample(QUESTION_POOL, 5)   # different 5 every run
    scores: dict = {}
    for i, q in enumerate(questions, 1):
        result = _ask_choice(q, i)
        for name, pts in result.items():
            scores[name] = scores.get(name, 0.0) + pts

    # Rank all chat companions by score
    ranked = sorted(all_companions, key=lambda c: scores.get(c.name, 0), reverse=True)

    print(f"\n{Y}{'━' * 46}{RESET}")
    print(f"  {BOLD}Analysing your aura...{RESET}")
    print(f"{Y}{'━' * 46}{RESET}")

    # Show top 3 scores for fun
    print(f"\n  {DIM}Score breakdown:{RESET}")
    for c in ranked[:4]:
        pts = scores.get(c.name, 0.0)
        bar_len = int(pts)
        bar = "█" * bar_len + "░" * max(0, 15 - bar_len)
        print(f"  {c.emoji}  {c.name:<12}  {DIM}{bar}  {pts:.1f}pts{RESET}")

    idx = 0
    while True:
        pick = ranked[idx % len(ranked)]
        _print_companion_card(pick)

        answer = input(f"  {G}Keep {pick.name} as your main buddy? [Y/n/next]{RESET}  ").strip().lower()
        if answer in ("", "y", "yes"):
            return pick.name
        if answer in ("n", "no"):
            print(f"\n  {DIM}No problem — nothing saved. Run buddy --meet again anytime.{RESET}\n")
            return None             # caller must handle None = no change
        if answer in ("next", "skip", "s"):
            idx += 1
            print(f"  {DIM}Showing next best match...{RESET}")
            continue
        print(f"  {DIM}y / n / next{RESET}")
