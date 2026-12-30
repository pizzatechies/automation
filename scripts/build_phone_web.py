"""Build the pages inside the phone apps: the first screen and the practice house. Run this before building either app.

    python scripts/build_phone_web.py
"""

import shutil

from build_demo import ROOT, build

OUT = ROOT / "phone/build/web"

if __name__ == "__main__":
    shutil.rmtree(OUT, ignore_errors=True)
    shutil.copytree(ROOT / "phone/web", OUT)
    build(OUT / "practice", about="boma-app:home", words="Connect your home")
    print(f"Built the app's pages in {OUT}")
