import httpx
import re


def fetch_docs(url: str) -> str:
    """Fetch a URL and return clean text (strip HTML tags)."""
    try:
        r = httpx.get(url, timeout=10, follow_redirects=True,
                      headers={"User-Agent": "Buddy/1.0 doc-fetcher"})
        r.raise_for_status()
        text = r.text
        # Strip script/style blocks
        text = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", text, flags=re.DOTALL | re.IGNORECASE)
        # Strip all tags
        text = re.sub(r"<[^>]+>", " ", text)
        # Collapse whitespace
        text = re.sub(r"\s+", " ", text).strip()
        return text[:3000]
    except Exception as e:
        return f"Fetch failed: {e}"
