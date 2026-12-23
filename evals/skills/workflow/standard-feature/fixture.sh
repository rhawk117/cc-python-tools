#!/usr/bin/env bash
set -euo pipefail

mkdir -p src/uploads tests
cat >pyproject.toml <<'EOF'
[project]
name = "uploads"
version = "0.1.0"
requires-python = ">=3.14"

[build-system]
requires = ["uv_build"]
build-backend = "uv_build"

[dependency-groups]
dev = ["hypothesis", "pytest", "ruff", "ty"]

[tool.ruff.format]
quote-style = "single"
EOF

cat >.gitignore <<'EOF'
.venv/
__pycache__/
.hypothesis/
.pytest_cache/
.ruff_cache/
/.claude/worktrees/
EOF

cat >src/uploads/__init__.py <<'EOF'
"""The uploads package."""
EOF

cat >src/uploads/client.py <<'EOF'
"""The boundary to the upload server."""

from typing import Protocol, runtime_checkable


class UploadFailedError(Exception):
    def __init__(self, *, filename: str) -> None:
        self.filename = filename
        super().__init__(f'{filename} was not stored')


@runtime_checkable
class UploadClient(Protocol):
    def send(self, filename: str) -> None: ...
EOF

cat >src/uploads/service.py <<'EOF'
"""Send a batch of files."""

from collections.abc import Iterable
from dataclasses import dataclass

from uploads.client import UploadClient


@dataclass(slots=True, kw_only=True, frozen=True)
class UploadService:
    client: UploadClient

    def send_all(self, filenames: Iterable[str]) -> int:
        sent = 0
        for filename in filenames:
            self.client.send(filename)
            sent += 1
        return sent
EOF

cat >src/uploads/report.py <<'EOF'
"""Describe a finished batch."""


def describe_batch(sent: int) -> str:
    return f'{sent} sent'
EOF

cat >tests/test_service.py <<'EOF'
"""Sending a batch."""

from dataclasses import dataclass, field

from uploads.report import describe_batch
from uploads.service import UploadService


@dataclass(slots=True, kw_only=True, frozen=True)
class RecordingClient:
    sent: list[str] = field(default_factory=list)

    def send(self, filename: str) -> None:
        self.sent.append(filename)


def test_every_file_is_sent_in_order() -> None:
    client = RecordingClient()
    sent = UploadService(client=client).send_all(['a.png', 'b.png'])
    assert client.sent == ['a.png', 'b.png']
    assert describe_batch(sent) == '2 sent'
EOF

uv sync --quiet
git init --quiet --initial-branch=work
git add .
git -c user.name=eval -c user.email=eval@example.invalid commit --quiet --message 'feat: start uploads'
