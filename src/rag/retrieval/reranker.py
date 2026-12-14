from __future__ import annotations

import httpx

from ..models import Candidate


class CrossEncoderReranker:
    """Tang 3: cross-encoder cham diem lai (query, chunk)."""

    def __init__(self, model_name: str, device: str | None = None):
        from sentence_transformers import CrossEncoder

        self.model = CrossEncoder(model_name, device=device, max_length=512)

    def rerank(
        self, query: str, candidates: list[Candidate], top_k: int
    ) -> list[Candidate]:
        if not candidates:
            return []
        scores = self.model.predict([(query, c.text) for c in candidates])
        for cand, score in zip(candidates, scores):
            cand.rerank_score = float(score)
        ranked = sorted(candidates, key=lambda c: c.rerank_score or 0.0, reverse=True)
        return ranked[:top_k]


class ApiReranker:
    """Cross-encoder reranking through an HTTP API."""

    def __init__(self, url: str, api_key: str, timeout: float = 60.0):
        if not url or not api_key:
            raise ValueError("API reranking requires RERANK_API_URL and RERANK_API_KEY")
        self.url = url
        self.client = httpx.Client(
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            timeout=timeout,
        )
        self.max_batch_size = 32

    def rerank(
        self, query: str, candidates: list[Candidate], top_k: int
    ) -> list[Candidate]:
        if not candidates:
            return []
        ranked: list[Candidate] = []
        for start in range(0, len(candidates), self.max_batch_size):
            batch = candidates[start : start + self.max_batch_size]
            response = self.client.post(
                self.url,
                json={
                    "query": query,
                    "texts": [candidate.text for candidate in batch],
                    "return_text": True,
                    "truncate": True,
                },
            )
            response.raise_for_status()
            payload = response.json()
            results = payload.get("results") if isinstance(payload, dict) else payload
            if not isinstance(results, list):
                raise ValueError("Rerank API returned an unexpected response")

            for item in results:
                index = int(item["index"])
                if index < 0 or index >= len(batch):
                    raise ValueError(f"Rerank API returned invalid candidate index: {index}")
                candidate = batch[index]
                candidate.rerank_score = float(item["score"])
                ranked.append(candidate)

        ranked.sort(key=lambda candidate: candidate.rerank_score or 0.0, reverse=True)
        return ranked[:top_k]
