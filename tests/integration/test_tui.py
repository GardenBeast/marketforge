from __future__ import annotations

import asyncio

import pytest
from textual.widgets import Input, Static

from marketforge.domain.models import BusinessProfile
from marketforge.storage.repository import Repository
from marketforge.tui import MarketForgeApp, ProfileScreen, main
from marketforge.tui_config import load_user_settings, save_user_settings
from marketforge.terminal import main as terminal_main
from marketforge.terminal import TerminalWorkspace


@pytest.fixture(autouse=True)
def isolated_keyring(monkeypatch):
    secrets = {}
    monkeypatch.setattr("marketforge.tui_config.keyring.get_password", lambda service, account: secrets.get((service, account)))
    monkeypatch.setattr("marketforge.tui_config.keyring.set_password", lambda service, account, value: secrets.__setitem__((service, account), value))
    monkeypatch.setattr("marketforge.tui_config.keyring.delete_password", lambda service, account: secrets.pop((service, account), None))
    return secrets


def test_brand_displays_an_ascii_m_monogram(monkeypatch, tmp_path):
    async def scenario():
        monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
        app = MarketForgeApp(source="simulated")

        async with app.run_test(size=(110, 34)):
            brand = app.query_one("#brand", Static)
            logo = app.query_one("#brand-logo", Static)
            assert r"|\/|" == str(logo.renderable)
            assert "MARKETFORGE" in str(brand.renderable)

    asyncio.run(scenario())


def test_shell_avoids_panel_backgrounds_and_heavy_outlines():
    css = MarketForgeApp.CSS

    assert "Screen { background: #0b100f" in css
    assert "#brand-logo" in css
    assert "background: #111a16" not in css
    assert "background: #151e19" not in css
    assert "border: tall #c8ff5a" not in css
    assert "border: round #c8ff5a" not in css


def test_help_and_plain_text_explain_the_first_run(monkeypatch, tmp_path):
    async def scenario():
        monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
        app = MarketForgeApp(source="simulated")

        async with app.run_test(size=(110, 34)) as pilot:
            command = app.query_one("#command-input", Input)
            command.value = "/help"
            await pilot.press("enter")
            await pilot.pause()
            command.value = "find competitors"
            await pilot.press("enter")
            await pilot.pause()
            assert "тест" in str(app.query_one("#status", Static).render())

        assert any("/research" in line and "/monitor" in line for line in app._transcript)
        assert any("Первый запуск" in line and "/profile" in line and "/model" in line for line in app._transcript)

    asyncio.run(scenario())


def test_terminal_runner_uses_ordinary_scrolling_prompt(monkeypatch, tmp_path):
    from io import StringIO

    from marketforge.terminal import TerminalWorkspace

    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    output = StringIO()
    workspace = TerminalWorkspace(source="simulated", db_path=tmp_path / "market.sqlite", stdin=StringIO("/help\n/quit\n"), stdout=output)

    workspace.run()

    rendered = output.getvalue()
    assert "MARKETFORGE" in rendered
    assert "❯ " in rendered
    assert "\x1b[2J" not in rendered
    assert "\x1b[?1049h" not in rendered


def test_terminal_startup_shows_saved_business_context(monkeypatch, tmp_path, isolated_keyring):
    from io import StringIO

    from marketforge.terminal import TerminalWorkspace

    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    save_user_settings(model="ollama:qwen3:8b")
    db_path = tmp_path / "market.sqlite"
    repository = Repository(db_path)
    try:
        repository.save_business_profile(BusinessProfile(
            name="Бизнес Андрея",
            product="Пуховик",
            niche="Одежда",
            region="Россия",
            unit_cost=2500,
            current_price=6790,
            goals=["удерживать маржу"],
        ))
    finally:
        repository.close()
    output = StringIO()
    workspace = TerminalWorkspace(source="simulated", db_path=db_path, stdin=StringIO(), stdout=output)

    workspace.render_startup()

    rendered = output.getvalue()
    assert "Бизнес Андрея" in rendered
    assert "Пуховик" in rendered
    assert "Одежда" in rendered
    assert "Россия" in rendered
    assert "2500" in rendered
    assert "6790" in rendered
    assert "удерживать маржу" in rendered
    assert "ollama:qwen3:8b" in rendered
    assert "simulated" in rendered


def test_terminal_profile_prompt_saves_business_details(monkeypatch, tmp_path):
    from io import StringIO

    from marketforge.terminal import TerminalWorkspace

    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    inputs = StringIO("Sever\nПуховик\nОдежда\nРоссия\n2500\n6790\nмаржа 50%\n")
    output = StringIO()
    workspace = TerminalWorkspace(source="simulated", db_path=tmp_path / "market.sqlite", stdin=inputs, stdout=output)

    workspace.handle("/profile")

    profile = workspace._get_profile()
    assert profile is not None
    assert profile.name == "Sever"
    assert profile.product == "Пуховик"
    assert profile.niche == "Одежда"
    assert profile.unit_cost == 2500
    assert profile.current_price == 6790
    assert profile.goals == ["маржа 50%"]
    assert "Профиль сохранён" in output.getvalue()


