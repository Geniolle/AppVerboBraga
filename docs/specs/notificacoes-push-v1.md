# Notificações push no app móvel (v1)

Decisões fechadas com o dono do projeto em 2026-12-29.

## Regras

- **Tecnologia:** Expo Push (FCM no Android, APNs no iPhone), via `expo-notifications`. Credenciais no EAS, nunca no código.
- **Onde:** interruptor "Notificações" no ecrã Menu do app. Cada pessoa liga ou desliga o próprio aparelho.
- **Administrador:** escolhe os processos e eventos que notificam (configuração do processo). Não liga nem desliga por pessoa.
- **Eventos v1:** pendências "Para resolver" e "Aguardando confirmação", as mesmas do Início.
- **Texto:** título e corpo vêm da configuração do processo. Nada fixo no código.
- **Permissão:** pedida ao ligar o interruptor. Se negada, o interruptor volta a desligado e indica como ativar nas definições do telemóvel.
- **Toque:** abre o registo da pendência, pela mesma rota do Início.
- **Vários aparelhos:** um token por sessão do app; envia para todos os tokens ativos da pessoa.
- **Desligar:** desliga só o token deste aparelho.
- **Momento:** quando a pendência passa a existir (registo criado ou estado alterado para pendente).
- **Repetidos:** uma notificação por pendência e por pessoa (`mobile_push_sends`). Volta a enviar só se a pendência for resolvida e reaberta. Lembrete diário fica fora da v1.

## Dados

- `mobile_push_devices`: token por sessão (`session_id` único, `expo_token` único, `enabled`).
- `mobile_push_sends`: controlo de envios repetidos (`user_id` + `dedup_key` únicos).
- Migration `mobilepush01`, sobre `livraria06`.

## API (app)

- `POST /api/mobile/v1/push/token` com `{token}`: regista o token e liga.
- `POST /api/mobile/v1/push/setting` com `{enabled}`: liga ou desliga este aparelho.

## Estado

- Feito: tabelas, migration, token, interruptor, rotas, testes do formato e do corpo do envio.
- Por fazer: gatilho na gravação da pendência, `clear_notice` ao resolver, app (`expo-notifications`, interruptor, toque).
