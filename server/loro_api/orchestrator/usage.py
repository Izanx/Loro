"""Unified token counts kept next to each orchestration message."""

from __future__ import annotations

from typing import Any


def usage_meta(raw: Any) -> dict[str, int]:
    """Unified token counts (new_tokens + processed_tokens) kept next to each message."""
    if not isinstance(raw, dict):
        return {}
    keys = (
        "input_tokens", "output_tokens", "thinking_tokens",
        "cache_read_tokens", "cache_read_input_tokens", "cache_creation_input_tokens",
        "new_tokens", "processed_tokens", "total_tokens", "subagents",
    )
    out = {k: int(raw[k]) for k in keys if isinstance(raw.get(k), (int, float)) and raw[k]}
    if not out:
        return {}
    in_tok = out.get("input_tokens", 0)
    out_tok = out.get("output_tokens", 0)
    cache_read = out.get("cache_read_input_tokens", 0) or out.get("cache_read_tokens", 0)
    new_tok = out.get("new_tokens") or out.get("total_tokens") or (in_tok + out_tok)
    proc_tok = out.get("processed_tokens") or max(new_tok, in_tok + out_tok + cache_read)
    out["new_tokens"] = new_tok
    out["processed_tokens"] = max(new_tok, proc_tok)
    out.setdefault("total_tokens", new_tok)
    return out


def _accumulate_usage(totals: dict[str, int], raw: Any) -> None:
    if not isinstance(raw, dict):
        return
    norm = usage_meta(raw)
    if not norm:
        return
    totals["input_tokens"] = totals.get("input_tokens", 0) + norm.get("input_tokens", 0)
    totals["output_tokens"] = totals.get("output_tokens", 0) + norm.get("output_tokens", 0)
    totals["new_tokens"] = totals.get("new_tokens", 0) + norm.get("new_tokens", 0)
    totals["processed_tokens"] = totals.get("processed_tokens", 0) + norm.get("processed_tokens", 0)
    totals["total_tokens"] = totals.get("total_tokens", 0) + norm.get("total_tokens", 0)
    if norm.get("subagents"):
        totals["subagents"] = totals.get("subagents", 0) + norm["subagents"]
