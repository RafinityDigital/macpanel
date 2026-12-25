# ADR 0001: Repo structure and target architecture

Status: accepted. Date: 2026-11-18.

## Context
The repo grew quickly with one flat Go package (`package main`, 58 files), files named after the order in which they were written (`ops2.go` ... `ops22.go`), a Python CLI without an extension and without tests, and a UI with flat pages and hand-written API types. The quality gate existed only in the head of the maintainer. For the long term and for work in a team, the structure has to follow the **domain**, not the order of history.

## Decision
1. **Go**: one package per domain in `internal/`, a thin entry point in `cmd/panel`. No business code in `main`. The only place with SQL is the package `store`. The only door to the `lab` command is the package `runner`.
2. **CLI**: a Python package `lab/` with `core/` (shared functions) and one module per domain in `cmd/`. A thin entry file. `pytest` tests in `cli/tests`.
3. **UI**: `app/` (shell, routing), `shared/` (components, API client, utilities), `features/<domain>/` (pages, components, types). API types in one place.
4. **Gate**: `make check` (format, vet, golangci-lint, Go tests with `-race`, tsc, vitest, ruff, pytest, the secrets check). GitHub CI runs the same gate. Pre-commit runs quick checks.
5. **Documents**: the source of the user guide is in the repo (`docs/guide`), the architecture in `docs/architecture`, decisions in `docs/adr`.
6. **Migration in steps**, one commit per phase, and every phase passes the full gate before the next one starts. Behavior does not change during the refactor; the baseline list of tests is compared before and after.

## Consequences
- A high cost up front (moving and renaming all the code), but the git history can still be followed through `git mv`.
- Symbols that used to be private to one package have to be exported at domain boundaries. Those boundaries are kept narrow on purpose.
- Dependency rule: `domain/*` may use `core`, `store`, `runner`, `httpx`, `auth`; domains do not import each other. `server` (the composition root) is the only one that imports all domains.

## State of the work
- Phase 1 (safety net): done. Makefile, CI, lint, pre-commit, the secrets check.
- Phase 2 (Go): done. One package per domain in `internal/`; `internal/archtest` guards the layer rules.
- Phase 3 (CLI): done. The package `cli/labcli`, 127 help pages identical to the old CLI (compared with its real output), pytest including live tests.
- Phase 4 (UI): mostly done. Code per domain is in `ui/src/features/`; the folders `app/` and `shared/` were not made after all, and the frame and the shared components stay in `ui/src/`.
- Phase 5 (documents): done. The guide in `docs/guide`, the architecture in `docs/architecture`, decisions in `docs/adr`.

## What differs from the first decision
- The packages `runner` and `httpx` were not made separately; both became part of `internal/core`.
- The Python package is called `cli/labcli/` and has flat modules, not `lab/core` and `lab/cmd`.
- CI runs the UI tests, the CLI tests, and the secrets check on every push and pull request. Tests on macOS runners (Go and CLI) run by themselves only when the repo is public, so `make check` on a Mac stays the main gate.
