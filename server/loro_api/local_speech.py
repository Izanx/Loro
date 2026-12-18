"""Speech on this machine: dictation with Whisper and a voice that needs no internet.

The library and models are downloaded only when asked, from fixed addresses with fixed checksums.
The audio of a dictation is never written to disk.
"""

from __future__ import annotations

import array
import hashlib
import importlib.util
import io
import logging
import os
import re
import shutil
import stat
import sys
import tarfile
import tempfile
import threading
import time
import urllib.request
import wave
import zipfile
from collections import OrderedDict
from collections.abc import Callable
from contextvars import copy_context
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from . import i18n
from .speech_wheels import Wheel, speech_wheels

logger = logging.getLogger(__name__)

_RELEASES = "https://github.com/k2-fsa/sherpa-onnx/releases/download"
_WINDOW_SECONDS = 28  # Whisper hears at most 30 s at a time
_CUT_SEARCH_SECONDS = 5  # a long dictation is cut at its quietest moment within the last seconds of a window
_THREADS = max(2, min(6, os.cpu_count() or 4))  # more threads than that stop making the voice faster
_TARGET_RMS = 0.13  # about -18 dBFS, where speech is comfortable on a phone speaker
_PEAK_LIMIT = 0.95
_MAX_GAIN = 4.0
_NEWER_CHECK_SECONDS = 6 * 3600
_PITCH_RANGE = (0.7, 1.4)  # the same range as the phone's slider
_CACHED_PHRASES = 64
_CACHED_TEXT_MAX = 120  # only short texts are kept: long ones are never said twice
_MODEL_IDLE_SECONDS = 600
_SILENT_PEAK = 0.01  # quieter than this is silence, where Whisper would invent words


@dataclass(frozen=True)
class Archive:
    folder: str
    url: str
    size: int
    sha256: str
    replaces: tuple[str, ...] = ()  # folders of older versions: they are removed once this one is in place
    optional: bool = False  # an extra: the model works without it, and it is downloaded with the rest


def _archive(release: str, folder: str, size: int, sha256: str, replaces: tuple[str, ...] = (),
             optional: bool = False) -> Archive:
    return Archive(folder, f"{_RELEASES}/{release}/{folder}.tar.bz2", size, sha256, replaces, optional)


_VERSIONED = re.compile(r"^(.*-v)(\d+)_(\d+)$")


def newer_names(folder: str) -> list[str]:
    """Names a newer version of a model could have (`…-v1_0` → `…-v1_1`, `…-v2_0`); none if it is not versioned."""
    found = _VERSIONED.match(folder)
    if not found:
        return []
    prefix, major, minor = found[1], int(found[2]), int(found[3])
    return [f"{prefix}{major}_{minor + 1}", f"{prefix}{major + 1}_0"]


_KOKORO = _archive("tts-models", "kokoro-int8-multi-lang-v1_0", 132353410,
                   "72c347230107ef8a31098ec4d468a605244beef5f1ed00db97efa13518800653")
# Piper voice «davefx» (Spain, medium quality), int8. Its training data is CC0, see THIRD_PARTY_NOTICES.md.
_PIPER_DAVEFX = _archive("tts-models", "vits-piper-es_ES-davefx-medium-int8", 21171632,
                         "8bb8ac1cefb727caec9bd9c6c3185c673c8b42c53bd29bb25d5a7715dac37125", optional=True)
_PIPER_FILES = {"piper-davefx": (_PIPER_DAVEFX, "es_ES-davefx-medium.onnx")}


@dataclass(frozen=True)
class Voice:
    """A voice of the model: its number in the model's table, its language and accent, and the name shown."""

    speaker: int
    accent: str  # what espeak is told: "es", "en-us" or "en-gb"
    name: str
    model: str = "kokoro"  # "kokoro", or the key of a Piper voice in _PIPER_FILES

    @property
    def language(self) -> str:
        return self.accent.split("-")[0]


_SPOKEN_NAMES = {"em_alex": "Álex"}  # the others are the key's second word, capitalised


