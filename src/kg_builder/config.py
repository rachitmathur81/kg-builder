"""Settings, read from the environment or a .env file."""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values

DEFAULT_MODEL = "claude-opus-5-6"


class ConfigError(Exception):
    """A missing or unreadable setting, worded so that the user can fix it."""


@dataclass(frozen=True)
class Provider:
    """A company whose LLM we can use."""

    name: str
    key_name: str
    model_prefix: str


ANTHROPIC = Provider("Anthropic", "ANTHROPIC_API_KEY", "claude-")
OPENAI = Provider("OpenAI", "OPENAI_API_KEY", "gpt-")
PROVIDERS = (ANTHROPIC, OPENAI)


@dataclass(frozen=True)
class Config:
    # repr=False keeps the key out of printed objects, logs and error messages.
    api_key: str = field(repr=False)
    model: str = DEFAULT_MODEL

    @property
    def provider(self) -> Provider:
        return _provider_of(self.model)


def load_config(env_file: Path = Path(".env")) -> Config:
    """Read the settings. The environment wins over the .env file."""
    from_file = _read_env_file(env_file)

    def setting(name: str) -> str:
        return (os.environ.get(name) or from_file.get(name) or "").strip()

    model = setting("KG_MODEL") or DEFAULT_MODEL
    provider = _provider_of(model)
    api_key = setting(provider.key_name)
    if not api_key:
        raise ConfigError(
            f"No API key found for {provider.name}, which the model {model} needs. "
            f"Copy .env.example to .env and put your key after {provider.key_name}=, "
            f"or set {provider.key_name} in the environment."
        )
    return Config(api_key=api_key, model=model)


def _provider_of(model: str) -> Provider:
    for provider in PROVIDERS:
        if model.startswith(provider.model_prefix):
            return provider
    raise ConfigError(
        f"The model {model} is not supported. Set KG_MODEL to a name that starts with "
        f"{' or '.join(provider.model_prefix for provider in PROVIDERS)}."
    )


def _read_env_file(env_file: Path) -> dict[str, str | None]:
    try:
        # utf-8-sig also accepts the invisible marker some Windows apps add.
        return dotenv_values(env_file, interpolate=False, encoding="utf-8-sig")
    except UnicodeDecodeError:
        # "from None" because the original error carries the file's contents.
        raise ConfigError(f"{env_file.name} is not UTF-8 text. Save it as UTF-8.") from None
