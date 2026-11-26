#!/bin/sh
set -eu

mkdir -p /backups

while true; do
  timestamp="$(date -u +%Y%m%dT%H%M%SZ)"
  temporary="/backups/.reinf-${timestamp}.dump"
  destination="/backups/reinf-${timestamp}.dump"
  pg_dump --format=custom --no-owner --no-acl --file="${temporary}"
  mv "${temporary}" "${destination}"
  find /backups -type f -name 'reinf-*.dump' -mtime "+${BACKUP_RETENTION_DAYS:-30}" -delete
  sleep 86400
done

