from __future__ import annotations

import argparse
import os
from pathlib import Path

from marketforge.domain import BusinessProfile, MarketForgeError
from marketforge.sources import PublicSearchConnector
from marketforge.sources.demo import DemoConnector
from marketforge.sources.base import SourceConnector
from marketforge.storage import Repository
from marketforge.workflows import analyze, confirm, discover, scan, set_business_profile


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="MarketForge evidence-grounded market research")
    parser.add_argument("--db", default="data/marketforge.sqlite")
    parser.add_argument("--name", default="Demo brand")
    parser.add_argument("--product", default="женская зимняя куртка")
    parser.add_argument("--niche", default="женская верхняя одежда")
    parser.add_argument("--region", default="Россия")
    parser.add_argument("--unit-cost", type=float, default=2200)
    parser.add_argument("--current-price", type=float, default=4490)
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--select", help="явно выбрать ID кандидатов через запятую для watchlist")
    parser.add_argument("--question", default="Что изменилось у конкурентов и как это влияет на мой бизнес?")
    parser.add_argument("--no-network", action="store_true", help="воспроизводимый synthetic demo-источник; без HTTP и LLM")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    repo = Repository(Path(args.db))
    connector: SourceConnector = DemoConnector(prior_snapshots=len(repo.list_snapshots())) if args.no_network else PublicSearchConnector()
    backend = None
    if not args.no_network and os.getenv("MARKETFORGE_API_KEY"):
        from marketforge.intelligence.openai_compatible import OpenAICompatibleBackend
        backend = OpenAICompatibleBackend()
    try:
        profile = set_business_profile(repo, BusinessProfile(name=args.name, product=args.product, niche=args.niche, region=args.region, unit_cost=args.unit_cost, current_price=args.current_price, goals=["не снижать маржу без evidence"]))
        if args.no_network:
            print("РЕЖИМ DEMO: synthetic fixture; эти данные вымышлены и не описывают реальный рынок.")
        if args.select:
            candidates = repo.list_candidates()
            print(f"Выбираем из сохранённых кандидатов: {len(candidates)}")
        else:
            result = discover(repo, connector, args.limit, ranker=backend)
            candidates = result.candidates
            print(f"Найдено кандидатов: {len(candidates)}")
            for candidate in candidates:
                print(f"- {candidate.name} | id={candidate.id} | relevance={candidate.relevance:.2f} | {candidate.url}")
        if not candidates:
            print("Нет сохранённых кандидатов; сначала выполни discovery без --select.")
            return 1
        if not args.select:
            print("Кандидаты не добавлены в watchlist. Проверь список и повтори с --select candidate:ID,candidate:ID.")
            return 0
        selected = [item.strip() for item in args.select.split(",") if item.strip()]
        known_ids = {candidate.id for candidate in candidates}
        if not selected or any(candidate_id not in known_ids for candidate_id in selected):
            print("В --select есть пустой или неизвестный ID; watchlist не изменён.")
            return 2
        confirm(repo, selected)
        first = scan(repo, connector)
        print(f"Snapshot: {first.snapshot.id}; observations={len(first.snapshot.observations)}")
        for limitation in first.limitations:
            print(f"Ограничение: {limitation}")
        if not first.snapshot.observations:
            print("Скан не получил данных; проверь доступность источников. Пустой результат не является анализом рынка.")
            return 1
        analysis = analyze(repo, connector, args.question, backend=backend)
        repo.save_analysis(analysis)
        print()
        print(f"ANALYSIS ({analysis.provider})")
        print("Факты:")
        for item in analysis.facts:
            print(f"- {item}")
        print("Расчёты:")
        for item in analysis.calculations:
            print(f"- {item}")
        print("Гипотезы:")
        for item in analysis.hypotheses:
            print(f"- {item}")
        print("Допущения:")
        for item in analysis.assumptions:
            print(f"- {item}")
        print("Неизвестно:")
        for item in analysis.unknowns:
            print(f"- {item}")
        print(f"Рекомендация: {analysis.recommendation}")
        print(f"Evidence: {', '.join(analysis.evidence_refs)}")
        print(f"Сохранено: {analysis.id}")
        print("Для сравнения изменений повтори scan позже; текущий анализ ограничен доступными источниками.")
        return 0
    except (MarketForgeError, ValueError) as exc:
        print(f"Ошибка: {exc}")
        return 1
    finally:
        repo.close()


if __name__ == "__main__":
    raise SystemExit(main())
