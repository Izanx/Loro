import tempfile
import unittest
from pathlib import Path

from loro_api.metrics import MetricsStore


class MetricsTests(unittest.TestCase):
    def test_summary_groups_by_kind_engine_and_label(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            m = MetricsStore(Path(tmp) / "m.sqlite3")
            m.initialize()
            m.record("encargo", "codex", "codex-1")
            m.record("encargo", "codex", "codex-1")
            m.record("encargo", "claude", "claude-ui")
            m.record("rechazo_cuota", "agy", "claude-sonnet-5-5-low")
            m.record("desconocido", "x")  # ignored
            out = {item["kind"]: item for item in m.summary(30)["metrics"]}
            self.assertEqual(out["encargo"]["total"], 3)
            self.assertEqual(out["encargo"]["by_engine"], {"codex": 2, "claude": 1})
            self.assertEqual(out["encargo"]["by_label"]["codex-1"], 2)
            self.assertEqual(out["rechazo_cuota"]["by_engine"], {"agy": 1})
            self.assertNotIn("desconocido", out)
            self.assertEqual([i["kind"] for i in m.summary(30)["metrics"]], ["rechazo_cuota", "encargo"])  # fixed order


if __name__ == "__main__":
    unittest.main()
