# Contributing

Thanks for helping. MacPanel is a small, security-sensitive project: it controls services on someone's Mac, so changes are reviewed with that in mind.

## Ground rules
- **No shell strings, no root in the panel.** The panel only calls fixed `macpanel` subcommands with validated list arguments. The one controlled exception is the Shell task type. A feature that needs `sudo` goes through `core.App.RunSudo` (password over stdin, never stored, shared attempt limit) and should need it once; otherwise print the command for the user to run. See `docs/DESIGN.en.md`, section 6.
- **Every user-facing feature needs a terminal or API equivalent** (`macpanel ...` or `panelctl`).
- **Never commit secrets or personal data** (`.env`, `*.pem`, `panel.db`, real hostnames or tailnet IPs). `scripts/check-secrets.sh` enforces this and runs in `make check`.
- **Tests never touch the machine they run on.** The paths in `macpanel` point at the real home folder, so patch them to `tmp_path`. `cli/tests/conftest.py` refuses a write to the real LaunchAgents, settings, sites, or Homebrew folders.
- **Docs are generic.** `docs/guide/` is the user guide: no author names, hostnames, IPs or history. The Indonesian and English chapters have the same file names and say the same things. The panel shows them with a small Markdown reader of its own: keep code out of bold text, and do not use `|` inside a table cell.

## Setup
Requirements: macOS (Apple Silicon), Homebrew, `mise` (Go, Node, pnpm), `uv`. The versions CI uses are in `go.mod` and `.github/workflows/ci.yml`. `ruff` and `golangci-lint` are skipped when missing, so install them too.

```sh
git clone https://github.com/RafinityDigital/macpanel && cd macpanel
make check        # fmt, vet, lint, race tests, API drift, UI types + tests, CLI tests, guide sync, secrets (10 minutes or more)
make quick        # faster loop: no lint, no -race, no guide sync
make hooks        # optional: run quick checks before each commit (needs `pre-commit`)
```

## Before sending a PR
1. `make check` passes. CI repeats the tests on Linux and macOS for every PR, but it does not run `golangci-lint`.
2. New logic has a test, and for security-relevant code you broke it on purpose once to confirm a test fails (mutation check).
3. UI: all text goes through `t()` (`ui/src/i18n`), every input has a `placeholder`, light and dark themes work, touch targets are at least 44 px, no layout overflow at 1280 / 390 / 320 px.
4. If the OpenAPI surface, the server error catalog (`internal/core/errtexts.go`) or the alert texts (`alert.*` and `push.*` in `ui/src/i18n/locales/parts/`) changed: `make gen-api`. For a new server error, also add the English text in `ui/src/i18n/locales/parts/err.en.ts`. If `docs/guide/` changed: `make usage`. `cli/tests/test_docs.py` checks that links resolve and that `macpanel` commands in the guide exist.
5. Note user-visible changes in `CHANGELOG.md` (English) and `CHANGELOG.id.md` (Indonesian): the same sections with the same number of items. The panel shows both, and a test compares them.

## The installer and the package
`get.sh` hands over to `install.sh`; that and the update from the panel (`cli/labcli/updater/run.py`) get the finished build with `scripts/fetch-package.sh`. The updater of an installed version runs the scripts of the newer one, so the arguments and exit codes of `fetch-package.sh`, `build.sh`, `wait-jobs.sh` and `install.sh --prebuilt` must stay as they are. `scripts/package.sh v1.2.3 <folder>` makes a package from committed code. On Linux it needs the finished menu bar app as a third argument, because `scripts/build-menubar.sh` only works on a Mac; the workflow builds it in a job of its own. A dependency without a license file stops it.

A release publishes the artifact of the `install` workflow, not a second build. `MACPANEL_CLONE_URL` and `MACPANEL_DOWNLOAD_URL` point the scripts at another address for tests, and accept only https or this machine.

## Adding a language
Copy `ui/src/i18n/locales/id.ts` to `locales/<code>.ts` and the `*.id.ts` files in `locales/parts/` to `*.<code>.ts`, translate the values (keep keys and `{placeholders}`), and register one line in `LOCALES` in `ui/src/i18n/index.ts`. `i18n.test.ts` checks every language has the same keys and placeholders. Keys ending in `.one` are the singular form where a language distinguishes it.

## Reporting security problems
See `SECURITY.md`. Please do not open public issues for vulnerabilities.
