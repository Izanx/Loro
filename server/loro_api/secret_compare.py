"""Constant-time comparison of secrets that arrive from the network."""

from __future__ import annotations

import hmac


def same_secret(known: str, given: str) -> bool:
    """`known == given` in constant time, for any text.

    `hmac.compare_digest` raises `TypeError` for a `str` that is not ASCII, and a header can carry latin-1
    (`Authorization: Bearer é`): that would be a 500 outside the failure counter instead of a plain mismatch.
    """
    return hmac.compare_digest(known.encode("utf-8", "surrogatepass"), given.encode("utf-8", "surrogatepass"))
