#!/bin/sh
# Android emulator for testing the app against an isolated server (see CONTRIBUTING.md).
# Run it OUTSIDE the restricted shell sandbox: the emulator and adb open local ports.
#   scripts/android_emulator.sh avd              create the AVD "LoroTest" on the internal disk (once)
#   scripts/android_emulator.sh start            boot it (about 2 minutes) and wait
#   scripts/android_emulator.sh snapshot         save the running emulator as the clean base; later `start` loads it (seconds, not minutes)
#   scripts/android_emulator.sh server           isolated server on 8799 + adb reverse (token: emu-token-0123456789abcdef)
#   scripts/android_emulator.sh install [apk]    install the playDebug APK and open the app
#   scripts/android_emulator.sh shot [NAME]      screenshot into interno/capturas/android-emulador/<date>/ (git-ignored; screencap on the device, then pull: exec-out corrupts the PNG)
#   scripts/android_emulator.sh burst DIR [N]    N screenshots in a row, taken on the device (about 1.3 per second)
#   scripts/android_emulator.sh diffs DIR        mean difference between consecutive frames (needs Pillow)
#   scripts/android_emulator.sh stop             stop the emulator and the server started by this script, delete temporary data
#
# Several sessions can share this Mac. Everything here can be redirected with environment variables:
#   LORO_TEST_PORT   server port (default 8799). If it is in use, the script exits and kills nothing.
#   LORO_TEST_DATA   server data folder (default /tmp/lo_emu_data). Not deleted while a process has it open.
#   LORO_TEST_PROJ   default workdir folder (default /tmp/lo_emu_proj). Same rule as the data folder.
#   LORO_TEST_AVD    AVD name (default LoroTest, or the older VoxTest if only that one exists, compat), for a second emulator next to another session's one.
#   LORO_EMU_PORT    emulator console port, even number (e.g. 5556). Empty = emulator default (5554).
#   LORO_EMU_GPU     emulator GPU mode (default host; swiftshader_indirect if the Mac GPU fails). LORO_EMU_COLD=1 ignores the snapshot.
#   ANDROID_SERIAL      device serial (e.g. emulator-5556): adb commands go only to that device.
set -eu
SDK="${ANDROID_HOME:-$HOME/Library/Android/sdk}"
ADB="$SDK/platform-tools/adb"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
AVD_HOME="$HOME/.android/avd"
PORT="${LORO_TEST_PORT:-${VOXNODE_TEST_PORT:-8799}}"  # compat: VOXNODE_ = old name
DATA="${LORO_TEST_DATA:-${VOXNODE_TEST_DATA:-/tmp/lo_emu_data}}"  # compat: VOXNODE_ = old name
PROJ="${LORO_TEST_PROJ:-${VOXNODE_TEST_PROJ:-/tmp/lo_emu_proj}}"  # compat: VOXNODE_ = old name
AVD="${LORO_TEST_AVD:-${VOXNODE_TEST_AVD:-LoroTest}}"  # compat: VOXNODE_ = old name
# compat: emulators made before the rename are called VoxTest; keep using that one rather than making another.
if [ -z "${LORO_TEST_AVD:-${VOXNODE_TEST_AVD:-}}" ] && [ ! -e "$AVD_HOME/LoroTest.ini" ] && [ -e "$AVD_HOME/VoxTest.ini" ]; then AVD=VoxTest; fi  # compat
EMU_PORT="${LORO_EMU_PORT:-${VOXNODE_EMU_PORT:-}}"  # compat: VOXNODE_ = old name
PIDFILE="/tmp/lo_emu_server_${PORT}.pid"
SERVER_LOG="/tmp/lo_emu_server_${PORT}.log"
EMU_LOG="/tmp/lo_emu_${AVD}.log"
SNAPSHOT_NAME=loro-clean
TOKEN=emu-token-0123456789abcdef
APK="$HOME/.gradle/builds/Loro/app/outputs/apk/play/debug/app-play-debug.apk"
. "$REPO/scripts/cache_dir.sh"
SERVER_PY="$(cache_dir server-venv)/bin/python"

