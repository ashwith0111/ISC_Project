"""Medical report generation (ReportLab), RSA-PSS signing, encrypted storage and verification.

Signing workflow:
    1. render the PDF     2. SHA-256 of the exact PDF bytes
    3. RSA-PSS-sign the digest with the protected signing key
    4. store signature, public-key reference and fingerprint (detached signature)
    5. encrypt the PDF at rest (AES-256-GCM + RSA-OAEP)
Because the signature covers every byte, any modification of the PDF makes verification fail.
"""
from __future__ import annotations

import io
import re
import secrets
import uuid
from datetime import datetime, timezone

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Image as RLImage
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.gradcam import overlay_png
from app.models import DigitalSignature, DoctorComment, MedicalReport, Patient, Prediction
from app.security import crypto_rsa, signatures
from app.security.hashing import hashes_match, sha256_bytes, sha256_hex
from app.security.keystore import get_keystore
from app.services import secure_storage
from app.services.analysis_service import IntegrityFailure, load_heatmap

SIGNER_IDENTITY = "MedSecure AI Report Signing Authority"
NAVY = colors.HexColor("#0B2545")
TEAL = colors.HexColor("#13807A")
LIGHT = colors.HexColor("#EEF4FB")
REPORT_ID_RE = re.compile(rb"medsecure-report-id:([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})")


def report_aad(report_id: uuid.UUID, patient_id: uuid.UUID) -> bytes:
    return f"medsecure:report:{report_id}:{patient_id}".encode()


