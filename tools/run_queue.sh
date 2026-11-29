#!/bin/sh
# Single-machine queue: run counties one after another with `plmap all`, resumable.
#
#   sh tools/run_queue.sh config/PA.yaml queue.txt done.txt [workers]
#
# queue.txt  one county key per line (lines starting with # are ignored)
# done.txt   finished counties are appended here; they are skipped on the next call
# A file named PAUSE next to done.txt stops the queue before the next county.
# Safe to re-run after a crash or timeout: finished tiles are kept, so a county continues where it stopped.
# Optional per-county config: if <config dir>/<STATE>_<county>.yaml exists it is used for that county
# (e.g. PA_philadelphia.yaml with urban_rule: true).
#
# For a whole state on many machines use one job per county instead (docs/RUNBOOK.md, "Scaling out").
set -u
CFG=$1; QUEUE=$2; DONE=$3; WORKERS=${4:-0}
CDIR=$(dirname "$CFG"); STATE=$(basename "$CFG" .yaml)
touch "$DONE"
for c in $(grep -v '^#' "$QUEUE"); do
  grep -qx "$c" "$DONE" && continue
  [ -f "$(dirname "$DONE")/PAUSE" ] && { echo PAUSED; exit 0; }
  cfg=$CFG; [ -f "$CDIR/${STATE}_$c.yaml" ] && cfg="$CDIR/${STATE}_$c.yaml"
  echo "$(date -u +%FT%TZ) start $c ($cfg)"
  if python -m plmap all -c "$cfg" --county "$c" --workers "$WORKERS"; then
    echo "$c" >> "$DONE"; echo "$(date -u +%FT%TZ) finished $c"
  else
    echo "$(date -u +%FT%TZ) FAILED $c"; exit 1
  fi
done
echo ALL_DONE
