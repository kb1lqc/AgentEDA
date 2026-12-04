#!/usr/bin/env bash
# `claude plugin validate --strict` on the marketplace and the plugin, except for one accepted warning:
# plugin.json carries no `version`, so Claude Code versions the plugin by commit (every merge to main is an update).
# Any other warning fails, as under --strict.
set -u
rc=0
for d in . plugin; do
  out=$(claude plugin validate "$d" 2>&1) || rc=1
  echo "$out"
  # warning lines follow a "⚠ Found N warning" header; the "Provides:" list also uses the ❯ marker
  if echo "$out" | awk '/^⚠/ {w=1; next} w && /^ *❯/ {print; next} {w=0}' | grep -v 'No version specified' | grep -q .; then rc=1; fi
done
exit $rc
