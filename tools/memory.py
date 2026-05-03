from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

MEMORY_FILE = Path(__file__).parent.parent / "buddy_memory.md"
LEGACY_JSON_FILE = Path(__file__).parent.parent / "buddy_memory.json"
IDENTITY_FILE = Path(__file__).parent.parent / "identity.md"
LEGACY_IDENTITY_FILE = Path(__file__).parent.parent / "indenty.md"
CODING_GUIDELINES_FILE = Path(__file__).parent.parent / "coding_guidelines.md"

_TEMPLATE = """# Buddy Memory

This file is Buddy's durable cross-session memory.
Keep stable context here: what Saketh is building, preferences, recurring themes, and active threads.
Do not dump transient chat logs here.

## How Buddy Should Use This

- Treat this as durable context, not ground truth about the current moment.
- Prefer stable facts, project direction, preferences, and open loops.
- Avoid repeating everything back unless it helps answer the question.

## Identity And Preferences

- Buddy is a thinking partner, not a code generator.
- Prefer Socratic nudges, concise framing, and project-aware guidance.
- Vault is for Saketh's tech knowledge, notes, and reading context.
- Sanskrit shloka personal grounding should come from the shloka repo, not the vault.
- In OneNote, bold indented text after a normal paragraph usually means an answer/status came back.
- In OneNote, a normal note line with no bold/status answer underneath is an open end.
- In OneNote, explicit words like done/completed/sent/resolved close an item; continued/open/follow-up means Buddy should ask about it.

## Active Projects

- Buddy: local AI companion in the terminal with companion modes, memory, and selective context injection.
- Jarvis: personal intelligence layer with daemon briefs, goals, memory, and FactoryMind alert context.
- FactoryMind: predictive maintenance IoT agent project; current thread is Phase 2 real fault data validation and hardware readiness.
- SakethVault: local markdown knowledge base used for selective personal/project context.

## Recent Achievements

- Interactive Buddy session mode uses `/api/chat` with bounded history.
- Buddy session awareness reads recent journal entries, Jarvis state, and context-sensitive Sanskrit grounding.

## Open Threads

- Improve Buddy's durable memory and context routing.
- Wire Sanskrit shloka personal context from the shloka repo profile data.
- Make Buddy proactive without becoming noisy: one short startup nudge, then drop it.
- Make OneNote follow-up detection respect Saketh's note conventions: bold/indented answer blocks and explicit continued/open markers.

## Session Notes

"""

_CONTEXT_HEADINGS = (
    "Identity And Preferences",
    "Active Projects",
    "Recent Achievements",
    "Open Threads",
)

_PENDING_FILE = Path.home() / ".buddy" / "memory_candidates.json"
_PROMOTION_KEYWORDS = (
    "remember",
    "keep in mind",
    "important",
    "going forward",
    "from now on",
    "preference",
    "i prefer",
    "my goal",
    "open loop",
    "thread",
    "project",
    "working on",
)

_DEFAULT_STATE = {
    "projects": [],
    "notes": [],
    "last_updated": None,
}


def _extract_section(text: str, heading: str) -> str:
    pattern = rf"(?ms)^## {re.escape(heading)}\n(?:\n)?(.*?)(?=^## |\Z)"
    match = re.search(pattern, text)
    return match.group(1).strip() if match else ""


def _extract_session_notes(text: str) -> list[str]:
    body = _extract_section(text, "Session Notes")
    if not body:
        return []
    return [line.strip() for line in body.splitlines() if line.strip().startswith("- [")]


def _migrate_legacy_notes() -> list[str]:
    if not LEGACY_JSON_FILE.exists():
        return []
    try:
        data = json.loads(LEGACY_JSON_FILE.read_text())
    except Exception:
        return []

    notes = []
    for note in data.get("notes", []):
        text = (note.get("text") or "").strip()
        ts = (note.get("ts") or "").strip()
        if text:
            prefix = ts if ts else "legacy"
            notes.append(f"- [{prefix}] {text}")
    return notes


def load() -> dict:
    if not LEGACY_JSON_FILE.exists():
        return dict(_DEFAULT_STATE)
    try:
        data = json.loads(LEGACY_JSON_FILE.read_text())
    except Exception:
        return dict(_DEFAULT_STATE)
    if not isinstance(data, dict):
        return dict(_DEFAULT_STATE)
    merged = dict(_DEFAULT_STATE)
    merged.update(data)
    return merged


def save(data: dict) -> None:
    current = load()
    current.update(data)
    LEGACY_JSON_FILE.write_text(json.dumps(current, indent=2), encoding="utf-8")


def _ensure_memory_file() -> None:
    if MEMORY_FILE.exists():
        return

    body = _TEMPLATE.rstrip() + "\n"
    legacy_notes = _migrate_legacy_notes()
    if legacy_notes:
        body += "\n".join(legacy_notes) + "\n"
    MEMORY_FILE.write_text(body, encoding="utf-8")


