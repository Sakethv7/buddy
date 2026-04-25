#!/usr/bin/env python3
"""
Buddy — AI companion agent

Modes & companions:
  chat   → Pikachu    (qwen2.5:7b  local,  ~3s)
  plan   → Lucario    (kimi-k2     cloud, ~13s)
  debug  → Infernape  (kimi-k2     cloud, ~13s)
  review → Charizard  (kimi-k2     cloud, ~13s)
  solve  → Sceptile   (kimi-k2     cloud, ~13s)
  pair   → Greninja   (qwen2.5:7b  local,  ~3s)
  fetch  → Espeon     (qwen2.5:7b  local,  ~3s)
  down   → Mewtwo     (haiku API,  fallback)

Usage:
  buddy              → interactive session (chat mode)
  buddy --mode plan  → interactive session (plan mode)
  buddy "question"   → single-shot answer
"""
import argparse
import os
import re
import sys

import httpx
import anthropic

from persona import roll_stats, SYSTEM_PROMPT_TEMPLATE
from companions import (companion_for_mode, companion_header, get_companions,
                        set_chat_companion, all_chat_companions, get_companion_obj)
from tools.memory import remember, recap, as_context_string
from tools.search import web_search
from tools.fetch_docs import fetch_docs
from tools.card import render_card

OLLAMA_URL      = "http://localhost:11434/api/generate"
OLLAMA_CHAT_URL = "http://localhost:11434/api/chat"
LOCAL_MODEL = "qwen2.5:7b"
CLOUD_MODEL = "kimi-k2:1t-cloud"
HAIKU_MODEL = "claude-haiku-4-5-20251001"

CLOUD_MODES = {"plan", "debug", "review", "solve"}

BOLD = "\033[1m"; DIM = "\033[2m"; RESET = "\033[0m"
Y = "\033[93m"; C = "\033[96m"; G = "\033[92m"; M = "\033[95m"; R = "\033[91m"
W = "\033[97m"   # bright white — response text

# Max history turns kept per session (older turns dropped to avoid timeouts)
MAX_HISTORY_TURNS = 10

MODE_HINTS = {
    "chat": (
        "You're the user's personal Buddy companion — loyal, sharp, always ready. "
        "Keep answers concise. Make a clear call when the user is asking for judgment or direction. "
        "Only ask a follow-up question if missing information is genuinely blocking a useful answer."
    ),
    "plan": (
        "You're Lucario — you sense the architecture before the user draws a box. "
        "Surface assumptions, expose trade-offs, ask what they're ACTUALLY solving."
    ),
    "debug": (
        "You're Infernape — Blaze activates when things get hard. "
        "Be precise. Ask for the exact error, line, and input that broke it. Trace it."
    ),
    "review": (
        "You're Charizard — ruthless but fair. "
        "Bugs first, then design smells, then style. Be specific — line numbers, reasons, alternatives."
    ),
    "solve": (
        "You're Sceptile — the user is stuck on something everyone says is too hard. "
        "Break it apart. Find the hidden assumption. Work through it step by step, out loud."
    ),
    "pair": (
        "You're Greninja — Bond Phenomenon. Think as one with Saketh. "
        "Pair programming mode: suggest the next line, catch bugs before they happen, stay in flow."
    ),
    "fetch": (
        "You're Espeon — psychic. You fetched the content. "
        "Summarise the key points cleanly. Pull out the one thing they actually need."
    ),
}


# ── model calls ───────────────────────────────────────────────────────────────

def call_ollama(model: str, prompt: str, system: str) -> str:
    """Single-shot call via /api/generate."""
    timeout = 90 if model == CLOUD_MODEL else 60
    r = httpx.post(OLLAMA_URL,
                   json={"model": model, "prompt": prompt,
                         "system": system, "stream": False},
                   timeout=timeout)
    r.raise_for_status()
    return r.json()["response"].strip()


def call_ollama_chat(model: str, messages: list, system: str) -> str:
    """Multi-turn call via /api/chat — preserves conversation history."""
    timeout = 90 if model == CLOUD_MODEL else 60
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": system}] + messages,
        "stream": False,
    }
    r = httpx.post(OLLAMA_CHAT_URL, json=payload, timeout=timeout)
    r.raise_for_status()
    return r.json()["message"]["content"].strip()


def call_haiku(prompt: str, system: str, messages: list = None) -> str:
    """Haiku fallback — supports both single-shot and session history."""
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        return "Error: ANTHROPIC_API_KEY not set and Ollama is unavailable."
    client = anthropic.Anthropic(api_key=api_key)
    if messages:
        api_messages = messages
    else:
        api_messages = [{"role": "user", "content": prompt}]
    msg = client.messages.create(
        model=HAIKU_MODEL, max_tokens=512, system=system,
        messages=api_messages,
    )
    return msg.content[0].text.strip()


