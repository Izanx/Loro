"""`loro setup`: the guided installation that `install.sh` and `install.ps1` hand over to.

The scripts only make sure Python and an isolated environment exist. Everything the owner sees from the parrot
onwards (requirements, the questions, the login entry, starting the server) is here, so it is the same on macOS,
Windows and Linux and is written and tested once.
"""

from __future__ import annotations

import argparse
import os
import platform
import re
import shutil
import socket
import ssl
import subprocess
import sys
import time
import urllib.request
import webbrowser
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import __version__, i18n, running_loro
from .autostart import enable_autostart, is_autostart_enabled
from .config import ConfigManager
from .engine_paths import find_program
from .launch import server_command

AGENT_CLIS = (("claude", "Claude Code"), ("codex", "Codex"), ("opencode", "OpenCode"), ("agy", "Antigravity"))
MIN_PYTHON = (3, 11)
START_TIMEOUT_SECONDS = 90.0  # a first start can be slow (antivirus, cold disk, compiling .pyc)

# The parrot, made by scripts/gen_installer_logo.py from branding/loro-cabeza.svg ({E} is the escape character).
LOGO: tuple[str, ...] = (
    # LOGO-BEGIN
    "{E}[0m                       {E}[38;2;192;96;72;48;2;216;96;72m▀{E}[0;38;2;240;48;48m▄{E}[0m{E}[0m",
    "{E}[0m                     {E}[0;38;2;24;192;96m▄{E}[38;2;96;144;72;48;2;192;96;72m▀{E}[38;2;255;72;48;48;2;240;48;48m▀{E}[38;2;240;48;48;48;2;240;72;48m▀{E}[0m{E}[0m",
    "{E}[0m                  {E}[0;38;2;48;192;96m▄{E}[0;38;2;24;192;96m▄{E}[0;38;2;48;168;96m▄{E}[38;2;120;144;72;48;2;216;96;72m▀{E}[38;2;255;48;48;48;2;240;48;48m▀{E}[38;2;240;72;48;48;2;240;72;48m▀{E}[38;2;255;72;48;48;2;240;48;48m▀{E}[0m   {E}[0;38;2;24;192;216m▄{E}[0;38;2;24;168;216m▄{E}[0m{E}[0m",
    "{E}[0m              {E}[0;38;2;24;192;96m▄{E}[0m {E}[0;38;2;24;168;96m▄{E}[38;2;24;168;96;48;2;48;192;96m▀{E}[38;2;48;192;96;48;2;24;192;96m▀{E}[38;2;24;192;96;48;2;48;168;96m▀{E}[38;2;144;120;72;48;2;216;72;48m▀{E}[38;2;255;48;48;48;2;240;48;48m▀{E}[38;2;240;72;48;48;2;255;72;72m▀{E}[38;2;240;72;48;48;2;255;48;48m▀{E}[0m {E}[0;38;2;24;192;216m▄{E}[38;2;24;168;216;48;2;24;192;216m▀▀{E}[38;2;24;192;240;48;2;24;192;216m▀{E}[0;38;2;24;168;216m▀{E}[0m{E}[0m",
    "{E}[0m              {E}[38;2;24;192;96;48;2;48;192;96m▀{E}[38;2;24;168;96;48;2;24;192;96m▀{E}[38;2;24;192;96;48;2;24;192;96m▀{E}[38;2;48;192;96;48;2;24;192;96m▀{E}[38;2;24;192;96;48;2;48;168;96m▀{E}[38;2;144;120;72;48;2;216;72;48m▀{E}[38;2;255;48;48;48;2;255;48;48m▀{E}[38;2;240;72;48;48;2;240;48;48m▀{E}[38;2;255;48;48;48;2;48;168;192m▀{E}[38;2;24;168;216;48;2;24;192;216m▀{E}[38;2;24;192;216;48;2;48;192;216m▀{E}[38;2;24;192;216;48;2;24;192;216m▀{E}[38;2;24;168;216;48;2;0;168;216m▀{E}[0;38;2;48;192;216m▀{E}[0;38;2;48;168;192m▀{E}[0m{E}[0m",
    "{E}[0m             {E}[0;38;2;144;216;168m▄{E}[38;2;48;192;96;48;2;24;192;96m▀{E}[38;2;24;168;96;48;2;24;168;96m▀{E}[38;2;48;168;96;48;2;24;168;96m▀{E}[38;2;24;192;96;48;2;24;192;96m▀{E}[38;2;120;144;72;48;2;192;72;48m▀{E}[38;2;255;48;48;48;2;255;72;72m▀{E}[38;2;240;48;48;48;2;72;168;192m▀{E}[38;2;48;168;192;48;2;0;192;216m▀{E}[38;2;24;192;240;48;2;48;168;192m▀{E}[38;2;24;168;216;48;2;144;192;120m▀{E}[38;2;24;168;216;48;2;255;192;24m▀{E}[38;2;72;192;192;48;2;255;192;24m▀{E}[0;38;2;255;192;24m▄{E}[0;38;2;255;216;48m▄{E}[38;2;240;192;48;48;2;255;216;48m▀{E}[0;38;2;255;216;48m▄{E}[0;38;2;240;192;24m▄{E}[0m{E}[0m",
    "{E}[0m         {E}[0;38;2;255;255;255m▄{E}[38;2;255;255;255;48;2;255;255;255m▀▀▀{E}[38;2;240;255;255;48;2;255;255;255m▀{E}[38;2;48;192;96;48;2;144;216;168m▀{E}[38;2;24;168;96;48;2;24;168;72m▀{E}[38;2;24;192;96;48;2;24;192;96m▀{E}[38;2;72;168;96;48;2;144;120;72m▀{E}[38;2;255;72;48;48;2;168;120;144m▀{E}[38;2;120;168;192;48;2;48;192;240m▀{E}[38;2;24;192;216;48;2;216;240;240m▀{E}[38;2;168;216;240;48;2;255;255;255m▀{E}[38;2;240;216;96;48;2;255;255;255m▀{E}[38;2;255;192;24;48;2;240;240;240m▀{E}[38;2;255;192;24;48;2;240;240;192m▀{E}[38;2;240;192;24;48;2;255;216;144m▀{E}[0;38;2;255;216;48m▀{E}[0;38;2;240;192;48m▀{E}[0;38;2;255;192;48m▀{E}[0;38;2;240;192;48m▀{E}[0m{E}[0m",
    "{E}[0m      {E}[0;38;2;255;255;255m▄{E}[38;2;255;255;255;48;2;255;255;255m▀▀▀▀▀▀▀{E}[38;2;240;240;240;48;2;255;255;255m▀{E}[38;2;72;192;120;48;2;216;240;240m▀{E}[38;2;24;168;72;48;2;72;168;96m▀{E}[38;2;144;120;96;48;2;168;192;192m▀{E}[38;2;120;192;240;48;2;240;255;255m▀{E}[38;2;240;240;255;48;2;255;255;255m▀{E}[38;2;255;255;255;48;2;240;255;255m▀{E}[38;2;240;255;255;48;2;255;255;255m▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀{E}[38;2;255;255;255;48;2;255;255;240m▀▀{E}[38;2;255;255;255;48;2;255;255;255m▀{E}[0;38;2;255;255;240m▄{E}[0m{E}[0m",
    "{E}[0m     {E}[38;2;255;255;255;48;2;255;255;255m▀▀{E}[38;2;255;255;255;48;2;240;240;240m▀▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀▀▀▀{E}[38;2;240;255;255;48;2;255;255;255m▀{E}[38;2;255;255;255;48;2;255;255;255m▀{E}[38;2;240;240;240;48;2;255;255;255m▀▀{E}[38;2;255;255;255;48;2;255;255;255m▀{E}[38;2;240;255;255;48;2;255;255;255m▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀▀▀▀{E}[38;2;255;255;255;48;2;240;240;240m▀▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀{E}[0m{E}[0m",
    "{E}[0m    {E}[38;2;255;255;255;48;2;255;255;255m▀▀▀{E}[38;2;255;255;255;48;2;192;192;192m▀{E}[38;2;255;255;255;48;2;96;120;120m▀{E}[38;2;255;255;255;48;2;72;96;96m▀{E}[38;2;255;255;255;48;2;72;72;72m▀{E}[38;2;240;240;240;48;2;48;72;72m▀{E}[38;2;240;240;240;48;2;48;48;72m▀{E}[38;2;240;240;240;48;2;48;48;48m▀▀{E}[38;2;240;240;240;48;2;24;48;48m▀▀▀▀{E}[38;2;240;240;240;48;2;48;48;48m▀▀{E}[38;2;240;240;240;48;2;48;48;72m▀{E}[38;2;240;240;240;48;2;48;72;72m▀{E}[38;2;255;255;255;48;2;72;72;72m▀{E}[38;2;255;255;255;48;2;72;96;96m▀{E}[38;2;255;255;255;48;2;96;120;120m▀{E}[38;2;255;255;255;48;2;192;192;192m▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀▀{E}[0m{E}[0m",
    "{E}[0m {E}[0;38;2;240;240;240m▄{E}[0;38;2;192;216;216m▄{E}[38;2;240;240;240;48;2;240;240;240m▀{E}[38;2;255;255;255;48;2;255;255;255m▀{E}[38;2;255;255;255;48;2;240;240;240m▀{E}[38;2;168;168;168;48;2;48;72;72m▀{E}[38;2;0;24;24;48;2;24;24;24m▀{E}[38;2;0;24;24;48;2;24;48;48m▀{E}[38;2;24;24;24;48;2;24;24;48m▀{E}[38;2;24;24;48;48;2;24;24;24m▀{E}[38;2;24;24;48;48;2;24;24;48m▀▀▀▀▀▀▀▀▀▀▀▀{E}[38;2;24;24;48;48;2;24;24;24m▀{E}[38;2;24;24;24;48;2;24;24;48m▀{E}[38;2;0;24;24;48;2;24;48;48m▀{E}[38;2;0;24;24;48;2;0;24;24m▀{E}[38;2;192;192;192;48;2;72;96;96m▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀{E}[38;2;240;240;240;48;2;240;240;240m▀{E}[0;38;2;192;216;216m▄{E}[0;38;2;240;240;240m▄{E}[0m{E}[0m",
    "{E}[38;2;255;255;255;48;2;255;255;255m▀▀{E}[38;2;216;216;216;48;2;216;240;240m▀{E}[38;2;240;240;240;48;2;240;240;240m▀{E}[38;2;255;255;255;48;2;255;255;255m▀{E}[38;2;240;240;240;48;2;240;240;240m▀{E}[38;2;48;48;72;48;2;48;48;72m▀{E}[38;2;24;24;48;48;2;24;24;48m▀{E}[38;2;24;24;48;48;2;24;24;24m▀{E}[38;2;24;48;48;48;2;48;120;144m▀{E}[38;2;48;120;144;48;2;72;255;255m▀{E}[38;2;24;72;72;48;2;48;144;168m▀{E}[38;2;24;24;48;48;2;24;24;24m▀{E}[38;2;24;24;48;48;2;24;24;48m▀▀{E}[38;2;24;24;48;48;2;0;24;48m▀▀▀▀{E}[38;2;24;24;48;48;2;24;24;48m▀▀{E}[38;2;24;24;48;48;2;24;24;24m▀{E}[38;2;24;72;72;48;2;48;144;168m▀{E}[38;2;48;120;144;48;2;72;255;255m▀{E}[38;2;24;48;48;48;2;48;120;144m▀{E}[38;2;24;24;48;48;2;24;24;24m▀{E}[38;2;24;24;24;48;2;24;24;48m▀{E}[38;2;72;72;72;48;2;72;72;72m▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀{E}[38;2;240;240;240;48;2;240;240;240m▀{E}[38;2;216;216;216;48;2;216;240;240m▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀{E}[0m",
    "{E}[38;2;255;255;255;48;2;255;255;255m▀▀{E}[38;2;240;240;240;48;2;240;240;240m▀▀{E}[38;2;255;255;255;48;2;255;255;255m▀{E}[38;2;240;240;240;48;2;240;240;240m▀{E}[38;2;48;48;72;48;2;48;48;72m▀{E}[38;2;24;24;48;48;2;24;24;48m▀{E}[38;2;24;24;24;48;2;24;24;24m▀{E}[38;2;48;120;144;48;2;48;120;144m▀{E}[38;2;72;240;240;48;2;72;240;240m▀{E}[38;2;48;144;168;48;2;48;168;168m▀{E}[38;2;24;24;24;48;2;24;24;24m▀{E}[38;2;24;24;48;48;2;24;48;48m▀{E}[38;2;24;24;48;48;2;192;144;48m▀{E}[38;2;96;96;48;48;2;255;192;24m▀{E}[38;2;144;120;48;48;2;255;216;72m▀▀{E}[38;2;96;96;48;48;2;255;192;24m▀{E}[38;2;24;24;48;48;2;192;144;48m▀{E}[38;2;24;24;48;48;2;24;48;48m▀{E}[38;2;24;24;24;48;2;24;24;24m▀{E}[38;2;48;144;168;48;2;48;168;168m▀{E}[38;2;72;240;240;48;2;72;240;240m▀{E}[38;2;48;120;144;48;2;48;120;144m▀{E}[38;2;24;24;24;48;2;24;24;24m▀{E}[38;2;24;24;48;48;2;24;24;48m▀{E}[38;2;72;72;72;48;2;72;72;72m▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀{E}[38;2;240;240;240;48;2;240;240;240m▀▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀{E}[0m",
    "{E}[38;2;255;255;255;48;2;255;255;255m▀▀{E}[38;2;240;240;240;48;2;216;240;240m▀{E}[38;2;240;240;240;48;2;240;240;240m▀{E}[38;2;255;255;255;48;2;255;255;255m▀{E}[38;2;240;240;240;48;2;240;240;240m▀{E}[38;2;48;48;72;48;2;48;48;72m▀{E}[38;2;24;24;48;48;2;24;24;48m▀{E}[38;2;24;24;24;48;2;24;24;48m▀{E}[38;2;48;96;120;48;2;24;48;48m▀{E}[38;2;72;255;255;48;2;48;120;120m▀{E}[38;2;48;144;168;48;2;24;48;72m▀{E}[38;2;0;0;24;48;2;48;48;48m▀{E}[38;2;144;120;48;48;2;240;192;48m▀{E}[38;2;255;192;24;48;2;240;192;24m▀{E}[38;2;240;168;24;48;2;240;192;24m▀{E}[38;2;240;216;72;48;2;240;216;72m▀▀{E}[38;2;240;168;24;48;2;240;192;24m▀{E}[38;2;255;192;24;48;2;240;192;24m▀{E}[38;2;144;120;48;48;2;240;168;48m▀{E}[38;2;0;0;24;48;2;24;24;48m▀{E}[38;2;48;144;168;48;2;24;48;72m▀{E}[38;2;72;255;255;48;2;48;120;120m▀{E}[38;2;48;96;120;48;2;24;48;48m▀{E}[38;2;24;24;24;48;2;24;24;48m▀{E}[38;2;24;24;48;48;2;24;24;24m▀{E}[38;2;72;72;72;48;2;72;72;72m▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀{E}[38;2;240;240;240;48;2;240;240;240m▀{E}[38;2;240;240;240;48;2;216;240;240m▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀{E}[0m",
    "{E}[0;38;2;255;255;255m▀{E}[38;2;255;255;255;48;2;240;240;240m▀{E}[38;2;216;216;216;48;2;192;216;216m▀{E}[38;2;240;240;240;48;2;240;240;240m▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀{E}[38;2;72;96;96;48;2;216;216;216m▀{E}[38;2;0;24;24;48;2;48;48;48m▀{E}[38;2;24;48;48;48;2;0;24;24m▀{E}[38;2;24;24;48;48;2;0;24;24m▀{E}[38;2;24;24;24;48;2;0;24;24m▀{E}[38;2;24;24;48;48;2;0;0;24m▀{E}[38;2;72;72;48;48;2;72;72;48m▀{E}[38;2;255;192;24;48;2;255;192;48m▀{E}[38;2;240;192;48;48;2;240;192;48m▀{E}[38;2;240;192;24;48;2;240;192;24m▀{E}[38;2;240;216;72;48;2;240;216;72m▀▀{E}[38;2;240;192;24;48;2;240;192;24m▀{E}[38;2;240;192;48;48;2;240;192;48m▀{E}[38;2;255;192;24;48;2;255;192;48m▀{E}[38;2;72;72;48;48;2;72;72;48m▀{E}[38;2;24;24;48;48;2;0;0;24m▀{E}[38;2;24;24;24;48;2;0;24;24m▀{E}[38;2;24;24;48;48;2;0;24;24m▀{E}[38;2;24;48;48;48;2;0;24;24m▀{E}[38;2;0;0;24;48;2;48;48;72m▀{E}[38;2;96;96;120;48;2;216;216;216m▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀{E}[38;2;240;240;240;48;2;240;240;240m▀{E}[38;2;216;216;216;48;2;192;216;216m▀{E}[38;2;255;255;255;48;2;240;240;240m▀{E}[0;38;2;255;255;255m▀{E}[0m",
    "{E}[0m   {E}[0;38;2;240;240;240m▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀▀{E}[38;2;240;240;240;48;2;255;255;255m▀{E}[38;2;168;168;168;48;2;255;255;255m▀{E}[38;2;144;144;144;48;2;255;255;255m▀▀{E}[38;2;144;144;168;48;2;255;255;255m▀{E}[38;2;216;216;192;48;2;255;255;240m▀{E}[38;2;240;192;24;48;2;240;168;48m▀{E}[38;2;240;192;48;48;2;240;168;24m▀{E}[38;2;240;192;24;48;2;240;192;48m▀{E}[38;2;240;192;48;48;2;240;192;24m▀▀{E}[38;2;240;192;24;48;2;240;192;48m▀{E}[38;2;240;192;48;48;2;240;168;24m▀{E}[38;2;240;192;24;48;2;240;168;48m▀{E}[38;2;216;216;192;48;2;255;255;240m▀{E}[38;2;144;144;168;48;2;255;255;255m▀{E}[38;2;144;144;144;48;2;255;255;255m▀▀{E}[38;2;168;168;168;48;2;255;255;255m▀{E}[38;2;240;240;240;48;2;255;255;255m▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀▀{E}[0;38;2;240;240;240m▀{E}[0m{E}[0m",
    "{E}[0m    {E}[0;38;2;255;255;255m▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀▀{E}[38;2;240;240;240;48;2;255;255;255m▀▀▀▀{E}[38;2;255;255;255;48;2;255;255;255m▀{E}[38;2;240;192;96;48;2;255;240;216m▀{E}[38;2;240;144;0;48;2;240;168;24m▀{E}[38;2;240;168;24;48;2;240;144;24m▀{E}[38;2;240;192;48;48;2;240;168;24m▀▀{E}[38;2;240;168;24;48;2;240;144;24m▀{E}[38;2;240;144;0;48;2;240;168;24m▀{E}[38;2;240;192;96;48;2;255;240;216m▀{E}[38;2;255;255;255;48;2;255;255;255m▀{E}[38;2;240;240;240;48;2;255;255;255m▀▀▀▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀▀{E}[0;38;2;255;255;255m▀{E}[0m{E}[0m",
    "{E}[0m      {E}[0;38;2;255;255;255m▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀▀▀▀▀▀{E}[38;2;240;240;192;48;2;255;255;255m▀{E}[38;2;240;168;48;48;2;255;240;240m▀{E}[38;2;240;144;24;48;2;240;240;192m▀▀{E}[38;2;240;168;48;48;2;255;240;240m▀{E}[38;2;240;240;192;48;2;255;255;255m▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀▀▀▀▀▀{E}[0;38;2;255;255;255m▀{E}[0m{E}[0m",
    "{E}[0m         {E}[0;38;2;255;255;255m▀▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀▀▀▀{E}[38;2;255;255;255;48;2;255;255;240m▀▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀▀▀▀{E}[0;38;2;255;255;255m▀▀{E}[0m{E}[0m",
# LOGO-END
)


