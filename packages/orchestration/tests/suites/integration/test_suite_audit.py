from typing import TYPE_CHECKING

import pytest
from test_harness.schemas.config import ProjectConfig
from worker_orchestration.suites.audit import SuiteAuditor
from worker_orchestration.workspace.scope import PythonScope

if TYPE_CHECKING:
    from worker_orchestration.workspace.repository import GitWorkspace


class TestSuiteAuditInstructions:
    @pytest.fixture
    def python_scope(self, workspace: GitWorkspace) -> PythonScope:
        return PythonScope(workspace=workspace, project=ProjectConfig())

    @pytest.fixture
    def auditor(self, workspace: GitWorkspace, python_scope: PythonScope) -> SuiteAuditor:
        return SuiteAuditor(workspace=workspace, python_scope=python_scope)

    def test_the_audit_records_which_instruction_files_govern_its_scope(
        self, python_scope: PythonScope, auditor: SuiteAuditor
    ) -> None:
        python_files = python_scope.resolve_scope([], None)
        assert isinstance(python_files, list)
        record = auditor.scan_files(python_files)
        assert set(record.instruction_files['src/demo/AGENTS.md']) == {
            'src/demo/__init__.py',
            'src/demo/urls.py',
        }
