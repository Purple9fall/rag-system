from pathlib import Path
import torch
from torch import nn
from torchvision.models import resnet50, ResNet50_Weights

class ResNet50DefectClassifier:
    def __init__(self, checkpoint_path: str, device: torch.device):
        self.device = device
        self.model = None
        self.classes: list[str] = []
        path = Path(checkpoint_path)
        if path.exists():
            payload = torch.load(path, map_location=device, weights_only=False)
            self.classes = payload["classes"]
            model = resnet50(weights=None)
            model.fc = nn.Linear(model.fc.in_features, len(self.classes))
            model.load_state_dict(payload["state_dict"])
            self.model = model.to(device).eval()

    @torch.inference_mode()
    def predict(self, crop_tensor: torch.Tensor):
        if self.model is None:
            return "unknown", 0.0
        logits = self.model(crop_tensor.to(self.device))
        probs = torch.softmax(logits, dim=1)[0]
        confidence, index = probs.max(dim=0)
        return self.classes[int(index)], float(confidence.item())

def create_training_model(num_classes: int, pretrained: bool = True):
    weights = ResNet50_Weights.DEFAULT if pretrained else None
    model = resnet50(weights=weights)
    model.fc = nn.Linear(model.fc.in_features, num_classes)
    return model
