"""Boma's settings, read from the environment (or the .env file that Docker loads)."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path

from .brain import DEFAULT_MODEL

ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # nothing that looks like something else


@dataclass(frozen=True)
class Settings:
    data: Path = Path("data")
    password: str = field(default="", repr=False)
    ha_url: str = "http://localhost:8123"
    ha_token: str = field(default="", repr=False)
    practice: bool = False
    model: str = DEFAULT_MODEL
    effort: str = "medium"
    port: int = 8800

    @classmethod
    def from_env(cls) -> Settings:
        def read(name: str, default: str) -> str:
            return os.getenv(name, "").strip() or default

        return cls(
            data=Path(read("BOMA_DATA", "data")),
            password=read("BOMA_PASSWORD", ""),
            ha_url=read("HOME_ASSISTANT_URL", cls.ha_url),
            ha_token=read("HOME_ASSISTANT_TOKEN", ""),
            practice=read("BOMA_PRACTICE", "no").lower() in ("1", "yes", "true", "on"),
            model=read("BOMA_MODEL", DEFAULT_MODEL),
            effort=read("BOMA_EFFORT", cls.effort),
            port=int(read("BOMA_PORT", str(cls.port))),
        )

    @property
    def use_practice_house(self) -> bool:
        return self.practice or not self.ha_token

    def resolve_password(self) -> str:
        """The chosen password, or one made up on first run and kept in the data folder."""
        if self.password:
            return self.password
        path = self.data / "password.txt"
        if not path.exists():
            self.data.mkdir(parents=True, exist_ok=True)
            made_up = "-".join("".join(secrets.choice(ALPHABET) for _ in range(4)) for _ in range(3))
            with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
                file.write(made_up)
        return path.read_text().strip()
