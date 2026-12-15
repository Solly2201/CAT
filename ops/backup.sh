#!/usr/bin/env sh
# Back up CAT's state: the MongoDB database and the civic upload volume.
#
#   ops/backup.sh [output-dir]          (default ./backups)
#
# Run from the repository root against a running compose stack; for
# production set COMPOSE="docker compose -f docker-compose.yml -f
# docker-compose.prod.yml". Writes <stamp>-mongo.archive.gz,
# <stamp>-uploads.tar.gz and a SHA-256 manifest.
#
# Consistency (docs/OPERATIONS.md, section 4):
#   * The database is dumped under db.fsyncLock(), so the dump is one point
#     in time across collections. Writes wait (they do not fail) for the
#     length of the dump; the pause is printed. MONGO_LOCK=0 skips the lock.
#   * Photos are archived after the dump. A photo is stored before its
#     report is inserted and never deleted while referenced, so every photo
#     the dump references is in the archive; extra files are orphans that
#     `npm run storage:sweep` removes.
#
# Backups contain personal data (accounts, report locations and photos):
# store them encrypted, off the host, with the same access controls as the
# database. Corpus, index and model files are not included; they are
# rebuilt or downloaded (docs/OPERATIONS.md).
set -eu
# Git Bash on Windows would rewrite container paths such as /data/uploads.
export MSYS_NO_PATHCONV=1
COMPOSE=${COMPOSE:-docker compose}
OUT=${1:-./backups}
DB=${MONGO_DB:-cap}
LOCK=${MONGO_LOCK:-1}
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
. "$(dirname "$0")/_mongo.sh"
mkdir -p "$OUT"

locked=0
unlock() {
  if [ "$locked" = 1 ]; then
    in_mongo backup mongosh --quiet --eval 'db.fsyncUnlock().ok' >/dev/null
    locked=0
  fi
}
trap unlock EXIT
trap 'unlock; exit 130' INT TERM

if [ "$LOCK" = 1 ]; then
  start=$(now_ms)
  locked=1
  in_mongo backup mongosh --quiet --eval 'db.fsyncLock().ok' >/dev/null
fi
in_mongo backup mongodump --quiet --db "$DB" --archive --gzip > "$OUT/$STAMP-mongo.archive.gz"
if [ "$LOCK" = 1 ]; then
  unlock
  echo "database writes paused for $(( $(now_ms) - start )) ms"
fi

$COMPOSE exec -T api tar -C /data/uploads -czf - . > "$OUT/$STAMP-uploads.tar.gz"

( cd "$OUT" && sha256sum "$STAMP-mongo.archive.gz" "$STAMP-uploads.tar.gz" > "$STAMP-SHA256SUMS" )
echo "backup $STAMP written to $OUT"
cat "$OUT/$STAMP-SHA256SUMS"
