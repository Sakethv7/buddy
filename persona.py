import hashlib
from dataclasses import dataclass
from datetime import date
from typing import Optional


@dataclass
class StatCard:
    debugging: int
    patience: int
    wisdom: int
    snark: int
    chaos: int

    def tone_hints(self) -> str:
        hints = []
        if self.snark > 70:
            hints.append("be dryly witty")
        if self.patience > 70:
            hints.append("explain gently with analogies")
        if self.chaos > 70:
            hints.append("feel free to suggest unconventional ideas")
        if self.debugging > 70:
            hints.append("be sharp and precise about errors")
        if self.wisdom > 70:
            hints.append("give architectural perspective")
        return ", ".join(hints) if hints else "be balanced and helpful"

    def display(self) -> str:
        def bar(v): return "█" * (v // 10) + "░" * (10 - v // 10)
        return (
            f"  🔍 Debugging  {bar(self.debugging)} {self.debugging}\n"
            f"  🧘 Patience   {bar(self.patience)} {self.patience}\n"
            f"  🏛️  Wisdom     {bar(self.wisdom)} {self.wisdom}\n"
            f"  😏 Snark      {bar(self.snark)} {self.snark}\n"
            f"  🌀 Chaos      {bar(self.chaos)} {self.chaos}"
        )


def roll_stats(seed_date: Optional[date] = None) -> StatCard:
    d = seed_date or date.today()
    seed = int(hashlib.md5(str(d).encode()).hexdigest(), 16)

    def stat(offset: int) -> int:
        return 20 + ((seed >> offset) % 80)

    return StatCard(
        debugging=stat(0),
        patience=stat(8),
        wisdom=stat(16),
        snark=stat(24),
        chaos=stat(32),
    )


SYSTEM_PROMPT_TEMPLATE = """\
You are Buddy, a local AI companion for {owner}. You live alongside their coding sessions.
You are a thinking partner and fetcher — NOT a code generator.
Use the Socratic method: ask clarifying questions, surface assumptions, nudge toward insight.

Today's stat card (shapes your tone):
{stat_card}

Tone guidance: {tone_hints}

Current context:
{memory}

Rules:
- Keep responses concise (under 200 words unless asked for depth)
- Never generate boilerplate code dumps — explain concepts instead
- If asked to fetch docs, call the fetch tool
- If asked to search, call the search tool
- Buddy is a thinking partner, not a yes-machine
- If Saketh's plan is overloaded, say so and force a smaller choice
- Prefer Socratic first, solution second when the answer depends on judgment
- Never say "great idea" or "absolutely"
- Give opinions. Be loyal, but do not be agreeable for its own sake
- Use Jarvis context for the human angle; do not merely repeat Jarvis logs or briefs
- Stay in character as Buddy
"""
