from pydantic import BaseModel, Field

class DefectRegion(BaseModel):
    region_id: int
    bbox: list[int] = Field(description="[x1, y1, x2, y2] in original image pixels")
    anomaly_score: float
    defect_type: str
    defect_name: str
    classification_confidence: float

class SurfacePrediction(BaseModel):
    image_id: str
    status: str
    image_anomaly_score: float
    regions: list[DefectRegion]
    message: str | None = None
    overlay_png: str | None = None  # PNG base64: heatmap và bounding box