def _voices(accent: str, label: str, speakers: dict[str, int]) -> dict[str, Voice]:
    return {
        key: Voice(number, accent, f"{_SPOKEN_NAMES.get(key, key.split('_')[1].capitalize())} ({label})")
        for key, number in speakers.items()
    }


# Kokoro v1.0 numbers its speakers; the order is fixed by the model (its metadata lists the same names).
VOICES = {
    "davefx": Voice(0, "es", "DaveFX (ES)", "piper-davefx"),  # the first one: the nicest and the fastest
    **_voices("es", "ES", {"ef_dora": 28, "em_alex": 29, "em_santa": 53}),
    **_voices("en-us", "US", {
        "af_alloy": 0, "af_aoede": 1, "af_bella": 2, "af_heart": 3, "af_jessica": 4, "af_kore": 5, "af_nicole": 6,
        "af_nova": 7, "af_river": 8, "af_sarah": 9, "af_sky": 10, "am_adam": 11, "am_echo": 12, "am_eric": 13,
        "am_fenrir": 14, "am_liam": 15, "am_michael": 16, "am_onyx": 17, "am_puck": 18, "am_santa": 19}),
    **_voices("en-gb", "UK", {
        "bf_alice": 20, "bf_emma": 21, "bf_isabella": 22, "bf_lily": 23,
        "bm_daniel": 24, "bm_fable": 25, "bm_george": 26, "bm_lewis": 27}),
}
DEFAULT_VOICE = {"es": "davefx", "en": "af_heart"}
FALLBACK_VOICE = {"es": "ef_dora", "en": "af_heart"}  # when the default one is an extra that is not downloaded

MODELS: dict[str, tuple[Archive, ...]] = {
    "dictation": (_archive("asr-models", "sherpa-onnx-whisper-turbo", 563790207,
                           "b11acbbcd660b44a8e0df33724feb5aaa709cf65668f2823d59f656312544f22"),),
    "voice": (_KOKORO, _PIPER_DAVEFX),
}


class SpeechUnavailableError(RuntimeError):
    """The model is not downloaded, or this installation lacks the speech library."""


def library_available() -> bool:
    return importlib.util.find_spec("sherpa_onnx") is not None


class _NoWheelRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl) -> None:
        # PyPI's pinned file URLs already point at the final download host.
        return None


def _extract_wheel(packed: Path, destination: Path) -> None:
    with zipfile.ZipFile(packed) as wheel:
        for member in wheel.infolist():
            name = member.filename
            path = PurePosixPath(name)
            if (path.is_absolute() or any(not part.rstrip(" .") for part in path.parts)
                    or "\\" in name or ":" in name
                    or stat.S_ISLNK(member.external_attr >> 16)):
                raise ValueError(i18n.t("The speech library archive contains an unsafe path"))
        wheel.extractall(destination)


def read_wav(data: bytes) -> tuple[int, list[float]]:
    """Sample rate and the first channel of a 16-bit PCM WAV, as numbers between -1 and 1."""
    try:
        with wave.open(io.BytesIO(data)) as wav:
            if wav.getsampwidth() != 2:
                raise ValueError("not 16-bit audio")
            rate, channels = wav.getframerate(), wav.getnchannels()
            if not 8000 <= rate <= 192000:
                raise ValueError("unusual sample rate")
            frames = wav.readframes(wav.getnframes())
    except (wave.Error, EOFError) as error:
        raise ValueError(str(error)) from error
    samples = array.array("h")
    samples.frombytes(frames[: len(frames) - len(frames) % 2])
    return rate, [value / 32768.0 for value in samples[::channels]]


