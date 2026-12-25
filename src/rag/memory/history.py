from __future__ import annotations

import uuid
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class HistoryStore:
    """Luu lich su hoi dap (phien + tung luot) trong PostgreSQL."""

    def __init__(self, dsn: str):
        self.dsn = dsn

    def _connect(self):
        return psycopg.connect(self.dsn, row_factory=dict_row)

    def create_session(self, mode: str = "agent") -> str:
        session_id = uuid.uuid4()
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO chat_sessions (id, mode) VALUES (%s, %s)", (session_id, mode)
            )
        return str(session_id)

    def add_turn(
        self,
        session_id: str,
        question: str,
        answer: str,
        sources: list[dict[str, Any]],
        steps: list[dict[str, Any]],
    ) -> int:
        sid = uuid.UUID(session_id)
        title = " ".join(question.split())[:80]
        with self._connect() as conn:
            with conn.transaction():
                row = conn.execute(
                    """
                    INSERT INTO chat_turns
                        (session_id, turn_index, question, answer, sources, steps)
                    VALUES (
                        %s,
                        (SELECT COALESCE(MAX(turn_index), 0) + 1
                         FROM chat_turns WHERE session_id = %s),
                        %s, %s, %s, %s
                    )
                    RETURNING turn_index
                    """,
                    (sid, sid, question, answer, Jsonb(sources), Jsonb(steps)),
                ).fetchone()
                conn.execute(
                    """
                    UPDATE chat_sessions
                    SET title = CASE WHEN title = '' THEN %s ELSE title END,
                        updated_at = now()
                    WHERE id = %s
                    """,
                    (title, sid),
                )
        return int(row["turn_index"])

    def resolve_session(self, ref: str) -> str | None:
        """'last' hoac mot doan dau cua id (>= 4 ky tu). Mo ho hoac khong thay thi tra None."""
        ref = ref.strip().lower()
        with self._connect() as conn:
            if ref == "last":
                row = conn.execute(
                    "SELECT id FROM chat_sessions ORDER BY updated_at DESC LIMIT 1"
                ).fetchone()
                return str(row["id"]) if row else None
            if len(ref) < 4:
                return None
            rows = conn.execute(
                "SELECT id FROM chat_sessions WHERE id::text LIKE %s LIMIT 2",
                (_escape_like(ref) + "%",),
            ).fetchall()
        return str(rows[0]["id"]) if len(rows) == 1 else None

    def list_sessions(self, limit: int = 20) -> list[dict]:
        with self._connect() as conn:
            return conn.execute(
                """
                SELECT s.id, s.title, s.mode, s.created_at, s.updated_at,
                       COUNT(t.id) AS turns
                FROM chat_sessions s
                LEFT JOIN chat_turns t ON t.session_id = s.id
                GROUP BY s.id
                ORDER BY s.updated_at DESC
                LIMIT %s
                """,
                (limit,),
            ).fetchall()

    def get_turns(self, session_id: str) -> list[dict]:
        with self._connect() as conn:
            return conn.execute(
                """
                SELECT turn_index, question, answer, sources, steps, created_at
                FROM chat_turns
                WHERE session_id = %s
                ORDER BY turn_index
                """,
                (uuid.UUID(session_id),),
            ).fetchall()

    def search(self, text: str, limit: int = 10) -> list[dict]:
        pattern = f"%{_escape_like(text.strip())}%"
        with self._connect() as conn:
            return conn.execute(
                """
                SELECT t.session_id, t.turn_index, t.question, t.answer, t.created_at,
                       s.title
                FROM chat_turns t
                JOIN chat_sessions s ON s.id = t.session_id
                WHERE t.question ILIKE %s OR t.answer ILIKE %s
                ORDER BY t.created_at DESC
                LIMIT %s
                """,
                (pattern, pattern, limit),
            ).fetchall()

    def delete_session(self, session_id: str) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "DELETE FROM chat_sessions WHERE id = %s RETURNING id",
                (uuid.UUID(session_id),),
            ).fetchone()
        return row is not None
