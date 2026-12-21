"""The msgspec struct configuration every document this package reads or writes shares."""

import msgspec


class FrozenStruct(
    msgspec.Struct,
    frozen=True,
    kw_only=True,
    forbid_unknown_fields=True,
    omit_defaults=True,
):
    pass
