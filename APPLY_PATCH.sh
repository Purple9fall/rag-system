#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(pwd)"
[[ -d "$REPO/src/rag/ingestion" ]] || { echo "Run from rag-system repository root" >&2; exit 1; }
cp "$REPO/src/rag/ingestion/parsers.py" "$REPO/src/rag/ingestion/parsers.py.bak"
cp "$ROOT/src/rag/ingestion/parsers.py" "$REPO/src/rag/ingestion/parsers.py"
mkdir -p "$REPO/scripts" "$REPO/tests"
cp "$ROOT/scripts/check_ingest_env.py" "$REPO/scripts/check_ingest_env.py"
cp "$ROOT/tests/test_adaptive_parsers.py" "$REPO/tests/test_adaptive_parsers.py"
echo "Adaptive ingestion overlay applied; backup: parsers.py.bak"
