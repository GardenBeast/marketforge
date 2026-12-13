import io
import os

import pytest

from marketforge import model_cli
from marketforge.agent.providers import Check, connect
from marketforge.agent_cli import build_parser
from marketforge.agent.settings import AgentSettings
from marketforge.domain import AgentUnavailable
from marketforge.tui_config import KEYRING_ACCOUNT, SERVICE_NAME, config_path, load_user_settings, save_user_settings


def ready(connection):
    return Check(True, "ready", "связь есть", ("model-a", "model-b"))


class Terminal(io.StringIO):
    def isatty(self):
        return True


def choose(*args, monkeypatch, stdin="", answers=(), secret="", checker=ready):
    monkeypatch.setattr("sys.stdin", io.StringIO(stdin) if stdin else Terminal())
    replies = iter(answers)
    return model_cli.run(build_parser().parse_args(["model", "set", *args]), ask=lambda _: next(replies), ask_secret=lambda _: secret, checker=checker)


def test_questions_lead_to_a_saved_choice_without_the_key_in_files_or_output(monkeypatch, capsys):
    assert choose(monkeypatch=monkeypatch, answers=("99", "google", "zzz", "2"), secret="AIza-secret") == 0
    assert "AIza-secret" not in capsys.readouterr().out
    assert "AIza-secret" not in config_path().read_text(encoding="utf-8")
    assert load_user_settings() == {"model": "google:model-b", "base_url": None, "api_key": "AIza-secret"}


def test_switching_back_remembers_each_key_and_never_mixes_them(monkeypatch, isolated_user):
    save_user_settings(model="openai:first", api_key="key-from-terminal-app")
    choose("groq:model-a", "--key-stdin", monkeypatch=monkeypatch, stdin="gsk_two\n")
    assert load_user_settings()["api_key"] == "gsk_two"
    choose("ollama:model-a", monkeypatch=monkeypatch)
    assert load_user_settings()["api_key"] is None
    choose("openai:model-a", monkeypatch=monkeypatch)
    assert load_user_settings()["api_key"] == "key-from-terminal-app"
    assert isolated_user[(SERVICE_NAME, f"{KEYRING_ACCOUNT}:groq")] == "gsk_two"


def test_each_server_of_your_own_has_its_own_key(monkeypatch):
    sent = []

    def record(connection):
        sent.append((connection.url, connection.key))
        return ready(connection)

    choose("custom:model-a", "--base-url", "https://a.example.test/v1", "--key-stdin", monkeypatch=monkeypatch, stdin="key-a\n", checker=record)
    monkeypatch.setenv("OPENAI_API_KEY", "key-openai")
    for spec in ("custom:model-a", "openai:model-a"):
        monkeypatch.setattr("sys.stdin", io.StringIO(""))
        with pytest.raises(AgentUnavailable, match="--key-stdin"):
            model_cli.run(build_parser().parse_args(["model", "set", spec, "--base-url", "https://b.example.test/v1"]), checker=record)
    choose("custom:model-a", "--base-url", "https://a.example.test/v1/", monkeypatch=monkeypatch, checker=record)
    assert sent == [("https://a.example.test/v1", "key-a")] * 2


def test_listing_openai_ignores_the_address_of_another_server(monkeypatch):
    sent = []

    def record(connection):
        sent.append((connection.url, connection.key))
        return ready(connection)

    monkeypatch.setenv("OPENAI_API_KEY", "key-openai")
    monkeypatch.setenv("MARKETFORGE_BASE_URL", "https://other.example.test/v1")
    assert model_cli.run(build_parser().parse_args(["model", "list", "openai"]), checker=record) == 0
    assert sent == [("https://api.openai.com/v1", "key-openai")]


def test_own_address_is_cleared_when_the_provider_changes(monkeypatch):
    choose("custom:model-a", "--base-url", "https://api.example.test/v1", monkeypatch=monkeypatch, secret="k")
    assert load_user_settings()["base_url"] == "https://api.example.test/v1"
    choose("ollama:model-a", monkeypatch=monkeypatch)
    assert load_user_settings()["base_url"] is None


def test_failed_check_saves_nothing(monkeypatch, isolated_user):
    with pytest.raises(AgentUnavailable, match="Ничего не сохранено"):
        choose("groq:m", "--key-stdin", monkeypatch=monkeypatch, stdin="wrong\n", checker=lambda _: Check(False, "key_rejected", "ключ не принят"))
    assert not config_path().exists() and not isolated_user


def test_key_from_the_environment_is_not_copied_to_storage(monkeypatch, isolated_user, capsys):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_env")
    choose("groq:model-a", monkeypatch=monkeypatch)
    assert not isolated_user and "из переменной GROQ_API_KEY" in capsys.readouterr().out


def test_saved_settings_do_not_mix_with_a_model_from_the_environment(monkeypatch):
    save_user_settings(model="custom:m", base_url="https://api.example.test/v1", api_key="saved")
    monkeypatch.setenv("MARKETFORGE_MODEL", "ollama:local")
    model_cli.use_saved_settings()
    assert AgentSettings.from_env().base_url is None and "MARKETFORGE_API_KEY" not in os.environ
    monkeypatch.delenv("MARKETFORGE_MODEL")
    model_cli.use_saved_settings()
    settings = AgentSettings.from_env()
    assert connect(settings.model, settings.base_url, settings.api_key).key == "saved"


def test_show_and_check_never_print_the_key(monkeypatch, capsys):
    monkeypatch.setenv("MARKETFORGE_MODEL", "openai:m")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-hidden")

    def broken(settings):
        raise RuntimeError("request with sk-hidden failed")

    assert model_cli.run(build_parser().parse_args(["model"])) == 0
    assert model_cli.run(build_parser().parse_args(["model", "check", "--call"]), checker=ready, call=broken) == 1
    out = capsys.readouterr().out
    assert "OPENAI_API_KEY" in out and "sk-hidden" not in out


@pytest.mark.parametrize("calls_tool", [True, False])
def test_call_check_requires_tool_support(calls_tool):
    from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
    from pydantic_ai.models.function import FunctionModel

    def reply(messages, info):
        return ModelResponse(parts=[ToolCallPart("ping", {})] if calls_tool and len(messages) == 1 else [TextPart("готово")])

    if calls_tool:
        assert "вызвала инструмент" in model_cli._call(AgentSettings(), FunctionModel(reply))
    else:
        with pytest.raises(Exception, match="tool calling"):
            model_cli._call(AgentSettings(), FunctionModel(reply))
