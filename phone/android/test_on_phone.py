"""Uses the Android app on a connected phone or emulator the way a person would, by what is on the screen.

    python phone/android/test_on_phone.py <photo folder> <Boma's address> <another web server's address>
    python phone/android/test_on_phone.py <photo folder> old     # a phone whose browser part is too old
"""

import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

APP = "com.pizzatechnologies.boma"
photos = Path(sys.argv[1])


def adb(*words, check=True) -> bytes:
    done = subprocess.run(["adb", *words], capture_output=True, timeout=90)
    if check and done.returncode:
        print(f"adb {' '.join(words)} said: {done.stderr.decode().strip() or done.returncode}. Trying once more.", flush=True)
        subprocess.run(["adb", "wait-for-device"], check=True, timeout=60)
        time.sleep(5)
        done = subprocess.run(["adb", *words], capture_output=True, timeout=90, check=True)
    return done.stdout


def screen() -> list[dict]:
    adb("shell", "rm", "-f", "/sdcard/screen.xml")
    adb("shell", "uiautomator", "dump", "/sdcard/screen.xml", check=False)
    try:
        return [node.attrib for node in ET.fromstring(adb("exec-out", "cat", "/sdcard/screen.xml")).iter("node")]
    except (ET.ParseError, subprocess.CalledProcessError):
        return []  # still moving


def words_on(node: dict) -> str:
    return f"{node.get('text', '')} {node.get('content-desc', '')}"


def see(words: str, seconds: int = 40, kind: str = "", exact: bool = False) -> dict:
    end = time.time() + seconds
    while time.time() < end:
        nodes = screen()
        for node in nodes:
            here = words == node.get("text") or words == node.get("content-desc") if exact else words in words_on(node)
            if here and kind in node.get("class", ""):
                return node
        for node in nodes:
            if node.get("text") in ("Wait", "Close app"):  # the emulator itself is slow
                tap(node)
        time.sleep(1)
    photo("problem")
    raise SystemExit(f"Never saw {words!r}. On the screen: {[words_on(n).strip() for n in screen() if words_on(n).strip()]}")


def tap(node: dict) -> None:
    left, top, right, bottom = map(int, re.findall(r"\d+", node["bounds"]))
    adb("shell", "input", "tap", str((left + right) // 2), str((top + bottom) // 2))
    time.sleep(1)


def press(name: str) -> None:
    tap(see(name, kind="Button", exact=True))


def fill(words: str) -> None:
    field = next((n for n in screen() if "EditText" in n.get("class", "")), None) or see("", kind="EditText")
    tap(field)
    adb("shell", "input", "keyevent", "KEYCODE_MOVE_END")
    adb("shell", "input", "keyevent", *["KEYCODE_DEL"] * 40)
    adb("shell", "input", "text", words.replace(" ", "%s"))


def photo(name: str) -> None:
    photos.mkdir(parents=True, exist_ok=True)
    (photos / f"{name}.png").write_bytes(adb("exec-out", "screencap", "-p"))


def launch() -> None:
    adb("shell", "input", "keyevent", "KEYCODE_HOME")
    time.sleep(2)
    adb("shell", "am", "force-stop", APP)
    adb("shell", "am", "start", "-W", "-n", f"{APP}/.MainActivity")


adb("shell", "pm", "clear", APP)
launch()
if sys.argv[2] == "old":
    see("too old for Boma")
    photo("old-phone")
    print("An old phone is told what to update.")
    raise SystemExit

home, stranger = sys.argv[2:4]
see("Don’t have Boma at home yet?", 90)
photo("1-start")
press("Try the practice house")
press("Unlock the front door")  # fills in the message
press("Send")
see("Asking because it unlocks a door")
photo("2-practice-ask")
press("Approve")
fill("turn off the TV")
photo("3-practice-keyboard")
press("Send")
see("Turn off TV (Lounge)")
press("House")
see("Upstairs")
photo("4-practice-house")
press("Connect a system")
see("Brand or system")
photo("7-systems")
press("Philips Hue")
see("Connect Philips Hue")
adb("shell", "input", "keyevent", "KEYCODE_BACK")  # closes only what is open over the page
press("Connect a system")
press("Philips Hue")
press("Connect")
see("Philips Hue is connected")
photo("8-connected")
press("Done")
see("Upstairs")
adb("shell", "input", "keyevent", "KEYCODE_BACK")  # nothing is open now, so this leaves the app
time.sleep(3)
if APP in " ".join(n.get("package", "") for n in screen()):
    raise SystemExit("Back didn't leave the app.")
print("A system can be connected, and Back does what people expect.")
launch()
tap(see("Connect your home"))
see("Don’t have Boma at home yet?")
print("The practice house works, and the app comes back to it.")

for address, answer in (("http://boma.example.com", "has to start with https"), ("10.0.2.2:9", "Can’t reach Boma there"),
                        ("10.255.255.1", "Can’t reach Boma there"), (stranger, "isn’t Boma")):
    fill(address)
    press("Connect")
    see(answer)
print("Wrong addresses are explained.")

fill(home)
press("Connect")
tap(see("Open a different home"))
see("Don’t have Boma at home yet?")
press("Connect")  # the address is still there
see("Home password")
fill("mango-tree-roof")
photo("5-sign-in")
press("Sign in")
press("House")
see("Upstairs")
photo("6-home")
launch()
press("House")
see("Upstairs")
print("It connects to a real Boma, and stays signed in.")
crashes = adb("logcat", "-d", "-b", "crash").decode(errors="replace")
if APP in crashes:
    raise SystemExit(crashes)
