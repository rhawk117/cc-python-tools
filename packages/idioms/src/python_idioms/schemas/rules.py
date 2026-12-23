"""The rule shape every idiom catalog shares, and the loader that decodes a catalog.

A catalog brings its own categories and matchers. Everything else about a rule reads the
same in all of them.
"""

from typing import TYPE_CHECKING, Literal

import msgspec
import msgspec.yaml

from python_idioms.core.exception import InvalidCatalogError, UnreadableCatalogError

if TYPE_CHECKING:
    from importlib.resources.abc import Traversable

type Severity = Literal['error', 'warning']


class RuleExamples(msgspec.Struct, frozen=True, kw_only=True, forbid_unknown_fields=True):
    match: tuple[str, ...] = ()
    ignore: tuple[str, ...] = ()


class Rule[CategoryT, MatchT](
    msgspec.Struct, frozen=True, kw_only=True, forbid_unknown_fields=True
):
    name: str
    category: CategoryT
    severity: Severity = 'warning'
    intent: str
    write: str
    docs: str = ''
    match: MatchT
    examples: RuleExamples = msgspec.field(default_factory=RuleExamples)


class Catalog[RuleT](msgspec.Struct, frozen=True, kw_only=True, forbid_unknown_fields=True):
    rules: tuple[RuleT, ...]


def load_catalog[RuleT](
    rules_file: Traversable, catalog_type: type[Catalog[RuleT]]
) -> Catalog[RuleT]:
    try:
        return msgspec.yaml.decode(rules_file.read_bytes(), type=catalog_type)
    except msgspec.MsgspecError as error:
        raise InvalidCatalogError(rules_file=rules_file, reason=str(error)) from error
    except OSError as error:
        reason = error.strerror or str(error)
        raise UnreadableCatalogError(rules_file=rules_file, reason=reason) from error
