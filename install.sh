#!/bin/bash
# MacPanel installer (macOS, Apple Silicon). Idempotent: safe to run again.
#   ./install.sh             -> show the plan, then ask for confirmation
#   ./install.sh --yes       -> run without asking (installs the minimal profile unless --with is given)
#   ./install.sh --dry-run   -> only show the plan; uses no network
# The panel itself comes finished from the release page on GitHub when this code is exactly a release. Any other commit is built here, which needs Go, Node and pnpm.
#   --build       build it here, also when it is a release
#   --with minimal|recommended   minimal: the panel only. recommended: also PHP, one database, Redis, Composer, Node/Python/Go
#   --php 8.4,8.5            PHP versions for recommended (or none)
#   --db mariadb|mysql|pgsql|none   database for recommended (default: mariadb)
#   --no-brew     skip `brew install`
#   --no-system   skip everything that touches the system (certificates, LaunchAgents, nginx, symlinks into /opt/homebrew)
#   --no-menubar  a new installation: without the MacPanel icon in the menu bar. It can be added later on the Apps page
#   --prebuilt DIR  use the panel that scripts/build.sh already built in DIR (the update from the panel does this)
#   --tld NAME    local domain for a first install (default: lab). To change it later: macpanel domain set
# Never uses sudo and never asks for passwords. Steps that need sudo are printed at the end for you to run yourself.
# Ends with a check of every piece; exits 1 when the panel cannot be used.
# Environment: MACPANEL_HOME (default ~/MacPanel). MACPANEL_BREW_PREFIX is for the tests only.
set -euo pipefail

usage() { sed -n '2,/^set -euo/p' "$0" | sed '$d'; }
die() { echo "ERROR: $*" >&2; exit 1; }
say() { printf '\n==> %s\n' "$*"; }

YES=0; DRY=0; BREW=1; SYSTEM=1; TLD=""; WITH=""; PHPV="8.4,8.5"; DB=mariadb; PREBUILT=""; BUILD=0; MENUBAR=1
while [ $# -gt 0 ]; do case "$1" in
  --yes|-y) YES=1;; --dry-run) DRY=1;; --no-brew) BREW=0;; --no-system) SYSTEM=0;; --no-menubar) MENUBAR=0;;
  --tld) TLD="${2:?--tld needs a value}"; shift;;
  --prebuilt) PREBUILT="${2:?--prebuilt needs a folder}"; shift;; --build) BUILD=1;;
  --with) WITH="${2:?--with needs minimal or recommended}"; shift;;
  --php) PHPV="${2:?--php needs a value}"; shift;;
  --db) DB="${2:?--db needs a value}"; shift;;
  -h|--help) usage; exit 0;;
  *) echo "unknown option: $1"; exit 2;; esac; shift; done
case "$WITH" in ""|minimal|recommended) ;; *) echo "--with must be minimal or recommended"; exit 2;; esac
case "$DB" in mariadb|mysql|pgsql|none) ;; *) echo "--db must be mariadb, mysql, pgsql or none"; exit 2;; esac
[[ "$PHPV" =~ ^(none|[0-9]{1,2}\.[0-9]{1,2}(,[0-9]{1,2}\.[0-9]{1,2})*)$ ]] || { echo "--php must look like 8.4,8.5 or none"; exit 2; }
[ -z "$TLD" ] || [[ "$TLD" =~ ^[a-z]{2,10}$ ]] || { echo "TLD must be 2-10 lowercase letters"; exit 2; }

[ -z "$PREBUILT" ] || { [ -x "$PREBUILT/panel" ] && [ -x "$PREBUILT/fwhelper" ] && [ -f "$PREBUILT/ui/dist/index.html" ]; } || { echo "--prebuilt: $PREBUILT holds no finished build"; exit 2; }
[ -z "$PREBUILT" ] || [ "$BUILD" = 0 ] || { echo "--build and --prebuilt exclude each other"; exit 2; }

[ -n "${HOME:-}" ] && [ -d "$HOME" ] || die "HOME is not set to an existing folder."
MP="${MACPANEL_HOME:-$HOME/MacPanel}"
[[ "$MP" =~ ^/[A-Za-z0-9._/@+-]+$ ]] || die "the work folder must be an absolute path without spaces or special characters (nginx cannot use it otherwise): $MP"
export MACPANEL_HOME="$MP"
export MACPANEL_LANG=en   # for the panel binary and scripts/sign.sh, which answer in Indonesian by default
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OPS="$MP/server"; PANEL="$OPS/panel"; NGINX="$OPS/nginx"; BREWP="${MACPANEL_BREW_PREFIX:-/opt/homebrew}"
CERTS="$BREWP/etc/nginx/certs"
LOGS="$HOME/Library/Logs"; LABEL=com.macminiops.panel; AGENT="$HOME/Library/LaunchAgents/$LABEL.plist"
STAMP="$(date +%Y%m%d-%H%M%S)"
NEXT=()

