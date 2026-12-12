"""Interactive terminal application for MarketForge."""

from __future__ import annotations

import argparse
import os
import shlex
import sys
from pathlib import Path

from rich.text import Text
from textual import on, work
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Input, RichLog, Static

from marketforge.agent import AgentOrchestrator, AgentSettings
from marketforge.agent_cli import connector_factory
from marketforge.domain import BusinessProfile, MarketForgeError
from marketforge.domain.agent_models import AgentRun, AgentStep
from marketforge.storage import Repository
from marketforge.tui_config import (
    activate_user_settings,
    config_path,
    database_path,
    load_model_setting,
    load_user_settings,
    save_user_settings,
    SecretStoreUnavailable,
)


class ProfileScreen(ModalScreen[BusinessProfile | None]):
    """Small first-run form for the business context used by the agent."""

    def __init__(self, profile: BusinessProfile | None = None) -> None:
        super().__init__()
        self.title = ""
        self.profile = profile

    def compose(self) -> ComposeResult:
        profile = self.profile
        with Vertical(id="profile-dialog", classes="dialog"):
            yield Static("Профиль бизнеса", classes="dialog-title")
            yield Static("Название бизнеса · регион", classes="dialog-note")
            yield Input(value=profile.name if profile else "", placeholder="Название бизнеса", id="profile-name")
            yield Input(value=profile.region if profile else "Россия", placeholder="Регион", id="profile-region")
            yield Static("Товар · ниша", classes="dialog-note")
            with Horizontal(classes="form-row"):
                yield Input(value=profile.product if profile else "", placeholder="Товар или продукт", id="profile-product")
                yield Input(value=profile.niche if profile else "", placeholder="Ниша / категория", id="profile-niche")
            yield Static("Экономика · можно пропустить", classes="dialog-note")
            with Horizontal(classes="form-row"):
                yield Input(value=str(profile.unit_cost) if profile and profile.unit_cost is not None else "", placeholder="Себестоимость единицы", id="profile-cost")
                yield Input(value=str(profile.current_price) if profile and profile.current_price is not None else "", placeholder="Текущая цена", id="profile-price")
            yield Input(value=", ".join(profile.goals) if profile else "", placeholder="Цели бизнеса через запятую", id="profile-goals")
            yield Static("", id="profile-error")
            with Horizontal(classes="dialog-actions"):
                yield Button("Сохранить", variant="success", id="save-profile")
                yield Button("Отмена", id="cancel-profile")

    @on(Button.Pressed, "#cancel-profile")
    def handle_cancel_button(self, event: Button.Pressed) -> None:
        self.dismiss(None)

    @on(Button.Pressed, "#save-profile")
    def handle_save_button(self, event: Button.Pressed) -> None:
        self._save_profile_form()

    @on(Input.Submitted, "#profile-goals")
    def handle_submit(self, event: Input.Submitted) -> None:
        self._save_profile_form()

    def _save_profile_form(self) -> None:
        try:
            def value(field: str) -> str:
                return self.query_one(f"#{field}", Input).value.strip()

            def number(field: str) -> float | None:
                raw = value(field)
                return float(raw) if raw else None

            profile = BusinessProfile(
                name=value("profile-name"),
                product=value("profile-product"),
                niche=value("profile-niche"),
                region=value("profile-region") or "Россия",
                unit_cost=number("profile-cost"),
                current_price=number("profile-price"),
                goals=[goal.strip() for goal in value("profile-goals").split(",") if goal.strip()],
            )
        except (ValueError, TypeError) as exc:
            message = str(exc) or "Проверь обязательные поля и числа."
            self.query_one("#profile-error", Static).update(message)
            return
        self.dismiss(profile)


