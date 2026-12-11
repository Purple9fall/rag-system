"""Deterministic acceptance rules for collected documents."""
from __future__ import annotations

import re
from urllib.parse import urlparse

from .publisher import REVIEWED_ARTICLE_TYPES
from .licensing import verified_reuse_license


def _normalize(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (value or "").lower())


def _trusted_documentation_source(record: dict, source: dict, policy: dict) -> bool:
    source_id = source.get("id", "")
    if source_id not in policy.get("trusted_documentation_sources", []):
        return False
    host = (urlparse(record.get("url", "")).hostname or "").lower()
    allowed = [domain.lower().lstrip(".") for domain in source.get("allowed_domains", [])]
    return any(host == domain or host.endswith("." + domain) for domain in allowed)


def validate_automatically(
    record: dict,
    source: dict,
    score: int,
    constraints: dict,
    has_full_text: bool,
) -> tuple[str, list[str]]:
    """Accept selected records automatically while preserving validation warnings.

    Ingestion applies its own content and reuse-rights eligibility checks.
    """
    policy = constraints["automatic_validation"]
    reasons: list[str] = []

    if record.get("is_retracted") and constraints["quality"].get("reject_retracted", True):
        return "rejected", ["document is marked retracted"]
    if record.get("full_text_provider") == "researchgate":
        evidence = record.get("full_text_version_evidence") or {}
        if (not isinstance(evidence, dict)
                or record.get("document_version") != "published"
                or record.get("full_text_version_label") != "VoR"
                or evidence.get("basis") != "file_scoped_vor_label"
                or not evidence.get("download_url")
                or evidence.get("resolved_pdf_url") != record.get("source_url")):
            return "rejected", ["ResearchGate full text requires file-scoped VoR evidence"]
    threshold = (
        policy.get("minimum_documentation_score", policy["minimum_acceptance_score"])
        if record.get("document_type") == "technical_documentation"
        else policy["minimum_acceptance_score"]
    )
    if record.get("document_type") == "book":
        threshold = constraints["books"]["minimum_acceptance_score"]
    if score < threshold:
        reasons.append("score below automatic acceptance threshold")
    if record.get("content_scope") == "abstract_only" or (not has_full_text and policy.get("require_full_text", True)):
        reasons.append("full text unavailable")
    if record.get("full_text_provider") == "scihub" and not record.get("reuse_rights_verified"):
        reasons.append("secondary full-text version and reuse rights are not verified")
    if record.get("full_text_provider") == "researchgate" and not record.get("reuse_rights_verified"):
        reasons.append("ResearchGate full-text reuse rights are not verified")

    document_type = record.get("document_type")
    if (document_type in {"journal_article", "conference_paper"}
            and record.get("content_scope") == "full_text"
            and not verified_reuse_license(record)):
        return "needs_review", ["full text has no verified CC BY 4.0 or CC0 reuse license"]

    if document_type == "technical_documentation":
        if not _trusted_documentation_source(record, source, policy):
            reasons.append("documentation source/domain is not allowlisted")
    elif document_type == "book":
        if not record.get("book_allowlisted") or source.get("kind") != "curated_books":
            reasons.append("book is not individually allowlisted")
        if record.get("content_scope") not in {"full_book", "full_chapter"}:
            reasons.append("book content is only a sample or metadata")
        if constraints["books"].get("require_rights_review", True) and record.get("rights_status") != "approved":
            reasons.append("book reuse rights require review")
    elif document_type == "preprint":
        reasons.append("preprint publication status is not independently verified")
    else:
        publishers = {_normalize(item) for item in policy.get("trusted_publishers", [])}
        publisher = _normalize(record.get("publisher", ""))
        if not record.get("journal_allowlisted") and (not publisher or publisher not in publishers):
            reasons.append("publisher is not in the trusted publisher allowlist")
        if not record.get("container_title"):
            reasons.append("journal or conference venue is missing")
        if policy.get("require_doi_for_scholarly", True) and not record.get("doi"):
            reasons.append("DOI is missing")
        if policy.get("require_publisher_article_type") and (
            record.get("publisher_article_type") not in REVIEWED_ARTICLE_TYPES
            or record.get("document_version") != "published"
        ):
            reasons.append("published research or review article type was not verified")

    return "accepted", reasons or ["all automatic acceptance rules passed"]
