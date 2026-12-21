"""Finds the suite's Python files: walks from the root, skipping pruned folder names as it
descends, and keeps files whose path relative to the root matches an include pattern.

Explicit targets must exist inside the root; anything else is reported, never skipped.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from test_harness.exception import MissingTargetError, OutsideRootError

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

    from test_harness.config import SuitePaths


def resolve_inside(root: Path, target: Path) -> Path | OutsideRootError:
    resolved = root.joinpath(target).resolve()
    if not resolved.is_relative_to(root):
        return OutsideRootError(target=target, root=root)
    return resolved


@dataclass(slots=True, kw_only=True, frozen=True)
class SuiteFiles:
    root: Path
    paths: SuitePaths

    def iter_files(self, start: Path | None = None) -> Iterator[Path]:
        for folder, folder_names, file_names in (start or self.root).walk():
            folder_names[:] = [name for name in folder_names if name not in self.paths.prune]
            candidates = (folder.joinpath(name) for name in file_names)
            yield from filter(self.includes, candidates)

    def includes(self, path: Path) -> bool:
        return path.suffix == '.py' and self.paths.matches(path.relative_to(self.root))

    def resolve_targets(
        self, targets: Sequence[Path]
    ) -> list[Path] | MissingTargetError | OutsideRootError:
        resolved = [resolve_inside(self.root, target) for target in targets]
        if outside := next((item for item in resolved if isinstance(item, OutsideRootError)), None):
            return outside
        inside = [item for item in resolved if isinstance(item, Path)]
        if missing := [path for path in inside if not path.exists()]:
            return MissingTargetError(targets=missing)
        return self.collect(inside or [self.root])

    def collect(self, targets: Sequence[Path]) -> list[Path]:
        files = {target for target in targets if target.is_file()}
        walked = {path for target in targets if target.is_dir() for path in self.iter_files(target)}
        return sorted(files | walked)
