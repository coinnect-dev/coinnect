"""What a stranger gets from `pip install`: scripts that are plain functions and an MCP server that lists its tools."""

import asyncio
import importlib
import importlib.util
import inspect
import sys
import tomllib
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]


def test_console_scripts_are_plain_functions():
    scripts = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["scripts"]
    if importlib.util.find_spec("telegram") is None:  # optional extra
        scripts.pop("coinnect-telegram")
    for name, target in scripts.items():
        module, attr = target.split(":")
        fn = getattr(importlib.import_module(module), attr)
        assert inspect.isfunction(fn) and not inspect.iscoroutinefunction(fn), name


SCRIPT = Path(sys.executable).with_name("coinnect-mcp")


@pytest.mark.parametrize("command", [
    [sys.executable, "-m", "coinnect.mcp_server"],
    pytest.param([str(SCRIPT)], marks=pytest.mark.skipif(not SCRIPT.exists(), reason="package not installed")),
], ids=["module", "installed-script"])
def test_mcp_server_over_stdio_lists_its_tools(command):
    async def go():
        params = StdioServerParameters(command=command[0], args=command[1:])
        async with stdio_client(params) as (r, w), ClientSession(r, w) as s:
            await s.initialize()
            return [t.name for t in (await s.list_tools()).tools]

    names = asyncio.run(asyncio.wait_for(go(), 40))
    assert {"coinnect_quote", "coinnect_corridors", "coinnect_explain_route"} <= set(names)
