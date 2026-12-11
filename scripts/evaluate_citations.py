"""Summarize manually reviewed citation annotations from JSONL."""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def evaluate(path: Path) -> dict:
    claims_total = claims_cited = claims_supported = 0
    citations_total = citations_supported = citations_scope_ok = 0
    rows = 0
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON on line {line_number}: {exc}") from exc
        rows += 1
        for claim in row.get("claims", []):
            if not claim.get("requires_citation", True):
                continue
            claims_total += 1
            citations = claim.get("citations", [])
            claims_cited += bool(citations)
            claim_supported = False
            for citation in citations:
                citations_total += 1
                supported = bool(citation.get("supports_claim", False))
                citations_supported += supported
                citations_scope_ok += bool(citation.get("scope_appropriate", False))
                claim_supported = claim_supported or supported
            claims_supported += claim_supported

    return {
        "reviewed_questions": rows,
        "factual_claims": claims_total,
        "citation_links": citations_total,
        "citation_precision": citations_supported / citations_total if citations_total else None,
        "claim_citation_coverage": claims_cited / claims_total if claims_total else None,
        "claim_evidence_coverage": claims_supported / claims_total if claims_total else None,
        "citation_scope_accuracy": citations_scope_ok / citations_total if citations_total else None,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("annotations", type=Path, help="Human-reviewed citation annotations in JSONL")
    args = parser.parse_args()
    print(json.dumps(evaluate(args.annotations), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
