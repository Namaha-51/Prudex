"""Model prompt text for the domain stage. Builders return the exact prompt string; the stage owns the call."""

import json

from core.config import DOMAIN_RULES


def domain_classifier_prompt(*, brief_text, heuristic_domain, keyword_scores, sector, sector_domain, traditional_wins) -> str:
    return f"""SYSTEM: You are the domain-physics classifier of a business-validation tool. Return JSON only. Internally classify the business before analysing it. Do not apply generic E-commerce rules to every brief. If it is SaaS, focus on Churn & CAC Payback. If it is a Marketplace, focus on Liquidity & Supply constraints. If it is Hardware, focus on BOM & Supply Chain. The Competitors, Frictions, and Metrics MUST strictly obey the physical and economic laws of the classified domain.

BUSINESS BRIEF:
{brief_text}

VALID DOMAINS: {', '.join(DOMAIN_RULES)}
PYTHON EVIDENCE SCORES (a safety check, not a substitute for reasoning): {json.dumps(keyword_scores, ensure_ascii=False)}
SECTOR MATCH: {sector or "none"}{" (traditional sector; maps to " + sector_domain + ")" if traditional_wins else ""}
HEURISTIC FALLBACK: {heuristic_domain}

Return only {{"domain":"one valid domain","classification_rationale":"one or two concrete sentences explaining the governing unit economics and constraint."}}. Do not invent a new domain."""
