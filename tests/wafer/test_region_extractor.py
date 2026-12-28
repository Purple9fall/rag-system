import numpy as np
from rag.wafer.services.region_extractor import extract_regions

def test_extract_single_region():
    heat = np.zeros((32, 32), dtype=np.float32)
    heat[8:16, 10:20] = 0.9
    regions = extract_regions(heat, threshold=0.5, min_area=4)
    assert len(regions) == 1
    assert regions[0]["bbox"] == [10, 8, 20, 16]
