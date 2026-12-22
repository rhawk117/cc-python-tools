"""Read the YAML frontmatter and path references of plugin agent and skill Markdown files."""

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

import yaml

if TYPE_CHECKING:
    from pathlib import Path

FRONTMATTER_FENCE = '---\n'


@dataclass(slots=True, kw_only=True, frozen=True)
class Frontmatter:
    fields: dict[str, str]
    lists: dict[str, tuple[str, ...]]

    @property
    def tool_names(self) -> frozenset[str]:
        return frozenset(name.strip() for name in self.fields['tools'].split(','))

    def select_mcp_tools(self, prefix: str) -> frozenset[str]:
        return frozenset(
            name.removeprefix(prefix) for name in self.tool_names if name.startswith(prefix)
        )


def read_scalar(node: yaml.Node) -> str:
    if isinstance(node, yaml.ScalarNode):
        return str(node.value)

    return ''


def read_items(node: yaml.Node) -> tuple[str, ...]:
    if isinstance(node, yaml.SequenceNode):
        return tuple(map(read_scalar, node.value))

    return ()


def read_frontmatter(path: Path) -> Frontmatter:
    _, header, _ = path.read_text('utf-8').split(FRONTMATTER_FENCE, 2)
    entries = {read_scalar(key): value for key, value in yaml.compose(header).value}
    return Frontmatter(
        fields={key: read_scalar(value) for key, value in entries.items()},
        lists={key: read_items(value) for key, value in entries.items()},
    )


def find_variable_paths(path: Path, variable: str) -> list[str]:
    pattern = re.compile(rf'\$\{{{re.escape(variable)}\}}/([\w./-]+)')
    return list(map(str, pattern.findall(path.read_text('utf-8'))))
