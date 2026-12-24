# python-upgrade

The `python-upgrade` command behind the plugin's `upgrade-python` skill. Every command takes the target as a minor version, such as `3.15`, and none of them changes a file.

- `packages` resolves the project's dependencies for the target with uv, then checks each release's own `requires-python` and wheels on PyPI, because uv ignores upper limits on the Python version. It also says which packages have wheels for the free-threaded build. When a package blocks the target it names the highest version every package allows.
- `settings` lists every line of the project that states a Python version and marks the ones behind the target.
- `changes` prints what the versions between `--since` and the target removed, changed and added, from `src/python_upgrade/assets/python-changes.yaml`, and names the versions that file does not cover yet.
