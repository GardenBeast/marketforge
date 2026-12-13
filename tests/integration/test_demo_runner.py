import importlib.util
from datetime import datetime, timezone
from pathlib import Path


_module_path = Path(__file__).parents[2] / "demo" / "run_demo.py"
_spec = importlib.util.spec_from_file_location("marketforge_demo_runner", _module_path)
assert _spec is not None and _spec.loader is not None
_demo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_demo)
main = _demo.main


def test_demo_requires_explicit_watchlist_confirmation_and_reveals_a_change(tmp_path, capsys):
    db = tmp_path / "demo.sqlite"
    assert main(["--db", str(db)]) == 0
    discovery = capsys.readouterr().out
    assert "SYNTHETIC DEMO" in discovery
    assert "candidate:demo-nordline" in discovery

    assert main(["--db", str(db)]) == 0
    confirmation_gate = capsys.readouterr().out
    assert "watchlist не изменён" in confirmation_gate
    assert "--confirm-demo-watchlist" in confirmation_gate
    assert "Snapshot:" not in confirmation_gate

    assert main(["--db", str(db), "--confirm-demo-watchlist"]) == 0
    baseline = capsys.readouterr().out
    assert "Watchlist подтверждён" in baseline
    assert "data_mode=synthetic" in baseline
    assert "История: 1 synthetic среза" in baseline
    assert "Нет предыдущего снимка" in baseline

    assert main(["--db", str(db)]) == 0
    changed = capsys.readouterr().out
    assert "История: 2 synthetic среза; предыдущий=" in changed
    assert "price изменился с 4490.0 до 3890.0" in changed
    assert "Внимание: это synthetic данные" in changed
    assert "АНАЛИЗ (rule-based; data_mode=synthetic)" in changed
    assert "LLM" not in changed
    assert "продажи" in changed and "Покрытие" in changed


def test_marketforge_console_script_uses_scrolling_terminal():
    import tomllib

    project = tomllib.loads((Path(__file__).parents[2] / "pyproject.toml").read_text(encoding="utf-8"))
    assert project["project"]["scripts"]["marketforge"] == "marketforge.terminal:main"


def test_demo_refuses_to_overwrite_a_non_demo_database(tmp_path, capsys):
    from marketforge.domain import BusinessProfile
    from marketforge.storage import Repository

    db = tmp_path / "existing.sqlite"
    repo = Repository(db)
    original = BusinessProfile(name="Real business", product="real product", niche="real niche", region="Россия")
    repo.save_business_profile(original)
    repo.close()

    assert main(["--db", str(db)]) == 2
    output = capsys.readouterr().out
    assert "профиль базы отличается" in output

    repo = Repository(db)
    try:
        assert repo.get_business_profile() == original
    finally:
        repo.close()


def test_demo_rejects_partial_database_without_profile_before_confirming_candidates(tmp_path, capsys):
    from marketforge.domain import Candidate
    from marketforge.storage import Repository

    db = tmp_path / "partial.sqlite"
    repo = Repository(db)
    candidate = Candidate(
        id="candidate:demo-nordline",
        name="Nordline — зимние куртки",
        url="https://demo.marketforge.invalid/nordline",
        source_id="marketforge-demo",
        observed_at=datetime.now(timezone.utc),
    )
    repo.save_candidates([candidate])
    repo.close()

    assert main(["--db", str(db), "--confirm-demo-watchlist"]) == 2
    assert "неполная demo-база" in capsys.readouterr().out

    repo = Repository(db)
    try:
        assert repo.get_business_profile() is None
        assert repo.list_candidates()[0].status == "candidate"
        assert repo.list_snapshots() == []
    finally:
        repo.close()


