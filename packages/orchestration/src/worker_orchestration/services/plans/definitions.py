"""Compares the top-level definitions of two surveys, so a plan can show it only moved code.

A definition is a top-level statement that is not an import or the module docstring. Its digest
hashes the syntax tree without positions, so formatting and comments do not count. A definition
is matched by path and name first, then by name and digest at another path, then by a name that
exactly one unmatched definition has on each side.
"""

import ast
from collections import Counter, defaultdict, deque
from collections.abc import Sequence
from dataclasses import dataclass
from hashlib import sha256
from itertools import chain
from operator import attrgetter
from typing import TYPE_CHECKING

from worker_orchestration.schemas.base import FrozenStruct
from worker_orchestration.schemas.baseline import Definition, DefinitionSurvey

if TYPE_CHECKING:
    from collections.abc import Callable, Hashable, Iterable, Iterator
    from pathlib import Path


class DefinitionPair(FrozenStruct, frozen=True):
    before: Definition
    after: Definition


class DefinitionReport(FrozenStruct, frozen=True):
    moved: Sequence[DefinitionPair]
    changed: Sequence[DefinitionPair]
    gone: Sequence[Definition]
    new: Sequence[Definition]
    unparsed: Sequence[str]

    @property
    def only_moved(self) -> bool:
        return not any((self.changed, self.gone, self.new, self.unparsed))


def iter_target_names(target: ast.expr) -> Iterator[str]:
    if isinstance(target, ast.Tuple | ast.List):
        return chain.from_iterable(map(iter_target_names, target.elts))

    if isinstance(target, ast.Starred):
        return iter_target_names(target.value)

    return iter((ast.unparse(target),))


def name_statement(statement: ast.stmt) -> str:
    if isinstance(statement, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
        return statement.name

    if isinstance(statement, ast.Assign):
        return ','.join(chain.from_iterable(map(iter_target_names, statement.targets)))

    if isinstance(statement, ast.AnnAssign | ast.AugAssign):
        return ','.join(iter_target_names(statement.target))

    if isinstance(statement, ast.TypeAlias):
        return ','.join(iter_target_names(statement.name))

    return type(statement).__name__.lower()


def create_definition(path: str, statement: ast.stmt) -> Definition:
    digest = sha256(ast.dump(statement).encode()).hexdigest()
    return Definition(path=path, name=name_statement(statement), digest=digest)


def iter_definitions(path: str, module: ast.Module) -> Iterator[Definition]:
    statements = iter(module.body)
    if ast.get_docstring(module) is not None:
        next(statements)

    return (
        create_definition(path, statement)
        for statement in statements
        if not isinstance(statement, ast.Import | ast.ImportFrom)
    )


def survey_definitions(root: Path, paths: Iterable[Path]) -> DefinitionSurvey:
    definitions: list[Definition] = []
    unparsed: list[str] = []
    for path in paths:
        source_path = root.joinpath(path)
        relative_path = source_path.relative_to(root).as_posix()
        try:
            module = ast.parse(source_path.read_bytes())
        except SyntaxError:
            unparsed.append(relative_path)
            continue

        definitions.extend(iter_definitions(relative_path, module))

    return DefinitionSurvey(definitions=definitions, unparsed=unparsed)


@dataclass(slots=True, kw_only=True, frozen=True)
class DefinitionMatch:
    pairs: Sequence[DefinitionPair]
    gone: Sequence[Definition]
    new: Sequence[Definition]


def match_definitions(
    before: Iterable[Definition],
    after: Iterable[Definition],
    get_key: Callable[[Definition], Hashable],
) -> DefinitionMatch:
    waiting: defaultdict[Hashable, deque[Definition]] = defaultdict(deque)
    for definition in after:
        waiting[get_key(definition)].append(definition)

    pairs: list[DefinitionPair] = []
    gone: list[Definition] = []
    for definition in before:
        if candidates := waiting[get_key(definition)]:
            pairs.append(DefinitionPair(before=definition, after=candidates.popleft()))
            continue

        gone.append(definition)

    new = list(chain.from_iterable(waiting.values()))
    return DefinitionMatch(pairs=pairs, gone=gone, new=new)


def find_single_names(definitions: Iterable[Definition]) -> set[str]:
    name_counts = Counter(map(attrgetter('name'), definitions))
    return {name for name, count in name_counts.items() if count == 1}


def is_changed(pair: DefinitionPair) -> bool:
    return pair.before.digest != pair.after.digest


def compare_definitions(before: DefinitionSurvey, after: DefinitionSurvey) -> DefinitionReport:
    in_place = match_definitions(before.definitions, after.definitions, attrgetter('path', 'name'))
    moved = match_definitions(in_place.gone, in_place.new, attrgetter('name', 'digest'))
    single_names = find_single_names(moved.gone) & find_single_names(moved.new)
    renewed = match_definitions(
        (definition for definition in moved.gone if definition.name in single_names),
        (definition for definition in moved.new if definition.name in single_names),
        attrgetter('name'),
    )
    return DefinitionReport(
        moved=moved.pairs,
        changed=list(chain(filter(is_changed, in_place.pairs), renewed.pairs)),
        gone=[definition for definition in moved.gone if definition.name not in single_names],
        new=[definition for definition in moved.new if definition.name not in single_names],
        unparsed=sorted({*before.unparsed, *after.unparsed}),
    )
