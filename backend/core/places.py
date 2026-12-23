"""Places the founder named, and the check that keeps every other city off the board."""
from __future__ import annotations

import re

from core.config import CITY_ALIASES, EXTRA_BRIEF_CITIES, ICP_MARKETS

CITY_REGIONS: dict[str, str] = {**dict(ICP_MARKETS), **dict(EXTRA_BRIEF_CITIES)}
_CANONICAL = {**{city.lower(): city for city in CITY_REGIONS}, **CITY_ALIASES}
# Whole words only: "franchise" contains "ranchi".
_CITY = re.compile(r"\b(?:" + "|".join(re.escape(name) for name in sorted(_CANONICAL, key=len, reverse=True)) + r")\b", re.IGNORECASE)


def named_cities(text: object) -> list[str]:
    """Known cities in the text, in order, under one spelling (Bangalore and Bengaluru are the same)."""
    return list(dict.fromkeys(_CANONICAL[match.lower()] for match in _CITY.findall(str(text or ""))))


def stray_cities(text: object, known_text: str) -> list[str]:
    """Cities as written in the text that the known text (the brief, checked company records) never names."""
    known = set(named_cities(known_text))
    return list(dict.fromkeys(match for match in _CITY.findall(str(text or "")) if _CANONICAL[match.lower()] not in known))


def drop_stray_cities(text: str, known_text: str, area: str = "your area") -> str:
    """Put a neutral phrase where a city nobody mentioned stands."""
    known = set(named_cities(known_text))

    def swap(match: re.Match) -> str:
        if _CANONICAL[match.group(0).lower()] in known:
            return match.group(0)
        return area[:1].upper() + area[1:] if match.start() == 0 else area

    return _CITY.sub(swap, text)
