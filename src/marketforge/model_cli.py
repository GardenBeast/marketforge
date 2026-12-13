"""`marketforge-agent model`: choose a provider and a model, keep the key in the OS key storage, check that it answers.

Shares saved settings with the terminal app. Keys are typed hidden or piped, never passed as an argument,
because arguments stay in the shell history and are visible to other programs.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
from collections.abc import Callable
from dataclasses import replace

import keyring

from marketforge.agent.providers import PROVIDERS, Check, Connection, Provider, check_connection, check_key, check_url, connect, endpoint, find_key, split_model
from marketforge.agent.settings import AgentSettings, build_model
from marketforge.domain import AgentUnavailable
from marketforge.language import say
from marketforge.tui_config import KEYRING_ACCOUNT, SERVICE_NAME, SecretStoreUnavailable, activate_user_settings, load_user_settings, save_user_settings

SHOWN_MODELS = 25
STORAGE = "os-key-storage"
Checker = Callable[[Connection], Check]


def use_saved_settings() -> None:
    """Saved settings apply as a whole or not at all: an address or a key saved for one provider must not join a model set in the environment."""
    if not os.getenv("MARKETFORGE_MODEL"):
        activate_user_settings()


def add_parser(commands) -> None:
    model = commands.add_parser("model", help=say("choose a provider and a model, check the key", "выбрать провайдера и модель, проверить ключ"))
    actions = model.add_subparsers(dest="model_command")
    actions.add_parser("show", help=say("what is chosen now; the key is not shown", "что выбрано сейчас; ключ не показывается"))
    listing = actions.add_parser("list", help=say("providers, or the models of one provider", "провайдеры или модели одного провайдера"))
    listing.add_argument("provider", nargs="?", choices=tuple(PROVIDERS))
    choose = actions.add_parser("set", help=say("choose and save; asks questions when no model is given", "выбрать и сохранить; без имени модели задаст вопросы"))
    choose.add_argument("spec", nargs="?", metavar=say("provider:model", "провайдер:модель"))
    choose.add_argument("--base-url", help=say("address of your own OpenAI-compatible server, or of Ollama on another port", "адрес своего OpenAI-совместимого сервера или Ollama на другом порту"))
    choose.add_argument("--key-stdin", action="store_true", help=say("read the key from stdin, for scripts", "прочитать ключ из stdin, для скриптов"))
    choose.add_argument("--no-check", action="store_true", help=say("save without checking the connection", "сохранить без проверки связи"))
    check = actions.add_parser("check", help=say("check the connection, the key and the model; no tokens are spent", "проверить связь, ключ и модель; токены не тратятся"))
    check.add_argument("--call", action="store_true", help=say("also make one short call with a tool; spends a few tokens", "ещё и один короткий вызов модели с инструментом; тратит немного токенов"))


def _account(provider: Provider, base_url: str | None) -> str:
    """Servers of your own are different owners, so each address has its own key."""
    return f"{KEYRING_ACCOUNT}:{provider.id}" + (f":{check_url(base_url)}" if base_url else "")


def _remembered(provider: Provider, base_url: str | None) -> str | None:
    try:
        return keyring.get_password(SERVICE_NAME, _account(provider, base_url))
    except Exception:  # backends raise their own types; a message may quote the stored item
        return None


def _available_key(provider: Provider, base_url: str | None, saved: dict[str, str | None]) -> tuple[str | None, str | None]:
    """A key for exactly this provider and address that is already on this computer."""
    own = next(((os.environ[name], name) for name in provider.key_vars if os.getenv(name)), None)
    if own:
        return own
    if remembered := _remembered(provider, base_url):
        return remembered, STORAGE
    # The terminal app keeps one key without a provider name: it belongs to the provider and address saved next to it.
    if saved.get("api_key") and _saved_place(saved) == (provider, base_url):
        return saved["api_key"], STORAGE
    return None, None


def _place(model: str | None, base_url: str | None) -> tuple[Provider, str | None] | None:
    """Provider and address: together they decide who receives a key."""
    try:
        return split_model(model, base_url)[0], check_url(base_url) if base_url else None
    except AgentUnavailable:
        return None


def _saved_place(saved: dict[str, str | None]) -> tuple[Provider, str | None] | None:
    return _place(saved.get("model"), saved.get("base_url"))


def _load_saved() -> dict[str, str | None]:
    try:
        return load_user_settings()
    except SecretStoreUnavailable:
        return {}


def save_choice(provider: Provider, model: str, base_url: str | None, key: str | None, key_source: str | None) -> None:
    """Save the choice. The previous provider's key is kept under its own name, so switching back does not ask again."""
    saved = _load_saved()
    previous = _saved_place(saved)
    from_environment = key_source in provider.key_vars
    try:
        if previous and saved.get("api_key") and not _remembered(*previous):
            keyring.set_password(SERVICE_NAME, _account(*previous), saved["api_key"])
        if key and not from_environment:
            keyring.set_password(SERVICE_NAME, _account(provider, base_url), key)
    except Exception:
        raise SecretStoreUnavailable(say("The key could not be saved in the credential storage of the system", "Не удалось сохранить ключ в системном хранилище учётных данных")) from None
    # The active key is replaced together with the model, so it can never be sent to another provider.
    if saved.get("api_key") or (key and not from_environment):
        save_user_settings(api_key="" if from_environment or not key else key)
    save_user_settings(model=f"{provider.id}:{model}", base_url=base_url or "")


