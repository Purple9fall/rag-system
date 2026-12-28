import pytest
from PIL import Image
from io import BytesIO
from rag.wafer.preprocessing.images import decode_image

def test_decode_png():
    buffer = BytesIO()
    Image.new("RGB", (16, 16)).save(buffer, format="PNG")
    image = decode_image(buffer.getvalue())
    assert image.mode == "RGB"
    assert image.size == (16, 16)

def test_invalid_image():
    with pytest.raises(ValueError):
        decode_image(b"not an image")
