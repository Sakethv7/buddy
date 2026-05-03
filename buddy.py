#!/usr/bin/env python3
"""
Buddy — AI companion agent

Modes & companions:
  chat   → Pikachu    (qwen3:8b    local)
  plan   → Lucario    (kimi-k2     cloud, ~13s)
  debug  → Infernape  (kimi-k2     cloud, ~13s)
  review → Charizard  (kimi-k2     cloud, ~13s)
  solve  → Sceptile   (kimi-k2     cloud, ~13s)
  pair   → Greninja   (qwen3:8b    local)
  fetch  → Espeon     (qwen3:8b    local)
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
from datetime import datetime
from pathlib import Path

import httpx
import anthropic

from persona import roll_stats, SYSTEM_PROMPT_TEMPLATE
from companions import (companion_for_mode, companion_header, get_companions,
                        set_chat_companion, all_chat_companions, get_companion_obj)
from tools.memory import (
    approve_candidate,
    load_coding_guidelines_text,
    pending_candidates,
    queue_candidates,
    remember,
    recap,
    suggest_from_session,
    as_context_string,
)
from tools.search import web_search
from tools.fetch_docs import fetch_docs
from tools.card import render_card
from tools.awareness import (
    awareness_status,
    classify_session_query,
    grounding_context,
    jarvis_context,
    journal_context,
    read_recent_journal,
    session_nudge,
    should_ground,
    style_context,
    write_journal_entry,
)
from tools.markdown import split_frontmatter, unwrap_markdown_response
from tools.wiki_health import wiki_autofix_metadata, wiki_health_check

OLLAMA_URL      = "http://localhost:11434/api/generate"
OLLAMA_CHAT_URL = "http://localhost:11434/api/chat"
LOCAL_MODEL = os.environ.get("BUDDY_LOCAL_MODEL", "qwen3:8b")
CLOUD_MODEL = "kimi-k2:1t-cloud"
HAIKU_MODEL = "claude-haiku-4-5-20251001"

CLOUD_MODES = {"plan", "debug", "review", "solve"}

BOLD = "\033[1m"; DIM = "\033[2m"; RESET = "\033[0m"
Y = "\033[93m"; C = "\033[96m"; G = "\033[92m"; M = "\033[95m"; R = "\033[91m"
W = "\033[97m"   # bright white — response text

_MODE_ACCENT = {
    "chat":   Y,   # Pikachu  — yellow
    "plan":   M,   # Lucario  — magenta
    "debug":  R,   # Infernape — red
    "review": R,   # Charizard — red
    "solve":  G,   # Sceptile  — green
    "pair":   C,   # Greninja  — cyan
    "fetch":  Y,   # Espeon    — yellow
}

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
        "Be precise. Ask for the exact error, line, and input that broke it. "
        "Prefer goal-driven debugging: reproduce failure, isolate cause, verify fix."
    ),
    "review": (
        "You're Charizard — ruthless but fair. "
        "Bugs first, then design smells, then style. "
        "Be specific — line numbers, reasons, alternatives, and clear acceptance criteria."
    ),
    "solve": (
        "You're Sceptile — the user is stuck on something everyone says is too hard. "
        "Break it apart. Find the hidden assumption. "
        "Drive toward a verifiable success condition, not generic advice."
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

def call_ollama(model: str, prompt: str, system: str, timeout_seconds: int | None = None) -> str:
    """Single-shot call via /api/generate."""
    timeout = timeout_seconds if timeout_seconds is not None else (90 if model == CLOUD_MODEL else 60)
    r = httpx.post(OLLAMA_URL,
                   json={"model": model, "prompt": prompt,
                         "system": system, "stream": False},
                   timeout=timeout)
    r.raise_for_status()
    return r.json()["response"].strip()


def call_ollama_chat(model: str, messages: list, system: str, timeout_seconds: int | None = None) -> str:
    """Multi-turn call via /api/chat — preserves conversation history."""
    timeout = timeout_seconds if timeout_seconds is not None else (90 if model == CLOUD_MODEL else 60)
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

_ANSI_RE = re.compile(r"\033\[[0-9;]*m")

def _trim_sprite_rows(lines: list) -> list:
    """Drop leading and trailing rows that are pure whitespace (transparent padding)."""
    def blank(line: str) -> bool:
        return _ANSI_RE.sub("", line).strip() == ""
    while lines and blank(lines[0]):
        lines = lines[1:]
    while lines and blank(lines[-1]):
        lines = lines[:-1]
    return lines


def _print_sprite_header(companion: dict, vault_hits: int = 0, width: int = 22, mode: str = "chat") -> None:
    """Print a mode-colored framed sprite + companion name line."""
    from tools.sprites import render as render_sprite
    accent = _MODE_ACCENT.get(mode, DIM)
    sprite = render_sprite(companion["number"], width=width)

    if sprite:
        rows = _trim_sprite_rows(sprite.splitlines())
    else:
        rows = None

    # box hugs the sprite: 2-space padding each side
    inner = width + 4
    top  = f"  {accent}╭{'─' * inner}╮{RESET}"
    bot  = f"  {accent}╰{'─' * inner}╯{RESET}"
    side = f"  {accent}│{RESET}"

    print()
    print(top)
    if rows:
        print(f"{side}{' ' * (inner)}{accent}│{RESET}")   # top breathing room
        for line in rows:
            print(f"{side}  {line}  {accent}│{RESET}")
        print(f"{side}{' ' * (inner)}{accent}│{RESET}")   # bottom breathing room
    else:
        for line in companion.get("art", "  ( ? )  \n").rstrip("\n").splitlines():
            centered = line.center(width)
            print(f"{side}  {accent}{centered}{RESET}  {accent}│{RESET}")
    print(bot)

    vault_tag = f"  {DIM}{G}[vault: {vault_hits}p]{RESET}" if vault_hits else ""
    print(f"\n{companion['emoji']}  {BOLD}{companion['name']}{RESET}  {DIM}{companion['number']}{RESET}{vault_tag}\n")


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


def build_system_prompt(mode: str, awareness: str = "") -> str:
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
    if awareness:
        parts.append(f"Awareness context:\n{awareness}")
    if mode in {"debug", "review", "solve", "pair"}:
        coding_guidelines = load_coding_guidelines_text()
        if coding_guidelines:
            parts.append(f"Coding execution contract:\n{coding_guidelines}")
    if hint:
        parts.append(f"Mode instruction: {hint}")
    return "\n\n".join(parts)


def build_awareness_context(user_text: str = "", include_nudge: bool = False) -> tuple[str, str | None]:
    from tools.onenote import open_loop_candidates
    entries = read_recent_journal()
    parts = [journal_context(entries), jarvis_context()]
    nudge = session_nudge(entries) if include_nudge else None
    if include_nudge or any(phrase in user_text.lower() for phrase in ("open loop", "follow up", "follow-up", "pending", "status", "what am i missing")):
        loops = open_loop_candidates(max_items=3)
        if loops:
            rendered = "\n".join(
                f"- {item['note']} | {item['state']} | follow-up: {item['follow_up']}"
                for item in loops
            )
            parts.append("Recent OneNote open loops:\n" + rendered)
    if should_ground(user_text, entries):
        grounding = grounding_context()
        if grounding:
            parts.append(grounding)
    return "\n\n".join(part for part in parts if part), nudge


def maybe_auto_sync_onenote() -> None:
    from tools.onenote import auto_sync_if_due
    message = auto_sync_if_due()
    if message:
        print(f"{DIM}  {message}{RESET}")


def ollama_is_reachable(timeout: float = 2.5) -> bool:
    try:
        r = httpx.get("http://localhost:11434/api/tags", timeout=timeout)
        return r.status_code == 200
    except Exception:
        return False


def prepare_user_content(user_text: str, mode: str, force_vault: bool = False,
                         recent_prompts: list[str] | None = None) -> tuple[str, int]:
    vault_content, vault_hits = augment_with_vault(user_text, mode, force=force_vault)
    kind = classify_session_query(user_text, recent_prompts)
    return f"{style_context(kind)}\n\n{vault_content}", vault_hits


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
    "onenote",
    "one note",
    "my notes",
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
    """Return (augmented_text, context_hits). Only injects notes when signal is strong enough."""
    from tools.vault import vault_search
    from tools.onenote import search as onenote_search
    if not _should_consult_vault(user_text, mode, force=force):
        return user_text, 0
    threshold = _VAULT_THRESHOLD.get(mode, 7.0)
    max_results = _VAULT_MAX_RESULTS.get(mode, 3)
    if mode in {"chat", "pair"} and not force:
        threshold = 4.0
        max_results = 2
    chunks = []
    vault_raw = vault_search(user_text, min_score=threshold, max_results=max_results)
    if vault_raw:
        chunks.append(vault_raw)
    onenote_raw = onenote_search(user_text, max_results=max_results)
    if onenote_raw:
        chunks.append(onenote_raw)
    if not chunks:
        return user_text, 0
    raw = "\n\n".join(chunks)
    hits = _vault_hits_from(raw) + len(re.findall(r"\n### .+\([^)]+\)", onenote_raw or ""))
    augmented = f"{raw}\n\n---\n{user_text}"
    return augmented, hits


# ── interactive session ───────────────────────────────────────────────────────

SESSION_EXIT = {"exit", "quit", "bye", "/exit", "/quit"}


def print_buddy_help() -> None:
    print(
        f"\n{BOLD}Buddy{RESET} — context-aware terminal companion for notes, memory, planning, and follow-up loops.\n"
        f"\n  {BOLD}Core{RESET}"
        f"\n  /help                 show this help"
        f"\n  /recap                show durable Buddy memory notes"
        f"\n  /awareness            show journal, Jarvis, OneNote, and grounding context"
        f"\n  /status               show companion roster and model status"
        f"\n"
        f"\n  {BOLD}Memory{RESET}"
        f"\n  /remember <note>      save a durable memory directly"
        f"\n  /memory               show pending memory candidates"
        f"\n  /approve <n>          promote a memory candidate into buddy_memory.md"
        f"\n"
        f"\n  {BOLD}Context{RESET}"
        f"\n  /vault <question>     force Buddy to use synced notes and vault context"
        f"\n  search <query>        web search shortcut"
        f"\n  fetch <url>           fetch and summarize a URL"
        f"\n"
        f"\n  {BOLD}OneNote shell commands{RESET}"
        f"\n  buddy --onenote-auth <id>    sign in with Microsoft device login"
        f"\n  buddy --onenote-status       show indexed OneNote pages"
        f"\n  buddy --onenote-sync         sync changed OneNote pages"
        f"\n  buddy --onenote-sync-force   reparse all allowlisted pages"
        f"\n  buddy --onenote-open-loops   list open loops from note conventions"
        f"\n"
        f"\n  {BOLD}Markdown note rewrite{RESET}"
        f"\n  buddy --rewrite-note <path> [--rewrite-dry-run]"
        f"\n  buddy --rewrite-dir <dir> [--rewrite-dry-run]"
        f"\n  buddy --rewrite-note <path> --rewrite-instructions \"...\""
        f"\n  buddy --rewrite-note <path> --rewrite-profile wiki-learning"
        f"\n"
        f"\n  {BOLD}Wiki Health{RESET}"
        f"\n  buddy --wiki-health-check <dir> [--wiki-health-strict]"
        f"\n  buddy --wiki-autofix-metadata <dir> [--wiki-autofix-dry-run]"
        f"\n"
        f"\n  {DIM}exit / quit / bye to leave.{RESET}\n"
    )


SESSION_CMDS = {
    "/recap":  lambda: print(recap()),
    "/status": lambda: show_status(),
    "/awareness": lambda: print(f"\n{awareness_status()}\n"),
    "/memory": lambda: print(f"\n{pending_candidates()}\n"),
    "/help":   print_buddy_help,
}


def run_session(mode: str) -> None:
    """Interactive multi-turn chat session."""
    maybe_auto_sync_onenote()
    companion = companion_for_mode(mode)
    awareness, nudge = build_awareness_context(include_nudge=True)
    system    = build_system_prompt(mode, awareness=awareness)
    history   = []   # [{"role": "user"|"assistant", "content": str}]
    started_at = datetime.now()
    prompts: list[str] = []

    # ── session header ────────────────────────────────────────────────────────
    model_name = CLOUD_MODEL if mode in CLOUD_MODES else LOCAL_MODEL
    _print_sprite_header(companion, mode=mode)
    print(f"{DIM}  {companion['name']} is ready  ·  {mode} mode  ·  {model_name}{RESET}")
    print(f"{DIM}  type exit to leave, /help for commands{RESET}\n")
    if nudge:
        print(f"{DIM}  {nudge}{RESET}\n")

    try:
        while True:
            # ── input ─────────────────────────────────────────────────────────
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

            if raw.startswith("/remember "):
                note = raw[len("/remember "):].strip()
                print(f"\n{remember(note) if note else 'usage: /remember <note>'}\n")
                continue

            if raw.startswith("/approve "):
                choice = raw[len("/approve "):].strip()
                if choice.isdigit():
                    print(f"\n{approve_candidate(int(choice))}\n")
                else:
                    print(f"\n{DIM}  usage: /approve <candidate-number>{RESET}\n")
                continue

            force_vault = False
            if raw.startswith("/vault "):
                raw = raw[len("/vault "):].strip()
                force_vault = True
                if not raw:
                    print(f"\n{DIM}  usage: /vault <question>{RESET}\n")
                    continue

            # ── tool shortcut (search/fetch still work inline) ────────────────
            tool_result = maybe_run_tool(raw)
            if tool_result:
                prompts.append(raw)
                print(f"\n{tool_result}\n")
                continue

            # ── vault augmentation (only if signal is strong enough) ──────────
            user_content, vault_hits = prepare_user_content(raw, mode, force_vault, prompts)
            prompts.append(raw)

            # ── call model ────────────────────────────────────────────────────
            history.append({"role": "user", "content": user_content})
            try:
                response, companion = ask_buddy_chat(history, mode, system)
            except Exception as e:
                print(f"\n  {R}⚠  {e}{RESET}\n")
                history.pop()   # drop failed turn so history stays clean
                continue

            history.append({"role": "assistant", "content": response})

            # ── trim history to avoid growing the context window too large ────
            # Keep system message + last N turns (each turn = 2 messages)
            if len(history) > MAX_HISTORY_TURNS * 2:
                history[:] = history[-(MAX_HISTORY_TURNS * 2):]

            # ── display ───────────────────────────────────────────────────────
            _print_response_prefix(companion, vault_hits)
            print(f"{W}{_clean(response)}{RESET}")
            print()
    finally:
        write_journal_entry(started_at, prompts, mode)
        queue_candidates(suggest_from_session(prompts), source=f"{mode}-session")


# ── single-shot ───────────────────────────────────────────────────────────────

def run_single(prompt: str, mode: str) -> None:
    maybe_auto_sync_onenote()
    original_prompt = prompt
    force_vault = False
    if prompt.startswith("/vault "):
        prompt = prompt[len("/vault "):].strip()
        original_prompt = prompt
        force_vault = True

    if mode == "fetch":
        content = fetch_docs(prompt) if prompt.startswith("http") else web_search(prompt)
        prompt = f"Fetched content:\n\n{content}\n\nSummarise the key points."
        user_content = f"{style_context(classify_session_query(original_prompt))}\n\n{prompt}"
        vault_hits = 0
    else:
        user_content, vault_hits = prepare_user_content(prompt, mode, force_vault)
    awareness, _ = build_awareness_context(original_prompt)
    system = build_system_prompt(mode, awareness=awareness)
    response, companion = ask_buddy(user_content, mode, system)
    write_journal_entry(datetime.now(), [original_prompt], mode)

    _print_sprite_header(companion, vault_hits, mode=mode)
    print(f"{W}{_clean(response)}{RESET}")
    print()


# ── main ──────────────────────────────────────────────────────────────────────

ALL_MODES = ["chat", "plan", "debug", "review", "solve", "pair", "fetch"]
DEFAULT_REWRITE_INSTRUCTIONS = (
    "Simplify for clarity and technical precision. Remove fluff and repetition, "
    "keep all facts and links, keep headings only when they add structure, and "
    "preserve mermaid blocks unless they are clearly malformed."
)
REWRITE_PROFILES = ["generic", "wiki-learning"]
REWRITE_LOCAL_TIMEOUT_SECONDS = int(os.environ.get("BUDDY_REWRITE_TIMEOUT", "240"))


def rewrite_profile_rules(profile: str) -> str:
    if profile == "wiki-learning":
        return (
            "Apply this exact wiki pattern when possible:\n"
            "- Keep a single note-level title at top.\n"
            "- Keep sections as: ## [Topic Title]() · YYYY-MM-DD\n"
            "- Keep 3 high-signal bullets max per section.\n"
            "- Keep exactly one **Key insight:** line per section.\n"
            "- Keep Related wiki-links if present.\n"
            "- Keep exactly one mermaid code block per section.\n"
            "- Remove duplicate/near-duplicate sections.\n"
            "- Remove obvious placeholders like TEST OVERRIDE TITLE.\n"
            "- Preserve mermaid diagrams as-is unless they are invalid."
        )
    return "No additional profile rules."


def rewrite_markdown_note(
    note_path: str,
    mode: str = "pair",
    instructions: str = DEFAULT_REWRITE_INSTRUCTIONS,
    profile: str = "generic",
    allow_cloud: bool = False,
    dry_run: bool = False,
    emit_dry_run_content: bool = True,
) -> int:
    """Rewrite markdown note body in-place (or print with --rewrite-dry-run)."""
    path = Path(note_path).expanduser()
    if not path.exists():
        print(f"Error: note file not found: {path}")
        return 1
    if not path.is_file():
        print(f"Error: path is not a file: {path}")
        return 1
    if path.suffix.lower() not in {".md", ".markdown"}:
        print(f"Error: only markdown files are supported: {path}")
        return 1

    original = path.read_text(encoding="utf-8")
    frontmatter, body = split_frontmatter(original)
    if not body.strip():
        print(f"No markdown body to rewrite in: {path}")
        return 0

    rewrite_prompt = (
        "Rewrite this markdown note body.\n"
        "Output only revised markdown body text and nothing else.\n"
        "Do not include code fences.\n"
        "Do not add new facts.\n"
        "Preserve technical meaning.\n"
        "Preserve links and wiki links where possible.\n"
        f"Rewrite profile: {profile}\n"
        f"Profile rules: {rewrite_profile_rules(profile)}\n"
        f"Rewrite instructions: {instructions}\n\n"
        "Original markdown body:\n"
        f"{body}"
    )

    model = pick_model(mode)
    if model == LOCAL_MODEL and not ollama_is_reachable() and not allow_cloud:
        print("Error: local Ollama is not reachable on http://localhost:11434.")
        print("Start Ollama in your normal terminal session, then retry.")
        print("If you explicitly accept data export, add --rewrite-allow-cloud.")
        return 1

    awareness, _ = build_awareness_context(f"rewrite note {path.name}")
    system = build_system_prompt(mode, awareness=awareness)
    user_content = f"{style_context('direct')}\n\n{rewrite_prompt}"
    if allow_cloud:
        try:
            response = call_ollama(CLOUD_MODEL, user_content, system)
        except Exception as exc:
            print(f"Error: cloud rewrite failed: {exc}")
            return 1
    else:
        try:
            response = call_ollama(LOCAL_MODEL, user_content, system, timeout_seconds=REWRITE_LOCAL_TIMEOUT_SECONDS)
        except Exception as exc:
            print(f"Error: local rewrite failed ({LOCAL_MODEL}): {exc}")
            print(f"Tip: increase timeout with BUDDY_REWRITE_TIMEOUT (current: {REWRITE_LOCAL_TIMEOUT_SECONDS}s).")
            return 1
    rewritten_body = unwrap_markdown_response(response).strip("\n")
    if not rewritten_body:
        print("Error: rewrite returned empty output; note not changed.")
        return 1
    # Guard against transport/model error strings being treated as content.
    error_markers = (
        "Error:",
        "error:",
        "timed out",
        "not set and Ollama is unavailable",
        "failed:",
    )
    if any(marker in rewritten_body for marker in error_markers):
        print("Error: rewrite model call failed; note not changed.")
        return 1

    updated = f"{frontmatter}{rewritten_body}\n"
    if dry_run:
        if emit_dry_run_content:
            print(updated)
        else:
            print(f"Dry run rewrite OK: {path}")
        return 0

    backup = path.with_suffix(path.suffix + ".bak")
    backup.write_text(original, encoding="utf-8")
    path.write_text(updated, encoding="utf-8")
    write_journal_entry(datetime.now(), [f"rewrite note {path}"], mode)
    print(f"Rewrote note: {path}")
    print(f"Backup saved: {backup}")
    return 0


def rewrite_markdown_dir(
    dir_path: str,
    mode: str = "pair",
    instructions: str = DEFAULT_REWRITE_INSTRUCTIONS,
    profile: str = "generic",
    allow_cloud: bool = False,
    dry_run: bool = False,
) -> int:
    """Rewrite all markdown notes in a directory recursively."""
    root = Path(dir_path).expanduser()
    if not root.exists():
        print(f"Error: directory not found: {root}")
        return 1
    if not root.is_dir():
        print(f"Error: path is not a directory: {root}")
        return 1

    files = sorted(set(root.rglob("*.md")) | set(root.rglob("*.markdown")))
    if not files:
        print(f"No markdown files found in: {root}")
        return 0

    rewritten = 0
    failed = 0
    total = len(files)
    print(f"Batch rewrite started: {total} markdown file(s) in {root}")

    for path in files:
        print(f"\n--- {path}")
        code = rewrite_markdown_note(
            note_path=str(path),
            mode=mode,
            instructions=instructions,
            profile=profile,
            allow_cloud=allow_cloud,
            dry_run=dry_run,
            emit_dry_run_content=False,
        )
        if code == 0:
            rewritten += 1
        else:
            failed += 1

    print("\nBatch rewrite summary:")
    print(f"  Total: {total}")
    print(f"  Success: {rewritten}")
    print(f"  Failed: {failed}")
    return 0 if failed == 0 else 1


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Buddy — AI companion",
        epilog="No prompt → starts an interactive session.",
    )
    parser.add_argument("prompt", nargs="?", default=None)
    parser.add_argument("--mode", choices=ALL_MODES, default="chat")
    parser.add_argument("--remember", metavar="NOTE")
    parser.add_argument("--recap", action="store_true")
    parser.add_argument("--memory", action="store_true",
                        help="Show pending memory candidates")
    parser.add_argument("--approve-memory", type=int, metavar="N",
                        help="Promote a pending memory candidate into buddy_memory.md")
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--buddy-help", action="store_true",
                        help="Show Buddy usage instructions")
    parser.add_argument("--awareness", action="store_true",
                        help="Show recent journal, Jarvis context, and grounding context")
    parser.add_argument("--onenote-list", action="store_true",
                        help="List OneNote notebooks visible to MS_GRAPH_TOKEN")
    parser.add_argument("--onenote-auth", nargs="?", const="", metavar="CLIENT_ID",
                        help="Sign in to Microsoft Graph with device login and cache tokens")
    parser.add_argument("--onenote-allow", metavar="NAME_OR_ID",
                        help="Allowlist a visible OneNote notebook for sync")
    parser.add_argument("--onenote-sync", action="store_true",
                        help="Sync allowlisted OneNote notebooks into Buddy's local index")
    parser.add_argument("--onenote-sync-force", action="store_true",
                        help="Re-fetch and reparse all allowlisted OneNote pages")
    parser.add_argument("--onenote-status", action="store_true",
                        help="Show OneNote sync status")
    parser.add_argument("--onenote-open-loops", action="store_true",
                        help="Show OneNote open-loop candidates from note conventions")
    parser.add_argument("--meet", action="store_true",
                        help="Take the personality quiz to find your main companion")
    parser.add_argument("--rewrite-note", metavar="PATH",
                        help="Rewrite a markdown note in-place using Buddy review mode")
    parser.add_argument("--rewrite-dir", metavar="DIR",
                        help="Rewrite markdown notes recursively in a directory")
    parser.add_argument("--rewrite-instructions", metavar="TEXT", default=DEFAULT_REWRITE_INSTRUCTIONS,
                        help="Extra rewrite guidance for --rewrite-note")
    parser.add_argument("--rewrite-mode", choices=ALL_MODES, default="pair",
                        help="Mode to use with --rewrite-note (default: pair)")
    parser.add_argument("--rewrite-profile", choices=REWRITE_PROFILES, default="generic",
                        help="Rewrite profile; use wiki-learning for sectioned notes with mermaid")
    parser.add_argument("--rewrite-allow-cloud", action="store_true",
                        help="Allow rewrite via cloud model if local model is unavailable")
    parser.add_argument("--rewrite-dry-run", action="store_true",
                        help="Print rewritten markdown instead of writing file")
    parser.add_argument("--wiki-health-check", metavar="DIR",
                        help="Run wiki quality audit and scoring on a directory")
    parser.add_argument("--wiki-health-strict", action="store_true",
                        help="Return non-zero exit code when wiki health findings are present")
    parser.add_argument("--wiki-autofix-metadata", metavar="DIR",
                        help="Fix only wiki metadata fields (entry_count, last_updated)")
    parser.add_argument("--wiki-autofix-dry-run", action="store_true",
                        help="Preview wiki metadata autofixes without writing files")
    args = parser.parse_args()

    if args.rewrite_note:
        code = rewrite_markdown_note(
            note_path=args.rewrite_note,
            mode=args.rewrite_mode,
            instructions=args.rewrite_instructions,
            profile=args.rewrite_profile,
            allow_cloud=args.rewrite_allow_cloud,
            dry_run=args.rewrite_dry_run,
        )
        raise SystemExit(code)

    if args.rewrite_dir:
        code = rewrite_markdown_dir(
            dir_path=args.rewrite_dir,
            mode=args.rewrite_mode,
            instructions=args.rewrite_instructions,
            profile=args.rewrite_profile,
            allow_cloud=args.rewrite_allow_cloud,
            dry_run=args.rewrite_dry_run,
        )
        raise SystemExit(code)

    if args.wiki_health_check:
        report, has_findings = wiki_health_check(args.wiki_health_check)
        print(report)
        if args.wiki_health_strict and has_findings:
            raise SystemExit(1)
        return

    if args.wiki_autofix_metadata:
        report, code = wiki_autofix_metadata(args.wiki_autofix_metadata, dry_run=args.wiki_autofix_dry_run)
        print(report)
        raise SystemExit(code)

    if args.meet:
        run_meet()
        return

    if args.status:
        show_status()
        return

    if args.buddy_help:
        print_buddy_help()
        return

    if args.awareness:
        print(awareness_status())
        return

    if args.onenote_list:
        from tools.onenote import list_notebooks
        print(list_notebooks())
        return

    if args.onenote_auth is not None:
        from tools.onenote import auth
        print(auth(args.onenote_auth or None))
        return

    if args.onenote_allow:
        from tools.onenote import allow_notebook
        print(allow_notebook(args.onenote_allow))
        return

    if args.onenote_sync:
        from tools.onenote import sync
        print(sync())
        return

    if args.onenote_sync_force:
        from tools.onenote import sync
        print(sync(force=True))
        return

    if args.onenote_status:
        from tools.onenote import status
        print(status())
        return

    if args.onenote_open_loops:
        from tools.onenote import open_loops_text
        print(open_loops_text())
        return

    if args.remember:
        print(remember(args.remember))
        return

    if args.memory:
        print(pending_candidates())
        return

    if args.approve_memory:
        print(approve_candidate(args.approve_memory))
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
