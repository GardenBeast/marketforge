"""Providers: which exist, which key goes where, what models they offer, and whether they answer.

A key is sent only to the provider it belongs to and never appears in a message, a log or repr().
"""

from __future__ import annotations

import ipaddress
import os
from dataclasses import dataclass, field
from urllib.parse import urlparse

import httpx2 as httpx

from marketforge.domain import AgentUnavailable
from marketforge.language import say

CHECK_TIMEOUT = 15.0


@dataclass(frozen=True)
class Provider:
    id: str
    title_en: str
    api: str                             # "anthropic", "google" or "openai" (the OpenAI chat protocol)
    url: str | None                      # None: the user gives the endpoint
    key_vars: tuple[str, ...] = ()
    needs_key: bool = True
    own_endpoint: bool = False           # the user may replace url
    key_prefix: str | None = None        # only prefixes that identify the vendor for sure
    key_page: str | None = None
    title_ru: str | None = None

    @property
    def title(self) -> str:
        return say(self.title_en, self.title_ru or self.title_en)


PROVIDERS: dict[str, Provider] = {item.id: item for item in (
    Provider("anthropic", "Anthropic (Claude)", "anthropic", "https://api.anthropic.com/v1", ("ANTHROPIC_API_KEY",), key_prefix="sk-ant-", key_page="https://platform.claude.com/settings/keys"),
    Provider("openai", "OpenAI", "openai", "https://api.openai.com/v1", ("OPENAI_API_KEY",), key_page="https://platform.openai.com/api-keys"),
    Provider("google", "Google Gemini", "google", "https://generativelanguage.googleapis.com/v1beta", ("GOOGLE_API_KEY", "GEMINI_API_KEY"), key_prefix="AIza", key_page="https://aistudio.google.com/apikey"),
    Provider("openrouter", "OpenRouter (many models, one key)", "openai", "https://openrouter.ai/api/v1", ("OPENROUTER_API_KEY",), key_prefix="sk-or-", key_page="https://openrouter.ai/keys", title_ru="OpenRouter (много моделей, один ключ)"),
    Provider("groq", "Groq", "openai", "https://api.groq.com/openai/v1", ("GROQ_API_KEY",), key_prefix="gsk_", key_page="https://console.groq.com/keys"),
    Provider("deepseek", "DeepSeek", "openai", "https://api.deepseek.com/v1", ("DEEPSEEK_API_KEY",), key_page="https://platform.deepseek.com/api_keys"),
    Provider("ollama", "Ollama (a model on this computer, no key)", "openai", "http://127.0.0.1:11434/v1", needs_key=False, own_endpoint=True, title_ru="Ollama (модель на этом компьютере, без ключа)"),
    Provider("custom", "Your own OpenAI-compatible server", "openai", None, own_endpoint=True, title_ru="Свой OpenAI-совместимый адрес"),
)}


@dataclass(frozen=True)
class Connection:
    """Everything needed to call one model."""

    provider: Provider
    model: str
    url: str
    key: str | None = field(repr=False)
    key_source: str | None


@dataclass(frozen=True)
class Check:
    ok: bool
    code: str                            # ready, key_rejected, forbidden, model_not_found, rate_limited, unreachable, provider_error
    message: str
    models: tuple[str, ...] = ()


def check_url(url: str) -> str:
    parsed = urlparse(url)
    host = parsed.hostname or ""
    loopback = host == "localhost"
    try:
        loopback = loopback or ipaddress.ip_address(host).is_loopback
    except ValueError:
        pass
    if parsed.query or parsed.fragment:
        raise AgentUnavailable(say("A provider address must not have parameters after ? or #. The key is entered separately", "В адресе провайдера не должно быть параметров после ? или #. Ключ вводится отдельно"))
    if not host or parsed.username or parsed.password or not (parsed.scheme == "https" or (parsed.scheme == "http" and loopback)):
        raise AgentUnavailable(say("A provider must use HTTPS (HTTP is allowed only for localhost)", "Провайдер должен использовать HTTPS (HTTP разрешён только для localhost)"))
    return url.rstrip("/")


