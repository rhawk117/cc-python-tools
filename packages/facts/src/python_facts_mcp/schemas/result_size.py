"""The detail levels, options and envelope of a JSON result kept within a token budget."""

from dataclasses import dataclass, field
from enum import StrEnum, auto

from pydantic import BaseModel, JsonValue, SerializeAsAny

DEFAULT_BUDGET = 4000
MINIMUM_BUDGET = 256

AnyModel = SerializeAsAny[BaseModel]


class Detail(StrEnum):
    FULL = auto()
    SUMMARY = auto()
    COUNTS = auto()


@dataclass(slots=True, kw_only=True, frozen=True)
class OutputOptions:
    detail: Detail = Detail.SUMMARY
    budget: int = DEFAULT_BUDGET
    workspace: JsonValue = field(default_factory=dict)


@dataclass(slots=True, kw_only=True, frozen=True)
class DetailView:
    result: BaseModel
    truncated: bool = False


@dataclass(slots=True, kw_only=True, frozen=True)
class SummaryLimits:
    modules: int = 20
    symbols: int = 20
    left_out: int = 20


class ResponseEnvelope(BaseModel, frozen=True):
    detail: Detail
    budget: int
    tokens: int
    truncated: bool
    degraded: bool
    result: AnyModel
    workspace: JsonValue
