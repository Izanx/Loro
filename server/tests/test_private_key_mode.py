"""SEC-12: la clave privada del certificado nace ya con permisos 0600 y la carpeta de datos es 0700."""

import os
import stat
import tempfile
import unittest
from pathlib import Path

from loro_api import tls
from loro_api.config import acquire_data_dir_lock


@unittest.skipUnless(os.name == "posix", "permisos de POSIX")
class PrivateKeyModeTest(unittest.TestCase):
    def test_write_private_never_exists_with_wider_permissions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "key.pem"
            path.write_bytes(b"old")
            os.chmod(path, 0o644)
            tls._write_private(path, b"secret")
            self.assertEqual(path.read_bytes(), b"secret")
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def test_generated_key_is_private(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cert, key = Path(tmp) / "c.pem", Path(tmp) / "k.pem"
            if not tls._generate_with_cryptography(cert, key, ["loro.local"], ["127.0.0.1"]):
                self.skipTest("cryptography no instalado")
            self.assertEqual(stat.S_IMODE(key.stat().st_mode), 0o600)

    def test_data_dir_is_owner_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / "data"
            data.mkdir(mode=0o755)
            handle = acquire_data_dir_lock(data)
            try:
                self.assertEqual(stat.S_IMODE(data.stat().st_mode), 0o700)
            finally:
                for h in handle if isinstance(handle, (list, tuple)) else [handle]:
                    try:
                        h.close()
                    except Exception:
                        pass


if __name__ == "__main__":
    unittest.main()