def split_model(spec: str | None, base_url: str | None = None) -> tuple[Provider, str]:
    """"provider:model" -> provider and model name. With an endpoint of your own the provider may be omitted."""
    if not spec or not spec.strip():
        raise AgentUnavailable(say(
            "No LLM is set up: run marketforge-agent model set or set MARKETFORGE_MODEL, for example anthropic:claude-haiku-5-5",
            "LLM не настроена: выполни marketforge-agent model set или задай MARKETFORGE_MODEL, например anthropic:claude-haiku-5-5",
        ))
    spec = spec.strip()
    prefix, separator, name = spec.partition(":")
    provider = PROVIDERS.get(prefix) if separator else None
    if provider is None:
        if base_url:
            return PROVIDERS["custom"], spec       # names like "vendor/model:free" contain a colon too
        # The value is not repeated: a key pasted here by mistake would end up on the screen and in the journal.
        raise AgentUnavailable(say("Unknown provider. The format is provider:model, providers: ", "Неизвестный провайдер. Формат провайдер:модель, провайдеры: ") + ", ".join(PROVIDERS))
    if not name.strip():
        raise AgentUnavailable(say(f"A model name is needed after {prefix}:", f"После {prefix}: нужно имя модели"))
    if provider.id == "openai" and base_url:
        provider = PROVIDERS["custom"]             # a compatible server, which must not receive the OpenAI key
    return provider, name.strip()


def _owner(key: str) -> Provider | None:
    return next((item for item in PROVIDERS.values() if item.key_prefix and key.startswith(item.key_prefix)), None)


def check_key(provider: Provider, key: str) -> str:
    """Reject a key that cannot work or that belongs to another vendor, before it leaves this computer."""
    key = key.strip()
    if not key or not key.isascii() or not key.isprintable() or " " in key:
        raise AgentUnavailable(say("The key has characters no key contains: it looks like an example or extra text was pasted", "Ключ содержит недопустимые символы: похоже, вставлен пример или лишний текст вместо ключа"))
    owner = _owner(key)
    # An endpoint of your own may be a gateway that accepts any vendor's key.
    if owner and provider.id != "custom" and owner.id != provider.id:
        raise AgentUnavailable(say(f"This is a key of {owner.title}, but the chosen provider is {provider.title}. The key was not sent", f"Это ключ {owner.title}, а выбран провайдер {provider.title}. Ключ не отправлен"))
    return key


def find_key(provider: Provider, shared_key: str | None) -> tuple[str | None, str | None]:
    """The key and the name of the place it came from. MARKETFORGE_API_KEY wins unless it is another vendor's key."""
    own = next(((os.environ[name], name) for name in provider.key_vars if os.getenv(name)), None)
    if shared_key:
        try:
            return check_key(provider, shared_key), "MARKETFORGE_API_KEY"
        except AgentUnavailable:
            if own is None:
                raise
    return (check_key(provider, own[0]), own[1]) if own else (None, None)


def endpoint(provider: Provider, base_url: str | None) -> str:
    """The address requests go to, or AgentUnavailable when the provider and the address do not fit together."""
    if base_url and not provider.own_endpoint:
        raise AgentUnavailable(say(
            f"An address of your own is set (MARKETFORGE_BASE_URL), but {provider.title} does not use it. Remove the address or choose custom:<model>",
            f"Задан свой адрес (MARKETFORGE_BASE_URL), но {provider.title} его не использует. Убери адрес или выбери custom:<модель>",
        ))
    url = base_url or provider.url
    if not url:
        raise AgentUnavailable(say(f"{provider.id}: needs an address in MARKETFORGE_BASE_URL", f"Для {provider.id}: нужен адрес в MARKETFORGE_BASE_URL"))
    return check_url(url)


def connect(model: str | None, base_url: str | None = None, api_key: str | None = None) -> Connection:
    """Resolve settings to one connection or raise AgentUnavailable. Never falls back to another provider."""
    provider, name = split_model(model, base_url)
    url = endpoint(provider, base_url)
    if not provider.needs_key:
        own = api_key if api_key and _owner(api_key) is None else None  # a cloud vendor's key has no business here
        return Connection(provider, name, url, own, "MARKETFORGE_API_KEY" if own else None)
    key, source = find_key(provider, api_key)
    if not key:
        where = say(" or ", " или ").join((*provider.key_vars, "MARKETFORGE_API_KEY"))
        raise AgentUnavailable(say(f"No key for {provider.id}: set {where} or run marketforge-agent model set", f"Нет ключа для {provider.id}: задай {where} либо выполни marketforge-agent model set"))
    return Connection(provider, name, url, key, source)


def _headers(connection: Connection) -> dict[str, str]:
    if not connection.key:
        return {}
    if connection.provider.api == "anthropic":
        return {"x-api-key": connection.key, "anthropic-version": "2023-06-01"}
    if connection.provider.api == "google":
        return {"x-goog-api-key": connection.key}  # a header, because a key in the address ends up in logs
    return {"authorization": f"Bearer {connection.key}"}


