#!/usr/bin/env sh
# Restore a backup written by ops/backup.sh into a running compose stack.
#
#   ops/restore.sh <backup-dir> <stamp>
#
# Verifies the SHA-256 manifest first and stops on any mismatch. The
# database is restored with --drop, so collections present in the backup
# replace the current ones. Upload files are extracted over the upload
# volume. Restart the API afterwards so it re-checks indexes at start-up.
# Test restores belong in an isolated compose project, e.g.
#   COMPOSE="docker compose -p cat-restore-test" ops/restore.sh backups <stamp>
set -eu
# Git Bash on Windows would rewrite container paths such as /data/uploads.
export MSYS_NO_PATHCONV=1
COMPOSE=${COMPOSE:-docker compose}
DIR=${1:?backup directory}
STAMP=${2:?backup stamp}
DB=${MONGO_DB:-cap}

( cd "$DIR" && sha256sum -c "$STAMP-SHA256SUMS" )

if [ -n "${MONGO_DUMP_URI:-}" ]; then
  $COMPOSE exec -T mongo mongorestore --quiet --uri "$MONGO_DUMP_URI" --nsInclude "$DB.*" --drop --archive --gzip < "$DIR/$STAMP-mongo.archive.gz"
else
  $COMPOSE exec -T mongo mongorestore --quiet --nsInclude "$DB.*" --drop --archive --gzip < "$DIR/$STAMP-mongo.archive.gz"
fi
$COMPOSE exec -T api tar -C /data/uploads -xzf - < "$DIR/$STAMP-uploads.tar.gz"
$COMPOSE restart api
echo "restored $STAMP"
