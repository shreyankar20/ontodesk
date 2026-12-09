#!/bin/sh
# Start of the OntoDesk container. The app writes into folders of the computer (the workspace and others), and
# Linux lets only the owner of a folder write to it. So the app runs as whoever owns the workspace folder: files it
# saves belong to that person, and nothing has to be set. ONTODESK_UID and ONTODESK_GID choose the user instead.
set -e

if [ "$(id -u)" != "0" ]; then
    exec "$@"                                  # started as a chosen user (docker run --user ...): nothing to decide
fi

uid="${ONTODESK_UID:-$(stat -c %u /app/workspace)}"
gid="${ONTODESK_GID:-$(stat -c %g /app/workspace)}"
export HOME=/home/viewer

if [ "$uid" = "0" ]; then
    exec "$@"                                  # the folder is root's (or Docker Desktop shows it so): run as root
fi

# Git and ssh ask who the user is by number; give the number a name where it has none
if ! awk -F: -v u="$uid" '$3 == u { found = 1 } END { exit !found }' /etc/passwd; then
    echo "ontodesk:x:$uid:$gid:OntoDesk:/home/viewer:/bin/sh" >> /etc/passwd
fi
# the app's own folders (drafts, settings, files from an earlier release) follow the user; the workspace and the
# export folder are the person's and are never changed here
chown "$uid:$gid" /home/viewer
for dir in /app/state /app/uploads; do
    if [ -d "$dir" ] && ! setpriv --reuid "$uid" --regid "$gid" --clear-groups test -w "$dir"; then
        chown -R "$uid:$gid" "$dir" 2>/dev/null || echo "OntoDesk: $dir cannot be written by user $uid; unsaved drafts and settings may not be kept." >&2
    fi
done
if ! setpriv --reuid "$uid" --regid "$gid" --clear-groups test -w /app/workspace; then
    echo "OntoDesk: the workspace folder cannot be written by user $uid. Is it read-only, or does it belong to someone else?" >&2
fi
exec setpriv --reuid "$uid" --regid "$gid" --clear-groups "$@"