def test_terminal_key_prompt_hides_key_in_transcript(monkeypatch, tmp_path, isolated_keyring):
    from io import StringIO

    from marketforge.terminal import TerminalWorkspace

    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    output = StringIO()
    workspace = TerminalWorkspace(source="simulated", db_path=tmp_path / "market.sqlite", stdin=StringIO(), stdout=output, secret_reader=lambda prompt: "secret-never-print")

    workspace.handle("/key")

    assert "secret-never-print" not in output.getvalue()
    assert load_user_settings()["api_key"] == "secret-never-print"


def test_terminal_research_command_dispatches_through_orchestrator(monkeypatch, tmp_path):
    from io import StringIO

    from marketforge.terminal import TerminalWorkspace

    class FakeRun:
        status = "completed"
        provider = "fake"
        llm_requests = 1
        tool_calls = 2
        error = None
        summary = "research complete"
        proposal_id = None
        analysis_id = None
        limitations = []

    class FakeOrchestrator:
        def __init__(self):
            self.prompts = []

        def research(self, prompt):
            self.prompts.append(prompt)
            return FakeRun()

        def monitor(self, prompt):
            self.prompts.append(prompt)
            return FakeRun()

    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    db_path = tmp_path / "market.sqlite"
    repository = Repository(db_path)
    try:
        repository.save_business_profile(BusinessProfile(name="Sever", product="Пуховик", niche="Одежда"))
    finally:
        repository.close()
    fake = FakeOrchestrator()
    workspace = TerminalWorkspace(
        source="simulated", db_path=db_path, stdin=StringIO(), stdout=StringIO(),
        orchestrator_factory=lambda source, db, on_step: fake,
    )

    workspace.handle("/research верхняя одежда")

    assert fake.prompts == ["верхняя одежда"]
    assert "research complete" in workspace.stdout.getvalue()


def test_terminal_workspace_uses_styled_scrolling_sections(monkeypatch, tmp_path):
    from io import StringIO

    from marketforge.terminal import TerminalWorkspace

    class TerminalBuffer(StringIO):
        def isatty(self):
            return True

    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    output = TerminalBuffer()
    workspace = TerminalWorkspace(source="simulated", db_path=tmp_path / "market.sqlite", stdin=StringIO(), stdout=output)

    workspace.render_startup()
    workspace.handle("/help")

    rendered = output.getvalue()
    assert "MARKETFORGE" in rendered
    assert "статус проекта" in rendered
    assert "Режим" in rendered
    assert "Модель" in rendered
    assert "\x1b[" in rendered
    assert "\x1b[2J" not in rendered
    assert "\x1b[?1049h" not in rendered


def test_marketforge_console_command_uses_textual_entrypoint(monkeypatch, tmp_path):
    calls = []

    class FakeApp:
        def run(self, **kwargs):
            calls.append(kwargs)

    monkeypatch.setattr("marketforge.tui.MarketForgeApp", lambda **kwargs: FakeApp())
    assert main(["--source", "simulated", "--db", str(tmp_path / "test.sqlite")]) == 0
    assert calls == [{"inline": True, "inline_no_clear": True}]


def test_agent_cli_is_unchanged_and_separate(monkeypatch):
    from marketforge.agent_cli import main as agent_main

    monkeypatch.setattr("marketforge.agent_cli._dispatch", lambda args, db: 7)
    assert agent_main(["--source", "simulated", "runs"]) == 7


def test_prompt_toolbar_lists_core_commands(monkeypatch, tmp_path):
    from io import StringIO
    from html import unescape

    from marketforge.terminal import TerminalWorkspace

    output = StringIO()
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    workspace = TerminalWorkspace(source="simulated", db_path=tmp_path / "market.sqlite", stdin=StringIO(), stdout=output)

    toolbar = unescape(workspace._toolbar().value)
    assert "/help" in toolbar
    assert "/profile" in toolbar
    assert "/research" in toolbar
    assert "simulated" in toolbar


