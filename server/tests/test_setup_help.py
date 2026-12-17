import unittest

from loro_api.setup_help import classify_git_error, repository_help


class SetupHelpTests(unittest.TestCase):
    def test_real_git_errors_are_recognised(self) -> None:
        self.assertEqual(classify_git_error("fatal: could not read Username for 'https://x': Device not configured"), "auth")
        self.assertEqual(classify_git_error("git@x: Permission denied (publickey)."), "auth")
        self.assertEqual(classify_git_error("fatal: unable to access: Could not resolve host: x"), "network")
        self.assertEqual(classify_git_error("remote: Repository not found."), "not_found")

    def test_credential_commands_match_the_server_system(self) -> None:
        url = "https://git.example.com/u/Loro.git"
        for system, helper in (("Darwin", "osxkeychain"), ("Windows", "manager"), ("Linux", "store")):
            commands = " ".join(s["command"] for s in repository_help(url, "auth", system))
            self.assertIn(helper, commands)
            self.assertIn(f"git ls-remote --tags {url}", commands)

    def test_ssh_addresses_get_ssh_steps(self) -> None:
        commands = " ".join(s["command"] for s in repository_help("git@host:u/r.git", "auth", "Linux"))
        self.assertIn("ssh-keygen", commands)
        self.assertIn("ssh -T git@host", commands)

    def test_no_help_when_everything_works(self) -> None:
        self.assertEqual(repository_help("https://x/y.git", "", "Darwin"), [])
