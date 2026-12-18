"""Local dictation and voice (VOZ-02, VOZ-09): downloads, audio handling and routes."""

import hashlib
import io
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from asgi_client import request

from loro_api import local_speech
from loro_api.config import ConfigManager
from loro_api.server import create_app


def packed(folder: str) -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:bz2") as tar:
        info = tarfile.TarInfo(f"{folder}/tokens.txt")
        info.size = 2
        tar.addfile(info, io.BytesIO(b"ok"))
    return out.getvalue()


class DownloadTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def speech_with(self, content: bytes, sha256: str) -> local_speech.LocalSpeech:
        archive = local_speech.Archive("model-x", "https://example.invalid/x", len(content), sha256)
        patcher = mock.patch.dict(local_speech.MODELS, {"dictation": (archive,)})
        patcher.start()
        self.addCleanup(patcher.stop)
        return local_speech.LocalSpeech(self.folder, opener=lambda _url: io.BytesIO(content))

    def test_a_verified_model_is_installed_and_can_be_removed(self) -> None:
        content = packed("model-x")
        speech = self.speech_with(content, hashlib.sha256(content).hexdigest())
        speech.download("dictation")
        self.assertTrue(speech.installed("dictation"))
        self.assertEqual(speech.status()["models"]["dictation"]["error"], "")
        speech.remove("dictation")
        self.assertFalse(speech.installed("dictation"))

    def test_an_unexpected_file_leaves_nothing_behind(self) -> None:
        speech = self.speech_with(packed("model-x"), "0" * 64)
        speech.download("dictation")
        self.assertFalse(speech.installed("dictation"))
        self.assertTrue(speech.status()["models"]["dictation"]["error"])
        self.assertEqual(list(self.folder.iterdir()), [])


