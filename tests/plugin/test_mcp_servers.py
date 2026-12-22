import asyncio
import json
import os
from dataclasses import dataclass
from string import Template
from typing import TYPE_CHECKING, Any

import pytest

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from plugin.conftest import PluginInventory


FACTS_SERVER_NAME = 'python-facts-mcp'
PROTOCOL_VERSION = '2025-11-25'
REPLY_TIMEOUT_SECONDS = 120


class TestMcpServerListing:
    server_paths = (
        './mcp-servers/python-docs-mcp.json',
        './mcp-servers/python-facts-mcp.json',
    )

    @pytest.mark.parametrize('server_path', server_paths)
    def test_server_file_exists_on_disk(self, repository_root: Path, server_path: str) -> None:
        assert repository_root.joinpath(server_path).is_file(), (
            f'The MCP server file {server_path} is missing on disk'
        )

    @pytest.mark.parametrize('server_path', server_paths)
    def test_manifest_lists_server_file(
        self,
        claude_plugin: PluginInventory,
        server_path: str,
    ) -> None:
        listed = claude_plugin.manifest.required_key('mcpServers')
        assert isinstance(listed, list)
        assert server_path in listed, (
            f'The plugin manifest mcpServers array does not list {server_path}'
        )


@dataclass(slots=True, kw_only=True, frozen=True)
class FactsLaunch:
    command: tuple[str, ...]
    env: Mapping[str, str]


def read_facts_declaration(root: Path) -> Mapping[str, Any]:
    document = json.loads(root.joinpath('mcp-servers', 'python-facts-mcp.json').read_text('utf-8'))
    return document['mcpServers'][FACTS_SERVER_NAME]


def expand_variables(text: str, variables: Mapping[str, str]) -> str:
    return Template(text).substitute(variables)


def make_project(folder: Path) -> Path:
    folder.joinpath('pkg').mkdir()
    folder.joinpath('pkg', 'mod.py').write_text(
        'def greet(name: str) -> str:\n    return name\n', encoding='utf-8'
    )
    return folder


def list_files(root: Path) -> frozenset[str]:
    found: set[str] = set()
    for directory, subdirectories, filenames in root.walk():
        subdirectories[:] = [name for name in subdirectories if name not in {'.git', '.venv'}]
        found.update(directory.joinpath(name).relative_to(root).as_posix() for name in filenames)
    return frozenset(found)


async def write_message(stdin: asyncio.StreamWriter, message: Mapping[str, Any]) -> None:
    stdin.write(json.dumps(message).encode() + b'\n')
    await stdin.drain()


async def read_message(stdout: asyncio.StreamReader) -> dict[str, Any]:
    line = await asyncio.wait_for(stdout.readline(), timeout=REPLY_TIMEOUT_SECONDS)
    return json.loads(line)


async def converse(process: asyncio.subprocess.Process) -> dict[str, Any]:
    assert process.stdin is not None
    assert process.stdout is not None
    await write_message(
        process.stdin,
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'initialize',
            'params': {
                'protocolVersion': PROTOCOL_VERSION,
                'capabilities': {},
                'clientInfo': {'name': 'facts-launch-test', 'version': '0'},
            },
        },
    )
    initialized = await read_message(process.stdout)
    await write_message(process.stdin, {'jsonrpc': '2.0', 'method': 'notifications/initialized'})
    await write_message(
        process.stdin,
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {'name': 'collect_python_facts', 'arguments': {'paths': ['.']}},
        },
    )
    reply = await read_message(process.stdout)
    await asyncio.wait_for(process.communicate(), timeout=REPLY_TIMEOUT_SECONDS)
    return {'initialized': initialized, 'reply': reply}


async def exchange_with_facts_server(launch: FactsLaunch) -> dict[str, Any]:
    process = await asyncio.create_subprocess_exec(
        *launch.command,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=dict(launch.env),
    )
    try:
        return await converse(process)
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()


class TestFactsServerStart:
    @pytest.fixture
    def facts_launch(
        self,
        repository_root: Path,
        tmp_path_factory: pytest.TempPathFactory,
    ) -> FactsLaunch:
        variables = {
            'CLAUDE_PLUGIN_ROOT': str(repository_root),
            'CLAUDE_PLUGIN_DATA': str(tmp_path_factory.mktemp('plugin-data')),
            'CLAUDE_PROJECT_DIR': str(make_project(tmp_path_factory.mktemp('project'))),
        }
        declaration = read_facts_declaration(repository_root)
        arguments = (expand_variables(arg, variables) for arg in declaration['args'])
        declared_env = {
            key: expand_variables(value, variables) for key, value in declaration['env'].items()
        }
        return FactsLaunch(
            command=(declaration['command'], *arguments),
            env=os.environ | declared_env | variables,
        )

    def test_declared_command_serves_the_session_project(
        self,
        repository_root: Path,
        facts_launch: FactsLaunch,
    ) -> None:
        before = list_files(repository_root)
        exchange = asyncio.run(exchange_with_facts_server(facts_launch))
        assert list_files(repository_root) == before, (
            'The facts server wrote into the plugin folder'
        )

        initialized = exchange['initialized']
        assert initialized['result']['serverInfo']['name'] == FACTS_SERVER_NAME
        reply = exchange['reply']
        assert 'result' in reply, reply
        assert reply['result']['isError'] is False
        document = json.loads(reply['result']['content'][0]['text'])
        assert [module['path'] for module in document['result']['modules']] == ['pkg/mod.py']
