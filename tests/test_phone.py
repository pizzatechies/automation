"""The phone apps' first screen decides which addresses may be opened. The apps themselves are tried out in
.github/workflows/android-app.yml and iphone-app.yml."""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")

ADDRESSES = {
    "192.168.1.20:8800": "http://192.168.1.20:8800",
    " 192.168.1.20 ": "http://192.168.1.20:8800",
    "http://192.168.1.20:8800/#chat": "http://192.168.1.20:8800",
    "http://192.168.1.20:80/": "http://192.168.1.20",
    "10.0.0.7:9000": "http://10.0.0.7:9000",
    "boma.local": "http://boma.local:8800",
    "raspberrypi": "http://raspberrypi:8800",
    "[fd12::5]": "http://[fd12::5]:8800",
    "100.101.2.3": "http://100.101.2.3:8800",
    "pi.tail1234.ts.net": "http://pi.tail1234.ts.net:8800",
    "https://192.168.1.20": "https://192.168.1.20",
    "boma.example.com": "https://boma.example.com",
    "https://boma.example.com:444/x": "https://boma.example.com:444",
    "8.8.8.8": "https://8.8.8.8",
    # Never without encryption outside the home.
    "http://boma.example.com": "https://.",
    "http://8.8.8.8:8800": "https://.",
    "http://172.32.0.1": "https://.",
    "http://192.168.1.20.example.com": "https://.",
    "http://192.168.1.20@example.com": "https://.",
    "http://evil.com/.local": "https://.",
    "http://134744072": "https://.",  # another way to write 8.8.8.8
    "": "Type your",
    "my house": "doesn’t look like",
    "javascript:alert(1)": "doesn’t look like",
    "file:///etc/passwd": "doesn’t look like",
}


def test_addresses():
    script = """const { homeAddress } = require(process.argv[1]);
    console.log(JSON.stringify(JSON.parse(process.argv[2]).map((a) => { try { return homeAddress(a); } catch (e) { return "! " + e.message; } })));"""
    done = subprocess.run(["node", "-e", script, ROOT / "phone/web/start.js", json.dumps(list(ADDRESSES))],
                          capture_output=True, text=True, check=True)
    for (typed, expected), answer in zip(ADDRESSES.items(), json.loads(done.stdout), strict=True):
        if expected.startswith("http") and expected != "https://.":
            assert answer == expected, typed
        else:
            assert answer.startswith("! ") and expected in answer, (typed, answer)


def test_the_apps_pages_are_complete():
    subprocess.run([sys.executable, ROOT / "scripts/build_phone_web.py"], check=True, capture_output=True)
    pages = ROOT / "phone/build/web"
    practice = (pages / "practice/index.html").read_text()
    assert 'href="boma-app:home">Connect your home' in practice and "Get Boma for your home" not in practice
    for page, folder in ((pages / "index.html", pages), (pages / "practice/index.html", pages / "practice")):
        for used in re.findall(r'(?:src|href)="([^":]+)"', page.read_text()):
            assert (folder / used).is_file(), (page.name, used)
