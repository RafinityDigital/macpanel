#!/bin/bash
# Replace the panel process in launchd with the freshly built ./panel binary.
# Pitfall: do NOT use `launchctl kickstart -k` after a rebuild (EX_CONFIG 78); use bootout, then bootstrap, then wait.
set -euo pipefail
cd "$(dirname "$0")/.."
LABEL=com.macminiops.panel
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
U=$(id -u)
[ -x ./panel ] || { echo "there is no ./panel binary (run make build)"; exit 1; }
[ -f "$PLIST" ] || { echo "there is no LaunchAgent: $PLIST (run install.sh)"; exit 1; }
# Release changes outside the binary (nginx config of the panel site, a new LaunchAgent). A failure here does not cancel the deploy: the old ones keep working.
cli/macpanel setup upgrade || echo "WARNING: the changes outside the binary were not applied (see above). Try again: macpanel setup upgrade"
# Right before the panel is stopped, so that jobs started during the steps above are waited for as well.
bash scripts/wait-jobs.sh "waiting for the running jobs of the panel (30 minutes at most)" || { echo "FAILED: the jobs above are still running, so the old panel stays. Try again later, or cut those jobs off: DEPLOY_NOW=1 make deploy"; exit 1; }
launchctl bootout "gui/$U/$LABEL" 2>/dev/null || true
sleep 3
launchctl bootstrap "gui/$U" "$PLIST"
echo "waiting for the panel (120 seconds at most)..."
for i in $(seq 1 60); do
  code=$(curl -s -o /dev/null -m 3 -w '%{http_code}' http://127.0.0.1:9100/api/settings/public || true)
  [ "$code" = 200 ] && { echo "OK: the panel answers (200) after ~$((i*2)) seconds"; exit 0; }
  sleep 2
done
echo "FAILED: the panel did not answer within 120 seconds (see ~/Library/Logs/panel*.log)"; exit 1
