"""Signed study settings and reviewer keys (spec 003 §6, research R9, contracts/study-file.md).

Ed25519 as in nkreview/license.py. The owner key is made on first use and stays on this computer
(app_support_dir()/keys/owner.pem). A changed study is detected and shown, never prevented."""

from __future__ import annotations

import base64
import datetime as _dt
import json
import secrets
from pathlib import Path

OK, CHANGED, UNSIGNED = "ok", "changed", "unsigned"
OWNER_KEY_ID = "R-OWNR"
# Per computer or per app version, not part of the owner's decisions (research R12).
LOCAL_FIELDS = ("folders", "app_version", "my_key", "review_of", "file")
_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"     # no 0/O, 1/I/L


def keys_dir() -> Path:
    from .paths import app_support_dir
    d = app_support_dir() / "keys"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _owner_private():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    f = keys_dir() / "owner.pem"
    if f.is_file():
        return serialization.load_pem_private_key(f.read_bytes(), None)
    k = Ed25519PrivateKey.generate()
    f.write_bytes(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                  serialization.NoEncryption()))
    try:
        f.chmod(0o600)
    except OSError:
        pass
    return k


def owner_public() -> str:
    from cryptography.hazmat.primitives import serialization
    raw = _owner_private().public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return base64.b64encode(raw).decode("ascii")


def canonical(study: dict) -> bytes:
    d = {k: v for k, v in study.items() if k not in LOCAL_FIELDS}
    d["reviewers"] = [{k: v for k, v in r.items() if k != "issued_at"} for r in d.get("reviewers") or []]
    return json.dumps(d, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _sign(payload: bytes) -> str:
    return base64.b64encode(_owner_private().sign(payload)).decode("ascii")


def _verify(payload: bytes, sig: str, public_b64: str) -> bool:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        Ed25519PublicKey.from_public_bytes(base64.b64decode(public_b64)).verify(base64.b64decode(sig), payload)
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False


def sign_study(study: dict) -> dict:
    return {"key_id": OWNER_KEY_ID, "version": study.get("version", 1), "signature": _sign(canonical(study))}


def verify_study(study: dict, sig: dict | None, public_b64: str | None = None) -> str:
    """ok / changed (not by the owner) / unsigned. `public_b64`: the owner's key (default: this
    computer's, for the owner's own check)."""
    if not sig or not sig.get("signature"):
        return UNSIGNED
    return OK if _verify(canonical(study), sig["signature"], public_b64 or owner_public()) else CHANGED


def _key_payload(k: dict) -> bytes:
    return json.dumps({x: k.get(x) for x in ("key_id", "name", "role", "study", "version")},
                      sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def reviewer_key(name: str, study: str, version: int, taken: set[str] | None = None) -> dict:
    """{key_id R-XXXX, name, role, study, version, issued_at, signature}, signed by the owner."""
    taken = set(taken or ()) | {OWNER_KEY_ID}
    while True:
        kid = "R-" + "".join(secrets.choice(_ALPHABET) for _ in range(4))
        if kid not in taken:
            break
    k = {"key_id": kid, "name": name, "role": "reviewer", "study": study, "version": int(version),
         "issued_at": _dt.date.today().isoformat()}
    k["signature"] = _sign(_key_payload(k))
    return k


def verify_reviewer_key(k: dict, public_b64: str) -> bool:
    return bool(k and k.get("signature")) and _verify(_key_payload(k), k["signature"], public_b64)