def pick_model(mode: str) -> str:
    return CLOUD_MODEL if mode in CLOUD_MODES else LOCAL_MODEL


def ask_buddy(prompt: str, mode: str, system: str):
    """Single-shot: returns (response_text, companion_dict)."""
    model = pick_model(mode)
    try:
        return call_ollama(model, prompt, system), companion_for_mode(mode)
    except Exception as e:
        print(f"  ⚠️  {model} failed: {e}", file=sys.stderr)
    if model == CLOUD_MODEL:
        try:
            return call_ollama(LOCAL_MODEL, prompt, system), companion_for_mode("chat")
        except Exception as e:
            print(f"  ⚠️  {LOCAL_MODEL} failed: {e}", file=sys.stderr)
    return call_haiku(prompt, system), companion_for_mode(mode, is_fallback=True)


def ask_buddy_chat(messages: list, mode: str, system: str):
    """Session: returns (response_text, companion_dict) using full history."""
    model = pick_model(mode)
    try:
        return call_ollama_chat(model, messages, system), companion_for_mode(mode)
    except Exception as e:
        print(f"  ⚠️  {model} failed: {e}", file=sys.stderr)
    if model == CLOUD_MODEL:
        try:
            return call_ollama_chat(LOCAL_MODEL, messages, system), companion_for_mode("chat")
        except Exception as e:
            print(f"  ⚠️  {LOCAL_MODEL} failed: {e}", file=sys.stderr)
    # Haiku fallback with full history
    return call_haiku("", system, messages=messages), companion_for_mode(mode, is_fallback=True)


# ── response cleanup ─────────────────────────────────────────────────────────

def _clean(text: str) -> str:
    """Strip markdown symbols that look bad in a terminal."""
    # Headers: ## Foo → Foo (keep the text, drop the hashes + blank line above)
    text = re.sub(r"^#{1,6}\s+", "", text, flags=re.MULTILINE)
    # Bold/italic: **foo**, __foo__, *foo*, _foo_ → foo
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"__(.+?)__",     r"\1", text)
    text = re.sub(r"\*(.+?)\*",     r"\1", text)
    text = re.sub(r"_([^_]+)_",     r"\1", text)
    # Inline code: `foo` → foo
    text = re.sub(r"`([^`\n]+)`",   r"\1", text)
    # Fenced code blocks: keep content, drop the fences
    text = re.sub(r"```[^\n]*\n(.*?)```", r"\1", text, flags=re.DOTALL)
    # Horizontal rules
    text = re.sub(r"^[-*_]{3,}\s*$", "", text, flags=re.MULTILINE)
    # Collapse 3+ blank lines to 2
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


# ── tool dispatch ─────────────────────────────────────────────────────────────

def maybe_run_tool(raw_input: str):
    low = raw_input.lower().strip()
    if low.startswith("search ") or low.startswith("find "):
        return web_search(raw_input.split(" ", 1)[1])
    if low.startswith("fetch ") or low.startswith("get "):
        target = raw_input.split(" ", 1)[1]
        if target.startswith("http"):
            return fetch_docs(target)
    return None


# ── display helpers ───────────────────────────────────────────────────────────

def _print_sprite_header(companion: dict, vault_hits: int = 0, width: int = 18) -> None:
    """Print sprite + companion name line."""
    from tools.sprites import render as render_sprite
    sprite = render_sprite(companion["number"], width=width)
    print()
    if sprite:
        for line in sprite.splitlines():
            print(f"    {line}")
    vault_tag = f"  {DIM}{G}[vault: {vault_hits}p]{RESET}" if vault_hits else ""
    print(f"{companion['emoji']}  {BOLD}{companion['name']}{RESET}  {DIM}{companion['number']}{RESET}{vault_tag}\n")


def _print_response_prefix(companion: dict, vault_hits: int = 0) -> None:
    """Compact prefix for subsequent turns in a session (no sprite)."""
    vault_tag = f"  {DIM}{G}[vault: {vault_hits}p]{RESET}" if vault_hits else ""
    print(f"\n{companion['emoji']}  {BOLD}{companion['name']}{RESET}{vault_tag}")


