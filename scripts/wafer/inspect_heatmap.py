
import argparse
import numpy as np
import matplotlib.pyplot as plt

from dotenv import load_dotenv
from PIL import Image

load_dotenv(override=True)

from rag.wafer.config import settings
from rag.wafer.preprocessing.images import image_tensor
from rag.wafer.services.prediction_service import (
    WaferSurfacePredictionService
)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", required=True)
    parser.add_argument("--output", default="heatmap_debug.png")
    args = parser.parse_args()

    service = WaferSurfacePredictionService()

    image = Image.open(args.image).convert("RGB")
    width, height = image.size

    # Same preprocessing as prediction_service.py
    tensor = image_tensor(image, settings.image_size).to(service.device)

    # Direct PatchCore inference
    image_score, heatmap = service.patchcore.predict(
        tensor,
        output_size=(height, width)
    )

    heat = np.asarray(heatmap, dtype=np.float32)

    print("\n===== HEATMAP STATISTICS =====")
    print("Image score:", image_score)
    print("Shape:", heat.shape)
    print("Min:", float(heat.min()))
    print("Max:", float(heat.max()))
    print("Mean:", float(heat.mean()))
    print("Std:", float(heat.std()))

    print("\n===== THRESHOLD ANALYSIS =====")

    for threshold in [0.30, 0.40, 0.45, 0.50, 0.60, 0.70, 0.80]:
        ratio = np.mean(heat >= threshold)
        print(
            f"Threshold {threshold:.2f}: "
            f"{ratio * 100:.2f}% pixels"
        )

    fig, axes = plt.subplots(1, 3, figsize=(16, 5))

    axes[0].imshow(image)
    axes[0].set_title("Original image")
    axes[0].axis("off")

    axes[1].imshow(heat, cmap="jet")
    axes[1].set_title("Raw anomaly heatmap")
    axes[1].axis("off")

    axes[2].imshow(image)
    axes[2].imshow(heat, cmap="jet", alpha=0.45)
    axes[2].set_title("Heatmap overlay")
    axes[2].axis("off")

    plt.tight_layout()
    plt.savefig(args.output, dpi=150, bbox_inches="tight")
    plt.close()

    print("\nSaved:", args.output)


if __name__ == "__main__":
    main()
