"""The idiom catalog as decoded from YAML."""

import string
from enum import StrEnum, auto
from typing import TYPE_CHECKING

import msgspec
import msgspec.yaml

from python_idioms.errors import InvalidCatalogError

if TYPE_CHECKING:
    from pathlib import Path


class Category(StrEnum):
    SLICING = auto()
    ITERATION = auto()
    COLLECTIONS = auto()
    TEXT = auto()
    NUMBERS = auto()
    PATHS = auto()
    VALUES = auto()
    CLASSES = auto()
    TYPING = auto()
    PROGRAM = auto()
    ERRORS = auto()
    CONCURRENCY = auto()
    LOGGING = auto()
    SECURITY = auto()

    @property
    def heading(self) -> str:
        return string.capwords(self)


class RuleExamples(msgspec.Struct, frozen=True, kw_only=True):
    match: list[str] = msgspec.field(default_factory=list)
    ignore: list[str] = msgspec.field(default_factory=list)


class IdiomRule(msgspec.Struct, frozen=True, kw_only=True):
    name: str
    category: Category
    intent: str
    write: str
    docs: str
    patterns: list[str] = msgspec.field(default_factory=list)
    examples: RuleExamples = msgspec.field(default_factory=RuleExamples)


class IdiomCatalog(msgspec.Struct, frozen=True, kw_only=True):
    rules: list[IdiomRule]


def load_catalog(rules_path: Path) -> IdiomCatalog:
    try:
        catalog = msgspec.yaml.decode(rules_path.read_bytes(), type=IdiomCatalog)
    except msgspec.MsgspecError as error:
        raise InvalidCatalogError(path=rules_path, reason=str(error)) from error

    return catalog
