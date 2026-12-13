"""Run a deterministic, explicitly synthetic MarketForge workflow demo."""

from __future__ import annotations

import argparse
from pathlib import Path

from marketforge.domain import BusinessProfile
from marketforge.sources.demo import DemoConnector
from marketforge.language import say
from marketforge.storage import Repository
from marketforge.workflows import analyze, confirm, discover, scan, set_business_profile


def demo_profile() -> BusinessProfile:
    return BusinessProfile(
        name=say("Demo brand — fictional", "Demo brand — вымышленный"),
        product=say("winter jacket for women", "женская зимняя куртка"),
        niche=say("outerwear for women", "женская верхняя одежда"),
        region=say("Russia (synthetic example)", "Россия (синтетический пример)"),
        current_price=4490,
        unit_cost=2200,
        goals=[say("Show a repeatable scenario, not real market data", "Показать воспроизводимый сценарий, не реальные рыночные данные")],
    )


def _run_scan_and_analysis(repo: Repository, connector: DemoConnector) -> int:
    result = scan(repo, connector)
    history = repo.list_snapshots()
    previous = history[-2].id if len(history) > 1 else say("none", "нет")
    print(f"Snapshot: {result.snapshot.id}; data_mode={result.snapshot.data_mode}; observations={len(result.snapshot.observations)}")
    print(say(f"History: {len(history)} synthetic snapshots; previous={previous}", f"История: {len(history)} synthetic среза; предыдущий={previous}"))
    for limitation in result.limitations:
        print(say("Limitation: ", "Ограничение: ") + limitation)
    report = analyze(repo, connector, say("What changed and what does it mean for the example business?", "Что изменилось и что это значит для примера бизнеса?"))
    repo.save_analysis(report)
    print(f"\n{say('ANALYSIS', 'АНАЛИЗ')} ({report.provider}; data_mode={report.data_mode})")
    for heading, rows in ((say("Facts", "Факты"), report.facts), (say("Calculations", "Расчёты"), report.calculations), (say("Hypotheses", "Гипотезы"), report.hypotheses), (say("Assumptions", "Допущения"), report.assumptions), (say("Unknown", "Неизвестно"), report.unknowns)):
        print(f"\n{heading}:")
        for row in rows:
            print(f"- {row}")
    print(say("\nRecommendation: ", "\nРекомендация: ") + report.recommendation)
    print(f"Evidence refs: {', '.join(report.evidence_refs)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="data/marketforge-demo.sqlite")
    parser.add_argument(
        "--confirm-demo-watchlist",
        action="store_true",
        help=say("confirm only the three fictional demo candidates", "явно подтвердить только три фиктивных demo-кандидата"),
    )
    args = parser.parse_args(argv)
    path = Path(args.db)
    repo = Repository(path)
    try:
        profile = repo.get_business_profile()
        snapshots = repo.list_snapshots()
        candidates = repo.list_candidates()
        if profile is None and (snapshots or candidates):
            print(say("Refused: an incomplete demo database without the fixed profile; no data was changed.", "Отказ: неполная demo-база без фиксированного профиля; данные не изменены."))
            return 2
        if profile is not None and profile != demo_profile():
            print(say("Refused: the profile in the database differs from the fixed demo profile; no data was changed.", "Отказ: профиль базы отличается от фиксированного demo-профиля; данные не изменены."))
            return 2

        if any(snapshot.data_mode != "synthetic" for snapshot in snapshots):
            print(say("Refused: the database has snapshots that are not synthetic; no data was changed.", "Отказ: в указанной базе есть не synthetic-срезы; данные не изменены."))
            return 2
        demo_fixtures = {
            row[0]: (row[1], row[2], DemoConnector.source_id, row[3])
            for row in DemoConnector.rows()
        }
        if any(candidate.id not in demo_fixtures for candidate in candidates):
            print(say("Refused: the database has candidates that are not from the demo; no data was changed.", "Отказ: в указанной базе есть не demo-кандидаты; данные не изменены."))
            return 2
        if any((candidate.name, candidate.url, candidate.source_id, candidate.snippet) != demo_fixtures[candidate.id] for candidate in candidates):
            print(say("Refused: a candidate does not match the known demo fixture; no data was changed.", "Отказ: данные кандидата не соответствуют известной demo-фикстуре; данные не изменены."))
            return 2

        if not candidates and not snapshots and profile is None:
            set_business_profile(repo, demo_profile())
        connector = DemoConnector(prior_snapshots=len(snapshots))
        print("=" * 72)
        print(say("SYNTHETIC DEMO — ALL COMPANIES AND NUMBERS ARE FICTIONAL", "SYNTHETIC DEMO — ВСЕ КОМПАНИИ И ЧИСЛА ВЫМЫШЛЕНЫ"))
        print(say("Demo database: ", "База демо: ") + str(path.resolve()))
        print("=" * 72)
        candidates = repo.list_candidates()
        if not candidates:
            result = discover(repo, connector, limit=3)
            candidates = result.candidates
            print(say("Synthetic demo competitors found:", "Найдено синтетических демо-конкурентов:"))
            for candidate in candidates:
                print(f"- {candidate.name} | {candidate.id} | {candidate.url}")
            if not args.confirm_demo_watchlist:
                print(say("The first run only shows the options and does not change the watchlist.", "Первый запуск только показывает варианты и не меняет watchlist."))
                print(say("Check the fictional records and run again with --confirm-demo-watchlist.", "Проверь вымышленные записи и повтори с --confirm-demo-watchlist."))
                return 0
        pending = [candidate for candidate in candidates if candidate.status != "confirmed"]
        if pending and not args.confirm_demo_watchlist:
            print(say("Candidates were found, but the watchlist does not change without explicit confirmation.", "Кандидаты найдены, но watchlist не изменён без явного подтверждения."))
            print(say("For this fictional scenario, check the list and run again with --confirm-demo-watchlist.", "Для этого фиктивного сценария проверь список и повтори с --confirm-demo-watchlist."))
            return 0
        if pending:
            confirm(repo, [candidate.id for candidate in pending])
            print(say("The watchlist is confirmed by the flag --confirm-demo-watchlist (demo candidates only).", "Watchlist подтверждён флагом --confirm-demo-watchlist (только demo-кандидаты)."))
        return _run_scan_and_analysis(repo, connector)
    finally:
        repo.close()


if __name__ == "__main__":
    raise SystemExit(main())