from io import BytesIO
from PIL import Image, UnidentifiedImageError
import torch
from torchvision import transforms

ALLOWED_FORMATS = {"JPEG", "PNG", "BMP", "TIFF", "WEBP"}

def decode_image(data: bytes) -> Image.Image:
    try:
        image = Image.open(BytesIO(data))
        image.load()
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("File không phải ảnh hợp lệ") from exc
    if image.format not in ALLOWED_FORMATS:
        raise ValueError(f"Định dạng không hỗ trợ: {image.format}")
    return image.convert("RGB")

def image_transform(size: int):
    return transforms.Compose([
        transforms.Resize((size, size)),
        transforms.ToTensor(),
        transforms.Normalize(mean=(0.485, 0.456, 0.406),
                             std=(0.229, 0.224, 0.225)),
    ])

def image_tensor(image: Image.Image, size: int) -> torch.Tensor:
    return image_transform(size)(image).unsqueeze(0)
