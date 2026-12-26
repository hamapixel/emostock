#!/bin/sh
# Linux VPS: copy only completed, nonempty dumps to a dedicated rclone crypt
# remote. No deletion or overwrite; verify remote integrity after copying.
set -eu
umask 077
[ "$#" -eq 2 ] || { echo "Usage: $0 DIRECTORY CRYPT_REMOTE_NAME" >&2; exit 2; }
source_dir=$1
remote=$2
[ -d "$source_dir" ] || { echo "Répertoire de sauvegarde introuvable" >&2; exit 2; }
printf '%s\n' "$remote" | grep -Eq '^[A-Za-z0-9_-]+$' || { echo "Nom de remote invalide" >&2; exit 2; }
remotes=$(rclone listremotes --long)
printf '%s\n' "$remotes" | awk -v name="$remote:" '$1 == name && $2 == "crypt" {ok=1} END {exit !ok}' ||
  { echo "Le remote doit être de type crypt (stockage externe chiffré)" >&2; exit 2; }
max_age=${OFFSITE_MAX_AGE_SECONDS:-10800}
case "$max_age" in ""|*[!0-9]*) echo "Âge maximum invalide" >&2; exit 2;; esac
[ "$max_age" -gt 0 ] || exit 2
latest=0
list=$(mktemp)
trap 'rm -f "$list"' EXIT
trap 'exit 1' HUP INT TERM
for file in "$source_dir"/emostock-????????T??????Z.dump; do
  [ -f "$file" ] && [ ! -L "$file" ] && [ -s "$file" ] || continue
  name=${file##*/}
  printf '%s\n' "$name" | grep -Eq '^emostock-[0-9]{8}T[0-9]{6}Z\.dump$' || continue
  timestamp=$(stat -c %Y "$file")
  if [ "$timestamp" -gt "$latest" ]; then latest=$timestamp; fi
  printf '%s\n' "$name" >> "$list"
done
[ -s "$list" ] || { echo "Aucune archive complète à copier" >&2; exit 1; }
# The remote must be dedicated to this one installation.
destination="$remote:emostock"
rclone copy "$source_dir" "$destination" --files-from-raw "$list" --immutable
rclone cryptcheck "$source_dir" "$destination" --files-from-raw "$list" --one-way
now=$(date +%s)
[ "$latest" -le "$now" ] && [ $((now-latest)) -le "$max_age" ] ||
  { echo "Copies vérifiées, mais aucune sauvegarde locale suffisamment récente." >&2; exit 1; }
echo "Copies chiffrées hors serveur vérifiées."
