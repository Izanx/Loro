from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from asgi_client import request

from loro_api.config import ConfigManager
from loro_api.prompt_store import PromptError, PromptStore
from loro_api.server import create_app


class PromptStoreTests(unittest.TestCase):
    def test_crud_and_project_priority(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            store = PromptStore(Path(td) / "prompts.sqlite3")
            store.initialize()

            gen = store.create("Resumen diario", "Resume los cambios de hoy")
            proj = store.create("Tests Android", "Ejecuta detekt y tests", project="/repo/vox")
            other = store.create("Otro repo", "No debería salir en /repo/vox", project="/repo/other")

            listed = store.list(project="/repo/vox")
            self.assertEqual([p["id"] for p in listed], [proj["id"], gen["id"]])
            self.assertNotIn(other["id"], [p["id"] for p in listed])

            updated = store.update(proj["id"], "Tests Android v2", "Ejecuta testPlayDebugUnitTest")
            self.assertIsNotNone(updated)
            assert updated is not None
            self.assertEqual(updated["title"], "Tests Android v2")
            self.assertEqual(updated["project"], "/repo/vox")

            self.assertTrue(store.delete(gen["id"]))
            self.assertFalse(store.delete("missing-id"))

    def test_rejects_empty_content(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            store = PromptStore(Path(td) / "prompts.sqlite3")
            with self.assertRaises(PromptError):
                store.create("Vacío", "   ")


class PromptApiTests(unittest.TestCase):
    def test_prompts_http_crud_and_auth(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            data_dir = Path(td)
            cfg_mgr = ConfigManager(data_dir=data_dir)
            tok = cfg_mgr.config.api_token
            app = create_app(cfg_mgr=cfg_mgr)

            status, _, _ = request(app, "GET", "/prompts")
            self.assertEqual(status, 401)

            status, created, _ = request(
                app,
                "POST",
                "/prompts",
                token=tok,
                body={"title": "Revisar PR", "content": "Revisa seguridad y tests"},
            )
            self.assertEqual(status, 200)
            pid = created["prompt"]["id"]

            status, listed, _ = request(app, "GET", "/prompts", token=tok)
            self.assertEqual(status, 200)
            self.assertEqual(len(listed["prompts"]), 1)

            status, updated, _ = request(
                app,
                "PUT",
                f"/prompts/{pid}",
                token=tok,
                body={"title": "PR v2", "content": "Revisa diffs"},
            )
            self.assertEqual(status, 200)
            self.assertEqual(updated["prompt"]["title"], "PR v2")

            status, _, _ = request(
                app,
                "POST",
                "/prompts",
                token=tok,
                body={"title": "Sin texto", "content": ""},
            )
            self.assertEqual(status, 400)

            status, _, _ = request(app, "DELETE", f"/prompts/{pid}", token=tok)
            self.assertEqual(status, 200)
            status, _, _ = request(app, "DELETE", f"/prompts/{pid}", token=tok)
            self.assertEqual(status, 404)


if __name__ == "__main__":
    unittest.main()
