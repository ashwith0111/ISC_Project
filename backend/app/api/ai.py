from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.ai.gradcam import overlay_png
from app.ai.inference import get_model_service
from app.database.session import get_db
from app.schemas import PredictionOut, PredictRequest
from app.security.rbac import CurrentUser, require_any, require_clinical
from app.services import access_service, analysis_service, audit_service
from app.services.audit_service import EventType
from app.utils.request import client_ip

router = APIRouter(prefix="/ai", tags=["AI"])


@router.get("/model", summary="Model status (trained model or demo mode) and evaluation metrics")
def model_info(_: CurrentUser = Depends(require_any)):
    return get_model_service().status()


@router.post("/predict", response_model=PredictionOut, summary="Run AI analysis on an uploaded X-ray")
def predict(body: PredictRequest, request: Request, current: CurrentUser = Depends(require_clinical),
            db: Session = Depends(get_db)):
    xr = access_service.get_xray_checked(db, request, current, body.xray_id, clinical=True)
    return analysis_service.analyze(db, xr, user_id=current.id, role=current.role, ip=client_ip(request))


@router.get("/result/{prediction_id}", response_model=PredictionOut, summary="Prediction result")
def result(prediction_id: uuid.UUID, request: Request, current: CurrentUser = Depends(require_clinical),
           db: Session = Depends(get_db)):
    return access_service.get_prediction_checked(db, request, current, prediction_id, clinical=True)


@router.get("/gradcam/{prediction_id}", summary="Grad-CAM heatmap (RGBA) or overlay PNG",
            responses={200: {"content": {"image/png": {}}}})
def gradcam(prediction_id: uuid.UUID, request: Request, mode: Literal["heatmap", "overlay"] = Query("heatmap"),
            current: CurrentUser = Depends(require_clinical), db: Session = Depends(get_db)):
    pred = access_service.get_prediction_checked(db, request, current, prediction_id, clinical=True)
    heat = analysis_service.load_heatmap(pred)
    ip = client_ip(request)
    if mode == "overlay":
        png, _ = analysis_service.load_verified_image(db, pred.xray, user_id=current.id, role=current.role, ip=ip)
        heat = overlay_png(png, heat)
    audit_service.log_event(EventType.IMAGE_ACCESS, user_id=current.id, user_role=current.role,
                            record_type="gradcam", record_id=pred.id, ip_address=ip)
    return Response(heat, media_type="image/png", headers={"Cache-Control": "no-store"})
