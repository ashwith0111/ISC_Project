# MedSecure AI

**A cryptographically secure, AI-based chest X-ray analysis system.** It is an academic project that shows how
applied cryptography (Information Security & Cryptography) protects medical data through its whole lifecycle:
upload, storage, AI analysis, reporting and verification.

> ⚠️ **Not a medical device.** Predictions are decision support for demonstration only and never a diagnosis.

---

## Contents

1. [Quick start](#1-quick-start)
2. [Demo accounts](#2-demo-accounts)
3. [Technology stack](#3-technology-stack)
4. [Information security & cryptography](#4-information-security--cryptography)
5. [Backend](#5-backend)
6. [Database (SQLite)](#6-database-sqlite)
7. [AI model](#7-ai-model)
8. [Frontend](#8-frontend)
9. [Project structure](#9-project-structure)
10. [Tests](#10-tests)
11. [Demonstration script](#11-demonstration-script)
12. [Troubleshooting](#12-troubleshooting)

---

## 1. Quick start

**Requirements:** Python 3.10+, Node.js 20+, optional NVIDIA GPU (for training only).

### Backend (one command)

```powershell
cd backend
pip install -r requirements.txt
python app/server.py
```

`app/server.py` automatically:

1. generates the RSA key pairs if they are missing (`backend/keys/`)
2. creates or upgrades the SQLite database (`backend/medsecure_dev.db`) with Alembic
3. seeds the demo accounts (only once)
4. starts the API over HTTPS at **https://localhost:8443** (Swagger docs at **/docs**)

Options:

| Flag | Effect |
|---|---|
| `--http` | serve plain HTTP instead of HTTPS |
| `--port 9000` | use another port (default 8443) |
| `--reload` | auto-restart when code changes |
| `--skip-setup` | skip keys / migrations / seeding and only start the server |

### Frontend

```powershell
cd frontend
npm install
npm run dev
```

Open **https://localhost:5173** and accept the self-signed certificate warning once.
Vite proxies `/api/*` to the backend at `https://localhost:8443`.

### Both at once

From the project root: `npm run dev` (uses `scripts/dev.mjs`; expects a `backend/.venv`).

---

## 2. Demo accounts

All demo accounts share the password **`MedSecure#Demo2026`**.

| Email | Role | What it demonstrates |
|---|---|---|
| `admin@medsecure.example` | Admin | user / permission management, audit logs, security events. **Cannot** decrypt medical data |
| `dr.carter@medsecure.example` | Doctor | authorised by patient Alex, can view scans and add comments |
| `dr.okafor@medsecure.example` | Doctor | **not** authorised, so access to Alex's records is denied (403, logged) |
| `alex.morgan@medsecure.example` | Patient | has a sample scan, an analysis and a signed report |
| `sam.rivera@medsecure.example` | Patient | empty account |

Reset all of them (also clears lockouts):

```powershell
cd backend
python scripts/reset_demo_passwords.py                    # -> MedSecure#Demo2026
python scripts/reset_demo_passwords.py "YourOwn#Pass1"    # custom password
```

Passwords are stored only as Argon2id hashes, so a forgotten password can be **reset** but never recovered.

---

## 3. Technology stack

| Layer | Technology |
|---|---|
| Backend API | Python, **FastAPI**, Uvicorn (HTTPS), Pydantic v2, pydantic-settings |
| Database | **SQLite** (default) via **SQLAlchemy 2.0** ORM + **Alembic** migrations; PostgreSQL also supported |
| Cryptography | Python **`cryptography`** library (AES-GCM, RSA-OAEP, RSA-PSS, SHA-256, X.509) |
| Passwords | **argon2-cffi** (Argon2id) |
| Tokens | **PyJWT** (HS256) |
| AI / ML | **PyTorch**, **torchvision** (DenseNet121), scikit-learn (metrics), OpenCV, Pillow, NumPy |
| Reports | **ReportLab** (PDF generation), **pypdf** (PDF reading) |
| Frontend | **React 19**, **Vite**, **Tailwind CSS 4**, React Router 7, Axios, Recharts (charts), Lucide (icons) |
| Browser crypto | **Web Crypto API** (`crypto.subtle.digest('SHA-256')`) |
| Testing | pytest, httpx |

---

## 4. Information security & cryptography

This is the core of the project. Every concept below is implemented in `backend/app/security/` and used by the services.

### 4.1 Summary

| Security goal | Mechanism | Where |
|---|---|---|
| **Confidentiality** (data at rest) | **AES-256-GCM** symmetric encryption | `security/crypto_aes.py` |
| **Key protection** | **RSA-OAEP (SHA-256), 3072-bit** key wrapping (hybrid encryption) | `security/crypto_rsa.py` |
| **Integrity** | **SHA-256** hashes + GCM authentication tag | `security/hashing.py` |
| **Authenticity / non-repudiation** | **RSA-PSS (SHA-256)** digital signatures | `security/signatures.py` |
| **Authentication** | **Argon2id** password hashing + **JWT** access tokens | `security/passwords.py`, `security/jwt_tokens.py` |
| **Authorization** | **RBAC** (role-based access control) + record-level checks | `security/rbac.py`, `services/access_service.py` |
| **Availability / brute force** | account lockout + sliding-window rate limiting | `security/rate_limit.py`, `api/auth.py` |
| **Secure transport** | **TLS** (HTTPS) + security headers (HSTS, CSP, …) | `app/server.py`, `app/main.py` |
| **Accountability** | hash-chained, append-only **audit log** | `services/audit_service.py` |
| **Key management** | passphrase-encrypted private keys on disk, separate key pairs per purpose | `security/keystore.py` |

### 4.2 Hybrid encryption of every file (AES + RSA)

Every X-ray image, Grad-CAM heatmap and PDF report is encrypted like this:

```
                  ┌──────────────── fresh random 256-bit AES key (K) ─────────────┐
X-ray bytes ──►  AES-256-GCM(K, random 96-bit nonce, AAD = record id) ──► ciphertext + 16-byte tag
                                                                              │
K ──► RSA-OAEP(SHA-256) with the server's 3072-bit public key ──► wrapped key │
                                                                              ▼
        storage/encrypted/…  (ciphertext only)      DB: nonce, wrapped key, hashes, key id
```

* **AES-256-GCM** gives confidentiality *and* integrity: any changed byte fails the GCM tag check.
* A **new key and nonce for every file**, so a (key, nonce) pair is never reused.
* **AAD (Additional Authenticated Data)** binds the ciphertext to its database record, so swapping
  encrypted files between records is detected.
* The AES key is never stored in plaintext. It is **wrapped with RSA-OAEP** and only the server's private
  key can unwrap it.

### 4.3 Integrity (SHA-256)

1. The browser computes the image's **SHA-256** with the Web Crypto API before upload.
2. The server recomputes it and rejects the upload if it differs (detects modification in transit).
3. The reference hash is stored **and signed with RSA-PSS**, so an attacker who edits the database
   cannot just replace the hash.
4. Before every decryption / AI analysis the file is checked: RSA-PSS signature on the hash, then GCM tag, then SHA-256.
   If any check fails, the analysis is refused.

### 4.4 Digital signatures (RSA-PSS)

* Each PDF report is hashed with SHA-256 and the digest is signed with **RSA-PSS (MGF1-SHA256, max salt)**.
* A **separate signing key pair** is used (never the encryption key pair).
* *Verify Report* lets anyone upload a PDF. Changing even a single byte makes verification fail.

### 4.5 Key management

| Key | Algorithm | Purpose |
|---|---|---|
| Encryption key pair | RSA-3072 | wrap / unwrap per-file AES keys (OAEP) |
| Signing key pair | RSA-3072 | sign reports and reference hashes (PSS) |
| Per-file data keys | AES-256 | encrypt one file each, stored only wrapped |
| JWT secret | HMAC-SHA256 | sign access tokens (`JWT_SECRET` in `.env`) |

* Private keys are stored as **PKCS#8 PEM encrypted with `KEY_PASSPHRASE`** (`backend/keys/`), never in the DB.
* The backend refuses to start if keys are missing or the passphrase is wrong.
* Generate new keys: `python scripts/generate_keys.py`.

### 4.6 Authentication

* **Argon2id** (memory-hard; `time_cost=3`, `memory_cost=64 MiB`, `parallelism=4`, 16-byte salt).
* Password policy: 10–128 characters, with uppercase, lowercase, digit and symbol.
* **JWT** (HS256), valid 30 minutes, with a unique `jti`. Logout puts the `jti` on a revocation list
  (`revoked_tokens`). Tokens with `alg=none` or a forged role are rejected.
* **Brute-force protection:** account locked for 15 min after 5 failed logins, plus 10 login requests/min per client.
* Password reset uses single-use, hashed, expiring tokens.

### 4.7 Authorization (RBAC)

| Role | Can do |
|---|---|
| Patient | upload & analyse own X-rays, view own reports, grant/revoke doctor access |
| Doctor | view **only** patients who explicitly granted permission; comment on scans and reports |
| Admin | manage users & permissions, view audit logs/security events. **Cannot decrypt** medical data (separation of duties) |

Checks are enforced **server-side on every endpoint**, not only in the UI. Every denial is written to the audit log.

### 4.8 Audit log (tamper evidence)

Each entry stores `entry_hash = SHA-256(prev_hash | canonical_json(entry))`, forming a **hash chain** like a blockchain.
Changing or deleting any old row breaks the chain, and *Admin → Audit Logs → Verify hash chain* reports it.
On PostgreSQL, database triggers additionally block `UPDATE`, `DELETE` and `TRUNCATE`. On SQLite the hash chain still
detects tampering.

### 4.9 Transport security

* HTTPS with a self-signed development certificate (`certs/`, created by `scripts/generate_dev_cert.py`).
* Response headers: `Strict-Transport-Security`, `Content-Security-Policy`, `X-Frame-Options: DENY`,
  `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store`.
* Uploads are validated (real image type, size limit 10 MB) before processing.

---

## 5. Backend

FastAPI app in `backend/app/`, about 50 REST endpoints grouped into routers:

| Router | Prefix | Purpose |
|---|---|---|
| `auth.py` | `/auth` | register, login, logout, password change / reset, current user |
| `patient.py` | `/patient` | patient dashboard, doctor permissions |
| `doctor.py` | `/doctor` | authorised patients, comments |
| `xray.py` | `/xray` | encrypted upload, list, decrypt-and-view, integrity verification |
| `ai.py` | `/ai` | run analysis, Grad-CAM, model status |
| `reports.py` | `/reports` | generate signed PDF, download, verify signature |
| `security.py` | `/security` | crypto self-tests, encryption metadata (no secrets) |
| `admin.py` | `/admin` | users, permissions, audit logs, security events, chain verification |

Plus `GET /health`. Full interactive docs: **https://localhost:8443/docs**.

Layers:

* `api/`: HTTP routers (validation, RBAC dependencies)
* `services/`: business logic (`xray_service`, `secure_storage`, `analysis_service`, `report_service`, `audit_service`, `access_service`, `image_validation`)
* `security/`: cryptographic primitives and auth
* `models/`: SQLAlchemy tables; `schemas/`: Pydantic request/response models
* `database/`: engine/session and audit triggers
* `ai/`: model definitions, preprocessing, Grad-CAM, inference

Configuration lives in `backend/.env` (see `.env.example`): `DATABASE_URL`, `JWT_SECRET`, `KEY_PASSPHRASE`,
lockout and rate-limit settings, CORS origins.

---

## 6. Database (SQLite)

Default: `DATABASE_URL=sqlite:///./medsecure_dev.db`, which creates the file `backend/medsecure_dev.db`.
For PostgreSQL, uncomment the PostgreSQL line in `backend/.env`.

| Table | Contents |
|---|---|
| `users` | email, role, **Argon2id hash**, lockout counters |
| `patients`, `doctors` | profiles (patients use a pseudonym like `PT-7F3A9C`) |
| `patient_doctor_permissions` | which doctor may access which patient |
| `xray_records` | file label, SHA-256, signed hash, storage path |
| `encryption_metadata` | algorithm, nonce, **RSA-wrapped AES key**, key id (no plaintext keys) |
| `predictions` | AI result, probabilities, model version, demo flag |
| `medical_reports`, `digital_signatures` | report records and RSA-PSS signatures |
| `doctor_comments` | doctor notes |
| `audit_logs` | hash-chained audit trail |
| `security_events` | failed logins, denials, integrity failures |
| `revoked_tokens`, `password_reset_tokens` | JWT revocation, hashed reset tokens |

### How to view it

* **VS Code:** install the *SQLite Viewer* extension, then click `backend/medsecure_dev.db`.
* **GUI:** [DB Browser for SQLite](https://sqlitebrowser.org).
* **Command line:**
  ```powershell
  cd backend
  sqlite3 medsecure_dev.db
  .tables
  .headers on
  .mode column
  SELECT email, role FROM users;
  SELECT seq, action, result FROM audit_logs ORDER BY seq DESC LIMIT 10;
  .quit
  ```

You will not see images or passwords in the database. Images and reports are AES-encrypted files under
`storage/encrypted/`, and passwords are one-way hashes.

---

## 7. AI model

### Dataset

**Chest X-Ray Images (Pneumonia)**, Kermany et al., *Cell* 2018 (Kaggle mirror by Paul Mooney, CC BY 4.0).
5,856 paediatric chest X-rays labelled **NORMAL** / **PNEUMONIA**, stored in `ml/dataset/chest_xray/` (git-ignored).

Download:

```powershell
curl -L -o ml/dataset/chest-xray-pneumonia.zip https://www.kaggle.com/api/v1/datasets/download/paultimothymooney/chest-xray-pneumonia
```

Extract it so that you have `ml/dataset/chest_xray/{train,val,test}/{NORMAL,PNEUMONIA}`. See `ml/dataset/README.md`.

* `train/` + `val/` are merged and re-split **by patient** (no patient in both train and validation, which prevents leakage).
* `test/` is used **only** for the final evaluation.

### Models

| Model | Details |
|---|---|
| Baseline CNN | small custom convolutional network, trained from scratch |
| **DenseNet121** | ImageNet-pretrained (transfer learning); head-only for the first epoch, then fine-tuned |

Input 224×224, data augmentation for training, class-weighted loss (the dataset has more pneumonia images than normal ones),
mixed precision on GPU, best epoch chosen by validation F1.

### Results (independent test set, 624 images, 4 epochs each)

| Metric | CNN | **DenseNet121 (deployed)** |
|---|---|---|
| Accuracy | 88.1 % | **94.7 %** |
| Precision | 88.4 % | **93.9 %** |
| Sensitivity (recall) | 93.3 % | **97.9 %** |
| Specificity | 79.5 % | **89.3 %** |
| F1 | 0.908 | **0.959** |
| AUROC | 0.940 | **0.987** |

### Train / evaluate

```powershell
python ml/training/train.py --arch cnn --epochs 4
python ml/training/train.py --arch densenet --epochs 4
python ml/evaluation/evaluate.py --arch cnn densenet --promote
```

`--promote` copies the best model to `ml/models/best_model.pt` with a `.sha256` checksum and `model_card.json`.

### Secure model loading

At startup the backend checks the model file's **SHA-256** against its checksum and loads it with
`torch.load(weights_only=True)` (no arbitrary code execution from pickles). If the model is missing or the
checksum does not match, it falls back to **DEMO MODE**, where results are clearly labelled "DEMO MODE: NOT A MODEL PREDICTION".

### Explainability

**Grad-CAM** heatmaps show which regions of the X-ray drove the prediction. Heatmaps are encrypted like the images.

---

## 8. Frontend

React single-page app in `frontend/src/`:

| Area | Pages |
|---|---|
| Auth | Login, Register (live password-policy checklist), Forgot / Reset password |
| Patient | Dashboard, New X-ray Analysis, Scan History, Reports |
| Doctor | Dashboard, Patients, Patient detail, Analyses, Reports |
| Admin | Dashboard (model metrics), Users, Permissions, Audit Logs, Security Events |
| Shared | Scan detail (original / Grad-CAM toggle), Security Centre, Verify Report, Profile |

* `services/api.js`: Axios client that attaches the JWT and computes the SHA-256 of files before upload.
* `hooks/useAuth.jsx`: session state and role-based routing.
* Tailwind CSS styling, Recharts for metrics charts, Lucide icons.

---

## 9. Project structure

```
medsecure-ai/
├── backend/
│   ├── app/
│   │   ├── server.py      ← one-command launcher (python app/server.py)
│   │   ├── main.py        FastAPI app, middleware, error handlers
│   │   ├── config.py      settings from .env
│   │   ├── api/           routers
│   │   ├── security/      crypto_aes, crypto_rsa, signatures, hashing, passwords, jwt_tokens, keystore, rbac, rate_limit
│   │   ├── services/      business logic
│   │   ├── ai/            model, preprocess, gradcam, inference
│   │   ├── models/        ORM tables
│   │   ├── schemas/       Pydantic models
│   │   └── database/      session, triggers
│   ├── alembic/           migrations
│   ├── scripts/           generate_keys, generate_dev_cert, seed, reset_demo_passwords, make_sample_images
│   ├── tests/             pytest suite
│   ├── keys/              RSA key pairs (git-ignored)
│   ├── sample_data/       synthetic demo images
│   ├── medsecure_dev.db   SQLite database (git-ignored)
│   └── .env               secrets & config (git-ignored)
├── frontend/              React + Vite + Tailwind
├── ml/
│   ├── dataset/           chest_xray/ (git-ignored)
│   ├── preprocessing/     dataset loading, patient-aware split
│   ├── training/          train.py
│   ├── evaluation/        evaluate.py → output/
│   └── models/            best_model.pt + checksum + model_card.json
├── storage/encrypted/     ciphertext only
├── certs/                 dev TLS certificate
├── documentation/         SECURITY_ARCHITECTURE.md, DATABASE.md, API.md
└── scripts/dev.mjs        runs backend + frontend together
```

---

## 10. Tests

```powershell
cd backend
pytest
```

The suite has 60+ tests. They cover AES-GCM tamper detection (ciphertext, tag, AAD, key, nonce),
RSA-OAEP wrap/unwrap, RSA-PSS (single-byte change, wrong key), Argon2id, JWT (expiry, forged role, `alg=none`), brute-force
lockout, logout revocation, RBAC (cross-patient access, doctor grant/revoke, admin cannot decrypt), ciphertext swapped
between records, a full upload → analyse → sign → verify flow with a tampered PDF, and audit-chain tamper detection.

---

## 11. Demonstration script

1. **Alex** → *New X-ray Analysis* → upload an X-ray (e.g. from `ml/dataset/chest_xray/test/`). SHA-256 is computed in the
   browser and re-checked by the server, then the image is encrypted with AES-256-GCM and its key wrapped with RSA-OAEP.
2. *Run AI analysis* → toggle Original / Grad-CAM → *Generate signed report* → *Download signed PDF*.
3. *Security Centre*: live crypto self-tests and per-file encryption metadata (no secrets shown).
4. *Verify Report*: upload the PDF (valid). Change one byte with a hex editor and upload it again (invalid).
5. Modify a file in `storage/encrypted/xrays/`, then *Verify integrity*: it fails at the AES-GCM stage and analysis is refused.
6. **dr.okafor** → try to open Alex's records (403, logged). **dr.carter** → can review and comment.
7. **admin** → *Audit Logs* → *Verify hash chain*. Edit a row in `audit_logs` with `sqlite3` and verify again: the chain is broken.

---

## 12. Troubleshooting

| Problem | Fix |
|---|---|
| `[Errno 10048] ... bind on address ('127.0.0.1', 8443)` | another server is already running on that port. Close it, or use `python app/server.py --port 8444` |
| Browser warns about the certificate | expected for the self-signed dev certificate. Click *Advanced → Proceed* once for both 8443 and 5173 |
| Login says account locked | wait 15 min or run `python scripts/reset_demo_passwords.py` |
| Forgot demo password | `python scripts/reset_demo_passwords.py` |
| Log says `AI mode: DEMO` | `ml/models/best_model.pt` is missing or its checksum doesn't match. Train and promote a model (section 7), then restart |
| Start from a clean database | stop the server, delete `backend/medsecure_dev.db`, run `python app/server.py`, then `python scripts/reset_demo_passwords.py` |

Further reading: [documentation/SECURITY_ARCHITECTURE.md](documentation/SECURITY_ARCHITECTURE.md),
[documentation/DATABASE.md](documentation/DATABASE.md), [documentation/API.md](documentation/API.md).
