from typing import TYPE_CHECKING

from test_harness.config import ProjectConfig
from worker_orchestration.suites.audit import SuiteAuditor
from worker_orchestration.workspace.scope import PythonScope

if TYPE_CHECKING:
    from worker_orchestration.workspace.repository import GitWorkspace


class TestSuiteAuditInstructions:
    def test_the_audit_records_which_instruction_files_govern_its_scope(
        self, workspace: GitWorkspace
    ) -> None:
        python_scope = PythonScope(workspace=workspace, project=ProjectConfig())
        python_files = python_scope.resolve_scope([], None)
        assert isinstance(python_files, list)
        auditor = SuiteAuditor(workspace=workspace, python_scope=python_scope)
        record = auditor.scan_files(python_files)
        assert set(record.instruction_files['src/demo/AGENTS.md']) == {
            'src/demo/__init__.py',
            'src/demo/urls.py',
        }
