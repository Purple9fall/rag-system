from PIL import Image
import torch
from torchvision.transforms import functional as TF
from ..config import settings
from ..preprocessing.images import image_tensor
from ..models.patchcore_engine import PatchCoreEngine
from ..models.resnet50_classifier import ResNet50DefectClassifier
from .region_extractor import extract_regions

class WaferSurfacePredictionService:
    def __init__(self):
        self.device = settings.device
        self.patchcore = PatchCoreEngine(settings.patchcore_bank, self.device)
        self.classifier = ResNet50DefectClassifier(settings.classifier_checkpoint, self.device)

    def predict(self, image: Image.Image, image_id: str):
        width, height = image.size
        tensor = image_tensor(image, settings.image_size)
        image_score, heatmap = self.patchcore.predict(tensor, (height, width))
        candidates = extract_regions(heatmap.numpy(), settings.anomaly_threshold,
                                     settings.min_region_area)
        results = []
        for idx, region in enumerate(candidates, start=1):
            x1, y1, x2, y2 = region["bbox"]
            # Expand crop by 12% to preserve local context.
            pad_x, pad_y = int((x2-x1)*0.12), int((y2-y1)*0.12)
            x1c, y1c = max(0, x1-pad_x), max(0, y1-pad_y)
            x2c, y2c = min(width, x2+pad_x), min(height, y2+pad_y)
            crop = image.crop((x1c, y1c, x2c, y2c))
            crop_tensor = TF.resize(TF.to_tensor(crop), [settings.image_size, settings.image_size])
            crop_tensor = TF.normalize(crop_tensor, [0.485, 0.456, 0.406],
                                        [0.229, 0.224, 0.225]).unsqueeze(0)
            label, confidence = self.classifier.predict(crop_tensor)
            if confidence < settings.classification_threshold:
                label = "unknown"
            results.append({
                "region_id": idx, "bbox": region["bbox"],
                "anomaly_score": round(region["anomaly_score"], 5),
                "defect_type": label,
                "classification_confidence": round(confidence, 5),
            })
        status = "anomaly_detected" if results else "normal_or_below_threshold"
        return {
            "image_id": image_id, "status": status,
            "image_anomaly_score": round(image_score, 5),
            "regions": results,
            "message": None if results else "Không tìm thấy vùng vượt anomaly threshold."
        }