def switch(spec: str, base_url: str | None = None, *, typed_key: str | None = None) -> Provider:
    """Choose a model inside a running program: save the choice and apply it to this process.

    Model, address and key change together, so a key never follows to another provider or address.
    """
    provider, model = split_model(spec, base_url)
    endpoint(provider, base_url)                  # refuse a wrong pair before anything is saved
    base_url = check_url(base_url) if base_url else None
    saved = _load_saved()
    if typed_key:
        key, source = check_key(provider, typed_key), None
    else:
        key, source = _available_key(provider, base_url, saved)
        if not key and provider.needs_key and saved.get("api_key") and not saved.get("model"):
            # Typed before any model was chosen, so it was meant for this one. Another vendor's key is refused here.
            key, source = check_key(provider, saved["api_key"]), STORAGE
    stays = _place(os.getenv("MARKETFORGE_MODEL"), os.getenv("MARKETFORGE_BASE_URL")) == (provider, base_url)
    save_choice(provider, model, base_url, key, source)
    values = {"MARKETFORGE_MODEL": f"{provider.id}:{model}", "MARKETFORGE_BASE_URL": base_url}
    if key or not stays:                          # a key given only in the environment stays with its own provider
        values["MARKETFORGE_API_KEY"] = None if source in provider.key_vars else key
    for name, value in values.items():
        if value:
            os.environ[name] = value
        else:
            os.environ.pop(name, None)
    return provider


def _known_key(provider: Provider, saved: dict[str, str | None]) -> tuple[str | None, str | None]:
    place = _saved_place(saved)
    return _available_key(provider, place[1] if place and place[0] == provider else None, saved)


def _pick_provider(ask: Callable[[str], str], saved: dict[str, str | None]) -> Provider:
    providers = list(PROVIDERS.values())
    print(say("Providers:", "Провайдеры:"))
    for number, item in enumerate(providers, 1):
        ready = say("no key needed", "ключ не нужен") if not item.needs_key else say("key saved", "ключ есть") if _known_key(item, saved)[0] else say("needs a key", "нужен ключ")
        print(f"  {number}. {item.title} · {ready}")
    while True:
        answer = ask(say("Number or name of the provider: ", "Номер или имя провайдера: ")).strip()
        if answer in PROVIDERS:
            return PROVIDERS[answer]
        if answer.isdecimal() and 1 <= int(answer) <= len(providers):
            return providers[int(answer) - 1]
        print(say(f"Enter a number from 1 to {len(providers)}", f"Введи число от 1 до {len(providers)}"))


