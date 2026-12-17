"""Aviso de dispositivo nuevo: aparece en /status hasta que el dueño dice «es mío»; no se lo enseña al propio dispositivo ni al de solo lectura."""

import tempfile
import unittest
from pathlib import Path

from asgi_client import request

from loro_api.config import ConfigManager
from loro_api.devices import DeviceStore
from loro_api.server import create_app


class NewDeviceAlertTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.cfg = ConfigManager(Path(folder.name))
        self.app = create_app(cfg_mgr=self.cfg)
        self.master = self.cfg.config.api_token
        self.store = DeviceStore(self.cfg.data_dir / "devices.json")

    def pair(self, scope: str, name: str) -> dict:
        _, code, _ = request(self.app, "POST", "/pair/code", token=self.master, body={"scope": scope})
        status, issued, _ = request(self.app, "POST", "/pair", body={"code": code["code"], "name": name})
        self.assertEqual(status, 200, issued)
        return issued

    def alerts(self, token: str) -> list[dict]:
        return request(self.app, "GET", "/status", token=token)[1]["new_devices"]

    def test_the_owner_sees_it_until_it_is_confirmed(self) -> None:
        phone = self.pair("full", "Móvil de prueba")
        seen = self.alerts(self.master)
        self.assertEqual([d["name"] for d in seen], ["Móvil de prueba"])
        self.assertNotIn("token", str(seen))
        status, _, _ = request(self.app, "POST", f"/notices/new-device/{phone['device_id']}/ack", token=self.master, body={})
        self.assertEqual(status, 200)
        self.assertEqual(self.alerts(self.master), [])

    def test_the_new_device_and_read_only_ones_are_not_told(self) -> None:
        phone = self.pair("full", "Nuevo")
        viewer = self.pair("readonly", "Visor")
        self.assertEqual([d["name"] for d in self.alerts(phone["token"])], ["Visor"])  # not itself
        self.assertEqual(self.alerts(viewer["token"]), [])

    def test_a_revoked_device_stops_alerting_and_old_ones_never_did(self) -> None:
        phone = self.pair("full", "Nuevo")
        request(self.app, "DELETE", f"/devices/{phone['device_id']}", token=self.master)
        self.assertEqual(self.alerts(self.master), [])
        self.assertEqual(request(self.app, "POST", "/notices/new-device/inventado/ack", token=self.master, body={})[0], 404)


if __name__ == "__main__":
    unittest.main()
