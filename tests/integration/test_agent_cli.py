from agent_helpers import NORDLINE, analysis_moves, seed, scripted

from marketforge import agent_cli
from marketforge.agent import orchestrator as orchestrator_module
from marketforge.agent.tools import MarketToolbox, RunSession


def test_cli_walks_from_profile_to_scheduled_job(tmp_path, capsys, monkeypatch):
    base = ["--db", str(tmp_path / "cli.sqlite"), "--source", "simulated"]
    monkeypatch.delenv("MARKETFORGE_MODEL", raising=False)
    assert agent_cli.main([*base, "profile"]) == 1
    assert agent_cli.main([*base, "profile", "--name", "Север"]) == 2
    assert agent_cli.main([*base, "profile", "--name", "Север", "--product", "куртка", "--niche", "одежда", "--unit-cost", "3100"]) == 0
    assert agent_cli.main([*base, "research"]) == 1
    assert "LLM не настроена" in capsys.readouterr().out

    seed(tmp_path / "cli.sqlite", watch=(NORDLINE,))
    assert agent_cli.main([*base, "job", "run", "--dry-run"]) == 1
    monkeypatch.setenv("MARKETFORGE_MODEL", "ollama:any")
    assert agent_cli.main([*base, "job", "run", "--dry-run"]) == 0

    monkeypatch.setattr(orchestrator_module, "build_model", lambda settings: scripted(*analysis_moves()))
    assert agent_cli.main([*base, "job", "run", "--reports", str(tmp_path / "r")]) == 0
    out = capsys.readouterr().out
    assert "вымышлены" in out and "get_changes" in out
    assert len(list((tmp_path / "r").glob("*.md"))) == 1
    assert agent_cli.main([*base, "notifications"]) == 0
    assert agent_cli.main([*base, "runs"]) == 0
    assert "monitor/schedule completed" in capsys.readouterr().out


def test_schedule_is_only_printed_without_apply(tmp_path, capsys, monkeypatch):
    def forbidden(command):
        raise AssertionError("must not touch the system scheduler")

    monkeypatch.setattr("marketforge.scheduler.system.apply", forbidden)
    assert agent_cli.main(["--db", str(tmp_path / "s.sqlite"), "schedule", "install", "--every", "6"]) == 0
    assert "Ничего не изменено" in capsys.readouterr().out
    assert agent_cli.main(["schedule", "install", "--every", "5"]) == 1


def test_seed_demo_gives_a_ready_market_once_and_never_mixes_with_live_data(tmp_path, capsys):
    db = tmp_path / "demo.sqlite"
    base = ["--db", str(db), "--source", "simulated"]
    assert agent_cli.main([*base, "seed-demo"]) == 0
    box = MarketToolbox(db, agent_cli.connector_factory("simulated"), RunSession("t"))
    changes = box.get_changes()
    assert changes.data_mode == "synthetic" and {"price", "rating"} <= {item.metric for item in changes.changes}
    assert box.list_analyses().analyses == [], "seeding must not pretend that an agent has worked"
    assert agent_cli.main([*base, "seed-demo"]) == 0
    assert "ничего не изменено" in capsys.readouterr().out
    assert box.get_changes() == changes
    assert agent_cli.main(["--db", str(tmp_path / "live.sqlite"), "seed-demo"]) == 2
