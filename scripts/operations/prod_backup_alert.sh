#!/bin/bash
# Alerta por email (OCI Notifications) quando o backup diario falha. Chamado pelo OnFailure= do systemd.
set -euo pipefail

OCI_BIN="${OCI_BIN:-/home/ubuntu/.oci-cli-venv/bin/oci}"
ALERT_TOPIC_ID="${ALERT_TOPIC_ID:-ocid1.onstopic.oc1.uk-london-1.amaaaaaafq4bv2aa7sutuqhp2kc7wqgmxlu5s4yd5w3icquppr5vvbwnru2q}"
UNIT="${1:-appgenesis-backup-diario.service}"

BODY="O backup diario da BD de producao falhou em $(hostname), $(date '+%Y-%m-%d %H:%M:%S %Z').

Ultimas linhas do registo:
$(journalctl -u "$UNIT" -n 30 --no-pager -o short-iso 2>&1 | tail -c 3000)

Ver no servidor: journalctl -u $UNIT
Correr de novo: sudo systemctl start $UNIT"

"$OCI_BIN" ons message publish --auth instance_principal --topic-id "$ALERT_TOPIC_ID" \
    --title "AppGenesis: backup diario FALHOU" --body "$BODY" > /dev/null
echo "alerta enviado para o topico $ALERT_TOPIC_ID"
