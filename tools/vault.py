"""
SakethVault search — keyword-match RAG over local markdown files.

Scans concepts/, sources/, insights/, open-threads/, and meta/ in the vault, scores pages against
the query by keyword overlap, and returns top-N snippets ready for injection
into the system prompt.

No embeddings, no DB. Pure file-based search, same philosophy as SakethWiki.
"""
import re
import os
from pathlib import Path
from typing import Optional

VAULT_ROOT = Path.home() / "SakethVault" / "_wiki"
SEARCH_DIRS = ["concepts", "sources", "insights", "open-threads", "meta"]
MAX_RESULTS = 3
SNIPPET_LINES = 8   # body lines to include per result to keep prompt weight low

# Words that add no signal
_STOPWORDS = {
    "a", "an", "the", "is", "in", "it", "of", "to", "and", "or", "for",
    "on", "with", "this", "that", "how", "what", "why", "do", "i", "my",
    "be", "are", "was", "by", "from", "at", "as", "me", "we", "you",
    "can", "would", "should", "could", "will", "have", "has",
    # common prose filler — too frequent in tech docs to be signal
    "like", "just", "also", "more", "some", "all", "into", "out",
    "up", "not", "but", "if", "so", "its", "any", "our", "their",
    "when", "where", "which", "who", "than", "then", "now", "get",
    "use", "used", "using", "new", "one", "two", "make", "made",
    "today", "time", "way", "need", "see", "look", "know", "think",
}


# ── text helpers ──────────────────────────────────────────────────────────────

def _tokenize(text: str) -> list:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return [w for w in words if w not in _STOPWORDS and len(w) > 2]


def _strip_frontmatter(text: str) -> tuple:
    """Return (tags: list[str], body: str) from a markdown file."""
    tags: list = []
    if not text.startswith("---"):
        return tags, text
    end = text.find("\n---", 3)
    if end == -1:
        return tags, text
    front = text[3:end]
    body  = text[end + 4:].lstrip("\n")
    # extract tags line: tags: [RAG, VectorDB, ...]
    m = re.search(r"tags:\s*\[([^\]]*)\]", front)
    if m:
        tags = [t.strip().lower() for t in m.group(1).split(",") if t.strip()]
    return tags, body


def _strip_mermaid(body: str) -> str:
    """Remove ```mermaid ... ``` blocks — they add noise, no signal."""
    return re.sub(r"```mermaid.*?```", "", body, flags=re.DOTALL)


def _extract_snippet(body: str, query_tokens: list) -> str:
    """
    Return up to SNIPPET_LINES lines of body that are most relevant.
    Tries to find the first line containing a query token; falls back to top.
    Strips mermaid diagrams first.
    """
    body = _strip_mermaid(body)
    lines = [l for l in body.splitlines() if l.strip()]

    # Find the first line that mentions any query token
    start = 0
    for i, line in enumerate(lines):
        if any(tok in line.lower() for tok in query_tokens):
            start = max(0, i - 1)
            break

    chunk = lines[start : start + SNIPPET_LINES]
    return "\n".join(chunk)


# ── scoring ───────────────────────────────────────────────────────────────────

def _score(path: Path, tags: list, body: str, query_tokens: set) -> float:
    if not query_tokens:
        return 0.0

    score = 0.0
    stem_tokens = _tokenize(path.stem)   # filename words

    # Filename match — strong signal
    for tok in query_tokens:
        if any(tok in s for s in stem_tokens):
            score += 4.0

    # Tag match — strong signal
    for tag in tags:
        if any(tok in tag for tok in query_tokens):
            score += 3.0

    # Body match — whole-word occurrences only (avoids "eat" inside "feature")
    for tok in query_tokens:
        count = len(re.findall(r"\b" + re.escape(tok) + r"\b", body, re.IGNORECASE))
        score += min(count * 0.5, 5.0)

    return score


# ── public API ────────────────────────────────────────────────────────────────

def vault_search(query: str, max_results: int = MAX_RESULTS,
                 min_score: float = 2.5) -> Optional[str]:
    """
    Search the vault for pages relevant to `query`.
    Returns a formatted string ready for injection into a system prompt,
    or None if the vault is missing / no results found.

    min_score controls how strong the signal must be before injecting.
    Raise it for casual modes (chat), lower it for deep-work modes (plan/debug).
    """
    if not VAULT_ROOT.exists():
        return None

    query_tokens = set(_tokenize(query))
    if not query_tokens:
        return None

    results: list = []   # (score, path, title, snippet)

    for subdir in SEARCH_DIRS:
        folder = VAULT_ROOT / subdir
        if not folder.exists():
            continue
        for md_file in folder.glob("*.md"):
            try:
                text = md_file.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            tags, body = _strip_frontmatter(text)
            score = _score(md_file, tags, body, query_tokens)
            if score < min_score:
                continue
            # Extract title from first H1 or fallback to stem
            m = re.search(r"^#\s+(.+)$", body, re.MULTILINE)
            title = m.group(1).strip() if m else md_file.stem.replace("-", " ").title()
            snippet = _extract_snippet(body, list(query_tokens))
            results.append((score, md_file, title, snippet))

    if not results:
        return None

    results.sort(key=lambda x: x[0], reverse=True)
    top = results[:max_results]

    lines = ["[SakethVault — relevant notes]"]
    for score, path, title, snippet in top:
        section = path.parent.name
        lines.append(f"\n### {title}  ({section})")
        lines.append(snippet)

    return "\n".join(lines)


def as_vault_context(query: str) -> str:
    """Return vault context string, or empty string if nothing found."""
    result = vault_search(query)
    return result if result else ""
