"""Reading and parsing Python sources without running them, keeping unreadable files as values."""

import ast
import tokenize
from dataclasses import dataclass
from itertools import chain
from typing import TYPE_CHECKING

from pydantic import BaseModel
from python_agent_tools_core.core.exception import PathOutsideProjectError

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Mapping
    from pathlib import Path

    from python_agent_tools_core.services.project_root import ProjectRoot


@dataclass(frozen=True, slots=True, kw_only=True)
class SourceFile:
    path: str
    text: str

    @property
    def lines(self) -> tuple[str, ...]:
        if not self.text:
            return ()
        return tuple(self.text.removesuffix('\n').split('\n'))

    @property
    def line_count(self) -> int:
        return len(self.lines)

    def line_range(self, start: int, end: int) -> tuple[str, ...]:
        return self.lines[start - 1 : end]


@dataclass(frozen=True, slots=True, kw_only=True)
class ParsedModule:
    source: SourceFile
    tree: ast.Module


@dataclass(frozen=True, slots=True, kw_only=True)
class UnreadableSource:
    path: str
    line: int | None
    reason: str


class UnparsableSource(BaseModel, frozen=True):
    path: str
    line: int | None
    message: str


def describe_unreadable(source: UnreadableSource) -> UnparsableSource:
    return UnparsableSource(path=source.path, line=source.line, message=source.reason)


type ParseOutcome = ParsedModule | UnreadableSource

NESTED_TOO_DEEP_REASON = 'source is nested too deeply to parse'
TOO_DEEP_MESSAGE = 'nested too deeply to walk'


@dataclass(frozen=True, slots=True, kw_only=True)
class LoadedSources:
    modules: tuple[ParsedModule, ...]
    unreadable: tuple[UnreadableSource, ...]

    @property
    def by_path(self) -> dict[str, ParseOutcome]:
        parsed: dict[str, ParseOutcome] = {module.source.path: module for module in self.modules}
        return parsed | {source.path: source for source in self.unreadable}


NOTHING_LOADED = LoadedSources(modules=(), unreadable=())


def display_path(root: ProjectRoot, path: Path) -> str:
    return path.relative_to(root.resolved).as_posix()


def read_source(root: ProjectRoot, path: Path) -> SourceFile:
    with tokenize.open(path) as stream:
        return SourceFile(path=display_path(root, path), text=stream.read())


def parse_source(source: SourceFile) -> ParseOutcome:
    try:
        tree = ast.parse(source.text, filename=source.path, type_comments=False)
    except SyntaxError as error:
        return UnreadableSource(path=source.path, line=error.lineno, reason=error.msg)
    except UnicodeError as error:
        return UnreadableSource(path=source.path, line=None, reason=str(error))
    except RecursionError, MemoryError:
        return UnreadableSource(path=source.path, line=None, reason=NESTED_TOO_DEEP_REASON)
    return ParsedModule(source=source, tree=tree)


def load_source(root: ProjectRoot, path: Path) -> ParseOutcome:
    try:
        source = read_source(root, path)
    except SyntaxError as error:
        return UnreadableSource(path=display_path(root, path), line=error.lineno, reason=error.msg)
    except (OSError, LookupError, UnicodeError) as error:
        return UnreadableSource(path=display_path(root, path), line=None, reason=str(error))
    return parse_source(source)


def find_requested(root: ProjectRoot, requested: str) -> tuple[Path | UnreadableSource, ...]:
    try:
        target = root.resolve(requested)
    except PathOutsideProjectError as error:
        return (UnreadableSource(path=requested, line=None, reason=str(error)),)
    if not target.exists():
        return (UnreadableSource(path=requested, line=None, reason=f'{requested} does not exist'),)
    if not (target.is_file() or target.is_dir()):
        return (
            UnreadableSource(
                path=requested, line=None, reason=f'{requested} is neither a file nor a folder'
            ),
        )
    if target.is_file() and target.suffix != '.py':
        return (
            UnreadableSource(path=requested, line=None, reason=f'{requested} is not a Python file'),
        )
    return root.python_files(requested)


def select_outcome(
    item: Path | UnreadableSource, parsed: Mapping[Path, ParseOutcome]
) -> ParseOutcome:
    if isinstance(item, UnreadableSource):
        return item
    return parsed[item]


def load_sources(
    root: ProjectRoot, requested: Iterable[str], loaded: LoadedSources = NOTHING_LOADED
) -> LoadedSources:
    found = tuple(chain.from_iterable(find_requested(root, path) for path in requested))
    files = dict.fromkeys(item for item in found if not isinstance(item, UnreadableSource))
    known = loaded.by_path
    parsed = {
        path: known.get(display_path(root, path)) or load_source(root, path) for path in files
    }
    outcomes = tuple(select_outcome(item, parsed) for item in found)
    modules = tuple(item for item in outcomes if isinstance(item, ParsedModule))
    unreadable = tuple(item for item in outcomes if isinstance(item, UnreadableSource))
    return LoadedSources(modules=modules, unreadable=unreadable)


def stream_modules(root: ProjectRoot) -> Iterator[ParsedModule]:
    outcomes = (load_source(root, path) for path in root.python_files('.'))
    return (item for item in outcomes if isinstance(item, ParsedModule))