# ---------------------------------------------------------------- terminal

class Terminal:
    """Colours and cursor control, only when the output is a terminal that understands them."""

    def __init__(self, stream=None) -> None:
        self.stream = stream or sys.stdout
        self.interactive = bool(self.stream.isatty() and sys.stdin.isatty())
        self.columns = shutil.get_terminal_size((80, 24)).columns
        self.color = bool(self.stream.isatty() and "NO_COLOR" not in os.environ and os.environ.get("TERM") != "dumb")
        self.truecolor = self.color and os.environ.get("COLORTERM", "").lower() in ("truecolor", "24bit")
        if self.color and sys.platform == "win32":
            self.color = _enable_windows_vt()
            self.truecolor = self.color and (self.truecolor or _windows_has_truecolor())

    def paint(self, text: str, code: str) -> str:
        return f"\x1b[{code}m{text}\x1b[0m" if self.color else text

    def bold(self, text: str) -> str:
        return self.paint(text, "1")

    def dim(self, text: str) -> str:
        return self.paint(text, "2")

    def green(self, text: str) -> str:
        return self.paint(text, "32")

    def yellow(self, text: str) -> str:
        return self.paint(text, "33")

    def red(self, text: str) -> str:
        return self.paint(text, "31")

    def accent(self, text: str) -> str:
        return self.paint(text, "38;2;125;152;255" if self.truecolor else "36")

    def write(self, text: str = "") -> None:
        self.stream.write(text + "\n")
        self.stream.flush()

    def raw(self, text: str) -> None:
        if self.color:
            self.stream.write(text)
            self.stream.flush()


