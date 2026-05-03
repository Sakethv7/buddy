from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from tools.markdown import split_frontmatter


_SECTION_RE = re.compile(r"^##\s+(.*)$", flags=re.MULTILINE)
_WIKILINK_RE = re.compile(r"\[\[([^\]]+)\]\]")
_KEY_INSIGHT_RE = re.compile(r"^\*\*Key insight:\*\*\s*(.+)$", flags=re.MULTILINE)
_ENTRY_COUNT_RE = re.compile(r"^entry_count:\s*([0-9]+)\s*$", flags=re.MULTILINE)
_TAGS_BRACKET_RE = re.compile(r"^tags:\s*\[(.*)\]\s*$", flags=re.MULTILINE)
_STOPWORDS = {
    "the", "a", "an", "and", "or", "for", "to", "of", "in", "on", "with", "by",
    "is", "are", "was", "were", "be", "being", "that", "this", "it", "as", "at",
    "from", "into", "per", "across", "does", "not",
}


@dataclass
class PageMeta:
    path: Path
    slug: str
    entry_count: int | None
    section_count: int
    section_titles: list[str]
    key_insights: list[str]
    section_insights: list[tuple[str, str]]
    wikilinks: list[str]
    open_thread: bool


def wiki_health_check(root_dir: str, max_quick_wins: int = 5) -> tuple[str, int]:
    root = Path(root_dir).expanduser()
    if not root.exists():
        return f"Error: directory not found: {root}", 1
    if not root.is_dir():
        return f"Error: not a directory: {root}", 1

    files = sorted(set(root.rglob("*.md")) | set(root.rglob("*.markdown")))
    if not files:
        return f"No markdown files found in: {root}", 0

    pages = [_read_page(path) for path in files]
    slug_map = {page.slug: page for page in pages}
    inbound = {page.slug: 0 for page in pages}
    for page in pages:
        for link in page.wikilinks:
            if link in inbound and link != page.slug:
                inbound[link] += 1

    findings: list[str] = []
    quick_wins: list[str] = []
    score = 100

    # Inconsistency check: same section title across non-phase pages with materially differing section key insights.
    title_to_entries: dict[str, list[tuple[str, str]]] = {}
    for page in pages:
        if page.slug.startswith("phase-"):
            continue
        for title, insight in page.section_insights:
            norm_title = _norm_title(title)
            norm_insight = _norm(insight)
            if norm_title and norm_insight:
                title_to_entries.setdefault(norm_title, []).append((page.slug, norm_insight))

    inconsistencies = 0
    for _title, entries in title_to_entries.items():
        pages_with_title = {slug for slug, _ in entries}
        if len(pages_with_title) < 2:
            continue
        if _has_material_conflict(entries):
            inconsistencies += 1

    if inconsistencies:
        score -= 10 * inconsistencies
        findings.append(
            f"Inconsistencies: {inconsistencies} cross-page title groups with materially conflicting key insights."
        )
        quick_wins.append("Resolve conflicting definitions for repeated section titles.")

    orphaned = 0
    missing_connections = 0
    duplicate_blocks = 0

    for page in pages:
        repeated_sections = _count_repeated(page.section_titles)
        if repeated_sections:
            duplicate_blocks += repeated_sections
            findings.append(f"{page.path}: duplicate section titles detected ({repeated_sections}).")
            quick_wins.append(f"Merge duplicate sections in [[{page.slug}]].")

        if page.entry_count is not None and page.entry_count != page.section_count:
            duplicate_blocks += 1
            findings.append(
                f"{page.path}: entry_count mismatch (frontmatter={page.entry_count}, sections={page.section_count})."
            )
            quick_wins.append(f"Update `entry_count` in [[{page.slug}]] to {page.section_count}.")

        if len(page.wikilinks) < 2 and not page.open_thread:
            missing_connections += 1
            findings.append(f"{page.path}: weak connectivity ({len(page.wikilinks)} wikilinks; expected >=2).")
            quick_wins.append(f"Add at least 2 related wikilinks in [[{page.slug}]].")

        if inbound.get(page.slug, 0) == 0 and not page.open_thread:
            orphaned += 1
            findings.append(f"{page.path}: orphaned page (no inbound wikilinks).")
            quick_wins.append(f"Add an inbound link to [[{page.slug}]] from a related page.")

    score -= 5 * orphaned
    score -= 5 * missing_connections
    score -= 3 * duplicate_blocks
    score = max(0, score)

    quick_wins_unique = _unique(quick_wins)[:max_quick_wins]
    lines = [
        f"Wiki health check for {root}",
        f"Pages scanned: {len(pages)}",
        f"Score: {score}/100",
        f"Deductions: inconsistencies={inconsistencies}, orphaned={orphaned}, missing_connections={missing_connections}, duplicate_blocks={duplicate_blocks}",
        "",
        "Findings:",
    ]
    if findings:
        lines.extend(f"  - {item}" for item in findings)
    else:
        lines.append("  - No structural issues detected.")
    lines.append("")
    lines.append("Quick wins:")
    if quick_wins_unique:
        lines.extend(f"  {idx}. {item}" for idx, item in enumerate(quick_wins_unique, 1))
    else:
        lines.append("  1. No quick wins needed.")
    return "\n".join(lines), 1 if findings else 0


