#!/bin/sh
# Loro installer for macOS and Linux.
#
#   curl -fsSL <address>/install.sh | sh
#   curl -fsSL <address>/install.sh | sh -s -- --yes --no-autostart
#
# It needs Python 3.11 or newer and nothing else: it makes an isolated environment, installs Loro in it and hands
# over to `loro setup`, which asks what you want and starts the server. Run it again to update.
# Windows: install.ps1.

set -eu

# Where Loro comes from (a pip requirement: a package name, a git URL or a folder). Set it when publishing.
DEFAULT_SOURCE="https://github.com/Izanx/Loro/archive/refs/heads/main.zip"
RELEASES_API="https://api.github.com/repos/Izanx/Loro/releases?per_page=1"

LORO_HOME="${LORO_HOME:-$HOME/.loro}"
BIN_DIR="${LORO_BIN_DIR:-$HOME/.local/bin}"
SOURCE="${LORO_SOURCE:-}"
PYTHON_BIN="${LORO_PYTHON:-}"
ASSUME_YES=0
UNINSTALL=0
PURGE=0
SETUP_ARGS="--no-logo"

# ---------------------------------------------------------------- texts (Spanish when the system is in Spanish)

case "${LORO_LANG:-${LC_ALL:-${LC_MESSAGES:-${LANG:-}}}}" in
  es*|ES*) LANG_ES=1 ;;
  *) LANG_ES=0 ;;
esac

t() { # t "English" "Español"
  if [ "$LANG_ES" = 1 ]; then printf '%s' "$2"; else printf '%s' "$1"; fi
}

# ---------------------------------------------------------------- looks

if [ -t 1 ] && [ -z "${NO_COLOR:-}" ] && [ "${TERM:-}" != "dumb" ]; then
  ESC=$(printf '\033')
  BOLD="${ESC}[1m"; DIM="${ESC}[2m"; GREEN="${ESC}[32m"; YELLOW="${ESC}[33m"; RED="${ESC}[31m"; RESET="${ESC}[0m"
  case "${COLORTERM:-}" in truecolor|24bit) TRUECOLOR=1 ;; *) TRUECOLOR=0 ;; esac
  INTERACTIVE_OUT=1
else
  ESC=$(printf '\033')
  BOLD=""; DIM=""; GREEN=""; YELLOW=""; RED=""; RESET=""; TRUECOLOR=0; INTERACTIVE_OUT=0
fi