def _enable_windows_vt() -> bool:
    """Turn on ANSI escapes in the Windows console (Windows 10 and later)."""
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        handle = kernel32.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        return bool(kernel32.SetConsoleMode(handle, mode.value | 0x0004))
    except Exception:
        return False


def _windows_has_truecolor() -> bool:
    """Windows Terminal, VS Code and ConEmu draw 24-bit colour; the old console host does not."""
    return bool(os.environ.get("WT_SESSION") or os.environ.get("TERM_PROGRAM") or os.environ.get("CONEMUANSI") == "ON")


def read_key() -> str:
    """One key press: `up`, `down`, `space`, `enter`, `esc`, `ctrl-c`, or the character itself."""
    if sys.platform == "win32":
        import msvcrt

        char = msvcrt.getwch()  # type: ignore[attr-defined]
        if char in ("\x00", "\xe0"):
            return {"H": "up", "P": "down"}.get(msvcrt.getwch(), "")  # type: ignore[attr-defined]
        return {"\r": "enter", "\n": "enter", " ": "space", "\x03": "ctrl-c", "\x1b": "esc"}.get(char, char)
    import select
    import termios
    import tty

    fd = sys.stdin.fileno()
    saved = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        char = os.read(fd, 1).decode("utf-8", "ignore")
        if char == "\x1b":
            if select.select([fd], [], [], 0.05)[0]:
                rest = os.read(fd, 2).decode("utf-8", "ignore")
                return {"[A": "up", "[B": "down", "OA": "up", "OB": "down"}.get(rest, "")
            return "esc"
        return {"\r": "enter", "\n": "enter", " ": "space", "\x03": "ctrl-c", "\x04": "ctrl-c"}.get(char, char)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, saved)


