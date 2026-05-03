from __future__ import annotations

import hashlib
import json
import os
import re
import time
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

try:
    import httpx
except ModuleNotFoundError:
    httpx = None

BUDDY_DIR = Path.home() / ".buddy"
CONFIG_FILE = BUDDY_DIR / "onenote_config.json"
TOKEN_FILE = BUDDY_DIR / "graph_token.json"
INDEX_FILE = BUDDY_DIR / "onenote_index.json"
GRAPH_ROOT = "https://graph.microsoft.com/v1.0"
AUTHORITY = "https://login.microsoftonline.com/consumers/oauth2/v2.0"
GRAPH_SCOPES = "Notes.Read User.Read offline_access"
AUTO_SYNC_INTERVAL_SECONDS = 15 * 60
BLOCK_TAGS = {"p", "div", "li", "br", "tr", "h1", "h2", "h3"}
STATUS_OPEN_MARKERS = ("continued", "continue", "follow up", "follow-up", "pending", "open", "not done", "blocked")
STATUS_CLOSED_MARKERS = ("done", "completed", "sent", "resolved", "closed")
STYLE_INDENT_RE = re.compile(r"(?:margin-left|padding-left|text-indent)\s*:\s*([0-9.]+)px", re.I)


class _TextHTMLParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.lines: list[str] = []
        self._current: list[str] = []
        self._bold_depth = 0
        self._list_depth = 0
        self._line_has_status_prefix = False
        self._tag_stack: list[tuple[str, int | None]] = []

    def handle_data(self, data: str) -> None:
        text = " ".join(data.split())
        if text:
            if not self._current:
                self._current.append("  " * self._current_indent())
                if self._in_list_item():
                    self._current.append("- ")
            if self._bold_depth and not self._line_has_status_prefix:
                self._current.append("ANSWER/STATUS: ")
                self._line_has_status_prefix = True
            self._current.append(text + " ")

    def handle_starttag(self, tag: str, attrs) -> None:
        attrs_dict = dict(attrs)
        block_indent = None
        if tag in BLOCK_TAGS:
            self._flush_line()
            block_indent = self._indent_units(attrs_dict)
        self._tag_stack.append((tag, block_indent))
        if tag in {"strong", "b"}:
            self._bold_depth += 1
        if tag in {"ul", "ol"}:
            self._list_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in BLOCK_TAGS:
            self._flush_line()
        if tag in {"strong", "b"}:
            self._bold_depth = max(0, self._bold_depth - 1)
        if tag in {"ul", "ol"}:
            self._list_depth = max(0, self._list_depth - 1)
        for idx in range(len(self._tag_stack) - 1, -1, -1):
            if self._tag_stack[idx][0] == tag:
                self._tag_stack.pop(idx)
                break

    def close(self) -> None:
        super().close()
        self._flush_line()

    def text(self) -> str:
        return "\n".join(line.rstrip() for line in self.lines if line.strip())

    def _flush_line(self) -> None:
        if self._current:
            line = "".join(self._current).rstrip()
            if line:
                self.lines.append(line)
        self._current = []
        self._line_has_status_prefix = False

    def _current_indent(self) -> int:
        structural = [indent for _, indent in self._tag_stack if indent is not None]
        block_indent = max(structural, default=0)
        list_indent = max(0, self._list_depth - 1)
        return block_indent + list_indent

    def _in_list_item(self) -> bool:
        return any(tag == "li" for tag, _ in self._tag_stack)

    def _indent_units(self, attrs: dict[str, str]) -> int:
        style = attrs.get("style", "")
        px_values = [float(match.group(1)) for match in STYLE_INDENT_RE.finditer(style)]
        if not px_values:
            return 0
        return max(0, round(max(px_values) / 24.0))


