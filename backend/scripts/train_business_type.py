"""Train the business-type model, compare it with the current picker, and save whichever wins.

    cd backend
    .venv\\Scripts\\python.exe -m pip install scikit-learn      (training only; the app does not need it)
    .venv\\Scripts\\python.exe scripts\\train_business_type.py --embed   (about a minute, once; saves the text vectors)
    .venv\\Scripts\\python.exe scripts\\train_business_type.py           (compare and save)

Data
  train   YC companies whose sub-industry maps to one of our 12 types, plus the curated Indian examples.
          The 240 YC test companies are never trained on.
  tests   A) 240 YC companies (the same ones scripts/eval_domain.py uses), split into a "tune" half, used to
             choose between methods and to fit the probability scale, and a "check" half, only reported;
          B) scripts/business_type_check.json: short Indian ideas written by hand for this check, a quarter of them
             traditional businesses, split the same way.
  The 30 briefs in evals/ are not read here.

Every random choice is seeded, so a rerun gives the same results (weights can differ by a rounding digit).
CURATED_WEIGHT was looked at on the tune half only (2 to 32 gave much the same accuracy) and left at 8.
"""
from __future__ import annotations

import argparse
import json
import random
from pathlib import Path
import re
import sys

import numpy as np

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / "scripts"))

from engines import domain_intent as di  # noqa: E402
from engines.business_type import MODEL_PATH  # noqa: E402
from eval_domain import test_set  # noqa: E402

VECTORS = BACKEND / "data" / "business_type_vectors.npz"
CHECK_PATH = BACKEND / "scripts" / "business_type_check.json"
DOMAINS = list(di.DOMAIN_LABELS)
INDEX = {domain: number for number, domain in enumerate(DOMAINS)}
CURATED_WEIGHT = 8.0  # one curated example counts as much as this many YC companies
MAX_PER_TYPE = 100  # YC companies per type, so business software (over half of YC) does not drown the rest


def yc_training_rows(exclude: set[str]) -> list[tuple[str, str]]:
    rows: dict[str, list[tuple[str, str]]] = {}
    for record in json.loads((BACKEND / "knowledge_base" / "companies.json").read_text(encoding="utf-8")):
        domain = di.YC_CATEGORY_TO_DOMAIN.get(record.get("subindustry") or "")
        if domain and record.get("one_liner") and record["id"] not in exclude:
            first = re.split(r"(?<=[.!?])\s", record.get("description") or "")[0][:300]
            rows.setdefault(domain, []).append((domain, f"{record['one_liner']}. {first}".strip()))
    pick = random.Random(0)
    return [row for domain in sorted(rows) for row in pick.sample(rows[domain], min(MAX_PER_TYPE, len(rows[domain])))]


def load_tests() -> tuple[list[dict], list[dict]]:
    return test_set(), json.loads(CHECK_PATH.read_text(encoding="utf-8"))


class _KnownQueries:
    """The company index, asked with vectors that are already computed instead of embedding each text again."""

    def __init__(self, collection, lookup) -> None:
        self.collection, self.lookup = collection, lookup

    def query(self, *, query_texts, **options):
        return self.collection.query(query_embeddings=self.lookup(query_texts).tolist(), **options)


def embed_all() -> None:
    """All text vectors and the current picker's scores, saved so the comparison itself takes seconds."""
    yc_test, india_test = load_tests()
    ids = frozenset(case["id"] for case in yc_test)
    train = yc_training_rows(set(ids))
    curated = [(domain, text) for domain, texts in di.DOMAIN_EXAMPLES.items() for text in texts]
    tests = [*yc_test, *india_test]

    texts = [text for _, text in [*train, *curated]] + [di.brief_text(case["fields"]) for case in tests]
    known = dict(zip(texts, di.embed_fast(texts)))

    def vectors(wanted: list[str]) -> np.ndarray:
        return np.stack([known[text] for text in wanted])

    # Score the current picker with its own code, only skipping repeated embedding.
    di._embed = vectors
    engine = di._case_engine()
    engine.collection = _KnownQueries(engine.collection, vectors)
    picker = np.zeros((len(tests), len(DOMAINS)), dtype=np.float32)
    for row, case in enumerate(tests):
        scored = di.score(case["fields"], exclude_ids=ids)
        for domain, value in scored["all_scores"].items():
            picker[row, INDEX[domain]] = value
    VECTORS.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        VECTORS, train_x=vectors([text for _, text in train]), train_y=[INDEX[domain] for domain, _ in train],
        curated_x=vectors([text for _, text in curated]), curated_y=[INDEX[domain] for domain, _ in curated],
        test_x=vectors([di.brief_text(case["fields"]) for case in tests]), test_y=[INDEX[case["truth"]] for case in tests],
        picker=picker, yc_count=len(yc_test),
    )
    print(f"saved {VECTORS.name}: {len(train)} YC + {len(curated)} curated to train on, {len(yc_test)} YC + {len(india_test)} Indian to test on")


def softmax(logits: np.ndarray) -> np.ndarray:
    shifted = np.exp(logits - logits.max(axis=1, keepdims=True))
    return shifted / shifted.sum(axis=1, keepdims=True)


def log_loss(logits: np.ndarray, truth: np.ndarray, scale: float, weight: np.ndarray) -> float:
    chosen = softmax(logits * scale)[np.arange(len(truth)), truth]
    return float(-(weight * np.log(np.clip(chosen, 1e-9, None))).sum() / weight.sum())


def fit_scale(logits: np.ndarray, truth: np.ndarray, weight: np.ndarray) -> float:
    """Temperature scaling: the one number that makes the probabilities honest on the tune half."""
    return float(min(np.geomspace(0.05, 200, 400), key=lambda scale: log_loss(logits, truth, scale, weight)))


