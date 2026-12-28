"""PatchCore-style prototype: pretrained ResNet18 patch features + memory bank.

"This is intentionally a small, readable baseline. It is not the official
"Anomalib PatchCore implementation and should be benchmarked before production.
"""
from pathlib import Path
import torch
import torch.nn.functional as F
from torch import nn
from torchvision.models import resnet18, ResNet18_Weights

class FeatureExtractor(nn.Module):
    def __init__(self):
        super().__init__()
        net = resnet18(weights=ResNet18_Weights.DEFAULT)
        self.stem = nn.Sequential(net.conv1, net.bn1, net.relu, net.maxpool)
        self.layer1, self.layer2, self.layer3 = net.layer1, net.layer2, net.layer3
        for p in self.parameters():
            p.requires_grad = False

    def forward(self, x):
        x = self.stem(x)
        x = self.layer1(x)
        f2 = self.layer2(x)
        f3 = self.layer3(f2)
        f2 = F.adaptive_avg_pool2d(f2, f3.shape[-2:])
        return torch.cat([f2, f3], dim=1)

class PatchCoreEngine:
    def __init__(self, bank_path: str, device: torch.device, max_bank_size: int = 12000):
        self.bank_path = Path(bank_path)
        self.device = device
        self.max_bank_size = max_bank_size
        self.encoder = FeatureExtractor().to(device).eval()
        self.memory_bank = None
        if self.bank_path.exists():
            self.load()

    
    @torch.inference_mode()
    def build(self, normal_tensors):
        """
        Build memory bank from a lazy iterable of image tensors.

        Each tensor can have shape:
            [1, C, H, W] or [C, H, W]

        Feature extraction runs on the selected device.
        Intermediate feature vectors are stored on CPU.
        """
        vectors = []
        total_images = 0

        if self.device.type == "cuda":
            torch.cuda.reset_peak_memory_stats(self.device)

        for tensor in normal_tensors:
            if tensor.ndim == 3:
                tensor = tensor.unsqueeze(0)

            tensor = tensor.to(self.device)

            feat = self.encoder(tensor)

            feature_vectors = (
                feat.permute(0, 2, 3, 1)
                .reshape(-1, feat.shape[1])
                .cpu()
            )

            vectors.append(feature_vectors)
            total_images += tensor.shape[0]

            if total_images % 100 == 0:
                print(
                    f"Extracted features from "
                    f"{total_images} images"
                )

            del tensor, feat, feature_vectors

        if not vectors:
            raise ValueError(
                "Không có ảnh normal để xây memory bank"
            )

        all_vectors = torch.cat(vectors, dim=0)

        print("Total feature vectors:", len(all_vectors))

        # Deterministic uniform subsampling
        if len(all_vectors) > self.max_bank_size:
            idx = torch.linspace(
                0,
                len(all_vectors) - 1,
                self.max_bank_size
            ).long()

            all_vectors = all_vectors[idx]

        # Move final memory bank to GPU
        self.memory_bank = F.normalize(
            all_vectors.to(self.device),
            dim=1
        )

        self.bank_path.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        torch.save(
            {
                "memory_bank": self.memory_bank.cpu(),
                "max_bank_size": self.max_bank_size,
                "feature_dim": self.memory_bank.shape[1],
            },
            self.bank_path
        )

        print("Memory bank shape:", self.memory_bank.shape)
        print("Memory bank device:", self.memory_bank.device)

        if self.device.type == "cuda":
            print(
                "GPU peak memory:",
                round(
                    torch.cuda.max_memory_allocated(self.device)
                    / 1024**2,
                    2
                ),
                "MB"
            )


    def load(self):
        payload = torch.load(self.bank_path, map_location=self.device, weights_only=True)
        self.memory_bank = F.normalize(payload["memory_bank"].to(self.device), dim=1)

    @torch.inference_mode()
    def predict(self, tensor: torch.Tensor, output_size: tuple[int, int]):
        if self.memory_bank is None:
            raise RuntimeError("PatchCore memory bank chưa được train")
        feat = self.encoder(tensor.to(self.device))
        b, c, h, w = feat.shape
        patches = F.normalize(feat.permute(0, 2, 3, 1).reshape(-1, c), dim=1)
        # Chunk query vectors to limit peak memory.
        nearest = []
        for chunk in patches.split(1024):
            distances = torch.cdist(chunk.unsqueeze(0), self.memory_bank.unsqueeze(0)).squeeze(0)
            nearest.append(distances.min(dim=1).values)
        scores = torch.cat(nearest).reshape(b, 1, h, w)
        heatmap = F.interpolate(scores, size=output_size, mode="bilinear", align_corners=False)
        return float(scores.max().item()), heatmap[0, 0].cpu()
