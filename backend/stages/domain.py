import json
import re

from core import llm_stage
from core.brief import serialise_business_brief
from core.config import DOMAIN_KEYWORDS, DOMAIN_RULES
from core.schemas import ClarificationNeeded, DomainPhysics, StructuredBusinessInput
from core.validators import clean_text
from engines import domain_intent
from engines.competitor_pool import SECTOR_META
from engines.market_scoring import TRADITIONAL_SECTORS, brief_quality, detect_sector


def classify_domain_physics(
    brief: StructuredBusinessInput,
    *,
    domain_choice: str | None = None,
    intent: dict | None = None,
    intent_fields: dict | None = None,
) -> DomainPhysics:
    """STAGE 0: pick the domain.

    Order of authority: the user's own answer (domain_choice) > the embedding
    match from domain_intent (confidence = gap between the top two domains) >
    the older keyword + llama path, kept only as a fallback when embeddings are
    unavailable. Keywords never veto the embedding pick, and a traditional
    sector (dairy, food...) stays the buyer's industry instead of replacing it.
    """
    brief_text = serialise_business_brief(brief)
    sector, _sector_scores = detect_sector(brief)
    if domain_choice or intent:
        if domain_choice:
            detected = domain_choice
            rationale = f"The founder chose '{domain_intent.DOMAIN_LABELS[detected]}' when asked which description fits the idea best."
        else:
            detected = intent["domain"]
            rationale = (
                f"Matched by meaning to '{domain_intent.DOMAIN_LABELS[detected]}' (similarity {intent['top']:.2f}, "
                f"{intent['gap']:.2f} ahead of '{domain_intent.DOMAIN_LABELS[intent['runner_up']]}')."
            )
            if intent["level"] == "medium":
                # The model only votes. If it disagrees with a middling pick, ask instead of guessing.
                vote_prompt = f"""SYSTEM: Return JSON only. Which ONE of these domains best describes what this business builds and sells? Judge the product, not the customer's industry.

BUSINESS BRIEF:
{brief_text}

DOMAINS: {json.dumps(domain_intent.DOMAIN_LABELS, ensure_ascii=False)}

Return only {{"domain":"one key from DOMAINS"}}."""
                vote = clean_text((llm_stage.stage_model_json("stage-0-vote", vote_prompt, num_predict=40, temperature=0.0) or {}).get("domain"), 40).upper()
                if vote in DOMAIN_RULES and vote != detected:
                    raise ClarificationNeeded(domain_intent.clarifying_question(intent_fields or brief.model_dump(), intent, [detected, vote]))
                if vote == detected:
                    rationale += " The local model agreed."
        rules = dict(DOMAIN_RULES[detected])
        if sector and SECTOR_META[sector]["domain"] == detected and sector in TRADITIONAL_SECTORS:
            # A traditional business run by the founder: use the sector's own economics.
            meta = SECTOR_META[sector]
            for key in ("customer_mode", "business_model", "unit_economic_law", "primary_constraint", "competitor_lenses"):
                if meta.get(key):
                    rules[key] = meta[key]
        elif sector and sector in TRADITIONAL_SECTORS:
            rationale += f" Buyer industry: {SECTOR_META[sector]['label'].lower()}."
        return DomainPhysics(
            domain=detected,
            customer_mode=rules["customer_mode"],
            business_model=rules["business_model"],
            unit_economic_law=rules["unit_economic_law"],
            primary_constraint=rules["primary_constraint"],
            friction_lenses=rules["friction_lenses"],
            metric_lenses=rules["metric_lenses"],
            competitor_lenses=rules["competitor_lenses"],
            forbidden_mechanics=rules["forbidden_mechanics"],
            classification_rationale=rationale,
            sector=sector,
            sector_label=SECTOR_META[sector]["label"] if sector else "",
        )
    # --- Fallback: keyword evidence + model (used only if embeddings are unavailable). ---
    # Not normalise_title_text: that truncates to 160 chars and would hide later fields.
    normalized = " ".join(re.findall(r"[a-z0-9]+", " ".join(brief.model_dump().values()).lower()))
    keyword_scores = {
        # Whole words (plural allowed): "tally" must not match "totally", nor "feed" "feedback".
        domain: sum(1 for keyword in keywords if re.search(rf"\b{re.escape(' '.join(re.findall(r'[a-z0-9]+', keyword)))}s?\b", normalized))
        for domain, keywords in DOMAIN_KEYWORDS
    }
    # Traditional sectors (dairy, food service, retail, manufacturing, building
    # materials, local services) from competitor_pool.py, so non-startup briefs
    # are not forced into tech buckets. Each maps to a pipeline domain.
    sector, sector_scores = detect_sector(brief)
    sector_domain = SECTOR_META[sector]["domain"] if sector else ""
    best_tech_score = max(keyword_scores.values())
    traditional_wins = sector in TRADITIONAL_SECTORS and sector_scores[sector] >= best_tech_score
    if traditional_wins:
        keyword_scores[sector_domain] = max(keyword_scores.get(sector_domain, 0), sector_scores[sector])
    heuristic_domain, confidence = max(keyword_scores.items(), key=lambda item: item[1])
    if traditional_wins:
        heuristic_domain, confidence = sector_domain, keyword_scores[sector_domain]
    if confidence == 0:
        consumer_signals = {"consumer", "shopper", "student", "household", "family", "individual", "gen", "parent"}
        heuristic_domain = "CONSUMER_SOCIAL" if consumer_signals & set(normalized.split()) else "GENERAL_BUSINESS"
    prompt = f"""SYSTEM: You are Prudex's Domain Physics classifier. Return JSON only. Internally classify the business before analysing it. Do not apply generic E-commerce rules to every brief. If it is SaaS, focus on Churn & CAC Payback. If it is a Marketplace, focus on Liquidity & Supply constraints. If it is Hardware, focus on BOM & Supply Chain. The Competitors, Frictions, and Metrics MUST strictly obey the physical and economic laws of the classified domain.

BUSINESS BRIEF:
{brief_text}

VALID DOMAINS: {', '.join(DOMAIN_RULES)}
PYTHON EVIDENCE SCORES (a safety check, not a substitute for reasoning): {json.dumps(keyword_scores, ensure_ascii=False)}
SECTOR MATCH: {sector or "none"}{" (traditional sector; maps to " + sector_domain + ")" if traditional_wins else ""}
HEURISTIC FALLBACK: {heuristic_domain}

Return only {{"domain":"one valid domain","classification_rationale":"one or two concrete sentences explaining the governing unit economics and constraint."}}. Do not invent a new domain."""
    response = llm_stage.stage_model_json("stage-0-domain", prompt, num_predict=400, temperature=0.08) or {}
    llm_domain = clean_text(response.get("domain"), 40).upper()
    # An LLM may break a lexical tie or classify an otherwise unseen brief, but
    # cannot override strong contrary evidence or escape the closed domain set.
    if llm_domain in DOMAIN_RULES and (
        confidence == 0 or keyword_scores.get(llm_domain, 0) >= max(1, confidence - 1)
    ):
        detected = llm_domain
    else:
        detected = heuristic_domain
    rules = dict(DOMAIN_RULES[detected])
    if traditional_wins and detected == sector_domain:
        # The sector's own economics replace the generic domain wording.
        meta = SECTOR_META[sector]
        for key in ("customer_mode", "business_model", "unit_economic_law", "primary_constraint", "competitor_lenses"):
            if meta.get(key):
                rules[key] = meta[key]
    rationale = clean_text(response.get("classification_rationale"), 600) or (
        f"The evidence-gated classifier selected {rules['business_model']} because its economics are governed by {rules['unit_economic_law'].lower()}"
    )
    return DomainPhysics(
        domain=detected,
        customer_mode=rules["customer_mode"],
        business_model=rules["business_model"],
        unit_economic_law=rules["unit_economic_law"],
        primary_constraint=rules["primary_constraint"],
        friction_lenses=rules["friction_lenses"],
        metric_lenses=rules["metric_lenses"],
        competitor_lenses=rules["competitor_lenses"],
        forbidden_mechanics=rules["forbidden_mechanics"],
        classification_rationale=rationale,
        sector=sector,
        sector_label=SECTOR_META[sector]["label"] if sector else "",
    )


def domain_gate(raw_brief: StructuredBusinessInput, choice: str | None) -> tuple[dict | None, dict | None]:
    """Confidence check before any model call, on the raw text (sanitize_input rewrites "app").

    Returns (intent, question). A question means: do not build a board, ask the user.
    """
    if choice:
        return None, None
    fields = raw_brief.model_dump()
    try:
        intent = domain_intent.score(fields)
    except Exception as error:  # embedding model unavailable: keyword + llama fallback
        print(f"domain_intent unavailable, using keyword picker: {error}")
        return None, None
    if intent["level"] == "low" or brief_quality(raw_brief)["specificity"] < 45:
        if not intent["reason"]:
            intent = {**intent, "reason": "too_thin"}
        return intent, domain_intent.clarifying_question(fields, intent)
    return intent, None
