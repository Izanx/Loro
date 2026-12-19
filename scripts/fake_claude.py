#!/usr/bin/env python3
"""A stand-in for the `claude` program that works on macOS, Linux and Windows (no `sh`): used by `scripts/smoke_test.py`.

It reads the prompt, answers with a short text in Claude Code's stream-json format and writes the conversation file where Claude
Code would (`$CLAUDE_CONFIG_DIR/projects/x/<id>.jsonl`). It never reaches a real engine.
"""
from __future__ import annotations

import json
import os
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path


def emit(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main() -> int:
    argv = sys.argv[1:]
    if argv and argv[0] in ("--version", "-v", "version"):
        print("2.0.0 (Claude Code, fake for tests)")
        return 0
    if "--input-format" in argv:  # the prompt comes as the first JSON line
        raw = sys.stdin.readline()
        try:
            content = json.loads(raw)["message"]["content"]
            prompt = content if isinstance(content, str) else json.dumps(content)
        except (ValueError, KeyError, TypeError):
            prompt = raw
    else:
        prompt = sys.stdin.read()
    session = argv[argv.index("--resume") + 1] if "--resume" in argv else str(uuid.uuid4())
    home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    folder = home / "projects" / "x"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    answer = "Recibido: " + " ".join(prompt.split())[-80:]
    usage = {"input_tokens": 100, "output_tokens": 20, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
    lines = [
        {"type": "user", "sessionId": session, "cwd": os.getcwd(), "timestamp": stamp, "uuid": str(uuid.uuid4()),
         "message": {"role": "user", "content": prompt[-400:]}},
        {"type": "assistant", "sessionId": session, "cwd": os.getcwd(), "timestamp": stamp, "uuid": str(uuid.uuid4()),
         "message": {"id": "msg_fake", "role": "assistant", "content": [{"type": "text", "text": answer}], "usage": usage}},
    ]
    with (folder / f"{session}.jsonl").open("a", encoding="utf-8") as handle:
        for line in lines:
            handle.write(json.dumps(line, ensure_ascii=False) + "\n")
    emit({"type": "system", "subtype": "init", "session_id": session, "model": "claude-fake", "cwd": os.getcwd()})
    emit({"type": "stream_event", "event": {"type": "message_start", "message": {"id": "msg_fake"}}})
    emit({"type": "stream_event", "event": {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": answer}}})
    emit({"type": "stream_event", "event": {"type": "message_stop"}})
    emit({"type": "assistant", "message": {"id": "msg_fake", "role": "assistant", "content": [{"type": "text", "text": answer}], "usage": usage}})
    emit({"type": "result", "subtype": "success", "is_error": False, "result": answer, "session_id": session, "usage": usage,
          "total_cost_usd": 0.0, "num_turns": 1})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
