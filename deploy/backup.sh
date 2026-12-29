#!/usr/bin/env bash
# Back up the database and uploaded images, and keep the last 14 of each.
set -euo pipefail
cd "$(dirname "$0")/.."
dir="$HOME/backups"
stamp="$(date +%F-%H%M)"
dc=(docker compose -f docker-compose.prod.yml --env-file .env.production)
umask 077
mkdir -p "$dir"

# Write to a temporary name first, so a failed run never looks like a good backup
"${dc[@]}" exec -T db pg_dump -U helpdesk helpdesk | gzip > "$dir/db-$stamp.tmp"
mv "$dir/db-$stamp.tmp" "$dir/db-$stamp.sql.gz"
"${dc[@]}" exec -T api tar -C /data -czf - uploads > "$dir/uploads-$stamp.tmp"
mv "$dir/uploads-$stamp.tmp" "$dir/uploads-$stamp.tar.gz"

ls -1t "$dir"/db-*.sql.gz | tail -n +15 | xargs -r rm --
ls -1t "$dir"/uploads-*.tar.gz | tail -n +15 | xargs -r rm --
echo "Backup saved in $dir"
