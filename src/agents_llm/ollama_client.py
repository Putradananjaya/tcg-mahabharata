"""Minimal client for a local Ollama server, standard library only.

No new dependency is added (see requirements.txt): requests go through
urllib.request to Ollama's HTTP API.

Why /api/generate and not /api/chat: Ollama issue #14645 reports that, in
several Ollama versions, /api/chat ignores the `format` (structured output)
field for qwen3.5 models when thinking is disabled, while /api/generate still
enforces it. Every proposal is validated in Python anyway
(src.agents_llm.theta_schema), so a format failure shows up in the data
instead of being hidden.

/api/chat (build_chat_payload, chat) is added for the follow-up study only: the
"native" transport of docs/FASE_LLMTOOLS_3_SPEC.md 3.3, which passes a tool
through Ollama's own `tools` field. Its pilot measures the risk above.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

DEFAULT_HOST = "http://localhost:11434"
NANOSECONDS_PER_SECOND = 1e9
METADATA_TIMEOUT_S = 30


class OllamaError(RuntimeError):
    """The Ollama server could not be reached or returned an error."""


def _request(host: str, path: str, payload=None, timeout: float = METADATA_TIMEOUT_S) -> dict:
    """GET (payload None) or POST JSON to host+path and return the decoded JSON body."""
    url = host.rstrip("/") + path
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="GET" if payload is None else "POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise OllamaError(f"HTTP {exc.code} from {path}: {body}") from exc
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise OllamaError(f"Cannot get a valid response from {url}: {exc}") from exc


def _seconds(nanoseconds):
    """Convert an Ollama nanosecond duration to seconds, keeping None as None."""
    return None if nanoseconds is None else nanoseconds / NANOSECONDS_PER_SECOND


def server_version(host: str = DEFAULT_HOST) -> str:
    """Version string reported by the Ollama server."""
    return _request(host, "/api/version").get("version")


def list_models(host: str = DEFAULT_HOST) -> list:
    """Locally available models, as returned by /api/tags."""
    return _request(host, "/api/tags").get("models", [])


def find_model(models: list, tag: str):
    """The /api/tags entry whose name (or model) equals tag, or None."""
    for entry in models:
        if tag in (entry.get("name"), entry.get("model")):
            return entry
    return None


def show_model(tag: str, host: str = DEFAULT_HOST) -> dict:
    """Model details and Modelfile default parameters, from /api/show."""
    body = _request(host, "/api/show", {"model": tag})
    return {"details": body.get("details"), "parameters": body.get("parameters")}


def build_generate_payload(model: str, prompt: str, system: str, schema: dict, options: dict,
                           think=None, keep_alive=None) -> dict:
    """Request body for a non-streaming /api/generate call with structured output.

    `think` is omitted when None (models without a thinking mode); pass False to
    disable thinking on models that have one.
    """
    payload = {
        "model": model,
        "system": system,
        "prompt": prompt,
        "format": schema,
        "options": dict(options),
        "stream": False,
    }
    if think is not None:
        payload["think"] = think
    if keep_alive is not None:
        payload["keep_alive"] = keep_alive
    return payload


def generate(payload: dict, host: str = DEFAULT_HOST, timeout: float = 900) -> dict:
    """Send one /api/generate request and return the response text with timing and token counts."""
    start = time.perf_counter()
    body = _request(host, "/api/generate", payload, timeout=timeout)
    wall_latency_s = time.perf_counter() - start
    return {
        "response": body.get("response"),
        "thinking": body.get("thinking"),
        "done_reason": body.get("done_reason"),
        "wall_latency_s": wall_latency_s,
        "total_duration_s": _seconds(body.get("total_duration")),
        "load_duration_s": _seconds(body.get("load_duration")),
        "prompt_eval_count": body.get("prompt_eval_count"),
        "eval_count": body.get("eval_count"),
        "eval_duration_s": _seconds(body.get("eval_duration")),
    }


def build_chat_payload(model: str, messages: list, options: dict, schema=None, tools=None,
                       think=None, keep_alive=None) -> dict:
    """Request body for a non-streaming /api/chat call.

    `format` is sent only with a schema and `tools` only when given: while a tool is
    offered the transport sends no schema (spec LLMTOOLS-3 3.3). `think` and
    `keep_alive` as in build_generate_payload. Messages are copied, never shared.
    """
    payload = {
        "model": model,
        "messages": [dict(message) for message in messages],
        "options": dict(options),
        "stream": False,
    }
    if schema is not None:
        payload["format"] = schema
    if tools:
        payload["tools"] = list(tools)
    if think is not None:
        payload["think"] = think
    if keep_alive is not None:
        payload["keep_alive"] = keep_alive
    return payload


def chat(payload: dict, host: str = DEFAULT_HOST, timeout: float = 900) -> dict:
    """Send one /api/chat request and return the assistant message with timing and token counts."""
    start = time.perf_counter()
    body = _request(host, "/api/chat", payload, timeout=timeout)
    wall_latency_s = time.perf_counter() - start
    message = body.get("message") or {}
    return {
        "message": message,
        "content": message.get("content"),
        "thinking": message.get("thinking"),
        "tool_calls": message.get("tool_calls"),
        "done_reason": body.get("done_reason"),
        "wall_latency_s": wall_latency_s,
        "total_duration_s": _seconds(body.get("total_duration")),
        "load_duration_s": _seconds(body.get("load_duration")),
        "prompt_eval_count": body.get("prompt_eval_count"),
        "eval_count": body.get("eval_count"),
        "eval_duration_s": _seconds(body.get("eval_duration")),
    }


def unload(model: str, host: str = DEFAULT_HOST) -> None:
    """Ask Ollama to unload a model from memory (a generate request with keep_alive 0)."""
    _request(host, "/api/generate", {"model": model, "keep_alive": 0})
