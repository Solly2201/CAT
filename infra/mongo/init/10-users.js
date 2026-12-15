// CAT's MongoDB accounts, least privilege. Idempotent: creates or updates.
//
// Runs as the root account, which is used for nothing else:
//   * automatically on a fresh data volume (mounted into
//     /docker-entrypoint-initdb.d by docker-compose.prod.yml);
//   * on an existing deployment with ops/mongo-users.sh.
//
//   cap_app     readWrite on the application database only. The API cannot
//               read other databases, manage users or run admin commands.
//   cap_backup  backup and restore, plus fsync lock/unlock for a consistent
//               dump (ops/backup.sh).
const appDb = process.env.MONGO_APP_DB || "cap";
const appPassword = process.env.MONGO_APP_PASSWORD;
const backupPassword = process.env.MONGO_BACKUP_PASSWORD;

if (!appPassword || !backupPassword) {
  print("10-users.js: MONGO_APP_PASSWORD or MONGO_BACKUP_PASSWORD not set; no accounts changed");
} else {
  const admin = db.getSiblingDB("admin");

  const lockRole = {
    privileges: [{ resource: { cluster: true }, actions: ["fsync", "unlock"] }],
    roles: []
  };
  if (admin.getRole("capFsyncLock")) admin.updateRole("capFsyncLock", lockRole);
  else admin.createRole({ role: "capFsyncLock", ...lockRole });

  const upsert = (user, pwd, roles) => {
    if (admin.getUser(user)) admin.updateUser(user, { pwd, roles });
    else admin.createUser({ user, pwd, roles });
    print(`10-users.js: ${user} ready`);
  };

  upsert("cap_app", appPassword, [{ role: "readWrite", db: appDb }]);
  upsert("cap_backup", backupPassword, [
    { role: "backup", db: "admin" },
    { role: "restore", db: "admin" },
    { role: "capFsyncLock", db: "admin" }
  ]);
}