def load_text() -> str:
    _ensure_memory_file()
    return MEMORY_FILE.read_text(encoding="utf-8")


def load_identity_text() -> str:
    if IDENTITY_FILE.exists():
        return IDENTITY_FILE.read_text(encoding="utf-8").strip()
    if LEGACY_IDENTITY_FILE.exists():
        return LEGACY_IDENTITY_FILE.read_text(encoding="utf-8").strip()
    return ""


def load_coding_guidelines_text() -> str:
    if not CODING_GUIDELINES_FILE.exists():
        return ""
    return CODING_GUIDELINES_FILE.read_text(encoding="utf-8").strip()


def remember(note: str) -> str:
    _ensure_memory_file()
    timestamp = datetime.now().isoformat(timespec="seconds")
    entry = f"- [{timestamp}] {note.strip()}"
    text = load_text().rstrip()
    if not text.endswith("## Session Notes") and not text.endswith("\n## Session Notes"):
        updated = text + "\n" + entry + "\n"
    else:
        updated = text + "\n\n" + entry + "\n"
    MEMORY_FILE.write_text(updated, encoding="utf-8")
    state = load()
    state["notes"].append({"text": note.strip(), "ts": timestamp})
    state["last_updated"] = timestamp
    save(state)
    return f"Got it. Remembered: {note}"


def suggest_from_session(prompts: list[str], max_items: int = 5) -> list[str]:
    """Extract durable-memory candidates from a session without auto-promoting them."""
    candidates: list[str] = []
    for prompt in prompts:
        text = " ".join(prompt.strip().split())
        if not text or len(text) < 20:
            continue
        low = text.lower()
        if any(k in low for k in _PROMOTION_KEYWORDS):
            candidates.append(_candidate_text(text))
    return _dedupe(candidates)[:max_items]


def queue_candidates(candidates: list[str], source: str = "session") -> None:
    if not candidates:
        return
    try:
        _PENDING_FILE.parent.mkdir(parents=True, exist_ok=True)
        existing = pending_candidates(raw=True)
        seen = {item.get("text", "") for item in existing}
        now = datetime.now().isoformat(timespec="seconds")
        for candidate in candidates:
            if candidate not in seen:
                existing.append({"text": candidate, "source": source, "ts": now})
                seen.add(candidate)
        _PENDING_FILE.write_text(json.dumps(existing[-50:], indent=2), encoding="utf-8")
    except Exception:
        return


def pending_candidates(raw: bool = False):
    try:
        data = json.loads(_PENDING_FILE.read_text(encoding="utf-8"))
    except Exception:
        data = []
    if not isinstance(data, list):
        data = []
    if raw:
        return [item for item in data if isinstance(item, dict)]
    if not data:
        return "No pending memory candidates."
    lines = ["Pending memory candidates:"]
    for idx, item in enumerate(data, 1):
        text = item.get("text", "") if isinstance(item, dict) else str(item)
        lines.append(f"  {idx}. {text}")
    return "\n".join(lines)


def approve_candidate(index: int) -> str:
    items = pending_candidates(raw=True)
    if index < 1 or index > len(items):
        return f"No pending memory candidate #{index}."
    item = items.pop(index - 1)
    try:
        _PENDING_FILE.parent.mkdir(parents=True, exist_ok=True)
        _PENDING_FILE.write_text(json.dumps(items, indent=2), encoding="utf-8")
    except Exception:
        pass
    return remember(item.get("text", ""))


def recap() -> str:
    notes = _extract_session_notes(load_text())
    if not notes:
        return "Nothing stored yet."
    lines = [f"  {note}" for note in notes[-10:]]
    return "What I remember:\n" + "\n".join(lines)


def as_context_string() -> str:
    text = load_text()
    chunks: list[str] = []
    identity = load_identity_text()

    if identity:
        compact_identity = " ".join(line.strip() for line in identity.splitlines() if line.strip())
        chunks.append("Identity context: " + compact_identity)

    for heading in _CONTEXT_HEADINGS:
        section = _extract_section(text, heading)
        if section:
            compact = " ".join(line.strip() for line in section.splitlines() if line.strip())
            chunks.append(f"{heading}: {compact}")

    recent_notes = _extract_session_notes(text)[-5:]
    if recent_notes:
        chunks.append("Recent session notes: " + " | ".join(recent_notes))

    if not chunks:
        return "No stored context yet."

    return "\n".join(chunks)


def _candidate_text(text: str) -> str:
    text = re.sub(r"^(remember|keep in mind)\s+(that\s+)?", "", text, flags=re.I).strip()
    if len(text) > 240:
        text = text[:237].rstrip() + "..."
    return text


def _dedupe(items: list[str]) -> list[str]:
    out = []
    seen = set()
    for item in items:
        key = item.lower()
        if key not in seen:
            out.append(item)
            seen.add(key)
    return out
