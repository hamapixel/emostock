#!/bin/sh
# Run without Docker or real commercial data.
set -eu
SCRIPT="$(dirname "$0")/backup-health.sh"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT HUP INT TERM
mkdir "$tmp/control" "$tmp/backups"
control="$tmp/control"
backups="$tmp/backups"
check_good() { sh "$SCRIPT" "$control" "$backups"; }
check_bad() {
  if sh "$SCRIPT" "$control" "$backups"; then
    echo "Expected unhealthy" >&2; exit 1
  fi
}
check_bad
touch "$control/ready"
check_bad
printf 'ok\n' > "$control/status"
check_bad
archive="$backups/emostock-20261225T165900Z.dump"
touch "$archive"
check_bad
printf 'fixture' > "$archive"
check_good
printf 'error\n' > "$control/status"
check_bad
printf 'ok\n' > "$control/status"
touch -t 200001010000 "$control/ready"
check_bad
rm "$control/ready"
check_bad
touch "$control/working"
check_good
rm "$control/working" "$archive"
touch "$control/ready"
printf 'fixture' > "$tmp/outside"
ln -s "$tmp/outside" "$archive"
check_bad
echo "Backup healthcheck: 10 scenarios OK"