def _pick_model(ask: Callable[[str], str], models: tuple[str, ...]) -> str:
    shown = models
    while True:
        for number, name in enumerate(shown[:SHOWN_MODELS], 1):
            print(f"  {number}. {name}")
        if len(shown) > SHOWN_MODELS:
            print(say(f"  … and {len(shown) - SHOWN_MODELS} more. Type a part of the name to narrow the list", f"  … и ещё {len(shown) - SHOWN_MODELS}. Введи часть названия, чтобы сузить список"))
        answer = ask(say("Number, name or a part of the name: ", "Номер, название или часть названия: ")).strip()
        if answer in models:
            return answer
        if answer.isdecimal() and 1 <= int(answer) <= min(len(shown), SHOWN_MODELS):
            return shown[int(answer) - 1]
        found = tuple(name for name in models if answer.lower() in name.lower())
        if not found:
            print(say("Nothing found", "Ничего не нашлось"))
        shown = found or models


def _set(args: argparse.Namespace, ask: Callable[[str], str], ask_secret: Callable[[str], str], checker: Checker) -> int:
    interactive = not args.key_stdin and sys.stdin.isatty()
    if not args.spec and not interactive:
        raise AgentUnavailable(say("Name the model: marketforge-agent model set provider:model", "Укажи модель: marketforge-agent model set провайдер:модель"))
    saved = _load_saved()
    base_url = args.base_url
    if args.spec:
        provider, model = split_model(args.spec, base_url)
    else:
        provider, model = _pick_provider(ask, saved), ""
    if provider.id == "custom" and not base_url:
        if not interactive:
            raise AgentUnavailable(say("A server of your own needs --base-url", "Для своего сервера нужен --base-url"))
        base_url = ask(say("Address of the server, it usually ends with /v1: ", "Адрес сервера, обычно заканчивается на /v1: ")).strip()
    if base_url:
        base_url = check_url(base_url)

    key, source = _available_key(provider, base_url, saved)
    if args.key_stdin:
        key, source = check_key(provider, sys.stdin.readline()), None
    elif provider.needs_key and interactive:
        if key:
            typed = ask_secret(say(f"A key is already here ({_place_name(source)}). Press Enter to keep it or paste a new one: ", f"Ключ уже есть ({_place_name(source)}). Enter, чтобы оставить, или вставь новый: ")).strip()
        else:
            print(say("Get a key: ", "Где взять ключ: ") + provider.key_page if provider.key_page else say("This server needs its key", "Нужен ключ этого сервера"))
            typed = ask_secret(say("Key (input is hidden): ", "Ключ (ввод не виден): ")).strip()
        if typed:
            key, source = check_key(provider, typed), None
    if provider.needs_key and not key:
        raise AgentUnavailable(say(f"No key for {provider.id}. Run the command in a terminal and enter the key, or pass it with --key-stdin", f"Нет ключа для {provider.id}. Запусти команду в терминале и введи ключ или передай его через --key-stdin"))
    # connect() repeats every rule the agent will apply later, so a choice that is saved is a choice that works.
    connection = connect(f"{provider.id}:{model or '?'}", base_url, key)
    if not model:
        listed = checker(replace(connection, model=""))
        if not listed.ok:
            raise AgentUnavailable(listed.message + say(f"\nIf you know the model name, give it at once: marketforge-agent model set {provider.id}:<model>", f"\nЕсли имя модели известно, укажи его сразу: marketforge-agent model set {provider.id}:<модель>"))
        if not listed.models:
            raise AgentUnavailable(say("There are no models. For Ollama, download one first: ollama pull <model>", "Моделей нет. Для Ollama сначала скачай модель: ollama pull <модель>"))
        model = _pick_model(ask, listed.models)
    if not args.no_check:
        result = checker(replace(connection, model=model))
        if not result.ok:
            raise AgentUnavailable(result.message + say("\nNothing was saved. To save anyway: --no-check", "\nНичего не сохранено. Сохранить всё равно: --no-check"))
        print(result.message)
    save_choice(provider, model, base_url, key, source)
    print(say("Saved: ", "Сохранено: ") + f"{provider.id}:{model}. " + say("Key: ", "Ключ: ") + _where(provider, key, source))
    if os.getenv("MARKETFORGE_MODEL"):
        print(say("Note: MARKETFORGE_MODEL is set in the environment and wins over the saved choice", "Внимание: в окружении задана MARKETFORGE_MODEL, она важнее сохранённого выбора"))
    return 0