# ---------------------------------------------------------------- PDF rendering
def _render_pdf(*, report_id: uuid.UUID, report_number: str, patient: Patient, pred: Prediction,
                xray_png: bytes, overlay: bytes, image_sha256: str, signed_at: datetime,
                signing_key_id: str, comments: list[DoctorComment]) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4, leftMargin=1.8 * cm, rightMargin=1.8 * cm, topMargin=3.0 * cm, bottomMargin=2.0 * cm,
        title=f"MedSecure AI Report {report_number}", author="MedSecure AI",
        subject=f"Chest X-ray AI analysis report {report_number}",
        keywords=f"medsecure-report-id:{report_id}", creator="MedSecure AI ReportLab engine",
    )
    ss = getSampleStyleSheet()
    body = ParagraphStyle("body", parent=ss["BodyText"], fontSize=9.5, leading=13, alignment=TA_LEFT)
    small = ParagraphStyle("small", parent=body, fontSize=8, leading=10.5, textColor=colors.HexColor("#475569"))
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], fontSize=12, textColor=NAVY, spaceBefore=10, spaceAfter=6)
    mono = ParagraphStyle("mono", parent=small, fontName="Courier", fontSize=7.5, leading=9.5)

    def header_footer(canvas, _doc):
        canvas.saveState()
        w, h = A4
        canvas.setFillColor(NAVY)
        canvas.rect(0, h - 2.2 * cm, w, 2.2 * cm, stroke=0, fill=1)
        canvas.setFillColor(colors.white)
        canvas.setFont("Helvetica-Bold", 16)
        canvas.drawString(1.8 * cm, h - 1.35 * cm, "MedSecure AI")
        canvas.setFont("Helvetica", 9)
        canvas.drawString(1.8 * cm, h - 1.8 * cm, "Cryptographically secured chest X-ray analysis report")
        canvas.drawRightString(w - 1.8 * cm, h - 1.35 * cm, report_number)
        canvas.setFillColor(colors.HexColor("#64748B"))
        canvas.setFont("Helvetica", 7.5)
        canvas.drawString(1.8 * cm, 1.1 * cm, f"Report ID {report_id}  ·  Digitally signed (RSA-PSS SHA-256)")
        canvas.drawRightString(w - 1.8 * cm, 1.1 * cm, f"Page {_doc.page}")
        if pred.is_demo:
            canvas.setFillColor(colors.Color(0.85, 0.1, 0.1, alpha=0.13))
            canvas.setFont("Helvetica-Bold", 44)
            canvas.translate(w / 2, h / 2)
            canvas.rotate(35)
            canvas.drawCentredString(0, 0, "DEMO MODE")
            canvas.setFont("Helvetica-Bold", 16)
            canvas.drawCentredString(0, -30, "NOT A MODEL PREDICTION")
        canvas.restoreState()

    story = []
    if pred.is_demo:
        story.append(Paragraph(
            "<font color='#B91C1C'><b>DEMO MODE: no trained model was loaded. The result below is a "
            "deterministic placeholder for demonstrating the secure workflow and is NOT a model prediction.</b></font>",
            body))
        story.append(Spacer(1, 6))

    meta = [
        ["Report number", report_number, "Patient (pseudonymous)", patient.pseudonym_id],
        ["Analysis date", pred.created_at.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
         "Report signed", signed_at.strftime("%Y-%m-%d %H:%M:%S UTC")],
        ["Model version", pred.model_version, "Inference time", f"{pred.inference_ms} ms"],
    ]
    t = Table(meta, colWidths=[3.2 * cm, 5.2 * cm, 3.6 * cm, 5.4 * cm])
    t.setStyle(TableStyle([
        ("FONT", (0, 0), (-1, -1), "Helvetica", 8.5),
        ("FONT", (0, 0), (0, -1), "Helvetica-Bold", 8.5), ("FONT", (2, 0), (2, -1), "Helvetica-Bold", 8.5),
        ("TEXTCOLOR", (0, 0), (0, -1), NAVY), ("TEXTCOLOR", (2, 0), (2, -1), NAVY),
        ("BACKGROUND", (0, 0), (-1, -1), LIGHT), ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ("INNERGRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#E2E8F0")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story += [t, Spacer(1, 8)]

    story.append(Paragraph("AI analysis result", h2))
    label_color = "#B45309" if pred.label == "PNEUMONIA" else "#047857"
    res = [[Paragraph(f"<b>Model output:</b> <font color='{label_color}'><b>{pred.label.title()}</b></font>", body),
            Paragraph(f"<b>Confidence:</b> {pred.confidence * 100:.1f}%", body),
            Paragraph(f"<b>P(pneumonia):</b> {pred.prob_pneumonia:.3f}", body)]]
    rt = Table(res, colWidths=[6 * cm, 5.4 * cm, 6 * cm])
    rt.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, TEAL), ("TOPPADDING", (0, 0), (-1, -1), 7),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
    story.append(rt)
    if pred.is_uncertain:
        story += [Spacer(1, 5), Paragraph(
            "<font color='#B45309'><b>Low-confidence result.</b> The model is uncertain about this image. "
            "Professional review by a qualified radiologist is strongly recommended.</font>", body)]
    story.append(Spacer(1, 10))

    img_w = 6.4 * cm
    imgs = Table([[RLImage(io.BytesIO(xray_png), width=img_w, height=img_w),
                   RLImage(io.BytesIO(overlay), width=img_w, height=img_w)],
                  [Paragraph("Uploaded chest X-ray", small), Paragraph(
                      "Grad-CAM explanation heatmap" + (" (illustrative, demo)" if pred.is_demo else ""), small)]],
                 colWidths=[8.6 * cm, 8.6 * cm])
    imgs.setStyle(TableStyle([("ALIGN", (0, 0), (-1, -1), "CENTER")]))
    story += [imgs, Spacer(1, 4)]
    story.append(Paragraph("Warm regions show the image areas that most influenced the model output. "
                           "They are not lesion annotations.", small))

    if comments:
        story.append(Paragraph("Clinician comments", h2))
        for c in comments[:5]:
            name = c.doctor.user.full_name if c.doctor and c.doctor.user else "Clinician"
            story.append(Paragraph(f"<b>{name}</b> ({c.created_at:%Y-%m-%d}): {_esc(c.comment)}", body))

    story.append(Paragraph("Security & integrity metadata", h2))
    sec = [
        ["Image SHA-256", Paragraph(image_sha256, mono)],
        ["Image protection", "AES-256-GCM encryption at rest, AES key wrapped with RSA-OAEP (SHA-256)"],
        ["Signature algorithm", "RSA-PSS, MGF1-SHA256, SHA-256 digest of this PDF file"],
        ["Signer", SIGNER_IDENTITY],
        ["Signing key fingerprint", Paragraph(signing_key_id, mono)],
        ["Signing timestamp", signed_at.isoformat()],
    ]
    st = Table(sec, colWidths=[4.2 * cm, 13.2 * cm])
    st.setStyle(TableStyle([("FONT", (0, 0), (0, -1), "Helvetica-Bold", 8), ("FONT", (1, 0), (1, -1), "Helvetica", 8),
                            ("TEXTCOLOR", (0, 0), (0, -1), NAVY), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                            ("LINEBELOW", (0, 0), (-1, -2), 0.25, colors.HexColor("#E2E8F0"))]))
    story.append(st)

    story.append(Paragraph("How to verify this report", h2))
    story.append(Paragraph(
        "1. Sign in to MedSecure AI and open <b>Reports → Verify report</b>. "
        "2. Upload this PDF file unchanged. The system recomputes its SHA-256 digest and checks the detached "
        "RSA-PSS signature stored for report " + report_number + ". "
        "3. Verification passes only if the file is byte-for-byte identical to the signed original and the "
        "signature was produced by the key with the fingerprint above. A detached signature file (.sig.json) "
        "with the public key can also be downloaded for offline verification.", body))

    story.append(Paragraph("Medical disclaimer", h2))
    story.append(Paragraph(
        "This report is produced by an automated decision-support system for academic demonstration. It is "
        "<b>not a medical diagnosis</b> and must not be used as the sole basis for any clinical decision or "
        "treatment. All findings must be reviewed and confirmed by a qualified healthcare professional.", small))

    doc.build(story, onFirstPage=header_footer, onLaterPages=header_footer)
    return buf.getvalue()


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# ---------------------------------------------------------------- generation
def generate_report(db: Session, *, pred: Prediction, xray_png: bytes, generated_by: uuid.UUID) -> MedicalReport:
    ks = get_keystore()
    record = pred.xray
    patient = db.get(Patient, record.patient_id)
    heat = load_heatmap(pred)
    overlay = overlay_png(xray_png, heat)
    comments = list(db.execute(select(DoctorComment).where(DoctorComment.xray_id == record.id)
                               .order_by(DoctorComment.created_at.desc())).scalars())

    report_id = uuid.uuid4()
    now = datetime.now(timezone.utc).replace(microsecond=0)
    report_number = f"MSR-{now:%Y%m%d}-{secrets.token_hex(3).upper()}"
    pdf = _render_pdf(report_id=report_id, report_number=report_number, patient=patient, pred=pred,
                      xray_png=xray_png, overlay=overlay, image_sha256=record.encryption.original_sha256,
                      signed_at=now, signing_key_id=ks.signing_key_id, comments=comments)

    digest = sha256_bytes(pdf)
    signature = signatures.sign_digest(ks.signing_private, digest)
    # Self-check before release: the signature must verify against the public key
    if not signatures.verify_digest(ks.signing_public, digest, signature):
        raise RuntimeError("Signature self-verification failed; report not released")

    sealed = secure_storage.seal(pdf, f"reports/{report_id}.bin", report_aad(report_id, patient.id))
    report = MedicalReport(
        id=report_id, report_number=report_number, prediction_id=pred.id, xray_id=record.id,
        patient_id=patient.id, generated_by=generated_by, storage_path=sealed.relative_path,
        nonce=sealed.nonce, wrapped_key=sealed.wrapped_key, pdf_sha256=digest.hex(), file_size=len(pdf),
        is_demo=pred.is_demo, created_at=now,
    )
    report.signature = DigitalSignature(
        algorithm=signatures.SIGNATURE_ALGORITHM, signed_sha256=digest.hex(), signature=signature,
        signing_key_id=ks.signing_key_id, public_key_pem=ks.signing_public_pem,
        signer_identity=SIGNER_IDENTITY, signed_at=now,
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    return report


def load_report_pdf(report: MedicalReport) -> bytes:
    """Decrypt a stored report and verify its signature before release."""
    try:
        pdf = secure_storage.unseal(report.storage_path, report.nonce, report.wrapped_key,
                                    report_aad(report.id, report.patient_id))
    except secure_storage.StorageIntegrityError as exc:
        raise IntegrityFailure(f"Stored report failed integrity check: {exc.message}", {"failed_stage": exc.stage}) from exc
    result = verify_report_bytes(report, pdf)
    if not result["valid"]:
        raise IntegrityFailure("Stored report failed signature verification", result)
    return pdf


# ---------------------------------------------------------------- verification
def verify_report_bytes(report: MedicalReport, pdf: bytes) -> dict:
    sig = report.signature
    ks = get_keystore()
    computed = sha256_hex(pdf)
    integrity_ok = hashes_match(computed, sig.signed_sha256)
    try:
        pub = crypto_rsa.load_public_key(sig.public_key_pem.encode())
        signature_ok = signatures.verify_digest(pub, bytes.fromhex(computed), sig.signature)
        fingerprint_ok = hashes_match(crypto_rsa.fingerprint(pub), sig.signing_key_id)
    except (ValueError, TypeError):
        signature_ok, fingerprint_ok = False, False
    trusted = hashes_match(sig.signing_key_id, ks.signing_key_id)
    valid = integrity_ok and signature_ok and fingerprint_ok and trusted
    return {
        "valid": valid,
        "signature_valid": signature_ok,
        "integrity_valid": integrity_ok,
        "trusted_signer": trusted and fingerprint_ok,
        "report_id": str(report.id),
        "report_number": report.report_number,
        "computed_sha256": computed,
        "signed_sha256": sig.signed_sha256,
        "algorithm": sig.algorithm,
        "signer_identity": sig.signer_identity,
        "signing_key_id": sig.signing_key_id,
        "signed_at": sig.signed_at.isoformat(),
        "is_demo": report.is_demo,
        "message": ("Signature valid: the report is authentic and unmodified." if valid else
                    "Verification FAILED: the report was modified after signing or the signature is not trusted."),
    }


def extract_report_id(pdf: bytes) -> uuid.UUID | None:
    m = REPORT_ID_RE.search(pdf)
    if m:
        return uuid.UUID(m.group(1).decode())
    try:
        from pypdf import PdfReader

        kw = (PdfReader(io.BytesIO(pdf)).metadata or {}).get("/Keywords", "")
        m2 = REPORT_ID_RE.search(str(kw).encode())
        return uuid.UUID(m2.group(1).decode()) if m2 else None
    except Exception:
        return None


def signature_bundle(report: MedicalReport) -> dict:
    import base64

    sig = report.signature
    return {
        "format": "medsecure-detached-signature/v1",
        "report_id": str(report.id),
        "report_number": report.report_number,
        "algorithm": sig.algorithm,
        "hash_algorithm": "SHA-256",
        "pss_salt_length": "MAX_LENGTH",
        "signed_sha256": sig.signed_sha256,
        "signature_base64": base64.b64encode(sig.signature).decode(),
        "signer_identity": sig.signer_identity,
        "signing_key_fingerprint_sha256": sig.signing_key_id,
        "public_key_pem": sig.public_key_pem,
        "signed_at": sig.signed_at.isoformat(),
        "verify_with_openssl": (
            "openssl dgst -sha256 -binary report.pdf > digest.bin && "
            "openssl pkeyutl -verify -pubin -inkey public.pem -in digest.bin -sigfile sig.bin "
            "-pkeyopt digest:sha256 -pkeyopt rsa_padding_mode:pss -pkeyopt rsa_pss_saltlen:-2"
        ),
    }
