# Shared by backup.sh and restore.sh (sourced, not run).
#
# in_mongo ACCOUNT COMMAND...  runs COMMAND in the mongo container. When the
# deployment has the least-privilege accounts (infra/mongo/init/10-users.js),
# it authenticates as cap_backup (ACCOUNT=backup) or cap_app (ACCOUNT=app)
# with the password from the container's own environment, so no password
# passes through this shell. Without them (development) it runs
# unauthenticated.
in_mongo() {
  account=$1
  shift
  $COMPOSE exec -T -e RECOUNT="${RECOUNT:-}" mongo sh -c '
    account=$1; shift
    if [ "$account" = app ]; then user=cap_app; pass=${MONGO_APP_PASSWORD:-}
    else user=cap_backup; pass=${MONGO_BACKUP_PASSWORD:-}; fi
    if [ -n "$pass" ]; then
      set -- "$@" --username "$user" --password "$pass" --authenticationDatabase admin
    fi
    exec "$@"' in_mongo "$account" "$@"
}

now_ms() { date +%s%3N; }
