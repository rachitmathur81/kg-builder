import traceback

import pytest

from kg_builder.config import ANTHROPIC, DEFAULT_MODEL, OPENAI, ConfigError, load_config

FAKE_KEY = "not-a-real-key"


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    """Keep settings on the developer's own computer out of the tests."""
    for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "KG_MODEL"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def env_file(tmp_path):
    return tmp_path / ".env"


def test_settings_are_read_from_the_env_file(env_file):
    env_file.write_text(f"ANTHROPIC_API_KEY={FAKE_KEY}\nKG_MODEL=claude-test\n", encoding="utf-8")

    config = load_config(env_file)

    assert config.api_key == FAKE_KEY
    assert config.model == "claude-test"
    assert config.provider is ANTHROPIC


def test_model_has_a_default(env_file):
    env_file.write_text(f"ANTHROPIC_API_KEY={FAKE_KEY}\nKG_MODEL=\n", encoding="utf-8")

    assert load_config(env_file).model == DEFAULT_MODEL


def test_key_can_come_from_the_environment_alone(env_file, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)

    assert load_config(env_file).api_key == FAKE_KEY


def test_environment_wins_over_the_env_file(env_file, monkeypatch):
    env_file.write_text("ANTHROPIC_API_KEY=from-file\n", encoding="utf-8")
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)

    assert load_config(env_file).api_key == FAKE_KEY


@pytest.mark.parametrize("content", [None, "", "ANTHROPIC_API_KEY=\n", "ANTHROPIC_API_KEY='  '\n"])
def test_missing_key_is_reported(env_file, content):
    if content is not None:
        env_file.write_text(content, encoding="utf-8")

    with pytest.raises(ConfigError, match="No API key found"):
        load_config(env_file)


def test_windows_utf8_marker_is_accepted(env_file):
    env_file.write_text(f"ANTHROPIC_API_KEY={FAKE_KEY}\n", encoding="utf-8-sig")

    assert load_config(env_file).api_key == FAKE_KEY


def test_wrong_encoding_is_reported_without_showing_the_key(env_file):
    env_file.write_text(f"ANTHROPIC_API_KEY={FAKE_KEY}\n", encoding="utf-16")

    with pytest.raises(ConfigError, match="not UTF-8") as caught:
        load_config(env_file)

    shown = "".join(traceback.format_exception(caught.value))
    assert FAKE_KEY not in shown


def test_key_is_hidden_when_the_config_is_printed(env_file):
    env_file.write_text(f"ANTHROPIC_API_KEY={FAKE_KEY}\n", encoding="utf-8")

    assert FAKE_KEY not in repr(load_config(env_file))


def test_model_name_decides_which_key_is_used(env_file):
    env_file.write_text(
        f"ANTHROPIC_API_KEY=other\nOPENAI_API_KEY={FAKE_KEY}\nKG_MODEL=gpt-test\n",
        encoding="utf-8",
    )

    config = load_config(env_file)

    assert config.provider is OPENAI
    assert config.api_key == FAKE_KEY


def test_key_for_the_wrong_provider_is_explained(env_file):
    env_file.write_text(f"ANTHROPIC_API_KEY={FAKE_KEY}\nKG_MODEL=gpt-test\n", encoding="utf-8")

    with pytest.raises(ConfigError, match="No API key found for OpenAI.*gpt-test.*OPENAI_API_KEY"):
        load_config(env_file)


def test_unknown_model_is_reported(env_file):
    env_file.write_text("KG_MODEL=llama-test\n", encoding="utf-8")

    with pytest.raises(ConfigError, match="llama-test is not supported.*claude- or gpt-"):
        load_config(env_file)
