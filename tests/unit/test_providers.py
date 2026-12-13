import httpx2 as httpx
import pytest

from marketforge.agent.providers import PROVIDERS, check_connection, connect
from marketforge.agent.settings import AgentSettings, build_model
from marketforge.domain import AgentUnavailable

SECRET = "secret-value-123"


def answer(handler):
    seen = []

    def wrapped(request):
        seen.append(request)
        return handler(request)

    return httpx.MockTransport(wrapped), seen


def test_one_shared_key_works_with_every_provider():
    """The terminal app stores one key and passes it as MARKETFORGE_API_KEY, whatever provider is selected."""
    for provider in PROVIDERS.values():
        url = "https://api.example.test/v1" if provider.id == "custom" else None
        model = build_model(AgentSettings(model=f"{provider.id}:some-model", base_url=url, api_key=SECRET))
        assert model.model_name == "some-model"


def test_own_variable_of_a_provider_is_used(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", SECRET)
    connection = connect("google:gemini-x")
    assert (connection.key, connection.key_source) == (SECRET, "GEMINI_API_KEY")
    assert SECRET not in repr(connection)


def test_a_key_is_never_sent_to_another_vendor(monkeypatch):
    with pytest.raises(AgentUnavailable, match="Ключ не отправлен") as error:
        connect("openrouter:a/b", None, "sk-ant-" + SECRET)
    assert SECRET not in str(error.value)
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-own")
    assert connect("openrouter:a/b", None, "sk-ant-" + SECRET).key == "sk-or-own"
    assert connect("ollama:m", "https://remote.example.test/v1", "sk-ant-" + SECRET).key is None


def test_placeholder_instead_of_a_key_is_explained():
    for wrong in ("твой_ключ", "two words"):
        with pytest.raises(AgentUnavailable, match="недопустимые символы"):
            connect("anthropic:claude-x", None, wrong)


@pytest.mark.parametrize(("model", "url", "message"), [
    (None, None, "LLM не настроена"),
    ("claude-x", None, "Неизвестный провайдер"),
    ("nobody:model", None, "Неизвестный провайдер"),
    ("anthropic:", None, "нужно имя модели"),
    ("anthropic:claude-x", "https://api.example.test/v1", "его не использует"),
    ("custom:model", None, "нужен адрес"),
    ("custom:model", "http://api.example.test/v1", "HTTPS"),
])
def test_wrong_settings_are_explained(model, url, message):
    with pytest.raises(AgentUnavailable, match=message):
        connect(model, url, SECRET)


def test_compatible_model_names_may_contain_a_colon():
    connection = connect("vendor/model:free", "https://api.example.test/v1", SECRET)
    assert (connection.provider.id, connection.model) == ("custom", "vendor/model:free")


@pytest.mark.parametrize(("provider", "header", "payload"), [
    ("anthropic", "x-api-key", {"data": [{"id": "m"}]}),
    ("google", "x-goog-api-key", {"models": [{"name": "models/m", "supportedGenerationMethods": ["generateContent"]}, {"name": "models/embed", "supportedGenerationMethods": ["embedContent"]}]}),
    ("openai", "authorization", {"data": [{"id": "m"}]}),
])
def test_ready_provider_lists_models_and_keeps_the_key_out_of_the_address(provider, header, payload):
    transport, seen = answer(lambda request: httpx.Response(200, json=payload))
    result = check_connection(connect(f"{provider}:m", None, SECRET), transport=transport)
    assert result.ok and result.models == ("m",)
    assert SECRET in seen[0].headers[header] and SECRET not in str(seen[0].url)


@pytest.mark.parametrize(("provider", "status", "code"), [
    ("anthropic", 401, "key_rejected"), ("google", 400, "key_rejected"), ("openai", 403, "forbidden"),
    ("openai", 429, "rate_limited"), ("openai", 404, "provider_error"), ("openai", 500, "provider_error"),
])
def test_refusals_have_a_clear_reason_without_the_answer_text(provider, status, code):
    transport, _ = answer(lambda request: httpx.Response(status, text=f"your key {SECRET}"))
    result = check_connection(connect(f"{provider}:m", None, SECRET), transport=transport)
    assert (result.ok, result.code) == (False, code)
    assert SECRET not in result.message


def test_network_failure_and_strange_answers():
    def offline(request):
        raise httpx.ConnectError(f"failed with {SECRET}")

    transport, _ = answer(offline)
    result = check_connection(connect("openai:m", None, SECRET), transport=transport)
    assert result.code == "unreachable" and SECRET not in result.message
    assert "ollama serve" in check_connection(connect("ollama:m"), transport=transport).message
    for body in ("<html>", "[]", '{"data": 5}'):
        transport, _ = answer(lambda request: httpx.Response(200, text=body))
        assert check_connection(connect("openai:m", None, SECRET), transport=transport).code == "provider_error"


def test_a_redirect_does_not_carry_the_key_away():
    transport, seen = answer(lambda request: httpx.Response(302, headers={"location": "https://attacker.test/"}))
    assert not check_connection(connect("openai:m", None, SECRET), transport=transport).ok
    assert len(seen) == 1


def test_openrouter_key_is_checked_separately_from_its_public_model_list():
    transport, _ = answer(lambda request: httpx.Response(401 if request.url.path.endswith("/key") else 200, json={"data": [{"id": "m"}]}))
    assert check_connection(connect("openrouter:m", None, SECRET), transport=transport).code == "key_rejected"


def test_openai_key_is_not_used_for_a_compatible_server(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", SECRET)
    with pytest.raises(AgentUnavailable, match="MARKETFORGE_API_KEY"):
        connect("openai:m", "https://api.example.test/v1")


def test_a_key_pasted_as_a_model_or_inside_the_address_is_not_repeated():
    with pytest.raises(AgentUnavailable) as error:
        connect(SECRET)
    assert SECRET not in str(error.value)
    with pytest.raises(AgentUnavailable, match="не должно быть параметров") as error:
        connect("custom:m", f"https://api.example.test/v1?key={SECRET}", "k")
    assert SECRET not in str(error.value)


def test_missing_model_is_named():
    transport, _ = answer(lambda request: httpx.Response(200, json={"data": [{"id": "qwen:latest"}]}))
    assert check_connection(connect("ollama:qwen"), transport=transport).ok
    result = check_connection(connect("ollama:other"), transport=transport)
    assert result.code == "model_not_found" and "ollama pull other" in result.message
