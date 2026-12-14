from __future__ import annotations

import math

import httpx

from ..models import QueryVectors


class DocVectors:
    __slots__ = ("dense", "sparse_indices", "sparse_values")

    def __init__(self, dense, sparse_indices, sparse_values):
        self.dense = dense
        self.sparse_indices = sparse_indices
        self.sparse_values = sparse_values


class Encoder:
    """Dense embeddings (local or API) plus local sparse BM25."""

    def __init__(
        self,
        dense_model: str,
        sparse_model: str,
        batch_size: int = 16,
        device: str | None = None,
        *,
        dense_provider: str = "local",
        embedding_api_base: str | None = None,
        embedding_api_key: str | None = None,
        embedding_model: str | None = None,
        dense_dim: int | None = None,
        api_timeout: float = 60.0,
    ):
        from fastembed import SparseTextEmbedding

        self.dense_provider = dense_provider.strip().lower()
        self.batch_size = max(1, batch_size)
        self.dense_model = None
        self.api_client: httpx.Client | None = None

        if self.dense_provider == "local":
            from sentence_transformers import SentenceTransformer

            self.dense_model = SentenceTransformer(dense_model, device=device)
            self._dim = int(self.dense_model.get_sentence_embedding_dimension())
            if dense_dim is not None and self._dim != dense_dim:
                raise ValueError(
                    f"Dense model dimension {self._dim} does not match DENSE_DIM={dense_dim}"
                )
        elif self.dense_provider == "api":
            if not embedding_api_base or not embedding_api_key:
                raise ValueError(
                    "API embedding requires EMBEDDING_API_BASE and EMBEDDING_API_KEY"
                )
            self._dim = dense_dim or 1024
            self.embedding_model = embedding_model or dense_model
            self.api_client = httpx.Client(
                base_url=embedding_api_base.rstrip("/") + "/",
                headers={
                    "Authorization": f"Bearer {embedding_api_key}",
                    "Content-Type": "application/json",
                },
                timeout=api_timeout,
            )
        else:
            raise ValueError(f"Unsupported EMBEDDING_PROVIDER: {dense_provider}")

        # The remote API provides dense embeddings; sparse BM25 stays local.
        self.sparse_model = SparseTextEmbedding(model_name=sparse_model)

    @property
    def dim(self) -> int:
        return self._dim

    @staticmethod
    def _normalize(vector: list[float]) -> list[float]:
        norm = math.sqrt(sum(value * value for value in vector))
        if norm == 0:
            raise ValueError("Embedding API returned a zero vector")
        return [value / norm for value in vector]

    def _encode_dense(self, texts: list[str]) -> list[list[float]]:
        if self.dense_provider == "local":
            vectors = self.dense_model.encode(
                texts,
                batch_size=self.batch_size,
                normalize_embeddings=True,
                show_progress_bar=False,
            ).tolist()
        else:
            vectors = []
            for start in range(0, len(texts), self.batch_size):
                batch = texts[start : start + self.batch_size]
                response = self.api_client.post(
                    "embeddings",
                    json={"model": self.embedding_model, "input": batch},
                )
                response.raise_for_status()
                payload = response.json()
                items = payload.get("data")
                if not isinstance(items, list) or len(items) != len(batch):
                    raise ValueError("Embedding API returned an unexpected data list")
                items = sorted(items, key=lambda item: item["index"])
                for item in items:
                    vector = [float(value) for value in item["embedding"]]
                    if len(vector) != self._dim:
                        raise ValueError(
                            f"Embedding API returned {len(vector)} dimensions; expected {self._dim}"
                        )
                    vectors.append(self._normalize(vector))

        if any(len(vector) != self._dim for vector in vectors):
            raise ValueError(f"Dense embeddings must have {self._dim} dimensions")
        return vectors

    def encode_documents(self, texts: list[str]) -> list[DocVectors]:
        dense = self._encode_dense(texts)
        sparse = list(self.sparse_model.embed(texts))
        return [
            DocVectors(d, s.indices.tolist(), s.values.tolist())
            for d, s in zip(dense, sparse)
        ]

    def encode_query(self, query: str) -> QueryVectors:
        dense = self._encode_dense([query])[0]
        sparse = list(self.sparse_model.query_embed(query))[0]
        return QueryVectors(
            dense=dense,
            sparse_indices=sparse.indices.tolist(),
            sparse_values=sparse.values.tolist(),
        )
