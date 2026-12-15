#!/usr/bin/env sh
# Creates or updates the least-privilege MongoDB accounts (cap_app, cap_backup)
# on a running deployment, e.g. one whose data volume predates them. A fresh
# volume gets them automatically. Idempotent; also rotates their passwords to
# the current MONGO_APP_PASSWORD / MONGO_BACKUP_PASSWORD.
#
#   COMPOSE="docker compose -f docker-compose.yml -f docker-compose.prod.yml" ops/mongo-users.sh
set -eu
export MSYS_NO_PATHCONV=1
COMPOSE=${COMPOSE:-docker compose -f docker-compose.yml -f docker-compose.prod.yml}
$COMPOSE exec -T mongo sh -c 'mongosh --quiet --username "$MONGO_INITDB_ROOT_USERNAME" --password "$MONGO_INITDB_ROOT_PASSWORD" --authenticationDatabase admin /docker-entrypoint-initdb.d/10-users.js'