say "Preflight checks"
[ "$(uname -s)" = Darwin ] || die "macOS only."
if [ "$(uname -m)" != arm64 ]; then
  [ "$(sysctl -n hw.optional.arm64 2>/dev/null || true)" != 1 ] || die "this terminal runs in Intel mode (Rosetta), where Homebrew refuses to work. Run: arch -arm64 /bin/bash $0"
  die "this Mac has an Intel processor. MacPanel only works on a Mac with Apple Silicon (M1 or newer). Nothing was installed or changed."
fi
[ "$(id -u)" != 0 ] || die "Do not run as root."
xcode-select -p >/dev/null 2>&1 || die "Command Line Tools are missing. Run 'xcode-select --install', wait until it finishes, then run this again."
[ -x "$BREWP/bin/brew" ] || die "Homebrew not found in $BREWP. Install it from https://brew.sh and run this again."
THEIRS="$(command -v macpanel || true)"  # in the PATH of the user, which is replaced here
export PATH="$BREWP/bin:$BREWP/sbin:/usr/bin:/bin:/usr/sbin:/sbin"
if [ "$SRC" != "$PANEL" ] && [ -e "$PANEL" ] && [ ! -L "$PANEL" ]; then die "$PANEL already exists and is not a symlink. Run the installer from there, or move that folder away."; fi
OLDTLD=""; if [ -f "$OPS/tld" ]; then OLDTLD="$(tr -d '[:space:]' < "$OPS/tld")"; fi
if [ -n "$OLDTLD" ] && [ -n "$TLD" ] && [ "$TLD" != "$OLDTLD" ]; then die "this installation already uses .$OLDTLD. Change it with 'macpanel domain set $TLD', not with --tld."; fi
TLD="${OLDTLD:-${TLD:-lab}}"

# `nginx -t` passes even when another program holds the port, so this is checked here, before anything is installed.
taken() { nc -z -w 1 127.0.0.1 "$1" >/dev/null 2>&1; }
BUSY=""
pgrep -f "nginx: master process $BREWP/" >/dev/null || for p in 80 443; do if taken $p; then BUSY="$BUSY $p"; fi; done
if [ ! -f "$AGENT" ] && taken 9100; then BUSY="$BUSY 9100"; fi

# Where the panel comes from. A package is only taken for the exact commit of a release; scripts/fetch-package.sh decides, without the network at this point.
FETCH=""
if [ -n "$PREBUILT" ]; then HOW="the finished build in $PREBUILT"
elif [ "$BUILD" = 1 ]; then HOW="built on this Mac, because of --build"
else
  # Only the last line is the answer. The git of the Command Line Tools can print a warning of its own first, for example about its cache.
  WHICHRC=0; WHICH="$(bash "$SRC/scripts/fetch-package.sh" --which 2>&1 | tail -n 1)" || WHICHRC=$?
  case "$WHICHRC" in
    0) FETCH="$WHICH"; HOW="the finished build of $FETCH, downloaded from its release page";;
    20) BUILD=1; HOW="built on this Mac: $WHICH";;
    *) die "$WHICH";;
  esac
fi

NEED=(nginx mkcert dnsmasq sqlite macmon smartmontools)  # the last two: CPU/GPU and SSD temperature without sudo
have_tool() { command -v "$1" >/dev/null 2>&1 || { command -v mise >/dev/null 2>&1 && mise which "$1" >/dev/null 2>&1; }; }
MISSING=()
for f in "${NEED[@]}"; do "$BREWP/bin/brew" list --versions "$f" >/dev/null 2>&1 || MISSING+=("$f"); done
if [ "$BUILD" = 1 ]; then for f in $(bash "$SRC/scripts/build.sh" --missing); do MISSING+=("$f"); done; fi
[ -x "$BREWP/bin/python3" ] || MISSING+=(python3)  # the `macpanel` CLI; Python 3.9 from the Command Line Tools is too old

