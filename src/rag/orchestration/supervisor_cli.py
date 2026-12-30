"""Compatibility import; CLI implementation lives only in rag.orchestration.cli."""
from .cli import main, probe_supervisor

if __name__ == '__main__':
    raise SystemExit(main())
