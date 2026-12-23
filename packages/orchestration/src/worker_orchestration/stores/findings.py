"""Where a findings record lives in the state folder, and which command first writes it.

Convention findings and suite-audit candidates share the record format, each in its own
document, so one store type loads and saves both.
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Self

from worker_orchestration.schemas.findings import FindingsRecord
from worker_orchestration.stores.state import decode_document

if TYPE_CHECKING:
    from pathlib import Path

    from worker_orchestration.core.exception import OrchestrationError
    from worker_orchestration.stores.state import RecordName, StateFolder


@dataclass(slots=True, kw_only=True, frozen=True)
class FindingsStore:
    state_folder: StateFolder
    record_name: RecordName
    producer: str

    @classmethod
    def for_conventions(cls, state_folder: StateFolder) -> Self:
        return cls(
            state_folder=state_folder,
            record_name='findings.json',
            producer='conventions scan',
        )

    @classmethod
    def for_suite_audit(cls, state_folder: StateFolder) -> Self:
        return cls(
            state_folder=state_folder,
            record_name='audit.json',
            producer='suite-audit scan',
        )

    def load_record(self) -> FindingsRecord | OrchestrationError:
        record_path = self.state_folder.locate_document(self.record_name)
        return decode_document(record_path, FindingsRecord, self.producer)

    def save_record(self, record: FindingsRecord) -> Path:
        return self.state_folder.write_document(record, self.record_name)