def _where(provider: Provider, key: str | None, source: str | None) -> str:
    if not provider.needs_key:
        return say("not needed", "не нужен")
    if not key:
        return say("none", "нет")
    return say(f"from the variable {source}", f"из переменной {source}") if source in provider.key_vars else say("in the system key storage", "в системном хранилище")


def _place_name(source: str | None) -> str:
    return say("system key storage", "системное хранилище") if source == STORAGE else str(source)


def provider_lines() -> list[str]:
    saved = _load_saved()
    return [f"{item.id:<11} {item.title} · " + say("key: ", "ключ: ") + _where(item, *_known_key(item, saved)) for item in PROVIDERS.values()]


def available_models(provider: Provider, checker: Checker = check_connection) -> Check:
    """Models the provider offers with the key that is already on this computer."""
    saved = _load_saved()
    # An address and a key without a name count only when this very provider is the one in use.
    from_env = _place(os.getenv("MARKETFORGE_MODEL"), os.getenv("MARKETFORGE_BASE_URL"))
    current = from_env or _saved_place(saved)
    base_url = current[1] if current and current[0] == provider else None
    key, _ = _available_key(provider, base_url, saved)
    if not key and from_env and from_env[0] == provider:
        key, _ = find_key(provider, os.getenv("MARKETFORGE_API_KEY"))
    return checker(replace(connect(f"{provider.id}:?", base_url, key), model=""))


def _list(provider_id: str | None, checker: Checker) -> int:
    if provider_id is None:
        print("\n".join(provider_lines()))
        return 0
    result = available_models(PROVIDERS[provider_id], checker)
    print("\n".join(result.models) if result.ok else result.message)
    return 0 if result.ok else 1


def _call(settings: AgentSettings, model=None) -> str:
    """One tiny request. The agent is useless with a model that cannot call tools, and only a real call shows that."""
    from pydantic_ai import Agent, UsageLimits

    used: list[str] = []
    agent = Agent(model or build_model(settings), instructions="Call the ping tool, then answer with one word.", retries=1, model_settings={"timeout": settings.timeout_seconds})

    @agent.tool_plain
    def ping() -> str:
        """Check the connection."""
        used.append("ping")
        return "pong"

    result = agent.run_sync("Check the connection.", usage_limits=UsageLimits(request_limit=4))
    if not used:
        raise AgentUnavailable(say("The model answers but does not call tools. The agent needs a model with tool calling", "Модель отвечает, но не вызывает инструменты. Для агента нужна модель с поддержкой tool calling"))
    return say("The model answered and called a tool. Tokens: ", "Модель ответила и вызвала инструмент. Токенов: ") + str(result.usage.total_tokens)


def run(args: argparse.Namespace, *, ask: Callable[[str], str] = input, ask_secret: Callable[[str], str] = getpass.getpass, checker: Checker = check_connection, call: Callable[[AgentSettings], str] = _call) -> int:
    if args.model_command == "set":
        return _set(args, ask, ask_secret, checker)
    if args.model_command == "list":
        return _list(args.provider, checker)
    use_saved_settings()
    settings = AgentSettings.from_env()
    connection = connect(settings.model, settings.base_url, settings.api_key)
    print(say(f"Provider: {connection.provider.title}\nModel: {connection.model}\nAddress: {connection.url}", f"Провайдер: {connection.provider.title}\nМодель: {connection.model}\nАдрес: {connection.url}"))
    print(say(f"Key: set ({connection.key_source})", f"Ключ: есть ({connection.key_source})") if connection.key else say("Key: not needed", "Ключ: не нужен"))
    if args.model_command != "check":
        return 0
    result = checker(connection)
    print(result.message)
    if not result.ok or not args.call:
        return 0 if result.ok else 1
    from marketforge.agent.orchestrator import describe_failure

    try:
        print(call(settings))
    except Exception as exc:  # provider errors may echo the request, so only the safe text is shown
        print(describe_failure(exc)[1])
        return 1
    return 0