@dataclass
class Choice:
    label: str
    hint: str = ""
    checked: bool = False


def checklist(term: Terminal, title: str, choices: list[Choice], keys: Callable[[], str] = read_key) -> list[bool]:
    """Arrows move, space ticks, Enter accepts. Without a terminal the defaults stand."""
    if not term.interactive:
        return [choice.checked for choice in choices]
    term.write(term.bold(title))
    term.write(term.dim(i18n.t("Arrows move, Space ticks or unticks, Enter accepts.")))
    cursor = 0

    def draw(first: bool) -> None:
        if not first:
            term.raw(f"\x1b[{len(choices)}A")
        width = max(24, term.columns - 1)  # a row that wraps would break the redraw: it must fit one line
        for index, choice in enumerate(choices):
            mark = term.green("◼") if choice.checked else term.dim("◻")
            text = choice.label[: width - 6]
            label = term.bold(text) if index == cursor else text
            pointer = term.accent("❯") if index == cursor else " "
            room = width - 6 - len(text) - 2
            hint = choice.hint if len(choice.hint) <= room else choice.hint[: max(0, room - 1)] + "…"
            shown = f"  {term.dim(hint)}" if choice.hint and room >= 8 else ""
            term.raw("\x1b[2K")
            term.write(f"  {pointer} {mark} {label}{shown}")

    term.raw("\x1b[?25l")
    try:
        draw(True)
        while True:
            key = keys()
            if key == "up":
                cursor = (cursor - 1) % len(choices)
            elif key == "down":
                cursor = (cursor + 1) % len(choices)
            elif key == "space":
                choices[cursor].checked = not choices[cursor].checked
            elif key == "enter":
                break
            elif key in ("ctrl-c", "esc"):
                raise KeyboardInterrupt
            draw(False)
    finally:
        term.raw("\x1b[?25h")
    term.write()
    return [choice.checked for choice in choices]


