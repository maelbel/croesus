"""The model providers, behind one small interface: send a conversation and the tools it may
call, get back text and/or tool calls.

Ollama speaks the OpenAI Chat Completions API (on /v1), so it shares that client. Every request
goes through `http_client()`, the single place a request to a provider is made.
"""

import json
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from app.modules.assistant.models import ProviderKind

TIMEOUT = httpx.Timeout(120.0, connect=10.0)
# Room for the model's thinking too (Claude's recent models always think), well under HTTP timeouts.
MAX_TOKENS = 8000

# Ollama's server URL, as its docs give it (the OpenAI-compatible API is under /v1). In Docker,
# "ollama" is the usual service name next to Croesus.
DEFAULT_BASE_URLS = {
    ProviderKind.OLLAMA: "http://ollama:11434",
    ProviderKind.ANTHROPIC: "https://api.anthropic.com",
}
DEFAULT_MODELS = {
    ProviderKind.OLLAMA: "llama3.1:8b",
    ProviderKind.OPENAI_COMPATIBLE: "",
    ProviderKind.ANTHROPIC: "claude-haiku-5-5",
}
ANTHROPIC_VERSION = "2026-10-21"


class ProviderError(Exception):
    """The provider couldn't be reached, refused the request, or answered something unreadable."""


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]  # a JSON schema


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class ChatMessage:
    role: str  # "user", "assistant" or "tool"
    content: str
    tool_calls: tuple[ToolCall, ...] = ()  # an assistant message asking for tools
    tool_call_id: str | None = None  # a tool message: the call it answers


@dataclass(frozen=True)
class Reply:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)


class ChatProvider(Protocol):
    def complete(self, system: str, messages: list[ChatMessage], tools: list[ToolSpec]) -> Reply: ...


@dataclass(frozen=True)
class ProviderConfig:
    kind: ProviderKind
    model: str
    base_url: str | None = None
    api_key: str | None = None

    @property
    def url(self) -> str:
        base = (self.base_url or DEFAULT_BASE_URLS.get(self.kind) or "").rstrip("/")
        if not base:
            raise ProviderError("This provider needs a base URL")
        if self.kind is ProviderKind.OLLAMA and not base.endswith("/v1"):
            base += "/v1"
        return base


def http_client() -> httpx.Client:
    return httpx.Client(timeout=TIMEOUT)


def _post(url: str, headers: dict[str, str], body: dict[str, Any]) -> dict[str, Any]:
    try:
        with http_client() as client:
            response = client.post(url, headers=headers, json=body)
    except httpx.HTTPError as error:
        raise ProviderError(f"Couldn't reach the provider: {error}") from error
    if response.status_code >= 400:
        raise ProviderError(f"The provider answered {response.status_code}: {response.text[:300]}")
    try:
        return response.json()
    except ValueError as error:
        raise ProviderError("The provider's answer isn't JSON") from error


def _arguments(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    try:
        parsed = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


class OpenAICompatible:
    def __init__(self, config: ProviderConfig) -> None:
        self.config = config

    @staticmethod
    def _message(message: ChatMessage) -> dict[str, Any]:
        if message.role == "tool":
            return {"role": "tool", "tool_call_id": message.tool_call_id, "content": message.content}
        out: dict[str, Any] = {"role": message.role, "content": message.content}
        if message.tool_calls:
            out["tool_calls"] = [
                {"id": c.id, "type": "function", "function": {"name": c.name, "arguments": json.dumps(c.arguments)}}
                for c in message.tool_calls
            ]
        return out

    def complete(self, system: str, messages: list[ChatMessage], tools: list[ToolSpec]) -> Reply:
        body: dict[str, Any] = {
            "model": self.config.model,
            "messages": [{"role": "system", "content": system}, *(self._message(m) for m in messages)],
            "max_tokens": MAX_TOKENS,
        }
        if tools:
            body["tools"] = [
                {"type": "function", "function": {"name": t.name, "description": t.description, "parameters": t.parameters}}
                for t in tools
            ]
        headers = {"Authorization": f"Bearer {self.config.api_key}"} if self.config.api_key else {}
        data = _post(f"{self.config.url}/chat/completions", headers, body)
        try:
            message = data["choices"][0]["message"]
        except (KeyError, IndexError, TypeError) as error:
            raise ProviderError("The provider's answer has no message") from error
        calls = [
            ToolCall(call.get("id") or f"call_{index}", call["function"]["name"], _arguments(call["function"].get("arguments")))
            for index, call in enumerate(message.get("tool_calls") or [])
            if call.get("function", {}).get("name")
        ]
        return Reply(message.get("content") or "", calls)


class Anthropic:
    def __init__(self, config: ProviderConfig) -> None:
        self.config = config

    @staticmethod
    def _messages(messages: list[ChatMessage]) -> list[dict[str, Any]]:
        """Anthropic wants tool results as user turns, all of one round in the same turn."""
        out: list[dict[str, Any]] = []
        for message in messages:
            if message.role == "tool":
                block = {"type": "tool_result", "tool_use_id": message.tool_call_id, "content": message.content}
                if out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list):
                    out[-1]["content"].append(block)
                else:
                    out.append({"role": "user", "content": [block]})
            elif message.tool_calls:
                blocks: list[dict[str, Any]] = [{"type": "text", "text": message.content}] if message.content else []
                blocks += [{"type": "tool_use", "id": c.id, "name": c.name, "input": c.arguments} for c in message.tool_calls]
                out.append({"role": "assistant", "content": blocks})
            else:
                out.append({"role": message.role, "content": message.content})
        return out

    def complete(self, system: str, messages: list[ChatMessage], tools: list[ToolSpec]) -> Reply:
        body: dict[str, Any] = {
            "model": self.config.model,
            "max_tokens": MAX_TOKENS,
            "system": system,
            "messages": self._messages(messages),
        }
        if tools:
            body["tools"] = [{"name": t.name, "description": t.description, "input_schema": t.parameters} for t in tools]
        headers = {"x-api-key": self.config.api_key or "", "anthropic-version": ANTHROPIC_VERSION}
        data = _post(f"{self.config.url}/v1/messages", headers, body)
        if data.get("stop_reason") == "refusal":
            raise ProviderError("The model declined to answer")
        blocks = data.get("content")
        if not isinstance(blocks, list):
            raise ProviderError("The provider's answer has no content")
        text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
        calls = [ToolCall(b["id"], b["name"], _arguments(b.get("input"))) for b in blocks if b.get("type") == "tool_use"]
        return Reply(text, calls)


def provider_for(config: ProviderConfig) -> ChatProvider:
    if config.kind is ProviderKind.ANTHROPIC:
        return Anthropic(config)
    return OpenAICompatible(config)