# A Node that is too old would only stop the build, after the packages are installed and the folders made. The requirement is read from the locked Vite version.
NODE_NEEDS="$(sed -n "/^  vite@/,/engines:/s/.*{node: '*\([^'}]*\)'*}.*/\1/p" "$SRC/ui/pnpm-lock.yaml" 2>/dev/null | sed -n 1p || true)"
ui_node() { # the node that pnpm will use; a missing pnpm is installed from Homebrew and uses the node in PATH
  if command -v node >/dev/null 2>&1 && { command -v pnpm >/dev/null 2>&1 || ! have_tool pnpm; }; then node "$@"; else mise exec -- node "$@"; fi
}
at_least() { [ "$(printf '%s\n%s\n' "$1" "$2" | sort -V | sed -n 1p)" = "$2" ]; }
node_fits() { # $1 = 18.20.8, $2 = ^20.19.0 || >=22.12.0
  local r m IFS='|'
  for r in $2; do
    m="${r//[^0-9.]/}"; [ -n "$m" ] || continue
    if at_least "$1" "$m" && { [[ "$r" == *">"* ]] || [ "${1%%.*}" = "${m%%.*}" ]; }; then return 0; fi
  done
  return 1
}
OLDNODE=""
if [ "$BUILD" = 1 ] && have_tool node; then
  v="$(ui_node -v 2>/dev/null | tr -d 'v[:space:]' || true)"
  if [[ "$v" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] && [ -n "$NODE_NEEDS" ] && ! node_fits "$v" "$NODE_NEEDS"; then OLDNODE="$v"; fi
fi

# The menu bar app: by itself only on a Mac that gets MacPanel for the first time. Whoever has MacPanel already is asked once by the panel, and an app that is
# there is updated by `macpanel setup upgrade`. OFFERED: it was installed, removed or declined here before.
OFFERED="$HOME/.config/macminiops/menubar-offered"
if [ -f "$AGENT" ] || [ -f "$OFFERED" ] || [ "$SYSTEM" = 0 ]; then ICON=""
elif [ "$MENUBAR" = 1 ]; then ICON="MacPanel.app in ~/Applications, opens at login (without it: --no-menubar)"
else ICON="not installed, because of --no-menubar"; fi

stack_text() { echo "PHP $PHPV, database $DB, Redis, Composer, Node, Python, Go (through mise)"; }
say "Plan"
cat <<EOF
  Work folder  : $OPS  (panel in $PANEL)
  Panel        : $HOW
  Domain       : panel.$TLD  (loopback + Tailscale only; LAN access is refused with 403)
  Brew packages: ${MISSING[*]:-(all present)}
  Profile      : ${WITH:-minimal}$([ "$WITH" = recommended ] && echo ": $(stack_text)")
  Creates      : symlinks for the 'macpanel' and 'panelctl' CLIs in $BREWP/bin, nginx.conf + snippets, local certificates,
                 LaunchAgents for the panel (127.0.0.1:9100), the daily backup and log rotation; starts nginx
  Never does   : sudo, passwords, overwriting your sites, databases or changed configuration files
EOF
[ -z "$ICON" ] || echo "  Menu bar icon: $ICON"
[ -z "$BUSY" ] || echo "  Ports in use :$BUSY (by another program; MacPanel needs them)"
[ -z "$OLDNODE" ] || echo "  Node $OLDNODE : too old to build the interface (needs $NODE_NEEDS)"
[ "$DRY" = 1 ] && exit 0
[ -z "$OLDNODE" ] || die "Node $OLDNODE is too old to build the interface (it needs $NODE_NEEDS; any current LTS works). Update it with 'brew upgrade node' if it comes from Homebrew or 'mise use -g node@lts' if it comes from mise, then run this again. Nothing was changed."
[ "$SYSTEM" = 0 ] || [ -z "$BUSY" ] || die "port$BUSY already in use by another program, for example Laravel Herd, Valet, MAMP or Docker. nginx needs 80 and 443, the panel needs 9100. Quit that program or move it to another port, then run this again. To see which one: sudo lsof -nP -iTCP:${BUSY##* } -sTCP:LISTEN"
if [ "$YES" != 1 ]; then
  a=""; read -r -p "Continue? [y/N] " a || true
  [[ "$a" =~ ^[Yy]$ ]] || { echo "Cancelled. (Without a terminal, use --yes.)"; exit 1; }
  if [ -z "$WITH" ] && [ "$SYSTEM" = 1 ] && [ "$BREW" = 1 ]; then
    echo; echo "The panel works without the usual stack, but until you install it you cannot create PHP sites or databases."
    echo "With N you can still add it later: macpanel setup stack"
    a=""; read -r -p "Also install the usual stack ($(stack_text))? [y/N] " a || true
    [[ "$a" =~ ^[Yy]$ ]] && WITH=recommended
  fi
fi

if [ -f "$AGENT" ]; then STILL="The panel you already have keeps running"; else STILL="The panel is not installed yet"; fi
if [ -n "$FETCH" ]; then  # before anything else, so that a download that fails has changed nothing
  say "Downloading MacPanel $FETCH"
  GOT="$(mktemp -d "${TMPDIR:-/tmp}/macpanel.XXXXXX")"
  trap 'rm -rf "$GOT"' EXIT
  GETRC=0; bash "$SRC/scripts/fetch-package.sh" "$GOT/package" || GETRC=$?
  case "$GETRC" in
    0) PREBUILT="$GOT/package";;
    21) OWN=""; [ -n "$(bash "$SRC/scripts/build.sh" --missing)" ] || OWN=" Go, Node and pnpm are on this Mac, so you can also build it here: ./install.sh --build"
      die "the finished build of $FETCH could not be downloaded (see above). Nothing was changed. $STILL. Check the internet connection and try again in a few minutes.$OWN";;
    *) die "the finished build of $FETCH was refused (see above), so it is not used. Nothing was changed. $STILL. Please report this: https://github.com/RafinityDigital/macpanel/security";;
  esac
