
from PIL import Image
import torch
from torchvision.transforms import functional as TF

from ..class_names import NO_DEFECT_MESSAGE, defect_name
from ..config import settings
from ..preprocessing.images import image_tensor
from ..models.patchcore_engine import PatchCoreEngine
from ..models.resnet50_classifier import ResNet50DefectClassifier
from ..visualization import render_overlay
from .region_extractor import extract_regions


class WaferSurfacePredictionService:
    def __init__(self):
        self.device = settings.device

        self.patchcore = PatchCoreEngine(
            settings.patchcore_bank,
            self.device,
        )

        self.classifier = ResNet50DefectClassifier(
            settings.classifier_checkpoint,
            self.device,
        )

        if self.patchcore.memory_bank is None:
            raise RuntimeError(
                f"PatchCore memory bank not found: "
                f"{settings.patchcore_bank}"
            )

        if self.classifier.model is None:
            raise RuntimeError(
                f"ResNet50 checkpoint not found: "
                f"{settings.classifier_checkpoint}"
            )

        print("[Wafer] Prediction service initialized")
        print(f"[Wafer] Device: {self.device}")

    def predict(self, image: Image.Image, image_id: str):
        image = image.convert("RGB")
        width, height = image.size

        # PatchCore: keep 256x256 to match memory bank construction.
        tensor = image_tensor(image, settings.image_size)

        image_score, heatmap = self.patchcore.predict(
            tensor,
            (height, width),
        )

        candidates = extract_regions(
            heatmap.numpy(),
            settings.anomaly_threshold,
            settings.min_region_area,
            max_area_ratio=settings.max_area_ratio,
        )

        results = []

        for idx, region in enumerate(candidates, start=1):
            x1, y1, x2, y2 = region["bbox"]

            # Expand crop by 12% to preserve local context.
            pad_x = int((x2 - x1) * 0.12)
            pad_y = int((y2 - y1) * 0.12)

            x1c = max(0, x1 - pad_x)
            y1c = max(0, y1 - pad_y)
            x2c = min(width, x2 + pad_x)
            y2c = min(height, y2 + pad_y)

            crop = image.crop((x1c, y1c, x2c, y2c))

            # ResNet50 v2 was trained at 224x224.
            crop_tensor = TF.resize(
                TF.to_tensor(crop),
                [224, 224],
            )

            crop_tensor = TF.normalize(
                crop_tensor,
                [0.485, 0.456, 0.406],
                [0.229, 0.224, 0.225],
            ).unsqueeze(0)

            label, confidence = self.classifier.predict(
                crop_tensor
            )

            if confidence < settings.classification_threshold:
                label = "unknown"

            results.append({
                "region_id": idx,
                "bbox": region["bbox"],
                "anomaly_score": round(
                    region["anomaly_score"], 5
                ),
                "defect_type": label,
                "defect_name": defect_name(label),
                "classification_confidence": round(
                    confidence, 5
                ),
            })

        status = (
            "anomaly_detected"
            if results
            else "normal_or_below_threshold"
        )

        return {
            "image_id": image_id,
            "status": status,
            "image_anomaly_score": round(image_score, 5),
            "regions": results,
            "message": (
                None
                if results
                else NO_DEFECT_MESSAGE
            ),
            "overlay_png": render_overlay(image, heatmap.numpy(), results),
        }
