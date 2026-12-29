#!/bin/bash
# Installs MacPanel on a Mac with Apple Silicon (M1 or newer):
#
#   /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/RafinityDigital/macpanel/stable/get.sh)"
#
# What it does, in this order:
#   1. checks that MacPanel can run on this Mac
#   2. offers to install Homebrew when it is missing, with the official installer from brew.sh
#   3. downloads the code of the newest release (with git) to ~/MacPanel/server/panel
#   4. starts install.sh from that folder, which shows its plan and asks before it installs anything
# It never uses sudo and never asks for a password. Homebrew's own installer does ask for your Mac password.
#
# Options go to install.sh, after "--":   /bin/bash -c "$(curl -fsSL ...)" -- --with recommended
#   --dry-run   only say what would happen     --yes   do not ask (Homebrew is still asked about)
# Environment: MACPANEL_HOME (default ~/MacPanel). MACPANEL_CLONE_URL (https or this Mac itself) and MACPANEL_BREW_PREFIX are for the tests only.
#
# Everything is inside functions and the last line starts it, so a download that was cut off does nothing.

die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
say() { printf '\n==> %s\n' "$*"; }

check_mac() {
  [ "$(uname -s)" = Darwin ] || die "MacPanel only works on macOS."
  if [ "$(uname -m)" != arm64 ]; then
    [ "$(sysctl -n hw.optional.arm64 2>/dev/null || true)" != 1 ] || die "this Terminal runs in Intel mode (Rosetta), where Homebrew refuses to work. Put 'arch -arm64' in front of the command and run it again. Nothing was changed."
    die "this Mac has an Intel processor. MacPanel only works on a Mac with Apple Silicon (M1 or newer). Nothing was changed."
  fi
  [ "$(id -u)" != 0 ] || die "do not run this as root or with sudo. Run it as the user who will use MacPanel."
  [[ "$ROOT" =~ ^/[A-Za-z0-9._/@+-]+$ ]] || die "the work folder must be an absolute path without spaces or special characters: $ROOT"
}

# The folder that the panel of this user runs from, whatever MACPANEL_HOME says now. Its LaunchAgent is gone after 'macpanel uninstall'.
installed_in() {
  local at
  at="$(/usr/libexec/PlistBuddy -c 'Print :WorkingDirectory' "$HOME/Library/LaunchAgents/com.macminiops.panel.plist" 2>/dev/null)" || return 1
  [ -x "$at/panel" ] && echo "$at"
}

get_homebrew() {
  local answer="" script
  say "Homebrew is missing"
  echo "MacPanel gets nginx and other programs from Homebrew, the usual package manager for macOS (https://brew.sh)."
  echo "Its official installer can run now. It shows what it will do and asks for your Mac password itself; MacPanel does not see that password."
  [ "$TTY" != /dev/null ] || die "there is no terminal to ask you on, and --yes does not cover Homebrew. Install it from https://brew.sh, then run this again. Nothing was changed."
  read -r -p "Install Homebrew now? [y/N] " answer < "$TTY" || true
  [[ "$answer" =~ ^[Yy]([Ee][Ss])?$ ]] || die "MacPanel needs Homebrew, so it was not installed. Nothing was changed."
  script="$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)" || die "the Homebrew installer could not be downloaded. Check the internet connection, then run this again."
  /bin/bash -c "$script" < "$TTY" || die "Homebrew was not installed (see above). Run this again when that is solved."
  [ -x "$BREW/bin/brew" ] || die "Homebrew is still not in $BREW. Install it from https://brew.sh, then run this again."
  echo "To use 'brew' and 'macpanel' in Terminal later, run the commands that Homebrew printed under \"Next steps\"."
}

# A clone that was cut off: no commit yet, or files of the release are missing.
unfinished() {
  git -C "$PANEL" rev-parse -q --verify HEAD >/dev/null 2>&1 || return 0
  [ -n "$(git -C "$PANEL" status --porcelain --untracked-files=no | sed -n '/^D/p;/^.D/p')" ]
}

