"""Read releases from the JSON API of the public package index."""

import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from http import HTTPStatus
from typing import TYPE_CHECKING
from urllib.error import HTTPError

import msgspec

from python_upgrade.core.exception import UnreachableIndexError
from python_upgrade.schemas.releases import Release

if TYPE_CHECKING:
    from collections.abc import Iterable

    from python_upgrade.schemas.releases import Pin

FREE_THREADING_CLASSIFIER = 'Programming Language :: Python :: Free Threading'


class ReleaseInfo(msgspec.Struct, frozen=True, kw_only=True):
    requires_python: str | None = None
    classifiers: tuple[str, ...] = ()

    @property
    def free_threading(self) -> str:
        declared = (
            classifier.rpartition(' :: ')[2]
            for classifier in self.classifiers
            if classifier.startswith(FREE_THREADING_CLASSIFIER)
        )
        return next(declared, '')


class ReleaseFile(msgspec.Struct, frozen=True, kw_only=True):
    filename: str
    yanked: bool = False


class ReleaseDocument(msgspec.Struct, frozen=True, kw_only=True):
    info: ReleaseInfo
    urls: tuple[ReleaseFile, ...] = ()


@dataclass(slots=True, kw_only=True, frozen=True)
class JsonIndex:
    url: str = 'https://pypi.org/pypi'
    timeout_seconds: float = 30.0
    workers: int = 8

    def read_document(self, pin: Pin) -> ReleaseDocument | None:
        address = f'{self.url}/{pin.name}/{pin.version}/json'
        opener = urllib.request.build_opener()
        try:
            with opener.open(address, timeout=self.timeout_seconds) as response:
                return msgspec.json.decode(response.read(), type=ReleaseDocument)
        except HTTPError as error:
            error.close()
            if error.code == HTTPStatus.NOT_FOUND:
                return None

            raise UnreachableIndexError(address=address, reason=str(error)) from error
        except (OSError, msgspec.DecodeError) as error:
            raise UnreachableIndexError(address=address, reason=str(error)) from error

    def fetch_release(self, pin: Pin) -> Release:
        document = self.read_document(pin) if pin.is_public else None
        if document is None:
            return Release(name=pin.name, version=pin.version, is_indexed=False)

        return Release(
            name=pin.name,
            version=pin.version,
            requires_python=document.info.requires_python or '',
            filenames=tuple(file.filename for file in document.urls if not file.yanked),
            free_threading=document.info.free_threading,
        )

    def fetch_releases(self, pins: Iterable[Pin]) -> list[Release]:
        with ThreadPoolExecutor(max_workers=self.workers) as pool:
            return list(pool.map(self.fetch_release, pins))
