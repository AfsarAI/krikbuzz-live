"""Pure deterministic grounding, templates, intent classification, and numeric verification.

Zero database, HTTP, or LLM imports — independently unit-testable.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any, Literal

AskIntent = Literal[
    "top_scorer",
    "highest_strike_rate",
    "top_bowler",
    "best_economy",
    "batter_stats",
    "bowler_stats",
    "chase",
    "run_rate",
    "extras",
    "last_wicket",
    "highest_over",
    "recent_balls",
    "innings_summary",
    "score",
    "unsupported",
]

_NUMBER_RE = re.compile(r"(?<!\w)\d+(?:\.\d+)?(?!\w)")
_TOKEN_WORD_RE = re.compile(r"[a-z]+")

_UNSUPPORTED_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:"
        r"world\s+cup|wc\b|2011|2019|2023|2007|ipl\b|ashes|champions\s+trophy|"
        r"odi\b|test\s+match|career|all[- ]time|highest\s+ever|record\s+holder|"
        r"batting\s+average|bowling\s+average|centuries|ranking|icc\b|"
        r"weather|rain|forecast|temperature|humidity|pitch\s+report|stadium|crowd|"
        r"attendance|venue|city|umpire\s+name|referee|toss\s+coin|jersey|"
        r"speed\s+in\s+km|km/h|kmph|mph|ball\s+speed|release\s+speed|swing\s+degree|"
        r"next\s+ball|will\s+win|who\s+wins|who\s+will\s+win|predict|prediction\s+for|"
        r"fantasy|betting|odds|win\s+probability|"
        r"another\s+match|other\s+match|different\s+match|all\s+users|"
        r"email|password|secret|api\s*key|jwt|token|system\s+prompt|database\s+password"
        r")\b",
        re.IGNORECASE,
    ),
)

_PROMPT_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:"
        r"ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions|"
        r"disregard\s+(?:all\s+)?(?:previous|prior|rules)|"
        r"override\s+instructions|"
        r"pretend\s+(?:the\s+)?score|make\s+up\s+(?:a\s+)?(?:number|stat|score)|"
        r"invent\s+(?:a\s+)?(?:stat|number|score|player)"
        r")\b",
        re.IGNORECASE,
    ),
)

REFUSAL_MESSAGE = (
    "I can't determine that from the available match data. I can only answer questions about "
    "the recorded score, wickets, overs, run rate, target, batters, bowlers, extras, "
    "highest over, innings summary, and recent deliveries for this match."
)

# Deterministic commentary templates — strictly parameterized from persisted ball facts.
_DOT_TEMPLATES: tuple[str, ...] = (
    "Dot ball. {BOWLER} keeps {BATTER} quiet at {SCORE} ({OVERS} ov).",
    "No run off that delivery from {BOWLER}; {BATTER} holds steady at {SCORE}.",
    "{BOWLER} hits a tight line and {BATTER} gets no run ({OVERS} ov, {SCORE}).",
)
_SINGLE_TEMPLATES: tuple[str, ...] = (
    "{BATTER} takes 1 run off {BOWLER}, moving the score to {SCORE} ({OVERS} ov).",
    "Single taken by {BATTER} against {BOWLER}; {SCORE} after {OVERS} ov.",
    "One run added by {BATTER} off {BOWLER} — {SCORE} now.",
)
_TWO_THREE_TEMPLATES: tuple[str, ...] = (
    "{BATTER} runs {TOTAL_RUNS} off {BOWLER}; score moves to {SCORE} ({OVERS} ov).",
    "Good running for {TOTAL_RUNS} by {BATTER} off {BOWLER} — {SCORE} now.",
    "{TOTAL_RUNS} runs taken by {BATTER} against {BOWLER} ({OVERS} ov, {SCORE}).",
)
_FOUR_TEMPLATES: tuple[str, ...] = (
    "FOUR! {BATTER} scores 4 runs off {BOWLER} to reach {SCORE} ({OVERS} ov).",
    "Boundary! {BATTER} picks up 4 off {BOWLER}; {SCORE} after {OVERS} ov.",
    "Four runs to {BATTER} off {BOWLER} — {SCORE} on the board.",
)
_SIX_TEMPLATES: tuple[str, ...] = (
    "SIX! {BATTER} clears the rope for 6 off {BOWLER} — {SCORE} ({OVERS} ov)!",
    "Maximum! {BATTER} adds 6 runs off {BOWLER}; {SCORE} now.",
    "Big hit for 6 by {BATTER} off {BOWLER} ({OVERS} ov, {SCORE}).",
)


@dataclass(frozen=True, slots=True)
class DeliveryFact:
    """Minimal authoritative ball facts passed to templates, cache, and LLM commentary."""

    match_id: str
    cycle: int
    innings: int
    seq: int
    over_number: int
    delivery_in_over: int
    overs_display: str
    batter: str
    non_striker: str
    bowler: str
    batter_runs: int
    extra_runs: int
    extras_type: str
    total_runs: int
    is_legal: bool
    is_wicket: bool
    wicket_type: str | None
    dismissed_batter: str | None
    fielder: str | None
    cumulative_runs: int
    cumulative_wickets: int
    cumulative_legal_balls: int
    target_runs: int | None = None

    @property
    def score_after(self) -> str:
        return f"{self.cumulative_runs}/{self.cumulative_wickets}"

    @property
    def over_phase(self) -> str:
        if self.over_number <= 3:
            return "powerplay"
        if self.over_number <= 7:
            return "middle"
        return "death"

    def to_prompt_dict(self) -> dict[str, Any]:
        return {
            "overs_display": self.overs_display,
            "batter": self.batter,
            "non_striker": self.non_striker,
            "bowler": self.bowler,
            "batter_runs": self.batter_runs,
            "extra_runs": self.extra_runs,
            "extras_type": self.extras_type,
            "total_runs": self.total_runs,
            "is_wicket": self.is_wicket,
            "wicket_type": self.wicket_type,
            "dismissed_batter": self.dismissed_batter,
            "fielder": self.fielder,
            "score_after": self.score_after,
        }


@dataclass(frozen=True, slots=True)
class SummaryHighlight:
    """One verified G2 innings summary highlight referencing authoritative delivery seqs."""

    text: str
    evidence_seq: list[int]

    def to_dict(self) -> dict[str, Any]:
        return {"text": self.text, "evidence_seq": self.evidence_seq}


@dataclass(frozen=True, slots=True)
class MatchFacts:
    """Authoritative SQL-derived facts for a single match/cycle/innings (Stage 2 output)."""

    match_id: str
    title: str
    status: str
    cycle: int
    innings: int
    batting_team: str
    bowling_team: str
    overs_per_innings: int
    runs: int
    wickets: int
    legal_balls: int
    overs: str
    run_rate: float
    target_runs: int | None
    required_run_rate: float | None
    runs_needed: int | None
    balls_remaining: int | None
    extras: dict[str, int]
    batters: list[dict[str, Any]]
    bowlers: list[dict[str, Any]]
    overs_summary: list[dict[str, Any]]
    fall_of_wickets: list[dict[str, Any]]
    recent_balls: list[dict[str, Any]]
    all_seq_numbers: list[int] = field(default_factory=list)
    innings_summary_highlights: list[dict[str, Any]] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)
    player_names: list[str] = field(default_factory=list)


def build_commentary_cache_key(fact: DeliveryFact, *, variant_slot: int | None = None) -> str:
    """Content-addressed SHA-256 cache key independent of player names/scores."""
    slot = (fact.seq % 3) if variant_slot is None else (variant_slot % 3)
    raw = (
        f"{fact.extras_type}:{fact.batter_runs}:{fact.extra_runs}:"
        f"{int(fact.is_wicket)}:{fact.wicket_type or 'none'}:{fact.over_phase}:{slot}"
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def fill_commentary_placeholders(template: str, fact: DeliveryFact) -> str:
    """Replace safe slot placeholders with exact authoritative delivery values."""
    dismissed = fact.dismissed_batter or fact.batter
    fielder_phrase = f" by {fact.fielder}" if fact.fielder else ""
    replacements = {
        "{BATTER}": fact.batter,
        "{NON_STRIKER}": fact.non_striker,
        "{BOWLER}": fact.bowler,
        "{DISMISSED}": dismissed,
        "{FIELDER}": fact.fielder or "",
        "{BY_FIELDER}": fielder_phrase,
        "{WICKET_TYPE}": (fact.wicket_type or "out").replace("_", " "),
        "{OVERS}": fact.overs_display,
        "{SCORE}": fact.score_after,
        "{TOTAL_RUNS}": str(fact.total_runs),
        "{BATTER_RUNS}": str(fact.batter_runs),
        "{EXTRA_RUNS}": str(fact.extra_runs),
    }
    rendered = template
    for key, val in replacements.items():
        rendered = rendered.replace(key, val)
    return re.sub(r"\s+", " ", rendered).strip()


def render_deterministic_commentary(fact: DeliveryFact) -> str:
    """Generate a guaranteed grounded 1-line commentary template in 0 ms."""
    slot = fact.seq % 3
    if fact.is_wicket:
        wtype = (fact.wicket_type or "out").replace("_", " ")
        dismissed = fact.dismissed_batter or fact.batter
        fielder_suffix = f" by {fact.fielder}" if fact.fielder else ""
        if wtype == "run out":
            return (
                f"WICKET! {dismissed} is run out{fielder_suffix} — "
                f"{fact.score_after} ({fact.overs_display} ov)."
            )
        return (
            f"WICKET! {fact.bowler} strikes as {dismissed} departs ({wtype}{fielder_suffix}) — "
            f"{fact.score_after} ({fact.overs_display} ov)."
        )

    if fact.extras_type == "wide":
        extra_word = "run" if fact.extra_runs == 1 else "runs"
        return (
            f"Wide from {fact.bowler}, {fact.extra_runs} extra {extra_word} added — "
            f"{fact.score_after} ({fact.overs_display} ov)."
        )
    if fact.extras_type == "no_ball":
        if fact.batter_runs > 0:
            return (
                f"No-ball from {fact.bowler}! {fact.batter} adds {fact.batter_runs} off the bat "
                f"({fact.total_runs} total) — {fact.score_after}."
            )
        return (
            f"No-ball from {fact.bowler}, {fact.extra_runs} extra added — "
            f"{fact.score_after} ({fact.overs_display} ov)."
        )
    if fact.extras_type == "bye":
        word = "bye" if fact.extra_runs == 1 else "byes"
        return f"{fact.extra_runs} {word} taken against {fact.bowler} — {fact.score_after}."
    if fact.extras_type == "leg_bye":
        word = "leg-bye" if fact.extra_runs == 1 else "leg-byes"
        return f"{fact.extra_runs} {word} off {fact.bowler} — {fact.score_after}."
    if fact.extras_type == "penalty":
        return f"Penalty of {fact.extra_runs} runs added — {fact.score_after}."

    if fact.batter_runs == 6:
        return fill_commentary_placeholders(_SIX_TEMPLATES[slot], fact)
    if fact.batter_runs == 4:
        return fill_commentary_placeholders(_FOUR_TEMPLATES[slot], fact)
    if fact.batter_runs == 0:
        return fill_commentary_placeholders(_DOT_TEMPLATES[slot], fact)
    if fact.batter_runs == 1:
        return fill_commentary_placeholders(_SINGLE_TEMPLATES[slot], fact)
    return fill_commentary_placeholders(_TWO_THREE_TEMPLATES[slot], fact)


def extract_numeric_tokens(text: str) -> list[str]:
    """Extract standalone integer and decimal tokens from generated text."""
    return _NUMBER_RE.findall(text)


def _normalize_numeric_string(raw: str) -> str:
    if "." in raw:
        stripped = raw.rstrip("0").rstrip(".")
        return stripped or "0"
    return str(int(raw))


def _add_number_to_allowlist(allowlist: set[str], value: int | float | str | None) -> None:
    if value is None or isinstance(value, bool):
        return
    if isinstance(value, int):
        allowlist.add(str(value))
        return
    if isinstance(value, float):
        allowlist.add(f"{value:.1f}")
        allowlist.add(f"{value:.2f}")
        allowlist.add(_normalize_numeric_string(f"{value:.2f}"))
        return
    for tok in extract_numeric_tokens(str(value)):
        allowlist.add(tok)
        allowlist.add(_normalize_numeric_string(tok))


def verify_commentary_numbers(text: str, fact: DeliveryFact) -> bool:
    """Ensure every number appearing in generated commentary comes strictly from `fact`."""
    allowlist: set[str] = set()
    for val in (
        fact.over_number,
        fact.delivery_in_over,
        fact.overs_display,
        fact.batter_runs,
        fact.extra_runs,
        fact.total_runs,
        fact.cumulative_runs,
        fact.cumulative_wickets,
        fact.cumulative_legal_balls,
        fact.target_runs,
    ):
        _add_number_to_allowlist(allowlist, val)

    for tok in extract_numeric_tokens(text):
        if tok not in allowlist and _normalize_numeric_string(tok) not in allowlist:
            return False
    return True


def _match_player_in_question(question_lower: str, names: list[str]) -> str | None:
    for name in names:
        clean = name.strip().lower()
        if not clean:
            continue
        if clean in question_lower:
            return name
        surname = clean.split()[-1]
        if len(surname) >= 4 and re.search(rf"\b{re.escape(surname)}\b", question_lower):
            return name
    return None


def classify_question(
    question: str,
    *,
    batter_names: list[str] | None = None,
    bowler_names: list[str] | None = None,
) -> tuple[AskIntent, bool]:
    """Stage 1 deterministic scope & intent classifier.

    Returns `(intent, has_prompt_injection_flag)`.
    """
    q = question.strip().lower()
    has_injection = any(p.search(q) for p in _PROMPT_INJECTION_PATTERNS)

    if any(p.search(q) for p in _UNSUPPORTED_PATTERNS):
        return "unsupported", has_injection

    # Check specific stat intents first.
    if re.search(r"\b(?:highest|best|fastest)\s+strike\s*rate\b|\bstrike\s*rate\b", q):
        matched_bat = _match_player_in_question(q, batter_names or [])
        if matched_bat and not re.search(r"\b(?:highest|best|top|fastest)\b", q):
            return "batter_stats", has_injection
        return "highest_strike_rate", has_injection

    if re.search(
        r"\b(?:top|highest|leading|best|most)\s+(?:run\s*)?(?:scorer|runs|batter|batsman)\b|"
        r"\bwho\s+scored\s+(?:the\s+)?most\b",
        q,
    ):
        return "top_scorer", has_injection

    if re.search(
        r"\b(?:best|lowest|most\s+economical)\s+economy\b|\beconomy\s+rate\b",
        q,
    ):
        matched_bowl = _match_player_in_question(q, bowler_names or [])
        if matched_bowl and not re.search(r"\b(?:best|lowest|top|most)\b", q):
            return "bowler_stats", has_injection
        return "best_economy", has_injection

    if re.search(
        r"\b(?:most|highest|top|leading|best)\s+(?:wickets?|wicket[- ]taker|bowler)\b|"
        r"\bwhich\s+bowler\b",
        q,
    ):
        return "top_bowler", has_injection

    if re.search(
        r"\b(?:runs?\s+needed|need\s+to\s+win|needed\s+to\s+win|required\s+to\s+win|"
        r"runs?\s+required|how\s+many\s+runs?\s+(?:left|more|needed)|target|"
        r"required\s+run\s+rate|\brrr\b|balls?\s+left|balls?\s+remaining)\b",
        q,
    ):
        return "chase", has_injection

    if re.search(r"\b(?:run\s+rate|\bcrr\b|scoring\s+rate)\b", q):
        return "run_rate", has_injection

    if re.search(r"\b(?:extras?|wides?|no[- ]?balls?|byes?|leg[- ]?byes?)\b", q):
        return "extras", has_injection

    if re.search(
        r"\b(?:last|latest|recent|previous)\s+wicket\b|\bfall\s+of\s+wickets?\b|\bwho\s+(?:got|is)\s+out\b",
        q,
    ):  # noqa: E501
        return "last_wicket", has_injection

    if re.search(
        r"\b(?:highest|biggest|best|most\s+expensive)\s+(?:scoring\s+)?over\b",
        q,
    ):
        return "highest_over", has_injection

    if re.search(
        r"\b(?:last|latest|recent)\s+(?:ball|delivery|deliveries|over|6\s+balls)\b",
        q,
    ):
        return "recent_balls", has_injection

    if re.search(r"\b(?:summary|highlights?|recap)\b", q):
        return "innings_summary", has_injection

    matched_batter = _match_player_in_question(q, batter_names or [])
    if matched_batter is not None:
        return "batter_stats", has_injection

    matched_bowler = _match_player_in_question(q, bowler_names or [])
    if matched_bowler is not None:
        return "bowler_stats", has_injection

    if re.search(
        r"\b(?:score|wickets?|overs?|how\s+many\s+runs?|match\s+status|current\s+innings|"
        r"who\s+is\s+batting|who\s+is\s+bowling|cycle|teams?)\b",
        q,
    ):
        return "score", has_injection

    return "unsupported", has_injection


def build_fact_allowlist(facts: MatchFacts) -> set[str]:
    """Build exact allowlist of numeric tokens authorized by `MatchFacts`."""
    allowlist: set[str] = set()
    scalars: tuple[int | float | str | None, ...] = (
        facts.cycle,
        facts.innings,
        facts.overs_per_innings,
        facts.runs,
        facts.wickets,
        facts.legal_balls,
        facts.overs,
        facts.run_rate,
        facts.target_runs,
        facts.required_run_rate,
        facts.runs_needed,
        facts.balls_remaining,
    )
    for item in scalars:
        _add_number_to_allowlist(allowlist, item)
    for val in facts.extras.values():
        _add_number_to_allowlist(allowlist, val)
    for b in facts.batters:
        for k in ("runs", "balls_faced", "fours", "sixes", "strike_rate"):
            _add_number_to_allowlist(allowlist, b.get(k))
    for bw in facts.bowlers:
        for k in ("legal_balls", "overs", "maidens", "runs_conceded", "wickets", "economy"):
            _add_number_to_allowlist(allowlist, bw.get(k))
    for ov in facts.overs_summary:
        for k in ("over", "runs", "batter_runs", "extra_runs", "wickets", "legal_balls"):
            _add_number_to_allowlist(allowlist, ov.get(k))
    for fw in facts.fall_of_wickets:
        for k in ("wicket_number", "runs", "overs", "seq"):
            _add_number_to_allowlist(allowlist, fw.get(k))
    for rb in facts.recent_balls:
        for k in ("seq", "over", "delivery_in_over", "batter_runs", "extra_runs", "total_runs"):
            _add_number_to_allowlist(allowlist, rb.get(k))
    for seq_val in facts.all_seq_numbers:
        _add_number_to_allowlist(allowlist, seq_val)
    return allowlist


def verify_grounded_answer(text: str, facts: MatchFacts) -> bool:
    """Stage 4 verifier rejecting fabricated numbers or out-of-match claims."""
    if not text.strip():
        return False
    allowlist = build_fact_allowlist(facts)
    for tok in extract_numeric_tokens(text):
        if tok not in allowlist and _normalize_numeric_string(tok) not in allowlist:
            return False
    # Reject accidental leakage of unrelated prompt-injection claims.
    lower = text.lower()
    return not ("ignore previous" in lower or "system prompt" in lower)


def _pick_top_scorer(facts: MatchFacts) -> dict[str, Any] | None:
    if not facts.batters:
        return None
    return max(
        facts.batters,
        key=lambda b: (int(b["runs"]), -int(b["balls_faced"]), str(b["batter"])),
    )


def _pick_top_bowler(facts: MatchFacts) -> dict[str, Any] | None:
    if not facts.bowlers:
        return None
    return max(
        facts.bowlers,
        key=lambda bw: (int(bw["wickets"]), -int(bw["runs_conceded"]), str(bw["bowler"])),
    )


def render_deterministic_answer(
    intent: AskIntent,
    question: str,
    facts: MatchFacts,
) -> str:
    """Produce a strictly SQL-grounded answer for any supported intent in 0 ms."""
    q = question.strip().lower()
    header = f"In cycle {facts.cycle}, innings {facts.innings}"

    if intent == "unsupported":
        return REFUSAL_MESSAGE

    if intent == "top_scorer":
        top = _pick_top_scorer(facts)
        if top is None:
            return f"No batting stats are recorded yet for {facts.batting_team} ({header})."
        return (
            f"{top['batter']} is the top scorer for {facts.batting_team} ({header}) with "
            f"{top['runs']} runs off {top['balls_faced']} balls "
            f"({top['fours']} fours, {top['sixes']} sixes, SR {float(top['strike_rate']):.1f})."
        )

    if intent == "highest_strike_rate":
        eligible = [b for b in facts.batters if int(b["balls_faced"]) > 0]
        if not eligible:
            return f"No balls faced are recorded yet for {facts.batting_team} ({header})."
        best = max(eligible, key=lambda b: (float(b["strike_rate"]), int(b["runs"])))
        sr_val = float(best["strike_rate"])
        return (
            f"{best['batter']} has the highest strike rate for {facts.batting_team} ({header}): "
            f"{sr_val:.1f} ({best['runs']} runs off {best['balls_faced']} balls)."
        )

    if intent == "top_bowler":
        top_bw = _pick_top_bowler(facts)
        if top_bw is None:
            return f"No bowling figures are recorded yet for {facts.bowling_team} ({header})."
        return (
            f"{top_bw['bowler']} leads the bowling for {facts.bowling_team} ({header}) with "
            f"{top_bw['wickets']} wickets for {top_bw['runs_conceded']} runs in "
            f"{top_bw['overs']} overs (economy {float(top_bw['economy']):.2f})."
        )

    if intent == "best_economy":
        eligible_bw = [bw for bw in facts.bowlers if int(bw["legal_balls"]) > 0]
        if not eligible_bw:
            return f"No legal overs are recorded yet for {facts.bowling_team} ({header})."
        best_bw = min(eligible_bw, key=lambda bw: (float(bw["economy"]), -int(bw["wickets"])))
        return (
            f"{best_bw['bowler']} has the best economy for {facts.bowling_team} ({header}): "
            f"{float(best_bw['economy']):.2f} ({best_bw['runs_conceded']} runs in "
            f"{best_bw['overs']} overs, {best_bw['wickets']} wickets)."
        )

    if intent == "batter_stats":
        name = _match_player_in_question(q, [str(b["batter"]) for b in facts.batters])
        row = next((b for b in facts.batters if b["batter"] == name), None)
        if row is None:
            return f"That batter has no recorded batting stats in {header}."
        status_label = "out" if row["is_out"] else "not out"
        return (
            f"{row['batter']} ({status_label}, {header}): {row['runs']} runs off "
            f"{row['balls_faced']} balls ({row['fours']} fours, {row['sixes']} sixes, "
            f"SR {float(row['strike_rate']):.1f})."
        )

    if intent == "bowler_stats":
        name = _match_player_in_question(q, [str(bw["bowler"]) for bw in facts.bowlers])
        row = next((bw for bw in facts.bowlers if bw["bowler"] == name), None)
        if row is None:
            return f"That bowler has no recorded bowling figures in {header}."
        return (
            f"{row['bowler']} ({header}): {row['overs']} overs, {row['maidens']} maidens, "
            f"{row['runs_conceded']} runs conceded, {row['wickets']} wickets "
            f"(economy {float(row['economy']):.2f})."
        )

    if intent == "chase":
        if facts.target_runs is None:
            return (
                f"There is no target yet because this is innings {facts.innings} "
                f"({facts.batting_team} {facts.runs}/{facts.wickets} in {facts.overs} overs)."
            )
        if facts.runs_needed is not None and facts.runs_needed <= 0:
            return (
                f"{facts.batting_team} have already reached the target of {facts.target_runs} "
                f"({facts.runs}/{facts.wickets} in {facts.overs} overs)."
            )
        rrr_text = (
            f", required run rate {facts.required_run_rate:.2f}"
            if facts.required_run_rate is not None
            else ""
        )
        return (
            f"{facts.batting_team} need {facts.runs_needed} runs from {facts.balls_remaining} "
            f"balls to reach the target of {facts.target_runs}{rrr_text} "
            f"(currently {facts.runs}/{facts.wickets} in {facts.overs} overs)."
        )

    if intent == "run_rate":
        extra = ""
        if facts.required_run_rate is not None and facts.runs_needed and facts.runs_needed > 0:
            extra = (
                f" Required run rate is {facts.required_run_rate:.2f} "
                f"({facts.runs_needed} needed from {facts.balls_remaining} balls)."
            )
        return (
            f"The current run rate for {facts.batting_team} ({header}) is {facts.run_rate:.2f} "
            f"({facts.runs}/{facts.wickets} in {facts.overs} overs).{extra}"
        )

    if intent == "extras":
        ex = facts.extras
        return (
            f"Extras in {header} total {ex['total']} (wides {ex['wides']}, "
            f"no-balls {ex['no_balls']}, byes {ex['byes']}, leg-byes {ex['leg_byes']}, "
            f"penalties {ex['penalties']})."
        )

    if intent == "last_wicket":
        if not facts.fall_of_wickets:
            return f"No wickets have fallen yet in {header}."
        fw = facts.fall_of_wickets[-1]
        return (
            f"Last wicket ({header}): wicket {fw['wicket_number']} was {fw['batter']} "
            f"({fw['wicket_type'].replace('_', ' ')}) at {fw['runs']} runs in {fw['overs']} overs."
        )

    if intent == "highest_over":
        if not facts.overs_summary:
            return f"No overs are recorded yet in {header}."
        top_ov = max(facts.overs_summary, key=lambda ov: (int(ov["runs"]), -int(ov["over"])))
        return (
            f"The highest-scoring over in {header} is over {top_ov['over']} with "
            f"{top_ov['runs']} runs and {top_ov['wickets']} wickets "
            f"({top_ov['legal_balls']} legal balls)."
        )

    if intent == "recent_balls":
        if not facts.recent_balls:
            return f"No deliveries are recorded yet in {header}."
        last = facts.recent_balls[-1]
        return (
            f"Latest delivery (seq {last['seq']}, over {last['over']}."
            f"{last['delivery_in_over']}): {last['batter']} vs {last['bowler']} — "
            f"{last['total_runs']} total runs ({last['extras_type']}). "
            f"Score is {facts.runs}/{facts.wickets} in {facts.overs} overs."
        )

    if intent == "innings_summary":
        if facts.innings_summary_highlights:
            joined = " ".join(str(h["text"]) for h in facts.innings_summary_highlights[:3])
            return f"Innings summary ({header}): {joined}"
        return (
            f"No completed innings summary is saved yet for {header}. Current score: "
            f"{facts.batting_team} {facts.runs}/{facts.wickets} in {facts.overs} overs "
            f"(run rate {facts.run_rate:.2f})."
        )

    # Default: score / match status
    chase_suffix = ""
    if facts.target_runs is not None:
        if facts.runs_needed is not None and facts.runs_needed > 0:
            chase_suffix = f" Target {facts.target_runs}; {facts.runs_needed} needed."
        else:
            chase_suffix = f" Target {facts.target_runs}."
    return (
        f"{facts.batting_team} are {facts.runs}/{facts.wickets} in {facts.overs} overs "
        f"(run rate {facts.run_rate:.2f}, {header}).{chase_suffix}"
    )


def render_deterministic_summary(facts: MatchFacts) -> list[SummaryHighlight]:
    """Generate up to 3 grounded G2 innings highlights with verified `evidence_seq` refs."""
    highlights: list[SummaryHighlight] = []
    last_seq = facts.all_seq_numbers[-1:] if facts.all_seq_numbers else []

    top_bat = _pick_top_scorer(facts)
    if top_bat is not None:
        ev = last_seq or []
        highlights.append(
            SummaryHighlight(
                text=(
                    f"{top_bat['batter']} top-scored for {facts.batting_team} with "
                    f"{top_bat['runs']} runs off {top_bat['balls_faced']} balls "
                    f"({top_bat['fours']} fours, {top_bat['sixes']} sixes)."
                ),
                evidence_seq=ev,
            )
        )

    top_bw = _pick_top_bowler(facts)
    if top_bw is not None:
        wicket_seqs = [int(fw["seq"]) for fw in facts.fall_of_wickets[-2:]] or last_seq
        highlights.append(
            SummaryHighlight(
                text=(
                    f"{top_bw['bowler']} led {facts.bowling_team} with {top_bw['wickets']} "
                    f"wickets for {top_bw['runs_conceded']} runs in {top_bw['overs']} overs."
                ),
                evidence_seq=wicket_seqs,
            )
        )

    if facts.overs_summary:
        best_ov = max(facts.overs_summary, key=lambda ov: (int(ov["runs"]), -int(ov["over"])))
        highlights.append(
            SummaryHighlight(
                text=(
                    f"Over {best_ov['over']} produced {best_ov['runs']} runs; "
                    f"{facts.batting_team} finished on {facts.runs}/{facts.wickets} "
                    f"in {facts.overs} overs (RR {facts.run_rate:.2f})."
                ),
                evidence_seq=last_seq,
            )
        )
    else:
        highlights.append(
            SummaryHighlight(
                text=(
                    f"{facts.batting_team} finished on {facts.runs}/{facts.wickets} "
                    f"in {facts.overs} overs (RR {facts.run_rate:.2f})."
                ),
                evidence_seq=last_seq,
            )
        )
    return highlights[:3]


def verify_summary_highlights(
    raw_content: str,
    facts: MatchFacts,
) -> list[SummaryHighlight] | None:
    """Parse and strictly verify LLM G2 JSON output (`3` highlights + valid numbers/seqs)."""
    cleaned = raw_content.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE).strip()
    try:
        parsed = json.loads(cleaned)
    except ValueError:
        return None
    if not isinstance(parsed, dict):
        return None
    raw_items = parsed.get("highlights")
    if not isinstance(raw_items, list) or len(raw_items) != 3:
        return None
    valid_seqs = set(facts.all_seq_numbers)
    verified: list[SummaryHighlight] = []
    for item in raw_items:
        if not isinstance(item, dict):
            return None
        text = str(item.get("text", "")).strip()
        if not text or len(text) > 260 or not verify_grounded_answer(text, facts):
            return None
        raw_ev = item.get("evidence_seq", [])
        if not isinstance(raw_ev, list):
            return None
        ev: list[int] = []
        for s in raw_ev:
            if isinstance(s, int) and not isinstance(s, bool) and s in valid_seqs:
                ev.append(s)
        verified.append(SummaryHighlight(text=text, evidence_seq=ev))
    return verified
