# /// script
# requires-python = ">=3.14"
# dependencies = ["python-agent-hooks"]
#
# [tool.uv.sources]
# python-agent-hooks = { path = "../packages/hooks", editable = true }
# ///
"""Run the hook that the first argument names on the hook JSON read from stdin."""

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from python_agent_hooks.formatting import FormatHandler
from python_agent_hooks.payload import parse_hook_input

if TYPE_CHECKING:
    from python_agent_hooks.payload import HookHandler


def create_hook_handlers(project_dir: Path) -> dict[str, HookHandler]:
    return {'format': FormatHandler(project_dir=project_dir)}


async def main() -> int:
    mode = next(iter(sys.argv[1:]), '')
    hook_input = parse_hook_input(sys.stdin.buffer.read())
    if hook_input is None:
        return 0

    project_dir = Path(os.environ.get('CLAUDE_PROJECT_DIR') or hook_input.cwd)
    handler = create_hook_handlers(project_dir).get(mode)
    if handler and (answer := await handler.handle(hook_input)):
        sys.stdout.write(json.dumps(answer.document))

    return 0


if __name__ == '__main__':
    raise SystemExit(asyncio.run(main()))
