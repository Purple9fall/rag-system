"""Kiem tra GPU/CUDA cho PyTorch: python scripts/check_gpu.py"""
import subprocess
import sys


def nvidia_smi() -> None:
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            timeout=20,
        )
    except FileNotFoundError:
        print("nvidia-smi: khong tim thay (may khong co GPU NVIDIA hoac chua cai driver NVIDIA).")
        return
    print("nvidia-smi:", out.stdout.strip() or out.stderr.strip())


def main() -> None:
    print("Python:", sys.version.split()[0])
    nvidia_smi()

    try:
        import torch
    except ImportError:
        print("Chua cai torch.")
        return

    print("torch:", torch.__version__, "| ban build CUDA:", torch.version.cuda)
    available = torch.cuda.is_available()
    print("torch.cuda.is_available():", available)

    if available:
        for i in range(torch.cuda.device_count()):
            props = torch.cuda.get_device_properties(i)
            print(f"GPU {i}: {props.name} | VRAM {props.total_memory / 1024**3:.1f} GB")
        print("\nSan sang. Dat DEVICE=cuda trong file .env.")
    elif torch.version.cuda is None:
        print("\nTorch dang cai la ban chi chay CPU. Can cai ban co CUDA (xem huong dan).")
    else:
        print("\nTorch co CUDA nhung khong thay GPU. Kiem tra driver NVIDIA (nvidia-smi).")


if __name__ == "__main__":
    main()
