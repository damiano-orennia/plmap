#!/bin/sh
# Small backup of everything needed to resume a state run, without the large rebuildable caches.
#
#   sh tools/backup.sh REPO_DIR RUN_DIR OUT.zip [SECRET_FILE]
#
# REPO_DIR   this repository (code, docs, configs, notes)
# RUN_DIR    the run folder: configs, queue / done lists, logs, release notes, check images, and
#            <workdir>/<STATE>/output/snap_<county>.geojson (each finished county's packaged lines)
# OUT.zip    the backup (Confidential: it contains source code)
# SECRET_FILE optional file holding a secret (e.g. the Mapillary token): the backup is deleted if it contains it.
#
# Not included (rebuildable): lidar tiles and caches, downloaded inputs, package caches. Restore = unzip, install,
# then build on the last release with `base:` (docs/RUNBOOK.md section 6b).
# Keep copies outside the machine that runs plmap: workspaces and spot instances can be reset without warning.
set -eu
REPO=$1; RUN=$2; OUT=$3; SECRET=${4:-}
rm -f "$OUT"
( cd "$(dirname "$REPO")" && zip -q -r "$OUT" "$(basename "$REPO")" -x '*/work/*' '*/__pycache__/*' '*.egg-info/*' '*/.pytest_cache/*' '*/.ruff_cache/*' )
( cd "$(dirname "$RUN")" && R=$(basename "$RUN") && \
  zip -q -r "$OUT" "$R" -i "$R/*.yaml" "$R/*.txt" "$R/*.sh" "$R/*.md" "$R/*.log" "$R/pkg_keep_jpg/*" "$R/work/*/output/snap_*.geojson" )
if [ -n "$SECRET" ] && unzip -p "$OUT" | grep -qaF -f "$SECRET"; then
  echo "secret found in backup; deleted" >&2; rm -f "$OUT"; exit 3
fi
ls -l "$OUT"
