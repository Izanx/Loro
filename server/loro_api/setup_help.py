"""Step-by-step help shown next to configuration screens (web and Android): what to do and which command
to run on the server computer. Kept on the server so both clients explain the same, for its OS."""

from __future__ import annotations

import re

from . import i18n

Step = dict[str, str]

_HELPERS = {
    "Darwin": ("git config --global credential.helper osxkeychain", i18n.mark("Store the key in the macOS Keychain.")),
    "Windows": ("git config --global credential.helper manager", i18n.mark("Use Git Credential Manager for Windows.")),
    "Linux": (
        "git config --global credential.helper store",
        i18n.mark("Careful: «store» keeps the key unencrypted in ~/.git-credentials. SSH does not need it."),
    ),
}


def step(text: str, command: str = "") -> Step:
    return {"text": text, "command": command}


def classify_git_error(stderr: str) -> str:
    text = stderr.lower()
    if any(s in text for s in ("could not read username", "authentication failed", "permission denied", "access denied", "401", "403")):
        return "auth"
    if any(s in text for s in ("could not resolve host", "failed to connect", "timed out", "connection refused", "network")):
        return "network"
    if "not found" in text or "does not appear to be a git repository" in text:
        return "not_found"
    if "certificate" in text:
        return "certificate"
    return "other"


def repository_help(repository: str, kind: str, system: str) -> list[Step]:
    """Steps for the current problem; with no problem, how to give this computer access."""
    if kind in ("", "empty"):
        if kind == "":
            return []
        return [
            step(i18n.t("Access works, but there are no versions. They are published with tags in the repository:")),
            step(i18n.t("Server"), "git tag server-vX.Y.Z && git push origin server-vX.Y.Z"),
            step(i18n.t("Android app"), "git tag app-vX.Y.Z && git push origin app-vX.Y.Z"),
        ]
    if kind in ("missing", "invalid"):
        return [
            step(i18n.t("Write the address you use to clone the project. From the project folder you can see it with:"),
                 "git remote get-url origin"),
            step(i18n.t("It looks like https://server/user/Loro.git or git@server:user/Loro.git.")),
        ]
    if kind == "network":
        return [step(i18n.t("The server computer cannot reach that address. Check the connection, the VPN and the name.")),
                step(i18n.t("Try from that computer"), f"git ls-remote --tags {repository}")]
    if kind == "not_found":
        return [step(i18n.t("The repository does not exist or your user cannot see it. Check the address and permissions."))]
    if kind == "certificate":
        return [step(i18n.t("Git does not accept the server certificate. Use a valid certificate or an SSH address."))]
    ssh = re.match(r"^(?:ssh://)?(git@[\w.\-]+)", repository)
    if ssh:
        return [
            step(i18n.t("Everything is done on the computer running Loro. Create an SSH key if you have none (press Enter at every step):"),
                 "ssh-keygen -t ed25519"),
            step(i18n.t("Copy the public key and add it to your git server (Settings → SSH keys):"),
                 "type %USERPROFILE%\\.ssh\\id_ed25519.pub" if system == "Windows" else "cat ~/.ssh/id_ed25519.pub"),
            step(i18n.t("Check and accept the server the first time:"), f"ssh -T {ssh.group(1)}"),
        ]
    helper, note = i18n.localize(_HELPERS.get(system, _HELPERS["Linux"]))
    return [
        step(i18n.t("Everything is done on the computer running Loro, in a terminal. Do not type the key on this screen.")),
        step(i18n.t("On your git server create an access token with read permission on the repository (GitHub: Settings → Developer settings → Tokens; Gitea: Settings → Applications).")),
        step(i18n.t("1. Turn on credential storage. {}", note), helper),
        step(i18n.t("2. Query the repository once; when asked for user and password, paste the token as the password:"),
             f"git ls-remote --tags {repository}"),
        step(i18n.t("3. Come back here and press «Check again».")),
    ]