# adb aimed at ANDROID_SERIAL when it is set (several emulators may run at once).
adb_() {
  if [ -n "${ANDROID_SERIAL:-}" ]; then "$ADB" -s "$ANDROID_SERIAL" "$@"; else "$ADB" "$@"; fi
}

# Lines of processes listening on PORT (empty when the port is free).
port_users() {
  lsof -nP -iTCP:"$PORT" -sTCP:LISTEN 2>/dev/null | tail -n +2 || true
}

# Exit with a message if another process is using PORT. Never kills anything.
check_port_free() {
  users="$(port_users)"
  if [ -n "$users" ]; then
    echo "ERROR: el puerto $PORT ya lo usa otro proceso (no se para nada):" >&2
    echo "$users" >&2
    echo "Elige otro puerto, por ejemplo: LORO_TEST_PORT=8798 sh scripts/android_emulator.sh server" >&2
    exit 1
  fi
}

# Exit with a message if any process has DIR open (so DIR is not deleted under it).
check_dir_free() {
  [ -e "$1" ] || return 0
  users="$(lsof -nP +D "$1" 2>/dev/null | tail -n +2 || true)"
  if [ -n "$users" ]; then
    echo "ERROR: la carpeta $1 la tiene abierta otro proceso (no se borra):" >&2
    echo "$users" | head -n 5 >&2
    echo "Elige otra carpeta con LORO_TEST_DATA=<ruta> (o LORO_TEST_PROJ para la de proyecto)." >&2
    exit 1
  fi
}

# Refuse to delete obviously dangerous paths.
check_path_safe() {
  case "$1" in
    ""|/|"$HOME"|"$HOME/"|"$REPO"|"$REPO/") echo "ERROR: ruta de datos no válida: '$1'" >&2; exit 1 ;;
  esac
}

case "${1:-}" in
avd)
  # The AVD kept on an external disk hangs (no hard links for its lock files): this one lives on the internal disk.
  SRC="${2:-/Volumes/NVMe 1TB/Emuladores Android/Resizable_Experimental.avd}"
  mkdir -p "$AVD_HOME/$AVD.avd"
  grep -v '^AvdId\|^avd.ini.displayname' "$SRC/config.ini" > "$AVD_HOME/$AVD.avd/config.ini"
  printf 'AvdId=%s\navd.ini.displayname=%s\n' "$AVD" "$AVD" >> "$AVD_HOME/$AVD.avd/config.ini"
  printf 'avd.ini.encoding=UTF-8\npath=%s\ntarget=android-37.0\n' "$AVD_HOME/$AVD.avd" > "$AVD_HOME/$AVD.ini"
  echo "AVD $AVD created" ;;
start)
  PORT_OPT=""
  if [ -n "$EMU_PORT" ]; then PORT_OPT="-port $EMU_PORT"; fi
  GPU="${LORO_EMU_GPU:-host}"  # host = the Mac's GPU (Metal), several times faster than swiftshader_indirect (CPU)
  SNAP="$AVD_HOME/$AVD.avd/snapshots/$SNAPSHOT_NAME"
  if [ -d "$SNAP" ] && [ "${LORO_EMU_COLD:-}" != 1 ]; then
    # A clean snapshot (see `snapshot`): boots in seconds, always in the same state, and nothing is written back to it.
    BOOT_OPTS="-snapshot $SNAPSHOT_NAME -no-snapshot-save"
  else
    BOOT_OPTS="-no-snapshot -wipe-data"
  fi
  # shellcheck disable=SC2086
  nohup "$SDK/emulator/emulator" -avd "$AVD" $PORT_OPT $BOOT_OPTS -no-audio -no-window -no-boot-anim \
    -gpu "$GPU" > "$EMU_LOG" 2>&1 &
  i=0
  while [ "$(adb_ shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" != 1 ] && [ $i -lt 90 ]; do sleep 2; i=$((i+1)); done
  # No animations: no `sleep` after each tap, and screenshots do not catch half a transition.
  for K in window_animation_scale transition_animation_scale animator_duration_scale; do adb_ shell settings put global "$K" 0 > /dev/null 2>&1 || true; done
  "$ADB" devices ;;
