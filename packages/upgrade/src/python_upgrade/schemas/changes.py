"""The bundled catalog of what each Python version removed, changed and added."""

from importlib.resources import files

import msgspec

from python_upgrade.core.exception import InvalidChangeCatalogError


class Entry(
    msgspec.Struct, frozen=True, kw_only=True, forbid_unknown_fields=True, omit_defaults=True
):
    pass


class Removal(Entry, frozen=True, kw_only=True):
    look_for: str
    instead: str


class BehaviorChange(Entry, frozen=True, kw_only=True):
    look_for: str
    change: str
    fix: str


class NewIdiom(Entry, frozen=True, kw_only=True):
    name: str
    old: str
    new: str
    ask: str = ''
    ruff: str = ''


class VersionChanges(Entry, frozen=True, kw_only=True):
    removed: tuple[Removal, ...] = ()
    behavior: tuple[BehaviorChange, ...] = ()
    idioms: tuple[NewIdiom, ...] = ()


class ChangeCatalog(Entry, frozen=True, kw_only=True):
    versions: dict[str, VersionChanges]


def load_change_catalog() -> ChangeCatalog | InvalidChangeCatalogError:
    source = files('python_upgrade').joinpath('assets', 'python-changes.yaml').read_bytes()
    try:
        return msgspec.yaml.decode(source, type=ChangeCatalog)
    except msgspec.DecodeError as error:
        return InvalidChangeCatalogError(reason=str(error))
