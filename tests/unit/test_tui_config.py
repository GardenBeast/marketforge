from __future__ import annotations

import pytest
from marketforge import tui_config
from marketforge.tui_config import KEYRING_ACCOUNT, SERVICE_NAME, config_path, load_user_settings, save_user_settings


@pytest.fixture(autouse=True)
def isolated_keyring(monkeypatch):
    secrets = {}
    monkeypatch.setattr("marketforge.tui_config.keyring.get_password", lambda service, account: secrets.get((service, account)))
    monkeypatch.setattr("marketforge.tui_config.keyring.set_password", lambda service, account, value: secrets.__setitem__((service, account), value))

    def delete(service, account):
        if (service, account) not in secrets:
            import keyring

            raise keyring.errors.PasswordDeleteError("secret not found")
        del secrets[(service, account)]

    monkeypatch.setattr("marketforge.tui_config.keyring.delete_password", delete)
    return secrets


def _saved_key(secrets):
    return secrets.get((SERVICE_NAME, KEYRING_ACCOUNT))


def test_config_file_does_not_contain_api_key(monkeypatch, tmp_path, isolated_keyring):
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))

    save_user_settings(model="openai:gpt-4.1-mini", api_key='secret "value"', base_url="https://api.example.test/v1")

    path = config_path()
    assert path == tmp_path / "Roaming" / "MarketForge" / "settings.env"
    assert load_user_settings() == {
        "model": "openai:gpt-4.1-mini",
        "api_key": 'secret "value"',
        "base_url": "https://api.example.test/v1",
    }
    assert "secret" not in path.read_text(encoding="utf-8")
    assert _saved_key(isolated_keyring) == 'secret "value"'


def test_model_setting_is_available_when_credential_store_is_unavailable(monkeypatch, tmp_path):
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    save_user_settings(model="openai:gpt-4.1-mini")

    def unavailable(*args, **kwargs):
        raise RuntimeError("credential manager is locked")

    monkeypatch.setattr("marketforge.tui_config.keyring.get_password", unavailable)

    assert tui_config.load_model_setting() == "openai:gpt-4.1-mini"


def test_user_settings_can_clear_optional_values(monkeypatch, tmp_path):
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    save_user_settings(model="ollama:qwen3:8b", api_key="key")

    save_user_settings(api_key="")

    assert load_user_settings() == {"model": "ollama:qwen3:8b", "base_url": None, "api_key": None}


def test_activate_user_settings_loads_provider_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    save_user_settings(model="google:gemini-2.5-flash", api_key="local-secret")
    monkeypatch.delenv("MARKETFORGE_MODEL", raising=False)
    monkeypatch.delenv("MARKETFORGE_API_KEY", raising=False)

    from marketforge.tui_config import activate_user_settings

    activate_user_settings()

    assert __import__("os").environ["MARKETFORGE_MODEL"] == "google:gemini-2.5-flash"
    assert __import__("os").environ["MARKETFORGE_API_KEY"] == "local-secret"
