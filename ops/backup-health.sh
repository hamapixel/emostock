#!/bin/sh
# Read-only health check: the scheduler is alive and at least one validated
# archive exists. A failed latest backup remains visible as unhealthy.
set -eu
CONTROL=${1:-/backup-control}
DIR=${2:-/backups}
now=$(date +%s)
recent() {
  ts=$(stat -c %Y "$CONTROL/$1" 2>/dev/null) || return 1
  [ "$ts" -le "$now" ] && [ $((now-ts)) -lt "$2" ]
}
recent ready 120 || recent working 21600 || exit 1
[ "$(cat "$CONTROL/status" 2>/dev/null)" = ok ] || exit 1
for file in "$DIR"/emostock-????????T??????Z.dump; do
  [ -f "$file" ] && [ ! -L "$file" ] && [ -s "$file" ] && exit 0
done
exit 1
