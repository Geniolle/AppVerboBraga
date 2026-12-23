# AppGenesis Production Deployment

## Servidor de produção (prd)

- **IP**: `141.147.76.187` (Oracle Cloud, Ubuntu 24.04). O IP `132.226.134.7` que aparece em docs antigas está desatualizado.
- **Login SSH**: `ubuntu@141.147.76.187` (não `opc`; `opc` é recusado).
- **Chave SSH**: `Servidor/ssh-Genesys-chavekey-2026-11-12.key` (no repo local; nunca commitar nem copiar para fora do repo; a chave `Servidor/ssh-Genesys-key-2026-11-12.key` é a outra).
- **Projeto no servidor**: `/opt/appgenesis/app` (git `origin/master` em `github.com/Geniolle/AppVerboBraga`).
- **Compose**: `/opt/appgenesis/app/docker-compose.prod.yml` (serviços `web` = `appverbobraga-web-prod`, `db` = `appverbobraga-db-prod`, Postgres 16, BD `app_igreja`, utilizador `appgenesis`).
- **Backups**: `~/backups/appgenesis-prod-pre-<commit>-<timestamp>.sql.gz` (criar antes de cada deploy) e `~/backups/appgenesis-prod-diario-<timestamp>.sql.gz` (automático, ver abaixo).
- **Docker** só com `sudo docker ...` (utilizador `ubuntu` não está no grupo docker).

### Comando SSH (a partir do PC; copiar a chave para pasta temporária com `chmod 600` se o Windows recusar permissões)

```bash
ssh -i <caminho-da-chave> -o BatchMode=yes ubuntu@141.147.76.187
```

### Passos de deploy

1. Backup da BD: `sudo docker exec appverbobraga-db-prod pg_dump -U appgenesis -d app_igreja --no-owner | gzip > ~/backups/appgenesis-prod-pre-<commit>-$(date +%Y%m%d-%H%M%S).sql.gz`
2. `cd /opt/appgenesis/app && git pull --ff-only origin master`
3. `sudo docker compose -f docker-compose.prod.yml build web && sudo docker compose -f docker-compose.prod.yml up -d web`
4. Confirmar `healthy` e `GET /health` = 200.
5. Estáticos: CSS, JS e imagens do código vêm da imagem, por isso o deploy atualiza-os sem `docker cp`. Só os dados escritos pela app ficam em volumes: `app_entities_prod` (`/app/static/entities`), `app_profile_photos_prod` (`/app/static/profile_photos`) e `app_agenda_prod` (`/app/static/agenda`). O volume antigo `app_static_prod` foi removido em 2026-11-28 (cópia em `~/backups/static-prod-volume-final-*.tgz`).

### Resumo semanal da Agenda

As unidades systemd da rotina de domingo ficam em `scripts/operations/systemd/`. Instalar depois do deploy:

```bash
sudo install -m 0644 scripts/operations/systemd/appgenesis-agenda-weekly-reminder.service /etc/systemd/system/
sudo install -m 0644 scripts/operations/systemd/appgenesis-agenda-weekly-reminder.timer /etc/systemd/system/
sudo systemctl daemon-reload
```

Manter o timer desativado até uma entidade ter a configuração completa e o envio individual de teste validado. Depois, ativar com `sudo systemctl enable --now appgenesis-agenda-weekly-reminder.timer` e confirmar com `systemctl list-timers appgenesis-agenda-weekly-reminder.timer`. A rotina respeita a configuração de cada entidade ativa e envia apenas ao número individual de teste guardado nela; não envia para grupos. Para pré-visualizar sem enviar: `sudo docker compose -f docker-compose.prod.yml exec -T web python -m scripts.agenda.agenda_weekly_reminder --entity-number <numero> --next 3`. O envio real exige a ação explícita de teste na interface ou `--send-test`.

## Ambiente de testes (staging)

Fluxo obrigatório de qualquer alteração: **testar em staging → merge → deploy em produção → validar em produção**.