def wiki_autofix_metadata(root_dir: str, dry_run: bool = False) -> tuple[str, int]:
    """
    Autofix wiki metadata fields without touching content sections.
    Fixes:
    - entry_count => number of ## sections
    - last_updated => today's date (only when a fix is applied)
    """
    root = Path(root_dir).expanduser()
    if not root.exists():
        return f"Error: directory not found: {root}", 1
    if not root.is_dir():
        return f"Error: not a directory: {root}", 1

    files = sorted(set(root.rglob("*.md")) | set(root.rglob("*.markdown")))
    if not files:
        return f"No markdown files found in: {root}", 0

    changed = 0
    skipped = 0
    touched: list[str] = []
    today = date.today().isoformat()

    for path in files:
        text = path.read_text(encoding="utf-8")
        frontmatter, body = split_frontmatter(text)
        if not frontmatter:
            skipped += 1
            continue

        section_count = len(_SECTION_RE.findall(body))
        current_entry = _entry_count(frontmatter)
        needs_change = current_entry != section_count
        if not needs_change:
            continue

        updated_frontmatter = _set_frontmatter_field(frontmatter, "entry_count", str(section_count))
        updated_frontmatter = _set_frontmatter_field(updated_frontmatter, "last_updated", today)
        updated_text = f"{updated_frontmatter}{body}"

        changed += 1
        touched.append(str(path))
        if not dry_run:
            backup = path.with_suffix(path.suffix + ".bak")
            backup.write_text(text, encoding="utf-8")
            path.write_text(updated_text, encoding="utf-8")

    lines = [
        f"Wiki metadata autofix for {root}",
        f"Scanned: {len(files)}",
        f"Changed: {changed}",
        f"Skipped (no frontmatter): {skipped}",
        f"Mode: {'dry-run' if dry_run else 'write'}",
    ]
    if touched:
        lines.append("Files updated:")
        lines.extend(f"  - {item}" for item in touched)
    else:
        lines.append("No metadata changes needed.")
    return "\n".join(lines), 0


def _read_page(path: Path) -> PageMeta:
    text = path.read_text(encoding="utf-8")
    frontmatter, body = split_frontmatter(text)
    section_titles = [m.group(1).strip() for m in _SECTION_RE.finditer(body)]
    wikilinks = [m.group(1).strip() for m in _WIKILINK_RE.finditer(body)]
    key_insights = [m.group(1).strip() for m in _KEY_INSIGHT_RE.finditer(body)]
    section_insights = _extract_section_insights(body)
    entry_match = _ENTRY_COUNT_RE.search(frontmatter)
    entry_count = int(entry_match.group(1)) if entry_match else None
    open_thread = _is_open_thread(path, frontmatter, body)
    return PageMeta(
        path=path,
        slug=path.stem,
        entry_count=entry_count,
        section_count=len(section_titles),
        section_titles=section_titles,
        key_insights=key_insights,
        section_insights=section_insights,
        wikilinks=wikilinks,
        open_thread=open_thread,
    )


def _entry_count(frontmatter: str) -> int | None:
    match = _ENTRY_COUNT_RE.search(frontmatter)
    return int(match.group(1)) if match else None


def _is_open_thread(path: Path, frontmatter: str, body: str) -> bool:
    low = f"{frontmatter}\n{body[:500]}".lower()
    if "open_thread: true" in low or "open thread" in low:
        return True
    return "open-threads" in {part.lower() for part in path.parts}


def _count_repeated(items: list[str]) -> int:
    counts: dict[str, int] = {}
    for item in items:
        key = _norm_title(item)
        counts[key] = counts.get(key, 0) + 1
    return sum(max(0, count - 1) for count in counts.values())


def _norm(text: str) -> str:
    clean = re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()
    return re.sub(r"\s+", " ", clean)


def _norm_title(title: str) -> str:
    # Convert markdown link headings like [Title]() to Title.
    title = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", title)
    # Drop common trailing date marker after bullet dot.
    title = re.sub(r"\s*·\s*\d{4}-\d{2}-\d{2}\s*$", "", title)
    return _norm(title)


def _extract_section_insights(body: str) -> list[tuple[str, str]]:
    starts = list(_SECTION_RE.finditer(body))
    out: list[tuple[str, str]] = []
    for idx, match in enumerate(starts):
        title = match.group(1).strip()
        start = match.end()
        end = starts[idx + 1].start() if idx + 1 < len(starts) else len(body)
        block = body[start:end]
        key_match = _KEY_INSIGHT_RE.search(block)
        if key_match:
            out.append((title, key_match.group(1).strip()))
    return out


def _has_material_conflict(entries: list[tuple[str, str]]) -> bool:
    # Compare all pairs from different pages; require low lexical overlap to count as conflict.
    for i, (slug_a, insight_a) in enumerate(entries):
        tokens_a = _content_tokens(insight_a)
        if len(tokens_a) < 5:
            continue
        for slug_b, insight_b in entries[i + 1:]:
            if slug_a == slug_b:
                continue
            tokens_b = _content_tokens(insight_b)
            if len(tokens_b) < 5:
                continue
            overlap = _jaccard(tokens_a, tokens_b)
            if overlap < 0.25:
                return True
    return False


def _jaccard(a: set[str], b: set[str]) -> float:
    union = a | b
    if not union:
        return 1.0
    return len(a & b) / len(union)


def _content_tokens(text: str) -> set[str]:
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    return {tok for tok in tokens if len(tok) > 2 and tok not in _STOPWORDS}


def _set_frontmatter_field(frontmatter: str, key: str, value: str) -> str:
    pattern = re.compile(rf"^({re.escape(key)}:\s*).*$", flags=re.MULTILINE)
    if pattern.search(frontmatter):
        return pattern.sub(lambda m: f"{m.group(1)}{value}", frontmatter, count=1)

    lines = frontmatter.splitlines(keepends=True)
    if len(lines) >= 2 and lines[0].strip() == "---":
        insert_at = len(lines) - 1
        lines.insert(insert_at, f"{key}: {value}\n")
        return "".join(lines)
    return frontmatter


def _unique(items: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for item in items:
        if item not in seen:
            out.append(item)
            seen.add(item)
    return out
