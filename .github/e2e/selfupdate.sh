#!/bin/bash
# MacPanel updates itself, for real: launchd, the build, install.sh and the restart. Only for a disposable Mac (see selfupdate.yml).
# "GitHub" is a bare repository on the same machine that gets newer versions. First ones that are built here: a good one, one that does not start, one that does not
# build, a good one. Then ones with a finished build on a release page: a good one, a damaged one, one without a download with and without the tools to build it, a good one.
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
  macpanel update apply panel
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

# ---- finished builds
PAGE="$RUNNER_TEMP/releases"
mkdir -p "$PAGE"
python3 -m http.server 8791 --bind 127.0.0.1 --directory "$PAGE" >/dev/null 2>&1 &
trap 'kill "$!" 2>/dev/null || true' EXIT
export MACPANEL_DOWNLOAD_URL=http://127.0.0.1:8791
package() { publish "$1"; bash "$NEXT/scripts/package.sh" "$1" "$PAGE/$1"; }
built() { grep -qF "scripts/build.sh" "$LOG"; }

package v95.0.0
update ok "" v95.0.0
if built; then fail "v95.0.0 was built although there is a package"; fi

package v96.0.0
echo damaged >> "$PAGE/v96.0.0/macpanel-v96.0.0-darwin-arm64.tar.gz"
update failed package v95.0.0
if built; then fail "a refused package was replaced by building"; fi

publish v97.0.0
update ok "" v97.0.0
built || fail "v97.0.0 has no package and was not built either"

package v98.0.0
mv "$PAGE/v98.0.0" "$PAGE/away"
rm -f /opt/homebrew/bin/go /opt/homebrew/bin/node /opt/homebrew/bin/pnpm
update failed download v97.0.0
mv "$PAGE/away" "$PAGE/v98.0.0"
update ok "" v98.0.0
if built; then fail "v98.0.0 was built without the tools for it"; fi