def calibration_error(probabilities: np.ndarray, truth: np.ndarray, bins: int = 8) -> float:
    """Expected calibration error with equal-sized groups: the average gap between "how sure" and "how often right"."""
    sure, right = probabilities.max(axis=1), probabilities.argmax(axis=1) == truth
    groups = np.array_split(np.argsort(sure), bins)
    return float(sum(len(group) * abs(sure[group].mean() - right[group].mean()) for group in groups if len(group)) / len(truth))


def compare() -> int:
    from sklearn.linear_model import LogisticRegression

    data = np.load(VECTORS)
    truth, yc_count = data["test_y"], int(data["yc_count"])
    is_india = np.arange(len(truth)) >= yc_count
    tune = np.arange(len(truth)) % 2 == 0
    # The Indian set is smaller; weigh both sets equally so YC does not decide everything.
    weight = np.where(is_india, 1 / is_india.sum(), 1 / yc_count)

    x = np.concatenate([data["train_x"], data["curated_x"]])
    y = np.concatenate([data["train_y"], data["curated_y"]])
    share = np.concatenate([np.ones(len(data["train_y"])), np.full(len(data["curated_y"]), CURATED_WEIGHT)])
    # Balance the types: without this, B2B software (over half of YC) wins every close call.
    totals = np.bincount(y, weights=share, minlength=len(DOMAINS))
    share = share / totals[y] * len(y) / len(DOMAINS)

    logits = {"current picker": data["picker"].astype(np.float64)}
    fitted = {}
    for strength in (1.0, 10.0):
        model = LogisticRegression(C=strength, max_iter=2000, random_state=0).fit(x, y, sample_weight=share)
        assert list(model.classes_) == list(range(len(DOMAINS)))
        name = f"model C={strength:g}"
        fitted[name] = (model.coef_, model.intercept_)
        logits[name] = np.log(np.clip(softmax(data["test_x"] @ model.coef_.T + model.intercept_), 1e-9, None))
    picker_log = np.log(softmax(logits["current picker"] * fit_scale(logits["current picker"][tune], truth[tune], weight[tune])))
    for name in list(fitted):
        logits[f"{name} + picker"] = logits[name] * fit_scale(logits[name][tune], truth[tune], weight[tune]) + picker_log

    results = {}
    for name, raw in logits.items():
        scale = fit_scale(raw[tune], truth[tune], weight[tune])
        probability = softmax(raw * scale)
        right = probability.argmax(axis=1) == truth
        row = {"scale": scale, "tune_loss": log_loss(raw[tune], truth[tune], scale, weight[tune])}
        for label, part in (("yc", ~is_india), ("india", is_india)):
            held_out = part & ~tune
            row[f"tune_{label}"], row[f"check_{label}"] = float(right[part & tune].mean()), float(right[held_out].mean())
        held_out = ~tune
        row["check_ece"] = calibration_error(probability[held_out], truth[held_out])
        row["check_india_ece"] = calibration_error(probability[held_out & is_india], truth[held_out & is_india], bins=4)
        general = held_out & is_india & (truth == INDEX["GENERAL_BUSINESS"])
        row["check_traditional"] = float(right[general].mean())
        row["asked"], row["right_when_not_asked"] = {}, {}
        for bar in (0.35, 0.4, 0.45, 0.5, 0.55, 0.6):
            sure = held_out & (probability.max(axis=1) >= bar)
            row["asked"][str(bar)] = round(float(1 - sure.sum() / held_out.sum()), 3)
            row["right_when_not_asked"][str(bar)] = round(float(right[sure].mean()), 3) if sure.any() else None
        results[name] = row
        print(f"{name:24} tune loss {row['tune_loss']:.3f} | tune yc {row['tune_yc']:.0%} india {row['tune_india']:.0%} | "
              f"CHECK yc {row['check_yc']:.0%} india {row['check_india']:.0%} traditional {row['check_traditional']:.0%} | "
              f"calibration error {row['check_ece']:.3f} (india {row['check_india_ece']:.3f}) | scale {scale:.2f}")
        print(f"{'':24} asked {row['asked']}\n{'':24} right {row['right_when_not_asked']}")

    # The choice uses the tune half only; the check half above is what gets reported.
    winner = min(results, key=lambda name: results[name]["tune_loss"])
    print(f"winner on the tune half: {winner}")
    picker_scale = fit_scale(logits["current picker"][tune], truth[tune], weight[tune])
    saved = {
        "method": winner, "domains": DOMAINS, "scale": results[winner]["scale"], "picker_scale": picker_scale,
        "report": {name: {key: value for key, value in row.items() if key != "tune_loss"} for name, row in results.items()},
        "counts": {"train_yc": len(data["train_y"]), "train_curated": len(data["curated_y"]), "test_yc": yc_count, "test_india": int(is_india.sum())},
    }
    base = winner.removesuffix(" + picker")
    if base in fitted:
        weights, bias = fitted[base]
        saved |= {"model_scale": fit_scale(logits[base][tune], truth[tune], weight[tune]),
                  "weights": np.round(weights, 4).tolist(), "bias": np.round(bias, 4).tolist()}
    MODEL_PATH.write_text(json.dumps(saved, separators=(",", ":")), encoding="utf-8")
    print(f"saved {MODEL_PATH.name}, {MODEL_PATH.stat().st_size // 1024} KB")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--embed", action="store_true", help="recompute the text vectors first (slow)")
    args = parser.parse_args()
    if args.embed or not VECTORS.exists():
        embed_all()
    raise SystemExit(compare())
