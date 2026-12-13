"""Local user configuration and data paths for the terminal app."""

from __future__ import annotations

import json
import os
from pathlib import Path

import keyring
from dotenv import dotenv_values, load_dotenv

from marketforge.language import say

SERVICE_NAME = "MarketForge"
KEYRING_ACCOUNT = "provider-api-key"
_SETTINGS = {
    "model": "MARKETFORGE_MODEL",
    "base_url": "MARKETFORGE_BASE_URL",
}


class SecretStoreUnavailable(RuntimeError):
    """Raised when the operating system credential manager cannot be used."""


def _get_secret() -> str | None:
    try:
        return keyring.get_password(SERVICE_NAME, KEYRING_ACCOUNT)
    except Exception:
        raise SecretStoreUnavailable(say("The credential storage of the system is not available", "Системное хранилище учётных данных недоступно")) from None


def config_directory() -> Path:
    """Return the per-user configuration directory, outside the source checkout."""
    if os.name == "nt":
        root = Path(os.getenv("APPDATA") or (Path.home() / "AppData" / "Roaming"))
    else:
        root = Path(os.getenv("XDG_CONFIG_HOME") or (Path.home() / ".config"))
    return root / "MarketForge"


def config_path() -> Path:
    return config_directory() / "settings.env"


def load_model_setting() -> str | None:
    """Read the selected model without touching the OS credential manager."""
    return dotenv_values(config_path()).get(_SETTINGS["model"])


def data_directory() -> Path:
    """Return a stable per-user data directory, independent of the current directory."""
    if os.name == "nt":
        root = Path(os.getenv("LOCALAPPDATA") or os.getenv("APPDATA") or (Path.home() / "AppData" / "Local"))
    else:
        root = Path(os.getenv("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    return root / "MarketForge"


def database_path(source: str) -> Path:
    if source not in {"live", "simulated"}:
        raise ValueError("source must be 'live' or 'simulated'")
    suffix = "-simulated" if source == "simulated" else ""
    return data_directory() / f"marketforge{suffix}.sqlite"


def load_user_settings() -> dict[str, str | None]:
    values = dotenv_values(config_path())
    return {
        **{name: values.get(env_name) for name, env_name in _SETTINGS.items()},
        "api_key": _get_secret(),
    }


def activate_user_settings() -> None:
    """Load saved model settings and retrieve provider secrets from OS key storage."""
    path = config_path()
    if path.is_file():
        load_dotenv(path, override=False)
    try:
        api_key = _get_secret()
    except SecretStoreUnavailable:
        return
    if api_key and "MARKETFORGE_API_KEY" not in os.environ:
        os.environ["MARKETFORGE_API_KEY"] = api_key


def save_user_settings(**updates: str | None) -> Path:
    """Atomically save non-secret settings and store API keys in the OS keyring."""
    unknown = set(updates) - {*_SETTINGS, "api_key"}
    if unknown:
        raise ValueError(f"Unsupported settings: {', '.join(sorted(unknown))}")
    saved = dotenv_values(config_path())
    values = {name: saved.get(env_name) for name, env_name in _SETTINGS.items()}
    for name, value in updates.items():
        if name == "api_key":
            try:
                if value:
                    keyring.set_password(SERVICE_NAME, KEYRING_ACCOUNT, value)
                else:
                    try:
                        keyring.delete_password(SERVICE_NAME, KEYRING_ACCOUNT)
                    except keyring.errors.PasswordDeleteError:
                        pass
            except Exception:
                raise SecretStoreUnavailable(say("The key could not be saved in the credential storage of the system", "Не удалось сохранить ключ в системном хранилище учётных данных")) from None
        elif value is not None:
            values[name] = value or None

    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    content = "".join(
        f"{_SETTINGS[name]}={json.dumps(value, ensure_ascii=False)}\n"
        for name, value in values.items()
        if value is not None
    )
    temporary = path.with_suffix(".tmp")
    try:
        with open(temporary, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(content)
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()
    return path