fi

if [ "$BREW" = 1 ] && [ ${#MISSING[@]} -gt 0 ]; then
  say "Installing Homebrew packages: ${MISSING[*]}"
  export HOMEBREW_NO_AUTO_UPDATE=1 HOMEBREW_CURL_RETRIES=5
  FAILED=""
  for f in "${MISSING[@]}"; do   # one by one: a failed download does not cancel the other packages
    "$BREWP/bin/brew" install "$f" || { sleep "${MACPANEL_RETRY_DELAY:-5}"; "$BREWP/bin/brew" install "$f"; } || FAILED="$FAILED $f"
  done
  [ -z "$FAILED" ] || die "Homebrew could not install:$FAILED. Fix the message above (often the network), then run this again; finished packages are skipped."
fi

say "Folder layout"
mkdir -p "$MP/wwwroot" "$MP/docs" "$MP/backup" "$OPS/scripts" "$NGINX/sites" "$NGINX/snippets" "$NGINX/public" "$LOGS" "$HOME/Library/LaunchAgents" "$HOME/.config/macminiops/projects"
chmod 700 "$MP/backup" "$HOME/.config/macminiops" "$HOME/.config/macminiops/projects"
if [ "$SRC" != "$PANEL" ]; then ln -sfn "$SRC" "$PANEL"; echo "  $PANEL -> $SRC"; fi
for f in lab panelctl addsite.sh backup.sh logrotate.sh pg-stale-pid-guard.sh; do
  chmod +x "$SRC/cli/$f"; ln -sfn "../panel/cli/$f" "$OPS/scripts/$f"
done
ln -sfn ../panel/cli/lab "$OPS/scripts/macpanel"
[ -n "$OLDTLD" ] || echo "$TLD" > "$OPS/tld"
bash "$SRC/scripts/guide.sh" install  # the user guide for the Documentation page
# nginx files from the repo. Files you changed are not overwritten (access limits, streaming). A file that is identical to an older release was never changed by
# you, so it is replaced; without this, nginx fixes would never reach an older installation.
from_older_release() { # $1 = source in the repo, $2 = installed file
  local rel="${1#"$SRC"/}" c
  for c in $(git -C "$SRC" log --format=%H -- "$rel" 2>/dev/null); do
    if git -C "$SRC" show "$c:$rel" 2>/dev/null | sed -e "s#__ROOT__#$MP#g" -e "s#__HOME__#$HOME#g" | cmp -s - "$2"; then return 0; fi
  done
  return 1
}
SWAPPED=()   # the files that were replaced; put back below when nginx refuses them
place() { # $1 = source in the repo, $2 = destination
  sed "s#__ROOT__#$MP#g" "$1" > "$2.new"
  if [ ! -f "$2" ]; then mv "$2.new" "$2"
  elif cmp -s "$2" "$2.new"; then rm -f "$2.new"
  elif from_older_release "$1" "$2"; then cp -p "$2" "$2.bak.$STAMP"; mv "$2.new" "$2"; SWAPPED+=("$2"); echo "  updated $2 (the previous one: $2.bak.$STAMP)"
  else echo "  kept your $2; the version from this release is in $2.new"; NEXT+=("You changed $2, so it was kept. Compare it with this release: diff $2 $2.new"); fi
}
for f in "$SRC"/nginx/snippets/*.conf; do place "$f" "$NGINX/snippets/$(basename "$f")"; done
place "$SRC/nginx/nginx.conf" "$NGINX/nginx.conf"

if [ -n "$PREBUILT" ]; then
  say "Putting the panel in place"
  # Next to the old ones first, then renamed: a running program must not be written over, and a copy that is cut off leaves the old ones whole.
  rm -rf "$PANEL/ui/dist.new"
  { cp -R "$PREBUILT/ui/dist" "$PANEL/ui/dist.new" && cp -p "$PREBUILT/panel" "$PANEL/panel.new" && cp -p "$PREBUILT/fwhelper" "$PANEL/fwhelper.new"; } || die "copying the new panel failed (see above). $STILL."
  rm -rf "$PANEL/ui/dist"; mv "$PANEL/ui/dist.new" "$PANEL/ui/dist"; mv -f "$PANEL/panel.new" "$PANEL/panel"; mv -f "$PANEL/fwhelper.new" "$PANEL/fwhelper"
  # The menu bar app waits here until somebody installs it. An older package does not have it, and then the one of another version must not stay.
  rm -rf "$PANEL/MacPanel.app"
  if [ -d "$PREBUILT/MacPanel.app" ]; then cp -R "$PREBUILT/MacPanel.app" "$PANEL/MacPanel.app" || rm -rf "$PANEL/MacPanel.app"; fi
else
  say "Building the panel"
  BUILDRC=0; bash "$PANEL/scripts/build.sh" || BUILDRC=$?
  [ "$BUILDRC" != 10 ] || die "building the interface failed (see above). $STILL; fix the message above and run this again."
  [ "$BUILDRC" = 0 ] || die "building the panel failed (see above). $STILL; fix the message above and run this again."
fi
( cd "$PANEL" && bash scripts/sign.sh panel ) || true  # no local certificate: not signed, which is not a failure
VERSION="$("$PANEL/panel" version)" || die "the new panel program does not start (see above). $STILL."
echo "  $VERSION in $PANEL/panel"

if [ "$SYSTEM" != 1 ]; then
  echo; echo "(--no-system: system steps and the final check are skipped; the panel is not running)"
  exit 0
fi

LAB="$OPS/scripts/macpanel"
say "System integration"
for c in macpanel lab panelctl; do
  # A link that belongs to another program is not taken over; the panel itself calls $OPS/scripts/macpanel.
  l="$BREWP/bin/$c"; to="$(readlink "$l" 2>/dev/null || true)"
  # `lab` is the name before 1.10.0. Whoever has our link keeps it, because it tells them the new name. Nobody else gets one: GitLab has a command by that name.
  if [ "$c" = lab ] && [[ "$to" != */server/scripts/lab ]]; then continue; fi
  if [ "$c" = macpanel ] && [ -n "$THEIRS" ] && [ "$THEIRS" != "$l" ] && [[ "$(readlink "$THEIRS" 2>/dev/null || true)" != */server/scripts/macpanel ]]; then l="$THEIRS"; to=""; fi  # elsewhere in PATH: a link in Homebrew could hide it
  if [ -e "$l" ] && [[ "$to" != */server/scripts/"$c" ]]; then echo "  $l belongs to another program; kept"; NEXT+=("$l belongs to another program, so typing '$c' runs that one. MacPanel's own: $OPS/scripts/$c")
  else ln -sfn "$OPS/scripts/$c" "$l"; echo "  $l -> $OPS/scripts/$c"; fi
