"""Plain everyday English: the rule every prompt carries, and the check that catches business jargon.

Flow for a stage: collect its display strings, call plain_texts(). Strings with jargon (or titles that
are too long) go back to the model once for a rewrite. Anything it does not fix gets a word-for-word
swap, so listed jargon never reaches the board even when the model is down.
"""
from __future__ import annotations

import json
import re

from core import llm_stage
from core.places import drop_stray_cities, stray_cities
from core.validators import clean_text

PLAIN_LANGUAGE_RULE = (
    "PLAIN ENGLISH (must follow): write for a shop or small-business owner who has never read a business book. "
    "Short sentences, under 20 words each. Everyday words only. Say who does what. "
    "No investor, consulting or software-company words: not churn, CAC, retention, wedge, moat, incumbent, friction, value proposition, "
    "monetisation, conversion, cohort, KPI, unit economics, workflow, leverage, scalable, stakeholder, at scale. "
    "If a legal or trade term is needed (such as PF, GST or FSSAI), explain it in brackets the first time."
)

# (pattern, plain words). Longer phrases first: they are tried in this order.
_TERMS: tuple[tuple[str, str], ...] = (
    (r"(?:12-month )?cac payback(?: period)?", "time to earn back what a new customer costs"),
    (r"customer acquisition costs?|cac", "cost of winning a customer"),
    (r"(?:customer )?lifetime value|ltv", "total a customer pays over time"),
    (r"net revenue retention|gross retention|customer retention|retention rate", "share of customers who stay"),
    (r"retention", "keeping customers"),
    (r"(?:logo |customer )?churn(?: rate)?", "customers leaving"),
    (r"unit economics", "profit on each sale"),
    (r"contribution margins?", "money left from each sale"),
    (r"go[- ]to[- ]market(?: strategy)?|gtm", "plan for reaching buyers"),
    (r"product[- ]market fit|pmf", "proof that people want it"),
    (r"(?:unique )?value propositions?|value props?", "main benefit"),
    (r"standout wedge|wedge", "way to stand out"),
    (r"(?:competitive |technical )?moats?", "lasting advantage"),
    (r"incumbents", "existing sellers"),
    (r"incumbent", "existing seller"),
    (r"moneti[sz]ation", "way of charging"),
    (r"moneti[sz]e", "charge for"),
    (r"acquisition channels?", "way of reaching buyers"),
    (r"customer acquisition", "winning customers"),
    (r"conversion rates?", "share of people who buy"),
    (r"(?:sales )?funnel", "path to a sale"),
    (r"cohorts?", "group of customers"),
    (r"north star(?: metric)?", "main number to watch"),
    (r"kpis?", "numbers to watch"),
    (r"time[- ]to[- ](?:first[- ])?value", "time until the buyer sees a benefit"),
    (r"pain points?", "problem"),
    (r"bottlenecks", "weak spots"),
    (r"bottleneck", "weak spot"),
    (r"frictionless", "easy"),
    (r"frictions?", "difficulty"),
    (r"disintermediation", "buyers and sellers dealing directly"),
    (r"take rate", "commission"),
    (r"throughput", "amount handled"),
    (r"procurement", "buying process"),
    (r"stakeholders", "people involved"),
    (r"stakeholder", "person involved"),
    (r"work ?flows", "daily steps"),
    (r"work ?flow", "daily routine"),
    (r"leveraging", "using"),
    (r"leverages", "uses"),
    (r"leverage", "use"),
    (r"synerg(?:y|ies)", "working together"),
    (r"scalability", "ability to grow"),
    (r"scalable", "easy to grow"),
    (r"at scale", "with many customers"),
    (r"seamless(?:ly)?", "easy"),
    (r"holistic", "complete"),
    (r"end[- ]to[- ]end", "complete"),
    (r"best[- ]in[- ]class", "very good"),
    (r"ecosystems?", "group of businesses"),
    (r"granular", "detailed"),
    (r"de[- ]risk", "make safer"),
    (r"white ?space|blue ocean|non-consumption", "unmet need"),
    (r"value[- ]add(?:ed)?", "extra benefit"),
    (r"cloud[- ]native", "online"),
    (r"traction", "early sales"),
    (r"runway", "months of cash left"),
    (r"burn rate", "money spent each month"),
    (r"total addressable market|tam", "number of possible buyers"),
    (r"icps?", "target buyers"),
    (r"mvp", "first simple version"),
    (r"[am]rr", "repeat income"),
    (r"arpu", "average paid by each customer"),
    (r"sla", "written service promise"),
    (r"roi", "gain compared with cost"),
)
_COMPILED = tuple((re.compile(rf"\b(?:{pattern})\b(?!\s*\()", re.IGNORECASE), plain) for pattern, plain in _TERMS)
_NUMBER = re.compile(r"\d[\d,.]*")


