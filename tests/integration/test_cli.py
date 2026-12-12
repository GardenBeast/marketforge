from pathlib import Path

from marketforge.cli import main
from marketforge.domain import SourceError
from marketforge.sources import PublicSearchConnector
from marketforge.storage import Repository


def test_offline_cli_demo_runs_without_network_and_shows_repeatable_change(tmp_path, capsys, monkeypatch):
    def forbidden_network(self, query, limit=10):
        raise AssertionError("--no-network must not call the live search connector")

    monkeypatch.setattr(PublicSearchConnector, "search", forbidden_network)
    db = tmp_path / "offline-demo.sqlite"
    assert main(["--db", str(db), "--no-network", "--limit", "1"]) == 0
    first_output = capsys.readouterr().out
    assert "synthetic fixture" in first_output
    assert "candidate:demo-nordline" in first_output
    selected = ["--db", str(db), "--no-network", "--select", "candidate:demo-nordline"]
    assert main(selected) == 0
    baseline_output = capsys.readouterr().out
    assert "Внимание: это synthetic данные" in baseline_output
    assert "Нет предыдущего снимка" in baseline_output
    assert main(selected) == 0
    changed_output = capsys.readouterr().out
    assert "изменился с 4490.0 до 3890.0" in changed_output
    assert "synthetic" in changed_output.lower()


def test_cli_reports_source_failures_without_traceback(tmp_path, capsys, monkeypatch):
    def fail_search(self, query, limit=10):
        raise SourceError("search endpoint unavailable")

    monkeypatch.setattr(PublicSearchConnector, "search", fail_search)
    result = main(["--db", str(tmp_path / "network-failure.sqlite")])
    output = capsys.readouterr().out
    assert result == 1
    assert "search endpoint unavailable" in output
    assert "Traceback" not in output
