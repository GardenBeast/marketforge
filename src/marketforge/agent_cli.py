"""Command line for the MarketForge agent: research, human confirmation, monitoring, schedule, MCP."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from marketforge import model_cli
from marketforge.agent import AgentOrchestrator, AgentSettings
from marketforge.domain import BusinessProfile, MarketForgeError
from marketforge.domain.agent_models import AgentRun, AgentStep
from marketforge.language import say
from marketforge.storage import Repository
from marketforge.tui_config import SecretStoreUnavailable


def exit_code(run: AgentRun) -> int:
    """A stored snapshot without an error is a success: the first run only creates the baseline."""
    stored = run.snapshot_id is not None and run.error is None
    return 0 if run.status in {"completed", "needs_confirmation"} or stored else 1


def connector_factory(source: str):
    if source == "simulated":
        from marketforge.sources.simulated import SimulatedMarketConnector

        return lambda repo: SimulatedMarketConnector(day=sum(item.data_mode == "synthetic" for item in repo.list_snapshots()))
    from marketforge.sources import PublicSearchConnector

    return lambda repo: PublicSearchConnector()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="marketforge-agent", description=say("MarketForge: an agent that researches a market", "MarketForge: агент-исследователь рынка"))
    parser.add_argument("--db", default=None, help=say("database; by default data/marketforge.sqlite, for simulated data/marketforge-simulated.sqlite", "база; по умолчанию data/marketforge.sqlite, для simulated data/marketforge-simulated.sqlite"))
    parser.add_argument("--source", choices=("live", "simulated"), default="live", help=say("simulated is a fictional market without the internet", "simulated — вымышленный рынок без интернета"))
    parser.add_argument("--env-file", default=None, help=say("file with MARKETFORGE_* and the provider key (do not commit it)", "файл с MARKETFORGE_* и ключом провайдера (не коммитить)"))
    commands = parser.add_subparsers(dest="command", required=True)

    profile = commands.add_parser("profile", help=say("show or set the business profile", "показать или задать профиль бизнеса"))
    for name in ("name", "product", "niche", "region"):
        profile.add_argument(f"--{name}")
    profile.add_argument("--unit-cost", type=float)
    profile.add_argument("--current-price", type=float)
    profile.add_argument("--goal", action="append", help=say("can be given several times", "можно указать несколько раз"))
    profile.add_argument("--channel", action="append")

    research = commands.add_parser("research", help=say("the agent looks for competitors and proposes a watchlist", "агент ищет конкурентов и предлагает watchlist"))
    research.add_argument("goal", nargs="?", default=say("Find direct competitors worth watching", "Найди прямых конкурентов, за которыми стоит следить"))

    confirm = commands.add_parser("confirm", help=say("confirm the proposed watchlist (a human decides)", "подтвердить предложенный watchlist (решает человек)"))
    confirm.add_argument("proposal")
    confirm.add_argument("--keep", help=say("keep only these candidate ids, separated by commas", "оставить только эти candidate id, через запятую"))
    commands.add_parser("reject", help=say("reject the proposal", "отклонить предложение")).add_argument("proposal")

    monitor = commands.add_parser("monitor", help=say("take a snapshot and explain the changes", "снять срез и разобрать изменения"))
    monitor.add_argument("question", nargs="?", default=None)

    runs = commands.add_parser("runs", help=say("journal of runs", "журнал запусков"))
    runs.add_argument("run_id", nargs="?")
    commands.add_parser("notifications", help=say("notifications of scheduled runs", "уведомления плановых запусков"))

    job = commands.add_parser("job", help=say("the scheduled job", "плановая задача")).add_subparsers(dest="job_command", required=True)
    job_run = job.add_parser("run", help=say("the same code the scheduler runs", "тот же код, что запускает планировщик"))
    job_run.add_argument("--dry-run", action="store_true", help=say("check readiness without network, LLM or new snapshots", "проверить готовность без сети, LLM и записи срезов"))
    job_run.add_argument("--reports", default=None, help=say("folder for .md reports", "папка для отчётов .md"))

    schedule = commands.add_parser("schedule", help=say("schedule: Windows Task Scheduler or cron", "расписание: Windows Task Scheduler или cron"))
    schedule.add_argument("action", choices=("install", "remove"))
    schedule.add_argument("--every", type=int, default=12, help=say("hours: 1, 2, 3, 4, 6, 8, 12 or 24", "часы: 1, 2, 3, 4, 6, 8, 12 или 24"))
    schedule.add_argument("--reports", default="data/reports")
    schedule.add_argument("--apply", action="store_true", help=say("do it; without the flag the command is only shown", "выполнить; без флага команда только показывается"))

    mcp = commands.add_parser("mcp", help=say("MCP server for external agents", "MCP-сервер для внешних агентов"))
    mcp.add_argument("--http", action="store_true", help=say("HTTP instead of stdio", "HTTP вместо stdio"))
    mcp.add_argument("--host", default="127.0.0.1")
    mcp.add_argument("--port", type=int, default=None, help=say("by default the variable PORT or 8000", "по умолчанию переменная PORT или 8000"))
    mcp.add_argument("--read-only", action="store_true", help=say("read only: for a public address", "только чтение: для публичного адреса"))

    model_cli.add_parser(commands)
    commands.add_parser("seed-demo", help=say("fill an empty database with the fictional market: profile, watchlist, two snapshots", "заполнить пустую базу вымышленным рынком: профиль, watchlist, два среза"))
    return parser


def print_step(step: AgentStep) -> None:
    mark = "✓" if step.ok else "✗"
    print(f"  {mark} [{step.actor}] {step.tool}: {step.result_summary}", flush=True)
    if step.reason:
        print(f"      {say('why', 'зачем')}: {step.reason}", flush=True)


def print_run(run: AgentRun, db: Path) -> None:
    print(say("\nRun ", "\nЗапуск ") + f"{run.id}: {run.status}")
    provider = run.provider or say("the LLM was not called", "LLM не вызывалась")
    print(say(
        f"Provider: {provider}; LLM requests: {run.llm_requests}, tool calls: {run.tool_calls}, tokens: {run.total_tokens}",
        f"Провайдер: {provider}; обращений к LLM: {run.llm_requests}, вызовов инструментов: {run.tool_calls}, токенов: {run.total_tokens}",
    ))
    if run.error:
        print(say("Reason: ", "Причина: ") + run.error)
    if run.summary:
        print(run.summary)
    if run.analysis_id:
        from marketforge.scheduler.job import analysis_sections

        repo = Repository(db)
        try:
            analysis = next(item for item in repo.list_analyses(10_000) if item.id == run.analysis_id)
        finally:
            repo.close()
        for title, rows in analysis_sections(analysis):
            if rows:
                print(f"\n{title}:")
                for row in rows:
                    print(f"- {row}")
        print(say("\nRecommendation: ", "\nРекомендация: ") + analysis.recommendation)
    if run.limitations:
        print(say("\nLimitations:", "\nОграничения:"))
        for row in run.limitations:
            print(f"- {row}")
    if run.status == "needs_confirmation":
        print(say("\nTo confirm: ", "\nПодтвердить: ") + f"marketforge-agent confirm {run.proposal_id}")


def _set_profile(args: argparse.Namespace, db: Path) -> int:
    repo = Repository(db)
    try:
        old = repo.get_business_profile()
        values = {key: value for key, value in {
            "name": args.name, "product": args.product, "niche": args.niche, "region": args.region, "unit_cost": args.unit_cost,
            "current_price": args.current_price, "goals": args.goal, "channels": args.channel,
        }.items() if value is not None}
        if values:
            merged = {**(old.model_dump() if old else {}), **values}
            missing = [f"--{key}" for key in ("name", "product", "niche") if not merged.get(key)]
            if missing:
                print(say("A new profile needs: ", "Для нового профиля нужны: ") + ", ".join(missing))
                return 2
            repo.save_business_profile(BusinessProfile(**merged))
        saved = repo.get_business_profile()
        print(saved.model_dump_json(indent=2) if saved else say("There is no profile", "Профиль не задан"))
        return 0 if saved else 1
    finally:
        repo.close()


def _schedule(args: argparse.Namespace, db: Path) -> int:
    from marketforge.scheduler import system

    if args.action == "install":
        env_file = Path(args.env_file).resolve() if args.env_file else None
        command = system.install_command(hours=args.every, db=db.resolve(), source=args.source, env_file=env_file, reports=Path(args.reports).resolve())
    else:
        command = system.remove_command()
    print(say("Mechanism: ", "Механизм: ") + command.mechanism)
    print(command.shown or say("remove the line marked ", "удалить строку с меткой ") + system.CRON_MARK)
    if not args.apply:
        print(say("Nothing was changed. Add --apply to do it.", "Ничего не изменено. Добавь --apply, чтобы выполнить."))
        return 0
    system.apply(command)
    print(say("Done. A scheduled run does not happen while the computer is off or asleep.", "Готово. Если компьютер выключен или спит, запуск по расписанию не произойдёт."))
    return 0


def _dispatch(args: argparse.Namespace, db: Path) -> int:
    if args.command == "profile":
        return _set_profile(args, db)
    if args.command == "model":
        return model_cli.run(args)
    if args.command == "schedule":
        return _schedule(args, db)
    if args.command == "seed-demo":
        if args.source != "simulated":
            print(say("seed-demo works only with --source simulated: fictional data must not be mixed with live data", "seed-demo работает только с --source simulated: вымышленные данные нельзя смешивать с живыми"), file=sys.stderr)
            return 2
        from marketforge.agent.demo import seed_demo

        print(say(f"Demo data is saved in {db}", f"Демо-данные записаны в {db}") if seed_demo(db) else say(f"{db} already has data, nothing was changed", f"В {db} уже есть данные, ничего не изменено"))
        return 0
    factory = connector_factory(args.source)
    if args.command == "mcp":
        from marketforge.mcp import build_server

        server_read_only = args.read_only or os.getenv("MARKETFORGE_MCP_READONLY") == "1"
        if args.http and not server_read_only and args.host not in {"127.0.0.1", "localhost", "::1"}:
            # The server has no login, so anyone who reaches it could write to the database and start searches.
            print(say("A server that can write works only on this computer. For another address add --read-only", "Сервер с правом записи доступен только на этом компьютере. Для другого адреса добавь --read-only"), file=sys.stderr)
            return 2
        server = build_server(db, factory, read_only=server_read_only)
        if args.http:
            # Read-only tools keep no per-client state, so a restarted or sleeping host does not break clients.
            server.run(transport="streamable-http", host=args.host, port=args.port or int(os.getenv("PORT") or 8000), stateless_http=server_read_only)
        else:
            server.run()
        return 0

    if args.command in {"research", "monitor", "job"}:
        model_cli.use_saved_settings()
    orchestrator = AgentOrchestrator(db, factory, AgentSettings.from_env(), on_step=print_step)
    if args.source == "simulated":
        print(say("SIMULATED MODE: the market, companies and numbers are fictional.", "РЕЖИМ SIMULATED: рынок, компании и числа вымышлены."))
    if args.command in {"research", "monitor"}:
        from marketforge.scheduler.job import default_question

        run = orchestrator.research(args.goal) if args.command == "research" else orchestrator.monitor(args.question or default_question())
        print_run(run, db)
        return exit_code(run)
    if args.command == "confirm":
        keep = [item.strip() for item in args.keep.split(",") if item.strip()] if args.keep else None
        for item in orchestrator.confirm(args.proposal, keep=keep).items:
            print(f"- {item.name} | {item.url}")
        return 0
    if args.command == "reject":
        orchestrator.reject(args.proposal)
        return 0
    if args.command == "runs":
        if args.run_id:
            for step in orchestrator.state.list_steps(args.run_id):
                print_step(step)
            print_run(orchestrator.state.get_run(args.run_id), db)
        else:
            for run in orchestrator.state.list_runs():
                print(f"{run.started_at:%Y-%m-%d %H:%M} {run.id} {run.kind}/{run.trigger} {run.status} {run.provider or '-'} {run.error or ''}")
        return 0
    if args.command == "notifications":
        for item in orchestrator.state.list_notifications():
            print(f"{item.created_at:%Y-%m-%d %H:%M} [{item.level}] {item.text}")
        return 0

    from marketforge.scheduler import check_job, run_job

    if args.dry_run:
        check = check_job(orchestrator)
        print("\n".join(check.lines))
        print(say("Ready to run.", "Готово к запуску.") if check.ready else say("Not ready: fix the points above.", "Не готово: исправь пункты выше."))
        return 0 if check.ready else 1
    run = run_job(orchestrator, reports_dir=args.reports)
    print_run(run, db)
    return exit_code(run)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    # stdio MCP owns stdout; everything else may print Russian text, which a Windows console may reject.
    if args.command != "mcp" and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
    if args.env_file:
        if not Path(args.env_file).is_file():
            print(say("Error: there is no file ", "Ошибка: нет файла ") + args.env_file, file=sys.stderr)
            return 2
        load_dotenv(args.env_file)
    db = Path(args.db or ("data/marketforge-simulated.sqlite" if args.source == "simulated" else "data/marketforge.sqlite"))
    try:
        return _dispatch(args, db)
    except (KeyboardInterrupt, EOFError):
        print(say("\nCancelled", "\nОтменено"), file=sys.stderr)
        return 130
    except (MarketForgeError, SecretStoreUnavailable, ValueError) as exc:
        print(say("Error: ", "Ошибка: ") + str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
