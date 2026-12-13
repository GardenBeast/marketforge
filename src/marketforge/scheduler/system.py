"""Commands for the system scheduler: Windows Task Scheduler (schtasks) or cron on macOS/Linux.

This module only builds commands. The CLI prints them, and runs them after an explicit --apply.
"""

from __future__ import annotations

import shlex
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from marketforge.language import say

TASK_NAME = "MarketForgeMonitor"
CRON_MARK = f"# {TASK_NAME}"
INTERVALS = (1, 2, 3, 4, 6, 8, 12, 24)


@dataclass(frozen=True)
class ScheduleCommand:
    mechanism: str
    argv: list[str]
    cron_line: str | None = None
    script: tuple[Path, str] | None = None  # file the scheduler starts, and its text

    @property
    def shown(self) -> str:
        shown = self.cron_line or subprocess.list2cmdline(self.argv)
        return f"{shown}\n\n{say('File', 'Файл')} {self.script[0]}:\n{self.script[1]}" if self.script else shown


def _job_argv(db: Path, source: str, env_file: Path | None, reports: Path, python: str) -> list[str]:
    argv = [python, "-m", "marketforge.agent_cli", "--db", str(db), "--source", source]
    if env_file is not None:
        argv += ["--env-file", str(env_file)]
    return [*argv, "job", "run", "--reports", str(reports)]


def install_command(*, hours: int, db: Path, source: str, env_file: Path | None, reports: Path, python: str | None = None, platform: str | None = None) -> ScheduleCommand:
    if hours not in INTERVALS:
        raise ValueError(say("The interval in hours must be one of: ", "Интервал в часах должен быть одним из: ") + ", ".join(map(str, INTERVALS)))
    job = _job_argv(db, source, env_file, reports, python or sys.executable)
    if (platform or sys.platform) == "win32":
        when = ["/SC", "DAILY", "/MO", "1"] if hours == 24 else ["/SC", "HOURLY", "/MO", str(hours)]
        # /TR takes 262 characters at most, and real paths do not fit, so the task starts a short script.
        script = db.parent / "marketforge_job.cmd"
        text = "@echo off\nchcp 65001 >nul\n" + subprocess.list2cmdline(job).replace("%", "%%") + "\n"
        task = subprocess.list2cmdline([str(script)])
        return ScheduleCommand("Windows Task Scheduler", ["schtasks", "/Create", "/F", "/TN", TASK_NAME, *when, "/TR", task], script=(script, text))
    hour = "9" if hours == 24 else "*" if hours == 1 else f"*/{hours}"
    # In crontab an unescaped % ends the command.
    line = f"0 {hour} * * * {shlex.join(job)} {CRON_MARK}".replace("%", r"\%")
    return ScheduleCommand("cron", ["crontab", "-"], cron_line=line)


def remove_command(platform: str | None = None) -> ScheduleCommand:
    if (platform or sys.platform) == "win32":
        return ScheduleCommand("Windows Task Scheduler", ["schtasks", "/Delete", "/F", "/TN", TASK_NAME])
    return ScheduleCommand("cron", ["crontab", "-"], cron_line="")


def merged_crontab(existing: str, line: str) -> str:
    """Replace only our own line; every other entry stays as it was."""
    rows = [row for row in existing.splitlines() if not row.rstrip().endswith(CRON_MARK)]
    return "\n".join([*rows, *([line] if line else [])]).strip("\n") + "\n"


def apply(command: ScheduleCommand) -> None:
    if command.script is not None:
        path, text = command.script
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\r\n")
    if command.cron_line is None:
        subprocess.run(command.argv, check=True)
        return
    current = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
    subprocess.run(command.argv, input=merged_crontab(current.stdout if current.returncode == 0 else "", command.cron_line), text=True, check=True)