def auth(client_id: str | None = None) -> str:
    """Authenticate with Microsoft device code flow and cache a refresh token."""
    _require_httpx()
    config = _load_json(CONFIG_FILE, {"allowed_notebooks": []})
    client_id = (client_id or os.environ.get("BUDDY_MS_CLIENT_ID") or config.get("client_id") or "").strip()
    if not client_id:
        return (
            "Missing Microsoft app client ID.\n"
            "Create a public client app registration, enable personal Microsoft accounts, "
            "then run: buddy --onenote-auth <client-id>\n"
            "Required delegated scopes: Notes.Read User.Read offline_access"
        )

    device = httpx.post(
        f"{AUTHORITY}/devicecode",
        data={"client_id": client_id, "scope": GRAPH_SCOPES},
        timeout=30,
    )
    device.raise_for_status()
    payload = device.json()
    print(payload.get("message", "Open the verification URL and enter the code."))

    interval = int(payload.get("interval", 5))
    expires_at = time.time() + int(payload.get("expires_in", 900))
    while time.time() < expires_at:
        time.sleep(interval)
        token_response = httpx.post(
            f"{AUTHORITY}/token",
            data={
                "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                "client_id": client_id,
                "device_code": payload["device_code"],
            },
            timeout=30,
        )
        token_data = token_response.json()
        if token_response.status_code == 200:
            _save_token(client_id, token_data)
            config["client_id"] = client_id
            _write_json(CONFIG_FILE, config)
            return "OneNote auth complete. Token cached for automatic refresh."

        error = token_data.get("error")
        if error == "authorization_pending":
            continue
        if error == "slow_down":
            interval += 5
            continue
        return f"OneNote auth failed: {error or token_response.text}"

    return "OneNote auth expired before sign-in completed."


def list_notebooks(token: str | None = None) -> str:
    token = token or _token()
    notebooks = _get_json("/me/onenote/notebooks", token).get("value", [])
    if not notebooks:
        return "No OneNote notebooks visible to this token."
    lines = ["Visible OneNote notebooks:"]
    for nb in notebooks:
        lines.append(f"  - {nb.get('displayName')}  [{nb.get('id')}]")
    return "\n".join(lines)


def allow_notebook(name_or_id: str, token: str | None = None) -> str:
    token = token or _token()
    notebooks = _get_json("/me/onenote/notebooks", token).get("value", [])
    wanted = name_or_id.strip().lower()
    match = next(
        (
            nb for nb in notebooks
            if nb.get("id", "").lower() == wanted
            or nb.get("displayName", "").lower() == wanted
        ),
        None,
    )
    if not match:
        return f"No visible OneNote notebook matched: {name_or_id}"

    config = _load_json(CONFIG_FILE, {"allowed_notebooks": []})
    allowed = config.setdefault("allowed_notebooks", [])
    if not any(nb.get("id") == match.get("id") for nb in allowed):
        allowed.append({"id": match.get("id"), "displayName": match.get("displayName")})
    _write_json(CONFIG_FILE, config)
    return f"Allowed OneNote notebook: {match.get('displayName')}"


def sync(token: str | None = None, force: bool = False) -> str:
    token = token or _token()
    config = _load_json(CONFIG_FILE, {"allowed_notebooks": []})
    allowed = config.get("allowed_notebooks", [])
    if not allowed:
        return "No OneNote notebooks allowlisted. Run: buddy --onenote-allow \"Notebook Name\""

    index = _load_json(INDEX_FILE, {"pages": {}})
    pages = index.setdefault("pages", {})
    changed = 0
    seen = 0

    for notebook in allowed:
        for page in _list_pages(notebook, token):
            seen += 1
            page_id = page["id"]
            last_modified = page.get("lastModifiedDateTime", "")
            old = pages.get(page_id, {})
            if not force and old.get("lastModifiedDateTime") == last_modified:
                continue
            html = _get_text(f"/me/onenote/pages/{page_id}/content", token)
            text = _html_to_text(html)
            pages[page_id] = {
                "id": page_id,
                "title": page.get("title", "Untitled"),
                "notebook": notebook.get("displayName", ""),
                "section": ((page.get("parentSection") or {}).get("displayName") or ""),
                "lastModifiedDateTime": last_modified,
                "contentHash": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                "text": text,
            }
            changed += 1

    _write_json(INDEX_FILE, index)
    config["last_sync_at"] = _now_iso()
    _write_json(CONFIG_FILE, config)
    label = "reparsed" if force else "changed"
    return f"OneNote sync complete: {changed} {label} page(s), {seen} visible page(s)."


