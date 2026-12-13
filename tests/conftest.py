"""Keep every test away from the real user's settings, keys and databases."""

import pytest

PROVIDER_VARIABLES = (
    "MARKETFORGE_MODEL", "MARKETFORGE_BASE_URL", "MARKETFORGE_API_KEY", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL",
    "OPENAI_API_KEY", "OPENAI_BASE_URL", "GOOGLE_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY", "GROQ_API_KEY", "DEEPSEEK_API_KEY",
)


@pytest.fixture(autouse=True)
def isolated_user(tmp_path, monkeypatch):
    # Windows reads APPDATA and LOCALAPPDATA, macOS and Linux read XDG_*. Same folders, so tests do not depend on the system.
    for name, folder in (("APPDATA", "Roaming"), ("XDG_CONFIG_HOME", "Roaming"), ("LOCALAPPDATA", "Local"), ("XDG_DATA_HOME", "Local")):
        monkeypatch.setenv(name, str(tmp_path / folder))
    for name in PROVIDER_VARIABLES:
        # setenv first: code under test may write these, and monkeypatch must then restore the original state.
        monkeypatch.setenv(name, "")
        monkeypatch.delenv(name)
    monkeypatch.setenv("MARKETFORGE_LANGUAGE", "русский")  # most texts in the tests are Russian; test_language.py covers English
    secrets: dict[tuple[str, str], str] = {}
    monkeypatch.setattr("keyring.get_password", lambda service, account: secrets.get((service, account)))
    monkeypatch.setattr("keyring.set_password", lambda service, account, value: secrets.__setitem__((service, account), value))
    monkeypatch.setattr("keyring.delete_password", lambda service, account: secrets.pop((service, account), None))
    return secrets
