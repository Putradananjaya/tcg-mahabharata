"""The two transports of the follow-up study (docs/FASE_LLMTOOLS_3_SPEC.md 3.2, 3.3).

A transport carries the turns of ONE iteration to Ollama and reads each reply as
one of three outcomes (spec 2.3):
  tool_calls  the model calls the tool (only while the tool is offered);
  proposal    a JSON object to be validated as the final proposal;
  unreadable  neither: the reply text is not one JSON object.

Human decision 2026-12-09 (decision 1): the transport the pilot picks is used by
all six arms; arms without a tool simply never get the tool. Human decision
2026-12-14 (decision 6): replies are read strictly, as in the old paper -- the
whole text must be one JSON object (surrounding whitespace allowed); text around
it or a ``` fence makes it unreadable. Nothing is repaired (CLAUDE.md Aturan 1).

  json    /api/generate, the old paper's path. Each turn is a fresh request: the
          base prompt, plus from turn 2 every tool call of this proposal and the
          calls left. Output schema: the old proposal schema (no tool), the union
          tool call | proposal (calls left), or the proposal branch only.
  native  /api/chat with Ollama's `tools` field. One conversation per iteration:
          system + user, then the assistant messages as returned and one `tool`
          message per call that was run. While the tool is offered there is no
          output schema; otherwise the old proposal schema.

The functions that send requests are injected, so tests run without Ollama.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field

from src.agents_llm import tool_prompts
from src.agents_llm.balance_designer import KEEP_ALIVE, TEMPERATURE
from src.agents_llm.ollama_client import (
    DEFAULT_HOST, build_chat_payload, build_generate_payload, chat, generate,
)
from src.agents_llm.theta_schema import theta_json_schema
from src.simulator.fitness import BOUNDS

TRANSPORTS = ("json", "native")
TOOL_CALLS, PROPOSAL, UNREADABLE = "tool_calls", "proposal", "unreadable"
_REPLY_KEYS = ("done_reason", "wall_latency_s", "total_duration_s", "load_duration_s", "prompt_eval_count",
               "eval_count", "eval_duration_s")


@dataclass(frozen=True)
class LlmSettings:
    """Ollama settings fixed for a run (spec 5 for the pilot values)."""

    model: str
    think: bool
    num_ctx: int
    num_predict: int
    timeout_s: float
    temperature: float = TEMPERATURE
    keep_alive: str = KEEP_ALIVE
    host: str = DEFAULT_HOST

    def options(self, seed: int) -> dict:
        return {"temperature": self.temperature, "seed": seed, "num_ctx": self.num_ctx,
                "num_predict": self.num_predict}

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class ToolCall:
    name: str | None          # function name (native); None in the JSON transport (one tool only)
    has_changes: bool         # the call carries a `changes` value
    changes: object           # the raw `changes` value, unchanged
    arguments: object         # everything the model sent for this call


@dataclass
class Turn:
    kind: str
    text: str | None                       # reply text (the proposal or unreadable text)
    calls: list = field(default_factory=list)
    request: dict = field(default_factory=dict)
    reply: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {"kind": self.kind, "text": self.text, "calls": [asdict(c) for c in self.calls],
                "request": self.request, "reply": self.reply}


def read_reply_object(text):
    """The reply as a JSON object, or None. Strict (decision 6): the whole text must be one object."""
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _sha256_json(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode("utf-8")).hexdigest()


def _reply_record(out: dict, thinking) -> dict:
    """Timing, token counts and thinking of one reply (the reply text is kept in Turn.text)."""
    record = {key: out.get(key) for key in _REPLY_KEYS}
    record.update({"thinking": thinking, "thinking_chars": len(thinking) if thinking else 0})
    return record


class JsonConversation:
    """One iteration over /api/generate (spec 3.2)."""

    endpoint = "/api/generate"

    def __init__(self, send, settings: LlmSettings, system: str, base_prompt: str, tool_name,
                 bounds: dict = BOUNDS):
        self.send, self.settings, self.system = send, settings, system
        self.base_prompt, self.tool_name, self.bounds = base_prompt, tool_name, bounds
        self.records = []      # tool call records of this proposal, in order

    def ask(self, seed: int, tool_offered: bool, calls_left: int) -> Turn:
        if self.tool_name is None:
            schema, schema_name = theta_json_schema(self.bounds), "proposal"
        elif tool_offered:
            schema, schema_name = tool_prompts.union_schema(self.bounds), "tool_call_or_proposal"
        else:
            schema, schema_name = tool_prompts.propose_schema(self.bounds), "proposal_with_action"
        prompt = self.base_prompt
        if self.records:
            prompt += "\n" + "\n".join(tool_prompts.tool_calls_section_lines(self.records, calls_left))
        payload = build_generate_payload(model=self.settings.model, prompt=prompt, system=self.system,
                                         schema=schema, options=self.settings.options(seed),
                                         think=self.settings.think, keep_alive=self.settings.keep_alive)
        out = self.send(payload)
        text = out.get("response")
        request = {"endpoint": self.endpoint, "payload_sha256": _sha256_json(payload), "prompt_chars": len(prompt),
                   "schema": schema_name, "tool_offered": tool_offered, "seed": seed}
        reply = _reply_record(out, out.get("thinking"))
        data = read_reply_object(text)
        if data is None:
            return Turn(UNREADABLE, text, request=request, reply=reply)
        if tool_offered and data.get(tool_prompts.ACTION_KEY) == tool_prompts.CALL_TOOL:
            call = ToolCall(None, tool_prompts.CHANGES_KEY in data, data.get(tool_prompts.CHANGES_KEY), data)
            return Turn(TOOL_CALLS, text, [call], request, reply)
        return Turn(PROPOSAL, text, request=request, reply=reply)

    def add_results(self, turn: Turn, results: list) -> None:
        """results: [(ToolCall, record dict or None when not run)]; the next prompt shows the records."""
        self.records += [record for _call, record in results if record is not None]


class NativeConversation:
    """One iteration over /api/chat with `tools` (spec 3.3)."""

    endpoint = "/api/chat"

    def __init__(self, send, settings: LlmSettings, system: str, base_prompt: str, tool_name,
                 bounds: dict = BOUNDS):
        self.send, self.settings, self.tool_name, self.bounds = send, settings, tool_name, bounds
        self.messages = [{"role": "system", "content": system}, {"role": "user", "content": base_prompt}]

    def ask(self, seed: int, tool_offered: bool, calls_left: int) -> Turn:
        if tool_offered:
            schema, tools, schema_name = None, [tool_prompts.native_tool(self.tool_name, self.bounds)], None
        else:
            schema, tools, schema_name = theta_json_schema(self.bounds), None, "proposal"
        payload = build_chat_payload(model=self.settings.model, messages=self.messages,
                                     options=self.settings.options(seed), schema=schema, tools=tools,
                                     think=self.settings.think, keep_alive=self.settings.keep_alive)
        out = self.send(payload)
        message = dict(out.get("message") or {})
        text, raw_calls = message.get("content"), message.get("tool_calls")
        request = {"endpoint": self.endpoint, "payload_sha256": _sha256_json(payload),
                   "n_messages": len(self.messages), "schema": schema_name, "tool_offered": tool_offered,
                   "seed": seed}
        reply = _reply_record(out, message.get("thinking"))
        reply["tool_calls_raw"] = raw_calls
        if tool_offered and raw_calls:
            calls = []
            for raw in raw_calls:
                function = raw.get("function") if isinstance(raw, dict) else None
                function = function if isinstance(function, dict) else {}
                arguments = function.get("arguments")
                has = isinstance(arguments, dict) and tool_prompts.CHANGES_KEY in arguments
                calls.append(ToolCall(function.get("name"), has,
                                      arguments.get(tool_prompts.CHANGES_KEY) if has else None, arguments))
            self.messages.append(message)      # returned as is (spec 3.3)
            return Turn(TOOL_CALLS, text, calls, request, reply)
        if read_reply_object(text) is None:
            return Turn(UNREADABLE, text, request=request, reply=reply)
        return Turn(PROPOSAL, text, request=request, reply=reply)

    def add_results(self, turn: Turn, results: list) -> None:
        """One `tool` message per call that was run, in call order; calls not run get none."""
        for call, record in results:
            if record is not None:
                self.messages.append({"role": "tool", "tool_name": call.name, "content": record["output"]})


class ConversationFactory:
    """Starts one conversation per iteration for a transport; `send` is generate/chat or a test fixture."""

    def __init__(self, transport: str, settings: LlmSettings, send=None, bounds: dict = BOUNDS):
        if transport not in TRANSPORTS:
            raise ValueError(f"transport must be one of {TRANSPORTS}, got {transport!r}")
        self.transport, self.settings, self.bounds = transport, settings, bounds
        if send is None:
            call = generate if transport == "json" else chat
            send = lambda payload: call(payload, host=settings.host, timeout=settings.timeout_s)  # noqa: E731
        self.send = send

    @property
    def json_transport(self) -> bool:
        return self.transport == "json"

    @property
    def description(self) -> dict:
        return {"transport": self.transport,
                "endpoint": JsonConversation.endpoint if self.json_transport else NativeConversation.endpoint,
                **self.settings.as_dict()}

    def __call__(self, system: str, base_prompt: str, tool_name):
        cls = JsonConversation if self.json_transport else NativeConversation
        return cls(self.send, self.settings, system, base_prompt, tool_name, self.bounds)
