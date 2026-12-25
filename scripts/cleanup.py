"""Don vector mo coi trong Qdrant (point khong con chunk tuong ung trong PostgreSQL).

    python scripts/cleanup_orphans.py            # chi liet ke (dry-run)
    python scripts/cleanup_orphans.py --yes      # xoa that

Khong chay trong luc dang ingest.
"""
import argparse
import logging
import time
import uuid
from collections import Counter

from qdrant_client import models
from qdrant_client.http.exceptions import ResponseHandlingException

from rag.config import load_settings
from rag.factory import build_stores

log = logging.getLogger("cleanup_orphans")


def retry(fn, tries: int = 3):
    for attempt in range(1, tries + 1):
        try:
            return fn()
        except ResponseHandlingException as exc:
            if attempt == tries:
                raise
            log.warning("Loi mang (lan %d/%d): %s. Thu lai...", attempt, tries, exc)
            time.sleep(2 * attempt)


def existing_chunk_ids(pg, ids: list[str]) -> set[str]:
    with pg._connect() as conn:
        rows = conn.execute(
            "SELECT id FROM chunks WHERE id = ANY(%s::uuid[])",
            ([uuid.UUID(i) for i in ids],),
        ).fetchall()
    return {str(r["id"]) for r in rows}


def main() -> None:
    ap = argparse.ArgumentParser(description="Don vector mo coi trong Qdrant")
    ap.add_argument("--yes", action="store_true", help="Xoa that (mac dinh chi liet ke)")
    ap.add_argument("--page", type=int, default=1000, help="So point doc moi lan tu Qdrant")
    ap.add_argument("--batch", type=int, default=500, help="So point xoa moi lan")
    ap.add_argument(
        "--allow-empty",
        action="store_true",
        help="Cho phep xoa ca khi PostgreSQL khong co chunk nao (mac dinh tu choi)",
    )
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    s = load_settings()
    pg, qd = build_stores(s)
    print(f"PostgreSQL: {s.database_url.split('@')[-1]}")
    print(f"Qdrant    : {s.qdrant_url} | collection = {qd.collection}")

    with pg._connect() as conn:
        pg_chunks = conn.execute("SELECT count(*) AS n FROM chunks").fetchone()["n"]
    print(f"Chunk trong PostgreSQL: {pg_chunks}")

    scanned = 0
    skipped_non_uuid = 0
    orphans: list[str] = []
    orphan_docs: Counter = Counter()
    offset = None
    while True:
        points, offset = retry(
            lambda: qd.client.scroll(
                collection_name=qd.collection,
                limit=args.page,
                offset=offset,
                with_payload=["doc_id"],
                with_vectors=False,
            )
        )
        by_id: dict[str, str] = {}
        for p in points:
            try:
                uuid.UUID(str(p.id))
            except ValueError:
                skipped_non_uuid += 1  # khong phai point do pipeline nay tao, khong dong vao
                continue
            by_id[str(p.id)] = str((p.payload or {}).get("doc_id", ""))
        scanned += len(points)
        if by_id:
            found = existing_chunk_ids(pg, list(by_id))
            for pid, doc_id in by_id.items():
                if pid not in found:
                    orphans.append(pid)
                    orphan_docs[doc_id] += 1
        print(f"Da quet {scanned} point, mo coi tam tinh: {len(orphans)}", end="\r", flush=True)
        if offset is None:
            break
    print()

    print(f"Tong point trong Qdrant: {scanned}")
    if skipped_non_uuid:
        print(f"Bo qua {skipped_non_uuid} point co id khong phai UUID")
    print(f"Point mo coi: {len(orphans)}")
    for doc_id, n in orphan_docs.most_common(10):
        print(f"  doc_id={doc_id or '(trong)'}: {n} point")

    if not orphans:
        print("Khong co gi de don.")
        return
    if pg_chunks == 0 and not args.allow_empty:
        raise SystemExit(
            "PostgreSQL khong co chunk nao nen se xoa het vector. "
            "Kiem tra lai DATABASE_URL, hoac them --allow-empty neu that su muon xoa het."
        )
    if not args.yes:
        print("\nDry-run: chua xoa gi. Chay lai voi --yes de xoa.")
        return

    for start in range(0, len(orphans), args.batch):
        batch = orphans[start : start + args.batch]
        retry(
            lambda b=batch: qd.client.delete(
                collection_name=qd.collection,
                points_selector=models.PointIdsList(points=b),
                wait=True,
            )
        )
        print(f"Da xoa {min(start + args.batch, len(orphans))}/{len(orphans)}")

    remaining = retry(lambda: qd.client.count(qd.collection, exact=True)).count
    print(f"Xong. Con lai {remaining} point trong Qdrant.")


if __name__ == "__main__":
    main()