get_code() {
  local origin aside
  if [ -e "$PANEL/.git" ]; then
    origin="$(git -C "$PANEL" remote get-url origin 2>/dev/null || true)"
    [ "${origin%.git}" = "${URL%.git}" ] || die "$PANEL is a copy from another address (${origin:-none}). To install that one, run its own install.sh. Nothing was changed."
    if unfinished; then
      aside="$PANEL.unfinished-$(date +%Y%m%d-%H%M%S)"
      mv "$PANEL" "$aside"
      echo "The code in $PANEL was not complete, probably a download that was cut off. It was moved to $aside; delete that when you do not need it."
    else
      say "Using the code that is already in $PANEL"
      # Newest release, when the code follows it and was never changed. Otherwise it stays as it is.
      if [ "$(git -C "$PANEL" symbolic-ref -q --short HEAD)" = stable ] && [ -z "$(git -C "$PANEL" status --porcelain --untracked-files=no)" ]; then
        git -C "$PANEL" pull -q --ff-only --tags origin stable < /dev/null || die "the newest release could not be downloaded. Check the internet connection, then run this again."
      fi
      return
    fi
  elif [ -d "$PANEL" ] && [ -z "$(ls -A "$PANEL")" ]; then rmdir "$PANEL"
  elif [ -e "$PANEL" ] || [ -L "$PANEL" ]; then die "$PANEL already exists and is not a download of MacPanel. Move it away, then run this again. Nothing was changed."
  fi
  say "Downloading MacPanel to $PANEL"
  mkdir -p "$ROOT/server"
  # Into a folder of its own first, so that $PANEL is either whole or not there.
  rm -rf "$ROOT/server/.macpanel-download."*
  PART="$(mktemp -d "$ROOT/server/.macpanel-download.XXXXXX")"
  trap 'rm -rf "$PART"' EXIT
  git clone -q -b stable "$URL" "$PART/panel" < /dev/null || die "the download failed (see above). Check the internet connection, then run this again."
  mv "$PART/panel" "$PANEL"
  rm -rf "$PART"
}

main() {
  set -euo pipefail
  local yes=0 dry=0 a at tld
  # bash -c "..." --dry-run gives --dry-run to bash and not to this script: it would install for real.
  case "$0" in --?*) die "write -- before the options, like this: /bin/bash -c \"\$(curl ...)\" -- $0 $*";; esac
  for a in "$@"; do case "$a" in
    --yes|-y) yes=1;; --dry-run) dry=1;;
    -h|--help) echo "The options are those of install.sh: https://github.com/RafinityDigital/macpanel/blob/stable/install.sh"; exit 0;; esac; done
  ROOT="${MACPANEL_HOME:-$HOME/MacPanel}"; PANEL="$ROOT/server/panel"; BREW="${MACPANEL_BREW_PREFIX:-/opt/homebrew}"
  URL="${MACPANEL_CLONE_URL:-https://github.com/RafinityDigital/macpanel}"
  [[ "$URL" =~ ^(https://[A-Za-z0-9.-]+|http://(127\.0\.0\.1|localhost))(:[0-9]{1,5})?/[A-Za-z0-9._/-]+$ ]] || die "MACPANEL_CLONE_URL must be https, or http on this Mac: $URL"
  export MACPANEL_HOME="$ROOT" GIT_TERMINAL_PROMPT=0
  # Answers come from the terminal, also in `curl ... | bash`, where stdin is this script.
  TTY=/dev/null; if { : < /dev/tty; } 2>/dev/null; then TTY=/dev/tty; fi

  check_mac
  if at="$(installed_in)"; then
    tld="$(cat "$(dirname "$at")/tld" 2>/dev/null || echo lab)"
    echo "MacPanel is already installed in $at. Nothing was changed."
    echo "To update it, open the Updates page: https://panel.$tld/#/pembaruan"
    echo "If the panel does not open, repair it with: cd $at && ./install.sh"
    exit 0
  fi
  if [ "$dry" = 1 ]; then
    [ -x "$BREW/bin/brew" ] || echo "Would ask to install Homebrew from https://brew.sh (it is missing)."
    echo "Would download MacPanel from $URL (branch stable) to $PANEL, unless it is there already."
    echo "Would then run: ./install.sh $*"
    echo "Nothing was changed. install.sh shows its own plan and asks before it installs anything."
    exit 0
  fi
  [ "$TTY" != /dev/null ] || [ "$yes" = 1 ] || die "there is no terminal to ask you on. Run this in Terminal, or add --yes to install without questions. Nothing was changed."
  [ -x "$BREW/bin/brew" ] || get_homebrew
  xcode-select -p >/dev/null 2>&1 || die "the Command Line Tools are missing. Run 'xcode-select --install', wait until it finishes, then run this again."
  get_code
  cd "$PANEL"
  exec ./install.sh "$@" < "$TTY"
}

main "$@"
