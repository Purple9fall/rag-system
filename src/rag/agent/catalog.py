from __future__ import annotations

import uuid

import psycopg
from psycopg.rows import dict_row


class DocumentCatalog:
    """Truy van danh muc tai lieu va ngu canh chunk cho agent (chi doc)."""

    def __init__(self, dsn: str):
        self.dsn = dsn

    def _connect(self):
        return psycopg.connect(self.dsn, row_factory=dict_row)

    def list_documents(
        self, tag: str | None = None, file_type: str | None = None, limit: int = 50
    ) -> list[dict]:
        clauses: list[str] = []
        params: list = []
        if tag:
            clauses.append("%s::text = ANY(d.tags)")
            params.append(tag)
        if file_type:
            clauses.append("d.file_type = %s")
            params.append(file_type.lower().lstrip("."))
        where = " AND ".join(clauses) if clauses else "TRUE"
        params.append(limit)
        sql = f"""
            SELECT d.file_name, d.file_type, d.language, d.tags, d.created_at,
                   COUNT(c.id) AS chunks
            FROM documents d
            LEFT JOIN chunks c ON c.doc_id = d.id
            WHERE {where}
            GROUP BY d.id
            ORDER BY d.created_at DESC
            LIMIT %s
        """
        with self._connect() as conn:
            return conn.execute(sql, params).fetchall()

    def get_neighbors(self, chunk_id: str, window: int = 1) -> list[dict]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT doc_id, chunk_index FROM chunks WHERE id = %s",
                (uuid.UUID(chunk_id),),
            ).fetchone()
            if row is None:
                return []
            return conn.execute(
                """
                SELECT c.chunk_index, c.text, d.file_name
                FROM chunks c
                JOIN documents d ON d.id = c.doc_id
                WHERE c.doc_id = %s AND c.chunk_index BETWEEN %s AND %s
                ORDER BY c.chunk_index
                """,
                (row["doc_id"], row["chunk_index"] - window, row["chunk_index"] + window),
            ).fetchall()
