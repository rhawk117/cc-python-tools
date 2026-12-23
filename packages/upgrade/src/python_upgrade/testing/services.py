"""A stand-in uv program and a package index served from a folder on this machine."""

from contextlib import contextmanager
from dataclasses import dataclass
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from typing import TYPE_CHECKING, override

import msgspec

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path

STAND_IN_UV = """\
#!/bin/sh
printf '%s\\n' "$@" >"{folder}/arguments.txt"
if [ -f "{folder}/lock.toml" ]; then cat "{folder}/lock.toml"; exit 0; fi
echo 'no solution found' >&2
exit 1
"""


@dataclass(slots=True, kw_only=True, frozen=True)
class StandInUv:
    folder: Path

    @property
    def program(self) -> Path:
        return self.folder.joinpath('uv')

    def install(self, lock: str | None = None) -> str:
        self.program.write_text(STAND_IN_UV.format(folder=self.folder), encoding='utf-8')
        self.program.chmod(0o755)
        if lock is not None:
            self.folder.joinpath('lock.toml').write_text(lock, encoding='utf-8')

        return str(self.program)

    def read_arguments(self) -> list[str]:
        return self.folder.joinpath('arguments.txt').read_text('utf-8').splitlines()


@dataclass(slots=True, kw_only=True, frozen=True)
class FolderIndex:
    folder: Path

    def publish(self, name: str, version: str, document: dict[str, object]) -> None:
        target = self.folder.joinpath(name, version, 'json')
        target.parent.mkdir(parents=True)
        target.write_bytes(msgspec.json.encode(document))

    @contextmanager
    def serve(self) -> Generator[str]:
        folder = self.folder

        class FolderHandler(SimpleHTTPRequestHandler):
            @override
            def translate_path(self, path: str) -> str:
                return str(folder.joinpath(path.removeprefix('/')))

        with ThreadingHTTPServer(('127.0.0.1', 0), FolderHandler) as server:
            worker = Thread(target=server.serve_forever)
            worker.start()
            try:
                yield f'http://127.0.0.1:{server.server_port}'
            finally:
                server.shutdown()
                worker.join()
