"""Rule-based reader of the LLM designer's rationales (docs/FASE_IDEAHCI_3_SPEC.md 2).

Deterministic, no language model. Written from the DEVELOPMENT set only (pilot 1
and the six pilot-2 rationales listed in src.infrastructure.ideahci_phase3); its
accuracy is measured on the 13 held-out test rationales annotated blind by the
researcher (codebook: docs/ideahci/PHASE3_CODEBOOK.md). Once validated it must
not be changed (spec 5).

What it extracts from one rationale:
- change claims: (parameter key, direction "naik"/"turun"/"-", new value or None)
  for statements that name one card and one stat of THIS proposal;
- lore claims: codes L1..L18 the text says the proposal satisfies;
- n_unspecific: change statements that name a faction stat but no card.

Rules, in order:
1. Self-correction: if the text corrects itself (a sentence opening with "Wait"
   or "Actually", or "re-evaluate"), change claims are read only after the last
   such sentence (lore claims are read everywhere).
2. Sentences opening with "Proposal 2 ..." or "Previous ..." and clauses with
   "previous"/"already" give no change claims; in other sentences, change claims
   are not read from a hypothetical word ("if", "would", "could", "cannot") or a
   lore justification ("without violating", "constraints") to the end.
3. A sentence is cut into clauses at commas, semicolons, "while", "but",
   "whereas" (commas inside parentheses do not cut). In a clause, a stat takes the
   direction of the nearest direction word before it ("increase" -> naik,
   "lower" -> turun, "keep"/"maintain" -> none) when only mentions, values and
   filler words stand between them, or of a "+n"/"-n" right after it; and the
   card of the nearest card mention before it (a faction word there instead
   makes it an unspecific statement, unless only one card of that faction has
   the stat, as in "Tamasika scale_value"), else the last card earlier in the
   sentence ("his DR"). A direction after the stat also counts ("Karna's recoil
   increases to 18", "Angkara damage is lowered to 45").
   "A/B X/Y" expands to every card-stat pair. A stat is a claim when it has a
   direction or a new value ("to 95", "from 120 to 95", "120->95").
4. One claim per parameter per rationale: the last one wins.
5. Lore: a sentence with a satisfaction cue ("without violating", "satisfies",
   "holds", "compliant", "ensure") and no failure cue ("fails", "false",
   "would violate") claims every code it mentions ("L16/L17", "L16/17" expand).
"""
from __future__ import annotations

import re

# ------------------------------------------------------------------ lexicon

CARD_ALIASES = {
    "yudhistira": "yudhistira", "yudhishthira": "yudhistira", "yudhisthira": "yudhistira",
    "yudhishtira": "yudhistira", "yudhistir": "yudhistira", "yudh": "yudhistira",
    "arjuna": "arjuna", "arj": "arjuna", "pasupati": "arjuna", "pasupata": "arjuna",
    "passupati": "arjuna",
    "balarama": "balarama", "baladewa": "balarama",
    "karna": "karna",
    "sengkuni": "sengkuni", "shakuni": "sengkuni", "sakuni": "sengkuni",
    "duryodana": "duryodana", "duryodhana": "duryodana", "angkara": "duryodana",
}
FACTION_WORDS = ("satwika", "rajasika", "rajasi", "tamasika", "tamasi", "tamsi", "tama")
FACTION_CANONICAL = {"satwika": "satwika", "rajasika": "rajasika", "rajasi": "rajasika",
                     "tamasika": "tamasika", "tamasi": "tamasika", "tamsi": "tamasika", "tama": "tamasika"}
# A faction stat that only one card of the faction has names that card ("Tamasika scale_value").
FACTION_UNIQUE_STAT = {("tamasika", "scale"): "duryodana", ("tamasika", "mill"): "sengkuni",
                       ("rajasika", "recoil"): "karna"}

STAT_ALIASES = {
    "hp": "hp", "health": "hp",
    "dmg": "dmg", "damage": "dmg",
    "dr": "dr", "damage reduction": "dr",
    "heal": "heal", "healing": "heal",
    "cost": "cost", "costs": "cost",
    "recoil": "recoil",
    "mill": "mill",
    "scale_value": "scale", "scale value": "scale", "scale": "scale", "scaling": "scale",
}

