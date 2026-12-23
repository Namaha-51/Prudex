"""How likely each of the 12 business types is for a brief, as calibrated probabilities.

A small logistic regression on the MiniLM vector of the brief, trained offline by
scripts/train_business_type.py; the weights are a plain JSON file, so the app needs no scikit-learn.
The probabilities were scaled on ideas the model was not trained on, so "70%" is meant to be right about
7 times in 10. The file also keeps the comparison with the older picker (domain_intent.score) and names
the method that won; whichever it is, this module turns it into probabilities.
"""
from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path

import numpy as np

from engines import domain_intent
from engines.competitor_pool import SECTOR_META
from engines.market_scoring import TRADITIONAL_SECTORS, detect_sector

MODEL_PATH = Path(__file__).resolve().parent.parent / "knowledge_base" / "business_type_model.json"
ASK_BELOW = 0.5     # less likely than this: ask the founder. On held-out ideas this asks about 1 in 14.
CLOSE_CALL = 0.6    # when the top two together stay below this, offer three choices
GENERAL = "GENERAL_BUSINESS"


@lru_cache(maxsize=1)
def _model() -> dict:
    return json.loads(MODEL_PATH.read_text(encoding="utf-8"))


def _log_softmax(values: np.ndarray) -> np.ndarray:
    shifted = values - values.max()
    return shifted - np.log(np.exp(shifted).sum())


def combine(model: dict, vector: np.ndarray, picker_scores: dict[str, float]) -> dict[str, float]:
    """Probability of each type from the winning method (same formula as the training script)."""
    method = model["method"]
    picker = _log_softmax(np.array([picker_scores[domain] for domain in model["domains"]]) * model["picker_scale"])
    if method == "current picker":
        logits = picker
    else:
        logits = _log_softmax(np.array(model["weights"]) @ vector + np.array(model["bias"]))
        logits = logits * model["model_scale"] + picker if method.endswith("+ picker") else logits
        logits = logits * model["scale"]
    chances = np.exp(_log_softmax(logits))
    return {domain: float(chance) for domain, chance in zip(model["domains"], chances)}


def pick(fields: dict[str, str]) -> dict:
    """The older picker's result (kept for its example companies) with the type and certainty from the model."""
    intent = domain_intent.score(fields)
    chances = combine(_model(), domain_intent.embed([domain_intent.brief_text(fields)])[0], intent["all_scores"])
    ranked = sorted(chances.items(), key=lambda item: -item[1])
    (top, first), (second, next_best) = ranked[:2]
    sector, _ = detect_sector(fields)
    # YC has almost no traditional businesses, so the model leans towards "brand" for shops, farms and kitchens.
    # When our Indian trade words say otherwise, ask instead of guessing.
    trade_disagrees = sector in TRADITIONAL_SECTORS and SECTOR_META[sector]["domain"] == GENERAL and top != GENERAL and GENERAL in (second, ranked[2][0])
    unsure = first < ASK_BELOW or trade_disagrees
    options = [domain for domain, _ in ranked[:3 if first + next_best < CLOSE_CALL else 2]]
    if trade_disagrees and GENERAL not in options:
        options.append(GENERAL)
    return {**intent, "domain": top, "runner_up": second, "top": round(first, 4), "second": round(next_best, 4),
            "gap": round(first - next_best, 4), "probability": round(first, 4), "ranked": ranked[:4],
            "level": "low" if unsure else "high", "reason": "ambiguous" if unsure else "", "options": options}
