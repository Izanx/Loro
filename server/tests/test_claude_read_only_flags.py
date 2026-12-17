"""ORC-05: el «solo lectura» de Claude es una lista blanca de herramientas, no solo una lista de denegación."""

import unittest

from loro_api.adapters.claude import read_only_flags


class ReadOnlyFlagsTest(unittest.TestCase):
    def test_only_looking_tools_are_available_and_user_mcp_servers_are_not_loaded(self) -> None:
        flags = read_only_flags()
        tools = next(f for f in flags if f.startswith("--tools=")).removeprefix("--tools=").split(",")
        self.assertEqual(sorted(tools), ["Glob", "Grep", "Read"])
        self.assertIn("--strict-mcp-config", flags)

    def test_the_writing_tools_stay_denied_too(self) -> None:
        denied = next(f for f in read_only_flags() if f.startswith("--disallowedTools=")).split("=")[1].split(",")
        for tool in ("Edit", "Write", "MultiEdit", "NotebookEdit", "Bash"):
            self.assertIn(tool, denied)


if __name__ == "__main__":
    unittest.main()
