"""Unit tests for src.agents_llm.tool_prompts (docs/FASE_LLMTOOLS_3_SPEC.md 3)."""
from src.agents_llm import tool_prompts as tp
from src.agents_llm.theta_schema import theta_json_schema
from src.simulator.fitness import BOUNDS

# The approved text of spec 3.1 (human decision 2026-12-09), line breaks of the spec joined by spaces.
FIXTURE_APPROVED = (
    "Before your final proposal you may test candidate changes with the tool `<name>`: "
    "<description>. Give it the parameters you want to change from your starting point "
    "(at most 5, integers within their ranges); every other value stays as in your "
    "starting point. It returns its numbers for your starting point and for the "
    "candidate, side by side. You may use it at most 5 times for this proposal. Tool "
    "calls do not count as proposals, and the tool does not check lore constraints. "
    "After that, give your final proposal as described in the task.")
FIXTURE_DESCRIPTIONS = {
    "mechanics_calculator": (
        "fixed formulas from the game rules, not a simulation: damage per hit and hits needed for a knockout "
        "for every pair of characters, the turn on which each attack is first affordable, and each attack's "
        "side effects"),
    "surrogate": (
        "a statistical model trained on simulated games, not a simulation of these values: the predicted win "
        "rate of each faction pair and the predicted largest deviation from 50%"),
}
FIXTURE_SENTENCE = ('Reply with one JSON object: {"action": "call_tool", "changes": {...}} to use the tool, or '
                    '{"action": "propose", ...} with your rationale and all 25 values for your final proposal.')
FIXTURE_OLD_PROMPT = "## Task\nfixture old prompt"


class TestToolSection:
    def test_matches_the_approved_text_for_both_tools(self):
        for name, description in FIXTURE_DESCRIPTIONS.items():
            expected = FIXTURE_APPROVED.replace("<name>", name).replace("<description>", description)
            assert tp.tool_section_lines(name) == ["", "## Prediction tool", expected]

    def test_json_sentence_is_the_spec_sentence(self):
        assert tp.json_transport_sentence() == FIXTURE_SENTENCE


class TestBasePrompt:
    def test_arm_without_tool_gets_the_old_prompt_unchanged(self):
        assert tp.base_prompt(FIXTURE_OLD_PROMPT, None, True) == FIXTURE_OLD_PROMPT
        assert tp.base_prompt(FIXTURE_OLD_PROMPT, None, False) == FIXTURE_OLD_PROMPT

    def test_tool_section_follows_the_task(self):
        native = tp.base_prompt(FIXTURE_OLD_PROMPT, "surrogate", False)
        assert native.startswith(FIXTURE_OLD_PROMPT + "\n\n## Prediction tool\n")
        assert native.endswith("as described in the task.")
        json_prompt = tp.base_prompt(FIXTURE_OLD_PROMPT, "surrogate", True)
        assert json_prompt == native + "\n" + FIXTURE_SENTENCE


class TestToolCallsSection:
    def test_lists_every_call_and_the_calls_left(self):
        records = [{"call_index": 1, "raw_input": {"rjs_karna_hp": 95}, "output": "fixture output 1"},
                   {"call_index": 2, "raw_input": "not json", "output": "TOOL ERROR: fixture"}]
        assert tp.tool_calls_section_lines(records, 3) == [
            "", "## Tool calls for this proposal",
            "### Call 1", 'Input: {"rjs_karna_hp": 95}', "Output:", "fixture output 1",
            "### Call 2", 'Input: "not json"', "Output:", "TOOL ERROR: fixture",
            "Tool calls left for this proposal: 3 of 5."]


class TestSchemas:
    def test_changes_are_bounded_integers_and_nothing_else(self):
        schema = tp.changes_schema()
        assert schema["additionalProperties"] is False
        assert set(schema["properties"]) == set(BOUNDS)
        low, high = BOUNDS["rjs_karna_hp"]
        assert schema["properties"]["rjs_karna_hp"] == {"type": "integer", "minimum": low, "maximum": high}
        assert "required" not in schema

    def test_propose_is_the_old_schema_with_action_first(self):
        schema = tp.propose_schema()
        old = theta_json_schema()
        assert list(schema["properties"])[0] == "action"
        assert schema["properties"]["action"]["enum"] == ["propose"]
        assert {k: v for k, v in schema["properties"].items() if k != "action"} == old["properties"]
        assert schema["required"] == ["action"] + old["required"]

    def test_union_offers_a_tool_call_or_a_proposal(self):
        call, propose = tp.union_schema()["anyOf"]
        assert call["required"] == ["action", "changes"]
        assert call["properties"]["action"]["enum"] == ["call_tool"]
        assert propose == tp.propose_schema()

    def test_native_tool_has_one_argument_changes(self):
        tool = tp.native_tool("mechanics_calculator")
        function = tool["function"]
        assert tool["type"] == "function"
        assert function["name"] == "mechanics_calculator"
        assert function["description"] == FIXTURE_DESCRIPTIONS["mechanics_calculator"]
        assert function["parameters"]["required"] == ["changes"]
        assert set(function["parameters"]["properties"]["changes"]["properties"]) == set(BOUNDS)
