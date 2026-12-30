"""Write boma/systems.json: every system Home Assistant can connect, for the practice house and the browser demo.

A real house asks its own Home Assistant instead, so this only needs running again when a much newer one is out.

    python scripts/build_systems.py <folder of an installed homeassistant package>
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from boma.connect import LIST, _each, list_systems  # noqa: E402

if len(sys.argv) != 2:
    raise SystemExit(__doc__)
package = Path(sys.argv[1])
described = {"core": json.loads((package / "generated/integrations.json").read_text())}
titles = {}
for domain, about in _each(described):
    words = package / "components" / domain / "translations/en.json"
    if not about.get("name") and words.exists():
        titles[domain] = json.loads(words.read_text()).get("title", "")
rows = [[s.id, s.name, s.maker, s.via, s.here] for s in list_systems(described, titles)]
LIST.write_text("[\n" + ",\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n]\n")
print(f"{len(rows)} systems, {sum(r[4] for r in rows)} of them set up on screen")
