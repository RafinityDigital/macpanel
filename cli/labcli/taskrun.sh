#!/bin/bash
# Runs one worker or cron job and writes down when it started, when it ended and how. launchd only remembers the last exit code.
#   taskrun.sh <kind.name> <log file> <program> [arguments...]
# worker.py copies this file to ~/.config/macminiops/, outside the checkout: a panel update that is taken back must not take the tasks with it.
# History lines: "S <start>" and "E <start> <end> <exit code>", times in seconds. Recording must never stop the task itself, so its errors are ignored.
id=$1 log=$2
shift 2
dir="$HOME/Library/Logs/lab/history"
file="$dir/$id"
KEEP_BYTES=200000 KEEP_LINES=4000 KEEP_FAILED=300 KEEP_OUTPUT=20
size() { if [ -f "$1" ]; then wc -c <"$1" | tr -d " "; else echo 0; fi; }
umask 077
{
  mkdir -p "$dir"
  if [ "$(size "$file")" -gt "$KEEP_BYTES" ]; then
    # A job that runs every minute fills this in a day; its failures are kept longer than its successes.
    n=$(($(wc -l <"$file") - KEEP_LINES))
    { head -n "$n" "$file" | awk '$1 == "E" && $4 != 0' | tail -n "$KEEP_FAILED"; tail -n "$KEEP_LINES" "$file"; } >"$file.new" && mv -f "$file.new" "$file"
  fi
} 2>/dev/null
from=$(size "$log")
start=$(date +%s)
echo "S $start" 2>/dev/null >>"$file"
umask 022

child='' sig=''
pass() { sig=$1; [ -z "$child" ] || kill -s "$1" "$child" 2>/dev/null; }
trap 'pass TERM' TERM
trap 'pass INT' INT
trap 'pass HUP' HUP
trap 'pass QUIT' QUIT
"$@" &
child=$!
[ -z "$sig" ] || kill -s "$sig" "$child" 2>/dev/null
wait "$child"
code=$?
while kill -0 "$child" 2>/dev/null; do # a signal ends `wait` before the task has ended
  wait "$child"
  code=$?
done

umask 077
{
  echo "E $start $(date +%s) $code" >>"$file"
  # The last output of a failed run, so that it can still be read after the log has moved on. Not when it was told to stop.
  if [ "$code" -ne 0 ] && [ -z "$sig" ]; then
    now=$(size "$log")
    new=$((now >= from ? now - from : now)) # smaller than before: the log was rotated in between
    mkdir -p "$file.out"
    tail -c "$((new > 4000 ? 4000 : new))" "$log" >"$file.out/$start"
    ls "$file.out" | sort -rn | tail -n +$((KEEP_OUTPUT + 1)) | while read -r old; do rm -f "$file.out/$old"; done
  fi
} 2>/dev/null

# End the same way as the task, so that launchd reports what it would have reported without this script.
if [ "$code" -gt 128 ] && [ "$code" -le 159 ]; then
  trap - TERM INT HUP QUIT
  kill -s "$((code - 128))" $$ 2>/dev/null
fi
exit "$code"
