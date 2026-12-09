#!/bin/sh
# Start of the Fuseki container next to OntoDesk. Fuseki keeps the loaded data in a folder of the computer, and only
# the owner of a folder may write to it. So Fuseki runs as whoever owns that folder; nothing has to be set.
# ONTODESK_UID and ONTODESK_GID choose the user instead.
set -e
run="exec /sbin/tini -- sh /docker-entrypoint.sh /jena-fuseki/fuseki-server"

if [ "$(id -u)" != "0" ]; then
    eval "$run"
fi
uid="${ONTODESK_UID:-$(stat -c %u /fuseki)}"
gid="${ONTODESK_GID:-$(stat -c %g /fuseki)}"
if [ "$uid" = "0" ]; then
    eval "$run"
fi
name="$(awk -F: -v u="$uid" '$3 == u { print $1; exit }' /etc/passwd)"
if [ -z "$name" ]; then
    name=ontodesk
    echo "$name:x:$uid:$gid:OntoDesk:/fuseki:/bin/sh" >> /etc/passwd
fi
exec su -s /bin/sh "$name" -c "$run"