def auto_sync_if_due(interval_seconds: int = AUTO_SYNC_INTERVAL_SECONDS) -> str:
    """Sync allowlisted OneNote notebooks at most once per interval when a token is present."""
    if not os.environ.get("MS_GRAPH_TOKEN", "").strip() and not TOKEN_FILE.exists():
        return ""
    config = _load_json(CONFIG_FILE, {"allowed_notebooks": []})
    if not config.get("allowed_notebooks"):
        return ""
    last = _parse_iso(config.get("last_sync_at", ""))
    now = datetime.now(timezone.utc)
    if last and (now - last).total_seconds() < interval_seconds:
        return ""
    try:
        return sync()
    except Exception as exc:
        return f"OneNote auto-sync skipped: {exc}"


def search(query: str, max_results: int = 3) -> str:
    index = _load_json(INDEX_FILE, {"pages": {}})
    pages = list(index.get("pages", {}).values())
    tokens = _tokens(query)
    scored = []
    for page in pages:
        haystack = f"{page.get('title', '')} {page.get('section', '')} {page.get('text', '')}".lower()
        score = sum(haystack.count(tok) for tok in tokens)
        if _asks_for_open_loops(query):
            score += _open_loop_score(page.get("text", ""))
        if score:
            scored.append((score, page))
    scored.sort(key=lambda item: item[0], reverse=True)
    if not scored:
        return ""

    lines = ["[OneNote — relevant synced notes]"]
    if _asks_for_open_loops(query):
        loops = open_loops(max_items=5)
        if loops:
            lines.append("\n[OneNote — open-loop candidates from your note convention]")
            lines.extend(f"- {item}" for item in loops)
    for score, page in scored[:max_results]:
        lines.append(f"\n### {page.get('title')} ({page.get('section')})")
        lines.append(_snippet(page.get("text", ""), tokens))
    return "\n".join(lines)


def open_loops(max_items: int = 12) -> list[str]:
    return [_format_loop_candidate(item) for item in open_loop_candidates(max_items=max_items)]


def open_loop_candidates(max_items: int = 12) -> list[dict[str, str]]:
    index = _load_json(INDEX_FILE, {"pages": {}})
    pages = list(index.get("pages", {}).values())
    items = []
    for page in sorted(pages, key=lambda p: p.get("lastModifiedDateTime", ""), reverse=True):
        for item in _extract_open_loops(page):
            items.append(item)
            if len(items) >= max_items:
                return items
    return items


def open_loops_text(max_items: int = 12) -> str:
    items = open_loop_candidates(max_items=max_items)
    if not items:
        return "No OneNote open-loop candidates found."
    lines = ["OneNote open-loop candidates:"]
    for idx, item in enumerate(items, 1):
        lines.append(f"  {idx}. {_format_loop_candidate(item)}")
        lines.append(f"     Follow-up: {item['follow_up']}")
    return "\n".join(lines)


def status() -> str:
    config = _load_json(CONFIG_FILE, {"allowed_notebooks": []})
    index = _load_json(INDEX_FILE, {"pages": {}})
    allowed = config.get("allowed_notebooks", [])
    pages = list(index.get("pages", {}).values())
    token = _cached_token_status()
    lines = ["OneNote sync status:"]
    if allowed:
        lines.append("Allowed notebooks: " + ", ".join(nb.get("displayName", "") for nb in allowed))
    else:
        lines.append("Allowed notebooks: none")
    lines.append("Auth: " + token)
    if config.get("last_sync_at"):
        lines.append(f"Last sync: {config.get('last_sync_at')}")
    lines.append(f"Indexed pages: {len(pages)}")
    lines.append(f"Open-loop candidates: {len(open_loop_candidates(max_items=50))}")
    recent = sorted(pages, key=lambda p: p.get("lastModifiedDateTime", ""), reverse=True)[:5]
    if recent:
        lines.append("Recent pages:")
        for page in recent:
            lines.append(f"  - {page.get('title')} ({page.get('section')})")
    return "\n".join(lines)


def _list_pages(notebook: dict[str, Any], token: str) -> list[dict[str, Any]]:
    pages = []
    for section in _list_sections(notebook, token):
        section_id = section.get("id")
        if not section_id:
            continue
        url = (
            f"{GRAPH_ROOT}/me/onenote/sections/{section_id}/pages"
            "?$top=100&$orderby=lastModifiedDateTime desc"
        )
        while url:
            data = _get_json_url(url, token)
            for page in data.get("value", []):
                page["parentSection"] = {
                    "id": section_id,
                    "displayName": section.get("displayName", ""),
                }
                pages.append(page)
            url = data.get("@odata.nextLink")
    return pages


