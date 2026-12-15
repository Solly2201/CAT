#!/usr/bin/env sh
# Restore a backup written by ops/backup.sh into a running compose stack.
#
#   ops/restore.sh <backup-dir> <stamp>
#
# Verifies the SHA-256 manifest first and stops on any mismatch. The
# database is restored with --drop, so collections present in the backup
# replace the current ones; upload files are extracted over the upload
# volume. Then petition signature counts are rebuilt from the signature
# rows and cross-collection references are checked (ops/check-consistency.js);
# the API restarts and re-checks its indexes. Run
# `node dist/scripts/storage-sweep.js` in the API container afterwards: it
# must report "missing": 0.
# Test restores belong in an isolated compose project, e.g.
#   COMPOSE="docker compose -p cat-restore-test" ops/restore.sh backups <stamp>
set -eu
export MSYS_NO_PATHCONV=1
COMPOSE=${COMPOSE:-docker compose}
DIR=${1:?backup directory}
STAMP=${2:?backup stamp}
DB=${MONGO_DB:-cap}
. "$(dirname "$0")/_mongo.sh"

( cd "$DIR" && sha256sum -c "$STAMP-SHA256SUMS" )

in_mongo backup mongorestore --quiet --nsInclude "$DB.*" --drop --archive --gzip < "$DIR/$STAMP-mongo.archive.gz"
$COMPOSE exec -T api tar -C /data/uploads -xzf - < "$DIR/$STAMP-uploads.tar.gz"
status=0
if ! RECOUNT=1 in_mongo app mongosh --quiet "$DB" --eval "$(cat "$(dirname "$0")/check-consistency.js")"; then
  echo "WARNING: the restored database has dangling references (see the counts above)" >&2
  status=1
fi
$COMPOSE restart api
echo "restored $STAMP"
exit $status
