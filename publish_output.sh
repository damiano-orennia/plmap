#!/bin/sh
# Keep the newest output zip per state on the `outputs` branch of the GitHub repo.
#
#   sh tools/publish_output.sh NEW_RELEASE.zip [REPO_URL]
#
# GitHub refuses files over 100 MB, so each zip is stored as numbered 90 MB parts plus a SHA-256 checksum:
#   outputs/<name>/<name>.zip.part-00, .part-01, ...   and   <name>.zip.sha256
# Rebuild a zip with join.sh (Linux/macOS) or join.ps1 (Windows), both written into each folder.
#
# The state is the file name's prefix before "_power_lines" (PA, NV, ...). After adding NEW, only the newest
# release of that state is kept (newest = most recently added, recorded in outputs/HISTORY.txt). The branch is
# rebuilt as a single commit and force-pushed, so old parts do not accumulate in the repository.
set -eu
NEW="$1"; REPO="${2:-https://github.com/damiano-orennia/plmap}"
NAME=$(basename "$NEW" .zip); STATE=${NAME%%_power_lines*}
W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
if git ls-remote --exit-code --heads "$REPO" outputs >/dev/null 2>&1; then
  git clone -q --depth 1 --branch outputs "$REPO" "$W/r"
else
  git init -q "$W/r"; git -C "$W/r" remote add origin "$REPO"; mkdir -p "$W/r/outputs"; : > "$W/r/outputs/HISTORY.txt"
fi
O="$W/r/outputs"
rm -rf "${O:?}/$NAME"; mkdir -p "$O/$NAME"
split -b 90m -d "$NEW" "$O/$NAME/$NAME.zip.part-"
(cd "$(dirname "$NEW")" && sha256sum "$NAME.zip") > "$O/$NAME/$NAME.zip.sha256"
cat > "$O/$NAME/join.sh" <<EOF
#!/bin/sh
# Rebuild $NAME.zip from its parts and check it.
cd "\$(dirname "\$0")" && cat $NAME.zip.part-* > $NAME.zip && sha256sum -c $NAME.zip.sha256
EOF
cat > "$O/$NAME/join.ps1" <<EOF
# Rebuild $NAME.zip from its parts and check it (PowerShell, run in this folder).
\$parts = Get-ChildItem -Filter "$NAME.zip.part-*" | Sort-Object Name
\$out = [IO.File]::Create("\$PWD\\$NAME.zip")
foreach (\$p in \$parts) { \$b = [IO.File]::ReadAllBytes(\$p.FullName); \$out.Write(\$b, 0, \$b.Length) }
\$out.Close()
\$want = (Get-Content "$NAME.zip.sha256").Split(" ")[0]
\$got = (Get-FileHash "$NAME.zip" -Algorithm SHA256).Hash.ToLower()
if (\$want -eq \$got) { "OK: $NAME.zip" } else { "CHECKSUM MISMATCH: $NAME.zip" }
EOF
grep -vx "$STATE $NAME" "$O/HISTORY.txt" > "$W/h" || true; echo "$STATE $NAME" >> "$W/h"; mv "$W/h" "$O/HISTORY.txt"
# keep only the newest of this state (all releases stay on the laptop backup folder)
grep "^$STATE " "$O/HISTORY.txt" | head -n -1 | while read -r _s old; do rm -rf "${O:?}/$old"; done
grep -v "^$STATE " "$O/HISTORY.txt" > "$W/h" || true
grep "^$STATE " "$O/HISTORY.txt" | tail -n 1 >> "$W/h"; mv "$W/h" "$O/HISTORY.txt"
{ echo "# Output releases (newest per state)"; echo
  echo "Each folder holds one release zip split into 90 MB parts. To rebuild it, download the folder and run"
  echo "\`join.ps1\` (Windows PowerShell) or \`sh join.sh\` (Linux/macOS); both check the SHA-256."; echo
  while read -r s n; do echo "- $s: $n"; done < "$O/HISTORY.txt"; } > "$W/r/README.md"
cd "$W/r"; git checkout -q --orphan new; git add -A
git -c user.name="plmap backup" -c user.email="noreply@orennia.invalid" commit -q -m "outputs: add $NAME (keep newest per state)"
git push -q -f origin new:outputs
echo "published $NAME; kept: $(tr '\n' ' ' < "$O/HISTORY.txt")"