def jargon_in(text: object, allowed: str = "") -> list[str]:
    """Jargon found in the text, except a term explained in brackets or one the founder used in the brief."""
    known = str(allowed or "").lower()
    found: list[str] = []
    for pattern, _ in _COMPILED:
        for match in pattern.finditer(str(text or "")):
            word = match.group(0).lower()
            if word not in found and not re.search(rf"\b{re.escape(word)}\b", known):
                found.append(word)
    return found


def swap_terms(text: str, allowed: str = "") -> str:
    """Replace each listed term with its everyday words. Used when no model rewrite is available."""
    keep = set(jargon_in(allowed))

    def replacement(plain: str):
        def swap(match: re.Match) -> str:
            word = match.group(0)
            if word.lower() in keep:
                return word
            # Capitalise only where the sentence or title starts.
            return plain[:1].upper() + plain[1:] if match.start() == 0 and word[:1].isupper() else plain
        return swap

    for pattern, plain in _COMPILED:
        text = pattern.sub(replacement(plain), text)
    return text


def _numbers(text: str) -> set[str]:
    return {match.rstrip(".,").replace(",", "") for match in _NUMBER.findall(text)}


def rewrite_prompt(items: list[dict]) -> str:
    return f"""SYSTEM: You are a plain-English editor. Return JSON only.
{PLAIN_LANGUAGE_RULE}

Rewrite each text below. Keep the meaning, the names and every number exactly. Add no new facts. "avoid" lists the words that must go; if one is a city, say "your area" instead. If "max_words" is given, the text is a title: make it a complete phrase within that many words.

TEXTS:
{json.dumps(items, ensure_ascii=False)}

Return exactly {{"texts":[{{"id":"given id","text":"rewritten text"}}]}} with every id once."""


def plain_texts(stage: str, texts: dict[str, str], *, allowed: str = "", max_words: dict[str, int] | None = None, known_places: str = "") -> dict[str, str]:
    """The same texts in plain English. Clean texts come back untouched and cost no model call.

    A city that is neither in the brief (`allowed`) nor in `known_places` (checked company records) is taken out."""
    limits = max_words or {}
    places = f"{allowed} {known_places}"
    items = []
    for key, text in texts.items():
        found = jargon_in(text, allowed) + stray_cities(text, places)
        too_long = key in limits and len(text.split()) > limits[key]
        if found or too_long:
            items.append({"id": key, "text": text, "avoid": found, **({"max_words": limits[key]} if key in limits else {})})
    if not items:
        return dict(texts)
    budget = min(2400, 200 + sum(len(item["text"]) for item in items) // 2)
    reply = llm_stage.stage_model_json(f"{stage}-plain", rewrite_prompt(items), num_predict=budget, temperature=0.1) or {}
    rows = reply.get("texts") if isinstance(reply, dict) else None
    written = {str(row.get("id")): clean_text(row.get("text"), 1400) for row in rows if isinstance(row, dict)} if isinstance(rows, list) else {}
    result, fixed = dict(texts), 0
    for item in items:
        key, original = item["id"], item["text"]
        new = written.get(key, "")
        good = (
            bool(new) and not jargon_in(new, allowed) and not stray_cities(new, places)
            and _numbers(new) <= _numbers(original)  # a rewrite may not add figures
            and (len(new.split()) <= limits[key] if key in limits else len(new) <= 2 * len(original) + 60)
        )
        fixed += good
        result[key] = new if good else drop_stray_cities(swap_terms(original, allowed), places)
    print(f"{stage}: plain-English check rewrote {fixed}/{len(items)} texts")
    return result
