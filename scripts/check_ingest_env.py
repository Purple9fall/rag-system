"""Print a non-invasive diagnostic report for the adaptive ingestion environment."""
from __future__ import annotations
import importlib.util
import os
import platform
import shutil
import sys

def main() -> None:
    print(f"Python: {sys.version.split()[0]} ({platform.platform()})")
    try:
        import psutil
        vm = psutil.virtual_memory()
        print(f"RAM: {vm.total / 1024**3:.1f} GiB total; {vm.available / 1024**3:.1f} GiB available")
    except ImportError:
        print("RAM: install psutil for memory diagnostics (pip install psutil)")
    for package in ("docling", "pypdf", "onnxruntime", "onnxruntime-gpu", "rapidocr_onnxruntime", "psutil"):
        print(f"{package}: {'installed' if importlib.util.find_spec(package.replace('-', '_')) else 'not detected'}")
    try:
        import onnxruntime as ort
        print(f"ONNX Runtime providers: {ort.get_available_providers()}")
    except Exception as exc:
        print(f"ONNX Runtime: unavailable ({exc})")
    print(f"DOCLING_FORCE_CPU={os.getenv('DOCLING_FORCE_CPU', 'false')}")
    print(f"PATH: {shutil.which('python')}")

if __name__ == "__main__":
    main()