class VoiceTests(unittest.TestCase):
    def test_the_first_voices_are_removed_when_the_folder_is_opened(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        old = Path(tmp.name) / "vits-piper-es_ES-davefx-medium"
        old.mkdir()
        keep = Path(tmp.name) / "sherpa-onnx-whisper-turbo"
        keep.mkdir()
        local_speech.LocalSpeech(Path(tmp.name))
        self.assertFalse(old.exists())
        self.assertTrue(keep.exists())

    def test_every_spanish_and_english_voice_is_listed_once(self) -> None:
        numbers = [voice.speaker for voice in local_speech.VOICES.values() if voice.model == "kokoro"]
        self.assertEqual(len(numbers), len(set(numbers)))
        self.assertEqual(sum(v.language == "es" for v in local_speech.VOICES.values()), 4)
        self.assertEqual(sum(v.language == "en" for v in local_speech.VOICES.values()), 28)
        self.assertEqual(local_speech.VOICES["em_alex"].name, "Álex (ES)")
        self.assertEqual(local_speech.VOICES["bf_emma"].accent, "en-gb")

    def test_every_voice_has_a_language_with_a_default(self) -> None:
        for language, key in local_speech.DEFAULT_VOICE.items():
            self.assertEqual(local_speech.VOICES[key].language, language)


class PiperVoiceTests(unittest.TestCase):
    """DaveFX is a Piper voice that comes with the voice model as an extra: nothing breaks without it."""

    def _speech(self, *folders: str) -> tuple[local_speech.LocalSpeech, tempfile.TemporaryDirectory]:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for name in folders:
            (Path(tmp.name) / name).mkdir()
        return local_speech.LocalSpeech(Path(tmp.name)), tmp

    def test_the_main_model_alone_is_installed_and_offers_the_extra_as_an_update(self) -> None:
        speech, _ = self._speech(local_speech._KOKORO.folder)
        self.assertTrue(speech.installed("voice"))
        self.assertFalse(speech.complete("voice"))
        self.assertTrue(speech.outdated("voice"))
        self.assertFalse(speech.voice_available(local_speech.VOICES["davefx"]))
        self.assertTrue(speech.voice_available(local_speech.VOICES["ef_dora"]))

    def test_the_status_tells_clients_when_an_extra_is_missing_so_they_can_offer_the_update(self) -> None:
        speech, _ = self._speech(local_speech._KOKORO.folder)
        with mock.patch.object(local_speech, "library_available", return_value=True):
            voice = speech.status()["models"]["voice"]
        self.assertTrue(voice["installed"])
        self.assertFalse(voice["complete"])

    def test_with_the_extra_everything_is_complete_and_it_is_not_forgotten_at_start(self) -> None:
        speech, tmp = self._speech(local_speech._KOKORO.folder, local_speech._PIPER_DAVEFX.folder)
        self.assertTrue(speech.complete("voice"))
        self.assertFalse(speech.outdated("voice"))
        self.assertTrue(speech.voice_available(local_speech.VOICES["davefx"]))
        local_speech.LocalSpeech(Path(tmp.name))  # starting again keeps the folder of a voice that is offered
        self.assertTrue((Path(tmp.name) / local_speech._PIPER_DAVEFX.folder).is_dir())

    def test_without_the_extra_the_default_spanish_voice_falls_back_to_the_main_model(self) -> None:
        speech, _ = self._speech(local_speech._KOKORO.folder)
        said: list[int] = []
        model = mock.Mock()
        model.generate.side_effect = lambda text, sid, speed: (
            said.append(sid), mock.Mock(samples=[0.1], sample_rate=16000))[1]
        with (mock.patch.object(local_speech, "library_available", return_value=True),
              mock.patch.object(speech, "_load_voice", return_value=model) as load):
            speech.speak("Hola", "es")
        self.assertEqual(said, [local_speech.VOICES["ef_dora"].speaker])
        self.assertEqual(load.call_args.args[0].model, "kokoro")

    def test_with_the_extra_the_default_spanish_voice_is_the_piper_one(self) -> None:
        speech, _ = self._speech(local_speech._KOKORO.folder, local_speech._PIPER_DAVEFX.folder)
        model = mock.Mock()
        model.generate.return_value = mock.Mock(samples=[0.1], sample_rate=22050)
        with (mock.patch.object(local_speech, "library_available", return_value=True),
              mock.patch.object(speech, "_load_voice", return_value=model) as load):
            speech.speak("Hola", "es")
        self.assertEqual(load.call_args.args[0].model, "piper-davefx")


class ModelIdleTests(unittest.TestCase):
    def test_idle_models_are_released_independently_and_loaded_again(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            speech = local_speech.LocalSpeech(Path(folder))
            for archives in local_speech.MODELS.values():
                for archive in archives:
                    (speech.folder / archive.folder).mkdir()
            voice = mock.Mock()
            voice.generate.return_value = mock.Mock(samples=[0.1], sample_rate=16000)
            recognizer = mock.Mock()
            recognizer.create_stream.return_value.result.text = "hello"
            wav = local_speech.write_wav([0.1] * 100, 16000)

            def load_voice(chosen):
                speech._voices[chosen.accent] = voice
                return voice

            def load_recognizer(language):
                speech._recognizers[language] = recognizer
                return recognizer

            with (mock.patch.object(local_speech, "library_available", return_value=True),
                  mock.patch.object(local_speech.time, "monotonic", return_value=1000) as clock,
                  mock.patch.object(speech, "_load_voice", side_effect=load_voice) as voice_load,
                  mock.patch.object(speech, "_load_recognizer", side_effect=load_recognizer) as dictation_load):
                self.assertEqual(speech.transcribe(wav, "en"), "hello")
                clock.return_value = 1100
                speech.speak("Hello", "en")
                clock.return_value = 1600
                with speech._lock:
                    speech.unload_idle()
                    self.assertTrue(speech._recognizers)
                speech.unload_idle()
                self.assertFalse(speech._recognizers)
                self.assertTrue(speech._voices)
                self.assertEqual(speech.transcribe(wav, "en"), "hello")
                clock.return_value = 1700
                speech.unload_idle()
                self.assertTrue(speech._recognizers)
                self.assertFalse(speech._voices)
                speech.speak("Hello again", "en")
                self.assertEqual(dictation_load.call_count, 2)
                self.assertEqual(voice_load.call_count, 2)
                self.assertTrue(speech.installed("dictation"))
                self.assertTrue(speech.installed("voice"))


class AudioTests(unittest.TestCase):
    def test_wav_goes_and_comes_back(self) -> None:
        rate, samples = local_speech.read_wav(local_speech.write_wav([0.0, 0.5, -0.5], 16000))
        self.assertEqual(rate, 16000)
        self.assertAlmostEqual(samples[1], 0.5, places=3)

    def test_rubbish_is_not_audio(self) -> None:
        with self.assertRaises(ValueError):
            local_speech.read_wav(b"not audio")
        with self.assertRaises(ValueError):
            local_speech.read_wav(local_speech.write_wav([0.5], 1))

    def test_long_audio_is_cut_at_the_quiet_moment_without_losing_any(self) -> None:
        rate = 100
        samples = [0.5] * (rate * 60)
        samples[rate * 25:rate * 26] = [0.0] * rate
        pieces = local_speech.windows(samples, rate)
        self.assertEqual(sum(map(len, pieces)), len(samples))
        self.assertTrue(all(len(piece) <= rate * 30 for piece in pieces))
        self.assertTrue(rate * 25 <= len(pieces[0]) <= rate * 26)


class LoudnessTests(unittest.TestCase):
    def test_a_quiet_voice_is_brought_up_without_clipping(self) -> None:
        quiet = [0.1 * (-1) ** i * (0.2 + 0.8 * (i % 7) / 7) for i in range(4000)]
        out = local_speech.louder(quiet)
        rms = (sum(v * v for v in out) / len(out)) ** 0.5
        self.assertGreater(rms, 2 * (sum(v * v for v in quiet) / len(quiet)) ** 0.5)
        self.assertLessEqual(max(abs(v) for v in out), 0.95 + 1e-9)

    def test_silence_and_empty_audio_stay_as_they_are(self) -> None:
        self.assertEqual(local_speech.louder([]), [])
        self.assertEqual(local_speech.louder([0.0] * 100), [0.0] * 100)

    def test_the_boost_is_limited(self) -> None:
        faint = [0.001, -0.001] * 500
        self.assertLessEqual(max(local_speech.louder(faint)), 0.001 * 4 + 1e-9)


class PitchTests(unittest.TestCase):
    def test_a_higher_voice_is_shorter_and_a_lower_one_longer(self) -> None:
        voice = [(-1) ** i * 0.3 for i in range(1000)]
        self.assertAlmostEqual(len(local_speech.shift_pitch(voice, 1.25)), 800, delta=2)
        self.assertAlmostEqual(len(local_speech.shift_pitch(voice, 0.8)), 1250, delta=2)
        self.assertEqual(local_speech.shift_pitch(voice, 1.0), voice)

    def test_the_model_is_asked_to_make_up_the_duration(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        speech = local_speech.LocalSpeech(Path(tmp.name))
        speeds = []

        class Model:
            def generate(self, text: str, sid: int, speed: float) -> mock.Mock:
                speeds.append(speed)
                return mock.Mock(samples=[0.1] * 2400, sample_rate=24000)

        speech._voices["es"] = Model()
        with mock.patch.object(local_speech.LocalSpeech, "_require"):
            speech.speak("Hola", "es", speed=1.0, pitch=1.25)
            speech.speak("Hola", "es", speed=1.0, pitch=1.0)
            speech.speak("Hola", "es", speed=1.0, pitch=9.0)  # out of range: held at the limit
        self.assertEqual([round(v, 2) for v in speeds], [0.8, 1.0, 0.71])

    def test_the_pitch_is_part_of_what_is_remembered(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        speech = local_speech.LocalSpeech(Path(tmp.name))
        calls = []

        class Model:
            def generate(self, text: str, sid: int, speed: float) -> mock.Mock:
                calls.append(text)
                return mock.Mock(samples=[0.1] * 100, sample_rate=24000)

        speech._voices["es"] = Model()
        with mock.patch.object(local_speech.LocalSpeech, "_require"):
            speech.speak("Hecho", "es", pitch=1.2)
            speech.speak("Hecho", "es", pitch=1.0)
            speech.speak("Hecho", "es", pitch=1.2)
        self.assertEqual(len(calls), 2)


class SpeedTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.speech = local_speech.LocalSpeech(Path(tmp.name))
        calls = []

        class Model:
            def generate(self, text: str, sid: int, speed: float) -> mock.Mock:
                calls.append(text)
                return mock.Mock(samples=[0.1, 0.2], sample_rate=24000)

        self.calls = calls
        self.speech._voices["es"] = Model()
        patch = mock.patch.object(local_speech.LocalSpeech, "_require")
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_short_notice_is_made_once(self) -> None:
        first = self.speech.speak("Hecho", "es")
        self.assertEqual(self.speech.speak("Hecho", "es"), first)
        self.assertEqual(self.calls, ["Hecho"])

    def test_another_voice_or_speed_is_not_mixed_up(self) -> None:
        self.speech.speak("Hecho", "es")
        self.speech.speak("Hecho", "es", speed=1.3)
        self.speech.speak("Hecho", "es", voice="em_alex")
        self.assertEqual(len(self.calls), 3)

    def test_long_texts_are_not_kept(self) -> None:
        text = "palabra " * 40
        self.speech.speak(text, "es")
        self.speech.speak(text, "es")
        self.assertEqual(len(self.calls), 2)

    def test_the_kept_notices_are_limited(self) -> None:
        for number in range(local_speech._CACHED_PHRASES + 5):
            self.speech.speak(f"Aviso {number}", "es")
        self.assertEqual(len(self.speech._said), local_speech._CACHED_PHRASES)

    def test_warming_up_does_nothing_without_the_voice(self) -> None:
        with mock.patch.object(local_speech.LocalSpeech, "installed", return_value=False):
            self.speech.warm_up("es")
        self.assertEqual(self.calls, [])


class RouteTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg = ConfigManager(data_dir=Path(tmp.name))
        self.app = create_app(cfg_mgr=self.cfg)

    def call(self, method: str, path: str, **extra):
        return request(self.app, method, path, token=self.cfg.config.api_token, **extra)

    def test_status_says_nothing_is_downloaded_yet(self) -> None:
        status, data, _ = self.call("GET", "/speech")
        self.assertEqual(status, 200)
        self.assertFalse(data["models"]["dictation"]["installed"])
        self.assertFalse(data["models"]["voice"]["installed"])

    def test_without_the_models_dictation_and_local_voice_say_so(self) -> None:
        audio = local_speech.write_wav([0.5] * 160, 16000)
        self.assertEqual(self.call("POST", "/speech/transcribe", body=audio)[0], 409)
        self.assertEqual(self.call("POST", "/tts", body={"text": "hello", "voice": "local"})[0], 502)

    def test_a_local_voice_is_passed_on_by_name(self) -> None:
        with mock.patch.object(local_speech.LocalSpeech, "speak", return_value=b"RIFFlocal") as speak:
            status, audio, _ = self.call("POST", "/tts", body={"text": "hola", "voice": "local:em_alex"})
        self.assertEqual((status, audio), (200, b"RIFFlocal"))
        self.assertEqual(speak.call_args.args[3], "em_alex")

    def test_a_failing_online_voice_falls_back_to_the_local_one(self) -> None:
        async def broken(_self):
            raise OSError("no network")
            yield  # pragma: no cover

        with mock.patch("edge_tts.Communicate.stream", broken), \
                mock.patch.object(local_speech.LocalSpeech, "speak", return_value=b"RIFFlocal"):
            status, audio, headers = self.call("POST", "/tts", body={"text": "hello"})
        self.assertEqual((status, audio, headers["content-type"]), (200, b"RIFFlocal", "audio/wav"))

    def test_unknown_models_are_refused(self) -> None:
        self.assertEqual(self.call("POST", "/speech/models/other")[0], 404)
        self.assertEqual(self.call("DELETE", "/speech/models/..")[0], 404)


class DownloadSizeTests(unittest.TestCase):
    def test_a_download_far_bigger_than_announced_is_stopped_and_says_why(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            content = packed("model-x")
            archive = local_speech.Archive("model-x", "https://example.invalid/x", 10, hashlib.sha256(content).hexdigest())
            speech = local_speech.LocalSpeech(Path(folder), opener=lambda url: io.BytesIO(content))
            with mock.patch.dict(local_speech.MODELS, {"voice": (archive,)}):
                speech.download("voice")
                self.assertIn("bigger than expected", speech._downloads["voice"]["error"])


if __name__ == "__main__":
    unittest.main()


class UpdateTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def test_the_names_of_a_newer_version_are_guessed_only_for_versioned_models(self) -> None:
        self.assertEqual(local_speech.newer_names("kokoro-int8-multi-lang-v1_0"),
                         ["kokoro-int8-multi-lang-v1_1", "kokoro-int8-multi-lang-v2_0"])
        self.assertEqual(local_speech.newer_names("sherpa-onnx-whisper-turbo"), [])

    def test_a_published_newer_version_is_reported_and_remembered(self) -> None:
        asked: list[str] = []

        def probe(url: str) -> io.BytesIO:
            asked.append(url)
            if url.endswith("kokoro-int8-multi-lang-v1_1.tar.bz2"):
                return io.BytesIO(b"")
            raise OSError("404")

        speech = local_speech.LocalSpeech(self.folder, opener=probe)
        self.assertEqual(speech.newer_published(now=1000.0), {"voice": "kokoro-int8-multi-lang-v1_1"})
        count = len(asked)
        speech.newer_published(now=1000.0 + 60)  # within six hours: nothing is asked again
        self.assertEqual(len(asked), count)
        speech.newer_published(now=1000.0 + 7 * 3600)
        self.assertGreater(len(asked), count)

    def test_no_network_says_nothing_new(self) -> None:
        def probe(url: str) -> io.BytesIO:
            raise OSError("offline")

        self.assertEqual(local_speech.LocalSpeech(self.folder, opener=probe).newer_published(), {})

    def test_an_older_version_on_disk_makes_the_download_an_update_that_removes_it(self) -> None:
        old = "kokoro-int8-multi-lang-v0_9"
        archive = local_speech.Archive("kokoro-new", "https://example.invalid/new.tar.bz2", len(packed("kokoro-new")), hashlib.sha256(packed("kokoro-new")).hexdigest(), (old,))
        (self.folder / old).mkdir()
        speech = local_speech.LocalSpeech(self.folder, opener=lambda url: io.BytesIO(packed("kokoro-new")))
        with mock.patch.dict(local_speech.MODELS, {"voice": (archive,)}):
            self.assertTrue(speech.outdated("voice"))
            speech.download("voice")
            self.assertFalse(speech.outdated("voice"))
            self.assertTrue(speech.installed("voice"))
        self.assertFalse((self.folder / old).exists())

    def test_nothing_is_outdated_when_nothing_old_is_there(self) -> None:
        self.assertFalse(local_speech.LocalSpeech(self.folder).outdated("voice"))