done
NGX="$BREWP/etc/nginx/nginx.conf"
mkdir -p "$CERTS"; chmod 700 "$CERTS"
if [ -L "$NGX" ] && [ "$(readlink "$NGX")" = "$NGINX/nginx.conf" ]; then echo "  nginx.conf already linked"
elif [ ! -e "$NGX" ] || cmp -s "$NGX" "$NGX.default"; then
  if [ -e "$NGX" ]; then cp -p "$NGX" "$NGX.bak.$STAMP"; fi
  ln -sfn "$NGINX/nginx.conf" "$NGX"; echo "  $NGX -> $NGINX/nginx.conf"
elif grep -qF "$NGINX/sites/" "$NGX"; then echo "  your own nginx.conf already includes the panel's sites"
else
  echo "  your nginx.conf is customised; NOT changed"
  NEXT+=("Add these lines to the http block in $NGX, then run install.sh again:  map \$http_upgrade \$connection_upgrade { default upgrade; '' close; }   include $NGINX/sites/*.conf;   include $NGINX/public/*.conf;")
fi

say "2FA encryption key in the Keychain"
HADUSERS="$("$PANEL/panel" user list 2>/dev/null || true)"
KEYRC=0; K="$("$PANEL/panel" init-key 2>&1)" || KEYRC=$?
if [ "$KEYRC" = 0 ]; then
  echo "  $K"
  if [ -n "$HADUSERS" ]; then  # an old panel.db (reinstall or from a backup) with a new key: the old 2FA secrets cannot be read
    u="$(printf '%s\n' "$HADUSERS" | awk 'NR==1{print $1}')"
    NEXT+=("Existing accounts were found but the old 2FA key is gone, so their codes no longer work. For each account: $PANEL/panel user 2fa on $u --lang en   (shows a new QR code)")
  fi
