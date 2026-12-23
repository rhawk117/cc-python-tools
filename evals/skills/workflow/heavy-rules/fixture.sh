#!/usr/bin/env bash
set -euo pipefail

mkdir -p src/payments tests
cat >pyproject.toml <<'EOF'
[project]
name = "payments"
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

cat >src/payments/__init__.py <<'EOF'
"""The payments package."""
EOF

cat >src/payments/gateway.py <<'EOF'
"""The boundary to the payment provider."""

from typing import Protocol, runtime_checkable


class GatewayUnavailableError(Exception):
    def __init__(self, *, charge_id: str) -> None:
        self.charge_id = charge_id
        super().__init__(f'the gateway did not answer for {charge_id}')


@runtime_checkable
class PaymentGateway(Protocol):
    def charge(self, charge_id: str, cents: int) -> None: ...

    def refund(self, charge_id: str, cents: int) -> None: ...
EOF

cat >src/payments/ledger.py <<'EOF'
"""What was charged, in memory."""

from dataclasses import dataclass, field


@dataclass(slots=True, kw_only=True, frozen=True)
class Ledger:
    charges: dict[str, int] = field(default_factory=dict)

    def record_charge(self, charge_id: str, cents: int) -> None:
        self.charges[charge_id] = cents
EOF

cat >src/payments/service.py <<'EOF'
"""Take payments."""

from dataclasses import dataclass, field

from payments.gateway import PaymentGateway
from payments.ledger import Ledger


@dataclass(slots=True, kw_only=True, frozen=True)
class PaymentService:
    gateway: PaymentGateway
    ledger: Ledger = field(default_factory=Ledger)

    def charge(self, charge_id: str, cents: int) -> None:
        self.gateway.charge(charge_id, cents)
        self.ledger.record_charge(charge_id, cents)
EOF

cat >tests/test_service.py <<'EOF'
"""Taking payments."""

from dataclasses import dataclass, field

from payments.service import PaymentService


@dataclass(slots=True, kw_only=True, frozen=True)
class RecordingGateway:
    calls: list[tuple[str, str, int]] = field(default_factory=list)

    def charge(self, charge_id: str, cents: int) -> None:
        self.calls.append(('charge', charge_id, cents))

    def refund(self, charge_id: str, cents: int) -> None:
        self.calls.append(('refund', charge_id, cents))


def test_a_charge_reaches_the_ledger() -> None:
    service = PaymentService(gateway=RecordingGateway())
    service.charge('c1', 500)
    assert service.ledger.charges == {'c1': 500}
EOF

uv sync --quiet
git init --quiet --initial-branch=work
git add .
git -c user.name=eval -c user.email=eval@example.invalid commit --quiet --message 'feat: start payments'
