# Limpeza de dados ocultos (v1)

## Regra

Dados de um campo que deixa de estar visível não ficam gravados. Se o campo voltar a aparecer,
o utilizador preenche-o de novo.

Um campo deixa de estar visível quando:

- é removido de **Campos adicionais** ou de **Configuração dos campos**;
- deixa de ser Multiplicar, ou a regra Multiplicar é removida/trocada;
- uma regra de **Campos subsequentes** o oculta, avaliada com os valores de cada pessoa ou registo.

## Onde corre

- Ao gravar a configuração (`/settings/menu/process-additional-fields`, `/settings/menu/process-fields`,
  `/settings/menu/process-subsequent-fields`): para todas as pessoas de todas as entidades e para os
  registos do processo.
- Ao gravar os dados do próprio utilizador (Meus dados e processos por utilizador): só a ficha dele.

Serviço: `appgenesis/services/process_settings/hidden_data_purge.py` (sem estado: compara o que está
gravado com a configuração atual).

## O que é tocado

- `entity_members.profile_custom_fields`: `custom_*` (Meus dados), `process__<menu>__<campo>`,
  `quantity__<menu>__<regra>` (itens ficam só com os campos do grupo; sem itens, a chave sai).
- `process_records.values_json`: chaves `custom_*`.
- Campos fixos (nome, email, telefone, ...) e `perfil_de_autorizacao` não são tocados.
- Processo sem campos visíveis configurados, ou com regra acionada por um campo cujo valor não se
  conhece, não é limpo (na dúvida não se apaga).

## Confirmação

Antes de gravar a configuração, o browser pede ao servidor uma simulação (`?purge_preview=1`: corre a
gravação numa transação desfeita, nada fica gravado). Se houver dados a apagar, mostra
"Esta alteração apaga dados de N utilizadores ... Continuar?". Cancelar não grava nada.
Módulo: `static/js/modules/hidden_data_purge_confirm_v1.js`.

## Recuperação

Não há cópia por alteração: vale o backup diário da base de dados.