- **Endereço**: `https://staging.verbodavidabraga.pt` (registo DNS A `staging` → `141.147.76.187`; nginx `/etc/nginx/sites-enabled/appgenesis-staging`, certificado Certbot próprio, `X-Robots-Tag: noindex`).
- **Servidor**: o mesmo Genesys, clone próprio em `/opt/appgenesis/staging` com `.env` próprio (sem SMTP, WhatsApp, OAuth nem OpenAI: nada sai para fora; `APP_SECRET_KEY` e `ADMIN_LOGIN_PASSWORD` próprios).
- **Compose**: `docker-compose.staging.yml`, **sempre** com `-p appgenesis-staging`: contentores `appverbobraga-web-stg` (porta `127.0.0.1:8001`) e `appverbobraga-db-stg`, imagem `appgenesis-web-stg`, volumes `*_stg`, rede própria, sem umami. Nunca correr o `docker-compose.prod.yml` a partir do clone de staging (os nomes dos contentores colidem com a produção).
- **Dados**: cópia da estrutura da produção (configuração dos menus e campos, sessões, departamentos, perfis de autorização, entidades) sem dados pessoais nem transacionais. Pessoas só de teste (emails `.invalid`); credenciais em `/home/ubuntu/.appgenesis-staging-test-users` (`chmod 600`), nunca no Git nem no chat.
- O tracker do umami só conta os domínios de produção (`data-domains`), por isso o staging não entra nas estatísticas.

### Deploy de um ramo em staging

```bash
cd /opt/appgenesis/staging && git fetch origin && git checkout -B stg origin/<ramo>
sudo docker compose -p appgenesis-staging -f docker-compose.staging.yml build -q web
sudo docker compose -p appgenesis-staging -f docker-compose.staging.yml up -d web
curl -s localhost:8001/health
```

Um ramo com migration Alembic faz upgrade da BD de staging. Para voltar ao `master` depois, fazer downgrade ou refrescar a BD a partir da produção.

### Refrescar a BD de staging a partir da produção

Restaurar o dump da produção na BD de staging e correr de novo a limpeza (apagar pessoas reais, registos transacionais e músicas; manter `sidebar_menu_settings`, entidades, departamentos, `entity_menu_data`, `entity_sequences` e perfis de autorização) e a criação dos utilizadores de teste. Apagar o dump no fim.

### Remover o staging

```bash
cd /opt/appgenesis/staging && sudo docker compose -p appgenesis-staging -f docker-compose.staging.yml down -v
sudo docker image rm appgenesis-web-stg:latest
sudo rm /etc/nginx/sites-enabled/appgenesis-staging && sudo nginx -t && sudo systemctl reload nginx
sudo certbot delete --cert-name staging.verbodavidabraga.pt
sudo rm -rf /opt/appgenesis/staging /home/ubuntu/.appgenesis-staging-test-users
```

## Limpeza automática da cache do Docker

O timer `appgenesis-docker-cache.timer` corre todos os dias às 04:00 (Europe/Lisbon), depois dos backups. Apaga só a cache de construção (`docker builder prune`), da mais antiga para a mais recente, até ficar com 5 GB no máximo. A cache recente fica, para os deploys continuarem rápidos. Não toca em contentores, imagens, volumes nem backups. A cache é partilhada por produção e staging.

```bash
sudo install -m 0644 /opt/appgenesis/app/scripts/operations/systemd/appgenesis-docker-cache.{service,timer} /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now appgenesis-docker-cache.timer
```

- Verificar: `systemctl list-timers appgenesis-docker-cache.timer`, `journalctl -u appgenesis-docker-cache.service -n 20` e `sudo docker system df`.
- Correr já: `sudo systemctl start appgenesis-docker-cache.service`.

## Backup diário automático

- Timer systemd `appgenesis-backup-diario.timer` corre todos os dias às 03:00 (Europe/Lisbon; o servidor está em UTC). `Persistent=true` corre o backup em falta se o servidor esteve desligado.
- Executa `scripts/operations/prod_daily_backup.sh` como `ubuntu`: `pg_dump` completo de `app_igreja` via `docker exec`, `gzip -t`, rejeita ficheiros sem tabelas.
- Retenção: mantém os 30 diários mais recentes (`appgenesis-prod-diario-*`). Os backups manuais `pre-*` nunca são apagados pelo script.
- Cópia externa: cada backup diário é enviado para o bucket privado `appgenesis-backups` (Oracle Object Storage, `uk-london-1`, namespace `lrytchn6bhcw`) como `diario/<ficheiro>`; o bucket também guarda os 30 mais recentes. Autenticação por instance principal: não há chaves nem passwords no servidor. Na Oracle: dynamic group `appgenesis-backup-dg` (regra `instance.id = '<OCID da instância>'`) e policy `appgenesis-backup-policy` na raiz: `Allow dynamic-group appgenesis-backup-dg to manage objects in tenancy where target.bucket.name = 'appgenesis-backups'`. CLI em `/home/ubuntu/.oci-cli-venv` (`python3 -m venv` + `pip install oci-cli`). Se o envio falhar, o backup local fica e o serviço termina com erro (ver `journalctl`).
- Alerta de falha: se o serviço falhar, `OnFailure=` corre `appgenesis-backup-alerta.service` (`scripts/operations/prod_backup_alert.sh`), que publica as últimas linhas do `journalctl` no tópico OCI Notifications `appgenesis-backup-alertas` (subscrição por email), no compartimento dedicado `appgenesis-alertas`. A policy `appgenesis-backup-policy` tem a regra `Allow dynamic-group appgenesis-backup-dg to use ons-topics in compartment appgenesis-alertas` (o Notifications não aceita a condição `target.topic.id`; o compartimento limita o servidor a este tópico). Testar: `sudo systemctl start appgenesis-backup-alerta.service` envia um email de teste.
- Descarregar do bucket: `/home/ubuntu/.oci-cli-venv/bin/oci os object get --auth instance_principal --bucket-name appgenesis-backups --name diario/<ficheiro> --file <destino>` (ou pela consola da Oracle).
- Unidades versionadas em `scripts/operations/systemd/`. Instalar ou atualizar:

