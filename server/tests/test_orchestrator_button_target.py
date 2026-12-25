"""The header's orchestrator button opens the Worktree when there is an orchestration, and the settings otherwise."""

import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
NODE = shutil.which("node") or "/opt/homebrew/bin/node"


class OrchestratorButtonTargetTest(unittest.TestCase):
    def test_worktree_with_orchestration_settings_without(self):
        source = (REPO / "server/loro_api/web/static/chat/10-tools-panel.js").read_text(encoding="utf-8")
        match = re.search(r"function orchestratorButtonTab\(.*?\n    }\n", source, re.S)
        self.assertIsNotNone(match)
        script = match.group(0) + "console.log(JSON.stringify([" + ",".join(
            f"orchestratorButtonTab({args})" for args in ("true,'c1'", "true,''", "true,null", "false,'c1'")
        ) + "]))"
        out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True).stdout
        self.assertEqual(json.loads(out), ["live", "orchestration", "orchestration", "orchestration"])

    def test_button_calls_the_new_action(self):
        html = (REPO / "server/loro_api/web/chat.html").read_text(encoding="utf-8")
        button = re.search(r'<button[^>]*id="orch-config-btn"[^>]*>', html)
        self.assertIsNotNone(button)
        self.assertIn(" data-orch-only ", button.group(0))
        self.assertIn('onclick="openOrchestratorButton()"', button.group(0))


if __name__ == "__main__":
    unittest.main()
