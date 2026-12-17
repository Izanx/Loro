"""C-12 (REV-001): a broken JSON body or a list instead of an object answers 400, never 500; /pair counts it as a failed attempt."""

import tempfile
import unittest
from pathlib import Path

from asgi_client import request

from loro_api.config import ConfigManager
from loro_api.server import create_app


class JsonBodyTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg = ConfigManager(Path(tmp.name))
        self.app = create_app(cfg_mgr=self.cfg)
        self.key = self.cfg.config.api_token

    def test_a_broken_pairing_body_is_400_and_counts_as_a_failed_attempt(self) -> None:
        for _ in range(20):
            status, _, _ = request(self.app, "POST", "/pair", body=b"{roto", ip="198.51.100.4")
            self.assertEqual(status, 400)
        # the twenty broken bodies used up the allowance of this address
        self.assertEqual(request(self.app, "POST", "/pair", body={"code": "X"}, ip="198.51.100.4")[0], 429)

    def test_a_list_instead_of_an_object_is_400_on_pairing(self) -> None:
        status, data, _ = request(self.app, "POST", "/pair", body=[1, 2])
        self.assertEqual((status, data), (400, {"detail": "Se esperaba un objeto JSON"}))

    def test_a_pairing_body_with_a_wrong_field_type_is_400(self) -> None:
        self.assertEqual(request(self.app, "POST", "/pair", body={"code": {"x": 1}}, ip="198.51.100.5")[0], 400)

    def test_a_valid_pairing_body_still_pairs(self) -> None:
        code = request(self.app, "POST", "/api/setup/pair-code", token=self.key, body={})[1]["code"]
        status, data, _ = request(self.app, "POST", "/pair", body={"code": code, "name": "Móvil"})
        self.assertEqual(status, 200)
        self.assertTrue(data.get("token"))
        self.assertEqual(request(self.app, "POST", "/pair", body={"code": "NO-VALE"})[0], 401)

    def test_renaming_a_device_rejects_a_broken_body_and_a_list(self) -> None:
        self.assertEqual(request(self.app, "PATCH", "/devices/abc", token=self.key, body=b"{roto")[0], 400)
        status, data, _ = request(self.app, "PATCH", "/devices/abc", token=self.key, body=["Nombre"])
        self.assertEqual((status, data), (400, {"detail": "Se esperaba un objeto JSON"}))
        self.assertEqual(request(self.app, "PATCH", "/api/setup/devices/abc", token=self.key, body={"name": "Nuevo"})[0], 404)


if __name__ == "__main__":
    unittest.main()
