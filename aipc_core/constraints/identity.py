"""Verify the signed identity fixtures shipped with the local simulation."""

import json
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey


def identity_message(platform, account):
    fields = [platform["id"], platform["name"], account["id"], account["name"],
              account["controller"], account.get("model_provider")]
    return json.dumps(["aipc-demo-identity-v1", *fields], separators=(",", ":")).encode()


def verify_identity(platform, account):
    path = Path(__file__).with_name("demo-identities.json")
    try:
        fixtures = json.loads(path.read_text(encoding="utf-8"))
        signature = fixtures["signatures"].get(platform["id"], {}).get(account["id"])
        if signature is None:
            return "unverified"
        key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(fixtures["public_key"]))
        key.verify(bytes.fromhex(signature), identity_message(platform, account))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, InvalidSignature):
        return "invalid"
    return "verified_demo"
