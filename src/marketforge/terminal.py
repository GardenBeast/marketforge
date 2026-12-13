"""Ordinary scrolling terminal interface for MarketForge.

Unlike the legacy Textual shell, this module never owns the terminal viewport,
clears the screen, or switches to an alternate screen. It only writes lines to
stdout and reads commands from stdin.
"""

from __future__ import annotations

import argparse
import getpass
import os
import shutil
import shlex
import sys
import textwrap
from pathlib import Path
from typing import Callable, TextIO

from prompt_toolkit import PromptSession
from prompt_toolkit.formatted_text import HTML
from prompt_toolkit.history import InMemoryHistory
from prompt_toolkit.styles import Style as PromptStyle
from rich.box import ROUNDED
from rich.console import Console
from rich.rule import Rule
from rich.table import Table
from rich.text import Text

from marketforge import model_cli
from marketforge.agent import AgentOrchestrator, AgentSettings
from marketforge.agent.providers import PROVIDERS, check_connection, connect, find_key, split_model
from marketforge.agent_cli import connector_factory
from marketforge.domain import BusinessProfile, MarketForgeError
from marketforge.domain.agent_models import AgentRun, AgentStep
from marketforge.language import say
from marketforge.scheduler.job import default_question
from marketforge.storage import Repository
from marketforge.tui_config import SecretStoreUnavailable, database_path, load_model_setting, save_user_settings


SecretReader = Callable[[str], str]
OrchestratorFactory = Callable[[str, Path, Callable[[AgentStep], None]], AgentOrchestrator]