def _read_models(payload: object, api: str) -> tuple[str, ...]:
    rows = payload.get("models" if api == "google" else "data") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        raise ValueError("unexpected answer")
    names = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        if api == "google":
            if "generateContent" in row.get("supportedGenerationMethods", []):
                names.append(str(row.get("name", "")).removeprefix("models/"))
        else:
            names.append(str(row.get("id", "")))
    return tuple(sorted(name for name in names if name))


def _refusal(connection: Connection, response: httpx.Response) -> Check:
    status = response.status_code
    title = connection.provider.title
    # Google answers 400 to a wrong key.
    if status == 401 or (connection.provider.api == "google" and status == 400):
        return Check(False, "key_rejected", say(f"{title}: the key was not accepted. Check that it is copied in full and not revoked", f"{title}: ключ не принят. Проверь, что он скопирован целиком и не отозван"))
    if status == 403:
        return Check(False, "forbidden", say(f"{title}: access denied. The key has no rights, or the service does not work in your region", f"{title}: доступ запрещён. У ключа нет прав, или сервис не работает в твоём регионе"))
    if status == 429:
        return Check(False, "rate_limited", say(f"{title}: the request limit is reached or the account has no money left", f"{title}: превышен лимит запросов или закончились деньги на счёте"))
    if status == 404:
        host = urlparse(connection.url).hostname
        return Check(False, "provider_error", say(f"{title}: no list of models at {host}. Check the address, it usually ends with /v1", f"{title}: по адресу {host} нет списка моделей. Проверь адрес, обычно он заканчивается на /v1"))
    return Check(False, "provider_error", say(f"{title}: the service answered HTTP {status}", f"{title}: сервис ответил HTTP {status}"))


def check_connection(connection: Connection, *, transport: httpx.BaseTransport | None = None) -> Check:
    """Free check: is the service reachable, is the key accepted, does the model exist. No tokens are spent.

    With an empty model name it only fetches the list of models.
    """
    provider = connection.provider
    params = {"anthropic": {"limit": "1000"}, "google": {"pageSize": "1000"}}.get(provider.api)
    try:
        # Redirects stay off, so a key cannot follow one to another host.
        with httpx.Client(timeout=CHECK_TIMEOUT, headers=_headers(connection), transport=transport, follow_redirects=False) as client:
            if provider.id == "openrouter":        # its model list is public and says nothing about the key
                response = client.get(f"{connection.url}/key")
                if response.status_code != 200:
                    return _refusal(connection, response)
            response = client.get(f"{connection.url}/models", params=params)
    except (httpx.HTTPError, httpx.InvalidURL) as exc:
        if provider.id == "ollama":
            return Check(False, "unreachable", say("Ollama does not answer. Start it: OLLAMA_CONTEXT_LENGTH=32768 ollama serve", "Ollama не отвечает. Запусти её: OLLAMA_CONTEXT_LENGTH=32768 ollama serve"))
        host, kind = urlparse(connection.url).hostname, type(exc).__name__
        return Check(False, "unreachable", say(f"{provider.title}: cannot reach {host} ({kind}). Check the internet, VPN and the address", f"{provider.title}: нет связи с {host} ({kind}). Проверь интернет, VPN и адрес"))
    if response.status_code != 200:
        return _refusal(connection, response)
    try:
        models = _read_models(response.json(), provider.api)
    except ValueError:
        return Check(False, "provider_error", say(f"{provider.title}: the answer does not look like a list of models. Check the address", f"{provider.title}: ответ не похож на список моделей. Проверь адрес"))
    if not connection.model:
        return Check(True, "ready", say(f"{provider.title}: connected, models: {len(models)}", f"{provider.title}: связь есть, моделей: {len(models)}"), models)
    # Ollama lists "name:latest" for a model called "name".
    if connection.model not in models and f"{connection.model}:latest" not in models:
        if provider.id == "ollama":
            hint = say("Download it: ollama pull ", "Скачай её: ollama pull ") + connection.model
        else:
            hint = say("See the list: marketforge-agent model list ", "Список: marketforge-agent model list ") + provider.id
        return Check(False, "model_not_found", say(f"{provider.title}: connected, but there is no model {connection.model}. {hint}", f"{provider.title}: ключ и связь в порядке, но модели {connection.model} нет. {hint}"), models)
    return Check(True, "ready", say(f"{provider.title}: connected, the model {connection.model} is available", f"{provider.title}: связь есть, модель {connection.model} доступна"), models)
