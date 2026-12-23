"""Settings, read from the environment or a .env file."""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values

DEFAULT_MODEL = "claude-opus-5-6"


class ConfigError(Exception):
    """A missing or unreadable setting, worded so that the user can fix it."""


@dataclass(frozen=True)
class Config:
    # repr=False keeps the key out of printed objects, logs and error messages.
    api_key: str = field(repr=False)
    model: str = DEFAULT_MODEL


def load_config(env_file: Path = Path(".env")) -> Config:
    """Read the settings. The environment wins over the .env file."""
    from_file = _read_env_file(env_file)

    def setting(name: str) -> str:
        return (os.environ.get(name) or from_file.get(name) or "").strip()

    api_key = setting("ANTHROPIC_API_KEY")
    if not api_key:
        raise ConfigError(
            "No API key found. Copy .env.example to .env and put your key after "
            "ANTHROPIC_API_KEY=, or set ANTHROPIC_API_KEY in the environment."
        )
    return Config(api_key=api_key, model=setting("KG_MODEL") or DEFAULT_MODEL)


def _read_env_file(env_file: Path) -> dict[str, str | None]:
    try:
        # utf-8-sig also accepts the invisible marker some Windows apps add.
        return dotenv_values(env_file, interpolate=False, encoding="utf-8-sig")
    except UnicodeDecodeError:
        # "from None" because the original error carries the file's contents.
        raise ConfigError(f"{env_file.name} is not UTF-8 text. Save it as UTF-8.") from None
