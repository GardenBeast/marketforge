import shlex
import subprocess
from pathlib import Path, PureWindowsPath

import pytest

from marketforge.agent.settings import AgentSettings, build_model, load_skill
from marketforge.domain import AgentUnavailable
from marketforge.scheduler.system import CRON_MARK, apply, install_command, merged_crontab, remove_command


def test_provider_must_be_configured_and_encrypted():
    with pytest.raises(AgentUnavailable, match="MARKETFORGE_MODEL"):
        build_model(AgentSettings())
    with pytest.raises(AgentUnavailable, match="HTTPS"):
        build_model(AgentSettings(model="m", base_url="http://api.example.test/v1", api_key="k"))
    with pytest.raises(AgentUnavailable, match="HTTPS"):
        build_model(AgentSettings(model="m", base_url="http://localhost.attacker.test/v1", api_key="k"))


def test_missing_key_is_reported_without_secrets(monkeypatch):
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(AgentUnavailable, match="anthropic"):
        build_model(AgentSettings(model="anthropic:claude-sonnet-5-5"))
    assert "sk-hidden" not in repr(AgentSettings(model="x", api_key="sk-hidden"))


def test_local_and_compatible_providers_build():
    local = build_model(AgentSettings(model="ollama:some-model:latest"))
    assert local.model_name == "some-model:latest"
    custom = build_model(AgentSettings(model="vendor/model", base_url="https://api.example.test/v1", api_key="k"))
    assert custom.model_name == "vendor/model"


def test_bad_budget_is_rejected(monkeypatch):
    monkeypatch.setenv("MARKETFORGE_MAX_SEARCHES", "many")
    with pytest.raises(AgentUnavailable, match="MARKETFORGE_MAX_SEARCHES"):
        AgentSettings.from_env()


def test_skill_is_packaged_without_its_header():
    skill = load_skill()
    assert skill.startswith("# MarketForge") and "propose_watchlist" in skill


def _install(hours, platform):
    return install_command(hours=hours, db=Path("/tmp/my data/m.sqlite"), source="live", env_file=Path("/tmp/.env"), reports=Path("/tmp/r"), python="/venv/python", platform=platform)


def test_windows_uses_task_scheduler():
    command = _install(6, "win32")
    assert command.argv[:8] == ["schtasks", "/Create", "/F", "/TN", "MarketForgeMonitor", "/SC", "HOURLY", "/MO"]
    assert command.argv[8] == "6"
    path, text = command.script
    assert command.argv[-1] == f'"{path}"' and path.name == "marketforge_job.cmd"
    expected_db = subprocess.list2cmdline([str(Path("/tmp/my data/m.sqlite"))])
    expected_reports = subprocess.list2cmdline([str(Path("/tmp/r"))])
    assert expected_db in text and f"job run --reports {expected_reports}\n" in text
    assert str(path) in command.shown and text in command.shown
    assert _install(24, "win32").argv[5:9] == ["/SC", "DAILY", "/MO", "1"]
    assert remove_command("win32").argv[:2] == ["schtasks", "/Delete"]


def test_windows_task_command_fits_the_system_limit(tmp_path, monkeypatch):
    root = PureWindowsPath("C:/Users/somebody/Documents/hackathon projects/marketforge")
    command = install_command(
        hours=12, db=root / "data/marketforge.sqlite", source="live", env_file=root / ".env", reports=root / "data/reports",
        python=str(root / ".venv/Scripts/python.exe"), platform="win32",
    )
    assert len(command.script[1]) > 262 > len(command.argv[-1])

    calls = []
    monkeypatch.setattr("marketforge.scheduler.system.subprocess.run", lambda argv, **kwargs: calls.append(argv))
    local = install_command(hours=12, db=tmp_path / "new" / "m.sqlite", source="live", env_file=None, reports=tmp_path, python="python", platform="win32")
    apply(local)
    assert calls == [local.argv]
    assert (tmp_path / "new" / "marketforge_job.cmd").read_bytes().count(b"\r\n") == 3


def test_cron_line_replaces_only_our_entry():
    line = _install(12, "linux").cron_line
    assert line.startswith("0 */12 * * * /venv/python -m marketforge.agent_cli") and line.endswith(CRON_MARK)
    assert shlex.quote(str(Path("/tmp/my data/m.sqlite"))) in line
    before = f"5 5 * * * backup\n0 */6 * * * old {CRON_MARK}\n"
    assert merged_crontab(before, line) == f"5 5 * * * backup\n{line}\n"
    assert merged_crontab(before, "") == "5 5 * * * backup\n"


def test_unsupported_interval():
    with pytest.raises(ValueError, match="Интервал"):
        _install(5, "linux")
