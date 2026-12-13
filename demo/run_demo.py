"""Run a deterministic, explicitly synthetic MarketForge workflow demo."""

from __future__ import annotations

import argparse
from pathlib import Path

from marketforge.domain import BusinessProfile
from marketforge.sources.demo import DemoConnector
from marketforge.storage import Repository
from marketforge.workflows import analyze, confirm, discover, scan, set_business_profile


def _run_scan_and_analysis(repo: Repository, connector: DemoConnector) -> int:
    result = scan(repo, connector)
    history = repo.list_snapshots()
    previous = history[-2].id if len(history) > 1 else "нет"
    print(f"Snapshot: {result.snapshot.id}; data_mode={result.snapshot.data_mode}; observations={len(result.snapshot.observations)}")
    print(f"История: {len(history)} synthetic среза; предыдущий={previous}")
    for limitation in result.limitations:
        print(f"Ограничение: {limitation}")
    report = analyze(repo, connector, "Что изменилось и что это значит для примера бизнеса?")
    repo.save_analysis(report)
    print(f"\nАНАЛИЗ ({report.provider}; data_mode={report.data_mode})")
    for heading, rows in (("Факты", report.facts), ("Расчёты", report.calculations), ("Гипотезы", report.hypotheses), ("Допущения", report.assumptions), ("Неизвестно", report.unknowns)):
        print(f"\n{heading}:")
        for row in rows:
            print(f"- {row}")
    print(f"\nРекомендация: {report.recommendation}")
    print(f"Evidence refs: {', '.join(report.evidence_refs)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="data/marketforge-demo.sqlite")
    parser.add_argument(
        "--confirm-demo-watchlist",
        action="store_true",
        help="явно подтвердить только три фиктивных demo-кандидата",
    )
    args = parser.parse_args(argv)
    path = Path(args.db)
    repo = Repository(path)
    try:
        profile = repo.get_business_profile()
        snapshots = repo.list_snapshots()
        candidates = repo.list_candidates()
        if profile is None and (snapshots or candidates):
            print("Отказ: неполная demo-база без фиксированного профиля; данные не изменены.")
            return 2
        if profile is not None and profile != BusinessProfile(
            name="Demo brand — вымышленный",
            product="женская зимняя куртка",
            niche="женская верхняя одежда",
            region="Россия (синтетический пример)",
            current_price=4490,
            unit_cost=2200,
            goals=["Показать воспроизводимый сценарий, не реальные рыночные данные"],
        ):
            print("Отказ: профиль базы отличается от фиксированного demo-профиля; данные не изменены.")
            return 2

        if any(snapshot.data_mode != "synthetic" for snapshot in snapshots):
            print("Отказ: в указанной базе есть не synthetic-срезы; данные не изменены.")
            return 2
        demo_fixtures = {
            row[0]: (row[1], row[2], DemoConnector.source_id, row[3])
            for row in DemoConnector.candidate_rows
        }
        if any(candidate.id not in demo_fixtures for candidate in candidates):
            print("Отказ: в указанной базе есть не demo-кандидаты; данные не изменены.")
            return 2
        if any((candidate.name, candidate.url, candidate.source_id, candidate.snippet) != demo_fixtures[candidate.id] for candidate in candidates):
            print("Отказ: данные кандидата не соответствуют известной demo-фикстуре; данные не изменены.")
            return 2

        if not candidates and not snapshots and profile is None:
            set_business_profile(repo, BusinessProfile(
                name="Demo brand — вымышленный",
                product="женская зимняя куртка",
                niche="женская верхняя одежда",
                region="Россия (синтетический пример)",
                current_price=4490,
                unit_cost=2200,
                goals=["Показать воспроизводимый сценарий, не реальные рыночные данные"],
            ))
        connector = DemoConnector(prior_snapshots=len(snapshots))
        print("=" * 72)
        print("SYNTHETIC DEMO — ВСЕ КОМПАНИИ И ЧИСЛА ВЫМЫШЛЕНЫ")
        print(f"База демо: {path.resolve()}")
        print("=" * 72)
        candidates = repo.list_candidates()
        if not candidates:
            result = discover(repo, connector, limit=3)
            candidates = result.candidates
            print("Найдено синтетических демо-конкурентов:")
            for candidate in candidates:
                print(f"- {candidate.name} | {candidate.id} | {candidate.url}")
            if not args.confirm_demo_watchlist:
                print("Первый запуск только показывает варианты и не меняет watchlist.")
                print("Проверь вымышленные записи и повтори с --confirm-demo-watchlist.")
                return 0
        pending = [candidate for candidate in candidates if candidate.status != "confirmed"]
        if pending and not args.confirm_demo_watchlist:
            print("Кандидаты найдены, но watchlist не изменён без явного подтверждения.")
            print("Для этого фиктивного сценария проверь список и повтори с --confirm-demo-watchlist.")
            return 0
        if pending:
            confirm(repo, [candidate.id for candidate in pending])
            print("Watchlist подтверждён флагом --confirm-demo-watchlist (только demo-кандидаты).")
        return _run_scan_and_analysis(repo, connector)
    finally:
        repo.close()


if __name__ == "__main__":
    raise SystemExit(main())