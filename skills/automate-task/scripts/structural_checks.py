"""Static checks of a script's source against the automate-task structural contract.

check_script.py imports this module by name from the folder it is started in. The checks
parse the source and never run it.
"""

import ast
import re
from dataclasses import dataclass
from enum import StrEnum, auto
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

PEP723_BLOCK = re.compile(r'^# /// script$\n(?P<body>(?:^#.*$\n)*?)^# ///$', re.MULTILINE)
MAIN_GUARD = re.compile(
    r"""^if __name__ == ["']__main__["']:\s*\n\s+raise SystemExit\(main\(\)\)""", re.MULTILINE
)
CLI_MODULES = frozenset({'argparse', 'click', 'typer'})
CONCURRENCY_MODULES = frozenset({'asyncio', 'concurrent.futures', 'multiprocessing', 'threading'})
SUBPROCESS_CALLS = frozenset({
    'subprocess.run',
    'subprocess.check_output',
    'subprocess.check_call',
    'subprocess.call',
})


class Status(StrEnum):
    PASS = auto()
    FAIL = auto()
    ERROR = auto()
    WARN = auto()
    SKIP = auto()


@dataclass(slots=True, kw_only=True, frozen=True)
class Finding:
    check: str
    status: Status
    detail: str

    @property
    def line(self) -> str:
        return f'{self.status.upper()} {self.check}: {self.detail}'


@dataclass(slots=True, kw_only=True, frozen=True)
class Judgement:
    check: str
    ok: bool
    ok_detail: str
    fail_detail: str

    @property
    def finding(self) -> Finding:
        return Finding(
            check=self.check,
            status=Status.PASS if self.ok else Status.FAIL,
            detail=self.ok_detail if self.ok else self.fail_detail,
        )


