from dataclasses import dataclass
import os
import torch
from dotenv import load_dotenv

# Load environment variables before creating WaferSettings
load_dotenv()
@dataclass(frozen=True)
class WaferSettings:
    patchcore_bank: str = os.getenv("WAFER_PATCHCORE_BANK", "models/wafer/patchcore_memory.pt")
    classifier_checkpoint: str = os.getenv("WAFER_RESNET50_CHECKPOINT", "models/wafer/resnet50_defects.pt")
    image_size: int = int(os.getenv("WAFER_IMAGE_SIZE", "256"))
    anomaly_threshold: float = float(os.getenv("WAFER_ANOMALY_THRESHOLD", "0.70"))
    classification_threshold: float = float(os.getenv("WAFER_CLASSIFICATION_THRESHOLD", "0.70"))
    min_region_area: int = int(os.getenv("WAFER_MIN_REGION_AREA", "24"))
    max_area_ratio: float = float(os.getenv("WAFER_MAX_AREA_RATIO", "0.80"))
    device_name: str = os.getenv("WAFER_DEVICE", "auto")

    @property
    def device(self) -> torch.device:
        if self.device_name == "auto":
            return torch.device("cuda" if torch.cuda.is_available() else "cpu")
        return torch.device(self.device_name)

settings = WaferSettings()
