"""The msgspec struct configuration every decoded document in this package shares."""

import msgspec


class FrozenStruct(msgspec.Struct, frozen=True, kw_only=True, forbid_unknown_fields=True):
    pass
