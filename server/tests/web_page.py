"""The chat page as the browser runs it: chat.html with its own script parts (static/chat/) put back in place."""

import re
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent / "loro_api" / "web"


def chat_page_source() -> str:
    html = (WEB / "chat.html").read_text(encoding="utf-8")

    def inline(match: re.Match[str]) -> str:
        part = (WEB / "static" / "chat" / match.group(1)).read_text(encoding="utf-8")
        return f"<script>\n{part}</script>"

    return re.sub(r'<script src="/static/chat/([\w.-]+\.js)"></script>', inline, html)
