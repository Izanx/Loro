"""C-13 (REV-008): the macOS "Local network" check uses the real gateway and treats silence as unknown."""

from __future__ import annotations

import errno
import subprocess
import unittest
from unittest import mock

from loro_api.routes import setup

ROUTE_OUTPUT = """   route to: default
destination: default
       mask: default
    gateway: 10.20.0.254
  interface: en0
"""


def _route(stdout: str) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(["route"], 0, stdout=stdout, stderr="")


class LocalNetworkCheckTest(unittest.TestCase):
    def _check(self, connect_result: int | Exception, route_stdout: str = ROUTE_OUTPUT) -> tuple[bool | None, list[tuple[str, int]]]:
        probes: list[tuple[str, int]] = []
        sock = mock.MagicMock()

        def connect_ex(addr: tuple[str, int]) -> int:
            probes.append(addr)
            if isinstance(connect_result, Exception):
                raise connect_result
            return connect_result

        sock.connect_ex.side_effect = connect_ex
        with mock.patch.object(setup.platform, "system", return_value="Darwin"), \
                mock.patch.object(setup.subprocess, "run", return_value=_route(route_stdout)), \
                mock.patch.object(setup.socket, "socket", return_value=sock):
            return setup._check_macos_local_network(), probes

    def test_probes_the_real_gateway_not_dot_one(self) -> None:
        ok, probes = self._check(errno.ECONNREFUSED)
        self.assertTrue(ok)
        self.assertEqual(probes, [("10.20.0.254", 80)])

    def test_router_without_web_answers_refused_and_counts_as_reachable(self) -> None:
        self.assertTrue(self._check(errno.ECONNREFUSED)[0])
        self.assertTrue(self._check(0)[0])

    def test_macos_block_errors_count_as_blocked(self) -> None:
        for err in (errno.EPERM, errno.EACCES, errno.EHOSTUNREACH):
            self.assertIs(self._check(err)[0], False, err)

    def test_no_answer_is_unknown(self) -> None:
        self.assertIsNone(self._check(errno.EAGAIN)[0])
        self.assertIsNone(self._check(OSError("timed out"))[0])

    def test_no_gateway_is_unknown(self) -> None:
        ok, probes = self._check(0, route_stdout="route: writing to routing socket: not in table\n")
        self.assertIsNone(ok)
        self.assertEqual(probes, [])

    def test_route_failure_is_unknown(self) -> None:
        with mock.patch.object(setup.platform, "system", return_value="Darwin"), \
                mock.patch.object(setup.subprocess, "run", side_effect=subprocess.TimeoutExpired("route", 0.5)):
            self.assertIsNone(setup._check_macos_local_network())

    def test_other_systems_are_fine(self) -> None:
        with mock.patch.object(setup.platform, "system", return_value="Linux"):
            self.assertTrue(setup._check_macos_local_network())


if __name__ == "__main__":
    unittest.main()