print_logo() {
  [ "$TRUECOLOR" = 1 ] || return 0
  sed -e '/^# LOGO-/d' -e "s/{E}/${ESC}/g" <<'LOGO_EOF'
# LOGO-BEGIN
{E}[0m                       {E}[38;2;192;96;72;48;2;216;96;72m▀{E}[0;38;2;240;48;48m▄{E}[0m{E}[0m
{E}[0m                     {E}[0;38;2;24;192;96m▄{E}[38;2;96;144;72;48;2;192;96;72m▀{E}[38;2;255;72;48;48;2;240;48;48m▀{E}[38;2;240;48;48;48;2;240;72;48m▀{E}[0m{E}[0m
{E}[0m                  {E}[0;38;2;48;192;96m▄{E}[0;38;2;24;192;96m▄{E}[0;38;2;48;168;96m▄{E}[38;2;120;144;72;48;2;216;96;72m▀{E}[38;2;255;48;48;48;2;240;48;48m▀{E}[38;2;240;72;48;48;2;240;72;48m▀{E}[38;2;255;72;48;48;2;240;48;48m▀{E}[0m   {E}[0;38;2;24;192;216m▄{E}[0;38;2;24;168;216m▄{E}[0m{E}[0m
{E}[0m              {E}[0;38;2;24;192;96m▄{E}[0m {E}[0;38;2;24;168;96m▄{E}[38;2;24;168;96;48;2;48;192;96m▀{E}[38;2;48;192;96;48;2;24;192;96m▀{E}[38;2;24;192;96;48;2;48;168;96m▀{E}[38;2;144;120;72;48;2;216;72;48m▀{E}[38;2;255;48;48;48;2;240;48;48m▀{E}[38;2;240;72;48;48;2;255;72;72m▀{E}[38;2;240;72;48;48;2;255;48;48m▀{E}[0m {E}[0;38;2;24;192;216m▄{E}[38;2;24;168;216;48;2;24;192;216m▀▀{E}[38;2;24;192;240;48;2;24;192;216m▀{E}[0;38;2;24;168;216m▀{E}[0m{E}[0m
{E}[0m              {E}[38;2;24;192;96;48;2;48;192;96m▀{E}[38;2;24;168;96;48;2;24;192;96m▀{E}[38;2;24;192;96;48;2;24;192;96m▀{E}[38;2;48;192;96;48;2;24;192;96m▀{E}[38;2;24;192;96;48;2;48;168;96m▀{E}[38;2;144;120;72;48;2;216;72;48m▀{E}[38;2;255;48;48;48;2;255;48;48m▀{E}[38;2;240;72;48;48;2;240;48;48m▀{E}[38;2;255;48;48;48;2;48;168;192m▀{E}[38;2;24;168;216;48;2;24;192;216m▀{E}[38;2;24;192;216;48;2;48;192;216m▀{E}[38;2;24;192;216;48;2;24;192;216m▀{E}[38;2;24;168;216;48;2;0;168;216m▀{E}[0;38;2;48;192;216m▀{E}[0;38;2;48;168;192m▀{E}[0m{E}[0m
{E}[0m             {E}[0;38;2;144;216;168m▄{E}[38;2;48;192;96;48;2;24;192;96m▀{E}[38;2;24;168;96;48;2;24;168;96m▀{E}[38;2;48;168;96;48;2;24;168;96m▀{E}[38;2;24;192;96;48;2;24;192;96m▀{E}[38;2;120;144;72;48;2;192;72;48m▀{E}[38;2;255;48;48;48;2;255;72;72m▀{E}[38;2;240;48;48;48;2;72;168;192m▀{E}[38;2;48;168;192;48;2;0;192;216m▀{E}[38;2;24;192;240;48;2;48;168;192m▀{E}[38;2;24;168;216;48;2;144;192;120m▀{E}[38;2;24;168;216;48;2;255;192;24m▀{E}[38;2;72;192;192;48;2;255;192;24m▀{E}[0;38;2;255;192;24m▄{E}[0;38;2;255;216;48m▄{E}[38;2;240;192;48;48;2;255;216;48m▀{E}[0;38;2;255;216;48m▄{E}[0;38;2;240;192;24m▄{E}[0m{E}[0m
{E}[0m         {E}[0;38;2;255;255;255m▄{E}[38;2;255;255;255;48;2;255;255;255m▀▀▀{E}[38;2;240;255;255;48;2;255;255;255m▀{E}[38;2;48;192;96;48;2;144;216;168m▀{E}[38;2;24;168;96;48;2;24;168;72m▀{E}[38;2;24;192;96;48;2;24;192;96m▀{E}[38;2;72;168;96;48;2;144;120;72m▀{E}[38;2;255;72;48;48;2;168;120;144m▀{E}[38;2;120;168;192;48;2;48;192;240m▀{E}[38;2;24;192;216;48;2;216;240;240m▀{E}[38;2;168;216;240;48;2;255;255;255m▀{E}[38;2;240;216;96;48;2;255;255;255m▀{E}[38;2;255;192;24;48;2;240;240;240m▀{E}[38;2;255;192;24;48;2;240;240;192m▀{E}[38;2;240;192;24;48;2;255;216;144m▀{E}[0;38;2;255;216;48m▀{E}[0;38;2;240;192;48m▀{E}[0;38;2;255;192;48m▀{E}[0;38;2;240;192;48m▀{E}[0m{E}[0m
{E}[0m      {E}[0;38;2;255;255;255m▄{E}[38;2;255;255;255;48;2;255;255;255m▀▀▀▀▀▀▀{E}[38;2;240;240;240;48;2;255;255;255m▀{E}[38;2;72;192;120;48;2;216;240;240m▀{E}[38;2;24;168;72;48;2;72;168;96m▀{E}[38;2;144;120;96;48;2;168;192;192m▀{E}[38;2;120;192;240;48;2;240;255;255m▀{E}[38;2;240;240;255;48;2;255;255;255m▀{E}[38;2;255;255;255;48;2;240;255;255m▀{E}[38;2;240;255;255;48;2;255;255;255m▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀{E}[38;2;255;255;255;48;2;255;255;240m▀▀{E}[38;2;255;255;255;48;2;255;255;255m▀{E}[0;38;2;255;255;240m▄{E}[0m{E}[0m
{E}[0m     {E}[38;2;255;255;255;48;2;255;255;255m▀▀{E}[38;2;255;255;255;48;2;240;240;240m▀▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀▀▀▀{E}[38;2;240;255;255;48;2;255;255;255m▀{E}[38;2;255;255;255;48;2;255;255;255m▀{E}[38;2;240;240;240;48;2;255;255;255m▀▀{E}[38;2;255;255;255;48;2;255;255;255m▀{E}[38;2;240;255;255;48;2;255;255;255m▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀▀▀▀{E}[38;2;255;255;255;48;2;240;240;240m▀▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀{E}[0m{E}[0m
{E}[0m    {E}[38;2;255;255;255;48;2;255;255;255m▀▀▀{E}[38;2;255;255;255;48;2;192;192;192m▀{E}[38;2;255;255;255;48;2;96;120;120m▀{E}[38;2;255;255;255;48;2;72;96;96m▀{E}[38;2;255;255;255;48;2;72;72;72m▀{E}[38;2;240;240;240;48;2;48;72;72m▀{E}[38;2;240;240;240;48;2;48;48;72m▀{E}[38;2;240;240;240;48;2;48;48;48m▀▀{E}[38;2;240;240;240;48;2;24;48;48m▀▀▀▀{E}[38;2;240;240;240;48;2;48;48;48m▀▀{E}[38;2;240;240;240;48;2;48;48;72m▀{E}[38;2;240;240;240;48;2;48;72;72m▀{E}[38;2;255;255;255;48;2;72;72;72m▀{E}[38;2;255;255;255;48;2;72;96;96m▀{E}[38;2;255;255;255;48;2;96;120;120m▀{E}[38;2;255;255;255;48;2;192;192;192m▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀▀{E}[0m{E}[0m
{E}[0m {E}[0;38;2;240;240;240m▄{E}[0;38;2;192;216;216m▄{E}[38;2;240;240;240;48;2;240;240;240m▀{E}[38;2;255;255;255;48;2;255;255;255m▀{E}[38;2;255;255;255;48;2;240;240;240m▀{E}[38;2;168;168;168;48;2;48;72;72m▀{E}[38;2;0;24;24;48;2;24;24;24m▀{E}[38;2;0;24;24;48;2;24;48;48m▀{E}[38;2;24;24;24;48;2;24;24;48m▀{E}[38;2;24;24;48;48;2;24;24;24m▀{E}[38;2;24;24;48;48;2;24;24;48m▀▀▀▀▀▀▀▀▀▀▀▀{E}[38;2;24;24;48;48;2;24;24;24m▀{E}[38;2;24;24;24;48;2;24;24;48m▀{E}[38;2;0;24;24;48;2;24;48;48m▀{E}[38;2;0;24;24;48;2;0;24;24m▀{E}[38;2;192;192;192;48;2;72;96;96m▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀{E}[38;2;240;240;240;48;2;240;240;240m▀{E}[0;38;2;192;216;216m▄{E}[0;38;2;240;240;240m▄{E}[0m{E}[0m
{E}[38;2;255;255;255;48;2;255;255;255m▀▀{E}[38;2;216;216;216;48;2;216;240;240m▀{E}[38;2;240;240;240;48;2;240;240;240m▀{E}[38;2;255;255;255;48;2;255;255;255m▀{E}[38;2;240;240;240;48;2;240;240;240m▀{E}[38;2;48;48;72;48;2;48;48;72m▀{E}[38;2;24;24;48;48;2;24;24;48m▀{E}[38;2;24;24;48;48;2;24;24;24m▀{E}[38;2;24;48;48;48;2;48;120;144m▀{E}[38;2;48;120;144;48;2;72;255;255m▀{E}[38;2;24;72;72;48;2;48;144;168m▀{E}[38;2;24;24;48;48;2;24;24;24m▀{E}[38;2;24;24;48;48;2;24;24;48m▀▀{E}[38;2;24;24;48;48;2;0;24;48m▀▀▀▀{E}[38;2;24;24;48;48;2;24;24;48m▀▀{E}[38;2;24;24;48;48;2;24;24;24m▀{E}[38;2;24;72;72;48;2;48;144;168m▀{E}[38;2;48;120;144;48;2;72;255;255m▀{E}[38;2;24;48;48;48;2;48;120;144m▀{E}[38;2;24;24;48;48;2;24;24;24m▀{E}[38;2;24;24;24;48;2;24;24;48m▀{E}[38;2;72;72;72;48;2;72;72;72m▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀{E}[38;2;240;240;240;48;2;240;240;240m▀{E}[38;2;216;216;216;48;2;216;240;240m▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀{E}[0m
{E}[38;2;255;255;255;48;2;255;255;255m▀▀{E}[38;2;240;240;240;48;2;240;240;240m▀▀{E}[38;2;255;255;255;48;2;255;255;255m▀{E}[38;2;240;240;240;48;2;240;240;240m▀{E}[38;2;48;48;72;48;2;48;48;72m▀{E}[38;2;24;24;48;48;2;24;24;48m▀{E}[38;2;24;24;24;48;2;24;24;24m▀{E}[38;2;48;120;144;48;2;48;120;144m▀{E}[38;2;72;240;240;48;2;72;240;240m▀{E}[38;2;48;144;168;48;2;48;168;168m▀{E}[38;2;24;24;24;48;2;24;24;24m▀{E}[38;2;24;24;48;48;2;24;48;48m▀{E}[38;2;24;24;48;48;2;192;144;48m▀{E}[38;2;96;96;48;48;2;255;192;24m▀{E}[38;2;144;120;48;48;2;255;216;72m▀▀{E}[38;2;96;96;48;48;2;255;192;24m▀{E}[38;2;24;24;48;48;2;192;144;48m▀{E}[38;2;24;24;48;48;2;24;48;48m▀{E}[38;2;24;24;24;48;2;24;24;24m▀{E}[38;2;48;144;168;48;2;48;168;168m▀{E}[38;2;72;240;240;48;2;72;240;240m▀{E}[38;2;48;120;144;48;2;48;120;144m▀{E}[38;2;24;24;24;48;2;24;24;24m▀{E}[38;2;24;24;48;48;2;24;24;48m▀{E}[38;2;72;72;72;48;2;72;72;72m▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀{E}[38;2;240;240;240;48;2;240;240;240m▀▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀{E}[0m
{E}[38;2;255;255;255;48;2;255;255;255m▀▀{E}[38;2;240;240;240;48;2;216;240;240m▀{E}[38;2;240;240;240;48;2;240;240;240m▀{E}[38;2;255;255;255;48;2;255;255;255m▀{E}[38;2;240;240;240;48;2;240;240;240m▀{E}[38;2;48;48;72;48;2;48;48;72m▀{E}[38;2;24;24;48;48;2;24;24;48m▀{E}[38;2;24;24;24;48;2;24;24;48m▀{E}[38;2;48;96;120;48;2;24;48;48m▀{E}[38;2;72;255;255;48;2;48;120;120m▀{E}[38;2;48;144;168;48;2;24;48;72m▀{E}[38;2;0;0;24;48;2;48;48;48m▀{E}[38;2;144;120;48;48;2;240;192;48m▀{E}[38;2;255;192;24;48;2;240;192;24m▀{E}[38;2;240;168;24;48;2;240;192;24m▀{E}[38;2;240;216;72;48;2;240;216;72m▀▀{E}[38;2;240;168;24;48;2;240;192;24m▀{E}[38;2;255;192;24;48;2;240;192;24m▀{E}[38;2;144;120;48;48;2;240;168;48m▀{E}[38;2;0;0;24;48;2;24;24;48m▀{E}[38;2;48;144;168;48;2;24;48;72m▀{E}[38;2;72;255;255;48;2;48;120;120m▀{E}[38;2;48;96;120;48;2;24;48;48m▀{E}[38;2;24;24;24;48;2;24;24;48m▀{E}[38;2;24;24;48;48;2;24;24;24m▀{E}[38;2;72;72;72;48;2;72;72;72m▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀{E}[38;2;240;240;240;48;2;240;240;240m▀{E}[38;2;240;240;240;48;2;216;240;240m▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀{E}[0m
{E}[0;38;2;255;255;255m▀{E}[38;2;255;255;255;48;2;240;240;240m▀{E}[38;2;216;216;216;48;2;192;216;216m▀{E}[38;2;240;240;240;48;2;240;240;240m▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀{E}[38;2;72;96;96;48;2;216;216;216m▀{E}[38;2;0;24;24;48;2;48;48;48m▀{E}[38;2;24;48;48;48;2;0;24;24m▀{E}[38;2;24;24;48;48;2;0;24;24m▀{E}[38;2;24;24;24;48;2;0;24;24m▀{E}[38;2;24;24;48;48;2;0;0;24m▀{E}[38;2;72;72;48;48;2;72;72;48m▀{E}[38;2;255;192;24;48;2;255;192;48m▀{E}[38;2;240;192;48;48;2;240;192;48m▀{E}[38;2;240;192;24;48;2;240;192;24m▀{E}[38;2;240;216;72;48;2;240;216;72m▀▀{E}[38;2;240;192;24;48;2;240;192;24m▀{E}[38;2;240;192;48;48;2;240;192;48m▀{E}[38;2;255;192;24;48;2;255;192;48m▀{E}[38;2;72;72;48;48;2;72;72;48m▀{E}[38;2;24;24;48;48;2;0;0;24m▀{E}[38;2;24;24;24;48;2;0;24;24m▀{E}[38;2;24;24;48;48;2;0;24;24m▀{E}[38;2;24;48;48;48;2;0;24;24m▀{E}[38;2;0;0;24;48;2;48;48;72m▀{E}[38;2;96;96;120;48;2;216;216;216m▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀{E}[38;2;240;240;240;48;2;240;240;240m▀{E}[38;2;216;216;216;48;2;192;216;216m▀{E}[38;2;255;255;255;48;2;240;240;240m▀{E}[0;38;2;255;255;255m▀{E}[0m
{E}[0m   {E}[0;38;2;240;240;240m▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀▀{E}[38;2;240;240;240;48;2;255;255;255m▀{E}[38;2;168;168;168;48;2;255;255;255m▀{E}[38;2;144;144;144;48;2;255;255;255m▀▀{E}[38;2;144;144;168;48;2;255;255;255m▀{E}[38;2;216;216;192;48;2;255;255;240m▀{E}[38;2;240;192;24;48;2;240;168;48m▀{E}[38;2;240;192;48;48;2;240;168;24m▀{E}[38;2;240;192;24;48;2;240;192;48m▀{E}[38;2;240;192;48;48;2;240;192;24m▀▀{E}[38;2;240;192;24;48;2;240;192;48m▀{E}[38;2;240;192;48;48;2;240;168;24m▀{E}[38;2;240;192;24;48;2;240;168;48m▀{E}[38;2;216;216;192;48;2;255;255;240m▀{E}[38;2;144;144;168;48;2;255;255;255m▀{E}[38;2;144;144;144;48;2;255;255;255m▀▀{E}[38;2;168;168;168;48;2;255;255;255m▀{E}[38;2;240;240;240;48;2;255;255;255m▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀▀{E}[0;38;2;240;240;240m▀{E}[0m{E}[0m
{E}[0m    {E}[0;38;2;255;255;255m▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀▀{E}[38;2;240;240;240;48;2;255;255;255m▀▀▀▀{E}[38;2;255;255;255;48;2;255;255;255m▀{E}[38;2;240;192;96;48;2;255;240;216m▀{E}[38;2;240;144;0;48;2;240;168;24m▀{E}[38;2;240;168;24;48;2;240;144;24m▀{E}[38;2;240;192;48;48;2;240;168;24m▀▀{E}[38;2;240;168;24;48;2;240;144;24m▀{E}[38;2;240;144;0;48;2;240;168;24m▀{E}[38;2;240;192;96;48;2;255;240;216m▀{E}[38;2;255;255;255;48;2;255;255;255m▀{E}[38;2;240;240;240;48;2;255;255;255m▀▀▀▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀▀{E}[0;38;2;255;255;255m▀{E}[0m{E}[0m
{E}[0m      {E}[0;38;2;255;255;255m▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀▀▀▀▀▀{E}[38;2;240;240;192;48;2;255;255;255m▀{E}[38;2;240;168;48;48;2;255;240;240m▀{E}[38;2;240;144;24;48;2;240;240;192m▀▀{E}[38;2;240;168;48;48;2;255;240;240m▀{E}[38;2;240;240;192;48;2;255;255;255m▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀▀▀▀▀▀{E}[0;38;2;255;255;255m▀{E}[0m{E}[0m
{E}[0m         {E}[0;38;2;255;255;255m▀▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀▀▀▀{E}[38;2;255;255;255;48;2;255;255;240m▀▀{E}[38;2;255;255;255;48;2;255;255;255m▀▀▀▀▀{E}[0;38;2;255;255;255m▀▀{E}[0m{E}[0m
# LOGO-END
LOGO_EOF
  printf '\n'
}

say() { printf '%s\n' "$*"; }
ok() { if utf8; then m='✓'; else m='+'; fi; printf '  %s%s%s %s\n' "$GREEN" "$m" "$RESET" "$*"; }
warn() { printf '  %s!%s %s\n' "$YELLOW" "$RESET" "$*"; }
fail() { if utf8; then m='✗'; else m='x'; fi; printf '  %s%s%s %s\n' "$RED" "$m" "$RESET" "$*" >&2; }
die() { fail "$*"; exit 1; }

LOG="$(mktemp "${TMPDIR:-/tmp}/loro-install.XXXXXX")"
cleanup() { rm -f "$LOG"; }
trap cleanup EXIT INT TERM

utf8() {
  case "${LC_ALL:-${LC_CTYPE:-${LANG:-}}}" in *UTF-8*|*utf8*|*UTF8*|*utf-8*) return 0 ;; *) return 1 ;; esac
}

frame() { # frame N: one picture of the spinner
  if utf8; then
    case $(($1 % 10)) in
      0) printf '⠋' ;; 1) printf '⠙' ;; 2) printf '⠹' ;; 3) printf '⠸' ;; 4) printf '⠼' ;;
      5) printf '⠴' ;; 6) printf '⠦' ;; 7) printf '⠧' ;; 8) printf '⠇' ;; 9) printf '⠏' ;;
    esac
  else
    case $(($1 % 4)) in 0) printf '|' ;; 1) printf '/' ;; 2) printf '-' ;; 3) printf '\\' ;; esac
  fi
}

# step "label" command...: runs the command quietly with a spinner; on failure shows the end of its output.
step() {
  label=$1; shift
  if [ "$INTERACTIVE_OUT" = 1 ]; then
    "$@" >>"$LOG" 2>&1 &
    pid=$!
    n=0
    while kill -0 "$pid" 2>/dev/null; do
      printf '\r\033[2K  %s%s%s %s' "$YELLOW" "$(frame "$n")" "$RESET" "$label"
      n=$((n + 1))
      sleep 0.1
    done
    if wait "$pid"; then rc=0; else rc=$?; fi
    printf '\r\033[2K'
  else
    if "$@" >>"$LOG" 2>&1; then rc=0; else rc=$?; fi
  fi
  if [ "$rc" = 0 ]; then
    ok "$label"
  else
    fail "$label"
    tail -n 15 "$LOG" >&2
    if grep -qiE "could not resolve|name or service not known|connection (refused|reset|timed out)|temporary failure|network is unreachable|ssl|certificate|max retries|proxy" "$LOG" 2>/dev/null; then
      say "    $(t "It looks like a network problem. Check your connection (and proxy or VPN) and run the installer again." "Parece un problema de red. Comprueba tu conexión (y el proxy o la VPN) y vuelve a ejecutar el instalador.")" >&2
    elif grep -qiE "permission denied|read-only file system|no space left" "$LOG" 2>/dev/null; then
      say "    $(t "It could not write to disk (permissions or no space left). Free some space or use --home with a folder of yours." "No ha podido escribir en el disco (permisos o sin espacio). Libera espacio o usa --home con una carpeta tuya.")" >&2
    fi
    trap - EXIT INT TERM  # keep the log: the message below names it
    die "$(t "The installation stopped. Full output: $LOG" "La instalación se ha detenido. Salida completa: $LOG")"
  fi
}

usage() {
  cat <<EOF
$(t "Loro installer (macOS and Linux)" "Instalador de Loro (macOS y Linux)")

$(t "Options:" "Opciones:")
  -y, --yes            $(t "do not ask anything: use the defaults" "no preguntar nada: usar lo recomendado")
  --no-autostart       $(t "do not start Loro when you log in" "no abrir Loro al iniciar sesión")
  --keep-awake         $(t "keep the computer awake while Loro runs" "mantener el ordenador despierto mientras Loro funciona")
  --no-open            $(t "do not open the welcome page" "no abrir la página de bienvenida")
  --no-start           $(t "install, but do not start the server" "instalar, pero no arrancar el servidor")
  --source SPEC        $(t "where Loro comes from (package, git URL or folder)" "de dónde sale Loro (paquete, URL de git o carpeta)")
  --python PATH        $(t "Python to use (3.11 or newer)" "Python que usar (3.11 o más reciente)")
  --home DIR           $(t "install folder (default ~/.loro)" "carpeta de instalación (por defecto ~/.loro)")
  --uninstall          $(t "remove Loro (your data stays)" "quitar Loro (tus datos se quedan)")
  --purge              $(t "with --uninstall, also delete your data" "con --uninstall, borrar también tus datos")
  -h, --help           $(t "this help" "esta ayuda")
EOF
}

# ---------------------------------------------------------------- arguments

while [ $# -gt 0 ]; do
  case "$1" in
    -y|--yes) ASSUME_YES=1; SETUP_ARGS="$SETUP_ARGS --yes" ;;
    --no-autostart) SETUP_ARGS="$SETUP_ARGS --no-autostart" ;;
    --keep-awake) SETUP_ARGS="$SETUP_ARGS --keep-awake" ;;
    --no-open) SETUP_ARGS="$SETUP_ARGS --no-open-browser" ;;
    --no-start) SETUP_ARGS="$SETUP_ARGS --no-start" ;;
    --source) [ $# -ge 2 ] || die "--source $(t "needs a value" "necesita un valor")"; SOURCE=$2; shift ;;
    --python) [ $# -ge 2 ] || die "--python $(t "needs a value" "necesita un valor")"; PYTHON_BIN=$2; shift ;;
    --home) [ $# -ge 2 ] || die "--home $(t "needs a value" "necesita un valor")"; LORO_HOME=$2; shift ;;
    --uninstall) UNINSTALL=1 ;;
    --purge) PURGE=1 ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; die "$(t "Unknown option: $1" "Opción desconocida: $1")" ;;
  esac
  shift
done

# A relative folder would leave a command that only works from this one.
case "$LORO_HOME" in /*) ;; *) LORO_HOME="$PWD/$LORO_HOME" ;; esac
case "$BIN_DIR" in /*) ;; *) BIN_DIR="$PWD/$BIN_DIR" ;; esac
VENV="$LORO_HOME/venv"

# ---------------------------------------------------------------- uninstall

# Deleting a folder needs proof that it is Loro's: its settings or database, and never a project or the home folder.
is_loro_data() {
  [ ! -e "$1/.git" ] || return 1
  [ "$(cd "$1" && pwd -P)" != "$(cd "$HOME" && pwd -P)" ] || return 1
  [ -f "$1/knowledge.sqlite3" ] || [ -f "$1/.loro.lock" ] || grep -q '"api_token"' "$1/config.json" 2>/dev/null
}

uninstall() {
  say "$(t "Removing Loro" "Quitando Loro")"
  data_dir=""
  if [ -x "$VENV/bin/python" ]; then
    data_dir=$("$VENV/bin/python" -c 'from loro_api.config import get_default_data_dir; print(get_default_data_dir())' 2>/dev/null || true)
    "$VENV/bin/loro" --uninstall-autostart >/dev/null 2>&1 && ok "$(t "Start at login removed" "Arranque al iniciar sesión quitado")" || true
  fi
  # The server keeps running after its program is deleted: stop it (its process number is in the data folder's lock file).
  pid=""
  if [ -n "$data_dir" ] && [ -f "$data_dir/.loro.lock" ]; then pid=$(tr -dc '0-9' < "$data_dir/.loro.lock" 2>/dev/null || true); fi
  # Only this installation's own server: a process number the system gave to something else since must stay alone.
  # Homebrew's Python shows its own path instead of the environment's: `-m loro_api` tells it.
  if [ -n "$pid" ] && ps -ww -p "$pid" -o args= 2>/dev/null | grep -qF -e "$VENV/" -e "-m loro_api"; then
    kill "$pid" 2>/dev/null || true
    i=0; while [ "$i" -lt 20 ] && kill -0 "$pid" 2>/dev/null; do sleep 0.5; i=$((i + 1)); done
    if kill -0 "$pid" 2>/dev/null; then warn "$(t "Loro is still running; quit it from its icon." "Loro sigue abierto; ciérralo desde su icono.")"
    else ok "$(t "Loro stopped" "Loro parado")"; fi
  fi
  if [ -L "$BIN_DIR/loro" ] || [ -f "$BIN_DIR/loro" ]; then rm -f "$BIN_DIR/loro"; ok "$(t "Command removed" "Comando quitado"): $BIN_DIR/loro"; fi
  case "$VENV" in
    */venv) if [ -d "$VENV" ]; then rm -rf "$VENV"; ok "$(t "Program removed" "Programa quitado"): $VENV"; fi ;;
  esac
  rmdir "$LORO_HOME" 2>/dev/null || true
  if [ "$PURGE" = 1 ] && [ -n "$data_dir" ] && [ -d "$data_dir" ] && ! is_loro_data "$data_dir"; then
    warn "$(t "$data_dir does not look like Loro's own data folder. Nothing was deleted: remove it yourself if it is." "$data_dir no parece la carpeta de datos de Loro. No se ha borrado nada: bórrala tú si lo es.")"
  elif [ "$PURGE" = 1 ] && [ -n "$data_dir" ] && [ -d "$data_dir" ]; then
    if [ "$ASSUME_YES" = 1 ]; then answer=y; else
      printf '  %s ' "$(t "Delete ALL your Loro data in $data_dir? Type yes:" "¿Borrar TODOS tus datos de Loro en $data_dir? Escribe sí:")"
      read -r answer </dev/tty || answer=n
    fi
    case "$answer" in y|yes|s|si|sí|Y|YES|S) rm -rf "$data_dir"; ok "$(t "Data deleted" "Datos borrados")" ;; *) say "  $(t "Data kept" "Datos conservados")" ;; esac
  elif [ "$PURGE" = 1 ]; then
    warn "$(t "Your data folder was not found (Loro is no longer installed). Nothing was deleted." "No he encontrado la carpeta de datos (Loro ya no está instalado). No se ha borrado nada.")"
  elif [ -n "$data_dir" ]; then
    say "  $(t "Your data stays in $data_dir (use --purge to delete it)." "Tus datos siguen en $data_dir (usa --purge para borrarlos).")"
  fi
  say "  $(t "If Loro is still open, quit it from its icon." "Si Loro sigue abierto, ciérralo desde su icono.")"
}

print_logo
say "  ${BOLD}Loro${RESET} $(t "installer" "instalador")"
say ""

if [ "$UNINSTALL" = 1 ]; then uninstall; exit 0; fi

# ---------------------------------------------------------------- system and Python

OS=$(uname -s)
case "$OS" in
  Darwin) OS_NAME=macOS ;;
  Linux) OS_NAME=Linux ;;
  *) die "$(t "This installer is for macOS and Linux. On Windows use install.ps1." "Este instalador es para macOS y Linux. En Windows usa install.ps1.")" ;;
esac
ok "$OS_NAME $(uname -m)"

python_is_ok() {
  "$1" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' >/dev/null 2>&1
}

find_python() {
  if [ -n "$PYTHON_BIN" ]; then
    command -v "$PYTHON_BIN" >/dev/null 2>&1 && python_is_ok "$PYTHON_BIN" && { command -v "$PYTHON_BIN"; return 0; }
    return 1
  fi
  for dir in "" /opt/homebrew/bin/ /usr/local/bin/ /usr/bin/; do
    for name in python3.13 python3.12 python3.11 python3 python; do
      candidate="$dir$name"
      if command -v "$candidate" >/dev/null 2>&1 && python_is_ok "$candidate"; then command -v "$candidate"; return 0; fi
    done
  done
  return 1
}

REQUESTED_PYTHON=$PYTHON_BIN
if ! PYTHON_BIN=$(find_python); then
  fail "$(t "Python 3.11 or newer was not found." "No se ha encontrado Python 3.11 o más reciente.")"
  OLD_PY=$(command -v "${REQUESTED_PYTHON:-python3}" 2>/dev/null || true)
  # On a clean Mac /usr/bin/python3 is only a stub that offers the developer tools: it gives no version, so say nothing.
  OLD_VERSION=$([ -n "$OLD_PY" ] && "$OLD_PY" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null || true)
  if [ -n "$OLD_VERSION" ]; then
    say "    $(t "Found only" "Solo hay") Python $OLD_VERSION  ${DIM}$OLD_PY${RESET}"
  fi
  if [ "$OS" = Darwin ]; then
    say "    $(t "Install it with Homebrew:" "Instálalo con Homebrew:")  brew install python@3.12"
    say "    $(t "or download it from" "o descárgalo de") https://www.python.org/downloads/"
  else
    say "    Debian/Ubuntu:  sudo apt install python3 python3-venv python3-pip"
    say "    Fedora:         sudo dnf install python3 python3-pip"
    say "    Arch:           sudo pacman -S python python-pip"
  fi
  say "    $(t "Then run this installer again." "Después vuelve a ejecutar este instalador.")"
  exit 1
fi
PY_VERSION=$("$PYTHON_BIN" -c 'import sys; print("%d.%d.%d" % sys.version_info[:3])')
ok "Python $PY_VERSION  ${DIM}$PYTHON_BIN${RESET}"

# ---------------------------------------------------------------- where Loro comes from

SELF_DIR=""
if [ -f "$0" ]; then SELF_DIR=$(cd "$(dirname "$0")" && pwd); fi
if [ -z "$SOURCE" ] && [ -n "$SELF_DIR" ] && [ -f "$SELF_DIR/pyproject.toml" ] && [ -d "$SELF_DIR/server/loro_api" ]; then
  SOURCE="$SELF_DIR"
fi
if [ -z "$SOURCE" ]; then
  # The newest published release (pre-releases count: all of them are for now), not the development branch, which may be
  # half-finished. If it cannot be read (offline, no curl, rate limit) the branch is the fallback.
  LATEST_TAG=""
  if command -v curl >/dev/null 2>&1; then
    LATEST_TAG=$(curl -fsSL --max-time 15 "$RELEASES_API" 2>/dev/null | sed -n 's|.*"tag_name": *"\(v[0-9][0-9A-Za-z._-]*\)".*|\1|p' | head -1)
  fi
  if [ -n "$LATEST_TAG" ]; then
    SOURCE="https://github.com/Izanx/Loro/archive/refs/tags/$LATEST_TAG.zip"
  else
    SOURCE="$DEFAULT_SOURCE"
  fi
fi
if [ -z "$SOURCE" ]; then
  die "$(t "This installer has no download address yet. Pass one with --source or LORO_SOURCE." "Este instalador aún no tiene dirección de descarga. Indica una con --source o LORO_SOURCE.")"
fi

# ---------------------------------------------------------------- install

if ! mkdir -p "$LORO_HOME" "$BIN_DIR" 2>>"$LOG"; then
  fail "$(t "Could not create $LORO_HOME or $BIN_DIR." "No se ha podido crear $LORO_HOME ni $BIN_DIR.")"
  say "    $(t "You may not have permission there. Use a folder of yours:" "Puede que no tengas permiso. Usa una carpeta tuya:")  sh install.sh --home \$HOME/loro"
  exit 1
fi
# A venv that is old, or that was left without pip by an earlier failed run, is made again.
if [ -x "$VENV/bin/python" ] && { ! python_is_ok "$VENV/bin/python" || ! "$VENV/bin/python" -m pip --version >/dev/null 2>&1; }; then rm -rf "$VENV"; fi
if [ ! -x "$VENV/bin/python" ]; then
  if ! "$PYTHON_BIN" -m venv "$VENV" >>"$LOG" 2>&1 || ! "$VENV/bin/python" -m pip --version >>"$LOG" 2>&1; then
    rm -rf "$VENV"  # never leave half an environment: the next run would take it for a good one
    fail "$(t "Python could not create an environment." "Python no ha podido crear un entorno.")"
    tail -n 5 "$LOG" >&2
    [ "$OS" = Linux ] && say "    Debian/Ubuntu:  sudo apt install python3-venv python3-pip"
    exit 1
  fi
fi
ok "$(t "Isolated environment" "Entorno aislado")  ${DIM}$VENV${RESET}"

step "$(t "Installing Loro (a minute the first time)" "Instalando Loro (un minuto la primera vez)")" \
  "$VENV/bin/python" -m pip install --upgrade --prefer-binary --disable-pip-version-check "$SOURCE"

ln -sf "$VENV/bin/loro" "$BIN_DIR/loro"
ok "$(t "Command" "Comando") loro  ${DIM}$BIN_DIR/loro${RESET}"
case ":$PATH:" in
  *":$BIN_DIR:"*) ;;
  *) warn "$(t "$BIN_DIR is not in your PATH. Add it to use the command \`loro\`:" "$BIN_DIR no está en tu PATH. Añádelo para usar el comando \`loro\`:")"
     say "      export PATH=\"$BIN_DIR:\$PATH\"" ;;
esac
say ""

# ---------------------------------------------------------------- hand over to the wizard

rm -f "$LOG"  # exec replaces this shell, so the trap would not run
# shellcheck disable=SC2086
if [ "$ASSUME_YES" = 1 ]; then
  exec "$VENV/bin/loro" setup $SETUP_ARGS
elif ( : </dev/tty ) 2>/dev/null; then
  exec "$VENV/bin/loro" setup $SETUP_ARGS </dev/tty
else
  exec "$VENV/bin/loro" setup --yes $SETUP_ARGS
fi
