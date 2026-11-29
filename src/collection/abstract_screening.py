"""Deterministic abstract relevance and lawful full-text acquisition guidance."""
from __future__ import annotations

import re


def _contains(text: str, term: str) -> bool:
    return re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", text or "", re.I) is not None


def assess_abstract(record: dict, topic: dict, rules: dict, source: dict) -> dict:
    """Return explainable abstract relevance and an acquisition recommendation.

    Relevance describes topical fit only. Venue trust and access rights are
    separate gates and an unavailable page is never assumed to be paywalled.
    """
    abstract = record.get("abstract", "") or ""
    if not abstract.strip():
        return {
            "abstract_relevance_score": None,
            "abstract_relevance_band": "not_assessed",
            "abstract_relevance_reasons": ["abstract unavailable"],
            "acquisition_recommendation": "not_assessable",
            "acquisition_recommendation_reason": "abstract unavailable",
            "access_status": record.get("access_status", "unknown"),
        }

    core_terms = topic.get("book_core_terms", topic["core_terms"]) if record.get("document_type") == "book" else topic["core_terms"]
    context_terms = topic.get("context_terms", [])
    exclude_terms = topic.get("exclude_terms", [])
    core_hits = [term for term in core_terms if _contains(abstract, term)]
    context_hits = [term for term in context_terms if _contains(abstract, term)]
    exclude_hits = [term for term in exclude_terms if _contains(abstract, term)]
    # Core terms are often synonyms (for example, MMI coupler / MMI splitter),
    # so any exact core phrase is a strong signal rather than requiring all.
    core_signal = 1.0 if core_hits else 0.0
    context_coverage = len(context_hits) / max(1, len(context_terms))
    score = round(70 * core_signal + 30 * context_coverage)
    if exclude_hits:
        score = max(0, score - int(rules.get("excluded_term_penalty", 35)))
    score = min(100, score)

    threshold = int(rules["seek_full_text_threshold"])
    band = "high" if score >= threshold else "low"
    reasons = []
    reasons.append("core terms: " + (", ".join(core_hits) if core_hits else "none"))
    reasons.append("context terms: " + (", ".join(context_hits) if context_hits else "none"))
    if exclude_hits:
        reasons.append("excluded terms: " + ", ".join(exclude_hits))

    if record.get("content_scope") == "full_text":
        recommendation, recommendation_reason = "already_retrieved", "publisher full text is available"
    elif score < threshold:
        recommendation, recommendation_reason = "skip", f"abstract relevance score {score} is below threshold {threshold}"
    elif source.get("id") != "crossref" or record.get("document_type") != "journal_article":
        recommendation, recommendation_reason = "skip", "automatic full-text pursuit is limited to scholarly journal records"
    elif not record.get("journal_allowlisted"):
        recommendation, recommendation_reason = "skip", "journal is not in the configured allowlist"
    elif not record.get("doi"):
        recommendation, recommendation_reason = "skip", "DOI is unavailable for a traceable legal-access search"
    else:
        recommendation = "seek_legal_access"
        recommendation_reason = "relevant abstract and allowlisted journal; seek a lawful full-text copy"

    return {
        "abstract_relevance_score": score,
        "abstract_relevance_band": band,
        "abstract_relevance_reasons": reasons,
        "acquisition_recommendation": recommendation,
        "acquisition_recommendation_reason": recommendation_reason,
        "access_status": (
            "full_text_retrieved" if record.get("content_scope") == "full_text"
            else record.get("access_status", "unknown")
        ),
    }
