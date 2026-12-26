#!/bin/bash
# MacPanel updates itself, for real: launchd, the build, install.sh and the restart. Only for a disposable Mac (see selfupdate.yml).
# "GitHub" is a bare repository on the same machine that gets four newer versions: a good one, one that does not start, one that does not build, a good one.
set -euo pipefail
[ "${GITHUB_ACTIONS:-}" = true ] || { echo "only on a GitHub runner: this replaces the installed panel"; exit 1; }
PANEL="$HOME/MacPanel/server/panel"
STATE="$HOME/.config/macminiops/self-update/state.json"
LOG="$HOME/Library/Logs/macminiops-self-update.log"
NEXT="$RUNNER_TEMP/next"
version() { curl -fsS -m 5 http://127.0.0.1:9100/healthz 2>/dev/null | jq -r .version; }
fail() { echo "FAILED: $*"; cat "$STATE" || true; tail -80 "$LOG" || true; exit 1; }

publish() { # $1 = version, after the files in $NEXT were changed
  git -C "$NEXT" add -A
  git -C "$NEXT" commit -q --allow-empty -m "$1"
  git -C "$NEXT" tag -a "$1" -m "$1"
  git -C "$NEXT" push -q origin stable "$1"
}
update() { # $1 = expected state, $2 = expected error, $3 = version that must be running afterwards
  lab update apply panel
  for _ in $(seq 1 240); do
    [ "$(jq -r .state "$STATE")" = running ] || break
    sleep 5
  done
  jq -c . "$STATE"
  [ "$(jq -r '.state + "/" + .error' "$STATE")" = "$1/$2" ] || fail "expected $1/$2"
  [ "$(version)" = "$3" ] || fail "expected $3 to be running, not $(version)"
  [ "$(git -C "$PANEL" describe --tags)" = "$3" ] || fail "the code is not $3"
  [ -z "$(git -C "$PANEL" status --porcelain --untracked-files=no)" ] || fail "the code was left changed"
  curl -fsS --cacert "$(mkcert -CAROOT)/rootCA.pem" --resolve panel.lab:443:127.0.0.1 https://panel.lab/ | grep -q '<div id="root"' || fail "the interface is not served"
  sleep 3
  ! launchctl print "gui/$(id -u)/com.macminiops.self-update" >/dev/null 2>&1 || fail "the one-off job is still loaded"
  echo "ok: $1 -> $3"
}

git clone -q -b stable "$(git -C "$PANEL" remote get-url origin)" "$NEXT"
git -C "$NEXT" config user.name ci
git -C "$NEXT" config user.email ci@example.invalid

publish v91.0.0
update ok "" v91.0.0

printf 'package main\n\nimport "os"\n\nfunc init() {\n\tif len(os.Args) > 1 && os.Args[1] == "serve" {\n\t\tos.Exit(1)\n\t}\n}\n' > "$NEXT/cmd/panel/zz_broken.go"
publish v92.0.0
update undone start v91.0.0

echo 'this is not Go' > "$NEXT/cmd/panel/zz_broken.go"
publish v93.0.0
update failed build v91.0.0

rm "$NEXT/cmd/panel/zz_broken.go"
publish v94.0.0
update ok "" v94.0.0
