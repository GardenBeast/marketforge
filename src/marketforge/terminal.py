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

from marketforge.agent import AgentOrchestrator, AgentSettings
from marketforge.agent_cli import connector_factory
from marketforge.domain import BusinessProfile, MarketForgeError
from marketforge.domain.agent_models import AgentRun, AgentStep
from marketforge.storage import Repository
from marketforge.tui_config import (
    SecretStoreUnavailable,
    activate_user_settings,
    config_path,
    database_path,
    load_model_setting,
    load_user_settings,
    save_user_settings,
)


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
        table.add_column("Поле", style="#8e988d", no_wrap=True)
        table.add_column("Значение", style="#dce7df", overflow="fold")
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
        status = [f"Режим · {self.source}", f"Модель · {model or 'не выбрана  (/model)'}"]
        if profile is None:
            status.insert(0, "Бизнес · не настроен  (/profile)")
        else:
            status = [
                f"Бизнес · {profile.name}",
                f"Товар · {profile.product}",
                f"Ниша · {profile.niche}",
                f"Регион · {profile.region}",
                *([f"Себестоимость · {profile.unit_cost:g}"] if profile.unit_cost is not None else []),
                *([f"Цена · {profile.current_price:g}"] if profile.current_price is not None else []),
                *([f"Цели · {', '.join(profile.goals)}"] if profile.goals else []),
                f"Модель · {model or 'не выбрана  (/model)'}",
                f"Источник · {self.source}",
            ]
        self.panel("MarketForge · статус проекта", status)
        self.rule("КОМАНДЫ")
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
                self.handle(text)
        return 0

    def _emit_command(self, command: str, text: str) -> None:
        """Print command and response using consistent readable grouping."""
        self.write()
        self.write(f"❯ {command}", style="#dce7df")
        self.rule("·")
        for line in text.splitlines():
            self.write(textwrap.fill(line, width=max(40, self.width - 4), subsequent_indent="  ") if line else "", style="#aab5a8")
        self.rule("·")
        self.write()

    def handle(self, text: str) -> None:
        if text.strip().lower() in {"/quit", "/exit"}:
            self._should_exit = True
            return
        if not text.startswith("/"):
            self._handle_plain_text(text)
            return
        try:
            parts = shlex.split(text)
        except ValueError as exc:
            self._emit_command("ошибка ввода", str(exc))
            return
        command, args = parts[0].lower(), parts[1:]
        if command == "/clear":
            self._emit_command(command, "История терминала сохранена; приложение не очищает экран.")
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
            "/research": lambda values: self._start_agent("research", " ".join(values) or "Найди прямых конкурентов, за которыми стоит следить", text),
            "/monitor": lambda values: self._start_agent("monitor", " ".join(values) or "Что изменилось у конкурентов и как это влияет на мой бизнес?", text),
            "/watchlist": self._show_watchlist,
            "/confirm": self._confirm,
            "/reject": self._reject,
            "/runs": self._show_runs,
        }
        if command in handlers:
            self._emit_command(text, "")
            handlers[command](args)
        else:
            self._emit_command(command, "Неизвестная команда. Введи /help.")

    def _show_help(self, _args: list[str]) -> None:
        self._emit_command("КОМАНДЫ", "Профиль бизнеса · /profile\nМодель · /model <provider:model>\nКлюч · /key\nEndpoint · /base-url <url>\nИсточник · /source live|simulated\nПоиск · /research [цель]\nМониторинг · /monitor [вопрос]\nСписок и журнал · /watchlist, /runs\nПодтвердить или отклонить · /confirm <id>, /reject <id>\nВыход · /quit")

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
        name = self._ask("Название бизнеса", current.name if current else "")
        product = self._ask("Товар или продукт", current.product if current else "")
        niche = self._ask("Ниша / категория", current.niche if current else "")
        region = self._ask("Регион", current.region if current else "Россия")
        try:
            unit_cost = self._number_prompt("Себестоимость единицы", current.unit_cost if current else None)
            current_price = self._number_prompt("Текущая цена", current.current_price if current else None)
            goals = self._ask("Цели через запятую", ", ".join(current.goals) if current else "")
            profile = BusinessProfile(
                name=name,
                product=product,
                niche=niche,
                region=region or "Россия",
                unit_cost=unit_cost,
                current_price=current_price,
                goals=[item.strip() for item in goals.split(",") if item.strip()],
            )
        except (ValueError, TypeError) as exc:
            self.write(f"Профиль не сохранён · {exc}. Запусти /profile и повтори ввод.")
            return
        try:
            repo = Repository(self.db_path)
            try:
                repo.save_business_profile(profile)
            finally:
                repo.close()
        except (MarketForgeError, OSError, ValueError) as exc:
            self.write(f"Профиль не сохранён: {exc}")
            return
        self.write(f"Профиль сохранён · {profile.name} · {profile.product} · {profile.region}")

    def _number_prompt(self, prompt: str, current: float | None) -> float | None:
        value = self._ask(prompt, "" if current is None else f"{current:g}")
        if not value:
            return None
        return float(value)

    def _key_command(self, _args: list[str]) -> None:
        try:
            key = self.secret_reader("API-ключ (ввод скрыт): ")
            if not key:
                self.write("Ключ не изменён.")
                return
            save_user_settings(api_key=key)
        except SecretStoreUnavailable as exc:
            self.write(str(exc))
            return
        os.environ["MARKETFORGE_API_KEY"] = key
        self.write("Ключ сохранён в системном хранилище; значение не выводится.")

    def _model_command(self, args: list[str]) -> None:
        if not args or args[0] == "list":
            self.write(f"Модель · {self._active_model() or 'не выбрана'}")
            self.write("Пример · /model ollama:qwen3:8b")
            return
        model = args[0]
        provider, separator, model_name = model.partition(":")
        if not separator or not model_name.strip() or provider not in {"ollama", "openai", "anthropic", "google"}:
            self.write("Формат · /model <ollama|openai|anthropic|google>:<название>")
            return
        save_user_settings(model=model)
        os.environ["MARKETFORGE_MODEL"] = model
        self.write(f"Модель выбрана · {model}")
        if provider != "ollama":
            try:
                has_key = bool(os.getenv("MARKETFORGE_API_KEY") or load_user_settings().get("api_key"))
            except SecretStoreUnavailable:
                self.write("Не удалось проверить системное хранилище ключей.")
                return
            if not has_key:
                self.write("Ключ не настроен · введи /key")

    def _base_url_command(self, args: list[str]) -> None:
        if not args:
            self.write("Формат · /base-url https://provider.example/v1")
            return
        save_user_settings(base_url=args[0])
        os.environ["MARKETFORGE_BASE_URL"] = args[0]
        self.write(f"Endpoint сохранён · {args[0]}")

    def _source_command(self, args: list[str]) -> None:
        if len(args) != 1 or args[0] not in {"live", "simulated"}:
            self.write("Формат · /source live|simulated")
            return
        if args[0] == self.source:
            self.write(f"Источник уже выбран · {self.source}")
            return
        if self._custom_db is not None:
            self.write("Для отдельной --db переключение источника отключено.")
            return
        self.source = args[0]
        self.db_path = database_path(self.source)
        self.write(f"Источник выбран · {self.source}")

    def _handle_plain_text(self, text: str) -> None:
        if self._get_profile() is None:
            self.write("Сначала заполни профиль · /profile")
            return
        try:
            has_watchlist = bool(self._orchestrator().toolbox().get_watchlist().items)
        except MarketForgeError as exc:
            self.write(str(exc))
            return
        self._start_agent("monitor" if has_watchlist else "research", text)

    def _start_agent(self, kind: str, prompt: str, command_text: str | None = None) -> None:
        if self._busy:
            self._emit_command("agent", "Агент уже выполняет запрос.")
            return
        self._busy = True
        self._emit_command(command_text or kind, "Выполняется …")
        try:
            orchestrator = self._orchestrator()
            run = orchestrator.research(prompt) if kind == "research" else orchestrator.monitor(prompt)
            self._render_run(run, orchestrator)
        except (MarketForgeError, ValueError) as exc:
            self.write(f"Ошибка запуска · {exc}")
        except Exception as exc:
            self.write(f"Сбой запуска ({type(exc).__name__}) · проверь провайдера и источник")
        finally:
            self._busy = False

    def _show_watchlist(self, _args: list[str]) -> None:
        try:
            items = self._orchestrator().toolbox().get_watchlist().items
        except MarketForgeError as exc:
            self.write(str(exc))
            return
        if not items:
            self.write("Список пуст · запусти /research и подтверди /confirm <id>")
            return
        self.write("Подтверждённые конкуренты")
        for item in items:
            self.write(f"  {item.entity_id} · {item.name} · {item.url}")

    def _confirm(self, args: list[str]) -> None:
        if len(args) != 1:
            self.write("Формат · /confirm <proposal-id>")
            return
        try:
            items = self._orchestrator().confirm(args[0]).items
        except MarketForgeError as exc:
            self.write(str(exc))
            return
        self.write("Watchlist подтверждён тобой")
        for item in items:
            self.write(f"  {item.name} · {item.url}")

    def _reject(self, args: list[str]) -> None:
        if len(args) != 1:
            self.write("Формат · /reject <proposal-id>")
            return
        try:
            self._orchestrator().reject(args[0])
        except MarketForgeError as exc:
            self.write(str(exc))
            return
        self.write("Предложение отклонено · список конкурентов не изменён")

    def _show_runs(self, _args: list[str]) -> None:
        runs = self._orchestrator().state.list_runs(10)
        if not runs:
            self.write("Запусков пока нет.")
            return
        self.write("Последние запуски")
        for run in runs:
            self.write(f"  {run.started_at:%Y-%m-%d %H:%M} · {run.kind}/{run.trigger} · {run.status} · {run.provider or 'без модели'}")

    def _render_run(self, run: AgentRun, orchestrator: AgentOrchestrator) -> None:
        lines = [f"Статус · {run.status}", f"Модель · {run.provider or 'LLM не вызывался'}", f"Запросы LLM · {run.llm_requests}", f"Вызовы tools · {run.tool_calls}", f"Источник · {self.source}"]
        if run.error:
            lines.append(f"Ошибка · {run.error}")
        if run.summary:
            lines.append(f"Итог · {run.summary}")
        self.panel("РЕЗУЛЬТАТ ЗАПУСКА", lines)
        if run.proposal_id:
            proposal = orchestrator.state.get_proposal(run.proposal_id)
            candidates = {item.candidate_id: item for item in orchestrator.toolbox().list_candidates().candidates}
            rows = [f"{candidate_id} · {candidates[candidate_id].title}" for candidate_id in proposal.candidate_ids if candidate_id in candidates]
            self.write(self._render_status_text(f"ПРЕДЛОЖЕНИЕ {run.proposal_id}", rows or ["Кандидаты · нет"]), style="#dce7df")
            self.write(f"Проверь список и подтверди вручную: /confirm {run.proposal_id}", style="#aab5a8")
        if run.analysis_id:
            analysis = orchestrator.toolbox().get_analysis(run.analysis_id)
            self.write("ФАКТЫ", style="#dce7df")
            for item in analysis.facts:
                self.write(f"  • {item}", style="#aab5a8")
            for title, rows in (("РАСЧЁТЫ", analysis.calculations), ("ГИПОТЕЗЫ", analysis.hypotheses), ("СЛЕДУЮЩИЕ ШАГИ", analysis.next_actions), ("НЕИЗВЕСТНО", analysis.unknowns)):
                if rows:
                    self.write(title, style="#dce7df")
                    for item in rows:
                        self.write(f"  • {item}", style="#aab5a8")
            self.write("РЕКОМЕНДАЦИЯ", style="#dce7df")
            self.write(f"  {analysis.recommendation}", style="#aab5a8")
        for limitation in run.limitations:
            self.write(f"ОГРАНИЧЕНИЕ · {limitation}", style="#8e988d")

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
    activate_user_settings()
    os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
    if args.db is not None:
        args.db.parent.mkdir(parents=True, exist_ok=True)
    return TerminalWorkspace(source=args.source, db_path=args.db).run()


if __name__ == "__main__":
    raise SystemExit(main())
