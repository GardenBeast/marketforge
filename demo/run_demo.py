"""Run a deterministic, explicitly synthetic MarketForge workflow demo."""

from __future__ import annotations

import argparse
from pathlib import Path

from marketforge.domain import BusinessProfile
from marketforge.sources.demo import DemoConnector
from marketforge.storage import Repository
from marketforge.workflows import analyze, confirm, discover, scan, set_business_profile


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="data/marketforge-demo.sqlite")
    args = parser.parse_args(argv)
    path = Path(args.db)
    repo = Repository(path)
    connector = DemoConnector(prior_snapshots=len(repo.list_snapshots()))
    try:
        set_business_profile(repo, BusinessProfile(
            name="Demo brand — вымышленный",
            product="женская зимняя куртка",
            niche="женская верхняя одежда",
            region="Россия (синтетический пример)",
            current_price=4490,
            unit_cost=2200,
            goals=["Показать воспроизводимый сценарий, не реальные рыночные данные"],
        ))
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
            print("Первый запуск только показывает варианты и не меняет watchlist.")
            return 0
        pending = [candidate for candidate in candidates if candidate.status != "confirmed"]
        if pending:
            confirm(repo, [candidate.id for candidate in pending])
            print("Для демонстрации подтверждён явно обозначенный синтетический watchlist.")
        result = scan(repo, connector)
        print(f"Snapshot: {result.snapshot.id}; data_mode={result.snapshot.data_mode}; observations={len(result.snapshot.observations)}")
        for limitation in result.limitations:
            print(f"Ограничение: {limitation}")
        report = analyze(repo, connector, "Что изменилось и что это значит для примера бизнеса?")
        repo.save_analysis(report)
        print(f"\nАНАЛИЗ ({report.provider}; data_mode={report.data_mode})")
        for heading, rows in (
            ("Факты", report.facts),
            ("Расчёты", report.calculations),
            ("Гипотезы", report.hypotheses),
            ("Допущения", report.assumptions),
            ("Неизвестно", report.unknowns),
        ):
            print(f"\n{heading}:")
            for row in rows:
                print(f"- {row}")
        print(f"\nРекомендация: {report.recommendation}")
        print(f"Evidence refs: {', '.join(report.evidence_refs)}")
        return 0
    finally:
        repo.close()


if __name__ == "__main__":
    raise SystemExit(main())