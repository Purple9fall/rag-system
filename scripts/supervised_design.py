"""Entrypoint for the DeepSeek supervisor and tool-wrapped SiN350 specialists."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from rag.orchestration.supervisor_cli import main
if __name__=='__main__':raise SystemExit(main())
