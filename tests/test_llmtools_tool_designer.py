"""Unit tests for src.agents_llm.tool_designer (docs/FASE_LLMTOOLS_3_SPEC.md 1-4).

The transports are real; their request functions are fixtures with scripted
replies. The evaluator is the deterministic fake of tests/test_balance_designer.py
(balance depends only on rjs_karna_hp), so no Ollama and no long simulation.
The tool is the real mechanics calculator (closed-form, fast).
"""
import copy
import json
import pickle

import pytest

from src.agents_llm import tool_prompts as tp
from src.agents_llm.balance_designer import N_VALIDATE, VALIDATION_SEED_OFFSET
from src.agents_llm.ollama_client import OllamaError
from src.agents_llm.prompts import SYSTEM_PROMPT
from src.agents_llm.theta_schema import theta_json_schema
from src.agents_llm.tool_designer import ARMS, load_tool, run_tool_designer
from src.agents_llm.tool_transports import ConversationFactory, LlmSettings
from src.simulator.fitness import BOUNDS, SMART_START
from src.tools.mechanics_calculator import MechanicsCalculator

NAMES = ("SATWIKA", "RAJASIKA", "TAMASIKA")
FIXTURE_BALANCED_KARNA_HP = 100
FIXTURE_BAND = 2
FIXTURE_RUN_SEED = 777
FIXTURE_PROMPT_TOKENS = 2000
FIXTURE_COUNTS = {"prompt_eval_count": FIXTURE_PROMPT_TOKENS, "eval_count": 400, "wall_latency_s": 0.5,
                  "done_reason": "stop"}


class FixtureEvaluator:
    def __init__(self):
        self.calls = []

    def __call__(self, theta, n_per_cell, base_seed):
        self.calls.append({"theta": dict(theta), "n_per_cell": n_per_cell, "base_seed": base_seed})
        deviation_pp = abs(theta["rjs_karna_hp"] - FIXTURE_BALANCED_KARNA_HP)
        rate = 0.5 + deviation_pp / 100.0
        return {
            "n_per_cell": n_per_cell,
            "payoff_matrix": {f"{r}_vs_{c}": {"win_rate": rate if r != c else 0.5} for r in NAMES for c in NAMES},
            "marginal_win_rates": {name: rate for name in NAMES},
            "parity_band_pp": 10.0, "balanced": deviation_pp <= FIXTURE_BAND,
            "max_cell_deviation_pp": float(deviation_pp), "parity_score": deviation_pp / 100.0,
        }


class FixtureGenerate:
    """/api/generate stand-in: scripted reply texts (or exceptions), every payload recorded."""

    def __init__(self, replies):
        self.replies, self.payloads = list(replies), []

    def __call__(self, payload):
        self.payloads.append(copy.deepcopy(payload))
        reply = self.replies[len(self.payloads) - 1]
        if isinstance(reply, BaseException):
            raise reply
        return {"response": reply, "thinking": None, **FIXTURE_COUNTS}


class FixtureChat:
    """/api/chat stand-in: scripted assistant messages (or exceptions)."""

    def __init__(self, messages):
        self.messages, self.payloads = list(messages), []

    def __call__(self, payload):
        self.payloads.append(copy.deepcopy(payload))
        message = self.messages[len(self.payloads) - 1]
        if isinstance(message, BaseException):
            raise message
        return {"message": message, **FIXTURE_COUNTS}


def proposal(**overrides) -> str:
    return json.dumps({"rationale": "fixture", **dict(SMART_START, **overrides)})


def propose(**overrides) -> str:
    return json.dumps({"action": "propose", "rationale": "fixture", **dict(SMART_START, **overrides)})


def call(**changes) -> str:
    return json.dumps({"action": "call_tool", "changes": changes})


def chat_text(text) -> dict:
    return {"role": "assistant", "content": text}


def chat_calls(*calls) -> dict:
    return {"role": "assistant", "content": "", "tool_calls": list(calls)}


def native_call(name="mechanics_calculator", **changes) -> dict:
    return {"function": {"name": name, "arguments": {"changes": changes}}}


