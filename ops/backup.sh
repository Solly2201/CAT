#!/usr/bin/env sh
# Back up CAT's state: the MongoDB database and the civic upload volume.
#
#   ops/backup.sh [output-dir]          (default ./backups)
#
# Run from the repository root against a running compose stack. Set
# COMPOSE="docker compose -f docker-compose.yml -f docker-compose.prod.yml"
# for production, and MONGO_DUMP_URI when MongoDB requires authentication.
# Writes <stamp>-mongo.archive.gz, <stamp>-uploads.tar.gz and a SHA-256
# manifest. Backups contain personal data (accounts, report locations and
# photos): store them encrypted and with the same access controls as the
# database. Corpus, index and model files are not included; they are
# rebuilt or downloaded (see docs/OPERATIONS.md).
set -eu
# Git Bash on Windows would rewrite container paths such as /data/uploads.
export MSYS_NO_PATHCONV=1
COMPOSE=${COMPOSE:-docker compose}
OUT=${1:-./backups}
DB=${MONGO_DB:-cap}
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
mkdir -p "$OUT"

if [ -n "${MONGO_DUMP_URI:-}" ]; then
  $COMPOSE exec -T mongo mongodump --quiet --uri "$MONGO_DUMP_URI" --db "$DB" --archive --gzip > "$OUT/$STAMP-mongo.archive.gz"
else
  $COMPOSE exec -T mongo mongodump --quiet --db "$DB" --archive --gzip > "$OUT/$STAMP-mongo.archive.gz"
fi
$COMPOSE exec -T api tar -C /data/uploads -czf - . > "$OUT/$STAMP-uploads.tar.gz"

( cd "$OUT" && sha256sum "$STAMP-mongo.archive.gz" "$STAMP-uploads.tar.gz" > "$STAMP-SHA256SUMS" )
echo "backup $STAMP written to $OUT"
cat "$OUT/$STAMP-SHA256SUMS"
