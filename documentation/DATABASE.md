# Database schema

The schema is managed by Alembic (`backend/alembic/versions/0001_initial_schema.py`). All primary keys are UUIDs except
`audit_logs.seq`, a monotonic sequence that orders the hash chain. Every table has creation timestamps.

```
users ─┬─< patients ──< xray_records ──1:1── encryption_metadata
       │       │               │
       │       │               ├──< predictions ──< medical_reports ──1:1── digital_signatures
       │       │               └──< doctor_comments >── doctors
       ├─< doctors ──< patient_doctor_permissions >── patients
       ├─< password_reset_tokens
audit_logs (append-only, hash-chained)    security_events    revoked_tokens
```

| Table | Purpose | Notable columns / constraints |
|---|---|---|
| `users` | accounts | `email` unique; `password_hash` (Argon2id); `role`; `failed_login_attempts`, `locked_until`; `password_changed_at` |
| `patients` | patient profile | `user_id` unique FK; `pseudonym_id` unique (e.g. `PT-7F3A9C`) used on reports |
| `doctors` | doctor profile | `user_id` unique FK; `license_number` unique |
| `patient_doctor_permissions` | explicit authorization | unique (`patient_id`, `doctor_id`); `status` active/revoked; `granted_by`; timestamps |
| `xray_records` | upload metadata | `patient_id` FK (indexed); `upload_sha256`, `client_sha256`; quality warnings; original file name **not** stored |
| `encryption_metadata` | crypto parameters | `xray_id` unique FK; `nonce`; `aad`; `wrapped_key` (RSA-OAEP output); `wrapping_key_id`; `original_sha256`; `hash_signature`; last verification result |
| `predictions` | AI output | label, confidence, `prob_pneumonia`, `is_uncertain`, **`is_demo`**, `model_version`; encrypted Grad-CAM (`gradcam_nonce`, `gradcam_wrapped_key`, `gradcam_sha256`) |
| `medical_reports` | signed PDF reports | `report_number` unique; encrypted PDF (`nonce`, `wrapped_key`); `pdf_sha256` |
| `digital_signatures` | RSA-PSS signature | `report_id` unique FK; `signature`; `signed_sha256`; `signing_key_id`; `public_key_pem` (public only); signer; `signed_at` |
| `doctor_comments` | clinician notes | FKs to xray and doctor |
| `audit_logs` | tamper-evident trail | `seq` PK; `event_id` unique; `prev_hash`, `entry_hash` unique; index on (`event_type`, `created_at`); UPDATE/DELETE/TRUNCATE blocked by trigger |
| `security_events` | alerts | `severity`; `resolved` |
| `revoked_tokens` | JWT logout list | `jti` PK; `expires_at` (expired rows pruned) |
| `password_reset_tokens` | reset tokens | `token_hash` unique (SHA-256 of token); `expires_at`; `used_at` |

**What is never stored:** plaintext passwords, plaintext AES keys, RSA private keys, original file names, or decrypted images.
