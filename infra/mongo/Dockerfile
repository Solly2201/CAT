FROM mongo:7.0
# Base image hardening (docs/PERFORMANCE.md, image scan):
#   * OS packages upgraded at build time;
#   * gosu replaced by util-linux setpriv: the gosu binary is built with an
#     old Go standard library that carries most of the upstream image's
#     scanner findings;
#   * database tools CAT never runs are removed. Only mongosh (health check,
#     ops scripts), mongodump and mongorestore (ops/backup.sh, restore.sh)
#     remain; each removed tool carried a scanner finding of its own.
RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/* \
 && grep -F 'exec gosu mongodb' /usr/local/bin/docker-entrypoint.sh \
 && sed -i 's/exec gosu mongodb /exec setpriv --reuid=mongodb --regid=mongodb --init-groups -- /' /usr/local/bin/docker-entrypoint.sh \
 && rm -f /usr/local/bin/gosu \
 && cd /usr/bin && rm -f bsondump mongoexport mongofiles mongoimport mongostat mongotop
