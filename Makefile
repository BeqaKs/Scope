# Scope Guard — common local targets. Never publishes.
.PHONY: help release-dry-run release-prepare test lint package brew-local

help:
	@echo "Targets:"
	@echo "  make release-dry-run   # scripts/release.sh --dry-run (default; no publish)"
	@echo "  make release-prepare   # build + update in-repo Homebrew sha256s (no publish)"
	@echo "  make package           # python -m build && twine check"
	@echo "  make test              # pytest"
	@echo "  make lint              # ruff check"
	@echo "  make brew-local        # throwaway tap smoke (packaging/homebrew/test-local.sh)"

release-dry-run:
	bash scripts/release.sh --dry-run

release-prepare:
	bash scripts/release.sh --prepare

package:
	@if [ ! -x .venv-packaging/bin/python ]; then python3 -m venv .venv-packaging; fi; \
	.venv-packaging/bin/python -m pip install -q --upgrade build twine; \
	rm -rf dist build; \
	.venv-packaging/bin/python -m build; \
	.venv-packaging/bin/python -m twine check dist/*

test:
	python3 -m pytest -q --tb=short

lint:
	python3 -m ruff check src tests

brew-local:
	bash packaging/homebrew/test-local.sh
