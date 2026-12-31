#!/bin/bash
# The attack rules that are built into the panel (internal/inspect/crs): the OWASP Core Rule Set (CRS) and its exceptions for WordPress, unchanged.
#
#   crs.sh                               get the versions named in internal/inspect/crs/SOURCE again. `git status` then shows whether the files are still theirs
#   crs.sh <crs version> [<wordpress>]   go to other versions, such as: crs.sh 4.25.4 1.2.0. Stay on 4.25.x: that is the LTS line
#
# Only the files that look at a request are kept. SOURCE gets the versions and the checksums of the downloads, SHA256SUMS those of the files; a test in
# internal/inspect compares them with what is built in. The release of CRS has to carry the signature of its project, so this needs gpg (brew install gnupg).
# After an update: go test ./internal/inspect, and the official tests of CRS.
set -euo pipefail
export LC_ALL=C
cd "$(dirname "$0")/../internal/inspect/crs"

FINGERPRINT=36006F0E0BA167832158821138EEACA1AB8A6E72  # docs/SECURITY.md of CRS
now() { awk -v n="$1" '$1 == n { print $2 }' SOURCE; }
sum() { shasum -a 256 "$1" | cut -d ' ' -f 1; }
CRS="${1:-$(now crs)}"
WP="${2:-$(now wordpress)}"
for v in "$CRS" "$WP"; do [[ "$v" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "not a version: $v" >&2; exit 2; }; done
command -v gpg >/dev/null || { echo "gpg is needed to check the signature of the release (brew install gnupg)" >&2; exit 1; }

T="$(mktemp -d)"
trap 'gpgconf --homedir "$T/gpg" --kill all 2>/dev/null || true; rm -rf "$T"' EXIT
CRS_URL="https://github.com/coreruleset/coreruleset/releases/download/v$CRS/coreruleset-$CRS-minimal.tar.gz"
WP_URL="https://github.com/coreruleset/wordpress-rule-exclusions-plugin/archive/refs/tags/v$WP.tar.gz"
get() { /usr/bin/curl -q -fsSL --proto '=https' --proto-redir '=https' --max-filesize 5000000 --max-time 300 -o "$T/$1" "$2"; }
get crs.tar.gz "$CRS_URL"
get crs.asc "$CRS_URL.asc"
get wp.tar.gz "$WP_URL"
get key.asc https://coreruleset.org/security.asc

mkdir -m 700 "$T/gpg"
gpg --homedir "$T/gpg" --batch --quiet --import "$T/key.asc" 2>/dev/null
SAID="$(gpg --homedir "$T/gpg" --batch --status-fd 1 --verify "$T/crs.asc" "$T/crs.tar.gz" 2>/dev/null || true)"
grep -q "^\[GNUPG:\] VALIDSIG $FINGERPRINT " <<< "$SAID" || { echo "the signature of CRS $CRS is wrong" >&2; exit 1; }

mkdir "$T/crs" "$T/wp" "$T/new" "$T/new/rules" "$T/new/wordpress"
tar -xzf "$T/crs.tar.gz" -C "$T/crs" --strip-components 1
tar -xzf "$T/wp.tar.gz" -C "$T/wp" --strip-components 1
cp "$T/crs/LICENSE" "$T/crs/crs-setup.conf.example" "$T/new/"
cp "$T/crs/rules/"REQUEST-*.conf "$T/new/rules/"
# The word lists that these rules read, and no others: the rest is for answers of a site, which are not looked at.
grep -hv '^#' "$T/new/rules/"*.conf | grep -oE '@pmFromFile [a-z0-9.-]+' | cut -d ' ' -f 2 | sort -u | while IFS= read -r f; do cp "$T/crs/rules/$f" "$T/new/rules/"; done
cp "$T/wp/LICENSE" "$T/wp/plugins/wordpress-rule-exclusions-before.conf" "$T/new/wordpress/"
printf 'crs %s %s %s\nwordpress %s %s %s\n' "$CRS" "$(sum "$T/crs.tar.gz")" "$CRS_URL" "$WP" "$(sum "$T/wp.tar.gz")" "$WP_URL" > "$T/new/SOURCE"
(cd "$T/new" && find . -type f ! -name SHA256SUMS | sed 's|^\./||' | sort | xargs shasum -a 256 > SHA256SUMS)

rm -rf ./rules ./wordpress ./LICENSE ./crs-setup.conf.example ./SOURCE ./SHA256SUMS
cp -R "$T/new/" .
echo "CRS $CRS and the WordPress exceptions $WP: $(find . -type f | wc -l | tr -d ' ') files"