class SecretScreen(ModalScreen[str | None]):
    """A password-style prompt; the typed key is never echoed to the transcript."""

    def compose(self) -> ComposeResult:
        with Vertical(id="secret-dialog", classes="dialog"):
            yield Static("API-ключ", classes="dialog-title")
            yield Input(placeholder="Ввод скрыт", password=True, id="provider-key")
            yield Static("Ключ сохранится в системном хранилище.", classes="dialog-note")
            with Horizontal(classes="dialog-actions"):
                yield Button("Сохранить", variant="success", id="save-key")
                yield Button("Отмена", id="cancel-key")

    @on(Input.Submitted, "#provider-key")
    def handle_submit(self, event: Input.Submitted) -> None:
        self.dismiss(event.value or None)

    @on(Button.Pressed, "#save-key")
    def handle_save_button(self, event: Button.Pressed) -> None:
        key = self.query_one("#provider-key", Input).value
        self.dismiss(key or None)

    @on(Button.Pressed, "#cancel-key")
    def handle_cancel_button(self, event: Button.Pressed) -> None:
        self.dismiss(None)


class MarketForgeApp(App[None]):
    """Command-first TUI for the existing research and monitoring workflows."""

    TITLE = "MarketForge"
    SUB_TITLE = "Рыночная аналитика с опорой на источники"
    CSS = """
    Screen { background: #0b100f; color: #dce7df; }
    #topbar { height: 1; padding: 0 2; background: #0b100f; }
    #brand-logo { width: 15; height: 1; padding: 0; color: #aab5a8; text-style: bold; content-align: left middle; }
    #brand { width: 1fr; color: #aab5a8; text-style: bold; content-align: left middle; }
    #status { width: auto; color: #8e988d; content-align: right middle; }
    #status.needs-model { color: #aab5a8; }
    #transcript { height: 1fr; padding: 1 2; background: #0b100f; scrollbar-background: #0b100f; scrollbar-color: #364039; scrollbar-color-hover: #aab5a8; }
    #input-area { height: 3; padding: 0 2; background: #0b100f; }
    #prompt-mark { width: 2; color: #aab5a8; content-align: left middle; }
    #command-input { height: 1; padding: 0; border: none; background: #0b100f; color: #dce7df; }
    #command-input:focus { border: none; }
    #hint { height: 1; padding: 0 2; background: #0b100f; color: #8e988d; }
    Screen:inline {
        height: 24;
        border: none;
        padding: 0;
        background: #0b100f;
    }
    .dialog { width: 68; height: auto; max-height: 90%; border: none; background: #0b100f; padding: 0 1; }
    ProfileScreen { align: center middle; background: #0b100f; }
    SecretScreen { align: center middle; background: #0b100f; }
    #profile-dialog { height: auto; }
    #secret-dialog { height: auto; }
    .dialog-title { height: 2; color: #aab5a8; text-style: bold; }
    .dialog-note { height: 1; padding: 0 1; color: #aab5a8; }
    .dialog > Input { height: 2; margin: 0; padding: 0 1; border: none; background: #0b100f; color: #dce7df; }
    .dialog > Input:focus { border: none; background: #0b100f; }
    .form-row { height: 2; margin: 0; }
    .form-row Input { width: 1fr; height: 2; margin: 0; padding: 0 1; border: none; background: #0b100f; color: #dce7df; }
    .form-row Input:focus { border: none; background: #0b100f; }
    .dialog-actions { height: 2; align-horizontal: right; }
    .dialog-actions Button { margin-left: 1; background: #0b100f; border: none; color: #aab5a8; }
    .dialog-actions Button:hover { color: #dce7df; }
    #profile-error { height: 2; color: #cf8f82; }
    ModalScreen > Vertical { border: none; background: #0b100f; }
    """

    BINDINGS = [
        ("ctrl+l", "clear_transcript", "Clear"),
        ("ctrl+c", "quit", "Quit"),
    ]

    def __init__(self, *, source: str = "live", db_path: Path | None = None) -> None:
        super().__init__()
        self.source = source
        self._custom_db = db_path
        self.db_path = db_path or database_path(source)
        self._transcript: list[str] = []
        self._busy = False

    def compose(self) -> ComposeResult:
        with Horizontal(id="topbar"):
            yield Static(r"|\/|", id="brand-logo")
            yield Static("MARKETFORGE", id="brand")
            yield Static("", id="status")
        yield RichLog(id="transcript", wrap=True, markup=False, highlight=False, auto_scroll=True)
        with Vertical(id="input-area"):
            with Horizontal():
                yield Static(">", id="prompt-mark")
                yield Input(placeholder="Напиши запрос или команду", id="command-input")
            yield Static("/help  /profile  /model  /research  /monitor", id="hint")

    async def on_mount(self) -> None:
        self._say("Ищи конкурентов, отслеживай изменения, проверяй источники.", "#8e988d")
        self._say("Локальная история; при облачной модели контекст уходит выбранному провайдеру.", "#8e988d")
        profile = self._get_profile()
        model = self._active_model()
        if profile is None and model is None:
            self._say("Первый запуск: /profile → /model → /research", "#aab5a8")
        elif profile is None:
            self._say(f"Модель · {model}    Контекст бизнеса · /profile", "#aab5a8")
        else:
            self._say("Бизнес", "#8e988d")
            self._say(f"{profile.name} · {profile.product} · {profile.niche} · {profile.region}", "#dce7df")
            if profile.unit_cost is not None or profile.current_price is not None:
                cost = f"себестоимость {profile.unit_cost:g}" if profile.unit_cost is not None else None
                price = f"цена {profile.current_price:g}" if profile.current_price is not None else None
                self._say("Экономика · " + " · ".join(item for item in (cost, price) if item), "#8e988d")
            if profile.goals:
                self._say("Цели · " + " · ".join(profile.goals), "#8e988d")
            if model is None:
                self._say("Модель не выбрана · /model ollama:<модель>", "#aab5a8")
            else:
                self._say(f"Модель · {model}", "#8e988d")
                self._say("Облачной модели нужен ключ · /key", "#8e988d")
            self._say("Исследование · /research    Мониторинг · /monitor", "#aab5a8")
        self._refresh_status()
        self.query_one("#command-input", Input).focus()

    def _say(self, message: str, style: str = "#dce7df") -> None:
        self._transcript.append(message)
        self.query_one("#transcript", RichLog).write(Text(message, style=style))

    def _active_model(self) -> str | None:
        return AgentSettings.from_env().model or load_model_setting()

    def _refresh_status(self) -> None:
        model = self._active_model() or "модель не выбрана"
        mode = "тест" if self.source == "simulated" else "live"
        self.query_one("#status", Static).update(f"{mode} / {model}")
        self.query_one("#status", Static).set_class(self._active_model() is None, "needs-model")

    def _get_profile(self) -> BusinessProfile | None:
        repo = Repository(self.db_path)
        try:
            return repo.get_business_profile()
        finally:
            repo.close()

    def _orchestrator(self) -> AgentOrchestrator:
        return AgentOrchestrator(
            self.db_path,
            connector_factory(self.source),
            AgentSettings.from_env(),
            on_step=self._on_step,
        )

    def _on_step(self, step: AgentStep) -> None:
        mark = "✓" if step.ok else "×"
        line = f"  {mark}  {step.tool}  /  {step.result_summary}"
        self.call_from_thread(self._say, line, "#aab5a8" if step.ok else "#cf8f82")

    @on(Input.Submitted, "#command-input")
    def handle_command(self, event: Input.Submitted) -> None:
        text = event.value.strip()
        event.input.value = ""
        if not text:
            return
        self._say(f"> {text}", "#dce7df")
        if self._busy:
            self._say("Агент ещё работает. Дождись завершения текущего запуска.", "#aab5a8")
            return
        if not text.startswith("/"):
            self._handle_plain_text(text)
            return
        try:
            parts = shlex.split(text)
        except ValueError as exc:
            self._say(f"Не получилось разобрать команду: {exc}", "#cf8f82")
            return
        command, args = parts[0].lower(), parts[1:]
        if command == "/help":
            self._show_help()
        elif command == "/model":
            self._model_command(args)
        elif command == "/key":
            self.push_screen(SecretScreen(), self._save_key)
        elif command == "/base-url":
            self._base_url_command(args)
        elif command == "/profile":
            self.push_screen(ProfileScreen(self._get_profile()), self._save_profile)
        elif command == "/source":
            self._source_command(args)
        elif command == "/research":
            self._start_agent("research", " ".join(args) or "Найди прямых конкурентов, за которыми стоит следить")
        elif command == "/monitor":
            self._start_agent("monitor", " ".join(args) or "Что изменилось у конкурентов и как это влияет на мой бизнес?")
        elif command == "/watchlist":
            self._show_watchlist()
        elif command == "/confirm":
            self._confirm(args)
        elif command == "/reject":
            self._reject(args)
        elif command == "/runs":
            self._show_runs()
        elif command in {"/quit", "/exit"}:
            self.exit()
        elif command == "/clear":
            self.action_clear_transcript()
        else:
            self._say(f"Неизвестная команда: {command}. Введи /help.", "#cf8f82")

    def _handle_plain_text(self, text: str) -> None:
        if self._get_profile() is None:
            self._say("Сначала заполни профиль бизнеса: /profile", "#aab5a8")
            return
        try:
            watchlist = self._orchestrator().toolbox().get_watchlist().items
        except MarketForgeError as exc:
            self._say(str(exc), "#cf8f82")
            return
        kind = "monitor" if watchlist else "research"
        self._say(f"→ В /{kind.lower()}\n  Доступ к управлению: /help", "#8e988d")
        self._start_agent(kind, text)

    def _show_help(self) -> None:
        self._say(
            "Команды\n"
            "  /profile                 профиль бизнеса и экономика\n"
            "  /model <provider:model> выбор Ollama, OpenAI, Anthropic или Google\n"
            "  /key                    скрытый ввод ключа провайдера\n"
            "  /base-url <url>         OpenAI-совместимый endpoint\n"
            "  /source live|simulated  отдельные базы живых и вымышленных данных\n"
            "  /research [цель]        поиск и оценка конкурентов\n"
            "  /confirm <proposal-id>  подтвердить watchlist\n"
            "  /reject <proposal-id>   отклонить предложение\n"
            "  /monitor [вопрос]       новые наблюдения и анализ изменений\n"
            "  /watchlist  /runs  /clear  /quit\n"
            "Обычный текст направляется в поиск до создания списка конкурентов, затем — в мониторинг.",
            "#8e988d",
        )

    def _model_command(self, args: list[str]) -> None:
        if not args or args[0] == "list":
            current = self._active_model() or "не выбрана"
            self._say(
                f"Сейчас: {current}\n"
                "Примеры: /model ollama:qwen3:8b | /model openai:gpt-4.1-mini | "
                "/model anthropic:claude-sonnet-4-5 | /model google:gemini-2.5-flash\n"
                "Для облачной модели введи /key. По умолчанию Ollama: 127.0.0.1:11434.",
            )
            return
        model = args[0]
        provider, separator, model_name = model.partition(":")
        if not separator or not model_name.strip() or provider not in {"ollama", "openai", "anthropic", "google"}:
            self._say("Формат: /model <ollama|openai|anthropic|google>:<название-модели>", "#cf8f82")
            return
        save_user_settings(model=model)
        os.environ["MARKETFORGE_MODEL"] = model
        if self.is_mounted:
            self._refresh_status()
        self._say(f"Модель выбрана: {model}. Конфигурация: {config_path()}", "#aab5a8")
        if provider != "ollama":
            try:
                has_key = bool(os.getenv("MARKETFORGE_API_KEY") or load_user_settings().get("api_key"))
            except SecretStoreUnavailable:
                self._say("Не удалось проверить системное хранилище ключей.", "#cf8f82")
                return
            if not has_key:
                self._say("Ключ не настроен. Введи /key для скрытого ввода.", "#aab5a8")

    def _save_key(self, key: str | None) -> None:
        if key is None:
            self._say("Ввод ключа отменён.", "#74877d")
            return
        try:
            save_user_settings(api_key=key)
        except SecretStoreUnavailable as exc:
            self._say(str(exc), "#cf8f82")
            return
        os.environ["MARKETFORGE_API_KEY"] = key
        self._say("Ключ сохранён в диспетчер учётных данных ОС; в истории диалога его нет.", "#aab5a8")

    def _base_url_command(self, args: list[str]) -> None:
        if not args:
            self._say("Формат: /base-url https://provider.example/v1 (HTTP разрешён только для localhost)", "#aab5a8")
            return
        value = args[0]
        save_user_settings(base_url=value)
        os.environ["MARKETFORGE_BASE_URL"] = value
        self._say(f"Совместимый endpoint сохранён: {value}", "#aab5a8")

    def _save_profile(self, profile: BusinessProfile | None) -> None:
        if profile is None:
            self._say("Профиль без изменений.", "#74877d")
            return
        try:
            repo = Repository(self.db_path)
            try:
                repo.save_business_profile(profile)
            finally:
                repo.close()
        except (MarketForgeError, OSError, ValueError) as exc:
            self._say(f"Не удалось сохранить профиль: {exc}", "#cf8f82")
            return
        self._say(f"Профиль сохранён: {profile.name} · {profile.product} · {profile.region}", "#aab5a8")
        if self._active_model() is None:
            self._say("Дальше выбери модель: /model. Для локального старта подойдёт Ollama.", "#aab5a8")
        else:
            self._say("Профиль и модель готовы. Запусти /research, чтобы найти конкурентов.", "#aab5a8")

    def _source_command(self, args: list[str]) -> None:
        if len(args) != 1 or args[0] not in {"live", "simulated"}:
            self._say("Формат: /source live|simulated", "#aab5a8")
            return
        if args[0] == self.source:
            self._say(f"Уже выбран источник: {self.source}.", "#74877d")
            return
        if self._custom_db is not None:
            self._say("Выбрана отдельная --db; переключение источника отключено, чтобы не смешать историю.", "#cf8f82")
            return
        self.source = args[0]
        self.db_path = database_path(self.source)
        self._refresh_status()
        self._say(f"Источник данных: {self.source}. База: {self.db_path}", "#aab5a8")

    def _show_watchlist(self) -> None:
        try:
            items = self._orchestrator().toolbox().get_watchlist().items
        except MarketForgeError as exc:
            self._say(str(exc), "#cf8f82")
            return
        if not items:
            self._say(f"Список пуст. Запусти /research, проверь предложение и подтверди через /confirm <proposal-id>.", "#aab5a8")
            return
        self._say("Подтверждённые конкуренты:\n" + "\n".join(f"  {item.entity_id}  ·  {item.name}  ·  {item.url}" for item in items))

    def _confirm(self, args: list[str]) -> None:
        if len(args) != 1:
            self._say("Формат: /confirm <proposal-id>", "#aab5a8")
            return
        try:
            watchlist = self._orchestrator().confirm(args[0]).items
        except MarketForgeError as exc:
            self._say(str(exc), "#cf8f82")
            return
        self._say("Watchlist подтверждён тобой:\n" + "\n".join(f"  {item.name}  ·  {item.url}" for item in watchlist), "#aab5a8")

    def _reject(self, args: list[str]) -> None:
        if len(args) != 1:
            self._say("Формат: /reject <proposal-id>", "#aab5a8")
            return
        try:
            self._orchestrator().reject(args[0])
        except MarketForgeError as exc:
            self._say(str(exc), "#cf8f82")
            return
        self._say("Предложение отклонено. Список конкурентов не изменён.", "#aab5a8")

    def _show_runs(self) -> None:
        runs = self._orchestrator().state.list_runs(10)
        if not runs:
            self._say("Запусков пока нет.", "#74877d")
            return
        self._say("Последние запуски:\n" + "\n".join(
            f"  {run.started_at:%Y-%m-%d %H:%M}  {run.kind}/{run.trigger}  {run.status}  {run.provider or 'без модели'}"
            for run in runs
        ))

    def _start_agent(self, kind: str, prompt: str) -> None:
        if self._busy:
            self._say("Агент уже выполняет запрос.", "#aab5a8")
            return
        self._busy = True
        command_input = self.query_one("#command-input", Input)
        command_input.disabled = True
        self.query_one("#hint", Static).update(f"{kind.capitalize()} running · input temporarily disabled")
        self._say(f"Запуск: {kind} · источник {self.source} · {self._active_model() or 'модель не настроена'}", "#b0c1b6")
        self._run_agent(kind, prompt)

    @work(thread=True, exclusive=True, group="agent")
    def _run_agent(self, kind: str, prompt: str) -> None:
        orchestrator: AgentOrchestrator | None = None
        try:
            orchestrator = self._orchestrator()
            run = orchestrator.research(prompt) if kind == "research" else orchestrator.monitor(prompt)
            self.call_from_thread(self._render_run, run, orchestrator)
        except (MarketForgeError, ValueError) as exc:
            self.call_from_thread(self._say, f"Ошибка запуска: {exc}", "#cf8f82")
        except Exception as exc:
            self.call_from_thread(self._say, f"Сбой запуска ({type(exc).__name__}). Проверь провайдера и настройки источника.", "#cf8f82")
        finally:
            self.call_from_thread(self._finish_run)

    def _render_run(self, run: AgentRun, orchestrator: AgentOrchestrator) -> None:
        provider = run.provider or "LLM не вызывался"
        self._say(f"RUN  {run.status}  ·  {provider}  ·  запросов к LLM: {run.llm_requests}  ·  вызовов инструментов: {run.tool_calls}", "#aab5a8")
        if run.error:
            self._say(run.error, "#cf8f82")
        if run.summary:
            self._say(run.summary)
        if run.proposal_id:
            proposal = orchestrator.state.get_proposal(run.proposal_id)
            candidates = {item.candidate_id: item for item in orchestrator.toolbox().list_candidates().candidates}
            lines = [f"  {candidate_id}  ·  {candidates[candidate_id].title}" for candidate_id in proposal.candidate_ids if candidate_id in candidates]
            self._say(f"Предложение {run.proposal_id} · требуется проверка человеком\n" + "\n".join(lines) + f"\nПодтверди: /confirm {run.proposal_id}", "#aab5a8")
        if run.analysis_id:
            analysis = orchestrator.toolbox().get_analysis(run.analysis_id)
            self._say("ФАКТЫ\n" + "\n".join(f"  {item}" for item in analysis.facts), "#dce7df")
            for title, rows in (("РАСЧЁТЫ", analysis.calculations), ("ГИПОТЕЗЫ", analysis.hypotheses), ("СЛЕДУЮЩИЕ ШАГИ", analysis.next_actions), ("НЕИЗВЕСТНО", analysis.unknowns)):
                if rows:
                    self._say(f"{title}\n" + "\n".join(f"  {item}" for item in rows), "#aab5a8")
            self._say(f"РЕКОМЕНДАЦИЯ\n  {analysis.recommendation}", "#aab5a8")
        for limitation in run.limitations:
            self._say(f"ОГРАНИЧЕНИЕ · {limitation}", "#aab5a8")

    def _finish_run(self) -> None:
        self._busy = False
        self.query_one("#command-input", Input).disabled = False
        self.query_one("#command-input", Input).focus()
        self.query_one("#hint", Static).update("/help  /profile  /model  /research  /monitor")

    def action_clear_transcript(self) -> None:
        self._transcript.clear()
        self.query_one("#transcript", RichLog).clear()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="marketforge", description="MarketForge terminal workspace")
    parser.add_argument("--source", choices=("live", "simulated"), default="live")
    parser.add_argument("--db", type=Path, default=None, help="optional database path; source switching is disabled when set")
    args = parser.parse_args(argv)
    activate_user_settings()
    os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
    if args.db is not None:
        args.db.parent.mkdir(parents=True, exist_ok=True)
    MarketForgeApp(source=args.source, db_path=args.db).run(inline=True, inline_no_clear=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