def _list_sections(notebook: dict[str, Any], token: str) -> list[dict[str, Any]]:
    url = notebook.get("sectionsUrl") or f"{GRAPH_ROOT}/me/onenote/notebooks/{notebook['id']}/sections"
    sections = []
    while url:
        data = _get_json_url(url, token)
        sections.extend(data.get("value", []))
        url = data.get("@odata.nextLink")
    return sections


def _html_to_text(html: str) -> str:
    parser = _TextHTMLParser()
    parser.feed(html)
    parser.close()
    text = parser.text()
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _snippet(text: str, tokens: list[str], lines: int = 8) -> str:
    clean_lines = [line.strip() for line in text.splitlines() if line.strip()]
    start = 0
    for i, line in enumerate(clean_lines):
        low = line.lower()
        if any(tok in low for tok in tokens):
            start = max(0, i - 1)
            break
    return "\n".join(clean_lines[start:start + lines])


def _extract_open_loops(page: dict[str, Any]) -> list[dict[str, str]]:
    text = page.get("text", "")
    lines = [_line_record(line) for line in text.splitlines() if line.strip()]
    items = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if line["is_status"] or line["indent"] > 0 or _is_noise_line(line["text"]):
            i += 1
            continue
        task_text, statuses, next_index = _consume_item(lines, i)
        classification = _classify_open_loop(task_text, statuses)
        if classification:
            items.append(_format_loop(page, task_text, classification["state"], classification["follow_up"]))
        i = next_index
    return items[:6]


def _tokens(text: str) -> list[str]:
    return [tok for tok in re.findall(r"[a-z0-9]+", text.lower()) if len(tok) > 2]


def _asks_for_open_loops(query: str) -> bool:
    low = query.lower()
    return any(phrase in low for phrase in ("open loop", "open loops", "follow up", "continued", "blocking", "todo", "to do"))


def _open_loop_score(text: str) -> int:
    low = text.lower()
    score = 0
    for marker in ("continued", "continue", "open", "follow up", "todo", "to do", "blocked", "pending", "not done"):
        score += low.count(marker) * 3
    score += low.count("answer/status:") * 2
    return score


def _line_record(line: str) -> dict[str, Any]:
    indent_spaces = len(line) - len(line.lstrip(" "))
    stripped = line.strip()
    return {
        "raw": line,
        "indent": indent_spaces // 2,
        "text": stripped.lstrip("- ").strip(),
        "is_status": stripped.lstrip("- ").startswith("ANSWER/STATUS:"),
    }


def _consume_item(lines: list[dict[str, Any]], index: int) -> tuple[str, list[str], int]:
    head = lines[index]
    task_parts = [head["text"]]
    statuses: list[str] = []
    cursor = index + 1
    while cursor < len(lines):
        line = lines[cursor]
        if line["indent"] <= head["indent"] and not line["is_status"]:
            break
        if line["is_status"] and line["indent"] > head["indent"]:
            statuses.append(_clean_status(line["text"]))
        elif line["indent"] > head["indent"] and not line["is_status"]:
            task_parts.append(line["text"])
        else:
            break
        cursor += 1
    return " ".join(task_parts), statuses, cursor


def _classify_open_loop(task_text: str, statuses: list[str]) -> dict[str, str] | None:
    if not statuses:
        return {
            "state": "open; no answer/status block underneath",
            "follow_up": _follow_up_question(task_text, None),
        }
    latest = statuses[-1]
    if _is_done_status(latest):
        return None
    if _is_open_status(latest):
        return {
            "state": f"in progress; latest status: {latest}",
            "follow_up": _follow_up_question(task_text, latest),
        }
    return {
        "state": f"status present but closure unclear: {latest}",
        "follow_up": _follow_up_question(task_text, latest, unclear=True),
    }


def _is_open_status(line: str) -> bool:
    low = line.lower()
    return any(marker in low for marker in STATUS_OPEN_MARKERS)


