from pathlib import Path

import pytest
from python_agent_tools_core.testing.projects import ProjectBuilder
from python_idioms.services.checker import find_python_files


class TestFindPythonFiles:
    @pytest.fixture
    def project(self, tmp_path: Path) -> ProjectBuilder:
        project = ProjectBuilder(root=tmp_path.joinpath('project'))
        project.write('.git/HEAD')
        project.write('.gitignore', 'generated/\n')
        project.write('src/a.py')
        project.write('src/notes.txt')
        project.write('src/.hidden.py')
        project.write('src/.tools/b.py')
        project.write('src/__pycache__/c.py')
        project.write('src/generated/d.py')
        return project

    def test_hidden_bytecode_and_ignored_files_are_skipped(self, project: ProjectBuilder) -> None:
        source_folder = project.root.joinpath('src')

        assert set(find_python_files(source_folder)) == {source_folder.joinpath('a.py')}

    def test_paths_are_reported_the_way_the_folder_was_given(self) -> None:
        given = Path(__file__).parent.relative_to(Path.cwd(), walk_up=True)

        assert set(find_python_files(given)) == {given.joinpath(Path(__file__).name)}
