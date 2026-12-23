"""Test support for the fault-finding engine: throwaway git repositories built with pygit2."""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Self

import pygit2

from test_harness.adapters.repository import GitRepository

if TYPE_CHECKING:
    from pathlib import Path


@dataclass(slots=True, kw_only=True, frozen=True)
class SampleRepository:
    root: Path
    repository: pygit2.Repository

    @classmethod
    def create(cls, root: Path) -> Self:
        return cls(root=root, repository=pygit2.init_repository(str(root), initial_head='main'))

    @property
    def git(self) -> GitRepository:
        return GitRepository(repository=self.repository)

    def write_files(self, files: dict[str, str]) -> None:
        for relative, text in files.items():
            target = self.root.joinpath(relative)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding='utf-8')

    def lose_content(self, relative: str) -> None:
        digest = str(self.repository.revparse_single(f'HEAD:{relative}').id)
        objects = self.root.joinpath('.git', 'objects')
        objects.joinpath(digest[:2], digest[2:]).unlink()

    def commit_bytes(self, message: str, relative: str, content: bytes) -> str:
        self.root.joinpath(relative).write_bytes(content)
        return self.commit_files(message, {})

    def commit_files(self, message: str, files: dict[str, str]) -> str:
        self.write_files(files)
        self.repository.index.add_all()
        self.repository.index.write()
        author = pygit2.Signature('test-harness', 'test-harness@example.invalid')
        parents = [] if self.repository.head_is_unborn else [self.repository.head.target]
        tree = self.repository.index.write_tree()
        return str(self.repository.create_commit('HEAD', author, author, message, tree, parents))
