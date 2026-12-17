#!/usr/bin/env python3
"""Drives the Android emulator for the README screenshots.

    ui.py tap "text" [n] | taplike "part" [n] | desc "content-desc" [n] | dump | shot PATH | text "x" | key N
    ui.py swipe x1 y1 x2 y2 [ms] | tapxy x y
ANDROID_SERIAL picks the device (default emulator-5554).
"""

import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

ADB = os.path.expanduser("~/Library/Android/sdk/platform-tools/adb")
SERIAL = os.environ.get("ANDROID_SERIAL", "emulator-5554")


def adb(*args: str, out: bool = False):
    result = subprocess.run([ADB, "-s", SERIAL, *args], capture_output=True)
    return result.stdout if out else None


def nodes():
    adb("shell", "uiautomator", "dump", "/sdcard/ui.xml")
    xml = adb("exec-out", "cat", "/sdcard/ui.xml", out=True).decode("utf-8", "replace")
    for node in ET.fromstring(xml).iter("node"):
        match = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", node.get("bounds", ""))
        if match:
            x1, y1, x2, y2 = map(int, match.groups())
            yield node.get("text", ""), node.get("content-desc", ""), ((x1 + x2) // 2, (y1 + y2) // 2), (x1, y1, x2, y2)


def shot(path: str) -> None:
    adb("shell", "screencap", "-p", "/sdcard/s.png")
    subprocess.run([ADB, "-s", SERIAL, "pull", "/sdcard/s.png", path], capture_output=True)
    print(path)


if __name__ == "__main__":
    command = sys.argv[1]
    if command in ("tap", "taplike", "desc", "desclike"):
        want, index = sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 0
        hits = []
        for text, description, centre, _ in nodes():
            candidates = {"tap": text == want, "taplike": want in text or want in description,
                          "desc": description == want, "desclike": want in description}
            if candidates[command]:
                hits.append(centre)
        if len(hits) <= index:
            sys.exit(f"NOT FOUND {want} ({len(hits)} hits)")
        adb("shell", "input", "tap", str(hits[index][0]), str(hits[index][1]))
        print("tap", hits[index])
    elif command == "tapxy":
        adb("shell", "input", "tap", sys.argv[2], sys.argv[3])
    elif command == "dump":
        for text, description, centre, box in nodes():
            if text or description:
                print(f"{text[:70]!r:74} {description[:40]!r:44} {centre}")
    elif command == "shot":
        shot(sys.argv[2])
    elif command == "text":
        adb("shell", "input", "text", sys.argv[2].replace(" ", "%s"))
    elif command == "key":
        adb("shell", "input", "keyevent", sys.argv[2])
    elif command == "swipe":
        adb("shell", "input", "swipe", *sys.argv[2:6], *(sys.argv[6:7] or ["300"]))