@dataclass(slots=True, kw_only=True, frozen=True)
class ScriptSource:
    path: Path
    text: str
    tree: ast.Module

    @property
    def imported_modules(self) -> frozenset[str]:
        return frozenset(iter_imported_modules(self.tree))

    @property
    def import_aliases(self) -> dict[str, str]:
        return dict(
            binding for node in ast.walk(self.tree) for binding in iter_import_bindings(node)
        )

    @property
    def string_constants(self) -> frozenset[str]:
        return frozenset(
            node.value
            for node in ast.walk(self.tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
        )


type Check = Callable[[ScriptSource], Finding]


def iter_import_targets(node: ast.AST) -> Iterator[str]:
    if isinstance(node, ast.Import):
        yield from (alias.name for alias in node.names)

    if isinstance(node, ast.ImportFrom) and node.module:
        yield node.module
        yield from (f'{node.module}.{alias.name}' for alias in node.names)


def iter_dotted_prefixes(name: str) -> Iterator[str]:
    parts = name.split('.')
    return ('.'.join(parts[:end]) for end in range(1, len(parts) + 1))


def iter_imported_modules(tree: ast.Module) -> Iterator[str]:
    for node in ast.walk(tree):
        for target in iter_import_targets(node):
            yield from iter_dotted_prefixes(target)


def bind_import(alias: ast.alias) -> tuple[str, str]:
    top = alias.name.partition('.')[0]
    return (alias.asname, alias.name) if alias.asname else (top, top)


def iter_import_bindings(node: ast.AST) -> Iterator[tuple[str, str]]:
    if isinstance(node, ast.Import):
        yield from map(bind_import, node.names)

    if isinstance(node, ast.ImportFrom) and node.module:
        for alias in node.names:
            yield alias.asname or alias.name, f'{node.module}.{alias.name}'


def iter_calls(tree: ast.Module) -> Iterator[ast.Call]:
    return (node for node in ast.walk(tree) if isinstance(node, ast.Call))


def dotted_name(node: ast.expr) -> str | None:
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value

    if not isinstance(node, ast.Name):
        return None

    return '.'.join([node.id, *reversed(parts)])


def resolve_callee(call: ast.Call, aliases: dict[str, str]) -> str:
    name = dotted_name(call.func)
    if name is None:
        return ''

    head, _, rest = name.partition('.')
    resolved = aliases.get(head, head)
    return f'{resolved}.{rest}' if rest else resolved


def iter_resolved_calls(source: ScriptSource) -> Iterator[tuple[ast.Call, str]]:
    aliases = source.import_aliases
    return ((call, resolve_callee(call, aliases)) for call in iter_calls(source.tree))


def check_inline_metadata(source: ScriptSource) -> Finding:
    block = PEP723_BLOCK.search(source.text)
    return Judgement(
        check='pep723',
        ok=bool(block) and 'requires-python' in block.group('body'),
        ok_detail='inline metadata with requires-python',
        fail_detail="add a '# /// script' block declaring requires-python and dependencies",
    ).finding


def check_cli(source: ScriptSource) -> Finding:
    found = CLI_MODULES & source.imported_modules
    return Judgement(
        check='cli',
        ok=bool(found),
        ok_detail=f'uses {", ".join(sorted(found))}',
        fail_detail='no argparse/click/typer import',
    ).finding


def check_dry_run(source: ScriptSource) -> Finding:
    return Judgement(
        check='dry-run',
        ok='--dry-run' in source.string_constants,
        ok_detail='--dry-run flag declared',
        fail_detail='declare a --dry-run flag',
    ).finding


def check_logging(source: ScriptSource) -> Finding:
    return Judgement(
        check='logging',
        ok=any(callee == 'logging.getLogger' for _, callee in iter_resolved_calls(source)),
        ok_detail='module logger via logging.getLogger',
        fail_detail='create logger = logging.getLogger(__name__)',
    ).finding


def check_main_exit_code(source: ScriptSource) -> Finding:
    main = next(
        (
            node
            for node in source.tree.body
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name == 'main'
        ),
        None,
    )
    returns_int = main is not None and ast.unparse(main.returns or ast.Constant(None)) == 'int'
    return Judgement(
        check='main',
        ok=returns_int and bool(MAIN_GUARD.search(source.text)),
        ok_detail='main() -> int behind raise SystemExit(main())',
        fail_detail='define main(argv) -> int and end with raise SystemExit(main())',
    ).finding


def check_workers_flag(source: ScriptSource) -> Finding:
    concurrent = CONCURRENCY_MODULES & source.imported_modules
    if not concurrent:
        return Finding(check='workers', status=Status.SKIP, detail='script is sequential')

    return Judgement(
        check='workers',
        ok='--workers' in source.string_constants,
        ok_detail=f'--workers exposed for {", ".join(sorted(concurrent))}',
        fail_detail='concurrent script must expose --workers with the mapped default',
    ).finding


def has_true_keyword(call: ast.Call, name: str) -> bool:
    return any(
        keyword.arg == name
        and isinstance(keyword.value, ast.Constant)
        and keyword.value.value is True
        for keyword in call.keywords
    )


def check_no_shell(source: ScriptSource) -> Finding:
    offending = [call.lineno for call in iter_calls(source.tree) if has_true_keyword(call, 'shell')]
    return Judgement(
        check='no-shell',
        ok=not offending,
        ok_detail='no shell=True',
        fail_detail=f'shell=True on lines {offending}',
    ).finding


def check_subprocess_timeouts(source: ScriptSource) -> Finding:
    missing = [
        call.lineno
        for call, callee in iter_resolved_calls(source)
        if callee in SUBPROCESS_CALLS and all(keyword.arg != 'timeout' for keyword in call.keywords)
    ]
    return Judgement(
        check='subprocess-timeout',
        ok=not missing,
        ok_detail='every subprocess call has a timeout',
        fail_detail=f'add timeout= on lines {missing}',
    ).finding


STRUCTURAL_CHECKS: tuple[Check, ...] = (
    check_inline_metadata,
    check_cli,
    check_dry_run,
    check_logging,
    check_main_exit_code,
    check_workers_flag,
    check_no_shell,
    check_subprocess_timeouts,
)