def run(arm_number, transport, replies, checkpoint_path=None, num_ctx=32768, num_predict=16384, think=None,
        tool="arm", log=None, log_outcomes=True):
    arm = ARMS[arm_number]
    send = (FixtureGenerate if transport == "json" else FixtureChat)(replies)
    settings = LlmSettings("fixture-model", arm.think if think is None else think, num_ctx, num_predict, 1)
    factory = ConversationFactory(transport, settings, send)
    the_tool = (MechanicsCalculator() if arm.tool else None) if tool == "arm" else tool
    evaluator = FixtureEvaluator()
    record = run_tool_designer(SMART_START, arm, factory, the_tool, evaluator, FIXTURE_RUN_SEED,
                               checkpoint_path=checkpoint_path, log=log or (lambda *_: None),
                               log_outcomes=log_outcomes)
    return record, send, evaluator


class TestArmWithoutTool:
    def test_one_turn_per_iteration_with_the_old_prompt_and_schema(self):
        record, send, _ = run(1, "json", [proposal(rjs_karna_hp=80), proposal(rjs_karna_hp=100)])
        assert record["stop_reason"] == "accepted" and record["n_iterations"] == 2
        assert [it["n_turns"] for it in record["iterations"]] == [1, 1]
        assert send.payloads[0]["prompt"] == record["initial_prompt"]
        assert send.payloads[0]["system"] == SYSTEM_PROMPT
        assert "## Your previous proposals" in send.payloads[1]["prompt"]
        assert all(p["format"] == theta_json_schema() for p in send.payloads)
        assert all("Prediction tool" not in p["prompt"] for p in send.payloads)
        assert [p["options"]["seed"] for p in send.payloads] == [FIXTURE_RUN_SEED + 1, FIXTURE_RUN_SEED + 2]

    def test_native_transport_sends_chat_with_the_old_schema(self):
        record, send, _ = run(1, "native", [chat_text(proposal(rjs_karna_hp=100))])
        assert record["stop_reason"] == "accepted"
        assert send.payloads[0]["format"] == theta_json_schema() and "tools" not in send.payloads[0]
        assert send.payloads[0]["messages"][1]["content"] == record["initial_prompt"]

    def test_selection_and_validation_as_in_the_old_runner(self):
        record, _, evaluator = run(1, "json", [proposal(rjs_karna_hp=80)] * 10)
        assert record["stop_reason"] == "k_max_reached" and record["n_iterations"] == 10
        assert record["selected_iteration"] == 1
        assert evaluator.calls[-1]["n_per_cell"] == N_VALIDATE
        assert evaluator.calls[-1]["base_seed"] == FIXTURE_RUN_SEED + VALIDATION_SEED_OFFSET


