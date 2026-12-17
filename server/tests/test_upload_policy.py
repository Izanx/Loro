import unittest
from pathlib import Path

from loro_api.server import (
    ALLOWED_UPLOAD_EXTS,
    IMAGE_UPLOAD_EXTS,
    MAX_CHAT_UPLOAD_BYTES,
    MAX_TEXT_UPLOAD_BYTES,
    TEXT_UPLOAD_EXTS,
    max_upload_bytes_for,
)


class UploadPolicyTests(unittest.TestCase):
    def test_supported_extensions_cover_images_code_and_pdf(self) -> None:
        for ext in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
            self.assertIn(ext, IMAGE_UPLOAD_EXTS)
            self.assertIn(ext, ALLOWED_UPLOAD_EXTS)
        for ext in (".txt", ".md", ".json", ".yaml", ".toml", ".xml", ".html", ".css", ".sql", ".py", ".kt", ".java", ".tsx", ".diff"):
            self.assertIn(ext, TEXT_UPLOAD_EXTS)
            self.assertIn(ext, ALLOWED_UPLOAD_EXTS)
        self.assertIn(".pdf", ALLOWED_UPLOAD_EXTS)

    def test_dangerous_or_binary_extensions_rejected(self) -> None:
        for ext in (".apk", ".zip", ".exe", ".dmg", ".docx", ".bin", ""):
            self.assertNotIn(ext, ALLOWED_UPLOAD_EXTS)

    def test_size_limits_by_category(self) -> None:
        self.assertEqual(max_upload_bytes_for(".py"), MAX_TEXT_UPLOAD_BYTES)
        self.assertEqual(max_upload_bytes_for(".xml"), MAX_TEXT_UPLOAD_BYTES)
        self.assertEqual(max_upload_bytes_for(".png"), MAX_CHAT_UPLOAD_BYTES)
        self.assertEqual(max_upload_bytes_for(".gif"), MAX_CHAT_UPLOAD_BYTES)
        self.assertEqual(max_upload_bytes_for(".pdf"), MAX_CHAT_UPLOAD_BYTES)

    def test_adapters_do_not_unlink_chat_attachments_after_turn(self) -> None:
        adapters_dir = Path(__file__).resolve().parent.parent / "loro_api" / "adapters"
        for name in ("agy.py", "codex.py", "claude.py", "opencode.py"):
            src = (adapters_dir / name).read_text(encoding="utf-8")
            self.assertNotIn("path.unlink(missing_ok=True)", src)
            self.assertNotIn("for p in attached_paths:", src)
