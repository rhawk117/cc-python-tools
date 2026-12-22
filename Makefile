SHELL := /usr/bin/env bash
UV ?= uv
.DEFAULT_GOAL := help

.PHONY: help setup sync format lint quality pre-commit test test.end-to-end check idioms idioms.verify idioms.table harness.check harness.rules
help: ## Show available targets
	@awk 'BEGIN {FS = ":.*## "; printf "Usage: make <target>\n\nTargets:\n"} /^[a-zA-Z0-9_.-]+:.*## / {printf "  %-16s %s\n", $$1, $$2}' $(MAKEFILE_LIST)

format.markdown: ## Run mdformat
	$(UV) run mdformat && $(UV) run mdformat --check .

format.python: ## Run ruff for formatting
	$(UV) run ruff format .
	$(UV) run ruff check --fix-only --fix --unsafe-fixes .

typecheck: ## Run ty for typechecking
	$(UV) run ty check --config-file ty.toml

setup: ## Setup Developer Environment
	bash ./scripts/setup.sh

sync: ## Sync all workspace packages and dependency groups
	$(UV) sync --all-packages --all-groups

format: ## Run the prek format hooks on all files
	$(UV) run prek run --all-files --group format

lint: ## Run the prek lint hooks on all files
	$(UV) run prek run --all-files --group lint

test: ## Run the unit, agents and smoke tests
	$(UV) run pytest -q -m "unit or agents or smoke"

test.end-to-end: ## Run the end-to-end tests
	$(UV) run pytest -q -m e2e

quality: ## Run every prek hook on all files, then the tests CI runs
	$(UV) run prek run --all-files
	$(UV) run pytest -q -m "not integration"

pre-commit: ## Run every prek hook on all files
	$(UV) run prek run --all-files

check: lint test ## Run lint then test

IDIOM_CHECK := $(UV) run --package python-idioms idiom-check
IDIOM_REFERENCE := skills/agents/tasteful-python/references/idioms.md

idioms: ## Report idiom leads in packages and tests (each finding is a lead, not a verdict)
	$(IDIOM_CHECK) check packages tests

idioms.verify: ## Test every idiom rule against its examples and the generated reference table
	$(IDIOM_CHECK) verify

idioms.table: ## Regenerate the tasteful-python idiom table from the bundled idioms.yaml
	table="$$($(IDIOM_CHECK) table)" && printf '%s\n' "$$table" > $(IDIOM_REFERENCE)

HARNESS := $(UV) run --package test-harness test-harness
RULE_REFERENCE := skills/agents/property-based-testing/references/rules.md

harness.check: ## Check the tests against the test-harness rules (.property-tests.yaml sets severities)
	$(HARNESS) check

harness.rules: ## Regenerate the property-based-testing rule reference from the bundled rules.yaml
	$(HARNESS) rules > $(RULE_REFERENCE)
