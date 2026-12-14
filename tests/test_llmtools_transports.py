"""Unit tests for src.agents_llm.tool_transports (docs/FASE_LLMTOOLS_3_SPEC.md 3.2, 3.3).

The request functions are fixtures that record every payload and return
scripted replies, so no Ollama server is needed.
"""
import copy
import json

import pytest

from src.agents_llm import tool_prompts as tp
from src.agents_llm.ollama_client import build_chat_payload
from src.agents_llm.theta_schema import theta_json_schema
from src.agents_llm.tool_transports import (
    PROPOSAL, TOOL_CALLS, UNREADABLE, ConversationFactory, LlmSettings, read_reply_object,
)
from src.simulator.fitness import SMART_START

FIXTURE_SYSTEM = "fixture system"
FIXTURE_PROMPT = "fixture base prompt"
FIXTURE_SEED = 701
FIXTURE_COUNTS = {"prompt_eval_count": 2000, "eval_count": 400, "wall_latency_s": 0.0, "done_reason": "stop"}


def fixture_settings(think=False) -> LlmSettings:
    return LlmSettings(model="fixture-model", think=think, num_ctx=32768, num_predict=16384, timeout_s=1)


def fixture_proposal(**overrides) -> str:
    return json.dumps({"rationale": "fixture", **dict(SMART_START, **overrides)})


class FixtureGenerate:
    def __init__(self, replies):
        self.replies, self.payloads = list(replies), []

    def __call__(self, payload):
        self.payloads.append(copy.deepcopy(payload))
        return {"response": self.replies[len(self.payloads) - 1], "thinking": "fixture thought", **FIXTURE_COUNTS}


class FixtureChat:
    def __init__(self, messages):
        self.messages, self.payloads = list(messages), []

    def __call__(self, payload):
        self.payloads.append(copy.deepcopy(payload))
        message = self.messages[len(self.payloads) - 1]
        return {"message": message, **FIXTURE_COUNTS}


def json_conversation(replies, tool_name="mechanics_calculator", think=False):
    send = FixtureGenerate(replies)
    factory = ConversationFactory("json", fixture_settings(think), send)
    return factory(FIXTURE_SYSTEM, FIXTURE_PROMPT, tool_name), send


def native_conversation(messages, tool_name="mechanics_calculator"):
    send = FixtureChat(messages)
    factory = ConversationFactory("native", fixture_settings(), send)
    return factory(FIXTURE_SYSTEM, FIXTURE_PROMPT, tool_name), send


class TestStrictReading:
    def test_whole_text_must_be_one_object(self):
        assert read_reply_object('  {"a": 1}\n') == {"a": 1}
        assert read_reply_object('```json\n{"a": 1}\n```') is None
        assert read_reply_object('Here it is: {"a": 1}') is None
        assert read_reply_object("[1, 2]") is None
        assert read_reply_object(None) is None
        assert read_reply_object("") is None


class TestSettings:
    def test_options_and_description(self):
        settings = fixture_settings(think=True)
        assert settings.options(5) == {"temperature": 0.7, "seed": 5, "num_ctx": 32768, "num_predict": 16384}
        factory = ConversationFactory("native", settings, FixtureChat([]))
        assert factory.description["endpoint"] == "/api/chat"
        assert factory.description["think"] is True

    def test_unknown_transport_is_refused(self):
        with pytest.raises(ValueError):
            ConversationFactory("grpc", fixture_settings(), FixtureChat([]))


class TestJsonTransport:
    def test_arm_without_tool_uses_the_old_schema_and_prompt(self):
        conversation, send = json_conversation([fixture_proposal()], tool_name=None)
        turn = conversation.ask(FIXTURE_SEED, False, 0)
        payload = send.payloads[0]
        assert turn.kind == PROPOSAL
        assert payload["format"] == theta_json_schema()
        assert payload["prompt"] == FIXTURE_PROMPT and payload["system"] == FIXTURE_SYSTEM
        assert payload["options"]["seed"] == FIXTURE_SEED and payload["think"] is False
        assert turn.reply["thinking"] == "fixture thought" and turn.reply["thinking_chars"] == 15

    def test_tool_call_then_section_with_calls_left(self):
        reply = json.dumps({"action": "call_tool", "changes": {"rjs_karna_hp": 95}})
        conversation, send = json_conversation([reply, fixture_proposal()])
        turn = conversation.ask(FIXTURE_SEED, True, 5)
        assert turn.kind == TOOL_CALLS
        first = turn.calls[0]
        assert first.name is None and first.has_changes and first.changes == {"rjs_karna_hp": 95}
        assert send.payloads[0]["format"] == tp.union_schema()
        record = {"call_index": 1, "raw_input": {"rjs_karna_hp": 95}, "output": "fixture output"}
        conversation.add_results(turn, [(turn.calls[0], record)])
        conversation.ask(FIXTURE_SEED, True, 4)
        second = send.payloads[1]["prompt"]
        assert second.startswith(FIXTURE_PROMPT + "\n\n## Tool calls for this proposal\n### Call 1\n")
        assert second.endswith("Tool calls left for this proposal: 4 of 5.")

    def test_no_calls_left_gives_the_proposal_branch_only(self):
        conversation, send = json_conversation([fixture_proposal()])
        assert conversation.ask(FIXTURE_SEED, False, 0).kind == PROPOSAL
        assert send.payloads[0]["format"] == tp.propose_schema()

    def test_call_without_changes_is_still_a_tool_call(self):
        conversation, _ = json_conversation([json.dumps({"action": "call_tool"})])
        turn = conversation.ask(FIXTURE_SEED, True, 5)
        assert turn.kind == TOOL_CALLS and not turn.calls[0].has_changes

    def test_call_tool_when_not_offered_is_read_as_a_proposal(self):
        conversation, _ = json_conversation([json.dumps({"action": "call_tool", "changes": {}})])
        assert conversation.ask(FIXTURE_SEED, False, 0).kind == PROPOSAL

    def test_fenced_reply_is_unreadable(self):
        conversation, _ = json_conversation(["```json\n" + fixture_proposal() + "\n```"])
        assert conversation.ask(FIXTURE_SEED, True, 5).kind == UNREADABLE


