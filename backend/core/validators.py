"""Text cleaning and the boilerplate, template and numeric checks used by schemas and stages."""
import json
import re

from pydantic import ValidationError


SEMANTIC_TEMPLATE_EVASION_ERROR = (
    "Semantic Template Evasion Detected. You are repeating suffixes or sentence structures. "
    "Generate entirely unique, domain-specific sentences."
)


# These are generic sentence shells, not domain language.  They are deliberately
# narrow: shared operational benchmarks are legitimate when the same physical
# constraint is being discussed from different angles.
GENERIC_TEMPLATE_PATTERNS = (
    r"\bobserve the live\b",
    r"\bwith one icp\b",
    r"\brun a paid or operational test\b",
    r"\bstop expansion if\b",
    r"\bcurated .{0,80}? incumbent with a calculated competitive strength proxy\b",
    r"\bcontain the .{0,80}? incident that inflates\b",
    r"\bmap (?:the )?.{0,80}? trigger(?:,|\s)+(?:owner|owner and)\b",
    r"\btreat .{0,80}? as the explicit release gate\b",
    r"\bset a founder owned threshold\b",
    r"\bis a governing metric\b",
)


# Keep a separate expression because a quantified, domain-named limit can be
# useful, while an unqualified instruction to merely "establish a threshold"
# is filler.  The explicitly banned "domain-specific release threshold"
# remains boilerplate even when a model appends a number to evade the rule.
GENERIC_THRESHOLD_PATTERN = re.compile(
    r"\b(?:establish|define|create|set)\s+(?:a|the)?\s*"
    r"(?P<qualifier>(?:(?:domain[- ]specific|release)\s+)*)threshold\b"
)


def clean_text(value: object, limit: int) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return text[:limit]


