import asyncio
import tomllib
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest
from hypothesis import given
from hypothesis import strategies as st

if TYPE_CHECKING:
    from pathlib import Path


@dataclass(slots=True, kw_only=True, frozen=True)
class DirectoryListCase:
    section: str
    key: str


@pytest.fixture(scope='module')
def ty_config(pytestconfig: pytest.Config) -> dict[str, dict[str, list[str]]]:
    with pytestconfig.rootpath.joinpath('ty.toml').open('rb') as fd:
        return tomllib.load(fd)


async def list_tracked_files(root: Path, directory: str) -> list[str]:
    process = await asyncio.create_subprocess_exec(
        'git',
        'ls-files',
        '--',
        directory,
        cwd=root,
        stdout=asyncio.subprocess.PIPE,
    )
    stdout, _ = await process.communicate()
    return stdout.decode().splitlines()


def tracked_files(root: Path, directory: str) -> list[str]:
    return asyncio.run(list_tracked_files(root, directory))


class TestTyDirectories:
    directory_lists = st.sampled_from((
        DirectoryListCase(section='environment', key='root'),
        DirectoryListCase(section='src', key='include'),
    ))

    @pytest.mark.integration
    @given(case=directory_lists)
    def test_ty_directories_have_tracked_files(
        self,
        pytestconfig: pytest.Config,
        ty_config: dict[str, dict[str, list[str]]],
        *,
        case: DirectoryListCase,
    ) -> None:
        untracked = {
            directory
            for directory in ty_config[case.section][case.key]
            if not tracked_files(pytestconfig.rootpath, directory)
        }
        assert not untracked, (
            f'ty.toml [{case.section}].{case.key} names {untracked}, which have no file '
            'tracked by git; an empty directory is missing from a fresh clone and breaks ty check'
        )