# ---------------------------------------------------------------- checks

@dataclass
class Check:
    ok: bool
    label: str
    detail: str = ""
    blocking: bool = False


def run_checks(port: int, config_file: Path | None = None, *, starting: bool = True) -> list[Check]:
    """What Loro needs from this computer. Only an old Python blocks; the rest is a warning with its consequence."""
    checks = []
    version = sys.version_info
    python_ok = (version.major, version.minor) >= MIN_PYTHON
    checks.append(Check(python_ok, f"Python {version.major}.{version.minor}.{version.micro}",
                        "" if python_ok else i18n.t("Loro needs Python 3.11 or newer."), blocking=True))
    git = find_program("git")
    checks.append(Check(bool(git), "git", "" if git else i18n.t(
        "Without git Loro cannot make working copies, show changes or apply patches."
    )))
    found = [name for command, name in AGENT_CLIS if find_program(command)]
    checks.append(Check(bool(found), i18n.t("Agent: {}", ", ".join(found)) if found else i18n.t("No agent found"),
                        "" if found else i18n.t("Install Claude Code, Codex, OpenCode or Antigravity and sign in.")))
    if not port_is_open(port):
        checks.append(Check(True, i18n.t("Port {} is free", port)))
    elif loro_answers(port):
        checks.append(Check(True, i18n.t("Port {} is in use: Loro may already be running", port)))
    else:
        checks.append(Check(False, i18n.t("Port {} is used by another program", port),
                            i18n.t("Close it, or give Loro another port: set \"port\" in {} and run the installer again.",
                                   str(config_file or "config.json")), blocking=starting))  # not starting: nothing to block
    return checks


