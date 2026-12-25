"""Switch solver profiles or run the local Mac API in the foreground."""
from __future__ import annotations

import argparse
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

from dotenv import load_dotenv

from rag.solver_profiles import (
    PROJECT_ROOT, TARGETS, load_solver_profile, select_solver_target,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Chuyển solver giữa Mac local, PC và tắt.")
    parser.add_argument("command", choices=(*TARGETS, "status", "serve"))
    args = parser.parse_args()
    load_dotenv(PROJECT_ROOT / ".env")

    if args.command in TARGETS:
        select_solver_target(args.command)
    if args.command == "serve":
        # Serving is independent of the selected client profile.
        profile = load_solver_profile({**os.environ, "EDA_SOLVER_TARGET": "local"})
        address = urlsplit(profile.url or "")
        if (
            address.scheme != "http"
            or address.hostname not in {"127.0.0.1", "localhost"}
            or address.path not in {"", "/"}
            or address.username or address.password or address.query or address.fragment
        ):
            parser.error("API local cần URL http://127.0.0.1:PORT hoặc http://localhost:PORT")
        spec = importlib.util.find_spec("eda_automation")
        if spec is None or spec.origin is None:
            parser.error("Chưa cài lumerical-automation. Cài editable với nhóm [meep] vào venv hiện tại.")
        server = Path(spec.origin).resolve().parents[2] / "scripts" / "run_server.py"
        if not server.is_file():
            parser.error("Không tìm thấy scripts/run_server.py trong bản cài editable của lumerical-automation")
        env = {**os.environ, "EDA_MEEP_RUNTIME": "native", "EDA_API_TOKEN": profile.token or ""}
        print(f"Chạy API local tại {profile.url}. Nhấn Ctrl+C để dừng.", flush=True)
        try:
            # A PC-oriented backend .env must not supply its token to the local API.
            with tempfile.TemporaryDirectory(prefix="rag-local-solver-") as directory:
                dotenv_file = Path(directory) / ".env"
                dotenv_file.touch()
                env["EDA_ENV_FILE"] = str(dotenv_file)
                return subprocess.call(
                    [sys.executable, str(server), "--host", address.hostname, "--port", str(address.port or 80)],
                    cwd=server.parent.parent, env=env,
                )
        except KeyboardInterrupt:
            return 130

    profile = load_solver_profile()
    print(f"Solver target = {profile.target}")
    if profile.url:
        print(f"Server = {profile.url}")
        print(f"Authentication = {'enabled' if profile.token else 'disabled'}")
    if args.command in TARGETS:
        print("Đã lưu lựa chọn. Khởi động lại ứng dụng đang mở để dùng cấu hình mới.")
    override = os.environ.get("EDA_SOLVER_TARGET", "").strip()
    if override and args.command in TARGETS and profile.target != args.command:
        print("EDA_SOLVER_TARGET trong môi trường đang ghi đè lựa chọn đã lưu.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
