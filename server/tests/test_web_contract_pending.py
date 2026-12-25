"""REV10-M1: the approved contract goes only with a message of its own project and conversation, and only once."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "loro_api" / "web" / "static" / "task-contract.js"


@unittest.skipUnless(shutil.which("node"), "needs node")
class PendingContractTests(unittest.TestCase):
    def run_js(self, steps: str) -> object:
        program = f"""
        const window = {{}}; const LoroSafe = {{ esc: s => s }}; const LoroI18n = {{ t: s => s }};
        {SCRIPT.read_text(encoding="utf-8")}
        const C = window.LoroContract; const out = [];
        {steps}
        console.log(JSON.stringify(out));
        """
        done = subprocess.run(["node", "-e", program], capture_output=True, text=True, check=True)
        return json.loads(done.stdout)

    def test_it_goes_once_and_only_where_it_was_approved(self) -> None:
        out = self.run_js("""
          C.remember('K1', '/projA', 'c1'); out.push(C.take('/projA', 'c1')); out.push(C.take('/projA', 'c1'));
          C.remember('K2', '/projA', 'c1'); out.push(C.take('/projB', 'c1'));
          C.remember('K3', '/projA', 'c1'); out.push(C.take('/projA', 'c2'));
          C.remember('K4', '/projA', ''); out.push(C.take('/projA', ''));
          C.remember('K5', '/projA', 'c1'); C.drop(); out.push(C.take('/projA', 'c1'));
        """)
        self.assertEqual(out, ["K1", "", "", "", "K4", ""])


if __name__ == "__main__":
    unittest.main()