```bash
sudo cp /opt/appgenesis/app/scripts/operations/systemd/appgenesis-backup-*.{service,timer} /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now appgenesis-backup-diario.timer
```

- Verificar: `systemctl list-timers appgenesis-backup-diario.timer` e `journalctl -u appgenesis-backup-diario.service -n 20`.
- Correr já: `sudo systemctl start appgenesis-backup-diario.service`.
- Restaurar (destrutivo): fazer antes um backup do estado atual, parar `web`, recriar `app_igreja` vazia e depois `zcat <ficheiro>.sql.gz | sudo docker exec -i appverbobraga-db-prod psql -U appgenesis -d app_igreja`. O dump é SQL simples, sem `DROP`, por isso não restaura por cima de uma BD com tabelas.

### Backup auxiliar local

O timer `appgenesis-backup-auxiliary.timer` corre às 03:20 (Europe/Lisbon). O script guarda o dump do Umami e os arquivos dos volumes `app_entities_prod`, `app_profile_photos_prod` e `app_agenda_prod` em `/home/ubuntu/backups/auxiliary`, com acesso privado e retenção de 30 dias. A unidade envia os pacotes para o prefixo `auxiliar/` do bucket privado `appgenesis-backups`, pela identidade do Genesys. Verifica o checksum de cada envio e mantém os 30 objetos auxiliares mais recentes. A execução seguinte volta a tentar enviar cópias locais em falta se o envio falhar. Fora da unidade, defina `OCI_AUX_BUCKET` apenas quando quiser enviar os backups. Os volumes são lidos sem parar a aplicação. Se o `tar` detetar alterações durante a leitura, a execução falha e o pacote incompleto é descartado.

```bash
sudo install -m 0644 /opt/appgenesis/app/scripts/operations/systemd/appgenesis-backup-auxiliary.{service,timer} /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl start appgenesis-backup-auxiliary.service
sudo systemctl enable --now appgenesis-backup-auxiliary.timer
systemctl list-timers appgenesis-backup-auxiliary.timer
```

Para verificar uma cópia, extraia o pacote num diretório privado e execute `sha256sum -c SHA256SUMS`. Use `pg_restore --exit-on-error --no-owner --no-acl` para restaurar `umami.dump` numa base vazia e isolada. Extraia cada arquivo `.tar` para um diretório de ensaio separado. Confira os volumes restaurados antes de planear qualquer troca em produção.

## Tick de presenças (timer systemd)

- Timer `appgenesis-presencas.timer` corre de 5 em 5 minutos (`Persistent=true`). Executa `python -m scripts.operations.attendance_tick` dentro do contentor `appverbobraga-web-prod` (cria ocorrências do dia, passa a "em revisão" 30 min após o fim do culto, envia o alerta de ausências, purga rostos em aberto expirados e presenças com mais de 24 meses).
- Instalar ou atualizar:

```bash
sudo cp /opt/appgenesis/app/scripts/operations/systemd/appgenesis-presencas.{service,timer} /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now appgenesis-presencas.timer
```

- Verificar: `systemctl list-timers appgenesis-presencas.timer` e `journalctl -u appgenesis-presencas.service -n 20`.
- Correr já: `sudo systemctl start appgenesis-presencas.service`.

### Chave de cifra das presenças (`ATTENDANCE_DATA_KEY`)

