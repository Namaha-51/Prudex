"""Short, reusable pieces of the founder's brief for text written without the model.

Everything here is copied or shortened from the brief. Nothing is guessed: a place is only
returned when the brief names one.
"""
from __future__ import annotations

from dataclasses import dataclass
import re

from core.schemas import StructuredBusinessInput
from core.validators import DANGLING_TAIL_WORDS, clean_text, compact_title, one_clause

_PLACE = re.compile(r"\b(?:in|near|around|across)\s+([A-Z][a-z]+(?:\s[A-Z][a-z]+)?)")
_NOT_PLACES = {"Indian", "Instagram", "Facebook", "Google", "English", "Hindi", "India"}


def lower_first(text: str) -> str:
    """Lower-case the first letter unless the word is a name or an abbreviation (HR, BPO, Indian)."""
    first = text.split(" ", 1)[0].strip(",;:")
    if any(char.isupper() for char in first[1:]) or first in {"Indian", "India", "Rs", "Instagram"}:
        return text
    return text[:1].lower() + text[1:]


def short_phrase(value: object, max_words: int) -> str:
    """The start of a brief field, cut at a natural break when it is long."""
    text = one_clause(value, 300)
    for breaks in (r",|;|\s(?:who|that|which|so)\s", r"\s(?:with|aged|living|between|using)\s"):
        if len(text.split()) > max_words:
            head = re.split(breaks, text, maxsplit=1)[0]
            text = head if len(head.split()) >= 2 else text
    words = text.split()[:max_words]
    while len(words) > 1 and words[-1].lower().strip(",;:") in DANGLING_TAIL_WORDS:
        words.pop()
    return " ".join(words).strip(" ,;:")


@dataclass(frozen=True)
class BriefFacts:
    product: str
    buyer: str
    buyer_title: str
    price: str
    price_title: str
    channel: str
    problem: str
    place: str

    @property
    def in_place(self) -> str:
        return f" in {self.place}" if self.place else ""


def brief_facts(brief: StructuredBusinessInput) -> BriefFacts:
    places = [match for field in (brief.target_user, brief.acquisition_channel, brief.concept, brief.core_problem)
              for match in _PLACE.findall(field) if match.split()[0] not in _NOT_PLACES]
    first_price = re.split(r"\s(?:or|plus|and)\s|,(?!\d)", brief.expected_price_point)[0]
    return BriefFacts(
        product=lower_first(short_phrase(brief.concept, 10)) or "this product",
        buyer=lower_first(short_phrase(brief.target_user, 10)) or "your buyers",
        buyer_title=compact_title(re.split(r"\s(?:of|in|at|for|from|who|with|aged|living|across)\s|,", brief.target_user)[0], 4, 34) or "Buyers",
        price=clean_text(brief.expected_price_point, 80).rstrip(". ") or "your price",
        price_title=compact_title(first_price, 5, 36) or "Your price",
        channel=lower_first(short_phrase(brief.acquisition_channel, 12)) or "your sales channel",
        problem=lower_first(one_clause(brief.core_problem, 220)) or "the problem in your brief",
        place=places[0] if places else "",
    )
