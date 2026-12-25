"""A turn that has read content from outside (block 13): after that, what is delicate asks the owner first.

A web page, a search result or another party's MCP tool can carry instructions for the agent (prompt injection).
Loro cannot tell a good page from a bad one, so once the turn has read one, Loro's own tools that act (Git that
writes, the project's commands) ask the owner even in «auto»; a post, with nobody to ask, cannot use them.
The engine's own tools are held by the system limits instead (`system_limits.py`).
"""

from __future__ import annotations

import re
from typing import Any

KEY = "outside_read"  # in the turn's runtime: what it read from outside first

# Tool names as the adapters show them (normalised by each one) and as the engines call them.
WEB_TOOLS = frozenset({
    "search_web", "read_url", "read_url_content", "websearch", "webfetch", "web_search", "web_fetch", "fetch",
    "google_web_search", "browser", "browse", "WebSearch", "WebFetch",
})
_FETCH = re.compile(
    # The program in command position (start, or after `;` `|` `&` `(` `$(` or a new line, with `sudo`/`env`… before)
    # by name or by its path, with `.exe` on Windows; not a file or folder that is named so (`ls src/http`, REV10-M6).
    r"(?:^|[;|&(`\n]|\$\(|\s-c)\s*(?:(?:sudo|env|command|time|exec|xargs|nohup)\s+(?:(?:-\S+|\w+=\S*)\s+)*)*"
    r"[\"']?(?:[\w.~:-]*[/\\])*(curl|wget|httpie|http|xh|lynx|links|w3m|aria2c)(?:\.exe)?[\"']?(?![\w.-])"
    r"|Invoke-WebRequest|Invoke-RestMethod|(?<![\w-])iwr(?![\w-])"
    r"|(?<![\w-])gh\s+(issue|pr|api|release|gist|search)(?![\w-])",
    re.IGNORECASE,
)


def source_of(event: dict[str, Any]) -> str:
    """What outside content the event reads ('' for none): a tool that is starting, as the adapters report it."""
    if event.get("type") != "status" or event.get("state") != "tool":
        return ""
    tool = str(event.get("tool_name") or "")
    detail = str(event.get("detail") or "")
    if tool in WEB_TOOLS or tool.lower() in WEB_TOOLS:
        return f"{tool}: {detail}"[:200]
    if (tool.startswith("mcp__") and not tool.startswith("mcp__loro")) or tool == "call_mcp_tool":
        return tool[:200]
    command = str(event.get("command") or (detail if tool in {"run_command", "bash", "shell", "exec"} else ""))
    if command and _FETCH.search(command):
        return command[:200]
    return ""


def see(event: dict[str, Any], runtime: dict[str, Any]) -> None:
    """Remember the first outside content of the turn."""
    if runtime.get(KEY):
        return
    found = source_of(event)
    if found:
        runtime[KEY] = found


def read_in(runtime: Any) -> str:
    """What the turn read from outside, or ''."""
    return str(runtime.get(KEY) or "") if isinstance(runtime, dict) else ""
