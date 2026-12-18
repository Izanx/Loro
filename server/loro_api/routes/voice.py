"""Health, the voice (speaking and dictation on this machine) and downloading the files an agent offers."""

from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import edge_tts
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response, StreamingResponse

from .. import i18n, project_secrets
from ..config import get_temp_dir
from ..handoff import redact_secrets
from ..local_speech import MODELS as SPEECH_MODELS
from ..local_speech import VOICES, SpeechUnavailableError
from ..protected_paths import is_protected
from ..schemas import TtsRequest
from ..server_shared import MAX_CHAT_UPLOAD_BYTES, UPLOAD_PREFIX, logger
from .context import ServerContext

# Microsoft's online voices; like the local ones, only those of the language in use are offered (REV-014).
ONLINE_VOICES = [
    {"id": "es-ES-AlvaroNeural", "name": "Álvaro (ES)"},
    {"id": "es-ES-ElviraNeural", "name": "Elvira (ES)"},
    {"id": "es-ES-XimenaNeural", "name": "Ximena (ES)"},
    {"id": "es-MX-DaliaNeural", "name": "Dalia (MX)"},
    {"id": "es-MX-JorgeNeural", "name": "Jorge (MX)"},
    {"id": "en-US-AndrewNeural", "name": "Andrew (US)"},
    {"id": "en-US-AvaNeural", "name": "Ava (US)"},
    {"id": "en-GB-RyanNeural", "name": "Ryan (GB)"},
    {"id": "en-GB-SoniaNeural", "name": "Sonia (GB)"},
]


def register(app: FastAPI, ctx: ServerContext) -> None:
    cfg_mgr = ctx.cfg_mgr
    download_registry = ctx.download_registry
    local_speech = ctx.local_speech

    # ------------------------------------------------------------------
    # Standard Loro Mobile API (100% compatible)
    # ------------------------------------------------------------------
    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": "loro-api"}

    @app.get("/tts/voices")
    async def tts_voices() -> dict[str, Any]:
        # Only the voices of the language in use: a voice of another one would read it with the wrong accent.
        local = [{"id": f"local:{key}", "name": f"{voice.name} · {i18n.t('on the Mac')}"}
                 for key, voice in VOICES.items()
                 if voice.language == i18n.language() and local_speech.voice_available(voice)]
        online = [v for v in ONLINE_VOICES if v["id"].split("-")[0] == i18n.language()]
        return {"voices": (local if local_speech.installed("voice") and local_speech.library_available() else []) + online}

    # The local voice makes one thing at a time. Those waiting go in the order they came and, when a client has gone
    # (the phone stopped speaking, a new turn began), they are dropped instead of being made for nobody.
    tts_gate = asyncio.Semaphore(1)

    @app.post("/tts")
    async def synthesize_tts(req: TtsRequest, request: Request) -> Response:
        clean = req.text.strip()
        if not clean:
            raise HTTPException(status_code=400, detail="Empty text")
        # The text may leave the machine for Microsoft's voices: keys and tokens never go with it (VOZ-04).
        clean, _ = redact_secrets(clean, known_secrets=project_secrets.known_with(cfg_mgr.config.api_token))
        wanted = req.voice.strip() or "es-ES-AlvaroNeural"
        # REV-013: the online voices send the text to Microsoft; only when the owner turned them on at the computer.
        if not wanted.startswith("local") and cfg_mgr.config.allow_cloud_voice:
            comm = edge_tts.Communicate(
                clean[:1800], voice=wanted, rate=req.rate.strip() or "+10%", pitch=req.pitch.strip() or "+0Hz")
            stream = comm.stream()

            async def next_audio() -> bytes:
                async for chunk in stream:
                    if chunk.get("type") == "audio" and chunk.get("data"):
                        return chunk["data"]
                return b""

            try:
                # The first piece is awaited before answering, so a failure can still fall back to the local voice.
                first = await next_audio()
            except Exception as error:  # edge_tts raises its own and the network's errors alike
                logger.warning("Online voice failed: %s", error)
                first = b""
            if first:
                async def audio_gen() -> AsyncIterator[bytes]:
                    yield first
                    while data := await next_audio():
                        yield data

                return StreamingResponse(audio_gen(), media_type="audio/mpeg")
        match = re.fullmatch(r"([+-]\d{1,3})%", req.rate.strip() or "+10%")
        speed = max(0.5, min(2.0, 1 + int(match[1]) / 100)) if match else 1.0
        try:
            local_voice = wanted.partition(":")[2] if wanted.startswith("local") else ""
            # The apps ask for pitch as Edge does ("+10Hz"); the phone's slider is 1 + Hz / 50.
            shift = re.fullmatch(r"([+-]\d{1,3})Hz", req.pitch.strip())
            pitch = 1 + int(shift[1]) / 50 if shift else 1.0
            async with tts_gate:
                if await request.is_disconnected():
                    return Response(status_code=499)
                audio = await asyncio.to_thread(local_speech.speak, clean[:1800], i18n.language(), speed, local_voice, pitch)
        except SpeechUnavailableError:
            raise HTTPException(status_code=502, detail="The voice is not available: no internet and the local voice is not downloaded") from None
        return Response(content=audio, media_type="audio/wav")

    # ----- Speech on this machine (VOZ-02, VOZ-09) -----

    @app.get("/speech")
    async def speech_status() -> dict[str, Any]:
        return await asyncio.to_thread(local_speech.status)

    @app.post("/speech/models/{name}")
    async def download_speech_model(name: str) -> dict[str, Any]:
        if name not in SPEECH_MODELS:
            raise HTTPException(status_code=404, detail="Unknown speech model")
        if not local_speech.can_download():
            raise HTTPException(status_code=409, detail="This installation cannot run speech models")
        await asyncio.to_thread(local_speech.start_download, name)
        return await asyncio.to_thread(local_speech.status)

    @app.delete("/speech/models/{name}")
    async def remove_speech_model(name: str) -> dict[str, Any]:
        if name not in SPEECH_MODELS:
            raise HTTPException(status_code=404, detail="Unknown speech model")
        if local_speech.status()["models"][name]["downloading"]:
            raise HTTPException(status_code=409, detail="Wait for the download to finish")
        await asyncio.to_thread(local_speech.remove, name)
        return await asyncio.to_thread(local_speech.status)

    @app.post("/speech/transcribe")
    async def transcribe(request: Request) -> dict[str, str]:
        audio = bytearray()
        async for chunk in request.stream():
            audio.extend(chunk)
            if len(audio) > MAX_CHAT_UPLOAD_BYTES:
                raise HTTPException(status_code=413, detail="The recording is too long")
        try:
            text = await asyncio.to_thread(local_speech.transcribe, bytes(audio), i18n.language())
        except SpeechUnavailableError:
            raise HTTPException(status_code=409, detail="The dictation model is not downloaded") from None
        except ValueError:
            raise HTTPException(status_code=400, detail="That is not a WAV recording") from None
        return {"text": text}

    @app.get("/files/{file_id}")
    async def download_registered_file(file_id: str) -> FileResponse:
        fp = download_registry.get(file_id)
        if fp is None or not fp.is_file():
            safe_id = Path(file_id).name
            candidate = get_temp_dir() / f"{UPLOAD_PREFIX}{safe_id}"
            if candidate.is_file():
                fp = candidate
        if fp is None or not fp.is_file():
            raise HTTPException(status_code=404, detail="File not found")
        if is_protected(fp):  # a path registered earlier may have become a link to a protected file
            raise HTTPException(status_code=404, detail="File not found")
        return FileResponse(path=str(fp), filename=fp.name)
