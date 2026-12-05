"""Unit tests for src.agents_llm.rationale_claims (Fase IDEAHCI-3, step 1).

Every sentence here is a fixture written for the test (FIXTURE_ prefix), not
text from any artifact: the reader's accuracy on real rationales is measured
separately, on the blind-annotated test set (spec 2, step 3).
"""
from src.agents_llm.rationale_claims import extract_claims, split_sentences


def changes(text):
    return {(c["parameter"], c["direction"], c["value"]) for c in extract_claims(text)["change"]}


def lore(text):
    return extract_claims(text)["lore"]


class TestChangeClaims:
    def test_value_forms(self):
        assert changes("FIXTURE: I lower Arjuna's HP from 110 to 80.") == {("stw_arjuna_hp", "turun", 80)}
        assert changes("FIXTURE: I increase Karna's recoil (8->20).") == {("rjs_karna_recoil", "naik", 20)}
        assert changes("FIXTURE: I raise Balarama damage to 44.") == {("rjs_balarama_dmg", "naik", 44)}

    def test_steps_inside_parentheses(self):
        assert changes("FIXTURE: slightly boosting Rajasi Karna (Dmg +2, Recoil +2).") == {
            ("rjs_karna_dmg", "naik", None), ("rjs_karna_recoil", "naik", None)}

    def test_slash_groups_expand(self):
        assert changes("FIXTURE: Lower Yudhistira/Arjuna HP/Dmg.") == {
            ("stw_yudhistira_hp", "turun", None), ("stw_yudhistira_dmg", "turun", None),
            ("stw_arjuna_hp", "turun", None), ("stw_arjuna_pasupati_dmg", "turun", None)}

    def test_faction_statements_are_unspecific(self):
        result = extract_claims("FIXTURE: I reduce Satwika HP and raise Rajasika's damage.")
        assert result["change"] == []
        assert result["n_unspecific"] == 2

    def test_faction_stat_held_by_one_card(self):
        assert changes("FIXTURE: boost Tamasika scale_value.") == {("tms_duryodana_scale_value", "naik", None)}

    def test_direction_does_not_reach_past_a_purpose_clause(self):
        assert changes("FIXTURE: I increase Karna's recoil to mitigate his high damage.") == {
            ("rjs_karna_recoil", "naik", None)}

    def test_direction_after_the_stat(self):
        assert changes("FIXTURE: Karna's recoil increases to 18.") == {("rjs_karna_recoil", "naik", 18)}
        assert changes("FIXTURE: Angkara damage is lowered to 45.") == {("tms_duryodana_angkara_dmg", "turun", 45)}

    def test_pronoun_takes_the_last_card_of_the_sentence(self):
        assert changes("FIXTURE: We reduce Yudhistira's HP and his DR.") == {
            ("stw_yudhistira_hp", "turun", None), ("stw_yudhistira_dr", "turun", None)}

    def test_raw_parameter_keys(self):
        assert changes("FIXTURE: I will lower stw_arjuna_hp from 110 to 80.") == {("stw_arjuna_hp", "turun", 80)}

    def test_hypotheticals_earlier_proposals_and_kept_values_are_not_claims(self):
        assert changes("FIXTURE: If I lower Yudhistira's HP to 95, L1 fails.") == set()
        assert changes("FIXTURE text. Proposal 2 lowered Karna HP to 90.") == set()
        assert changes("FIXTURE: keep Arjuna's cost at 3.") == set()
        assert changes("FIXTURE: I set Duryodana HP to 140 (already set) but raise Karna HP to 95.") == {
            ("rjs_karna_hp", "naik", 95)}

    def test_lore_justification_tail_gives_no_change_claims(self):
        text = "FIXTURE: I lower Arjuna HP without breaking lore constraints like Yudhistira's higher HP."
        assert changes(text) == {("stw_arjuna_hp", "turun", None)}

    def test_ambiguous_costs_are_not_mapped(self):
        assert changes("FIXTURE: raise Yudhistira's cost.") == set()

    def test_self_correction_keeps_only_the_final_claims(self):
        text = "FIXTURE: I raise Balarama damage to 50. Wait, that is too high. I raise Balarama damage to 44."
        assert changes(text) == {("rjs_balarama_dmg", "naik", 44)}

    def test_one_claim_per_parameter_last_wins(self):
        text = "FIXTURE: I raise Karna HP to 95. Finally, I raise Karna HP to 100."
        assert changes(text) == {("rjs_karna_hp", "naik", 100)}

    def test_value_without_direction(self):
        assert changes("FIXTURE: Sengkuni HP to 90.") == {("tms_sengkuni_hp", "-", 90)}


class TestLoreClaims:
    def test_satisfied_codes_and_expansions(self):
        assert lore("FIXTURE: This works without violating L16/17 or L8.") == ["L16", "L17", "L8"]
        assert lore("FIXTURE: L1 holds.") == ["L1"]
        assert lore("FIXTURE: keeping L4/L5 valid.") == ["L4", "L5"]

    def test_failures_and_bare_mentions_are_not_claims(self):
        assert lore("FIXTURE: Raising it would violate L6.") == []
        assert lore("FIXTURE: If I lower it, L1 fails.") == []
        assert lore("FIXTURE: I lower Duryodana HP to 130 (L9/L14).") == []

    def test_lore_is_read_before_a_self_correction_too(self):
        assert lore("FIXTURE: I keep L2 satisfied. Wait, let me redo this. I lower Arjuna HP.") == ["L2"]

    def test_codes_outside_1_to_18_are_ignored(self):
        assert lore("FIXTURE: without violating L19 or L3.") == ["L3"]


def test_sentences_keep_decimals_whole():
    assert split_sentences("FIXTURE: Satwika wins 75.4% now. I lower Arjuna HP.") == [
        "FIXTURE: Satwika wins 75.4% now.", "I lower Arjuna HP."]


def test_empty_text():
    assert extract_claims("") == {"change": [], "lore": [], "n_unspecific": 0}
    assert extract_claims(None) == {"change": [], "lore": [], "n_unspecific": 0}
