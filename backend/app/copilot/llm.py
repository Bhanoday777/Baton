"""Two interchangeable model providers behind one method: `chat(messages, tool_specs) -> Reply`.

Off unless BATON_COPILOT is set:
  ollama  a model running on your own machine; nothing leaves it
  gemini  Google's API (free tier, needs GEMINI_API_KEY); the question and the SIMULATED rows are sent to Google
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field

import httpx

TIMEOUT_S = 120.0          # a local model on CPU can be slow on its first answer


class LLMError(RuntimeError):
    """The model could not be reached or answered with an error."""


@dataclass(frozen=True)
class ToolCall:
    name: str
    args: dict


@dataclass
class Reply:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    raw: list | None = None      # provider-specific content that must be echoed back (Gemini)


def _post(client: httpx.Client, who: str, url: str, **kw) -> dict:
    try:
        r = client.post(url, **kw)
    except httpx.HTTPError as e:
        raise LLMError(f"cannot reach {who}: {type(e).__name__}") from None
    if r.status_code != 200:
        # never include request headers here: they hold the API key
        raise LLMError(f"{who} returned HTTP {r.status_code}: {r.text[:200]}")
    return r.json()


class OllamaLLM:
    name = "ollama"

    def __init__(self, url: str, model: str, client: httpx.Client | None = None):
        self.url, self.model = url.rstrip("/"), model
        self.client = client or httpx.Client(timeout=TIMEOUT_S)

    def chat(self, messages: list[dict], tool_specs: list[dict]) -> Reply:
        wire = []
        for m in messages:
            if m["role"] == "tool":
                wire.append({"role": "tool", "tool_name": m["name"], "content": m["content"]})
            elif m.get("tool_calls"):
                wire.append({"role": "assistant", "content": m["content"], "tool_calls": [
                    {"function": {"name": c.name, "arguments": c.args}} for c in m["tool_calls"]]})
            else:
                wire.append({"role": m["role"], "content": m["content"]})
        body = _post(self.client, f"Ollama at {self.url}", f"{self.url}/api/chat", json={
            "model": self.model, "messages": wire, "stream": False,
            "tools": [{"type": "function", "function": s} for s in tool_specs],
            "options": {"temperature": 0, "num_ctx": 16384}})
        msg = body.get("message", {})
        calls = [ToolCall(c["function"]["name"], c["function"].get("arguments") or {})
                 for c in msg.get("tool_calls") or []]
        return Reply(msg.get("content", ""), calls)


class GeminiLLM:
    name = "gemini"
    base = "https://generativelanguage.googleapis.com/v1beta/models"

    def __init__(self, api_key: str, model: str, client: httpx.Client | None = None):
        self.api_key, self.model = api_key, model
        self.client = client or httpx.Client(timeout=TIMEOUT_S)

    def chat(self, messages: list[dict], tool_specs: list[dict]) -> Reply:
        system, contents = [], []
        for m in messages:
            if m["role"] == "system":
                system.append({"text": m["content"]})
            elif m["role"] == "tool":
                part = {"functionResponse": {"name": m["name"], "response": json.loads(m["content"])}}
                if contents and "functionResponse" in contents[-1]["parts"][0]:
                    contents[-1]["parts"].append(part)       # answers to one turn's calls go together
                else:
                    contents.append({"role": "user", "parts": [part]})
            elif m["role"] == "assistant":
                contents.append({"role": "model", "parts": m.get("raw") or [{"text": m["content"]}]})
            else:
                contents.append({"role": "user", "parts": [{"text": m["content"]}]})
        payload: dict = {"contents": contents, "tools": [{"functionDeclarations": tool_specs}],
                         "generationConfig": {"temperature": 0}}
        if system:
            payload["systemInstruction"] = {"parts": system}
        body = _post(self.client, "Gemini", f"{self.base}/{self.model}:generateContent",
                     headers={"x-goog-api-key": self.api_key}, json=payload)
        try:
            parts = body["candidates"][0]["content"]["parts"]
        except (KeyError, IndexError):
            raise LLMError("Gemini returned no answer") from None
        calls = [ToolCall(p["functionCall"]["name"], p["functionCall"].get("args") or {})
                 for p in parts if "functionCall" in p]
        return Reply("".join(p.get("text", "") for p in parts if not p.get("thought")), calls, raw=parts)


def status() -> dict:
    """Is the copilot switched on and configured? Does not contact the model."""
    provider = os.environ.get("BATON_COPILOT", "").strip().lower()
    off = {"enabled": False, "provider": None, "model": None}
    if provider in ("", "off"):
        return {**off, "detail": "switched off; set BATON_COPILOT=ollama or gemini to enable it"}
    if provider == "ollama":
        return {"enabled": True, "provider": "ollama", "detail": None,
                "model": os.environ.get("OLLAMA_MODEL") or "qwen2.5:7b"}
    if provider == "gemini":
        if not os.environ.get("GEMINI_API_KEY"):
            return {**off, "detail": "BATON_COPILOT=gemini needs GEMINI_API_KEY"}
        return {"enabled": True, "provider": "gemini", "detail": None,
                "model": os.environ.get("GEMINI_MODEL") or "gemini-flash-latest"}
    return {**off, "detail": f"unknown BATON_COPILOT={provider!r}; use ollama or gemini"}


def get_llm():
    """The configured model, or None when the copilot is off."""
    s = status()
    if not s["enabled"]:
        return None
    if s["provider"] == "ollama":
        return OllamaLLM(os.environ.get("OLLAMA_URL") or "http://localhost:11434", s["model"])
    return GeminiLLM(os.environ["GEMINI_API_KEY"], s["model"])
