# MacPanel: one entry point for the quality gates, build and deploy.
#   make check    full gate (format, vet, Go tests with -race, UI, CLI)  ~12 minutes
#   make quick    quick gate without -race
#   make cli-live CLI tests that touch the real machine (temporary databases zz_*)
#   make build    UI + panel binary
#   make deploy   build, then replace the panel process in launchd (macOS)
#   make hooks    install pre-commit
SHELL := /bin/bash
MISE  := $(shell command -v mise 2>/dev/null)
GO    := $(if $(MISE),mise exec -- go,go)
PNPM  := $(if $(MISE),mise exec -- pnpm,pnpm)
PY    := python3
PKG   := ./cmd/panel
PYSRC := cli cli/lab cli/panelctl
# As in scripts/build.sh. Exported, so that the tests and the linter look at what is built.
export GOFLAGS := -tags=no_fs_access,coraza.disabled_operators.validateSchema $(GOFLAGS)

guide-check:
	@bash scripts/guide.sh check

usage:
	@bash scripts/guide.sh usage

.PHONY: guide-check usage check quick fmt fmt-check vet lint test race gen-api api-check ui-check ui-build cli-check sh-check cli-test cli-live build deploy hooks secrets clean

check: fmt-check vet lint race api-check ui-check cli-check guide-check secrets
	@echo "== make check: OK =="

quick: fmt-check vet test api-check ui-check cli-check secrets
	@echo "== make quick: OK =="

fmt:
	$(GO) fmt ./...

fmt-check:
	@out="$$($(GO) fmt ./... 2>&1 | head -5)"; \
	if [ -n "$$out" ]; then echo "gofmt would change these files (run make fmt):"; echo "$$out"; exit 1; fi

vet:
	$(GO) vet ./...

lint:
	@if command -v golangci-lint >/dev/null; then golangci-lint run ./...; else echo "golangci-lint is not installed (brew install golangci-lint), skipped"; fi

test:
	$(GO) test -count=1 ./...

# -timeout is explicit: the package internal/server takes ~10 minutes under -race and once hit Go's default limit (10m) without any broken test.
race:
	$(GO) test -race -count=1 -timeout 30m ./...

# The OpenAPI spec and the path types of the UI are derived from the Go route table, the Indonesian dictionary of error messages (err.id.ts) from
# internal/core/errtexts.go. Edit the routes or the message catalog, then run `make gen-api`.
gen-api:
	$(GO) run ./cmd/genapi

api-check:
	$(GO) run ./cmd/genapi -check

ui-check:
	cd ui && $(PNPM) exec tsc --noEmit && $(PNPM) run test

ui-build:
	cd ui && $(PNPM) run build

cli-check:
	@$(PY) -m compileall -q cli/labcli cli/lab cli/panelctl; find cli -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true
	@if command -v ruff >/dev/null; then ruff check $(PYSRC) && ruff format --check $(PYSRC); else echo "ruff is not installed (uv tool install ruff), skipped"; fi
	@$(MAKE) --no-print-directory sh-check
	@$(MAKE) --no-print-directory cli-test

# One by one: `bash -n a b` only checks a, and b becomes its argument. tunroot/ templates are not valid until filled in; their test runs the finished result.
sh-check:
	@for f in cli/*.sh get.sh install.sh scripts/*.sh .github/e2e/*.sh; do bash -n "$$f" || exit 1; done
	@if command -v shellcheck >/dev/null; then shellcheck get.sh install.sh scripts/build.sh scripts/version.sh scripts/package.sh scripts/fetch-package.sh scripts/build-menubar.sh; else echo "shellcheck is not installed (brew install shellcheck), skipped"; fi

cli-test:
	@if command -v uv >/dev/null; then uv run --with pytest --with pytest-xdist python -m pytest cli/tests -q -n 6 --ignore=cli/tests/smoke && uv run --with pytest --with pytest-xdist python -m pytest cli/tests/smoke -q -n 8 -p no:cacheprovider; \
	elif $(PY) -c 'import pytest' 2>/dev/null; then $(PY) -m pytest cli/tests -q; \
	else echo "pytest is not available (brew install uv)"; exit 1; fi; rc=$$?; find cli -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true; exit $$rc

cli-live:
	MACPANEL_LIVE=1 uv run --with pytest python -m pytest cli/tests -q -m live

secrets:
	@bash scripts/check-secrets.sh
	@if ! git rev-parse --git-dir >/dev/null 2>&1; then :; elif command -v gitleaks >/dev/null; then \
	  gitleaks git --no-banner --redact --log-level warn --config .github/gitleaks.toml --log-opts=HEAD . && echo "gitleaks: clean"; \
	else echo "gitleaks is not installed (brew install gitleaks), skipped: CI scans the history"; fi

build: ui-build
	$(GO) build -ldflags "$$(bash scripts/version.sh)" -o panel $(PKG)
	$(GO) build -o fwhelper ./cmd/fwhelper

deploy: build
	@bash scripts/sign.sh panel
	@bash scripts/guide.sh install
	@bash scripts/deploy.sh

hooks:
	pre-commit install

clean:
	rm -rf ui/dist panel panel.new cli/__pycache__