def test_demo_rejects_non_demo_candidates_in_a_synthetic_database(tmp_path, capsys):
    from marketforge.domain import BusinessProfile, Candidate, Snapshot
    from marketforge.storage import Repository

    db = tmp_path / "non-demo-candidate.sqlite"
    repo = Repository(db)
    repo.save_business_profile(BusinessProfile(
        name="Demo brand — вымышленный",
        product="женская зимняя куртка",
        niche="женская верхняя одежда",
        region="Россия (синтетический пример)",
        current_price=4490,
        unit_cost=2200,
        goals=["Показать воспроизводимый сценарий, не реальные рыночные данные"],
    ))
    repo.save_candidates([Candidate(
        id="candidate:real",
        name="Real shop",
        url="https://shop.example/",
        source_id="public-search",
        observed_at=datetime.now(timezone.utc),
    )])
    repo.save_snapshot(Snapshot(id="snapshot:synthetic", observed_at=datetime.now(timezone.utc), observations=[], data_mode="synthetic"))
    repo.close()

    assert main(["--db", str(db), "--confirm-demo-watchlist"]) == 2
    assert "не demo-кандидаты" in capsys.readouterr().out

    repo = Repository(db)
    try:
        assert [item.id for item in repo.list_candidates()] == ["candidate:real"]
        assert repo.list_watchlist() == []
        assert [item.id for item in repo.list_snapshots()] == ["snapshot:synthetic"]
    finally:
        repo.close()


def test_demo_rejects_forged_candidate_using_a_fixture_id(tmp_path, capsys):
    from marketforge.domain import BusinessProfile, Candidate, Snapshot
    from marketforge.storage import Repository

    db = tmp_path / "forged-demo-id.sqlite"
    repo = Repository(db)
    repo.save_business_profile(BusinessProfile(
        name="Demo brand — вымышленный",
        product="женская зимняя куртка",
        niche="женская верхняя одежда",
        region="Россия (синтетический пример)",
        current_price=4490,
        unit_cost=2200,
        goals=["Показать воспроизводимый сценарий, не реальные рыночные данные"],
    ))
    repo.save_candidates([Candidate(
        id="candidate:demo-nordline",
        name="A real shop hiding behind a fixture ID",
        url="https://shop.example/real-product",
        source_id="public-search",
        observed_at=datetime.now(timezone.utc),
    )])
    repo.save_snapshot(Snapshot(id="snapshot:synthetic", observed_at=datetime.now(timezone.utc), observations=[], data_mode="synthetic"))
    repo.close()

    assert main(["--db", str(db), "--confirm-demo-watchlist"]) == 2
    assert "не соответствуют известной demo-фикстуре" in capsys.readouterr().out

    repo = Repository(db)
    try:
        assert [item.id for item in repo.list_candidates()] == ["candidate:demo-nordline"]
        assert repo.list_watchlist() == []
        assert [item.id for item in repo.list_snapshots()] == ["snapshot:synthetic"]
    finally:
        repo.close()


def test_demo_rejects_any_non_demo_records_even_with_demo_profile(tmp_path, capsys):
    from marketforge.domain import BusinessProfile, Candidate, Snapshot
    from marketforge.storage import Repository

    db = tmp_path / "mixed.sqlite"
    repo = Repository(db)
    repo.save_business_profile(BusinessProfile(
        name="Demo brand — вымышленный",
        product="женская зимняя куртка",
        niche="женская верхняя одежда",
        region="Россия (синтетический пример)",
        current_price=4490,
        unit_cost=2200,
        goals=["Показать воспроизводимый сценарий, не реальные рыночные данные"],
    ))
    real_candidate = Candidate(
        id="candidate:real",
        name="Real shop",
        url="https://shop.example/",
        source_id="public-search",
        observed_at=datetime.now(timezone.utc),
    )
    repo.save_candidates([real_candidate])
    repo.save_snapshot(Snapshot(id="snapshot:real", observed_at=datetime.now(timezone.utc), observations=[], data_mode="live"))
    repo.close()

    assert main(["--db", str(db)]) == 2
    assert main(["--db", str(db), "--confirm-demo-watchlist"]) == 2
    output = capsys.readouterr().out
    assert "не synthetic-срезы" in output

    repo = Repository(db)
    try:
        saved_profile = repo.get_business_profile()
        assert saved_profile is not None and saved_profile.name == "Demo brand — вымышленный"
        assert [item.id for item in repo.list_candidates()] == ["candidate:real"]
        assert [item.id for item in repo.list_snapshots()] == ["snapshot:real"]
    finally:
        repo.close()
