"""UX-3: an error about the login is marked, for the card to say how to fix it."""

import unittest

from loro_api.run_service import _with_error_kind


class ErrorKindTests(unittest.TestCase):
    def test_a_login_error_is_marked_auth(self) -> None:
        event = {"type": "error", "message": "Not logged in. Please run /login"}
        self.assertEqual(_with_error_kind(event)["error_kind"], "auth")

    def test_a_kind_already_given_and_other_errors_stay_as_they_are(self) -> None:
        quota = {"type": "error", "message": "401 quota", "error_kind": "quota"}
        self.assertIs(_with_error_kind(quota), quota)
        other = {"type": "error", "message": "The folder does not exist"}
        self.assertIs(_with_error_kind(other), other)
        done = {"type": "done", "message": "unauthorized"}
        self.assertIs(_with_error_kind(done), done)


if __name__ == "__main__":
    unittest.main()
