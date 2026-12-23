# python-agent-tools-core

The shared package for code the workspace's tools reuse: Python version types, `requires-python` resolution, uv and tool detection, the project root and the walk over a project's files.

`ProjectRoot` (`services/project_root.py`) keeps paths inside the project and lists its Python files (`python_files`) and every `pyproject.toml` (`collect_pyproject_paths`). `get_ignore_file_rules` returns the ignore rules in effect for the entries of one folder, the root by default. `ProjectWalker` (`services/gitignore.py`) finds those files: it skips what the project's `.gitignore` files ignore, up to the top of its git repository. Its `default_patterns` (`.*/` and `__pycache__/`) apply first, so a `.gitignore` can bring one back with `!`.

```python
walker = ProjectWalker(root=root, default_patterns=('.*/', 'vendor/'))
files = walker.iter_files(root.joinpath('src'))
```
