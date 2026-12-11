"""Compatibility imports for the original proof-of-possession entry point."""

from .constraints.auth import LocalAuthority, LocalSigner, message, token_digest

__all__ = ["LocalAuthority", "LocalSigner", "message", "token_digest"]
