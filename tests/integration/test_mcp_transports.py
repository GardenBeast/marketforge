"""The server as an external agent meets it: a separate process, a real transport, every tool."""

import asyncio
import socket
import sqlite3
import subprocess
import sys
import time

import pytest
from agent_helpers import NORDLINE, VELORA, seed, synthetic_factory
from mcp import Client, StdioServerParameters
from mcp.client.stdio import stdio_client

from marketforge.agent import MarketToolbox, tool_registry
from marketforge.agent.demo import seed_demo
from marketforge.agent.tools import RunSession
from marketforge.agent_cli import main
from marketforge.mcp import build_server

LOCAL_READ = ("get_business_profile", "list_candidates", "get_watchlist", "get_changes", "calculate_business_impact", "list_analyses", "list_agent_runs")


def command(db, *extra):
    return [sys.executable, "-m", "marketforge.agent_cli", "--db", str(db), "--source", "simulated", "mcp", *extra]


def dump(db):
    connection = sqlite3.connect(db)
    try:
        return list(connection.iterdump())
    finally:
        connection.close()


async def visit(target):
    async with Client(target) as client:
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}
        answers = {name: await client.call_tool(name, {}) for name in LOCAL_READ}
        blocked = [await client.call_tool(name, {"reason": "x"}) for name in ("confirm_watchlist", "run_market_scan") if name not in tools]
        return tools, answers, blocked


def registry_names(db):
    return {item.name for item in tool_registry(MarketToolbox(db, synthetic_factory, RunSession("run:names"))) if "mcp" in item.used_by}


def test_stdio_process_serves_the_whole_registry(tmp_path):
    db = tmp_path / "stdio.sqlite"
    seed_demo(db)
    program, *args = command(db)
    tools, answers, blocked = asyncio.run(visit(stdio_client(StdioServerParameters(command=program, args=args))))
    assert set(tools) == registry_names(db)
    assert not any(answer.is_error for answer in answers.values())
    assert len(blocked) == 1 and blocked[0].is_error


def test_http_read_only_process_answers_and_leaves_the_database_untouched(tmp_path):
    db = tmp_path / "http.sqlite"
    seed_demo(db)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = subprocess.Popen(command(db, "--http", "--read-only", "--port", str(port)), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and server.poll() is None:
            with socket.socket() as probe:
                if probe.connect_ex(("127.0.0.1", port)) == 0:
                    break
            time.sleep(0.1)
        before = dump(db)
        tools, answers, blocked = asyncio.run(visit(f"http://127.0.0.1:{port}/mcp"))
    finally:
        server.terminate()
        server.wait(timeout=10)
    assert all(tool.annotations.read_only_hint and not tool.annotations.open_world_hint for tool in tools.values())
    assert not any(answer.is_error for answer in answers.values())
    assert len(blocked) == 2 and all(item.is_error for item in blocked)
    assert dump(db) == before


def test_every_argument_is_described(tmp_path):
    db = tmp_path / "schema.sqlite"
    seed(db)

    async def tools():
        async with Client(build_server(db, synthetic_factory)) as client:
            return (await client.list_tools()).tools

    for tool in asyncio.run(tools()):
        assert tool.description and "Args:" not in tool.description
        for name, schema in tool.input_schema.get("properties", {}).items():
            assert schema.get("description"), f"{tool.name}.{name}"


def test_unexpected_failure_hides_details_and_is_journaled(tmp_path, monkeypatch):
    db = tmp_path / "broken.sqlite"
    seed(db, watch=(NORDLINE, VELORA))

    def broken(self):
        raise RuntimeError("/Users/somebody/private.sqlite is broken")

    broken.__name__ = "get_watchlist"
    monkeypatch.setattr(MarketToolbox, "get_watchlist", broken)

    async def go():
        async with Client(build_server(db, synthetic_factory)) as client:
            return await client.call_tool("get_watchlist", {}), await client.call_tool("list_agent_runs", {})

    failed, runs = asyncio.run(go())
    assert failed.is_error and "private" not in failed.content[0].text and "RuntimeError" in failed.content[0].text
    assert runs.structured_content["runs"][0]["kind"] == "external"


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.5"])
def test_writing_server_is_not_opened_to_the_network(tmp_path, capsys, host):
    assert main(["--db", str(tmp_path / "x.sqlite"), "mcp", "--http", "--host", host]) == 2
    assert "--read-only" in capsys.readouterr().err