def port_is_open(port: int, host: str = "127.0.0.1") -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.5):
            return True
    except OSError:
        return False


def loro_answers(port: int) -> bool:
    """Is it Loro that answers on this port (and not some other program that happens to use it)? Its welcome page is public."""
    context = ssl._create_unverified_context()  # noqa: S323 - this very computer, to read one public page
    for scheme in ("http", "https"):
        try:
            with urllib.request.urlopen(f"{scheme}://127.0.0.1:{port}/welcome", timeout=2, context=context) as reply:  # noqa: S310
                return "<title>Welcome to Loro</title>" in reply.read(4096).decode("utf-8", "replace")
        except (OSError, ValueError):
            continue
    return False


# ---------------------------------------------------------------- git (Windows)

def git_offer() -> bool:
    """A clean Windows has neither Git nor a way to get it except `winget`: offer it when it is missing."""
    return sys.platform == "win32" and not find_program("git") and bool(shutil.which("winget"))


def install_git() -> tuple[bool, str]:
    """Install Git for Windows with winget and put it on this process's PATH, so the server started next finds it."""
    try:
        done = subprocess.run(["winget", "install", "-e", "--id", "Git.Git", "--silent", "--accept-package-agreements",
                               "--accept-source-agreements"], capture_output=True, text=True, encoding="oem", errors="replace", timeout=900)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)
    if done.returncode != 0:
        return False, (done.stdout + done.stderr).strip()[-300:]
    found = find_program("git")
    if found:
        os.environ["PATH"] = os.pathsep.join([str(Path(found).parent), os.environ.get("PATH", "")])
    return bool(found), ""


