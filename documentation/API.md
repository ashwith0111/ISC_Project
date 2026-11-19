# API overview

The interactive OpenAPI documentation is at **https://localhost:8443/docs** (Swagger) and `/redoc`. Every endpoint except
register, login, forgot/reset password and `/health` requires `Authorization: Bearer <JWT>`.

Roles: **P** = patient, **D** = doctor (with explicit patient permission for record access), **A** = admin.
"Clinical" endpoints release decrypted medical content and are never available to admins.

| Method & path | Roles | Description |
|---|---|---|
| POST `/auth/register` | public | Patient self-registration (password policy, Argon2id) |
| POST `/auth/login` | public | JWT issue; rate-limited; lockout after 5 failures |
| POST `/auth/logout` | any | Revoke current token (`jti`) |
| GET/PATCH `/auth/me` | any | Profile |
| POST `/auth/change-password` | any | Invalidates existing tokens |
| POST `/auth/forgot-password`, `/auth/reset-password` | public | One-time reset token (15 min) |
| GET `/patient/dashboard`, `/patient/history`, `/patient/reports` | P | Own data only |
| GET `/patient/doctors`; POST `/patient/permissions`; DELETE `/patient/permissions/{doctor_id}` | P | Grant/revoke doctor access |
| POST `/xray/upload` | P | Validate → hash → AES-GCM → RSA-OAEP → store |
| GET `/xray/{id}` | P, D, A | Metadata |
| GET `/xray/{id}/image` | P, D | Decrypted PNG, released only after integrity verification |
| POST `/xray/{id}/analyze` | P, D | Verify, decrypt, predict, Grad-CAM |
| GET `/xray/{id}/integrity` | P, D, A | Full verification pipeline, step by step |
| GET/POST `/xray/{id}/comments` | P, D (POST: D) | Clinician comments |
| GET `/ai/model` | any | Model status (trained or DEMO) and metrics |
| POST `/ai/predict` | P, D | Same as analyze, by `xray_id` |
| GET `/ai/result/{prediction_id}` | P, D | Prediction |
| GET `/ai/gradcam/{prediction_id}?mode=heatmap\|overlay` | P, D | Decrypted heatmap PNG |
| POST `/reports/generate` | P, D | PDF → SHA-256 → RSA-PSS sign → encrypt |
| GET `/reports/{id}` | P, D, A | Metadata + signature info |
| GET `/reports/{id}/download` | P, D | PDF, signature re-verified before release |
| GET `/reports/{id}/signature` | P, D, A | Detached signature bundle (.sig.json) |
| POST `/reports/{id}/verify` | P, D, A | Verify the stored copy or an uploaded file |
| POST `/reports/verify-upload` | P, D, A | Verify an uploaded PDF (report ID read from the PDF) |
| GET `/security/status` | any | Live self-tests of every control |
| GET `/security/files`, `/security/workflow/{xray_id}` | any (scoped) | Per-file crypto metadata / step trace (no secrets) |
| GET `/security/audit-logs`, `/security/audit-logs/verify-chain` | A | Audit trail + hash-chain verification |
| GET `/doctor/dashboard`, `/doctor/patients`, `/doctor/patients/{id}`, `/doctor/scans`, `/doctor/reports` | D | Authorized patients only |
| GET `/admin/dashboard`, `/admin/users`, `/admin/doctors`, `/admin/patients` | A | Statistics, directories |
| POST `/admin/users`; PATCH `/admin/users/{id}` | A | Create accounts, enable/disable, unlock |
| GET/POST `/admin/permissions`; DELETE `/admin/permissions/{id}` | A | Manage patient-doctor access |
| GET `/admin/security-events`; POST `/admin/security-events/{id}/resolve` | A | Security monitoring |

Errors are JSON: `{"detail": "...", "code": "..."}`. Integrity failures return **409** with an `integrity` object
describing the failed stage.