def serialise_suggested_solution(value: object, limit: int = 1400) -> str:
    """Convert Stage 3's list output into the numbered Markdown the canvas uses."""
    if isinstance(value, (list, tuple)):
        steps = [
            clean_text(item, 420)
            for item in value
            if isinstance(item, str) and clean_text(item, 420)
        ]
        return "\n".join(f"{index}. {step}" for index, step in enumerate(steps, start=1))[:limit]

    raw = str(value or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = [
        re.sub(r"^\s*(?:[-*]|\d+[.)])\s*", "", line).strip()
        for line in raw.split("\n")
        if line.strip()
    ]
    if len(lines) > 1:
        return "\n".join(
            f"{index}. {clean_text(line, 420)}"
            for index, line in enumerate(lines, start=1)
        )[:limit]
    return clean_text(raw, limit)


def normalise_solution_text(value: object) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", str(value or "").lower()))


def solution_steps(value: object) -> list[str]:
    lines = serialise_suggested_solution(value).replace("\r", "").split("\n")
    parsed = [re.sub(r"^\s*(?:[-*]|\d+[.)])\s*", "", line).strip() for line in lines if line.strip()]
    return parsed or [str(value or "").strip()]


def semantic_atoms(value: object) -> list[str]:
    """Split list bullets and sentences without treating decimal thresholds as boundaries."""
    atoms: list[str] = []
    for step in solution_steps(value):
        atoms.extend(
            fragment.strip()
            for fragment in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", step)
            if fragment.strip()
        )
    return atoms


def normalized_template_tokens(value: object) -> list[str]:
    """Normalize wording and numeric variations before comparing template signatures."""
    return ["<num>" if token.isdigit() else token for token in normalise_solution_text(value).split()]


def generic_template_marker(value: object) -> str:
    """Return a stable marker only for known generic prose shells.

    This intentionally does *not* fingerprint arbitrary language.  The same
    quantified operational constraint can correctly appear in a KPI, an
    operating instruction, and a competitor comparison without becoming a
    template violation.
    """
    normalized = " ".join(normalized_template_tokens(value))
    for index, pattern in enumerate(GENERIC_TEMPLATE_PATTERNS):
        if re.search(pattern, normalized):
            return f"generic-pattern-{index}"
    threshold_match = GENERIC_THRESHOLD_PATTERN.search(normalized)
    if threshold_match and (
        threshold_match.group("qualifier").strip()
        or not contains_explicit_numeric_benchmark(value)
    ):
        return "generic-threshold-instruction"
    return ""


def repeated_terminal_suffix_detected(values: object, repeat_limit: int = 3) -> bool:
    """Compatibility check that now flags only repeated generic boilerplate.

    Previous versions compared every 5–7-word suffix.  That turned valid
    domain metrics such as a route-throughput target into false positives and
    rewarded awkward paraphrasing.  Preserve the public helper, but limit it
    to the generic shells this pipeline actually forbids.
    """
    if not isinstance(values, (list, tuple, set)):
        return False
    marker_counts: dict[str, int] = {}
    for value in values:
        entry_markers = {
            marker
            for atom in semantic_atoms(value)
            if (marker := generic_template_marker(atom))
        }
        for marker in entry_markers:
            marker_counts[marker] = marker_counts.get(marker, 0) + 1
    return any(count >= repeat_limit for count in marker_counts.values())


def semantic_template_evasion_detected(values: object, repeat_limit: int = 3) -> bool:
    """Reject known boilerplate, while allowing legitimate shared metrics.

    `repeat_limit` remains part of the helper signature for callers from the
    earlier strict implementation.  A known generic shell is rejected on first
    use; repeating it merely makes the failure more obvious.  Ordinary 5–7-word
    overlaps are deliberately ignored.
    """
    if not isinstance(values, (list, tuple, set)):
        return bool(generic_template_marker(values))
    return any(generic_template_marker(atom) for value in values for atom in semantic_atoms(value))


def contains_banned_semantic_template(value: object) -> bool:
    """Block only named generic boilerplate families, not domain-specific copy."""
    if isinstance(value, (list, tuple, set)):
        return any(contains_banned_semantic_template(item) for item in value)
    return bool(generic_template_marker(value))


def contains_explicit_numeric_benchmark(value: object) -> bool:
    """A KPI without a written numeral is a placeholder, not a founder test threshold."""
    return bool(re.search(r"\d", str(value or "")))


def contains_raw_brief_substring(value: object, raw_fragments: object, minimum_characters: int = 31) -> bool:
    """Find a meaningful contiguous raw-brief copy without punishing common terms."""
    candidate = normalise_solution_text(value)
    if not candidate or not isinstance(raw_fragments, (list, tuple)):
        return False
    for fragment in raw_fragments:
        raw = normalise_solution_text(fragment)
        if len(raw) < minimum_characters:
            continue
        if raw in candidate:
            return True
        words = raw.split()
        for start in range(len(words)):
            phrase: list[str] = []
            for word in words[start:]:
                phrase.append(word)
                joined = " ".join(phrase)
                if len(joined) >= minimum_characters and joined in candidate:
                    return True
    return False


def solutions_share_boilerplate(left: object, right: object) -> bool:
    """Catch rewritten Mad-Libs answers while allowing genuinely different domain actions."""
    left_normalized = normalise_solution_text(left)
    right_normalized = normalise_solution_text(right)
    if not left_normalized or not right_normalized:
        return False
    if left_normalized == right_normalized:
        return True
    left_steps = {normalise_solution_text(step) for step in solution_steps(left)}
    right_steps = {normalise_solution_text(step) for step in solution_steps(right)}
    left_steps.discard("")
    right_steps.discard("")
    if len(left_steps & right_steps) >= 2:
        return True
    # A 24-token copied run identifies a lifted sentence without rejecting
    # distinct operating advice that naturally shares a metric or control.
    left_tokens = left_normalized.split()
    right_tokens = right_normalized.split()
    if len(left_tokens) >= 24 and len(right_tokens) >= 24:
        left_ngrams = {tuple(left_tokens[index:index + 24]) for index in range(len(left_tokens) - 23)}
        right_ngrams = {tuple(right_tokens[index:index + 24]) for index in range(len(right_tokens) - 23)}
        if left_ngrams & right_ngrams:
            return True
    overlap = len(set(left_tokens) & set(right_tokens)) / max(1, len(set(left_tokens) | set(right_tokens)))
    # The dedicated suffix validator catches template families across the board;
    # reserve pairwise overlap for almost verbatim cloned answers.
    return overlap >= 0.96


def normalise_title_text(value: object) -> str:
    """Create a comparison form for detecting copied brief fragments."""
    return " ".join(re.findall(r"[a-z0-9]+", clean_text(value, 160).lower()))


def parse_llm_json(raw_response: object) -> dict:
    """Parse a JSON object even when the model accidentally wraps it in fences."""
    if not isinstance(raw_response, str):
        raise ValueError("The model did not return text.")
    response = raw_response.strip()
    if response.startswith("```"):
        response = re.sub(r"^```(?:json)?\s*", "", response, flags=re.IGNORECASE)
        response = re.sub(r"\s*```$", "", response).strip()
    try:
        parsed = json.loads(response)
    except json.JSONDecodeError:
        start = response.find("{")
        if start == -1:
            raise ValueError("The model response did not contain a JSON object.")
        try:
            parsed, _ = json.JSONDecoder().raw_decode(response[start:])
        except json.JSONDecodeError as error:
            raise ValueError(f"The model returned invalid JSON: {error.msg}") from error
    if not isinstance(parsed, dict):
        raise ValueError("The model JSON must be an object.")
    return parsed


DANGLING_TAIL_WORDS = {"and", "or", "to", "for", "of", "with", "in", "on", "at", "by", "the", "a", "an", "from", "&"}


def one_clause(value: object, limit: int = 170) -> str:
    """One clean clause: first sentence only, cut at a word boundary, no dangling 'and…'."""
    text = clean_text(value, 600).replace("…", " ").replace("...", " ")
    text = re.split(r"(?<=[.!?])\s+", text, maxsplit=1)[0]
    text = re.sub(r"[.!?;:,\s]+$", "", text).replace("(", ", ").replace(")", "")
    text = " ".join(text.split())
    if len(text) > limit:
        text = text[:limit].rsplit(" ", 1)[0]
    words = text.split()
    while words and words[-1].lower().strip(",;") in DANGLING_TAIL_WORDS:
        words.pop()
    text = " ".join(words).rstrip(",; ")
    return text[:1].upper() + text[1:] if text else ""


def validation_repair_message(error: Exception) -> str:
    """Create a compact repair turn without echoing malformed model input."""
    if isinstance(error, ValidationError):
        try:
            details = error.errors(include_url=False, include_input=False)
        except TypeError:
            details = error.errors()
        explanations = []
        for item in details[:8]:
            location = ".".join(str(part) for part in item.get("loc", ())) or "payload"
            message = clean_text(item.get("msg"), 280)
            if message:
                explanations.append(f"{location}: {message}")
        summary = "; ".join(explanations)
    else:
        summary = clean_text(str(error), 1400)
    summary = summary or "The response did not meet the required JSON schema."
    return (
        "Your previous JSON output failed validation with this error: "
        f"{summary}. Please fix the exact issue and regenerate the JSON."
    )


def repair_prompt_suffix(validation_feedback: str) -> str:
    """Encode the retry as a follow-up turn inside the single prompt."""
    feedback = clean_text(validation_feedback, 1800)
    return f"\n\nUSER: {feedback}" if feedback else ""


# --- Board node titles (issue a) ---------------------------------------------
TITLE_STOPWORDS = frozenset(
    "a an and are as at be by for from in into is it its of on or the their this to with without via per "
    "than that over under across through risk risks issue issues problem problems challenge challenges".split()
)


def title_tokens(value: object) -> set[str]:
    """Content words of a title, reduced to a 5-letter stem so 'farmers' matches 'farmer'."""
    return {word[:5] for word in re.findall(r"[a-z0-9₹]+", str(value or "").lower()) if word not in TITLE_STOPWORDS and len(word) > 2}


def compact_title(value: object, max_words: int, max_chars: int) -> str:
    """A canvas-sized title from free text: first clause, at most max_words words and max_chars characters."""
    words = re.sub(r"^(?:through|via|by|using|with)\s+", "", one_clause(value, 200), flags=re.I).split()[:max_words]
    while words and (len(" ".join(words)) > max_chars or words[-1].lower().strip(",;:") in DANGLING_TAIL_WORDS | TITLE_STOPWORDS):
        words.pop()
    title = " ".join(words).strip(",;:- ")
    return title[:1].upper() + title[1:]


def node_title_problem(title: str, grounding_text: str, *, max_words: int, max_chars: int) -> str | None:
    """Why a generated node title is unusable, or None. Titles must name this pitch's mechanics."""
    words = title.split()
    if not 2 <= len(words) <= max_words or len(title) > max_chars:
        return f"title '{title}' must be 2-{max_words} words and at most {max_chars} characters"
    if not title_tokens(title) & title_tokens(grounding_text):
        return f"title '{title}' is generic; name a specific mechanic, buyer, channel or bottleneck from this pitch"
    return None
