#!/bin/sh
# Dedicated PostgreSQL 17 client (LF line endings), one writer, immutable completed file names.
set -eu
umask 077
export PGHOST="${POSTGRES_HOST:-db}" PGPORT="${POSTGRES_PORT:-5432}" PGUSER="$POSTGRES_USER" PGPASSWORD="$POSTGRES_PASSWORD"
DIR=/backups
CONTROL=/backup-control
INTERVAL=${BACKUP_INTERVAL_SECONDS:-86400}
case "$INTERVAL" in ''|*[!0-9]*) echo "Intervalle invalide"; exit 1;; esac
[ "$INTERVAL" -ge 300 ] || { echo "Intervalle minimum : 300 secondes"; exit 1; }
# Both containers use UID 1000. Private named volume and host directory.
mkdir -p "$DIR" "$CONTROL"
chown 1000:1000 "$DIR" "$CONTROL"
chmod 700 "$DIR" "$CONTROL"
mark() { printf '%s\n' "$2" > "$CONTROL/.$1.tmp"; chown 1000:1000 "$CONTROL/.$1.tmp"; chmod 600 "$CONTROL/.$1.tmp"; mv -f "$CONTROL/.$1.tmp" "$CONTROL/$1"; }
backup() {
  name="emostock-$(date -u +%Y%m%dT%H%M%SZ).dump"
  tmp="$DIR/.$name.tmp"
  mark working 1
  # A dump is published only after pg_dump and pg_restore's archive inspection succeed.
  if pg_dump --format=custom --no-owner --no-privileges --file="$tmp" --dbname="$POSTGRES_DB" && pg_restore --list "$tmp" >/dev/null; then
    if chown 1000:1000 "$tmp" && chmod 600 "$tmp" && mv "$tmp" "$DIR/$name"; then
      mark status ok
      mark last_success "$(date +%s)"
      echo "Sauvegarde terminée : $name"
      # Preserve at least the latest validated archive. Delete only our exact archive names.
      find "$DIR" -maxdepth 1 -type f -name 'emostock-????????T??????Z.dump' -mtime +30 ! -name "$name" -delete
      count=0
      # Filenames have a fixed UTC timestamp and cannot contain whitespace.
      for file in $(find "$DIR" -maxdepth 1 -type f -name 'emostock-????????T??????Z.dump' | sort -r); do
        count=$((count+1))
        if [ "$count" -gt 60 ] && [ "$file" != "$DIR/$name" ]; then rm -f "$file"; fi
      done
    else
      rm -f "$tmp"
      mark status error
    fi
  else
    rm -f "$tmp"
    mark status error
    echo "Échec de la sauvegarde ; sauvegardes précédentes conservées." >&2
  fi
  rm -f "$CONTROL/working"
}
restore() {
  # Restore only to a NEW database. Never delete/overwrite the live database.
  file="${1:-}"; target="${2:-}"
  printf '%s\n' "$file" | grep -Eq '^emostock-[0-9]{8}T[0-9]{6}Z\.dump$' || { echo "Nom de fichier invalide"; exit 1; }
  printf '%s\n' "$target" | grep -Eq '^[a-z][a-z0-9_]{2,50}$' || { echo "Nom de nouvelle base invalide"; exit 1; }
  [ "$target" != "$POSTGRES_DB" ] || { echo "La base actuelle est protégée."; exit 1; }
  [ -f "$DIR/$file" ] && [ ! -L "$DIR/$file" ] || { echo "Archive introuvable"; exit 1; }
  pg_restore --list "$DIR/$file" >/dev/null
  # createdb fails if the name exists; therefore no existing database can be overwritten.
  createdb --maintenance-db=postgres "$target"
  if pg_restore --exit-on-error --single-transaction --no-owner --no-privileges --dbname="$target" "$DIR/$file" && psql --dbname="$target" --no-psqlrc -v ON_ERROR_STOP=1 -Atc 'SELECT count(*) FROM django_migrations' >/dev/null; then
    # Sessions are deliberately invalidated on restoration.
    psql --dbname="$target" --no-psqlrc -v ON_ERROR_STOP=1 -c 'DELETE FROM django_session;' >/dev/null
    echo "Base restaurée : $target. La base actuelle est intacte. Vérifiez avant de changer POSTGRES_DB."
  else
    echo "Restauration incomplète : la base actuelle reste intacte. Inspectez/supprimez manuellement la nouvelle base $target." >&2
    exit 1
  fi
}
case "${1:-schedule}" in
  restore) restore "${2:-}" "${3:-}"; exit 0;;
  schedule) ;;
  *) echo "Usage : schedule | restore FICHIER NOUVELLE_BASE"; exit 1;;
esac
# Restart safely after abrupt shutdown. Only the scheduler calls backup().
rm -f "$CONTROL/working" "$DIR"/.emostock-*.dump.tmp
mark ready 1
last_attempt=0
while :; do
  mark ready 1
  now=$(date +%s)
  last=0
  if [ -f "$CONTROL/last_success" ]; then last=$(cat "$CONTROL/last_success"); fi
  case "$last" in ''|*[!0-9]*) last=0;; esac
  if [ -f "$CONTROL/request" ]; then
    rm -f "$CONTROL/request"
    # Protect disk from repeated clicks; avoid replacing a recent file.
    if [ $((now-last)) -ge 60 ]; then backup; fi
    last_attempt=$now
  elif [ $((now-last)) -ge "$INTERVAL" ] && [ $((now-last_attempt)) -ge 300 ]; then
    backup
    last_attempt=$now
  fi
  sleep 10
done
