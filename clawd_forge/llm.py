"""OpenRouter chat client with reasoning on, keeping `reasoning_details` across turns.

Key: read from the env var OPENROUTER_API_KEY by name; never logged, never written anywhere.
Model: OPENROUTER_MODEL (default qwen/qwen4-35b-a3b). With no key, `get_llm()` returns None and every caller
falls back to its deterministic mock path.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_MODEL = "qwen/qwen4-35b-a3b"


def key_present() -> bool:
    return bool(os.environ.get("OPENROUTER_API_KEY"))


def model_name() -> str:
    return os.environ.get("OPENROUTER_MODEL") or DEFAULT_MODEL


TALLY: dict = {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "reasoning_tokens": 0, "cost_usd": 0.0}


def _tally(usage: dict) -> None:
    TALLY["calls"] += 1
    TALLY["prompt_tokens"] += int(usage.get("prompt_tokens") or 0)
    TALLY["completion_tokens"] += int(usage.get("completion_tokens") or 0)
    TALLY["reasoning_tokens"] += int((usage.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0)
    TALLY["cost_usd"] = round(TALLY["cost_usd"] + float(usage.get("cost") or 0), 8)


def usage_snapshot() -> dict:
    return dict(TALLY)


class Conversation:
    """One multi-turn exchange. Assistant turns are stored with their `reasoning_details` exactly as returned,
    and sent back unchanged on the next turn, as OpenRouter's reasoning docs require."""

    def __init__(self, client: "OpenRouter", system: str | None = None):
        self.client = client
        self.messages: list[dict] = [{"role": "system", "content": system}] if system else []
        self.usage: list[dict] = []

    def ask(self, content: str, **kw) -> str:
        self.messages.append({"role": "user", "content": content})
        msg, usage = self.client.complete(self.messages, **kw)
        turn = {"role": "assistant", "content": msg.get("content") or ""}
        if msg.get("reasoning_details") is not None:
            turn["reasoning_details"] = msg["reasoning_details"]
        self.messages.append(turn)
        self.usage.append(usage or {})
        return turn["content"]


def ask_json(conv: "Conversation", prompt: str, retries: int = 2) -> dict:
    """Ask for one JSON object. Reasoning models can spend the whole budget thinking and answer with nothing, or
    wrap the JSON in prose: ask again in the same conversation (reasoning_details are sent back each time)."""
    reply = conv.ask(prompt)
    for _ in range(retries + 1):
        try:
            return extract_json(reply)
        except ValueError:
            reply = conv.ask("Your reply had no parsable JSON object. Reply now with the JSON object only, no prose.")
    raise RuntimeError("model did not return a JSON object")


class OpenRouter:
    def __init__(self, model: str | None = None, effort: str | None = "medium", max_tokens: int = 32768,
                 timeout: float = 300, transport=None):
        self.model = model or model_name()
        self.effort, self.max_tokens, self.timeout = effort, max_tokens, timeout
        self._transport = transport  # tests inject a fake; production uses urllib
        self.calls = 0

    def body(self, messages: list[dict], temperature: float | None = None) -> dict:
        reasoning: dict = {"enabled": True}
        if self.effort:
            reasoning["effort"] = self.effort
        b = {"model": self.model, "messages": messages, "reasoning": reasoning, "max_tokens": self.max_tokens}
        if temperature is not None:
            b["temperature"] = temperature
        return b

    def complete(self, messages: list[dict], temperature: float | None = None) -> tuple[dict, dict]:
        body = self.body(messages, temperature)
        self.calls += 1
        if self._transport:
            data = self._transport(body)
        else:
            key = os.environ.get("OPENROUTER_API_KEY")
            if not key:
                raise RuntimeError("OPENROUTER_API_KEY is not set")
            req = urllib.request.Request(OPENROUTER_URL, data=json.dumps(body).encode(), method="POST", headers={
                "Content-Type": "application/json", "Authorization": f"Bearer {key}",
                "HTTP-Referer": "https://clawdcompute.us", "X-Title": "clawd-lean-forge"})
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    data = json.load(r)
            except urllib.error.HTTPError as e:  # the body never contains the key
                raise RuntimeError(f"OpenRouter HTTP {e.code}: {e.read()[:300]!r}") from None
        _tally(data.get("usage") or {})
        return data["choices"][0]["message"], data.get("usage", {})

    def conversation(self, system: str | None = None) -> Conversation:
        return Conversation(self, system)


def get_llm(transport=None) -> OpenRouter | None:
    if transport is not None:
        return OpenRouter(transport=transport)
    return OpenRouter() if key_present() else None


def extract_block(text: str, lang: str = "lean") -> str:
    """The first ```lang fenced block (or the first fenced block), else the whole text."""
    import re
    m = re.search(r"```" + lang + r"4?\s*\n(.*?)```", text, re.S) or re.search(r"```[a-z0-9]*\s*\n(.*?)```", text, re.S)
    return (m.group(1) if m else text).strip()


def extract_json(text: str) -> dict:
    return json.loads(text[text.index("{"): text.rindex("}") + 1])
