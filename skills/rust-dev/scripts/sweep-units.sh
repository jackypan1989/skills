#!/usr/bin/env bash
# Remove build units that cargo has not read for N days (Cargo 1.100+ layout:
# <target>/[<triple>/]<profile>/build/<pkg>/<hash>/). Dry run unless --delete is given.
#
# Usage: sweep-units.sh [--delete] [--days N] [target-dir]
#
# A unit keeps its fingerprint and its outputs in one directory, so removing it
# only makes cargo rebuild that unit. "Not read" relies on file access times: on
# a filesystem that doesn't record them (e.g. noatime), units still in use look
# old and get rebuilt. Run it while no cargo process is running.
set -euo pipefail

delete=0 days=14 target=target
while [ $# -gt 0 ]; do
  case "$1" in
    --delete) delete=1 ;;
    --days) days="${2:?--days needs a number}"; shift ;;
    -h|--help) sed -n '2,10s/^# \{0,1\}//p' "$0"; exit 0 ;;
    -*) echo "unknown option: $1" >&2; exit 2 ;;
    *) target="$1" ;;
  esac
  shift
done
case "$days" in ''|*[!0-9]*) echo "--days needs a whole number" >&2; exit 2 ;; esac
# Cargo writes this file into every target dir; refuse anything else.
[ -f "$target/CACHEDIR.TAG" ] || { echo "not a cargo target dir: $target" >&2; exit 2; }

units=0 stale=0 kb=0
while IFS= read -r fp; do
  units=$((units + 1))
  # Keep the unit if any fingerprint file was read or written in the last N days.
  [ -z "$(find "$fp" -type f \( -atime "-$days" -o -mtime "-$days" \) -print | head -n 1)" ] || continue
  unit="${fp%/fingerprint}"
  size=$(du -sk "$unit" | cut -f1)
  stale=$((stale + 1)) kb=$((kb + size))
  if [ "$delete" = 1 ]; then rm -rf -- "$unit"; else echo "$unit"; fi
done < <(find "$target" -type d -path '*/build/*/*/fingerprint' -prune -print)

if [ "$units" = 0 ]; then
  echo "no build units found: this target dir uses the pre-1.100 layout, use cargo-sweep" >&2
  exit 1
fi
[ "$delete" = 1 ] && verb=removed || verb="would remove"
echo "$verb $stale of $units units, $((kb / 1024)) MB"