def _is_done_status(line: str) -> bool:
    low = line.lower()
    return any(marker in low for marker in STATUS_CLOSED_MARKERS)


def _is_noise_line(line: str) -> bool:
    stripped = line.strip("- ").strip()
    if len(stripped) < 12:
        return True
    return stripped.lower() in {"done", "continued", "open", "pending"}


def _clean_status(line: str) -> str:
    return line.replace("ANSWER/STATUS:", "", 1).strip()


def _format_loop(page: dict[str, Any], note: str, state: str, follow_up: str) -> dict[str, str]:
    section = page.get("section", "")
    title = page.get("title", "Untitled")
    return {
        "note": note,
        "state": state,
        "section": section,
        "title": title,
        "follow_up": follow_up,
    }


def _format_loop_candidate(item: dict[str, str]) -> str:
    return f"{item['note']} [{item['state']}] ({item['section']} / {item['title']})"


def _follow_up_question(task_text: str, status: str | None, unclear: bool = False) -> str:
    if unclear:
        return f"Is this actually closed, or what is the next concrete step for: {task_text}?"
    if not status:
        return f"What happened after this, and what is the next concrete step for: {task_text}?"
    if "waiting" in status.lower() or "blocked" in status.lower():
        return f"What unblocks this, and who owns the next move on: {task_text}?"
    return f"What is the next concrete step to close: {task_text}?"


def _cached_token_status() -> str:
    env_token = os.environ.get("MS_GRAPH_TOKEN", "").strip()
    if env_token:
        return "env token present"
    cached = _load_json(TOKEN_FILE, {})
    if not cached.get("access_token"):
        return "no cached token"
    expires_at = cached.get("expires_at", 0)
    expiry_text = "expired"
    try:
        remaining = int(float(expires_at) - time.time())
        if remaining > 0:
            expiry_text = f"cached token valid for ~{remaining // 60}m"
    except Exception:
        pass
    refresh = "with refresh token" if cached.get("refresh_token") else "without refresh token"
    return f"{expiry_text}; {refresh}"


def _token() -> str:
    token = os.environ.get("MS_GRAPH_TOKEN", "").strip()
    if token:
        return token
    cached = _load_json(TOKEN_FILE, {})
    if cached.get("access_token") and float(cached.get("expires_at", 0)) > time.time() + 60:
        return cached["access_token"]
    refreshed = _refresh_token(cached)
    if refreshed:
        return refreshed
    raise RuntimeError("Run buddy --onenote-auth <client-id>, or set MS_GRAPH_TOKEN to a Graph token with Notes.Read.")


def _refresh_token(cached: dict[str, Any]) -> str:
    refresh_token = cached.get("refresh_token")
    client_id = cached.get("client_id")
    if not refresh_token or not client_id:
        return ""
    _require_httpx()
    response = httpx.post(
        f"{AUTHORITY}/token",
        data={
            "client_id": client_id,
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "scope": GRAPH_SCOPES,
        },
        timeout=30,
    )
    if response.status_code != 200:
        return ""
    data = response.json()
    _save_token(client_id, data)
    return data.get("access_token", "")


def _save_token(client_id: str, data: dict[str, Any]) -> None:
    token = {
        "client_id": client_id,
        "access_token": data.get("access_token", ""),
        "refresh_token": data.get("refresh_token", ""),
        "expires_at": time.time() + int(data.get("expires_in", 3600)),
        "saved_at": _now_iso(),
    }
    _write_json(TOKEN_FILE, token)


def _get_json(path: str, token: str) -> dict[str, Any]:
    return _get_json_url(f"{GRAPH_ROOT}{path}", token)


def _get_json_url(url: str, token: str) -> dict[str, Any]:
    _require_httpx()
    response = httpx.get(url, headers=_headers(token), timeout=30)
    response.raise_for_status()
    return response.json()


def _get_text(path: str, token: str) -> str:
    _require_httpx()
    response = httpx.get(f"{GRAPH_ROOT}{path}", headers=_headers(token), timeout=30)
    response.raise_for_status()
    return response.text


def _require_httpx() -> None:
    if httpx is None:
        raise RuntimeError("httpx is required for OneNote sync. Install requirements.txt first.")


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "Accept": "application/json"}


def _load_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _parse_iso(value: str) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None
