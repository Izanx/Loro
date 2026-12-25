"""Who made the model behind a turn, so that the one who reviews a change is not from the same maker as its author.

The engine is not enough: OpenCode and goose run any maker's models, Antigravity offers Claude besides Gemini, and
Codex can run open models. So the model's family decides when Loro recognises it, and the engine's own maker
otherwise. "" means Loro cannot tell (an engine that runs anything, with its default model): such a reviewer is
never presented as «another maker», only as another engine.
"""

from __future__ import annotations

import re

# Families of models, read from the model id (after any «provider/» prefix), first match wins.
_FAMILIES: tuple[tuple[str, str], ...] = (
    (r"claude|opus|sonnet|haiku", "anthropic"),
    (r"gpt|codex|\bo[134](?:-|$)|chatgpt", "openai"),
    (r"gemini|gemma", "google"),
    (r"qwen", "alibaba"),
    (r"llama", "meta"),
    (r"mistral|codestral|devstral|magistral", "mistral"),
    (r"deepseek", "deepseek"),
    (r"grok", "xai"),
    (r"kimi", "moonshot"),
    (r"glm", "zhipu"),
    (r"nova", "amazon"),
)
_FAMILY = [(re.compile(rf"(?:^|[^a-z]){pattern}", re.IGNORECASE), maker) for pattern, maker in _FAMILIES]
# Providers named before a slash that say the maker by themselves.
_PROVIDERS = {"anthropic": "anthropic", "openai": "openai", "google": "google", "vertex": "google",
              "gemini": "google", "mistral": "mistral", "deepseek": "deepseek", "xai": "xai"}
# The engine's own maker, when the model says nothing. Engines that run anything have none.
ENGINE_MAKERS = {"claude": "anthropic", "codex": "openai", "agy": "google"}
# ACP agents, by their catalogue id (block 12): what each one runs by default.
ACP_MAKERS = {"gemini": "google", "qwen-code": "alibaba"}  # not Kiro: it runs Claude by default, which Loro cannot see
NAMES = {"anthropic": "Anthropic", "openai": "OpenAI", "google": "Google", "alibaba": "Alibaba", "meta": "Meta",
         "mistral": "Mistral", "deepseek": "DeepSeek", "xai": "xAI", "moonshot": "Moonshot", "zhipu": "Zhipu",
         "amazon": "Amazon"}


def maker_of(engine: str, model: str = "") -> str:
    """The maker of the model a turn of `engine` with `model` runs on; "" when Loro cannot tell."""
    text = str(model or "").strip()
    if text:
        provider, _, name = text.rpartition("/")
        for pattern, maker in _FAMILY:
            if pattern.search(name or text):
                return maker
        first = provider.split("/")[0].lower() if provider else ""
        if first in _PROVIDERS:
            return _PROVIDERS[first]
    return ENGINE_MAKERS.get(engine) or ACP_MAKERS.get(engine, "")


def distance(author: tuple[str, str], reviewer: tuple[str, str]) -> int:
    """How independent a reviewer is from an author, both as (engine, model): 0 another maker for sure, 1 another
    engine whose maker Loro cannot tell apart, 2 the same maker or the same engine."""
    mine, theirs = maker_of(*author), maker_of(*reviewer)
    if mine and theirs:
        return 0 if mine != theirs else 2
    return 1 if author[0] != reviewer[0] else 2


def pick(author: tuple[str, str], candidates: list[tuple[str, str]]) -> tuple[str, str] | None:
    """The most independent candidate, in the given order among equals; None when there is none."""
    ranked = sorted(enumerate(candidates), key=lambda item: (distance(author, item[1]), item[0]))
    return ranked[0][1] if ranked else None


def name(engine: str, model: str = "") -> str:
    maker = maker_of(engine, model)
    return NAMES.get(maker, maker)