def fixture_tool_call(name="mechanics_calculator", arguments=None) -> dict:
    return {"function": {"name": name, "arguments": {"changes": {"rjs_karna_hp": 95}} if arguments is None
                         else arguments}}


class TestNativeTransport:
    def test_tool_offered_means_tools_and_no_format(self):
        conversation, send = native_conversation([{"role": "assistant", "content": fixture_proposal()}])
        turn = conversation.ask(FIXTURE_SEED, True, 5)
        payload = send.payloads[0]
        assert turn.kind == PROPOSAL
        assert payload["tools"] == [tp.native_tool("mechanics_calculator")]
        assert "format" not in payload
        assert payload["messages"] == [{"role": "system", "content": FIXTURE_SYSTEM},
                                       {"role": "user", "content": FIXTURE_PROMPT}]

    def test_tool_not_offered_means_old_schema_and_no_tools(self):
        conversation, send = native_conversation([{"role": "assistant", "content": fixture_proposal()}])
        conversation.ask(FIXTURE_SEED, False, 0)
        assert send.payloads[0]["format"] == theta_json_schema()
        assert "tools" not in send.payloads[0]

    def test_assistant_message_as_returned_then_one_tool_message_per_call_run(self):
        assistant = {"role": "assistant", "content": "", "thinking": "fixture",
                     "tool_calls": [fixture_tool_call(), fixture_tool_call()]}
        conversation, send = native_conversation([assistant, {"role": "assistant", "content": fixture_proposal()}])
        turn = conversation.ask(FIXTURE_SEED, True, 5)
        assert turn.kind == TOOL_CALLS and len(turn.calls) == 2
        results = [(turn.calls[0], {"output": "fixture output 1"}), (turn.calls[1], None)]
        conversation.add_results(turn, results)
        conversation.ask(FIXTURE_SEED, True, 4)
        assert send.payloads[1]["messages"][2:] == [
            assistant, {"role": "tool", "tool_name": "mechanics_calculator", "content": "fixture output 1"}]

    def test_calls_read_strictly_from_the_changes_argument(self):
        assistant = {"role": "assistant", "content": "", "tool_calls": [
            fixture_tool_call(arguments={"rjs_karna_hp": 95}), fixture_tool_call(name="other"), "garbage"]}
        conversation, _ = native_conversation([assistant])
        calls = conversation.ask(FIXTURE_SEED, True, 5).calls
        assert [c.has_changes for c in calls] == [False, True, False]
        assert calls[1].name == "other" and calls[2].name is None

    def test_text_with_tool_calls_is_a_tool_call_turn(self):
        assistant = {"role": "assistant", "content": fixture_proposal(), "tool_calls": [fixture_tool_call()]}
        conversation, _ = native_conversation([assistant])
        assert conversation.ask(FIXTURE_SEED, True, 5).kind == TOOL_CALLS

    def test_tool_calls_when_not_offered_are_not_read(self):
        assistant = {"role": "assistant", "content": "", "tool_calls": [fixture_tool_call()]}
        conversation, _ = native_conversation([assistant])
        assert conversation.ask(FIXTURE_SEED, False, 0).kind == UNREADABLE


class TestChatPayload:
    def test_format_and_tools_only_when_given(self):
        payload = build_chat_payload("fixture-model", [{"role": "user", "content": "x"}], {"seed": 1})
        assert payload["stream"] is False
        assert "format" not in payload and "tools" not in payload and "think" not in payload
        payload = build_chat_payload("fixture-model", [], {"seed": 1}, schema={"type": "object"},
                                     tools=[{"type": "function"}], think=True, keep_alive="10m")
        assert payload["format"] == {"type": "object"} and payload["tools"] == [{"type": "function"}]
        assert payload["think"] is True and payload["keep_alive"] == "10m"

    def test_messages_and_options_are_copied(self):
        messages, options = [{"role": "user", "content": "x"}], {"seed": 1}
        payload = build_chat_payload("fixture-model", messages, options)
        assert payload["messages"] == messages and payload["messages"][0] is not messages[0]
        assert payload["options"] is not options