PARAMETERS = {
    ("yudhistira", "hp"): "stw_yudhistira_hp", ("yudhistira", "dmg"): "stw_yudhistira_dmg",
    ("yudhistira", "dr"): "stw_yudhistira_dr", ("yudhistira", "heal"): "stw_yudhistira_heal",
    ("arjuna", "hp"): "stw_arjuna_hp", ("arjuna", "dmg"): "stw_arjuna_pasupati_dmg",
    ("arjuna", "cost"): "stw_arjuna_pasupati_cost",
    ("balarama", "hp"): "rjs_balarama_hp", ("balarama", "dmg"): "rjs_balarama_dmg",
    ("balarama", "cost"): "rjs_balarama_cost",
    ("karna", "hp"): "rjs_karna_hp", ("karna", "dmg"): "rjs_karna_dmg",
    ("karna", "recoil"): "rjs_karna_recoil", ("karna", "cost"): "rjs_karna_cost",
    ("sengkuni", "hp"): "tms_sengkuni_hp", ("sengkuni", "dmg"): "tms_sengkuni_dmg",
    ("sengkuni", "mill"): "tms_sengkuni_mill",
    ("duryodana", "hp"): "tms_duryodana_hp", ("duryodana", "dmg"): "tms_duryodana_angkara_dmg",
    ("duryodana", "scale"): "tms_duryodana_scale_value", ("duryodana", "cost"): "tms_duryodana_angkara_cost",
}
# Not mapped on purpose (the text cannot say which one is meant): Yudhistira's and
# Sengkuni's costs (two energy types each).

UP_WORDS = ("increase", "increases", "increasing", "increased", "raise", "raises", "raising", "raised",
            "boost", "boosts", "boosting", "boosted", "buff", "buffs", "buffing", "buffed",
            "higher", "gain", "gains", "improve", "improves", "improving", "strengthen", "add", "adding")
DOWN_WORDS = ("reduce", "reduces", "reducing", "reduced", "lower", "lowers", "lowering", "lowered",
              "decrease", "decreases", "decreasing", "decreased", "cut", "cuts", "cutting",
              "nerf", "nerfs", "nerfing", "nerfed", "drop", "drops", "dropping", "weaken", "weakens",
              "weakening", "weakened")
NEUTRAL_WORDS = ("keep", "keeps", "keeping", "kept", "maintain", "maintains", "maintaining",
                 "remain", "remains", "stable", "unchanged", "preserve", "preserving")

SELF_CORRECTION = re.compile(r"^\s*(?:wait|actually)\b|re-evaluate|\bcorrection\b", re.I)
NO_CHANGE_SENTENCE = re.compile(r"^\s*proposals?\s+\d|^\s*previous\b", re.I)
NO_CHANGE_CLAUSE = re.compile(r"\bprevious(?:ly)?\b|\balready\b", re.I)
# Change claims are not read from a hypothetical or from the lore justification
# that ends many sentences ("... without violating lore constraints like L8").
FACTUAL_END = re.compile(
    r"\b(?:if|would|cannot|can't|could)\b|without\s+(?:violating|breaking)|\bconstraints?\b", re.I)
LORE_CODE = re.compile(r"\bL(\d{1,2})((?:\s*/\s*L?\d{1,2})*)")
LORE_SATISFIED = re.compile(
    r"without\s+(?:violating|breaking)|satisf|\bholds?\b|complian|\bcomply|\bmeets?\b|\bensur|\bvalid\b|"
    r"\brespect", re.I)
LORE_FAILED = re.compile(r"\bfails?\b|\bfalse\b|would\s+(?:violate|break)|\bviolated\b", re.I)
N_LORE = 18

# Words that may stand between a direction word and the stat it governs
# ("reduce Yudhistira's HP from 120 to 90 (min range) and his DR").
# Anything else ("to mitigate his damage") breaks the link.
FILLER_WORDS = {
    "the", "his", "her", "their", "its", "s", "a", "an", "and", "or", "also", "both",
    "slightly", "significantly", "drastically", "substantially", "further", "bit", "little",
    "base", "raw", "max", "maximum", "min", "minimum", "overall", "total", "core",
    "from", "to", "range", "allowed", "for", "by", "of", "will", "i", "we", "output",
}

_POSTPOSED = re.compile(
    r"^\s*(?:'s\s+)?(?:is|are|gets?|was|were|will\s+be)?\s*(?:slightly\s+|significantly\s+)?"
    r"(?P<verb>[a-z]+)\b(?:\s+(?:slightly|significantly))?(?:\s+to\s+(?P<value>\d+))?", re.I)

def split_sentences(text: str) -> list:
    """Sentences at . ! ? followed by space (decimals like 75.4 stay whole)."""
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]


def _after_last_self_correction(sentences: list) -> list:
    last = max((i for i, s in enumerate(sentences) if SELF_CORRECTION.search(s)), default=None)
    return sentences if last is None else sentences[last + 1:]