class TerminalWorkspace:
    """Small command loop that behaves like a normal terminal program."""

    def __init__(
        self,
        *,
        source: str = "live",
        db_path: Path | None = None,
        stdin: TextIO | None = None,
        stdout: TextIO | None = None,
        secret_reader: SecretReader | None = None,
        orchestrator_factory: OrchestratorFactory | None = None,
    ) -> None:
        if source not in {"live", "simulated"}:
            raise ValueError("source must be 'live' or 'simulated'")
        self.source = source
        self._custom_db = db_path
        self.db_path = db_path or database_path(source)
        self.stdin = stdin or sys.stdin
        self.stdout = stdout or sys.stdout
        self.secret_reader = secret_reader or getpass.getpass
        self._orchestrator_factory = orchestrator_factory
        self._busy = False
        self._should_exit = False
        self.width = shutil.get_terminal_size((80, 24)).columns
        self.console = Console(file=self.stdout, force_terminal=None, color_system="auto", width=self.width)
        self.prompt_session: PromptSession[str] | None = None
        self._profile = None
        self._model: str | None = None
        self._prepare_prompt_session()

    def _prepare_prompt_session(self) -> None:
        if self.stdin is not sys.stdin or self.stdout is not sys.stdout:
            return
        self.prompt_session = PromptSession(
            history=InMemoryHistory(),
            style=PromptStyle.from_dict({"prompt": "bold #dce7df", "bottom-toolbar": "#8e988d bg:#0b100f"}),
            bottom_toolbar=self._toolbar,
            enable_history_search=False,
            multiline=False,
            reserve_space_for_menu=2,
        )

    def _toolbar(self):
        return HTML("<bottom-toolbar> /help  /profile  /model  /research  /monitor     <b>%s</b></bottom-toolbar>" % self.source)

    def write(self, message: str = "", *, style: str | None = None) -> None:
        renderable = Text(message, style=style or "", no_wrap=False, overflow="fold")
        self.console.print(renderable)

    def rule(self, title: str = "") -> None:
        self.console.print(Rule(title, style="#45534b", characters="─"))

    def panel(self, title: str, body: list[str]) -> None:
        table = Table(title=title, title_style="bold #dce7df", box=ROUNDED, border_style="#45534b", show_header=False, padding=(0, 1), expand=False)
        table.add_column("field", style="#8e988d", no_wrap=True)
        table.add_column("value", style="#dce7df", overflow="fold")
        for line in body:
            label, separator, value = line.partition(" · ")
            table.add_row(label, value if separator else "")
        self.console.print(table)

    def _render_status_text(self, title: str, body: list[str]) -> str:
        lines = [title]
        label_width = max((len(line.split(" · ", 1)[0]) for line in body), default=0)
        for line in body:
            label, separator, value = line.partition(" · ")
            lines.append(f"  {label:<{label_width}}  {value}" if separator else f"  {line}")
        return "\n".join(lines)

    def render_startup(self) -> None:
        self.write("M       M", style="#aab5a8")
        self.write("M M   M M", style="#aab5a8")
        self.write("M  M M  M", style="#aab5a8")
        self.write("M   M   M", style="#aab5a8")
        self.write("M       M   MARKETFORGE", style="#dce7df")
        self.rule()
        profile = self._get_profile()
        model = self._active_model()
        self._profile = profile
        self._model = model
        model_row = say("Model", "Модель") + " · " + (model or say("not chosen  (/model)", "не выбрана  (/model)"))
        if profile is None:
            status = [say("Business · not set up  (/profile)", "Бизнес · не настроен  (/profile)"), say("Mode", "Режим") + f" · {self.source}", model_row]
        else:
            status = [
                say("Business", "Бизнес") + f" · {profile.name}",
                say("Product", "Товар") + f" · {profile.product}",
                say("Niche", "Ниша") + f" · {profile.niche}",
                say("Region", "Регион") + f" · {profile.region}",
                *([say("Unit cost", "Себестоимость") + f" · {profile.unit_cost:g}"] if profile.unit_cost is not None else []),
                *([say("Price", "Цена") + f" · {profile.current_price:g}"] if profile.current_price is not None else []),
                *([say("Goals", "Цели") + f" · {', '.join(profile.goals)}"] if profile.goals else []),
                model_row,
                say("Source", "Источник") + f" · {self.source}",
            ]
        self.panel(say("MarketForge · project status", "MarketForge · статус проекта"), status)
        self.rule(say("COMMANDS", "КОМАНДЫ"))
        self.write("/help  /profile  /model  /research  /monitor", style="#aab5a8")
        self.write()

    def run(self) -> int:
        self.render_startup()
        if self.stdin is sys.stdin and self.stdout is sys.stdout and sys.stdin.isatty() and sys.stdout.isatty():
            while not self._should_exit and self.prompt_session is not None:
                try:
                    text = self.prompt_session.prompt(HTML("<prompt>❯ </prompt>"))
                except (EOFError, KeyboardInterrupt):
                    break
                if text.strip():
                    self.handle(text.strip())
            return 0
        while not self._should_exit:
            self.stdout.write("❯ ")
            self.stdout.flush()
            line = self.stdin.readline()
            if line == "":
                break
            text = line.strip()
            if text:
                self.write(text)  # piped input is not echoed by a terminal
                self.handle(text)
        return 0

    def _section(self, title: str, text: str) -> None:
        """A titled answer. The command itself is already on the screen: the user has just typed it."""
        self.write()
        self.write(title, style="#dce7df")
        for line in text.splitlines():
            self.write(textwrap.fill(line, width=max(40, self.width - 4), subsequent_indent="  ") if line else "", style="#aab5a8")
        self.write()

    def handle(self, text: str) -> None:
        """Run one command. Ctrl+C stops the command, not the program."""
        try:
            self._dispatch(text)
        except (KeyboardInterrupt, EOFError):
            self.write()
            self.write(say("Stopped. Data saved before this moment is kept.", "Остановлено. Всё, что успело сохраниться, на месте."))
        except (MarketForgeError, SecretStoreUnavailable) as exc:
            self.write(str(exc))

    def _dispatch(self, text: str) -> None:
        if text.strip().lower() in {"/quit", "/exit"}:
            self._should_exit = True
            return
        if not text.startswith("/"):
            self._handle_plain_text(text)
            return
        try:
            parts = shlex.split(text)
        except ValueError as exc:
            self._section(say("Input error", "Ошибка ввода"), str(exc))
            return
        command, args = parts[0].lower(), parts[1:]
        if command == "/clear":
            self.write(say("The terminal history is kept; the app does not clear the screen.", "История терминала сохранена; приложение не очищает экран."))
            return
        if command == "/help":
            self._show_help(args)
            return
        handlers = {
            "/profile": self._profile_command,
            "/key": self._key_command,
            "/model": self._model_command,
            "/base-url": self._base_url_command,
            "/source": self._source_command,
            "/research": lambda values: self._start_agent("research", " ".join(values) or say("Find direct competitors worth watching", "Найди прямых конкурентов, за которыми стоит следить")),
            "/monitor": lambda values: self._start_agent("monitor", " ".join(values) or default_question()),
            "/watchlist": self._show_watchlist,
            "/confirm": self._confirm,
            "/reject": self._reject,
            "/runs": self._show_runs,
        }
        if command in handlers:
            handlers[command](args)
        else:
            self.write(say("Unknown command. Type /help.", "Неизвестная команда. Введи /help."))

    def _show_help(self, _args: list[str]) -> None:
        self._section(say("COMMANDS", "КОМАНДЫ"), say(
            "Business profile · /profile\nModel · /model <provider:model>, all providers: /model\nKey · /key\nYour own server · /base-url <url>, back to the usual one: /base-url off\n"
            "Source · /source live|simulated\nFind competitors · /research [goal]\nWhat changed · /monitor [question]\nList and journal · /watchlist, /runs\n"
            "Confirm or reject · /confirm <id>, /reject <id>\nStop a run · Ctrl+C\nExit · /quit",
            "Профиль бизнеса · /profile\nМодель · /model <провайдер:модель>, все провайдеры: /model\nКлюч · /key\nСвой сервер · /base-url <url>, вернуть обычный: /base-url off\n"
            "Источник · /source live|simulated\nПоиск · /research [цель]\nМониторинг · /monitor [вопрос]\nСписок и журнал · /watchlist, /runs\n"
            "Подтвердить или отклонить · /confirm <id>, /reject <id>\nОстановить запуск · Ctrl+C\nВыход · /quit",
        ))

    def _ask(self, prompt: str, default: str = "") -> str:
        suffix = f" [{default}]" if default else ""
        self.stdout.write(f"{prompt}{suffix}: ")
        self.stdout.flush()
        value = self.stdin.readline()
        if value == "":
            return default
        return value.strip() or default

    def _profile_command(self, _args: list[str]) -> None:
        current = self._get_profile()
        name = self._ask(say("Business name", "Название бизнеса"), current.name if current else "")
        product = self._ask(say("Product", "Товар или продукт"), current.product if current else "")
        niche = self._ask(say("Niche / category", "Ниша / категория"), current.niche if current else "")
        region = self._ask(say("Region", "Регион"), current.region if current else say("Russia", "Россия"))
        try:
            unit_cost = self._number_prompt(say("Unit cost", "Себестоимость единицы"), current.unit_cost if current else None)
            current_price = self._number_prompt(say("Current price", "Текущая цена"), current.current_price if current else None)
            goals = self._ask(say("Goals, separated by commas", "Цели через запятую"), ", ".join(current.goals) if current else "")
            profile = BusinessProfile(
                name=name,
                product=product,
                niche=niche,
                region=region,
                unit_cost=unit_cost,
                current_price=current_price,
                goals=[item.strip() for item in goals.split(",") if item.strip()],
            )
        except (ValueError, TypeError) as exc:
            self.write(say(f"The profile was not saved · {exc}. Run /profile and try again.", f"Профиль не сохранён · {exc}. Запусти /profile и повтори ввод."))
            return
        try:
            repo = Repository(self.db_path)
            try:
                repo.save_business_profile(profile)
            finally:
                repo.close()
        except (MarketForgeError, OSError, ValueError) as exc:
            self.write(say(f"The profile was not saved: {exc}", f"Профиль не сохранён: {exc}"))
            return
        self.write(say("Profile saved", "Профиль сохранён") + f" · {profile.name} · {profile.product} · {profile.region}")

    def _number_prompt(self, prompt: str, current: float | None) -> float | None:
        value = self._ask(prompt, "" if current is None else f"{current:g}")
        if not value:
            return None
        return float(value)

    def _key_command(self, _args: list[str]) -> None:
        model = self._active_model()
        key = self.secret_reader(say("API key (input is hidden): ", "API-ключ (ввод скрыт): ")).strip()
        if not key:
            self.write(say("The key was not changed.", "Ключ не изменён."))
            return
        if model is None:
            save_user_settings(api_key=key)
        else:
            model_cli.switch(model, os.getenv("MARKETFORGE_BASE_URL"), typed_key=key)
        self.write(say("The key is saved in the system credential storage; it is never shown.", "Ключ сохранён в системном хранилище; значение не выводится."))
        if model is None:
            self.write(say("Now choose a model · /model <provider:model>", "Теперь выбери модель · /model <провайдер:модель>"))
        else:
            self._report_connection()

    def _model_command(self, args: list[str]) -> None:
        if args and args[0] == "list" and len(args) > 1:
            self._show_models(args[1])
            return
        if not args or args[0] == "list":
            self._section(say("MODEL", "МОДЕЛЬ") + f" · {self._active_model() or say('not chosen', 'не выбрана')}", "\n".join(model_cli.provider_lines()))
            self.write(say("Choose · /model google:<model>     Names · /model list google", "Выбрать · /model google:<модель>     Названия · /model list google"))
            return
        # An address belongs to one server, so it is not carried over to the next model by itself.
        model_cli.switch(args[0], args[1] if len(args) > 1 else None)
        self.write(say("Model chosen", "Модель выбрана") + f" · {self._active_model()}")
        self._report_connection()

    def _show_models(self, provider_id: str) -> None:
        if provider_id not in PROVIDERS:
            self.write(say("Providers: ", "Провайдеры: ") + ", ".join(PROVIDERS))
            return
        result = model_cli.available_models(PROVIDERS[provider_id], check_connection)
        shown = result.models[:model_cli.SHOWN_MODELS]
        self._section(result.message, "\n".join(f"{provider_id}:{name}" for name in shown))
        if len(result.models) > len(shown):
            self.write(say(f"… and {len(result.models) - len(shown)} more", f"… и ещё {len(result.models) - len(shown)}"))

    def _report_connection(self) -> None:
        """Say at once whether the choice works, instead of after the first long run."""
        settings = AgentSettings.from_env()
        provider, _ = split_model(settings.model, settings.base_url)
        if provider.needs_key and not find_key(provider, settings.api_key)[0]:
            self.write(say("There is no key yet · type /key", "Ключ не настроен · введи /key") + (f" · {provider.key_page}" if provider.key_page else ""))
            return
        self.write(check_connection(connect(settings.model, settings.base_url, settings.api_key)).message)

    def _base_url_command(self, args: list[str]) -> None:
        model = self._active_model()
        if not args:
            self.write(say("Format · /base-url https://provider.example/v1 or /base-url off", "Формат · /base-url https://provider.example/v1 или /base-url off"))
            return
        if model is None:
            self.write(say("Choose a model together with the address · /model custom:<model> <url>", "Выбери модель вместе с адресом · /model custom:<модель> <url>"))
            return
        address = None if args[0].lower() == "off" else args[0]
        model_cli.switch(model, address)
        self.write(say("The address is removed", "Адрес убран") if address is None else say("Address saved", "Адрес сохранён") + f" · {address}")
        self._report_connection()

    def _source_command(self, args: list[str]) -> None:
        if len(args) != 1 or args[0] not in {"live", "simulated"}:
            self.write(say("Format", "Формат") + " · /source live|simulated")
            return
        if args[0] == self.source:
            self.write(say("This source is already chosen", "Источник уже выбран") + f" · {self.source}")
            return
        if self._custom_db is not None:
            self.write(say("With your own --db the source cannot be switched.", "Для отдельной --db переключение источника отключено."))
            return
        self.source = args[0]
        self.db_path = database_path(self.source)
        self.write(say("Source chosen", "Источник выбран") + f" · {self.source}")

    def _handle_plain_text(self, text: str) -> None:
        if self._get_profile() is None:
            self.write(say("Fill in the profile first · /profile", "Сначала заполни профиль · /profile"))
            return
        has_watchlist = bool(self._orchestrator().toolbox().get_watchlist().items)
        self._start_agent("monitor" if has_watchlist else "research", text)

    def _start_agent(self, kind: str, prompt: str) -> None:
        if self._busy:
            self.write(say("The agent is already working.", "Агент уже выполняет запрос."))
            return
        self._busy = True
        self._section(say("Looking for competitors", "Ищу конкурентов") if kind == "research" else say("Checking what changed", "Проверяю, что изменилось"), say("Every step appears below. Ctrl+C stops the run.", "Каждый шаг появится ниже. Ctrl+C останавливает запуск."))
        try:
            orchestrator = self._orchestrator()
            run = orchestrator.research(prompt) if kind == "research" else orchestrator.monitor(prompt)
            self._render_run(run, orchestrator)
        except (MarketForgeError, ValueError) as exc:
            self.write(say("The run failed", "Ошибка запуска") + f" · {exc}")
        except Exception as exc:
            self.write(say(f"The run crashed ({type(exc).__name__}) · check the provider and the source", f"Сбой запуска ({type(exc).__name__}) · проверь провайдера и источник"))
        finally:
            self._busy = False

    def _show_watchlist(self, _args: list[str]) -> None:
        items = self._orchestrator().toolbox().get_watchlist().items
        if not items:
            self.write(say("The list is empty · run /research, then /confirm <id>", "Список пуст · запусти /research и подтверди /confirm <id>"))
            return
        self.write(say("Confirmed competitors", "Подтверждённые конкуренты"))
        for item in items:
            self.write(f"  {item.entity_id} · {item.name} · {item.url}")

    def _confirm(self, args: list[str]) -> None:
        if len(args) != 1:
            self.write(say("Format", "Формат") + " · /confirm <proposal-id>")
            return
        items = self._orchestrator().confirm(args[0]).items
        self.write(say("You confirmed the watchlist", "Watchlist подтверждён тобой"))
        for item in items:
            self.write(f"  {item.name} · {item.url}")

    def _reject(self, args: list[str]) -> None:
        if len(args) != 1:
            self.write(say("Format", "Формат") + " · /reject <proposal-id>")
            return
        self._orchestrator().reject(args[0])
        self.write(say("The proposal is rejected · the watchlist did not change", "Предложение отклонено · список конкурентов не изменён"))

    def _show_runs(self, _args: list[str]) -> None:
        runs = self._orchestrator().state.list_runs(10)
        if not runs:
            self.write(say("No runs yet.", "Запусков пока нет."))
            return
        self.write(say("Latest runs", "Последние запуски"))
        for run in runs:
            self.write(f"  {run.started_at:%Y-%m-%d %H:%M} · {run.kind}/{run.trigger} · {run.status} · {run.provider or say('no model', 'без модели')}")

    def _render_run(self, run: AgentRun, orchestrator: AgentOrchestrator) -> None:
        lines = [
            say("Status", "Статус") + f" · {run.status}", say("Model", "Модель") + f" · {run.provider or say('the LLM was not called', 'LLM не вызывался')}",
            say("LLM requests", "Запросы LLM") + f" · {run.llm_requests}", say("Tool calls", "Вызовы tools") + f" · {run.tool_calls}", say("Source", "Источник") + f" · {self.source}",
        ]
        if run.error:
            lines.append(say("Error", "Ошибка") + f" · {run.error}")
        if run.summary:
            lines.append(say("Summary", "Итог") + f" · {run.summary}")
        self.panel(say("RUN RESULT", "РЕЗУЛЬТАТ ЗАПУСКА"), lines)
        if run.proposal_id:
            proposal = orchestrator.state.get_proposal(run.proposal_id)
            candidates = {item.candidate_id: item for item in orchestrator.toolbox().list_candidates().candidates}
            rows = [f"{candidate_id} · {candidates[candidate_id].title}" for candidate_id in proposal.candidate_ids if candidate_id in candidates]
            self.write(self._render_status_text(say("PROPOSAL", "ПРЕДЛОЖЕНИЕ") + f" {run.proposal_id}", rows or [say("Candidates · none", "Кандидаты · нет")]), style="#dce7df")
            self.write(say("Check the list and confirm it yourself", "Проверь список и подтверди вручную") + f": /confirm {run.proposal_id}", style="#aab5a8")
        if run.analysis_id:
            analysis = orchestrator.toolbox().get_analysis(run.analysis_id)
            self.write(say("FACTS", "ФАКТЫ"), style="#dce7df")
            for item in analysis.facts:
                self.write(f"  • {item}", style="#aab5a8")
            for title, rows in ((say("CALCULATIONS", "РАСЧЁТЫ"), analysis.calculations), (say("HYPOTHESES", "ГИПОТЕЗЫ"), analysis.hypotheses), (say("NEXT STEPS", "СЛЕДУЮЩИЕ ШАГИ"), analysis.next_actions), (say("UNKNOWN", "НЕИЗВЕСТНО"), analysis.unknowns)):
                if rows:
                    self.write(title, style="#dce7df")
                    for item in rows:
                        self.write(f"  • {item}", style="#aab5a8")
            self.write(say("RECOMMENDATION", "РЕКОМЕНДАЦИЯ"), style="#dce7df")
            self.write(f"  {analysis.recommendation}", style="#aab5a8")
        for limitation in run.limitations:
            self.write(say("LIMITATION", "ОГРАНИЧЕНИЕ") + f" · {limitation}", style="#8e988d")

    def _active_model(self) -> str | None:
        return AgentSettings.from_env().model or load_model_setting()

    def _get_profile(self) -> BusinessProfile | None:
        repo = Repository(self.db_path)
        try:
            return repo.get_business_profile()
        finally:
            repo.close()

    def _orchestrator(self) -> AgentOrchestrator:
        if self._orchestrator_factory:
            return self._orchestrator_factory(self.source, self.db_path, self._on_step)
        return AgentOrchestrator(self.db_path, connector_factory(self.source), AgentSettings.from_env(), on_step=self._on_step)

    def _on_step(self, step: AgentStep) -> None:
        self.write(f"  {'✓' if step.ok else '×'} {step.tool} · {step.result_summary}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="marketforge", description="MarketForge terminal workspace")
    parser.add_argument("--source", choices=("live", "simulated"), default="live")
    parser.add_argument("--db", type=Path, default=None, help="optional database path; source switching is disabled when set")
    args = parser.parse_args(argv)
    model_cli.use_saved_settings()
    os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
    if args.db is not None:
        args.db.parent.mkdir(parents=True, exist_ok=True)
    return TerminalWorkspace(source=args.source, db_path=args.db).run()


if __name__ == "__main__":
    raise SystemExit(main())