class TestJsonToolArm:
    def test_tool_call_then_proposal_in_one_iteration(self):
        record, send, _ = run(3, "json", [call(rjs_karna_hp=95), propose(rjs_karna_hp=100)])
        iteration = record["iterations"][0]
        assert record["stop_reason"] == "accepted"
        assert iteration["n_turns"] == 2 and iteration["n_tool_calls"] == 1
        assert iteration["tool_calls"][0]["valid"] and iteration["tool_calls"][0]["turn"] == 1
        assert iteration["usable"] and iteration["validation"]["extra_keys"] == ["action"]
        assert [p["format"] for p in send.payloads] == [tp.union_schema()] * 2
        assert [p["options"]["seed"] for p in send.payloads] == [FIXTURE_RUN_SEED + 1] * 2
        first, second = send.payloads[0]["prompt"], send.payloads[1]["prompt"]
        assert first == tp.base_prompt(record["initial_prompt"], "mechanics_calculator", True)
        assert second.startswith(first + "\n\n## Tool calls for this proposal\n### Call 1\n")
        assert "MECHANICS CALCULATOR" in second
        assert second.endswith("Tool calls left for this proposal: 4 of 5.")

    def test_after_five_calls_the_tool_is_no_longer_offered(self):
        replies = [call(rjs_karna_hp=90 + k) for k in range(1, 6)] + [propose(rjs_karna_hp=100)]
        record, send, _ = run(3, "json", replies)
        iteration = record["iterations"][0]
        assert iteration["n_tool_calls"] == 5 and iteration["n_turns"] == 6
        assert send.payloads[5]["format"] == tp.propose_schema()
        assert send.payloads[5]["prompt"].endswith("Tool calls left for this proposal: 0 of 5.")
        assert [t["request"]["tool_offered"] for t in iteration["turns"]] == [True] * 5 + [False]

    def test_invalid_tool_call_counts_but_is_not_a_format_failure(self):
        record, _, _ = run(3, "json", [call(no_such_parameter=1), json.dumps({"action": "call_tool"}),
                                       propose(rjs_karna_hp=100)])
        calls = record["iterations"][0]["tool_calls"]
        assert [c["valid"] for c in calls] == [False, False]
        assert calls[1]["errors"] == ['the value "changes" is missing']
        assert calls[1]["output"].startswith("TOOL ERROR: ")
        assert not any(t["format_failure"] for t in record["iterations"][0]["turns"])

    def test_tool_calls_stay_inside_their_iteration(self):
        record, send, _ = run(3, "json", [call(rjs_karna_hp=95), propose(rjs_karna_hp=80),
                                          propose(rjs_karna_hp=100)])
        assert record["n_iterations"] == 2
        next_prompt = send.payloads[2]["prompt"]
        assert "## Tool calls for this proposal" not in next_prompt
        assert "MECHANICS CALCULATOR" not in next_prompt
        assert "## Your previous proposals" in next_prompt
        assert next_prompt.endswith(tp.json_transport_sentence())

    def test_unreadable_reply_ends_the_iteration_as_a_format_failure(self):
        fenced = "```json\n" + propose(rjs_karna_hp=100) + "\n```"
        record, send, _ = run(3, "json", [fenced, propose(rjs_karna_hp=100)])
        first = record["iterations"][0]
        assert first["final_kind"] == "unreadable" and not first["usable"]
        assert first["turns"][0]["format_failure"] and not first["validation"]["json_valid"]
        assert "could not be used: the reply was not a valid JSON object" in send.payloads[1]["prompt"]
        assert record["stop_reason"] == "accepted" and record["selected_iteration"] == 2

    def test_out_of_bounds_proposal_is_a_format_failure_too_many_changes_is_not(self):
        inside = [key for key in sorted(BOUNDS) if SMART_START[key] + 1 <= BOUNDS[key][1]]
        too_many = {key: SMART_START[key] + 1 for key in inside[:6]}
        record, _, _ = run(3, "json", [propose(rjs_karna_hp=10 ** 6), propose(**too_many)] + [propose()] * 8)
        first, second = record["iterations"][0], record["iterations"][1]
        assert first["turns"][-1]["format_failure"] and not first["validation"]["within_bounds"]
        assert not second["turns"][-1]["format_failure"] and second["n_changes"] == 6 and not second["usable"]


class TestNativeToolArm:
    def test_tool_messages_follow_the_assistant_message(self):
        assistant = chat_calls(native_call(rjs_karna_hp=95))
        record, send, _ = run(3, "native", [assistant, chat_text(proposal(rjs_karna_hp=100))])
        iteration = record["iterations"][0]
        assert iteration["n_tool_calls"] == 1 and iteration["usable"]
        messages = send.payloads[1]["messages"]
        assert messages[2] == assistant
        assert messages[3]["role"] == "tool" and messages[3]["tool_name"] == "mechanics_calculator"
        assert messages[3]["content"] == iteration["tool_calls"][0]["output"]
        assert all("tools" in p and "format" not in p for p in send.payloads)

    def test_calls_beyond_the_limit_are_recorded_not_run(self):
        six = chat_calls(*[native_call(rjs_karna_hp=90 + k) for k in range(6)])
        record, send, _ = run(3, "native", [six, chat_text(proposal(rjs_karna_hp=100))])
        iteration = record["iterations"][0]
        assert iteration["n_tool_calls"] == 5 and len(iteration["tool_calls_not_run"]) == 1
        assert sum(m["role"] == "tool" for m in send.payloads[1]["messages"]) == 5
        assert send.payloads[1]["format"] == theta_json_schema() and "tools" not in send.payloads[1]

    def test_wrong_function_name_and_missing_changes_are_invalid_calls(self):
        bad = chat_calls(native_call(name="other", rjs_karna_hp=95),
                         {"function": {"name": "mechanics_calculator", "arguments": {"rjs_karna_hp": 95}}})
        record, send, _ = run(3, "native", [bad, chat_text(proposal(rjs_karna_hp=100))])
        calls = record["iterations"][0]["tool_calls"]
        assert [c["valid"] for c in calls] == [False, False]
        assert calls[0]["errors"] == ["unknown tool 'other'; the only tool is 'mechanics_calculator'"]
        assert calls[1]["errors"] == ['the value "changes" is missing']
        tool_messages = [m for m in send.payloads[1]["messages"] if m["role"] == "tool"]
        assert [m["tool_name"] for m in tool_messages] == ["other", "mechanics_calculator"]