elif [ "$KEYRC" = 3 ]; then echo "  key already present"   # exitKeyExists in cmd/panel
else echo "  $K"; NEXT+=("Create the key: $PANEL/panel init-key --lang en   (over SSH first: security unlock-keychain ~/Library/Keychains/login.keychain-db)"); fi

say "Panel LaunchAgent"
xml() { printf '%s' "$1" | sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g'; }
ORIGIN="https://panel.$TLD"
if [ -f "$AGENT" ]; then  # during a domain suffix change `macpanel domain` writes two origins; do not drop the old one
  OLD="$(/usr/libexec/PlistBuddy -c 'Print :ProgramArguments' "$AGENT" 2>/dev/null | sed -n '/--origin/{n;s/^ *//;p;}' || true)"
  case ",$OLD," in *",$ORIGIN,"*) ORIGIN="$OLD";; esac
fi
ROOTENV=""; [ "$MP" = "$HOME/MacPanel" ] || ROOTENV="<key>MACPANEL_HOME</key><string>$(xml "$MP")</string>"
cat > "$AGENT.new" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array>
    <string>$(xml "$PANEL")/panel</string><string>serve</string><string>--addr</string><string>127.0.0.1:9100</string>
    <string>--hook-addr</string><string>127.0.0.1:9101</string><string>--origin</string><string>$(xml "$ORIGIN")</string><string>--ui</string><string>$(xml "$PANEL")/ui/dist</string>
  </array>
  <key>WorkingDirectory</key><string>$(xml "$PANEL")</string>
  <key>EnvironmentVariables</key><dict><key>PATH</key><string>$BREWP/bin:/usr/bin:/bin</string><key>HOME</key><string>$(xml "$HOME")</string>$ROOTENV</dict>
  <key>RunAtLoad</key><true/><key>KeepAlive</key><true/><key>ThrottleInterval</key><integer>30</integer>
  <!-- No ProcessType=Background: with it, every macpanel command that the panel starts takes about 3.5 times as long. -->
  <key>StandardOutPath</key><string>$(xml "$LOGS")/panel.log</string><key>StandardErrorPath</key><string>$(xml "$LOGS")/panel.log</string>
</dict></plist>
EOF
if [ -f "$AGENT" ] && ! cmp -s "$AGENT" "$AGENT.new"; then cp -p "$AGENT" "$AGENT.bak-$STAMP"; fi
mv "$AGENT.new" "$AGENT"
D="gui/$(id -u)"
launchctl enable "$D/$LABEL" 2>/dev/null || true   # a label that was ever disabled refuses bootstrap
if bash "$SRC/scripts/wait-jobs.sh" "  waiting for running panel jobs to finish (up to 30 minutes)"; then
  launchctl bootout "$D/$LABEL" 2>/dev/null || true
  LOADED=0
  for _ in 1 2 3 4 5 6 7 8; do  # bootout finishes in the background; a bootstrap that comes too early fails with "5: Input/output error"
    if ERR="$(launchctl bootstrap "$D" "$AGENT" 2>&1)"; then LOADED=1; break; fi
    sleep "${MACPANEL_RETRY_DELAY:-1}"
  done
  if [ "$LOADED" = 1 ]; then echo "  loaded"; else echo "  NOT loaded: $ERR"; NEXT+=("The panel LaunchAgent did not load. Log in on the Mac's screen (not only SSH) and run install.sh again"); fi