def test_first_screen_shows_saved_business_context(monkeypatch, tmp_path, isolated_keyring):
    async def scenario():
        monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
        monkeypatch.delenv("MARKETFORGE_MODEL", raising=False)
        save_user_settings(model="ollama:qwen3:8b")
        db_path = tmp_path / "marketforge.sqlite"
        repository = Repository(db_path)
        try:
            repository.save_business_profile(BusinessProfile(
                name="Бизнес Андрея",
                product="Пуховик",
                niche="Одежда",
                region="Россия",
                unit_cost=2500,
                current_price=6790,
                goals=["удерживать маржу", "расти в продажах"],
            ))
        finally:
            repository.close()
        app = MarketForgeApp(source="simulated", db_path=db_path)

        async with app.run_test(size=(110, 34)):
            transcript = "\n".join(app._transcript)
            assert "Бизнес Андрея" in transcript
            assert "Пуховик" in transcript
            assert "Одежда" in transcript
            assert "Россия" in transcript
            assert "себестоимость 2500" in transcript
            assert "цена 6790" in transcript
            assert "удерживать маржу" in transcript
            assert "ollama:qwen3:8b" in transcript
            assert "/research" in transcript and "/monitor" in transcript

    asyncio.run(scenario())


def test_profile_dialog_explains_required_fields(monkeypatch, tmp_path):
    async def scenario():
        monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
        app = MarketForgeApp(source="simulated")

        async with app.run_test(size=(110, 34)) as pilot:
            command = app.query_one("#command-input", Input)
            command.value = "/profile"
            await pilot.press("enter")
            await pilot.pause()
            notes = " ".join(str(note.render()) for note in app.screen.query(".dialog-note"))
            assert "ниша" in notes.lower()
            assert "название" in notes.lower()

    asyncio.run(scenario())


def test_model_can_be_selected_in_the_terminal(monkeypatch, tmp_path, isolated_keyring):
    async def scenario():
        monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
        monkeypatch.delenv("MARKETFORGE_MODEL", raising=False)
        app = MarketForgeApp(source="simulated")

        async with app.run_test(size=(110, 34)) as pilot:
            command = app.query_one("#command-input", Input)
            command.value = "/model ollama:qwen3:8b"
            await pilot.press("enter")
            await pilot.pause()

        assert any("Модель выбрана: ollama:qwen3:8b" in line for line in app._transcript)
        assert all("API_KEY" not in line for line in app._transcript)
        assert app._active_model() == "ollama:qwen3:8b"

    asyncio.run(scenario())


def test_startup_reads_model_without_accessing_credential_store(monkeypatch, tmp_path):
    async def scenario():
        monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
        monkeypatch.delenv("MARKETFORGE_MODEL", raising=False)
        save_user_settings(model="openai:gpt-4.1-mini")

        def unavailable(*args, **kwargs):
            raise RuntimeError("credential manager is locked")

        monkeypatch.setattr("marketforge.tui_config.keyring.get_password", unavailable)
        app = MarketForgeApp(source="simulated")

        async with app.run_test(size=(110, 34)):
            assert app._active_model() == "openai:gpt-4.1-mini"
            assert "Выбери модель" not in "\n".join(app._transcript)

    asyncio.run(scenario())


def test_secret_prompt_stores_key_without_echoing_it(monkeypatch, tmp_path, isolated_keyring):
    async def scenario():
        monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
        monkeypatch.setenv("MARKETFORGE_API_KEY", "test-before-entry")
        app = MarketForgeApp(source="simulated")

        async with app.run_test(size=(110, 34)) as pilot:
            command = app.query_one("#command-input", Input)
            command.value = "/key"
            await pilot.press("enter")
            await pilot.pause()
            key_input = app.query_one("#provider-key", Input)
            key_input.value = "never-print-this-key"
            await pilot.press("enter")
            await pilot.pause()

        assert "never-print-this-key" not in "\n".join(app._transcript)
        assert load_user_settings()["api_key"] == "never-print-this-key"

    asyncio.run(scenario())


def test_profile_dialog_saves_business_context(monkeypatch, tmp_path):
    async def scenario():
        monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
        monkeypatch.delenv("MARKETFORGE_MODEL", raising=False)
        app = MarketForgeApp(source="simulated")

        async with app.run_test(size=(110, 34)) as pilot:
            command = app.query_one("#command-input", Input)
            command.value = "/profile"
            await pilot.press("enter")
            await pilot.pause()
            app.query_one("#profile-name", Input).value = "Sever"
            app.query_one("#profile-product", Input).value = "Winter jacket"
            app.query_one("#profile-niche", Input).value = "Outdoor apparel"
            app.query_one("#profile-cost", Input).value = "3100"
            app.query_one("#profile-price", Input).value = "6790"
            await pilot.click("#profile-goals")
            await pilot.press("enter")
            await pilot.pause()

        profile = app._get_profile()
        assert profile is not None
        assert profile.name == "Sever" and profile.unit_cost == 3100
        assert any("Профиль сохранён: Sever" in line for line in app._transcript)
        assert any("Дальше выбери модель: /model" in line for line in app._transcript)

    asyncio.run(scenario())
