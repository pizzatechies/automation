"""Build the browser demo: the practice house as a folder of files that any website can serve.

    python scripts/build_demo.py <folder>

Boma's page, device list and safety tables are taken from the real program, so the demo follows it.
"""

import json
import shutil
import sys
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from boma import brain, catalog, connect, practice, rules  # noqa: E402

URL = "https://pizzatechnologies.dpdns.org/apps/boma/"
ABOUT = "../app/boma/"
LINE = "Try Boma, the AI that looks after your home, in a practice house that runs in your browser."


def tables() -> dict:
    return {
        "DEVICES": [d.as_dict() for d in practice._furniture()],
        "FOUND": [{"new": asdict(new), "device": device.as_dict()} for new, device in practice._FOUND.values()],
        "PRETEND": practice.PRETEND,
        "COMMANDS": {kind: {name: asdict(c) for name, c in commands.items()}
                     for kind, commands in catalog.COMMANDS.items()},
        "WORDS": {"HEAT": catalog.HEAT_WORDS, "ENTRY": catalog.ENTRY_WORDS, "KEEP_ON": catalog.KEEP_ON_WORDS,
                  "LIGHT": catalog.LIGHT_WORDS},
        "WINDOW_COVERINGS": sorted(catalog.WINDOW_COVERINGS),
        "COOL_MODES": sorted(catalog.COOL_MODES),
        "COLOR_NAMES": sorted(catalog.COLOR_NAMES),
        "HEATS": catalog._HEATS,
        "PERCENTS": catalog._PERCENTS,
        "ABILITIES": catalog._ABILITIES,
        "BUTTONS": catalog._BUTTONS,
        "KNOWN_STATES": rules.KNOWN_STATES,
        "SENSOR_WORDS": rules.SENSOR_WORDS,
        "AI_OFF": brain.AI_OFF,
        "ALSO_CALLED": connect.ALSO_CALLED,
        "POPULAR": connect.POPULAR,
        "BY_STANDARD": connect.BY_STANDARD,
        "SYSTEM_NOTES": connect.NOTES,
        "UNKNOWN_SYSTEM": connect.UNKNOWN,
        "EVERYDAY": sorted(connect.EVERYDAY),
        "SYSTEMS_SHOWN": connect.SHOWN,
        "PRETEND_CONNECT": connect.PRETEND_CONNECT,
        "GUIDES": connect.GUIDES,
        "BY_FILE": connect.by_file("", "")["text"],
        "NOTE": "This is a practice house, so try anything. The demo reads simple requests like these. At home, Boma uses "
                "Claude, so you can say it your own way.",
        "EXAMPLES": ["Turn everything off downstairs", "When Amina gets home after dark, turn on the hall light",
                     "Unlock the front door", "What’s still on?"],
    }


def swap(text: str, old: str, new: str) -> str:
    if text.count(old) != 1:
        raise SystemExit(f"Expected exactly one {old!r} in the page, found {text.count(old)}.")
    return text.replace(old, new)


def page(about: str, words: str) -> str:
    html = (ROOT / "boma/web/index.html").read_text()
    for name in ("manifest.webmanifest", "fonts/bricolage.woff2", "style.css", "icons/favicon-64.png",
                 "icons/apple-touch-icon.png"):
        html = swap(html, f'href="/{name}"', f'href="{name}"')
    html = html.replace('src="/icons/', 'src="icons/')
    html = swap(html, '<script type="module" src="/app.js"></script>',
                '<script type="module" src="main.js"></script>\n  <script type="module" src="app.js"></script>')
    html = swap(html, "<title>Boma</title>", f"""<title>Boma demo: a smart home AI to try in your browser</title>
  <meta http-equiv="Content-Security-Policy" content="default-src 'self'">
  <link rel="canonical" href="{URL.replace('/apps/boma/', '/apps/app/boma/')}">
  <meta property="og:type" content="website">
  <meta property="og:url" content="{URL}">
  <meta property="og:title" content="Boma, the AI that looks after your home">
  <meta property="og:description" content="{LINE}">
  <meta property="og:image" content="{URL}icons/boma-512.png">""")
    html = swap(html, 'content="The AI that looks after your home. Powered by Pizza Technologies."', f'content="{LINE}"')
    return swap(html, '    <section id="asks"', f"""    <p class="demo">Nothing here is real. <a href="{about}">{words}</a></p>

    <section id="asks\"""")


STYLE = """
/* The demo's line under the header. Nothing can be out of reach here, so it uses that row. */
.demo { grid-area: lost; padding: .5rem 1rem; background: var(--eaves); color: var(--haze); font-size: .9375rem; }
.demo a { color: var(--gold); font-weight: 600; text-underline-offset: .2em; }
@media (min-width: 62rem) { .demo { padding-inline: 1.5rem; } }
"""


def build(out: Path, about: str = ABOUT, words: str = "Get Boma for your home") -> None:
    web = ROOT / "boma/web"
    out.mkdir(parents=True, exist_ok=True)
    for folder in ("fonts", "icons"):
        shutil.copytree(web / folder, out / folder, dirs_exist_ok=True)
    for name in ("house.js", "chat.js", "main.js"):
        shutil.copy(ROOT / "demo" / name, out / name)
    shutil.copy(web / "app.js", out / "app.js")
    systems = ",\n".join(json.dumps(asdict(s), ensure_ascii=False) for s in connect.known_systems())
    data = json.dumps(tables(), ensure_ascii=False, indent=1).rstrip("}\n") + f',\n "SYSTEMS": [\n{systems}\n ]\n}}'
    (out / "data.js").write_text(f"// Made by scripts/build_demo.py from Boma's own tables. Don't edit by hand.\nexport default {data};\n")
    (out / "style.css").write_text(swap((web / "style.css").read_text(), 'url("/fonts/', 'url("fonts/') + STYLE)
    (out / "index.html").write_text(page(about, words))
    manifest = json.loads((web / "manifest.webmanifest").read_text())
    manifest |= {"name": "Boma demo", "short_name": "Boma demo", "description": LINE, "start_url": "./", "scope": "./"}
    for icon in manifest["icons"]:
        icon["src"] = icon["src"].removeprefix("/")
    (out / "manifest.webmanifest").write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    build(Path(sys.argv[1]))
    print(f"Built the demo in {sys.argv[1]}")
