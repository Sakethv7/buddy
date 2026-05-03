from __future__ import annotations

import json
import re
from collections import Counter
from datetime import datetime, time
from pathlib import Path
from typing import Iterable

BUDDY_DIR = Path.home() / ".buddy"
JOURNAL_DIR = BUDDY_DIR / "journal"
STATE_FILE = BUDDY_DIR / "state.json"

JARVIS_STATE = Path.home() / ".jarvis"
JARVIS_LOG = JARVIS_STATE / "daemon.log"
JARVIS_LAST_BRIEF = JARVIS_STATE / "last_brief.date"
JARVIS_GOALS = Path.home() / "projects" / "jarvis" / "data" / "goals.md"

SHLOKA_WEEK = Path.home() / "projects" / "Sankrit-shloka-repo" / "dashboard" / "data" / "current_week.json"

PROJECT_KEYWORDS = {
    "Buddy": ("buddy",),
    "FactoryMind": ("factorymind", "factory mind", "m-01", "phase 2", "hardware"),
    "Jarvis": ("jarvis",),
    "SakethVault": ("sakethvault", "vault"),
    "Sanskrit": ("sanskrit", "shloka", "verse", "gita", "grounding"),
}

REFLECTION_WORDS = ("reflect", "reflection", "journal", "grounding", "mood", "felt", "feeling")
WORK_WORDS = ("ship", "build", "debug", "fix", "implement", "deploy", "factorymind", "jarvis", "phase")


def classify_query(text: str) -> str:
    stripped = text.strip()
    low = stripped.lower()
    questions = stripped.count("?")
    words = re.findall(r"\w+", stripped)

    if len(words) >= 45 or any(k in low for k in REFLECTION_WORDS):
        return "reflective"
    if questions >= 2 or any(k in low for k in ("why", "how", "what if", "compare", "explore")):
        return "exploratory"
    if len(words) <= 8 and questions == 0:
        return "terse"
    return "direct"


def classify_session_query(text: str, recent_prompts: list[str] | None = None) -> str:
    kind = classify_query(text)
    recent = (recent_prompts or [])[-3:] + [text]
    question_count = sum(prompt.count("?") for prompt in recent)
    if question_count >= 3 and kind != "reflective":
        return "exploratory"
    return kind


def style_instruction(kind: str) -> str:
    return {
        "terse": "The user is terse or in flow. Be brief, make the next action obvious, and do not over-explain.",
        "exploratory": "The user is exploring. Ask one sharp Socratic question before giving the answer if it improves the thinking.",
        "reflective": "The user is reflective. Slow down, mirror the pattern you see, then give one practical next step.",
        "direct": "Answer directly and keep momentum.",
    }.get(kind, "Answer directly and keep momentum.")


def style_context(kind: str) -> str:
    return f"Mood/style signal for this turn: {kind}. {style_instruction(kind)} Do not mention this signal directly."


def detect_projects(text: str) -> list[str]:
    low = text.lower()
    hits = []
    for name, needles in PROJECT_KEYWORDS.items():
        if any(needle in low for needle in needles):
            hits.append(name)
    return hits


def detect_mood_signals(text: str) -> list[str]:
    kind = classify_query(text)
    signals = [kind]
    low = text.lower()
    if any(k in low for k in ("stuck", "blocked", "broken", "failing", "annoying")):
        signals.append("blocked")
    if any(k in low for k in ("too much", "overwhelmed", "tired", "late", "burned")):
        signals.append("strained")
    if any(k in low for k in REFLECTION_WORDS):
        signals.append("reflective")
    return signals


def read_recent_journal(days: int = 7) -> list[dict]:
    if not JOURNAL_DIR.exists():
        return []
    entries = []
    for path in sorted(JOURNAL_DIR.glob("*.json"))[-days:]:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(data, dict):
            entries.append(data)
    return entries


def journal_context(entries: list[dict] | None = None) -> str:
    entries = entries if entries is not None else read_recent_journal()
    if not entries:
        return "Recent journal: no recent Buddy journal entries."

    parts = []
    for entry in entries[-7:]:
        date = entry.get("date", "unknown date")
        topics = ", ".join(entry.get("topics_discussed", [])[:5]) or "no topics"
        moods = ", ".join(entry.get("mood_signals", [])[:4]) or "no mood signals"
        projects = ", ".join(entry.get("projects_mentioned", [])[:5]) or "no projects"
        duration = entry.get("duration_mins", 0)
        parts.append(f"{date}: topics={topics}; projects={projects}; mood={moods}; duration={duration}m")
    return "Recent journal:\n" + "\n".join(parts)