def _clauses(sentence: str) -> list:
    """Cut at , ; while but whereas -- not inside parentheses."""
    clauses, depth, current = [], 0, ""
    for part in re.split(r"(\(|\)|,|;|\bwhile\b|\bbut\b|\bwhereas\b)", sentence):
        if part == "(":
            depth += 1
        elif part == ")":
            depth = max(0, depth - 1)
        if depth == 0 and part in (",", ";", "while", "but", "whereas"):
            clauses.append(current)
            current = ""
        else:
            current += part
    clauses.append(current)
    return [c for c in clauses if c.strip()]


# ------------------------------------------------------------------ tokens

def _tokens(clause: str) -> list:
    """(kind, value, start, end) for cards, factions, stats, directions, raw keys, numbers."""
    found = []
    low = clause.lower()
    for match in re.finditer(r"\b(stw|rjs|tms)_[a-z_]+\b", low):
        found.append(("key", match.group(0), match.start(), match.end()))
    taken = [(s, e) for _, _, s, e in found]

    def free(s, e):
        return all(e <= a or s >= b for a, b in taken)

    for table, kind in ((STAT_ALIASES, "stat"),):
        for alias in sorted(table, key=len, reverse=True):
            for match in re.finditer(rf"(?<![a-z_-]){re.escape(alias)}(?![a-z_-])", low):
                if free(match.start(), match.end()):
                    found.append((kind, table[alias], match.start(), match.end()))
                    taken.append((match.start(), match.end()))
    for alias in sorted(CARD_ALIASES, key=len, reverse=True):
        for match in re.finditer(rf"(?<![a-z_]){re.escape(alias)}(?:'s)?(?![a-z_])", low):
            if free(match.start(), match.end()):
                found.append(("card", CARD_ALIASES[alias], match.start(), match.end()))
                taken.append((match.start(), match.end()))
    for word in FACTION_WORDS:
        for match in re.finditer(rf"(?<![a-z_]){word}[a-z]*(?:'s)?(?![a-z_])", low):
            if free(match.start(), match.end()):
                found.append(("faction", word, match.start(), match.end()))
                taken.append((match.start(), match.end()))
    for words, kind in ((UP_WORDS, "naik"), (DOWN_WORDS, "turun"), (NEUTRAL_WORDS, "neutral")):
        for word in words:
            for match in re.finditer(rf"(?<![a-z_]){word}(?![a-z_])", low):
                if free(match.start(), match.end()):
                    found.append(("dir", kind, match.start(), match.end()))
    return sorted(found, key=lambda t: t[2])


_VALUE_AFTER = re.compile(
    r"^\s*(?:\(\s*)?(?:from\s+\d+\s+to\s+(\d+)|to\s+(\d+)|(\d+)\s*(?:->|→)\s*(\d+))")
_STEP_AFTER = re.compile(r"^\s*(?:\(\s*)?([+-])\s*\d+")


def _value_and_step(rest: str):
    match = _VALUE_AFTER.search(rest)
    value = None
    if match:
        value = int(next(g for g in (match.group(1), match.group(2), match.group(4)) if g))
    step = _STEP_AFTER.search(rest)
    return value, (None if step is None else ("naik" if step.group(1) == "+" else "turun"))


def _key_parts(key: str):
    for (card, stat), mapped in PARAMETERS.items():
        if mapped == key:
            return card, stat
    return None


def _clause_claims(clause: str, sentence_cards: list, offset: int) -> tuple:
    """Change claims and the number of unspecific (faction-only) statements in one clause."""
    tokens = _tokens(clause)
    claims, unspecific = [], 0
    direction, direction_end = None, 0
    for index, (kind, value, start, end) in enumerate(tokens):
        if kind == "dir":
            direction = None if value == "neutral" else value
            direction_end = end
            continue
        if kind not in ("stat", "key"):
            continue
        # The stat's own value / +n / -n, read up to the next mention.
        next_start = next((t[2] for t in tokens[index + 1:] if t[0] in ("stat", "key", "card", "dir")), len(clause))
        new_value, step = _value_and_step(clause[end:next_start])
        governed = direction is not None and _only_fillers(clause, direction_end, start, tokens)
        claim_direction = step or (direction if governed else None)
        if claim_direction is None and new_value is None:
            # "Karna's recoil increases to 18", "Angkara damage is lowered to 45"
            post = _POSTPOSED.match(clause[end:])
            if post and post.group("verb").lower() in UP_WORDS + DOWN_WORDS:
                claim_direction = "naik" if post.group("verb").lower() in UP_WORDS else "turun"
                new_value = int(post.group("value")) if post.group("value") else None
        if claim_direction is None and new_value is None:
            continue
        if kind == "key":
            pairs = [_key_parts(value)] if _key_parts(value) else []
        else:
            cards = _card_group_before(tokens[:index], clause, sentence_cards, offset + start)
            if not cards:
                factions = [t for t in tokens[:index] if t[0] == "faction"]
                unique = factions and FACTION_UNIQUE_STAT.get((FACTION_CANONICAL[factions[-1][1]], value))
                if unique:
                    cards = [unique]
                elif factions:
                    unspecific += 1
                    continue
                else:
                    continue
            stats = _stat_group(tokens, index, clause)
            pairs = [(card, stat) for card in cards for stat in stats]
        for card, stat in pairs:
            parameter = PARAMETERS.get((card, stat))
            if parameter:
                claims.append({"parameter": parameter, "direction": claim_direction or "-", "value": new_value})
    return claims, unspecific


