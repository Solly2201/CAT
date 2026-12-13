FROM mongo:7.0
RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/* \
 && grep -F 'exec gosu mongodb' /usr/local/bin/docker-entrypoint.sh \
 && sed -i 's/exec gosu mongodb /exec setpriv --reuid=mongodb --regid=mongodb --init-groups -- /' /usr/local/bin/docker-entrypoint.sh \
 && rm -f /usr/local/bin/gosu