def _unique(items: Iterable[str], limit: int = 12) -> list[str]:
    out = []
    for item in items:
        if item and item not in out:
            out.append(item)
        if len(out) >= limit:
            break
    return out


def write_journal_entry(started_at: datetime, prompts: list[str], _mode: str) -> None:
    if not prompts:
        return
    try:
        JOURNAL_DIR.mkdir(parents=True, exist_ok=True)
    except Exception:
        return
    now = datetime.now()
    day = now.date().isoformat()
    path = JOURNAL_DIR / f"{day}.json"

    topics = _unique(_topic_candidates(prompts))
    moods = _unique(signal for prompt in prompts for signal in detect_mood_signals(prompt))
    projects = _unique(project for prompt in prompts for project in detect_projects(prompt))
    duration = max(1, round((now - started_at).total_seconds() / 60))

    entry = {
        "date": day,
        "topics_discussed": topics,
        "mood_signals": moods,
        "projects_mentioned": projects,
        "duration_mins": duration,
    }

    if path.exists():
        try:
            old = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            old = {}
        if isinstance(old, dict):
            entry["topics_discussed"] = _unique(old.get("topics_discussed", []) + topics)
            entry["mood_signals"] = _unique(old.get("mood_signals", []) + moods)
            entry["projects_mentioned"] = _unique(old.get("projects_mentioned", []) + projects)
            entry["duration_mins"] = int(old.get("duration_mins", 0) or 0) + duration

    try:
        path.write_text(json.dumps(entry, indent=2), encoding="utf-8")
    except Exception:
        return


def _topic_candidates(prompts: list[str]) -> list[str]:
    text = " ".join(prompts)
    candidates = []
    for project in detect_projects(text):
        candidates.append(project)
    for phrase in re.findall(r"\b[A-Z][A-Za-z0-9_-]{2,}\b", text):
        if phrase not in {"Buddy", "Jarvis"}:
            candidates.append(phrase)
    for word in re.findall(r"\b[a-z][a-z0-9_-]{4,}\b", text.lower()):
        if word in {"sprite", "memory", "journal", "grounding", "hardware", "factorymind", "sanskrit"}:
            candidates.append(word)
    return candidates


def session_nudge(entries: list[dict] | None = None, cooldown: bool = True) -> str | None:
    entries = entries if entries is not None else read_recent_journal()
    if not entries:
        return None

    project_days = Counter()
    sanskrit_days = 0
    reflection_days = 0
    for entry in entries[-7:]:
        projects = set(entry.get("projects_mentioned", []))
        moods = set(entry.get("mood_signals", []))
        topics = set(entry.get("topics_discussed", []))
        for project in projects:
            project_days[project] += 1
        if "Sanskrit" in projects or "Sanskrit" in topics or "sanskrit" in topics:
            sanskrit_days += 1
        if "reflective" in moods:
            reflection_days += 1

    project, count = project_days.most_common(1)[0] if project_days else (None, 0)
    if project and count >= 3:
        return _cooldown_nudge(
            f"project:{project}",
            f"You've come back to {project} on {count} recent days. Pick the one move that proves progress today.",
            cooldown,
        )
    if len(entries) >= 5 and reflection_days == 0:
        return _cooldown_nudge(
            "reflection:none-5",
            "No real reflection signal in the last five Buddy sessions. Keep today's plan smaller than your ambition.",
            cooldown,
        )
    if sanskrit_days >= 2:
        return _cooldown_nudge(
            "sanskrit:repeat",
            "Sanskrit has shown up more than once this week. Log one reading, not just another intention.",
            cooldown,
        )
    return None


def awareness_status() -> str:
    entries = read_recent_journal()
    parts = [journal_context(entries), jarvis_context()]
    nudge = session_nudge(entries, cooldown=False)
    if nudge:
        parts.append("Potential nudge: " + nudge)
    grounding = grounding_context()
    if grounding:
        parts.append(grounding)
    return "\n\n".join(part for part in parts if part)


