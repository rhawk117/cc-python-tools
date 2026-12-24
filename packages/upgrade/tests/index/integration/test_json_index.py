"""Releases read from a package index served on this machine."""

from typing import TYPE_CHECKING

import pytest
from python_upgrade.adapters.index import JsonIndex
from python_upgrade.core.exception import UnreachableIndexError
from python_upgrade.schemas.releases import Pin, Release
from python_upgrade.testing.services import FolderIndex

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from python_upgrade.core.interfaces import ReleaseIndex


class TestFetchReleases:
    cffi = Pin(name='cffi', version='2.1.1')

    @pytest.fixture
    def index(self, tmp_path: Path) -> Iterator[ReleaseIndex]:
        folder_index = FolderIndex(folder=tmp_path)
        folder_index.publish(
            'cffi',
            '2.1.1',
            {
                'info': {
                    'requires_python': '>=3.10',
                    'classifiers': [
                        'Programming Language :: Python :: 3',
                        'Programming Language :: Python :: Free Threading :: 2 - Beta',
                    ],
                },
                'urls': [
                    {'filename': 'cffi-2.1.1.tar.gz', 'yanked': False},
                    {'filename': 'cffi-2.1.1-py3-none-any.whl', 'yanked': True},
                ],
            },
        )
        folder_index.publish('broken', '1.0', {'unexpected': True})
        with folder_index.serve() as url:
            yield JsonIndex(url=url)

    def test_a_release_keeps_its_limits_files_and_free_threading(self, index: ReleaseIndex) -> None:
        (release,) = index.fetch_releases([self.cffi])
        assert release == Release(
            name='cffi',
            version='2.1.1',
            requires_python='>=3.10',
            filenames=('cffi-2.1.1.tar.gz',),
            free_threading='2 - Beta',
        )

    def test_missing_and_private_releases_are_not_indexed(self, index: ReleaseIndex) -> None:
        pins = [
            Pin(name='absent', version='1.0'),
            Pin(name='cffi', version='2.1.1', is_public=False),
        ]
        assert {release.is_indexed for release in index.fetch_releases(pins)} == {False}

    def test_an_answer_of_another_shape_is_an_error(self, index: ReleaseIndex) -> None:
        with pytest.raises(UnreachableIndexError):
            index.fetch_releases([Pin(name='broken', version='1.0')])
