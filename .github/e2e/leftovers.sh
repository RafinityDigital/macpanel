#!/bin/bash
# List what MacPanel left behind on this Mac. No output and exit 0 = clean. It only reads and changes nothing.
# Used by e2e.yml before the installation (to prove that the runner is really clean) and after `macpanel uninstall --level 3`.
set -u
shopt -s nullglob
B=${MACPANEL_BREW_PREFIX:-/opt/homebrew}
dirty=0
left() { echo "left behind: $*"; dirty=1; }

while read -r l; do left "LaunchAgent $l is still loaded"; done < <(launchctl list | awk '{print $3}' | grep -E '^com\.(macminiops|lab)\.')
for f in "$HOME"/Library/LaunchAgents/com.{macminiops,lab}.*; do left "$f"; done
for f in "$HOME/MacPanel" "$HOME/.config/macminiops" "$HOME/.cache/macpanel" "$HOME/Applications/MacPanel.app" "$HOME/Library/Preferences/com.macminiops.menubar.plist" "$B/bin/macpanel" "$B/bin/lab" "$B/bin/panelctl" "$B/var/run/macpanel-site" "$B/var/run/macpanel-inspect" "$B/var/log/nginx/macpanel-forms.log" "$HOME/Library/Caches/macpanel-bait" /etc/resolver/lab /Library/MacPanelTun /Library/MacPanelDNS /Library/LaunchDaemons/com.macminiops.dnsmasq.plist; do
  if [ -e "$f" ] || [ -L "$f" ]; then left "$f"; fi
done
if [ -L "$B/etc/nginx/nginx.conf" ]; then left "$B/etc/nginx/nginx.conf still links to the panel folder"; fi
for p in 80 443 3306 3307 5432 6379 9100 9101; do
  if nc -z 127.0.0.1 "$p" > /dev/null 2>&1; then left "port $p is still served"; fi
done
if security find-generic-password -a panel -s panel-totp-key > /dev/null 2>&1; then left "the 2FA key in the Keychain"; fi
exit "$dirty"