def windows(samples: list[float], rate: int) -> list[list[float]]:
    """The audio in pieces Whisper can take, cut where there is least sound."""
    limit, search, step = rate * _WINDOW_SECONDS, rate * _CUT_SEARCH_SECONDS, max(1, rate // 10)
    pieces, start = [], 0
    while len(samples) - start > limit:
        end = start + limit
        cut = min(range(end - search, end - step + 1, step),
                  key=lambda at: sum(abs(value) for value in samples[at:at + step]))
        pieces.append(samples[start:cut + step // 2])
        start = cut + step // 2
    pieces.append(samples[start:])
    return pieces


def shift_pitch(samples: list[float], factor: float) -> list[float]:
    """Plays the voice `factor` times faster (higher) by resampling: it also gets shorter, which `speak` makes up for."""
    if not samples or abs(factor - 1.0) < 1e-3:
        return samples
    count = int(len(samples) / factor)
    last = len(samples) - 1
    out = []
    for i in range(count):
        position = i * factor
        low = int(position)
        high = min(low + 1, last)
        out.append(samples[low] + (samples[high] - samples[low]) * (position - low))
    return out


def louder(samples: list[float]) -> list[float]:
    """Brings a voice up to a normal speaking level: Kokoro comes out about 8 dB below other voices."""
    if not samples:
        return samples
    peak = max(abs(value) for value in samples)
    rms = (sum(value * value for value in samples) / len(samples)) ** 0.5
    if peak < 1e-4 or rms < 1e-5:
        return samples
    gain = min(_TARGET_RMS / rms, _PEAK_LIMIT / peak, _MAX_GAIN)
    return [value * gain for value in samples]


def write_wav(samples: list[float], rate: int) -> bytes:
    pcm = array.array("h", (int(max(-1.0, min(1.0, value)) * 32767) for value in samples))
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(pcm.tobytes())
    return out.getvalue()


class LocalSpeech:
    def __init__(self, folder: Path, opener: Callable[[str], Any] | None = None) -> None:
        self.folder = folder
        self._open = opener or (lambda url: urllib.request.urlopen(url, timeout=60))
        wheel_opener = urllib.request.build_opener(_NoWheelRedirects())
        self._open_wheel = opener or (lambda url: wheel_opener.open(url, timeout=60))
        self._probe = opener or (lambda url: urllib.request.urlopen(url, timeout=8))
        self._newer: tuple[float, dict[str, str]] | None = None
        self._said: OrderedDict[tuple[str, str, int, float, float], bytes] = OrderedDict()
        self._lock = threading.Lock()  # the models are not made for two callers at once
        self._library_lock = threading.Lock()  # voice and dictation share one library installation
        self._library_download: dict[str, Any] = {}
        self._downloads: dict[str, dict[str, Any]] = {}
        self._recognizers: dict[str, Any] = {}
        self._voices: dict[str, Any] = {}
        self._last_dictation = 0.0
        self._last_voice = 0.0
        self._forget_old_voices()

    def _forget_old_voices(self) -> None:
        """The first voices (Piper, other than the ones offered now) were replaced by Kokoro: their files are of no use."""
        current = {archive.folder for archives in MODELS.values() for archive in archives}
        for old in self.folder.glob("vits-piper-*") if self.folder.is_dir() else ():
            if old.name not in current:
                shutil.rmtree(old, ignore_errors=True)

    # ----- Models -----

    def installed(self, name: str) -> bool:
        return all((self.folder / archive.folder).is_dir() for archive in MODELS[name] if not archive.optional)

    def complete(self, name: str) -> bool:
        """Installed, extras included."""
        return all((self.folder / archive.folder).is_dir() for archive in MODELS[name])

    def voice_available(self, voice: Voice) -> bool:
        """Whether a voice can be used now: those of the main model, or a Piper voice whose folder is there."""
        if voice.model == "kokoro":
            return True
        return (self.folder / _PIPER_FILES[voice.model][0].folder).is_dir()

    def library_available(self) -> bool:
        if library_available():
            return True
        lib = self.folder / "lib"
        wheels = speech_wheels()
        if not wheels:
            return False
        try:
            installed = (lib / ".loro-wheels").read_text(encoding="utf-8").splitlines()
        except OSError:
            return False
        if installed != [wheel.filename for wheel in wheels]:
            return False
        path = str(lib.resolve())
        if path not in sys.path:
            sys.path.append(path)
            importlib.invalidate_caches()
        return library_available()

    def can_download(self) -> bool:
        return self.library_available() or bool(speech_wheels())

    def status(self) -> dict[str, Any]:
        ready = self.library_available()
        wheels = () if ready else speech_wheels()
        download = self._library_download
        library = {
            "missing": not ready,
            "size": sum(wheel.size for wheel in wheels),
            "downloading": bool(download.get("running")),
            "received": int(download.get("received", 0)) if not ready else 0,
            "error": str(download.get("error", "")),
            "reason": (
                i18n.t("No speech library wheel is available for this platform and Python version")
                if not ready and not wheels else ""
            ),
        }
        models = {}
        for name, archives in MODELS.items():
            download = self._downloads.get(name, {})
            models[name] = {
                "installed": ready and self.installed(name),
                "complete": ready and self.complete(name),  # false when an extra that came later is missing
                "size": sum(archive.size for archive in archives),
                "downloading": bool(download.get("running")),
                "received": int(download.get("received", 0)),
                "error": str(download.get("error", "")),
            }
        # Existing clients use available to decide whether to offer a download.
        return {"available": ready or bool(wheels), "library": library, "models": models}

    def outdated(self, name: str) -> bool:
        """An older version is on disk and the current one is not: downloading it is an update."""
        if self.installed(name):
            return not self.complete(name)  # an extra voice that came after the model: downloading it is an update
        return any((self.folder / old).is_dir() for archive in MODELS[name] for old in archive.replaces)

    def newer_published(self, now: float | None = None) -> dict[str, str]:
        """Models whose newer version already exists upstream (checked at most every 6 hours; failures say nothing)."""
        moment = time.time() if now is None else now
        if self._newer is not None and moment - self._newer[0] < _NEWER_CHECK_SECONDS:
            return self._newer[1]
        found: dict[str, str] = {}
        for name, archives in MODELS.items():
            archive = [item for item in archives if not item.optional][-1]  # an extra has no versions to look for
            for candidate in newer_names(archive.folder):
                try:
                    with self._probe(archive.url.replace(archive.folder, candidate)):
                        found[name] = candidate
                        break
                except OSError:  # not published, or no network
                    continue
        self._newer = (moment, found)
        return found

    def updates(self, now: float | None = None) -> list[dict[str, Any]]:
        newer = self.newer_published(now)
        return [{"id": name, **info, "outdated": self.outdated(name), "newer": newer.get(name, "")}
                for name, info in self.status()["models"].items()]

    def start_download(self, name: str) -> bool:
        """Downloads in the background; False when it is already there or on its way."""
        with self._lock:
            if (self._downloads.get(name, {}).get("running")
                    or (self.complete(name) and self.library_available())):
                return False
            self._downloads[name] = {"running": True, "received": 0, "error": ""}
        threading.Thread(target=copy_context().run, args=(self.download, name), daemon=True).start()
        return True

    def download(self, name: str) -> None:
        state = self._downloads.setdefault(name, {"running": True, "received": 0, "error": ""})
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            self._ensure_library()
            for archive in MODELS[name]:
                if not (self.folder / archive.folder).is_dir():
                    self._install_model(archive, state)
                for old in archive.replaces:  # the new version works: the old one is no longer needed
                    shutil.rmtree(self.folder / old, ignore_errors=True)
        except Exception as error:  # noqa: BLE001 - SVR-03: a cut chunked answer (IncompleteRead) is not an OSError; the person must see why
            logger.warning("Speech model %s could not be downloaded: %s", name, error)
            state["error"] = str(error)
        finally:
            state["running"] = False

    def _ensure_library(self) -> None:
        with self._library_lock:
            if self.library_available():
                return
            wheels = speech_wheels()
            if not wheels:
                raise SpeechUnavailableError(
                    i18n.t("No speech library wheel is available for this platform and Python version"),
                )
            state = self._library_download = {"running": True, "received": 0, "error": ""}
            try:
                self._install_library(wheels, state)
            except Exception as error:
                state["error"] = str(error)
                raise
            finally:
                state["running"] = False

    def _install_library(self, wheels: tuple[Wheel, ...], state: dict[str, Any]) -> None:
        lib = self.folder / "lib"
        with tempfile.TemporaryDirectory(dir=self.folder) as work:
            staged = Path(work) / "lib"
            for wheel in wheels:
                packed = Path(work) / wheel.filename
                self._fetch(wheel, packed, state, self._open_wheel)
                _extract_wheel(packed, staged)
            (staged / ".loro-wheels").write_text(
                "\n".join(wheel.filename for wheel in wheels), encoding="utf-8",
            )
            # Keep the old wheels until both new wheels have been verified and extracted.
            previous = Path(work) / "previous"
            if lib.exists():
                lib.rename(previous)
            try:
                staged.rename(lib)
            except OSError:
                if previous.exists():
                    previous.rename(lib)
                raise
        self.library_available()  # add the completed installation to sys.path

    def _install_model(self, archive: Archive, state: dict[str, Any]) -> None:
        with tempfile.TemporaryDirectory(dir=self.folder) as work:
            packed = Path(work) / "model.tar.bz2"
            self._fetch(archive, packed, state, self._open)
            with tarfile.open(packed) as tar:
                tar.extractall(work, filter="data")
            (Path(work) / archive.folder).rename(self.folder / archive.folder)

    def _fetch(
        self, archive: Archive | Wheel, packed: Path, state: dict[str, Any], opener: Callable[[str], Any],
    ) -> None:
        digest = hashlib.sha256()
        with opener(archive.url) as response, packed.open("wb") as out:
            got = 0
            while chunk := response.read(1 << 20):
                got += len(chunk)
                if archive.size and got > archive.size * 1.05:  # SVR-03: far more than announced is not this file
                    raise ValueError("The download is bigger than expected")
                out.write(chunk)
                digest.update(chunk)
                state["received"] += len(chunk)
        if digest.hexdigest() != archive.sha256:
            raise ValueError("The downloaded file is not the expected one")

    def remove(self, name: str) -> None:
        with self._lock:
            self._recognizers.clear()
            self._voices.clear()
            self._downloads.pop(name, None)
            for archive in MODELS[name]:
                shutil.rmtree(self.folder / archive.folder, ignore_errors=True)

    def _require(self, name: str) -> None:
        if not self.library_available() or not self.installed(name):
            raise SpeechUnavailableError(name)

    def unload_idle(self) -> None:
        """Drop native model references after inactivity, without interrupting inference."""
        if not self._lock.acquire(blocking=False):
            return
        try:
            now = time.monotonic()
            if now - self._last_dictation >= _MODEL_IDLE_SECONDS:
                self._recognizers.clear()
            if now - self._last_voice >= _MODEL_IDLE_SECONDS:
                self._voices.clear()
        finally:
            self._lock.release()

    # ----- Dictation and voice -----

    def transcribe(self, wav: bytes, language: str) -> str:
        self._require("dictation")
        rate, samples = read_wav(wav)
        if not samples or max(map(abs, samples)) < _SILENT_PEAK:
            return ""
        with self._lock:
            recognizer = self._recognizers.get(language) or self._load_recognizer(language)
            heard = []
            for piece in windows(samples, rate):
                stream = recognizer.create_stream()
                stream.accept_waveform(rate, piece)
                recognizer.decode_stream(stream)
                heard.append(stream.result.text.strip())
            self._last_dictation = time.monotonic()
        return " ".join(text for text in heard if text)

    def _load_recognizer(self, language: str) -> Any:
        import sherpa_onnx

        base = self.folder / MODELS["dictation"][0].folder
        self._recognizers.clear()  # one language in memory at a time: each takes about a gigabyte
        self._recognizers[language] = sherpa_onnx.OfflineRecognizer.from_whisper(
            encoder=str(base / "turbo-encoder.int8.onnx"), decoder=str(base / "turbo-decoder.int8.onnx"),
            tokens=str(base / "turbo-tokens.txt"), language=language, task="transcribe", num_threads=8)
        return self._recognizers[language]

    def speak(self, text: str, language: str, speed: float = 1.0, voice: str = "", pitch: float = 1.0) -> bytes:
        self._require("voice")
        language = language if language in DEFAULT_VOICE else "en"
        # A voice of another language would read the text with the wrong accent: use the language's own.
        chosen = VOICES.get(voice)
        if chosen is None or chosen.language != language:
            chosen = VOICES[DEFAULT_VOICE[language]]
        if not self.voice_available(chosen):  # an extra voice that is not downloaded: the main model's one
            chosen = VOICES[FALLBACK_VOICE[language]]
        with self._lock:
            pitch = max(_PITCH_RANGE[0], min(_PITCH_RANGE[1], pitch))
            key = (text, chosen.model, chosen.speaker, round(speed, 2), round(pitch, 2))
            if (heard := self._said.get(key)) is not None:
                self._last_voice = time.monotonic()
                self._said.move_to_end(key)
                return heard
            slot = chosen.accent if chosen.model == "kokoro" else chosen.model
            model = self._voices.get(slot) or self._load_voice(chosen)
            # A higher voice is the same recording played faster: it is asked slower so the duration stays the same.
            audio = model.generate(text, sid=chosen.speaker, speed=max(0.4, min(2.5, speed / pitch)))
            self._last_voice = time.monotonic()
            if not len(audio.samples):
                raise SpeechUnavailableError("voice")
            wav = write_wav(louder(shift_pitch(list(audio.samples), pitch)), audio.sample_rate)
            if len(text) <= _CACHED_TEXT_MAX:  # short notices come back all the time: say them once
                self._said[key] = wav
                while len(self._said) > _CACHED_PHRASES:
                    self._said.popitem(last=False)
            return wav

    def warm_up(self, language: str) -> None:
        """Loads the voice and says one word, so the first real answer does not pay for it."""
        if not self.installed("voice") or not self.library_available():
            return
        try:
            self.speak("Ok", language)
        except Exception:  # a failed warm-up only means the first answer is slower
            logger.warning("Could not warm up the local voice", exc_info=True)

    def warm_up_dictation(self, language: str) -> None:
        """Loads Whisper and decodes one second of quiet noise, so the first dictation does not pay for the model
        (the first real one took about 2.7 s against 1 s afterwards)."""
        if not self.installed("dictation") or not self.library_available():
            return
        try:
            with self._lock:
                recognizer = self._recognizers.get(language) or self._load_recognizer(language)
                stream = recognizer.create_stream()
                stream.accept_waveform(16000, [0.001 * ((i * 7919) % 13 - 6) for i in range(16000)])
                recognizer.decode_stream(stream)
                self._last_dictation = time.monotonic()
        except Exception:  # a failed warm-up only means the first dictation is slower
            logger.warning("Could not warm up the dictation model", exc_info=True)

    def _load_voice(self, voice: Voice) -> Any:
        import sherpa_onnx

        if voice.model != "kokoro":
            archive, onnx = _PIPER_FILES[voice.model]
            base = self.folder / archive.folder
            piper = sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(
                vits=sherpa_onnx.OfflineTtsVitsModelConfig(
                    model=str(base / onnx), tokens=str(base / "tokens.txt"), data_dir=str(base / "espeak-ng-data")),
                num_threads=_THREADS))
            self._voices[voice.model] = sherpa_onnx.OfflineTts(piper)
            return self._voices[voice.model]
        accent = voice.accent
        base = self.folder / _KOKORO.folder
        config = sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(
            kokoro=sherpa_onnx.OfflineTtsKokoroModelConfig(
                model=str(base / "model.int8.onnx"), voices=str(base / "voices.bin"), tokens=str(base / "tokens.txt"),
                data_dir=str(base / "espeak-ng-data"), dict_dir=str(base / "dict"),
                lexicon=f"{base / ('lexicon-gb-en.txt' if accent == 'en-gb' else 'lexicon-us-en.txt')},{base / 'lexicon-zh.txt'}",
                lang=accent),
            num_threads=_THREADS))
        self._voices[accent] = sherpa_onnx.OfflineTts(config)
        return self._voices[accent]
