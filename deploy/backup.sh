#!/usr/bin/env bash
# Daily: cron 0 2 * * *  /srv/footballiq/deploy/backup.sh   (keeps 30 days; copy off-host for real safety)
set -euo pipefail
D=/var/backups/footballiq; mkdir -p "$D"
docker compose -f /srv/footballiq/deploy/docker-compose.yml exec -T db pg_dump -U footballiq footballiq | gzip > "$D/fiq-$(date +%F).sql.gz"
find "$D" -name 'fiq-*.sql.gz' -mtime +30 -delete