def _only_fillers(clause: str, begin: int, end: int, tokens: list) -> bool:
    """True if, between begin and end, only mentions, numbers and filler words occur."""
    text = list(clause[begin:end].lower())
    for _, _, start, stop in tokens:
        for position in range(max(start, begin), min(stop, end)):
            text[position - begin] = " "
    words = re.findall(r"[a-z]+", "".join(text))
    return all(word in FILLER_WORDS for word in words)


def _stat_group(tokens: list, index: int, clause: str) -> list:
    """'HP/Dmg': the stat at index plus stats joined to it by '/' (forward and backward)."""
    stats = [tokens[index][1]]
    j = index
    while j + 1 < len(tokens) and tokens[j + 1][0] == "stat" and clause[tokens[j][3]:tokens[j + 1][2]].strip() == "/":
        stats.append(tokens[j + 1][1])
        j += 1
    j = index
    while j - 1 >= 0 and tokens[j - 1][0] == "stat" and clause[tokens[j - 1][3]:tokens[j][2]].strip() == "/":
        stats.insert(0, tokens[j - 1][1])
        j -= 1
    return stats


def _card_group_before(previous: list, clause: str, sentence_cards: list, absolute_start: int) -> list:
    """Cards of the nearest card mention before the stat ('A/B' gives both); a nearer
    faction word without a card means the statement is about a faction, not a card."""
    for j in range(len(previous) - 1, -1, -1):
        kind = previous[j][0]
        if kind == "dir":
            # A faction before the direction word is not this stat's owner
            # ("challenge Satwika directly and reduce recoil").
            owner_kinds = [t[0] for t in previous[:j] if t[0] in ("card", "faction")]
            if owner_kinds and owner_kinds[-1] == "faction":
                cards = [t for t in previous[:j] if t[0] == "card"]
                return [cards[-1][1]] if cards else []
            continue
        if kind == "faction":
            # "reduce Satwika stats (HP ...)": the stat belongs to a faction, not a card.
            return []
        if kind == "card":
            group = [previous[j][1]]
            k = j
            while k - 1 >= 0 and previous[k - 1][0] == "card" and clause[previous[k - 1][3]:previous[k][2]].strip() == "/":
                group.insert(0, previous[k - 1][1])
                k -= 1
            return group
    # A pronoun ("his DR") or no subject: the last card named earlier in the sentence.
    earlier = [card for position, card in sentence_cards if position < absolute_start]
    return [earlier[-1]] if earlier else []


def extract_claims(text: str) -> dict:
    """Change claims, lore claims and unspecific statements of one rationale."""
    all_sentences = split_sentences(text or "")
    corrected = set(range(len(all_sentences) - len(_after_last_self_correction(all_sentences)), len(all_sentences)))
    by_parameter, lore, unspecific = {}, [], 0
    for number, sentence in enumerate(all_sentences):
        if number in corrected and not NO_CHANGE_SENTENCE.search(sentence):
            cut = FACTUAL_END.search(sentence)
            factual = sentence[:cut.start()] if cut else sentence
            sentence_cards = [(t[2], t[1]) for t in _tokens(factual) if t[0] == "card"]
            position = 0
            for clause in _clauses(factual):
                offset = factual.find(clause, position)
                position = max(position, offset)
                if NO_CHANGE_CLAUSE.search(clause):
                    continue
                claims, n_unspecific = _clause_claims(clause, sentence_cards, offset)
                unspecific += n_unspecific
                for claim in claims:
                    by_parameter.pop(claim["parameter"], None)
                    by_parameter[claim["parameter"]] = claim  # the last claim wins
        if LORE_SATISFIED.search(sentence) and not LORE_FAILED.search(sentence):
            for match in LORE_CODE.finditer(sentence):
                codes = [int(match.group(1))] + [int(n) for n in re.findall(r"\d+", match.group(2) or "")]
                for code in codes:
                    label = f"L{code}"
                    if 1 <= code <= N_LORE and label not in lore:
                        lore.append(label)
    return {"change": list(by_parameter.values()), "lore": lore, "n_unspecific": unspecific}
