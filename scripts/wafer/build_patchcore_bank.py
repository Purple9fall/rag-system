
import argparse
from pathlib import Path

import torch
from PIL import Image

from rag.wafer.config import settings
from rag.wafer.preprocessing.images import image_tensor
from rag.wafer.models.patchcore_engine import PatchCoreEngine


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--normal-dir", required=True)
    parser.add_argument("--output", default=str(settings.patchcore_bank))
    parser.add_argument("--max-bank-size", type=int, default=12000)
    args = parser.parse_args()

    device = torch.device(
        "cuda" if torch.cuda.is_available() else "cpu"
    )

    print("=" * 50)
    print("PyTorch:", torch.__version__)
    print("CUDA available:", torch.cuda.is_available())
    print("Selected device:", device)

    if device.type == "cuda":
        print("GPU:", torch.cuda.get_device_name(0))
        print(
            "VRAM:",
            round(
                torch.cuda.get_device_properties(0).total_memory / 1024**3,
                2
            ),
            "GB"
        )

    print("=" * 50)

    normal_dir = Path(args.normal_dir)

    paths = sorted(
        p for p in normal_dir.rglob("*")
        if p.suffix.lower() in {
            ".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff"
        }
    )

    if not paths:
        raise SystemExit("Không tìm thấy ảnh pseudo-normal")

    print(f"Found {len(paths)} patches")

    engine = PatchCoreEngine(
        bank_path=args.output,
        device=device,
        max_bank_size=args.max_bank_size
    )

    print("Engine device:", engine.device)
    print(
        "Encoder device:",
        next(engine.encoder.parameters()).device
    )

    def tensor_generator():
        for i, path in enumerate(paths, start=1):
            with Image.open(path) as image:
                tensor = image_tensor(
                    image.convert("RGB"),
                    settings.image_size
                )

            if i % 100 == 0 or i == len(paths):
                print(f"Loading patches: {i}/{len(paths)}")

            yield tensor

    engine.build(tensor_generator())

    print("\nPatchCore memory bank built successfully!")
    print("Images:", len(paths))
    print("Memory bank:", args.output)
    print("Bank shape:", tuple(engine.memory_bank.shape))
    print("Bank device:", engine.memory_bank.device)

    if device.type == "cuda":
        print(
            "Peak GPU memory:",
            round(torch.cuda.max_memory_allocated() / 1024**2, 2),
            "MB"
        )


if __name__ == "__main__":
    main()
