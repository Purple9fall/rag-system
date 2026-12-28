from functools import lru_cache
from fastapi import APIRouter, File, HTTPException, UploadFile
from ..wafer.schemas import SurfacePrediction
from ..wafer.preprocessing.images import decode_image
from ..wafer.services.prediction_service import WaferSurfacePredictionService

router = APIRouter(prefix="/wafer", tags=["wafer-surface"])

@lru_cache(maxsize=1)
def get_service():
    return WaferSurfacePredictionService()

@router.get("/health")
def health():
    return {"status": "ok", "module": "patchcore-region-resnet50"}

@router.post("/surface/predict", response_model=SurfacePrediction)
async def predict_surface(file: UploadFile = File(...)):
    data = await file.read()
    try:
        image = decode_image(data)
        result = get_service().predict(image, file.filename or "uploaded-image")
        return result
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
