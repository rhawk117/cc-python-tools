"""Which repository instruction files govern which files in a scan.

In every folder above a scanned file, `CLAUDE.md`, `CLAUDE.local.md`, `AGENTS.md`,
`.claude/CLAUDE.md` and `.claude/AGENTS.md` govern that folder and everything below it.
A `.claude/rules/**/*.md` file governs the files its `paths` match, relative to the
folder holding its `.claude` folder, and that whole folder without `paths` or when its
frontmatter does not parse. `.github/copilot-instructions.md` governs every file, and a
`.github/instructions/*.instructions.md` file the files its `applyTo` globs match. The
tools only map files to instructions; judging code against their prose is the
orchestrator's job.
"""

import re
from dataclasses import dataclass
from itertools import chain
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

import msgspec

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Sequence
    from pathlib import Path

FRONTMATTER_FENCE = '---'
COPILOT_INSTRUCTIONS_PATH = PurePosixPath('.github', 'copilot-instructions.md')
FOLDER_INSTRUCTION_PATHS = (
    PurePosixPath('CLAUDE.md'),
    PurePosixPath('CLAUDE.local.md'),
    PurePosixPath('AGENTS.md'),
    PurePosixPath('.claude', 'CLAUDE.md'),
    PurePosixPath('.claude', 'AGENTS.md'),
)
COMMA_OUTSIDE_BRACES = re.compile(r',(?![^{]*\})')


def expand_braces(pattern: str) -> Iterator[str]:
    head, opening, rest = pattern.partition('{')
    options, closing, tail = rest.partition('}')
    if not (opening and closing):
        yield pattern
        return

    for option in options.split(','):
        yield from expand_braces(f'{head}{option.strip()}{tail}')


def split_globs(patterns: str | Sequence[str]) -> tuple[str, ...]:
    listed = COMMA_OUTSIDE_BRACES.split(patterns) if isinstance(patterns, str) else patterns
    stripped = (pattern.strip().removeprefix('./') for pattern in listed)
    return tuple(chain.from_iterable(map(expand_braces, filter(None, stripped))))


def anchor_rule_glob(pattern: str) -> str:
    folder_pattern = f'{pattern}**' if pattern.endswith('/') else pattern
    if folder_pattern.startswith('/'):
        return folder_pattern.removeprefix('/')

    if '/' in folder_pattern:
        return folder_pattern

    return f'**/{folder_pattern}'


class CopilotFrontmatter(msgspec.Struct, frozen=True, kw_only=True):
    apply_to: str = msgspec.field(name='applyTo', default='')

    @property
    def patterns(self) -> tuple[str, ...]:
        return split_globs(self.apply_to)


class RuleFrontmatter(msgspec.Struct, frozen=True, kw_only=True):
    paths: str | list[str] = ''

    @property
    def patterns(self) -> tuple[str, ...]:
        return tuple(map(anchor_rule_glob, split_globs(self.paths)))


def read_frontmatter_text(instruction_text: str) -> str:
    if not instruction_text.startswith(FRONTMATTER_FENCE):
        return ''

    body = instruction_text.removeprefix(FRONTMATTER_FENCE)
    frontmatter_text, _, _ = body.partition(f'\n{FRONTMATTER_FENCE}')
    return frontmatter_text


def collect_ancestor_folders(scanned_paths: Iterable[str]) -> list[PurePosixPath]:
    folders = chain.from_iterable(PurePosixPath(path).parents for path in scanned_paths)
    return sorted(set(folders))


@dataclass(slots=True, kw_only=True, frozen=True)
class InstructionFile:
    path: PurePosixPath
    folder: PurePosixPath
    apply_globs: tuple[str, ...] = ()
    governs_folder: bool = True

    def governs(self, scanned_path: PurePosixPath) -> bool:
        if not scanned_path.is_relative_to(self.folder):
            return False

        if self.governs_folder:
            return True

        relative_path = scanned_path.relative_to(self.folder)
        return any(map(relative_path.full_match, self.apply_globs))


@dataclass(slots=True, kw_only=True, frozen=True)
class ScopedInstructionSource:
    folder: PurePosixPath
    file_glob: str
    frontmatter_type: type[CopilotFrontmatter | RuleFrontmatter]
    unscoped_governs_folder: bool

    def read_patterns(self, instruction_path: Path) -> tuple[str, ...]:
        frontmatter_text = read_frontmatter_text(instruction_path.read_text('utf-8'))
        try:
            frontmatter = msgspec.yaml.decode(frontmatter_text, type=self.frontmatter_type)
        except msgspec.MsgspecError:
            return ()

        return frontmatter.patterns

    def iter_instruction_files(
        self, root: Path, base_folder: PurePosixPath
    ) -> Iterator[InstructionFile]:
        source_folder = root.joinpath(base_folder, self.folder)
        for instruction_path in sorted(source_folder.rglob(self.file_glob)):
            patterns = self.read_patterns(instruction_path)
            yield InstructionFile(
                path=PurePosixPath(instruction_path.relative_to(root)),
                folder=base_folder,
                apply_globs=patterns,
                governs_folder=not patterns and self.unscoped_governs_folder,
            )


COPILOT_SCOPED_INSTRUCTIONS = ScopedInstructionSource(
    folder=PurePosixPath('.github', 'instructions'),
    file_glob='*.instructions.md',
    frontmatter_type=CopilotFrontmatter,
    unscoped_governs_folder=False,
)
CLAUDE_RULES = ScopedInstructionSource(
    folder=PurePosixPath('.claude', 'rules'),
    file_glob='*.md',
    frontmatter_type=RuleFrontmatter,
    unscoped_governs_folder=True,
)


@dataclass(slots=True, kw_only=True, frozen=True)
class InstructionCatalog:
    root: Path

    def iter_repository_instructions(self) -> Iterator[InstructionFile]:
        if self.root.joinpath(COPILOT_INSTRUCTIONS_PATH).is_file():
            yield InstructionFile(path=COPILOT_INSTRUCTIONS_PATH, folder=PurePosixPath())

        yield from COPILOT_SCOPED_INSTRUCTIONS.iter_instruction_files(self.root, PurePosixPath())

    def iter_folder_instructions(self, folder: PurePosixPath) -> Iterator[InstructionFile]:
        for instruction_name in FOLDER_INSTRUCTION_PATHS:
            instruction_path = folder.joinpath(instruction_name)
            if self.root.joinpath(instruction_path).is_file():
                yield InstructionFile(path=instruction_path, folder=folder)

        yield from CLAUDE_RULES.iter_instruction_files(self.root, folder)

    def map_governed_paths(self, scanned_paths: Sequence[str]) -> dict[str, tuple[str, ...]]:
        folders = collect_ancestor_folders(scanned_paths)
        instruction_files = chain(
            self.iter_repository_instructions(),
            chain.from_iterable(map(self.iter_folder_instructions, folders)),
        )
        governed_paths: dict[str, dict[str, None]] = {}
        for instruction_file in instruction_files:
            governed = governed_paths.setdefault(str(instruction_file.path), {})
            governed.update(
                dict.fromkeys(
                    path for path in scanned_paths if instruction_file.governs(PurePosixPath(path))
                )
            )
        return {path: tuple(governed) for path, governed in governed_paths.items() if governed}
