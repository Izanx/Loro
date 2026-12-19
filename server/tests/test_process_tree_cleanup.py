"""ORC-15: terminar un agente mata todo su grupo de procesos, aunque el líder ya haya salido o el hijo ignore SIGTERM."""

import asyncio
import os
import signal
import sys
import tempfile
import time
import unittest
from pathlib import Path

from loro_api.engine_processes import process_group_kwargs, terminate_process_tree


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


@unittest.skipUnless(os.name == "posix", "grupos de procesos de POSIX")
class ProcessTreeTest(unittest.TestCase):
    def run_case(self, leader_exits: bool) -> int:
        with tempfile.TemporaryDirectory() as tmp:
            pidfile = Path(tmp) / "child.pid"
            child = (
                "import signal,time,os;signal.signal(signal.SIGTERM,signal.SIG_IGN);"
                f"open({str(pidfile)!r},'w').write(str(os.getpid()));time.sleep(60)"
            )
            leader = (
                "import subprocess,sys,time;"
                f"subprocess.Popen([sys.executable,'-c',{child!r}]);"
                + ("time.sleep(0.5)" if leader_exits else "time.sleep(60)")
            )

            async def scenario() -> int:
                proc = await asyncio.create_subprocess_exec(sys.executable, "-c", leader, **process_group_kwargs())
                for _ in range(100):
                    if pidfile.exists() and pidfile.read_text(encoding="utf-8"):
                        break
                    await asyncio.sleep(0.05)
                if leader_exits:
                    await proc.wait()  # the leader is gone, the stubborn child is still there
                await terminate_process_tree(proc, grace_seconds=0.5)
                return int(pidfile.read_text(encoding="utf-8"))

            pid = asyncio.run(scenario())
            for _ in range(40):
                if not alive(pid):
                    break
                time.sleep(0.05)
            still = alive(pid)
            if still:
                os.kill(pid, signal.SIGKILL)
            return int(still)

    def test_a_child_that_ignores_sigterm_is_killed(self) -> None:
        self.assertEqual(self.run_case(leader_exits=False), 0)

    def test_a_child_that_outlives_the_leader_is_killed(self) -> None:
        self.assertEqual(self.run_case(leader_exits=True), 0)


def windows_alive(pid: int) -> bool:
    import subprocess

    out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True, check=False).stdout
    return str(pid) in out


@unittest.skipUnless(sys.platform == "win32", "taskkill /T is Windows")
class WindowsProcessTreeTest(unittest.TestCase):
    def test_stopping_an_agent_also_stops_what_it_started(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pidfile = Path(tmp) / "child.pid"
            child = f"import time,os;open({str(pidfile)!r},'w').write(str(os.getpid()));time.sleep(60)"
            leader = f"import subprocess,sys,time;subprocess.Popen([sys.executable,'-c',{child!r}]);time.sleep(60)"

            async def scenario() -> int:
                proc = await asyncio.create_subprocess_exec(sys.executable, "-c", leader, **process_group_kwargs())
                for _ in range(100):
                    if pidfile.exists() and pidfile.read_text(encoding="utf-8"):
                        break
                    await asyncio.sleep(0.05)
                await terminate_process_tree(proc, grace_seconds=1)
                return int(pidfile.read_text(encoding="utf-8"))

            pid = asyncio.run(scenario())
            for _ in range(40):
                if not windows_alive(pid):
                    break
                time.sleep(0.1)
            self.assertFalse(windows_alive(pid))


if __name__ == "__main__":
    unittest.main()