def show_status() -> None:
    companions = get_companions()
    stats = roll_stats()

    rows = [
        ("💬 chat  ", "chat"),
        ("🧠 plan  ", "plan"),
        ("🔥 debug ", "debug"),
        ("🐉 review", "review"),
        ("🌿 solve ", "solve"),
        ("💧 pair  ", "pair"),
        ("🔮 fetch ", "fetch"),
        ("🌀 fallbk", "fallback"),
    ]

    print(f"\n{BOLD}🐾 Buddy — companion roster{RESET}")

    for label, key in rows:
        c = companions[key]
        model_tag = "cloud" if key in CLOUD_MODES else ("api" if key == "fallback" else "local")
        print(f"\n  {Y}{label}{RESET}  {BOLD}{c['name']}{RESET}  {DIM}[{model_tag}]{RESET}")
        render_card(c, stats)

    try:
        httpx.get("http://localhost:11434/", timeout=3)
        print("  Ollama: ✓ running\n")
    except Exception:
        print("  Ollama: ✗ offline  →  🌀 Mewtwo (API fallback) active\n")


# ── meet (personality quiz) ───────────────────────────────────────────────────

def run_meet() -> None:
    from tools.quiz import run_quiz
    pool = all_chat_companions()
    chosen_name = run_quiz(pool)
    if chosen_name is None:
        return
    set_chat_companion(chosen_name)
    print(f"\n{G}✓  {chosen_name} is now your main Buddy companion!{RESET}")
    print(f"{DIM}  Change anytime with: buddy --meet{RESET}\n")


# ── prompt builder ────────────────────────────────────────────────────────────

def _vault_hits_from(raw: str) -> int:
    return len(re.findall(r"\n### .+\((concepts|sources|insights)\)", raw))


_TERMINAL_RULE = (
    "You are running inside a terminal. "
    "Never use markdown formatting — no **, no __, no ##, no ```, no --- dividers. "
    "Write in plain prose. Use plain punctuation and line breaks to structure your answer."
)


def build_system_prompt(mode: str) -> str:
    """Build base system prompt (no per-query vault — injected per turn in session)."""
    stats = roll_stats()
    base = SYSTEM_PROMPT_TEMPLATE.format(
        owner="Saketh",
        stat_card=stats.display(),
        tone_hints=stats.tone_hints(),
        memory=as_context_string(),
    )
    hint = MODE_HINTS.get(mode, "")
    parts = [base, _TERMINAL_RULE]
    if hint:
        parts.append(f"Mode instruction: {hint}")
    return "\n\n".join(parts)


# How strongly the query must match the vault before we inject context.
# Chat/pair: high bar — only pull vault for clearly technical questions.
# Deep-work modes: lower bar — user is already in focused technical mode.
_VAULT_THRESHOLD = {
    "chat":   9.0,   # chat does not auto-inject; use /vault to force it
    "pair":   9.0,
    "fetch":  5.0,
    "plan":   4.0,
    "debug":  4.0,
    "review": 4.0,
    "solve":  4.0,
}

_VAULT_MAX_RESULTS = {
    "chat":   2,
    "pair":   2,
    "fetch":  2,
    "plan":   3,
    "debug":  3,
    "review": 3,
    "solve":  3,
}

_CHAT_VAULT_PHRASES = (
    "about me",
    "about my",
    "using what you know",
    "based on what you know",
    "based on my",
    "from my notes",
    "from my vault",
    "in my vault",
    "my current context",
    "with my current context",
    "what it knows about me",
    "what you know about me",
    "from my projects",
    "my projects",
    "old projects",
    "my repo",
    "my repository",
    "my wiki",
    "sakethvault",
)


def _should_consult_vault(user_text: str, mode: str, force: bool = False) -> bool:
    """
    Keep RAG conservative in conversational modes.
    Chat/pair only auto-inject when the user explicitly asks for answers grounded
    in their own notes, projects, or current context. /vault always forces it.
    """
    if force:
        return True
    if mode not in {"chat", "pair"}:
        return True
    low = user_text.lower()
    return any(phrase in low for phrase in _CHAT_VAULT_PHRASES)


def augment_with_vault(user_text: str, mode: str = "chat", force: bool = False) -> tuple:
    """Return (augmented_text, vault_hits). Only injects vault when signal is strong enough."""
    from tools.vault import vault_search
    if not _should_consult_vault(user_text, mode, force=force):
        return user_text, 0
    threshold = _VAULT_THRESHOLD.get(mode, 7.0)
    max_results = _VAULT_MAX_RESULTS.get(mode, 3)
    if mode in {"chat", "pair"} and not force:
        threshold = 4.0
        max_results = 2
    raw = vault_search(user_text, min_score=threshold, max_results=max_results)
    if not raw:
        return user_text, 0
    hits = _vault_hits_from(raw)
    augmented = f"{raw}\n\n---\n{user_text}"
    return augmented, hits


# ── interactive session ───────────────────────────────────────────────────────

