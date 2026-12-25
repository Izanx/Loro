"""JSON answers sent compressed to the clients that accept it."""

from __future__ import annotations

import gzip
import json
from typing import Any

from fastapi import Response
from fastapi.encoders import jsonable_encoder

LEVEL = 5  # beyond it, slower for almost nothing


def accepts_gzip(header: str) -> bool:
    """Whether an `Accept-Encoding` header takes gzip (`gzip;q=0` refuses it)."""
    for part in header.lower().split(","):
        name, _, params = part.partition(";")
        if name.strip() == "gzip":
            quality = params.replace(" ", "").removeprefix("q=")
            return not quality or quality.strip("0.") != ""
    return False


def gzip_json(content: Any) -> Response:
    body = json.dumps(content, ensure_ascii=False, separators=(",", ":"), default=jsonable_encoder).encode("utf-8", "replace")
    return Response(
        gzip.compress(body, LEVEL), media_type="application/json",
        headers={"Content-Encoding": "gzip", "Vary": "Accept-Encoding"},
    )
