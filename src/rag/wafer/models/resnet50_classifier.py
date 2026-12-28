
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

        if not path.exists():
            print(f"[Wafer] ResNet50 checkpoint not found: {path}")
            return

        payload = torch.load(
            path,
            map_location=device,
            weights_only=False,
        )

        # Support both current and legacy checkpoint formats.
        state_dict = payload.get(
            "model_state_dict",
            payload.get("state_dict"),
        )

        class_labels = payload.get(
            "class_labels",
            payload.get("classes"),
        )

        if state_dict is None or class_labels is None:
            raise RuntimeError(
                f"Invalid ResNet50 checkpoint format: {path}"
            )

        self.classes = [str(label) for label in class_labels]

        model = resnet50(weights=None)
        model.fc = nn.Linear(
            model.fc.in_features,
            len(self.classes),
        )

        model.load_state_dict(state_dict)
        self.model = model.to(device).eval()

        print(
            f"[Wafer] ResNet50 loaded: {path} "
            f"| classes={self.classes} "
            f"| device={device}"
        )

    @torch.inference_mode()
    def predict(self, crop_tensor: torch.Tensor):
        if self.model is None:
            raise RuntimeError(
                "ResNet50 classifier checkpoint is unavailable."
            )

        logits = self.model(crop_tensor.to(self.device))
        probs = torch.softmax(logits, dim=1)[0]

        confidence, index = probs.max(dim=0)

        return (
            self.classes[int(index)],
            float(confidence.item()),
        )


def create_training_model(
    num_classes: int,
    pretrained: bool = True,
):
    weights = ResNet50_Weights.DEFAULT if pretrained else None
    model = resnet50(weights=weights)
    model.fc = nn.Linear(model.fc.in_features, num_classes)
    return model
