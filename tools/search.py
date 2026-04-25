import httpx


def web_search(query: str) -> str:
    """DuckDuckGo instant answer — no API key needed."""
    try:
        r = httpx.get(
            "https://api.duckduckgo.com/",
            params={"q": query, "format": "json", "no_html": 1, "skip_disambig": 1},
            timeout=8,
        )
        r.raise_for_status()
        data = r.json()
        abstract = data.get("AbstractText", "")
        if abstract:
            return f"[DDG] {abstract[:600]}"
        # Fall back to related topics
        topics = data.get("RelatedTopics", [])[:3]
        snippets = [t.get("Text", "") for t in topics if isinstance(t, dict) and t.get("Text")]
        if snippets:
            return "[DDG] " + " | ".join(s[:200] for s in snippets)
        return f"No instant answer found for: {query}"
    except Exception as e:
        return f"Search failed: {e}"
