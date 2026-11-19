from __future__ import annotations

import json
import uuid

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.serializers import report_out
from app.database.session import get_db
from app.models import MedicalReport
from app.schemas import GenerateReportRequest, ReportOut
from app.security.rbac import CurrentUser, require_any, require_clinical
from app.services import access_service, analysis_service, audit_service, report_service
from app.services.audit_service import EventType
from app.utils.errors import NotFound, ValidationFailed
from app.utils.request import client_ip

router = APIRouter(prefix="/reports", tags=["Reports"])
MAX_PDF = 20 * 1024 * 1024


@router.post("/generate", response_model=ReportOut, status_code=201,
             summary="Generate a PDF report, sign it (RSA-PSS) and store it encrypted")
def generate(body: GenerateReportRequest, request: Request, current: CurrentUser = Depends(require_clinical),
             db: Session = Depends(get_db)):
    pred = access_service.get_prediction_checked(db, request, current, body.prediction_id, clinical=True)
    ip = client_ip(request)
    png, _ = analysis_service.load_verified_image(db, pred.xray, user_id=current.id, role=current.role, ip=ip)
    rep = report_service.generate_report(db, pred=pred, xray_png=png, generated_by=current.id)
    audit_service.log_event(EventType.REPORT_GENERATION, user_id=current.id, user_role=current.role,
                            record_type="report", record_id=rep.id, ip_address=ip,
                            details={"report_number": rep.report_number, "signing_key": rep.signature.signing_key_id[:16]})
    return report_out(rep)


@router.get("/{report_id}", response_model=ReportOut, summary="Report metadata")
def get_report(report_id: uuid.UUID, request: Request, current: CurrentUser = Depends(require_any),
               db: Session = Depends(get_db)):
    return report_out(access_service.get_report_checked(db, request, current, report_id, clinical=False))


@router.get("/{report_id}/download", summary="Download the signed PDF (decrypted and signature-checked first)",
            responses={200: {"content": {"application/pdf": {}}}})
def download(report_id: uuid.UUID, request: Request, current: CurrentUser = Depends(require_clinical),
             db: Session = Depends(get_db)):
    rep = access_service.get_report_checked(db, request, current, report_id, clinical=True)
    pdf = report_service.load_report_pdf(rep)
    audit_service.log_event(EventType.REPORT_DOWNLOAD, user_id=current.id, user_role=current.role,
                            record_type="report", record_id=rep.id, ip_address=client_ip(request))
    return Response(pdf, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{rep.report_number}.pdf"',
        "X-Report-SHA256": rep.pdf_sha256, "X-Signing-Key": rep.signature.signing_key_id,
        "Cache-Control": "no-store",
    })


@router.get("/{report_id}/signature", summary="Detached signature bundle (.sig.json) with public key")
def signature(report_id: uuid.UUID, request: Request, current: CurrentUser = Depends(require_any),
              db: Session = Depends(get_db)):
    rep = access_service.get_report_checked(db, request, current, report_id, clinical=False)
    return Response(json.dumps(report_service.signature_bundle(rep), indent=2), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{rep.report_number}.sig.json"'})


def _audit_verify(current: CurrentUser, request: Request, rep: MedicalReport, result: dict, source: str) -> None:
    audit_service.log_event(EventType.SIGNATURE_VERIFICATION, "success" if result["valid"] else "failure",
                            user_id=current.id, user_role=current.role, record_type="report", record_id=rep.id,
                            ip_address=client_ip(request), details={"source": source})
    if not result["valid"]:
        audit_service.log_security_event("SIGNATURE_VERIFICATION_FAILED", "high",
                                         f"Signature verification failed for report {rep.report_number} ({source})",
                                         user_id=current.id, ip_address=client_ip(request))


@router.post("/{report_id}/verify", summary="Verify the stored report, or an uploaded copy, against its signature")
async def verify(report_id: uuid.UUID, request: Request, file: UploadFile | None = File(default=None),
                 current: CurrentUser = Depends(require_any), db: Session = Depends(get_db)):
    rep = access_service.get_report_checked(db, request, current, report_id, clinical=False)
    if file is not None:
        pdf = await file.read(MAX_PDF + 1)
        if len(pdf) > MAX_PDF:
            raise ValidationFailed("File too large")
        source = "uploaded_file"
    else:
        try:
            pdf = report_service.secure_storage.unseal(rep.storage_path, rep.nonce, rep.wrapped_key,
                                                       report_service.report_aad(rep.id, rep.patient_id))
            source = "stored_copy"
        except report_service.secure_storage.StorageIntegrityError as exc:
            result = {"valid": False, "signature_valid": False, "integrity_valid": False, "trusted_signer": False,
                      "report_id": str(rep.id), "report_number": rep.report_number,
                      "message": f"Stored report failed decryption/authentication: {exc.message}"}
            _audit_verify(current, request, rep, result, "stored_copy")
            return result
    result = report_service.verify_report_bytes(rep, pdf)
    result["source"] = source
    _audit_verify(current, request, rep, result, source)
    return result


@router.post("/verify-upload", summary="Upload a report PDF and verify it; the report ID is read from the PDF")
async def verify_upload(request: Request, file: UploadFile = File(...), report_number: str | None = Form(default=None),
                        current: CurrentUser = Depends(require_any), db: Session = Depends(get_db)):
    pdf = await file.read(MAX_PDF + 1)
    if len(pdf) > MAX_PDF:
        raise ValidationFailed("File too large")
    if not pdf.startswith(b"%PDF"):
        raise ValidationFailed("The uploaded file is not a PDF")
    rep = None
    rid = report_service.extract_report_id(pdf)
    if rid is not None:
        rep = db.get(MedicalReport, rid)
    if rep is None and report_number:
        rep = db.execute(select(MedicalReport).where(MedicalReport.report_number == report_number.strip().upper())).scalar_one_or_none()
    if rep is None:
        audit_service.log_event(EventType.SIGNATURE_VERIFICATION, "failure", user_id=current.id,
                                user_role=current.role, ip_address=client_ip(request), details={"reason": "unknown_report"})
        raise NotFound("No MedSecure report matches this file. Enter the report number if the file was altered.")
    access_service.ensure_patient_access(db, request, current, rep.patient_id, clinical=False,
                                         record_type="report", record_id=rep.id)
    result = report_service.verify_report_bytes(rep, pdf)
    result["source"] = "uploaded_file"
    _audit_verify(current, request, rep, result, "uploaded_file")
    return result
