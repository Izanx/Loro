"""Uploads a turn can name. Reserving and launching a turn is `RunService`; the turn core, `turn_pipeline` (REV-057)."""

from __future__ import annotations

import os
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, UploadFile

from .. import i18n
from ..config import get_temp_dir
from ..server_shared import (
    ALLOWED_UPLOAD_EXTS,
    IMAGE_UPLOAD_EXTS,
    UPLOAD_PREFIX,
    max_upload_bytes_for,
)
from .context import ServerContext


def register(app: FastAPI, ctx: ServerContext) -> None:
    download_registry = ctx.download_registry

    @app.post("/upload")
    async def upload_files(files: list[UploadFile] = File(...)) -> dict[str, Any]:
        uploaded: list[dict[str, Any]] = []
        tmp_dir = get_temp_dir()
        for f in files:
            orig_name = f.filename or "file.bin"
            ext = Path(orig_name).suffix.lower()
            if ext not in ALLOWED_UPLOAD_EXTS:
                raise HTTPException(
                    status_code=400,
                    detail=i18n.t("File type not accepted in the chat ({}). Use images, PDF or text/code.", ext or i18n.t('no extension')),
                )
            max_bytes = max_upload_bytes_for(ext)
            file_id = f"{uuid.uuid4().hex}{ext}"
            dest = tmp_dir / f"{UPLOAD_PREFIX}{file_id}"
            written = 0
            try:
                # SVR-14: an upload is the owner's file: readable by this user only, as it lies in the shared temporary folder.
                with os.fdopen(os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as out:
                    while chunk := await f.read(1024 * 1024):
                        written += len(chunk)
                        if written > max_bytes:
                            raise HTTPException(
                                status_code=413,
                                detail=i18n.t("The file is over the {} MB limit.", max_bytes // (1024 * 1024)))
                        out.write(chunk)
            except BaseException:
                dest.unlink(missing_ok=True)
                raise
            download_registry[file_id] = dest
            uploaded.append({
                "id": file_id,
                "filename": orig_name,
                "path": str(dest),
                "is_image": ext in IMAGE_UPLOAD_EXTS,
                "url": f"/files/{file_id}",
            })
        return {"images": uploaded, "files": uploaded}