else
  echo "  NOT restarted: the job above is still running"; NEXT+=("The old panel is still running because it was busy. When its job is done: cd $PANEL && make deploy")
fi

say "Backup schedule and log rotation"
"$LAB" setup agents --lang en || NEXT+=("Install the backup schedule: macpanel setup agents")

if [ -n "$ICON" ]; then
  say "Menu bar icon"
  if [ "$MENUBAR" = 1 ]; then "$LAB" app install menubar || NEXT+=("The menu bar icon was not installed (reason above); the panel works without it. Try again: $OPS/scripts/macpanel app install menubar")
  else touch "$OFFERED"; echo "  skipped; to add it later: the Apps page, or $OPS/scripts/macpanel app install menubar"; fi
fi

# addsite.sh is shared with the panel and answers in Indonesian. The sentences that can appear for the panel's own site are translated here.
site_text() {
  sed -E -e 's/^mkcert gagal: /mkcert failed: /' -e 's/^config tidak valid, dibatalkan:$/nginx refused the configuration, so nothing was changed:/' \
    -e 's/^nginx tidak mau dimuat ulang, dibatalkan$/nginx did not reload, so nothing was changed/' \
    -e 's/^(.*) sudah dipakai sebagai domain tambahan situs (.*); lepaskan dulu di sana$/\1 is already an extra domain of the site \2; remove it there first/'
}
say "https://panel.$TLD in nginx"
"$LAB" setup certs --lang en || NEXT+=("Create the missing site certificates: macpanel setup certs")
if [ -e "$NGINX/sites/panel.conf" ]; then echo "  site already present"; "$LAB" setup upgrade --lang en || NEXT+=("Apply the changes outside the panel binary: macpanel setup upgrade")
elif OUT="$("$OPS/scripts/addsite.sh" panel 9100 2>&1)"; then echo "  site created"
else printf '%s\n' "$OUT" | site_text; NEXT+=("The panel site was not created (reason above). Then run: $OPS/scripts/addsite.sh panel 9100"); fi
# The files of this release can clash with what you changed yourself (e.g. client_max_body_size in panel.conf). The running nginx is not affected, but it would
# not start again after a reboot: all sites and the panel would be down. So the old files are put back, unless these files are not the cause.
if [ ${#SWAPPED[@]} -gt 0 ] && ! nginx -t >/dev/null 2>&1; then
  for f in "${SWAPPED[@]}"; do mv "$f" "$f.new"; cp -p "$f.bak.$STAMP" "$f"; done
  if nginx -t >/dev/null 2>&1; then
    echo "  nginx refused this release's version of these files together with your own changes; the previous ones are back: ${SWAPPED[*]}"
    NEXT+=("Your nginx changes clash with this release. Compare each file with its .new version, then run install.sh again: ${SWAPPED[*]}")
  else for f in "${SWAPPED[@]}"; do mv "$f.new" "$f"; done; fi
fi
if ERR="$(nginx -t 2>&1)"; then
  if pgrep -f 'nginx: master' >/dev/null; then nginx -s reload || NEXT+=("nginx is running but did not reload: brew services restart nginx")
  else "$BREWP/bin/brew" services start nginx || NEXT+=("Start nginx: brew services start nginx"); fi
else printf '%s\n' "$ERR" | grep -E 'emerg|error' | head -3 || true; NEXT+=("nginx refuses its configuration (message above). Fix the file it names, then run install.sh again"); fi
"$LAB" waf install >/dev/null 2>&1 || NEXT+=("Set up the site statistics and the WAF: macpanel waf install")

# DNS: the file is prepared without sudo. Port 53 and /etc/resolver need root: that is `macpanel dns lock`, printed as a next step. Once locked, this
# file is no longer read, so there is nothing to ask for.
DNSC="$BREWP/etc/dnsmasq.conf"
if ! grep -qE '^[[:space:]]*[^#[:space:]]' "$DNSC" 2>/dev/null; then  # missing, or the default example that is all comments
  if [ ! -f "$OPS/dnsmasq.conf" ]; then
    printf '# DNS lokal .%s. Hanya menjawab .%s, tidak meneruskan nama lain (bukan open resolver).\nport=53\nlisten-address=127.0.0.1\nbind-interfaces\nno-resolv\nno-hosts\ndomain-needed\naddress=/%s/127.0.0.1\n' "$TLD" "$TLD" "$TLD" > "$OPS/dnsmasq.conf"
  fi
  if [ -e "$DNSC" ] || [ -L "$DNSC" ]; then mv "$DNSC" "$DNSC.bak.$STAMP"; fi
  ln -s "$OPS/dnsmasq.conf" "$DNSC"; echo "  $DNSC -> $OPS/dnsmasq.conf"
elif [ ! -e "${MACPANEL_DNS_DIR:-/Library/MacPanelDNS}" ] && ! grep -q "^address=/$TLD/" "$DNSC"; then NEXT+=("Your dnsmasq.conf has no rule for .$TLD: echo 'address=/$TLD/127.0.0.1' >> $DNSC"); fi

if [ "$WITH" = recommended ]; then
  say "Usual stack: $(stack_text)"
  "$LAB" setup stack --php "$PHPV" --db "$DB" --yes --lang en || NEXT+=("Part of the stack failed (see above). Run again: macpanel setup stack --php $PHPV --db $DB --yes")
fi

# Guided finish: the password is typed by you into the panel's own prompt; this script never sees it. The panel explains a rejected password and
# asks again. An account that is still missing afterwards is one of the TODO lines of the check below.
if [ -t 0 ] && [ -z "$("$PANEL/panel" user list 2>/dev/null || true)" ]; then
  echo; a=""; read -r -p "Create the admin account now? [Y/n] " a || true
  if [[ ! "$a" =~ ^[Nn]$ ]]; then
    u=""
    for _ in 1 2 3; do
      read -r -p "Admin username: " u || { u=""; break; }
      if [[ "$u" =~ ^[a-z][a-z0-9_-]{2,31}$ ]]; then break; fi   # same as NameRE in internal/accounts
      echo "Not accepted: 3-32 characters, lowercase letters, digits, - or _, starting with a letter."; u=""
    done
    if [ -z "$u" ]; then echo "No account was created: no valid username."
    else
      echo "Keep your phone ready: after the password you see a QR code for your authenticator app and ten recovery codes, only once."
      "$PANEL/panel" user add "$u" || echo "The admin account was NOT created (reason above)."
    fi
  fi
fi

say "Check"
RC=0; "$LAB" setup check --wait "${MACPANEL_CHECK_WAIT:-40}" --lang en || RC=1

# Only what is left to do. Running this again is how the panel is updated, so what is already installed is not offered again.
any_of() { local p; for p in "$@"; do if [ -e "$p" ]; then return 0; fi; done; return 1; }
[ "$MP" = "$HOME/MacPanel" ] || grep -qs MACPANEL_HOME "$HOME/.zprofile" "$HOME/.zshrc" "$HOME/.zshenv" || NEXT+=("You use a custom folder. Add to ~/.zprofile so 'macpanel' finds it: export MACPANEL_HOME='$MP'")
[ "$WITH" = recommended ] || any_of "$BREWP"/opt/php* "$BREWP"/opt/mariadb* "$BREWP"/opt/mysql* "$BREWP"/opt/postgresql* || NEXT+=("Optional, PHP + database + Redis + runtimes: macpanel setup stack   (shows the list first)")
if [ -d "$MP/server/saved-agents" ]; then NEXT+=("Workers and cron jobs saved by 'macpanel uninstall' can be put back: macpanel setup workers"); fi
[ -n "$HADUSERS" ] || NEXT+=("Restoring from a backup? macpanel restore plan /Volumes/<disk>/macmini-backup")
while IFS= read -r l; do [ -z "$l" ] || NEXT+=("$l"); done <<<"$("$LAB" setup old-name --lang en 2>/dev/null || true)"
if [ ${#NEXT[@]} -gt 0 ]; then
  say "Steps left for you (besides the TODO lines above)"
  i=1; for n in "${NEXT[@]}"; do echo "  $i. $n"; i=$((i+1)); done
fi
echo
if [ "$RC" != 0 ]; then echo "NOT FINISHED: the check above shows what failed and what to do. Running install.sh again is safe."; exit 1; fi
echo "$VERSION is running."
if [ -n "$("$PANEL/panel" user list 2>/dev/null || true)" ]; then echo "Open https://panel.$TLD"; else echo "Create the admin account (TODO above), then open https://panel.$TLD"; fi
