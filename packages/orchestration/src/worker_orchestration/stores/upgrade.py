"""Loads and saves the documents of one upgrade run: state, mutation results, questions."""

import shutil
from dataclasses import dataclass
from typing import TYPE_CHECKING

from worker_orchestration.core.exception import MissingDocumentError
from worker_orchestration.schemas.upgrade import MeasuredSuite, UpgradeState
from worker_orchestration.stores.state import decode_document

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from worker_orchestration.core.exception import OrchestrationError
    from worker_orchestration.stores.state import MeasureName, StateFolder

STATE_NAME = 'upgrade.json'
QUESTION_FOLDER = 'readers'
RUN_DOCUMENTS = ('upgrade.json', 'audit.json', 'before.json', 'after.json')


@dataclass(slots=True, kw_only=True, frozen=True)
class UpgradeStore:
    state_folder: StateFolder

    def load_state(self) -> UpgradeState | OrchestrationError:
        path = self.state_folder.locate_document(STATE_NAME)
        return decode_document(path, UpgradeState, 'suite-audit preflight')

    def save_state(self, state: UpgradeState) -> None:
        self.state_folder.write_document(state, STATE_NAME)

    def load_measures(self, name: MeasureName) -> MeasuredSuite | OrchestrationError:
        path = self.state_folder.locate_document(name)
        measured = decode_document(path, MeasuredSuite, 'suite-audit measure')
        if isinstance(measured, MissingDocumentError):
            return MeasuredSuite()

        return measured

    def save_measures(self, measured: MeasuredSuite, name: MeasureName) -> None:
        self.state_folder.write_document(measured, name)

    @property
    def question_folder(self) -> Path:
        return self.state_folder.path.joinpath(QUESTION_FOLDER)

    def locate_question(self, number: int) -> Path:
        return self.question_folder.joinpath(f'{number:03}.md')

    def save_questions(self, questions: Mapping[int, str]) -> None:
        self.state_folder.create()
        self.question_folder.mkdir(exist_ok=True)
        for number, question in questions.items():
            self.locate_question(number).write_text(question, 'utf-8')

    def clear_run(self) -> None:
        shutil.rmtree(self.question_folder, ignore_errors=True)
        for name in RUN_DOCUMENTS:
            self.state_folder.path.joinpath(name).unlink(missing_ok=True)
