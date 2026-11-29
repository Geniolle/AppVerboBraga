#!/bin/bash
# Backup diario da BD de producao. Corre no host (timer systemd appgenesis-backup-diario).
# Mantem os ultimos KEEP backups diarios; os backups manuais "pre-*" nao sao tocados.
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-/home/ubuntu/backups}"
KEEP="${KEEP:-30}"
DB_CONTAINER="${DB_CONTAINER:-appverbobraga-db-prod}"
# Copia externa: Oracle Object Storage com instance principal (sem chaves no servidor). OCI_BUCKET= desliga.
OCI_BIN="${OCI_BIN:-/home/ubuntu/.oci-cli-venv/bin/oci}"
OCI_BUCKET="${OCI_BUCKET-appgenesis-backups}"
KEEP_REMOTE="${KEEP_REMOTE:-30}"
FILE="$BACKUP_DIR/appgenesis-prod-diario-$(date +%Y%m%d-%H%M%S).sql.gz"
TMP="$FILE.partial"

log() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*"; }
trap 'rm -f "$TMP"' EXIT

mkdir -p "$BACKUP_DIR"
sudo -n docker exec "$DB_CONTAINER" sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner' | gzip > "$TMP"
gzip -t "$TMP"
TABLES=$(zcat "$TMP" | grep -c '^COPY ' || true)
if [ "$TABLES" -lt 1 ]; then
    log "ERRO: backup sem tabelas, descartado"
    exit 1
fi
mv "$TMP" "$FILE"
log "OK $FILE $(du -h "$FILE" | cut -f1) tabelas=$TABLES"

# Retencao: apaga so os diarios alem dos KEEP mais recentes.
ls -1t "$BACKUP_DIR"/appgenesis-prod-diario-*.sql.gz | tail -n +$((KEEP + 1)) | xargs -r rm -f --

if [ -n "$OCI_BUCKET" ]; then
    oci_os() { "$OCI_BIN" os "$@" --auth instance_principal; }
    oci_os object put --bucket-name "$OCI_BUCKET" --file "$FILE" --name "diario/$(basename "$FILE")" --no-overwrite > /dev/null
    log "OK enviado para $OCI_BUCKET/diario/$(basename "$FILE")"
    # Retencao no bucket: os nomes levam a data, por isso a ordem alfabetica e a cronologica.
    oci_os object list --bucket-name "$OCI_BUCKET" --prefix "diario/appgenesis-prod-diario-" --all --query 'data[].name' \
        | python3 -c 'import json, sys; t = sys.stdin.read().strip(); [print(n) for n in sorted(json.loads(t) if t else [], reverse=True)]' \
        | tail -n +$((KEEP_REMOTE + 1)) \
        | while read -r name; do
            [ -n "$name" ] || continue
            oci_os object delete --bucket-name "$OCI_BUCKET" --object-name "$name" --force
            log "apagado no bucket: $name"
        done
fi
