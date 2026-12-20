"""Read the YAML frontmatter and path references of plugin agent and skill Markdown files."""

import re
from dataclasses import dataclass
from itertools import chain, pairwise
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

FRONTMATTER_FENCE = '---'
LIST_ITEM_PREFIX = '- '


@dataclass(slots=True, kw_only=True, frozen=True)
class FrontmatterEntry:
    key: str
    value: str
    items: tuple[str, ...]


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


def read_field(line: str) -> tuple[str, str]:
    key, _, value = line.partition(':')
    return key.strip(), value.strip()


def is_list_item(line: str) -> bool:
    return line.lstrip().startswith(LIST_ITEM_PREFIX)


def read_list_item(line: str) -> str:
    return line.strip().removeprefix(LIST_ITEM_PREFIX)


def group_entry_lines(lines: Sequence[str]) -> list[Sequence[str]]:
    starts = [index for index, line in enumerate(lines) if not is_list_item(line)]
    bounds = pairwise(chain(starts, (len(lines),)))
    return [lines[start:stop] for start, stop in bounds]


def read_entry(entry_lines: Sequence[str]) -> FrontmatterEntry:
    key_line, *item_lines = entry_lines
    key, value = read_field(key_line)
    return FrontmatterEntry(key=key, value=value, items=tuple(map(read_list_item, item_lines)))


def read_frontmatter(path: Path) -> Frontmatter:
    lines = path.read_text('utf-8').splitlines()
    end = lines.index(FRONTMATTER_FENCE, 1)
    entries = list(map(read_entry, group_entry_lines(lines[1:end])))
    return Frontmatter(
        fields={entry.key: entry.value for entry in entries},
        lists={entry.key: entry.items for entry in entries},
    )


def find_variable_paths(path: Path, variable: str) -> list[str]:
    pattern = re.compile(rf'\$\{{{re.escape(variable)}\}}/([\w./-]+)')
    return list(map(str, pattern.findall(path.read_text('utf-8'))))
