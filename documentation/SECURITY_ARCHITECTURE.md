# MedSecure AI: Security Architecture

## 1. Security goals and the controls that provide them

| Goal | Controls |
|---|---|
| **Confidentiality** | AES-256-GCM encryption at rest (images, Grad-CAM heatmaps, PDF reports); RSA-OAEP key wrapping; TLS in transit; RBAC plus record-level authorization; admins cannot decrypt medical data |
| **Integrity** | GCM authentication tag; SHA-256 reference hash protected by an RSA-PSS signature; AAD binding ciphertext to its record; model weights checked against SHA-256 before loading |
| **Authentication** | Argon2id password hashes; JWT with `exp`/`iat`/`iss`/`jti`; explicit algorithm allow-list (blocks `alg=none`) |
| **Authorization** | `require_roles` dependency on every protected route; ownership / permission checks in `access_service` |
| **Non-repudiation** | RSA-PSS signatures on reports with a dedicated signing key; signer fingerprint and timestamp recorded; detached `.sig.json` for offline verification |
| **Accountability** | Hash-chained append-only audit log with DB triggers; security events table |
| **Availability / abuse resistance** | Login rate limiting, account lockout, upload size limit, decompression-bomb guard |

## 2. Key management

```
backend/keys/
  encryption_private.pem   PKCS#8, encrypted with KEY_PASSPHRASE (BestAvailableEncryption)  ─┐ RSA-OAEP
  encryption_public.pem                                                                       ─┘ key wrapping
  signing_private.pem      PKCS#8, encrypted with KEY_PASSPHRASE                              ─┐ RSA-PSS
  signing_public.pem                                                                          ─┘ signatures
```

* Two **separate** RSA-3072 key pairs (key separation). `KeyStore.load` refuses to run if they are identical.
* `KEY_PASSPHRASE` and `JWT_SECRET` come from the environment (`backend/.env`, git-ignored). The app refuses placeholder values.
* The database stores only **wrapped** AES keys and **public** key fingerprints (SHA-256 of the SubjectPublicKeyInfo).
* Per-file AES keys exist only in memory during a single encrypt/decrypt call.
* Production recommendation: move the private keys into an HSM or cloud KMS. The `KeyStore` interface is the only code that would change.

## 3. Upload and storage flow

```
Browser                          FastAPI                                        Disk / DB
───────                          ───────                                        ─────────
SHA-256(file) ──TLS──► upload ──► re-hash, compare with browser hash (transfer integrity)
                                  validate: magic bytes, decode, size, dims, contrast, blur
                                  re-encode → canonical PNG (strips EXIF/metadata)
                                  ref = SHA-256(png)
                                  sig = RSA-PSS_sign(SHA-256("xray-hash|id|patient|ref"))  ─► encryption_metadata
                                  K, N = random 256-bit key, 96-bit nonce
                                  C = AES-256-GCM(K, N, png, AAD="medsecure:xray:id:patient") ─► storage/encrypted/xrays/id.bin
                                  W = RSA-OAEP(pub_enc, K);  discard K                        ─► encryption_metadata (W, N, AAD, ref, sig)
```

## 4. Retrieval / analysis flow (controlled decryption)

1. Authorization: patient owner, or a doctor with an **active** permission. Admins are denied clinical access.
2. Verify the RSA-PSS signature over the stored reference hash. This detects modification of the hash in the DB.
3. Unwrap K with the RSA-OAEP private key.
4. AES-GCM decrypt with the AAD. This detects ciphertext or tag tampering and ciphertext swapped from another record.
5. Re-hash the plaintext and compare it with the reference in constant time.
6. Any failure: the image is **not** released or analysed, an `INTEGRITY_FAILURE` security event is raised and the audit log records it.
7. The plaintext lives only in memory. It is passed to the model, and the Grad-CAM heatmap is itself encrypted (steps 3–4) before storage.

## 5. Report signing

```
pdf      = ReportLab(report id, pseudonym, images, prediction, image hash, signer fingerprint, timestamp, disclaimer)
digest   = SHA-256(pdf)
sigma    = RSA-PSS_sign(priv_sign, digest)          (Prehashed SHA-256, MGF1-SHA256, max salt)
self-check verify(sigma) → store sigma, digest, key fingerprint, public PEM, signer, time  (digital_signatures)
pdf stored AES-256-GCM encrypted (AAD = report id + patient id)
```

* **Download**: decrypt → re-verify the signature → stream. A report whose signature doesn't verify is never released.
* **Verify upload**: the report ID is read from the PDF metadata, the uploaded bytes are hashed and `sigma` is checked.
  Any changed byte → invalid.
* **Offline**: `.sig.json` contains the signature, public key and an OpenSSL command line.

## 6. Authentication details

* Argon2id: m = 64 MiB, t = 3, p = 4, 16-byte salt. The hash is upgraded at login when parameters change.
* Unknown e-mails still run a dummy Argon2 verification (timing equalization), and every failure returns the same generic error message.
* Lockout: 5 failures → 15 min lock (DB-backed) + `BRUTE_FORCE_LOCKOUT` security event.
* Rate limit: sliding window per (IP, e-mail) and per IP.
* JWT: HS256 only, 30 min expiry, `jti` revocation list on logout. Tokens are invalidated when the password changes and
  rejected when the user's role changes or the account is disabled.
* Password reset: 256-bit single-use token, stored only as SHA-256, valid 15 minutes.

## 7. Audit log integrity

`entry_hash = SHA-256(prev_hash | canonical_json(event_id, user, role, type, result, record, ip, details, timestamp))`

* Writers serialize with `pg_advisory_xact_lock`, so the chain stays linear.
* `verify-chain` recomputes every link and reports the first broken sequence number.
* PostgreSQL trigger `audit_logs_no_update_delete` and `audit_logs_no_truncate` raise an exception on modification.
* Entries contain identifiers and event metadata only. They never contain predictions, images or names.

## 8. Threat model (summary)

| Threat | Mitigation |
|---|---|
| Stolen disk / storage bucket | Only ciphertext on disk; keys are wrapped; private keys are passphrase-encrypted |
| DB dump | No plaintext passwords (Argon2id), no plaintext AES keys, no private keys; data hashes are signed |
| Tampering with stored image | GCM tag + signed SHA-256 reference; analysis refused |
| Swapping ciphertext between patients | AAD binds the ciphertext to record and patient; the hash signature is bound to the record |
| Forged or modified report | RSA-PSS signature over the full PDF digest |
| Credential stuffing / brute force | Rate limiting, lockout, generic errors, Argon2id cost |
| Token theft / replay | Short expiry, revocation on logout, TLS, tokens never put in URLs |
| JWT algorithm confusion | Explicit `algorithms=["HS256"]`, required claims |
| Horizontal privilege escalation | Server-side ownership/permission check on every record access (tested) |
| Insider admin snooping | Admin role cannot decrypt images/reports (least privilege) |
| Audit log tampering | Hash chain + DB triggers |
| Malicious model file (pickle RCE) | SHA-256 check + `torch.load(weights_only=True)` |
| Malicious upload | Magic-byte check, Pillow decode, pixel limit, re-encoding |

## 9. Known limitations (academic scope)

* Self-signed TLS certificates in development; use a real CA certificate and a reverse proxy in production.
* The in-memory rate limiter is per process. Use Redis for multi-worker deployments.
* Server-held encryption key: the backend is the "controlled environment" that may decrypt. Per-clinician end-to-end
  encryption would need client-side key management.
* JWT stored in `sessionStorage`. An HttpOnly cookie with CSRF protection is an alternative trade-off.
