"""Start Boma: python -m boma"""

import logging
from datetime import datetime

import uvicorn

from .app import create_app
from .config import Settings


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    settings = Settings.from_env()
    app = create_app(settings)
    house = "the practice house" if settings.use_practice_house else f"Home Assistant at {settings.ha_url}"
    print(f"\n  Boma is running with {house}.")
    print(f"  Open http://<this computer's address>:{settings.port} on your phone.")
    if not settings.password:
        print(f"  Password: {settings.resolve_password()}")
    print(f"  The time here is {datetime.now():%H:%M}. If that's wrong, set TZ in the .env file.")
    print("  Powered by Pizza Technologies  https://pizzatechnologies.dpdns.org\n", flush=True)
    uvicorn.run(app, host="0.0.0.0", port=settings.port, log_level="warning")


if __name__ == "__main__":
    main()
