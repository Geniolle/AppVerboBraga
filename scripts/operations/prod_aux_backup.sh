#!/usr/bin/env bash
# Save the Umami database and the application file volumes on the Genesys host.
set -euo pipefail
umask 077

backup_dir=${AUX_BACKUP_DIR:-/home/ubuntu/backups/auxiliary}
oci_bin=${OCI_BIN:-/home/ubuntu/.oci-cli-venv/bin/oci}
oci_bucket=${OCI_AUX_BUCKET:-}
volumes=(app_entities_prod app_profile_photos_prod app_agenda_prod app_bookstore_prod)
umami_db=appverbobraga-umami-db-prod

install -d -m 700 -- "$backup_dir"
exec 9>"$backup_dir/.lock"
if ! flock -n 9; then
    echo "O backup auxiliar já está em execução." >&2
    exit 1
fi

db_size=$(sudo -n docker exec "$umami_db" psql -X -At -v ON_ERROR_STOP=1 -U umami -d umami \
    -c 'SELECT pg_database_size(current_database());')
mountpoints=()
total_bytes=$db_size
for volume in "${volumes[@]}"; do
    mountpoint=$(sudo -n docker volume inspect --format '{{.Mountpoint}}' "$volume")
    test -n "$mountpoint"
    mountpoints+=("$mountpoint")
    size=$(sudo -n du -sb -- "$mountpoint" | cut -f1)
    total_bytes=$((total_bytes + size))
done
available=$(df -PB1 -- "$backup_dir" | awk 'NR == 2 {print $4}')
if (( available < 268435456 + 3 * total_bytes )); then
    echo "Espaço insuficiente para o backup auxiliar." >&2
    exit 1
fi

staging=$(mktemp -d -- "$backup_dir/.staging.XXXXXXXX")
trap 'rm -rf -- "$staging"' EXIT
mkdir -- "$staging/files"
name="appgenesis-aux-$(date -u +%Y%m%d-%H%M%SZ).tar.gz"
if ! sudo -n docker exec "$umami_db" pg_dump --lock-wait-timeout=5s -Fc -U umami -d umami \
    --no-owner --no-acl >"$staging/files/umami.dump" 2>"$staging/dump.log"; then
    echo "Falhou a exportação da base do Umami." >&2
    exit 1
fi
sudo -n docker exec -i "$umami_db" pg_restore --list <"$staging/files/umami.dump" >/dev/null

for index in "${!volumes[@]}"; do
    volume=${volumes[$index]}
    if ! sudo -n tar -C "${mountpoints[$index]}" -cf - . >"$staging/files/$volume.tar" 2>"$staging/tar.log"; then
        echo "Falhou o arquivo do volume $volume." >&2
        exit 1
    fi
    tar -tf "$staging/files/$volume.tar" >/dev/null
done
(
    cd -- "$staging/files"
    sha256sum -- umami.dump "${volumes[@]/%/.tar}" > SHA256SUMS
)
tar -C "$staging/files" -czf "$staging/$name" -- umami.dump "${volumes[@]/%/.tar}" SHA256SUMS
gzip -t -- "$staging/$name"
mv -T -- "$staging/$name" "$backup_dir/$name"
find "$backup_dir" -maxdepth 1 -type f -name 'appgenesis-aux-????????-??????Z.tar.gz' -mtime +29 -delete
printf 'Backup auxiliar concluído: %s\n' "$name"

if [[ -n "$oci_bucket" ]]; then
    oci_os() { "$oci_bin" os "$@" --auth instance_principal; }
    list_aux_objects() {
        oci_os object list --bucket-name "$oci_bucket" --prefix 'auxiliar/appgenesis-aux-' --all --query 'data[].name' |
            python3 -c 'import json, re, sys
pattern = re.compile(r"auxiliar/appgenesis-aux-[0-9]{8}-[0-9]{6}Z\.tar\.gz")
payload = sys.stdin.read().strip()
for name in sorted((json.loads(payload) or []) if payload else [], reverse=True):
    if pattern.fullmatch(name):
        print(name)'
    }

    remote_objects=$(list_aux_objects)
    while IFS= read -r -d '' archive; do
        object="auxiliar/${archive##*/}"
        if ! grep -Fxq -- "$object" <<< "$remote_objects"; then
            oci_os object put --bucket-name "$oci_bucket" --file "$archive" --name "$object" \
                --no-overwrite --verify-checksum >/dev/null
            printf 'Cópia externa verificada: %s\n' "$object"
        fi
    done < <(find "$backup_dir" -maxdepth 1 -regextype posix-extended -type f \
        -regex '.*/appgenesis-aux-[0-9]{8}-[0-9]{6}Z\.tar\.gz' -print0)

    remote_objects=$(list_aux_objects)
    while IFS= read -r object; do
        [[ -n "$object" ]] || continue
        oci_os object delete --bucket-name "$oci_bucket" --object-name "$object" --force
    done < <(tail -n +31 <<< "$remote_objects")
fi
