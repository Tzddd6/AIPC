"""Local proof-of-possession for simulation connectors."""

import json
from secrets import token_urlsafe
from time import time

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from ..errors import Problem
from ..validation import digest


def token_digest(token):
    return digest(token.encode("utf-8"))


def message(audience, action, token, payload, issued_at, nonce):
    return json.dumps([audience, action, token_digest(token), payload, issued_at, nonce],
                      ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


class LocalSigner:
    """Signs simulated requests with an ephemeral key kept out of the browser."""

    def __init__(self):
        self._key = Ed25519PrivateKey.generate()

    @property
    def public_key(self):
        return self._key.public_key().public_bytes_raw().hex()

    def sign(self, audience, action, token, payload, *, now=None):
        stamp = int(time() if now is None else now)
        nonce = token_urlsafe(18)
        signature = self._key.sign(message(audience, action, token, payload, stamp, nonce))
        return {"token": token, "proof": {"issued_at": stamp, "nonce": nonce, "signature": signature.hex()}}


class LocalAuthority:
    """Authority interface used by Engine. Tokens are opaque and stored by hash."""

    def issue(self, state, grant, public_key, ttl, now):
        try:
            Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_key))
        except (TypeError, ValueError):
            raise Problem("invalid_request") from None
        if type(ttl) is not int or not 1 <= ttl <= 300:
            raise Problem("invalid_request")
        token = token_urlsafe(32)
        expires = min(now + ttl, grant["expires_at"])
        fingerprint = token_digest(token)
        state["tokens"][fingerprint] = {
            "account_id": grant["account_id"], "grant_id": grant["id"],
            "expires_at": expires, "public_key": public_key,
        }
        return {"token": token, "fingerprint": fingerprint[:12], "expires_at": expires}

    def verify(self, state, audience, action, payload, authorization, now):
        try:
            token = authorization["token"]
            proof = authorization["proof"]
            key = token_digest(token)
            record = state["tokens"][key]
            stamp, nonce = proof["issued_at"], proof["nonce"]
            if (now >= record["expires_at"] or type(stamp) is not int or abs(now - stamp) > 30
                    or not isinstance(nonce, str) or not 12 <= len(nonce) <= 100):
                raise ValueError
            proof_id = f"{key}:{nonce}"
            if proof_id in state["used_proofs"]:
                raise ValueError
            public_key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(record["public_key"]))
            public_key.verify(bytes.fromhex(proof["signature"]), message(audience, action, token, payload, stamp, nonce))
        except (AttributeError, KeyError, TypeError, ValueError, InvalidSignature):
            raise Problem("invalid_token") from None
        state["used_proofs"][proof_id] = min(now + 61, record["expires_at"])
        return record
