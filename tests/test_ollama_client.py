"""Unit tests for the pure (no-network) parts of src.agents_llm.ollama_client."""
from src.agents_llm.ollama_client import build_generate_payload, find_model

FIXTURE_SCHEMA = {"type": "object", "properties": {}, "required": []}
FIXTURE_OPTIONS = {"temperature": 0.7, "seed": 1}


def fixture_payload(**kwargs) -> dict:
    return build_generate_payload(
        model="fixture-model", prompt="fixture prompt", system="fixture system",
        schema=FIXTURE_SCHEMA, options=FIXTURE_OPTIONS, **kwargs,
    )


class TestBuildGeneratePayload:
    def test_non_streaming_with_schema_format(self):
        payload = fixture_payload()
        assert payload["stream"] is False
        assert payload["format"] == FIXTURE_SCHEMA
        assert payload["system"] == "fixture system"

    def test_think_omitted_when_none(self):
        assert "think" not in fixture_payload()

    def test_think_false_is_sent(self):
        assert fixture_payload(think=False)["think"] is False

    def test_options_are_copied_not_shared(self):
        payload = fixture_payload()
        assert payload["options"] == FIXTURE_OPTIONS
        assert payload["options"] is not FIXTURE_OPTIONS

    def test_keep_alive_only_when_given(self):
        assert "keep_alive" not in fixture_payload()
        assert fixture_payload(keep_alive="10m")["keep_alive"] == "10m"


class TestFindModel:
    def test_matches_name_or_model_field(self):
        models = [{"name": "fixture-a:1b"}, {"model": "fixture-b:2b"}]
        assert find_model(models, "fixture-a:1b") == {"name": "fixture-a:1b"}
        assert find_model(models, "fixture-b:2b") == {"model": "fixture-b:2b"}

    def test_missing_model_returns_none(self):
        assert find_model([{"name": "fixture-a:1b"}], "fixture-c:3b") is None