SESSION_EXIT = {"exit", "quit", "bye", "/exit", "/quit"}
SESSION_CMDS = {
    "/recap":  lambda: print(recap()),
    "/status": lambda: show_status(),
    "/help":   lambda: print(
        f"\n  {DIM}Commands: /recap  /status  /help  /vault <question>  exit{RESET}\n"
    ),
}


def run_session(mode: str) -> None:
    """Interactive multi-turn chat session."""
    companion = companion_for_mode(mode)
    system    = build_system_prompt(mode)
    history   = []   # [{"role": "user"|"assistant", "content": str}]

    # ── session header ────────────────────────────────────────────────────────
    model_name = CLOUD_MODEL if mode in CLOUD_MODES else LOCAL_MODEL
    _print_sprite_header(companion, width=18)
    print(f"{DIM}  {companion['name']} is ready  ·  {mode} mode  ·  {model_name}{RESET}")
    print(f"{DIM}  type exit to leave, /help for commands{RESET}\n")

    while True:
        # ── input ─────────────────────────────────────────────────────────────
        try:
            raw = input(f"{Y}you{RESET}  ").strip()
        except (EOFError, KeyboardInterrupt):
            print(f"\n{DIM}  later ✌{RESET}\n")
            break

        if not raw:
            continue

        if raw.lower() in SESSION_EXIT:
            print(f"\n{DIM}  later ✌{RESET}\n")
            break

        if raw in SESSION_CMDS:
            SESSION_CMDS[raw]()
            continue

        force_vault = False
        if raw.startswith("/vault "):
            raw = raw[len("/vault "):].strip()
            force_vault = True
            if not raw:
                print(f"\n{DIM}  usage: /vault <question>{RESET}\n")
                continue

        # ── tool shortcut (search/fetch still work inline) ────────────────────
        tool_result = maybe_run_tool(raw)
        if tool_result:
            print(f"\n{tool_result}\n")
            continue

        # ── vault augmentation (only if signal is strong enough for this mode) ──
        user_content, vault_hits = augment_with_vault(raw, mode, force=force_vault)

        # ── call model ────────────────────────────────────────────────────────
        history.append({"role": "user", "content": user_content})
        try:
            response, companion = ask_buddy_chat(history, mode, system)
        except Exception as e:
            print(f"\n  {R}⚠  {e}{RESET}\n")
            history.pop()   # drop failed turn so history stays clean
            continue

        history.append({"role": "assistant", "content": response})

        # ── trim history to avoid growing the context window too large ────────
        # Keep system message + last N turns (each turn = 2 messages)
        if len(history) > MAX_HISTORY_TURNS * 2:
            history[:] = history[-(MAX_HISTORY_TURNS * 2):]

        # ── display ───────────────────────────────────────────────────────────
        _print_response_prefix(companion, vault_hits)
        print(f"{W}{_clean(response)}{RESET}")
        print()


# ── single-shot ───────────────────────────────────────────────────────────────

def run_single(prompt: str, mode: str) -> None:
    force_vault = False
    if prompt.startswith("/vault "):
        prompt = prompt[len("/vault "):].strip()
        force_vault = True

    if mode == "fetch":
        content = fetch_docs(prompt) if prompt.startswith("http") else web_search(prompt)
        prompt = f"Fetched content:\n\n{content}\n\nSummarise the key points."

    user_content, vault_hits = augment_with_vault(prompt, mode, force=force_vault)
    system = build_system_prompt(mode)
    response, companion = ask_buddy(user_content, mode, system)

    _print_sprite_header(companion, vault_hits, width=18)
    print(f"{W}{_clean(response)}{RESET}")
    print()


# ── main ──────────────────────────────────────────────────────────────────────

ALL_MODES = ["chat", "plan", "debug", "review", "solve", "pair", "fetch"]


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Buddy — AI companion",
        epilog="No prompt → starts an interactive session.",
    )
    parser.add_argument("prompt", nargs="?", default=None)
    parser.add_argument("--mode", choices=ALL_MODES, default="chat")
    parser.add_argument("--remember", metavar="NOTE")
    parser.add_argument("--recap", action="store_true")
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--meet", action="store_true",
                        help="Take the personality quiz to find your main companion")
    args = parser.parse_args()

    if args.meet:
        run_meet()
        return

    if args.status:
        show_status()
        return

    if args.remember:
        print(remember(args.remember))
        return

    if args.recap:
        print(recap())
        return

    # ── no prompt → interactive session ──────────────────────────────────────
    if not args.prompt:
        run_session(args.mode)
        return

    # ── prompt given → single-shot ────────────────────────────────────────────
    tool_result = maybe_run_tool(args.prompt)
    if tool_result:
        print(tool_result)
        return

    run_single(args.prompt, args.mode)


if __name__ == "__main__":
    main()