# ---------------------------------------------------------------- start

def _headless_by_default() -> bool:
    """A Linux session without a display (a server) has no tray to draw the icon on."""
    return sys.platform.startswith("linux") and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def start_server(cfg_mgr: ConfigManager) -> tuple[subprocess.Popen[bytes], Path]:
    """Start the server detached from this terminal; what it prints goes to `setup-start.log` in the data folder."""
    log_path = cfg_mgr.data_dir / "setup-start.log"
    command = [*server_command(), "--data-dir", str(cfg_mgr.data_dir)]
    if _headless_by_default():
        command.append("--headless")
    options: dict[str, object] = {}
    if sys.platform == "win32":
        # This process IS the server and its output goes to the log read below: `--foreground` stops `loro` from handing itself
        # over to a windowless copy (that is for a person typing `loro`), and no console window opens for the interpreter.
        command.append("--foreground")
        options["creationflags"] = 0x00000200 | 0x08000000  # CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW
    else:
        options["start_new_session"] = True
    log = open(log_path, "wb")  # noqa: SIM115 - stays open for the life of the child
    env = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"}
    process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, env=env,
                               **options)  # type: ignore[call-overload]
    return process, log_path


_SETUP_URL = re.compile(r"Setup UI\s*:\s*(\S+)")


def wait_for_setup_url(process: subprocess.Popen[bytes], log_path: Path, port: int,
                       timeout: float = START_TIMEOUT_SECONDS) -> str:
    """The address the server printed for the owner's browser (it carries the one-time ticket), or `""`."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            return ""
        match = _SETUP_URL.search(log_path.read_text(encoding="utf-8", errors="replace")) if log_path.is_file() else None
        if match and port_is_open(port):
            return match.group(1)
        time.sleep(0.25)
    return ""


# ---------------------------------------------------------------- the wizard

def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="loro setup", description="Guided installation of Loro.")
    parser.add_argument("-y", "--yes", action="store_true", help="Do not ask: use the defaults and the options given.")
    parser.add_argument("--autostart", action=argparse.BooleanOptionalAction, default=None,
                        help="Start Loro when you log in.")
    parser.add_argument("--keep-awake", action=argparse.BooleanOptionalAction, default=None,
                        help="Keep the computer from sleeping while Loro runs.")
    parser.add_argument("--open-browser", action=argparse.BooleanOptionalAction, default=None,
                        help="Open the welcome page when it is ready.")
    parser.add_argument("--no-start", action="store_true", help="Do not start the server now.")
    parser.add_argument("--no-logo", action="store_true", help="Do not draw the parrot (the install script already did).")
    parser.add_argument("--data-dir", type=Path, default=None, help="Configuration folder (tests and trials).")
    return parser.parse_args(argv)


def _pick_language() -> None:
    wanted = os.environ.get("LORO_LANG", "") or os.environ.get("LC_ALL", "") or os.environ.get("LC_MESSAGES", "") \
        or os.environ.get("LANG", "")
    if not wanted and sys.platform == "win32":
        import locale
        import warnings

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            wanted = locale.getdefaultlocale()[0] or ""  # the one call that reads the Windows UI language
    i18n.set_language("es" if wanted.lower().startswith("es") else "en")


def print_logo(term: Terminal, *, art: bool = True) -> None:
    if art and term.truecolor:
        for line in LOGO:
            term.write(line.replace("{E}", "\x1b"))
        term.write()
    term.write(f"  {term.bold('Loro')} {term.dim(__version__)}  {term.dim(platform.system() + ' ' + platform.machine())}")
    term.write()


def run(argv: list[str], term: Terminal | None = None) -> int:
    args = parse_args(argv)
    _pick_language()
    term = term or Terminal()
    cfg_mgr = ConfigManager(data_dir=args.data_dir)
    port = cfg_mgr.config.port
    print_logo(term, art=not args.no_logo)

    term.write(term.bold(i18n.t("What Loro needs")))
    checks = run_checks(port, cfg_mgr.config_file, starting=not args.no_start)
    for check in checks:
        mark = term.green("✓") if check.ok else (term.red("✗") if check.blocking else term.yellow("!"))
        term.write(f"  {mark} {check.label}" + (f"  {term.dim(check.detail)}" if check.detail else ""))
    term.write()
    if any(c.blocking and not c.ok for c in checks):
        term.write(term.red(i18n.t("Fix what is marked ✗ and run the installer again.")))
        return 1

    asking = term.interactive and not args.yes
    defaults = [
        Choice(i18n.t("Start Loro when I log in"), i18n.t("recommended"),
               True if args.autostart is None else args.autostart),
        Choice(i18n.t("Keep this computer awake while Loro runs"), i18n.t("for servers and laptops left alone"),
               bool(args.keep_awake)),
        Choice(i18n.t("Open the welcome page when it is ready"), "",
               True if args.open_browser is None else args.open_browser),
    ]
    offer_git = git_offer()
    if offer_git:  # only ticked when a person answers: `--yes` never installs system software it was not asked for
        defaults.append(Choice(i18n.t("Install Git (recommended)"), i18n.t("for working copies, changes and patches"), asking))
    if asking:
        try:
            answers = checklist(term, i18n.t("What do you want?"), defaults)
        except KeyboardInterrupt:
            term.write(term.yellow(i18n.t("Cancelled. Nothing was changed.")))
            return 130
    else:
        answers = [choice.checked for choice in defaults]
    autostart, keep_awake, open_browser = answers[:3]
    if offer_git and answers[3]:
        term.write(f"  {term.dim('…')} {i18n.t('Installing Git with winget (about a minute)')}")
        ok, detail = install_git()
        term.write(f"  {term.green('✓') if ok else term.yellow('!')} "
                   + (i18n.t("Git installed") if ok else i18n.t("Git could not be installed: {}", detail or "winget")))

    if keep_awake != cfg_mgr.config.keep_awake:
        cfg_mgr.update({"keep_awake": keep_awake})
        term.write(f"  {term.green('✓')} {i18n.t('Keep awake: {}', i18n.t('on') if keep_awake else i18n.t('off'))}")
    if autostart:
        ok, message = enable_autostart(load=False)
        term.write(f"  {term.green('✓') if ok else term.red('✗')} {i18n.t('Start at login')}  {term.dim(message)}")
    elif is_autostart_enabled():
        term.write(f"  {term.dim('·')} {i18n.t('Start at login stays as it was')}")

    if args.no_start:
        term.write()
        term.write(i18n.t("Done. Start it with: loro"))
        return 0

    url = ""
    running = running_loro.refresh(port, cfg_mgr.config.api_token, cfg_mgr.data_dir) if loro_answers(port) else ""
    if running == "current":
        term.write(f"  {term.green('✓')} {i18n.t('Loro was already running')}")
    elif running == "restarted":
        term.write(f"  {term.green('✓')} {i18n.t('Loro was restarted with the new version')}")
    elif running == "busy":
        term.write(f"  {term.yellow('!')} {i18n.t('An older Loro is running a task: restart Loro when it ends, to finish the update.')}")
    elif running == "other":
        term.write(f"  {term.yellow('!')} {i18n.t('Another Loro is already running: quit it from its icon and open Loro again to use this version.')}")
    else:
        term.write(f"  {term.dim('…')} {i18n.t('Starting Loro')}")
        process, log_path = start_server(cfg_mgr)
        url = wait_for_setup_url(process, log_path, port)
        if not url:
            term.write(f"  {term.red('✗')} {i18n.t('Loro did not start. The log is in {}', log_path)}")
            return 1
        term.write(f"  {term.green('✓')} {i18n.t('Loro is running')}")

    term.write()
    term.write(term.bold(i18n.t("Ready.")))
    if url:
        term.write(f"  {i18n.t('Welcome page')}: {term.accent(url)}")
        if open_browser and not _headless_by_default():
            webbrowser.open(url)
    else:
        term.write(f"  {i18n.t('Open Loro from its icon in the menu bar or the tray.')}")
    term.write(f"  {i18n.t('Connect your phone with the QR code in Settings.')}")
    term.write(f"  {term.dim(i18n.t('To remove it: run the installer again with --uninstall.'))}")
    return 0
