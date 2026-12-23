"""The design catalog: its categories, its pattern matcher and the bundled rules file."""

import string
from enum import StrEnum, auto
from importlib.resources import files
from typing import TYPE_CHECKING

import msgspec

from python_idioms.schemas.rules import Catalog, Rule

if TYPE_CHECKING:
    from importlib.resources.abc import Traversable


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


class PatternMatch(
    msgspec.Struct,
    frozen=True,
    kw_only=True,
    forbid_unknown_fields=True,
    tag_field='matcher',
    tag='pattern',
):
    patterns: tuple[str, ...]


type IdiomRule = Rule[Category, PatternMatch]
type IdiomCatalog = Catalog[IdiomRule]


def get_bundled_rules_file() -> Traversable:
    return files('python_idioms').joinpath('assets', 'idioms.yaml')
