from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

MEMORY_FILE = Path(__file__).parent.parent / "buddy_memory.md"
LEGACY_JSON_FILE = Path(__file__).parent.parent / "buddy_memory.json"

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

## Active Projects

- Buddy: local AI companion in the terminal with companion modes, memory, and selective context injection.

## Recent Achievements

- Interactive Buddy session mode uses `/api/chat` with bounded history.

## Open Threads

- Improve Buddy's durable memory and context routing.
- Wire Sanskrit shloka personal context from the shloka repo profile data.

## Session Notes

"""

_CONTEXT_HEADINGS = (
    "Identity And Preferences",
    "Active Projects",
    "Recent Achievements",
    "Open Threads",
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


def recap() -> str:
    notes = _extract_session_notes(load_text())
    if not notes:
        return "Nothing stored yet."
    lines = [f"  {note}" for note in notes[-10:]]
    return "What I remember:\n" + "\n".join(lines)


def as_context_string() -> str:
    text = load_text()
    chunks: list[str] = []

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
