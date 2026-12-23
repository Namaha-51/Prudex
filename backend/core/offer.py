"""What the founder sells, separated from who buys it.

"Attendance app for small restaurants" sells an attendance app; "restaurants" only says who pays. Words that
only describe the buyer must not choose the trade, the rivals or the similar companies.
"""
from __future__ import annotations

import re

_FOR = re.compile(r"\s+(?:(?:built|designed|made|meant)\s+for|aimed\s+at|targeting|for)\s+", re.IGNORECASE)
_WORD = re.compile(r"[A-Za-z][A-Za-z'-]*")


def stem(word: str) -> str:
    """Singular and plural count as one word: factories/factory, restaurants/restaurant."""
    word = word.lower()
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


def offer_text(concept: str, target_user: str) -> str:
    """The idea without the words after "for" that the founder also used to describe the buyer.

    "Tailoring shop for school uniforms" (buyer: parents) keeps the uniforms: they are what is sold."""
    parts = _FOR.split(str(concept or "").strip(), maxsplit=1)
    if len(parts) == 1:
        return parts[0]
    head, tail = parts
    in_head = {stem(word) for word in _WORD.findall(head)}
    buyer = {stem(word) for word in _WORD.findall(target_user or "")} - in_head
    kept = " ".join(_WORD.sub(lambda match: "" if stem(match.group(0)) in buyer else match.group(0), tail).split())
    return f"{head} {kept}".strip()