- Os embeddings faciais e os recortes de rostos em aberto são cifrados com Fernet. A chave vem só da variável `ATTENDANCE_DATA_KEY`, no mesmo ficheiro de ambiente do servidor onde está `APP_SECRET_KEY` (passada ao `web` pelo `docker-compose.prod.yml`); nunca vai para a BD nem para o git.
- Gerar uma vez: `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` e colar o valor em `ATTENDANCE_DATA_KEY=` nesse ficheiro. Depois: `sudo docker compose -f docker-compose.prod.yml up -d web`.
- Fazer backup da chave fora do servidor (gestor de passwords). Os backups da BD não a incluem. **Se a chave se perder ou mudar, todos os embeddings e recortes ficam ilegíveis** e os membros têm de voltar a dar a selfie.
- Sem a chave, a API do agente responde 503 em `/embeddings` e `/open-faces`.
- Template WhatsApp do alerta de ausências: `ATTENDANCE_WHATSAPP_TEMPLATE_NAME` e `ATTENDANCE_WHATSAPP_TEMPLATE_LANGUAGE` (padrão `pt_PT`). Sem nome de template o alerta não é enviado.

## Certificate Management

### Current Setup
- **Certificate Authority**: Let's Encrypt (YE2)
- **Validation Method**: DNS-01 via OVH API
- **Domains**: verbodavidabraga.pt, www.verbodavidabraga.pt
- **Renewal Window**: 2026-10-10T09:00:00Z (30 days before expiry)

### Certificate Paths
- Issued: `/home/opc/.acme.sh/verbodavidabraga.pt_ecc/`
- Active: `/etc/letsencrypt/live/verbodavidabraga.pt/`
  - `fullchain.pem` (public)
  - `privkey.pem` (600 permissions, never commit)

### Renewal Process

#### Automatic (systemd timer)
```bash
systemctl list-timers appgenesis-cert-renewal.timer
```

Executes: `/home/opc/.local/bin/renew_appgenesis_certificate.sh`
- Renews via acme.sh + DNS-01
- Validates Nginx config
- Reloads Nginx if config valid
- Logs to `/var/log/appgenesis-cert-renewal.log`

#### Manual Renewal
```bash
/home/opc/.local/bin/renew_appgenesis_certificate.sh
```

#### DNS-01 Process
1. acme.sh creates `_acme-challenge.verbodavidabraga.pt` TXT record
2. Loads OVH credentials from `~/.config/appgenesis/ovh.env`
3. Waits for DNS propagation
4. Let's Encrypt validates challenge
5. TXT record automatically removed
6. Certificate files updated

### Credentials Storage
- OVH Application Key/Secret: `~/.config/appgenesis/ovh.env` (600 permissions)
- OVH Consumer Key: `~/.config/appgenesis/ovh_consumer_key` (600 permissions)
- Never committed to Git

### Nginx Configuration
- HTTP (80): Redirects to HTTPS
- HTTPS (443): Serves via Let's Encrypt certificate

### Firewall Status
- **External**: Ports 80/443 blocked by Oracle Cloud NSG
- **Internal**: All services respond correctly
- DNS-01 validation works (uses DNS, not HTTP)

### Monitoring
```bash
# Check timer status
sudo systemctl list-timers appgenesis-cert-renewal.timer

# View renewal logs
tail -f /var/log/appgenesis-cert-renewal.log

# Verify certificate
openssl x509 -in /etc/letsencrypt/live/verbodavidabraga.pt/fullchain.pem -noout -text

# Test renewal (staging)
/home/opc/.acme.sh/acme.sh --renew -d verbodavidabraga.pt --dns dns_ovh --test
```

### Known Issues
- External access blocked (Oracle NSG) - requires NSG rule update for full functionality
- DNS-01 validation works via internal DNS query

### Emergency: Manual Certificate
```bash
export OVH_AK=$(grep OVH_APPLICATION_KEY ~/.config/appgenesis/ovh.env | cut -d= -f2-)
export OVH_AS=$(grep OVH_APPLICATION_SECRET ~/.config/appgenesis/ovh.env | cut -d= -f2-)
export OVH_CK=$(python3 -c "import json; print(json.load(open(~/.config/appgenesis/ovh_consumer_key)).get(consumerKey))")

/home/opc/.acme.sh/acme.sh --renew -d verbodavidabraga.pt -d www.verbodavidabraga.pt --dns dns_ovh --force

sudo nginx -t && sudo systemctl reload nginx
```