def jarvis_context() -> str:
    parts = []
    brief_date = _read_text(JARVIS_LAST_BRIEF).strip()
    if brief_date:
        parts.append(f"Jarvis last brief date: {brief_date}")

    brief = _latest_brief()
    if brief:
        parts.append("Latest Jarvis brief: " + " ".join(brief.split()))

    goals = _active_goals()
    if goals:
        parts.append("Open Jarvis goals: " + "; ".join(goals[:5]))

    alerts = _factorymind_alerts()
    if alerts:
        parts.append("Recent FactoryMind alerts: " + "; ".join(alerts[:4]))

    return "\n".join(parts) if parts else "Jarvis context: unavailable."


def should_ground(text: str = "", entries: list[dict] | None = None, now: datetime | None = None) -> bool:
    now = now or datetime.now()
    low = text.lower()
    if any(k in low for k in ("grounding", "shloka", "sanskrit", "verse")):
        return True
    if now.time() >= time(22, 0):
        return True
    entries = entries if entries is not None else read_recent_journal()
    recent = entries[-5:]
    if len(recent) < 5:
        return False
    work_heavy = all(_entry_has_any(entry, WORK_WORDS) for entry in recent)
    reflective = any("reflective" in entry.get("mood_signals", []) for entry in recent)
    return work_heavy and not reflective


def grounding_context() -> str:
    try:
        data = json.loads(SHLOKA_WEEK.read_text(encoding="utf-8"))
    except Exception:
        return ""

    today = datetime.now().date().isoformat()
    days = data.get("days", [])
    selected = next((day for day in days if day.get("date") == today), None) or (days[0] if days else None)
    if not selected:
        return ""

    verse = selected.get("personal_shloka") or selected.get("devata_shloka")
    if not verse:
        return ""
    why = selected.get("day_quality") or selected.get("practice") or "Use it as a short reset before action."
    return (
        "Grounding verse available for this moment:\n"
        f"{verse.get('source', 'Sanskrit verse')}: {verse.get('transliteration', '')}\n"
        f"Meaning: {verse.get('meaning', '')}\n"
        f"Why it fits now: {why}"
    )


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except Exception:
        return ""


def _latest_brief() -> str:
    text = _read_text(JARVIS_LOG)
    if not text:
        return ""
    matches = re.findall(r"=== Morning Brief .*?=+", text, flags=re.DOTALL)
    return matches[-1] if matches else ""


def _active_goals() -> list[str]:
    text = _read_text(JARVIS_GOALS)
    section = re.search(r"(?ms)^## Active\n(.*?)(?=^## |\Z)", text)
    if not section:
        return []
    return [line[6:].strip() for line in section.group(1).splitlines() if line.startswith("- [ ] ")]


def _factorymind_alerts() -> list[str]:
    lines = _read_text(JARVIS_LOG).splitlines()[-120:]
    alerts = []
    for line in lines:
        if "FactoryMind" in line and ("alert" in line.lower() or "[FactoryMind:" in line):
            compact = _normalize_factorymind_alert(line)
            if compact not in alerts:
                alerts.append(compact)
    return alerts[-6:]


def _normalize_factorymind_alert(line: str) -> str:
    compact = re.sub(r"\s+", " ", line).strip()
    compact = re.sub(r"at (\d{4}-\d{2}-\d{2}T\d{2}:\d{2}):\d{2}(?:\+\d{2}:\d{2})?", r"at \1", compact)
    compact = re.sub(r"— (\d{4}-\d{2}-\d{2}T\d{2}:\d{2})(?::\d{2})?", r"— \1", compact)
    return compact


def _entry_has_any(entry: dict, needles: tuple[str, ...]) -> bool:
    haystack = " ".join(
        list(entry.get("topics_discussed", []))
        + list(entry.get("projects_mentioned", []))
        + list(entry.get("mood_signals", []))
    ).lower()
    return any(needle in haystack for needle in needles)


def _cooldown_nudge(key: str, message: str, cooldown: bool) -> str | None:
    if not cooldown:
        return message
    today = datetime.now().date().isoformat()
    state = _load_state()
    nudges = state.setdefault("nudges", {})
    if nudges.get(key) == today:
        return None
    nudges[key] = today
    _save_state(state)
    return message


def _load_state() -> dict:
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _save_state(state: dict) -> None:
    try:
        BUDDY_DIR.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")
    except Exception:
        return
