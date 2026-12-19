import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from loro_api.engines import with_user_attachments


class UserAttachmentHistoryTests(unittest.TestCase):
    def test_note_becomes_attachments_without_touching_the_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp) / "loro_api_file_abc.jpg"
            image.write_bytes(b"x")
            raw = f"mira eso\n\n[Archivos/imágenes adjuntos en el servidor para inspeccionar: {image}]"
            cached = [{"role": "user", "text": raw}, {"role": "assistant", "text": raw}]
            registry: dict[str, Path] = {}
            with patch("loro_api.engine_messages.get_temp_dir", return_value=Path(tmp)):
                out = with_user_attachments(cached, registry)
            self.assertEqual(out[0]["text"], "mira eso")
            self.assertEqual(out[0]["attachments"][0]["id"], "abc.jpg")
            self.assertTrue(out[0]["attachments"][0]["is_image"])
            self.assertEqual(registry["abc.jpg"], image)
            self.assertEqual(cached[0]["text"], raw)
            self.assertEqual(out[1]["text"], raw)

    def test_a_path_named_in_a_message_is_never_offered_for_download(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            secret = Path(tmp) / "id_rsa"
            secret.write_text("private", encoding="utf-8")
            outside = Path(tmp) / "loro_api_file_x.txt"  # right name, wrong folder
            outside.write_text("x", encoding="utf-8")
            raw = f"hola\n\n[Files/images attached on the server to inspect: {secret}, {outside}]"
            registry: dict[str, Path] = {}
            with patch("loro_api.engine_messages.get_temp_dir", return_value=Path(tmp) / "uploads"):
                out = with_user_attachments([{"role": "user", "text": raw}], registry)
            self.assertEqual(registry, {})
            self.assertEqual(len(out[0]["attachments"]), 2)

    def test_plain_messages_are_unchanged(self) -> None:
        messages = [{"role": "user", "text": "hola", "attachments": [{"id": "y"}]}]
        self.assertEqual(with_user_attachments(messages, {}), messages)