snapshot)
  # Save the running emulator as the clean base: install the APK, skip the welcome, connect it to the server
  # (`server` token) and grant the permissions first. Later `start` loads it instead of a cold boot (about 2 minutes).
  adb_ emu avd snapshot save "$SNAPSHOT_NAME" && echo "Snapshot $SNAPSHOT_NAME saved: the next start loads it (LORO_EMU_COLD=1 forces a cold boot)." ;;
server)
  check_port_free
  check_path_safe "$DATA"; check_path_safe "$PROJ"
  check_dir_free "$DATA"; check_dir_free "$PROJ"
  rm -rf "$DATA" "$PROJ"; mkdir -p "$DATA" "$PROJ"
  # Every engine points at scripts/fake_engine.sh: no test message reaches a real engine.
  "$SERVER_PY" "$REPO/scripts/isolated_server_config.py" "$TOKEN" "$PROJ" > "$DATA/config.json"
  LORO_DATA_DIR="$DATA" PYTHONUNBUFFERED=1 PYTHONPATH="$REPO/server" nohup "$SERVER_PY" \
    "$REPO/server/main.py" --headless --host 127.0.0.1 --port "$PORT" > "$SERVER_LOG" 2>&1 &
  echo $! > "$PIDFILE"
  sleep 8
  adb_ reverse "tcp:$PORT" "tcp:$PORT"
  echo "In the app: Settings > Connection > pencil on the node: URL http://127.0.0.1:$PORT and token $TOKEN" ;;
install)
  adb_ install -r "${2:-$APK}"
  adb_ shell am start -n dev.sergiomoral.loro/.MainActivity ;;
shot)
  OUT="$REPO/interno/capturas/android-emulador/$(date +%Y-%m-%d)"; mkdir -p "$OUT"
  adb_ shell screencap -p /sdcard/vn.png && adb_ pull /sdcard/vn.png "$OUT/${2:-captura-$(date +%H%M%S)}.png" > /dev/null
  echo "$OUT/${2:-captura-$(date +%H%M%S)}.png" ;;
burst)
  N="${3:-90}"
  adb_ shell "rm -rf /sdcard/b; mkdir -p /sdcard/b"
  adb_ shell "i=0; while [ \$i -lt $N ]; do screencap -p /sdcard/b/\$(printf %03d \$i).png; i=\$((i+1)); done"
  rm -rf "$2"; mkdir -p "$2"; adb_ pull /sdcard/b "$2" > /dev/null ;;
diffs)
  "$(cache_dir build-venv)/bin/python" - "$2" <<'PY'
import glob, sys
from PIL import Image
prev = None
for i, f in enumerate(sorted(glob.glob(sys.argv[1] + "/b/*.png"))):
    px = list(Image.open(f).convert("L").resize((135, 300)).getdata())
    if prev is not None:
        print(i, round(sum(abs(a - b) for a, b in zip(px, prev)) / len(px), 2))
    prev = px
PY
  ;;
stop)
  # Only what this script started: the emulator named by ANDROID_SERIAL, and the server PID saved in PIDFILE.
  if [ -n "${ANDROID_SERIAL:-}" ]; then
    adb_ emu kill > /dev/null 2>&1 || true
  else
    echo "Emulador no parado: define ANDROID_SERIAL (p. ej. emulator-5556) para parar uno concreto."
  fi
  # compat: a server started before the rename saved its PID under the old vn_ name.
  for PF in "$PIDFILE" "/tmp/vn_emu_server_${PORT}.pid"; do
    [ -f "$PF" ] || continue
    SPID="$(cat "$PF")"
    if kill -0 "$SPID" 2>/dev/null && ps -p "$SPID" -o command= | grep -q 'main.py'; then kill "$SPID" || true; fi
    rm -f "$PF"
    sleep 2
  done
  check_path_safe "$DATA"; check_path_safe "$PROJ"
  check_dir_free "$DATA"; check_dir_free "$PROJ"
  rm -rf "$DATA" "$PROJ" ;;
*) sed -n 2,19p "$0"; exit 1 ;;
esac
