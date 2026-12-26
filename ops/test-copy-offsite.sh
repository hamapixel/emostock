#!/bin/sh
set -eu
SCRIPT="$(dirname "$0")/copy-offsite.sh"
temp=$(mktemp -d)
trap 'rm -rf "$temp"' EXIT
mkdir "$temp/bin" "$temp/dumps"
export LOG="$temp/log"
export MODE=crypt
cat > "$temp/bin/rclone" <<'STUB'
#!/bin/sh
case "$1" in
  listremotes) printf 'client: %s\n' "$MODE";;
  copy|cryptcheck)
    printf '%s\n' "$1" >> "$LOG"
    shift 3
    [ "$1" = "--files-from-raw" ]
    cat "$2" >> "$LOG"
    if [ "${FAIL:-}" = 1 ]; then exit 1; fi
    ;;
  *) exit 1;;
esac
STUB
chmod 700 "$temp/bin/rclone"
PATH="$temp/bin:$PATH"
export PATH
printf 'dump' > "$temp/dumps/emostock-20261226T110000Z.dump"
printf 'partial' > "$temp/dumps/.emostock-20261226T110001Z.dump.tmp"
printf 'bad' > "$temp/dumps/emostock-xxxxxxxxTxxxxxxZ.dump"
ln -s "$temp/dumps/emostock-20261226T110000Z.dump" "$temp/dumps/emostock-20261226T120000Z.dump"
touch "$temp/dumps/emostock-20261226T130000Z.dump"
sh "$SCRIPT" "$temp/dumps" client
[ "$(grep -c '^emostock-20261226T110000Z.dump$' "$LOG")" = 2 ]
[ "$(wc -l < "$LOG")" = 4 ]
if MODE=s3 sh "$SCRIPT" "$temp/dumps" client; then exit 1; fi
if FAIL=1 sh "$SCRIPT" "$temp/dumps" client; then exit 1; fi
touch -t 200001010000 "$temp/dumps/emostock-20261226T110000Z.dump"
if sh "$SCRIPT" "$temp/dumps" client; then exit 1; fi
rm "$temp/dumps/emostock-20261226T110000Z.dump"
if sh "$SCRIPT" "$temp/dumps" client; then exit 1; fi
echo "Offsite copy: 5 scenarios OK (rclone simulated)"
