"""The repository-local folder where the tools keep findings, plans and baselines.

It sits at `.python-agent-tools/` in the repository root and ignores itself through its
own .gitignore, so it never shows in git status and needs no entry in the repository's
ignore file. JSON documents are for the tools; the plan is YAML because agents edit it.
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, Self

import msgspec

from worker_orchestration.core.exception import InvalidDocumentError, MissingDocumentError

if TYPE_CHECKING:
    from pathlib import Path

STATE_FOLDER_NAME = '.python-agent-tools'
type RecordName = Literal['findings.json', 'audit.json']
type MeasureName = Literal['before.json', 'after.json']
type DocumentName = RecordName | MeasureName | Literal['plan.yaml', 'baseline.json', 'upgrade.json']


def decode_by_suffix[T](content: bytes, suffix: str, document_type: type[T]) -> T:
    if suffix == '.yaml':
        return msgspec.yaml.decode(content, type=document_type)

    return msgspec.json.decode(content, type=document_type)


def encode_by_suffix(document: msgspec.Struct, suffix: str) -> bytes:
    if suffix == '.yaml':
        return msgspec.yaml.encode(document)

    return msgspec.json.format(msgspec.json.encode(document), indent=2)


def decode_document[T](
    path: Path, document_type: type[T], producer: str
) -> T | MissingDocumentError | InvalidDocumentError:
    if not path.is_file():
        return MissingDocumentError(path=path, producer=producer)

    content = path.read_bytes()
    try:
        return decode_by_suffix(content, path.suffix, document_type)
    except msgspec.MsgspecError as error:
        return InvalidDocumentError(path=path, reason=str(error))


@dataclass(slots=True, kw_only=True, frozen=True)
class StateFolder:
    path: Path

    @classmethod
    def inside(cls, root: Path) -> Self:
        return cls(path=root.joinpath(STATE_FOLDER_NAME))

    def locate_document(self, name: DocumentName) -> Path:
        return self.path.joinpath(name)

    def create(self) -> Path:
        self.path.mkdir(parents=True, exist_ok=True)
        ignore_file = self.path.joinpath('.gitignore')
        if not ignore_file.is_file():
            ignore_file.write_text('*\n', 'utf-8')

        return self.path

    def write_document(self, document: msgspec.Struct, name: DocumentName) -> Path:
        self.create()
        target = self.locate_document(name)
        target.write_bytes(encode_by_suffix(document, target.suffix))
        return target
