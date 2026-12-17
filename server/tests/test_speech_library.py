"""On-demand local speech library installation, with no network or native binaries."""

import hashlib
import io
import sys
import tempfile
import unittest
import zipfile
from importlib.machinery import PathFinder
from pathlib import Path
from unittest import mock

from asgi_client import request
from test_local_speech import packed

from loro_api import local_speech
from loro_api.config import ConfigManager
from loro_api.server import create_app
from loro_api.speech_wheels import Wheel


def wheel_bytes(member: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr(member, "")
    return out.getvalue()


class SpeechLibraryTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name).resolve()
        self.lib = str(self.folder / "lib")
        self.bodies: dict[str, bytes] = {}
        self.open = mock.Mock(side_effect=lambda url: io.BytesIO(self.bodies[url]))
        self.speech = local_speech.LocalSpeech(self.folder, opener=self.open)
        self.wheels = (
            self.wheel("sherpa_onnx", wheel_bytes("sherpa_onnx/__init__.py")),
            self.wheel("sherpa_onnx_core", wheel_bytes("sherpa_onnx/lib/core")),
        )
        folder = "voice-test"
        model_bytes = packed(folder)
        self.model = local_speech.Archive(
            folder, "https://example.invalid/voice", len(model_bytes), hashlib.sha256(model_bytes).hexdigest(),
        )
        self.bodies[self.model.url] = model_bytes
        self.enterContext(mock.patch.object(sys, "path", sys.path.copy()))
        self.select_wheels = self.enterContext(mock.patch.object(local_speech, "speech_wheels", return_value=self.wheels))
        self.find_library = self.enterContext(mock.patch.object(local_speech, "library_available"))
        self.find_library.side_effect = lambda: PathFinder.find_spec(
            "sherpa_onnx", [self.lib] if self.lib in sys.path else [],
        ) is not None
        self.enterContext(mock.patch.dict(local_speech.MODELS, {"voice": (self.model,)}))

    def wheel(self, name: str, data: bytes, *, sha256: str = "") -> Wheel:
        filename = f"{name}.whl"
        url = f"https://example.invalid/{filename}"
        self.bodies[url] = data
        return Wheel(filename, url, len(data), sha256 or hashlib.sha256(data).hexdigest())

    def test_missing_library_reports_size_without_downloading(self) -> None:
        status = self.speech.status()
        self.assertTrue(status["available"])
        self.assertTrue(status["library"]["missing"])
        self.assertEqual(status["library"]["size"], sum(wheel.size for wheel in self.wheels))
        self.assertFalse(self.speech.library_available())
        self.open.assert_not_called()

    def test_unsupported_platform_reports_the_reason_without_download(self) -> None:
        self.select_wheels.return_value = ()
        status = self.speech.status()
        self.assertFalse(status["available"])
        self.assertTrue(status["library"]["missing"])
        self.assertEqual(status["library"]["size"], 0)
        self.assertTrue(status["library"]["reason"])
        self.open.assert_not_called()

    def test_verified_wheels_are_installed_before_the_model(self) -> None:
        self.speech.download("voice")
        self.assertEqual(self.open.call_args_list, [mock.call(wheel.url) for wheel in self.wheels] + [mock.call(self.model.url)])
        self.assertIn(self.lib, sys.path)
        self.assertTrue((Path(self.lib) / "sherpa_onnx/lib/core").is_file())
        self.assertFalse(self.speech.status()["library"]["missing"])
        self.assertTrue(self.speech.status()["models"]["voice"]["installed"])
        sys.path.remove(self.lib)
        self.open.reset_mock()
        self.assertTrue(local_speech.LocalSpeech(self.folder, opener=self.open).library_available())
        self.assertIn(self.lib, sys.path)
        self.open.assert_not_called()

    def test_wrong_checksum_of_second_wheel_leaves_no_files(self) -> None:
        invalid = self.wheel("invalid", wheel_bytes("sherpa_onnx/lib/core"), sha256="0" * 64)
        self.select_wheels.return_value = (self.wheels[0], invalid)
        self.speech.download("voice")
        self.assertIn("not the expected one", self.speech.status()["library"]["error"])
        self.assertEqual(list(self.folder.iterdir()), [])
        self.assertNotIn(self.lib, sys.path)

    def test_zip_paths_that_escape_lib_are_rejected(self) -> None:
        for path in ("../escape", "sherpa_onnx/../../escape", ".. /escape", "/absolute", "C:\\absolute"):
            with self.subTest(path=path):
                unsafe = self.wheel("unsafe", wheel_bytes(path))
                self.select_wheels.return_value = (self.wheels[0], unsafe)
                self.speech.download("voice")
                self.assertTrue(self.speech.status()["library"]["error"])
                self.assertEqual(list(self.folder.iterdir()), [])
                self.assertNotIn(self.lib, sys.path)

    def test_existing_source_install_skips_the_wheels(self) -> None:
        self.find_library.side_effect = None
        self.find_library.return_value = True
        self.speech.download("voice")
        self.open.assert_called_once_with(self.model.url)
        self.assertTrue(self.speech.status()["models"]["voice"]["installed"])

    def test_existing_model_only_downloads_the_missing_wheels(self) -> None:
        (self.folder / self.model.folder).mkdir()
        self.assertFalse(self.speech.status()["models"]["voice"]["installed"])
        self.speech.download("voice")
        self.assertEqual(self.open.call_args_list, [mock.call(wheel.url) for wheel in self.wheels])
        self.assertTrue(self.speech.status()["models"]["voice"]["installed"])

    def test_http_download_allows_installation_with_library_missing(self) -> None:
        cfg = ConfigManager(data_dir=self.folder)
        app = create_app(cfg_mgr=cfg)
        with mock.patch.object(local_speech.LocalSpeech, "start_download") as download:
            status, data, _ = request(app, "POST", "/speech/models/voice", token=cfg.config.api_token)
        self.assertEqual(status, 200)
        self.assertTrue(data["library"]["missing"])
        download.assert_called_once_with("voice")