class TestGuardsAndSessions:
    def test_arm_settings_must_match(self):
        with pytest.raises(ValueError, match="thinking"):
            run(4, "json", [], think=False)
        with pytest.raises(ValueError, match="tool"):
            run(3, "json", [], tool=None)

    def test_context_limit_stops_after_the_iteration(self):
        record, _, _ = run(3, "json", [proposal(rjs_karna_hp=80)], num_ctx=FIXTURE_PROMPT_TOKENS + 100,
                           num_predict=200)
        assert record["stop_reason"] == "context_limit_reached" and record["n_iterations"] == 1

    def test_failed_call_mid_iteration_is_an_interruption_and_retried(self, tmp_path):
        checkpoint = tmp_path / "fixture_run.json"
        record, _, _ = run(3, "json", [call(rjs_karna_hp=95), OllamaError("fixture timeout")], checkpoint)
        assert record["stop_reason"] == "llm_error" and record["status"] == "in_progress"
        record, send, _ = run(3, "json", [call(rjs_karna_hp=95), propose(rjs_karna_hp=100)], checkpoint)
        assert record["status"] == "complete" and record["stop_reason"] == "accepted"
        assert len(record["interruptions"]) == 1 and len(record["interruptions"][0]["turns"]) == 1
        assert send.payloads[0]["options"]["seed"] == FIXTURE_RUN_SEED + 1
        assert len(record["sessions"]) == 2

    def test_checkpoint_of_other_settings_is_refused(self, tmp_path):
        checkpoint = tmp_path / "fixture_run.json"
        run(3, "json", [proposal(rjs_karna_hp=100)], checkpoint)
        with pytest.raises(ValueError, match="different settings"):
            run(3, "native", [chat_text(proposal(rjs_karna_hp=100))], checkpoint)


class TestLogWithoutOutcomes:
    def test_balance_and_lore_stay_out_of_the_log(self):
        lines = []
        record, _, _ = run(3, "json", [propose(rjs_karna_hp=80), propose(rjs_karna_hp=100)],
                           log=lines.append, log_outcomes=False)
        assert record["iterations"][0]["evaluation"] is not None
        assert lines and all("max_dev" not in line and "balanced" not in line and "lore" not in line
                             for line in lines)
        assert "usable, 1 change(s)" in lines[0]


class FixtureModel:
    """Picklable stand-in for the surrogate model (module level, so pickle can find it)."""


class TestLoadTool:
    def fixture_files(self, tmp_path, passed=True, sha=None):
        model_path, gate_path = tmp_path / "model.pkl", tmp_path / "gate.json"
        model_path.write_bytes(pickle.dumps(FixtureModel()))
        import hashlib
        digest = sha or hashlib.sha256(model_path.read_bytes()).hexdigest()
        gate_path.write_text(json.dumps({"gate": {"passed": passed}, "model_sha256": digest,
                                         "label_mean_error_pp": 4.8}))
        return model_path, gate_path

    def test_calculator_and_no_tool(self, tmp_path):
        assert load_tool(None, tmp_path / "x", tmp_path / "y") is None
        assert isinstance(load_tool("mechanics_calculator", tmp_path / "x", tmp_path / "y"), MechanicsCalculator)

    def test_surrogate_with_the_gate_label(self, tmp_path):
        tool = load_tool("surrogate", *self.fixture_files(tmp_path))
        assert tool.name == "surrogate" and tool.mean_error_pp == 4.8

    def test_surrogate_refused_if_gate_failed_or_file_differs(self, tmp_path):
        with pytest.raises(ValueError, match="did not pass"):
            load_tool("surrogate", *self.fixture_files(tmp_path, passed=False))
        with pytest.raises(ValueError, match="sha256"):
            load_tool("surrogate", *self.fixture_files(tmp_path, sha="0" * 64))
