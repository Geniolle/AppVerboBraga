# Campos "Criado por" e "Criado em" (v1)

Tipos de campo de um processo de lista (Definições > Menu > Campos adicionais):

- **Criado por (automático)**: ID do utilizador na entidade e nome de quem criou o registo.
- **Criado em (automático)**: data e hora de criação, hora de Lisboa (`dd/MM/aaaa HH:mm`).

## Regras

- O valor vem de `process_records` (`created_by_user_id`, `created_at`); nunca se grava em `values_json` nem se altera. Vale para registos antigos.
- **Só vê quem tem o campo escrito no Objeto de um perfil de autorização** atribuído por função. Perfil sem Objeto e "acesso a todos os menus" não chegam. Para os restantes, o campo e o valor não vão para o browser.
- Quem vê, vê sempre só de leitura, mesmo com "Alterar" marcado no perfil.
- Atenção: um utilizador cujo único perfil do processo tenha Objeto só com estes campos deixa de ver os outros campos. Atribuir o perfil de auditoria a quem já tem o perfil normal do processo, ou pôr no Objeto todos os campos.
- Aparecem em Exibir detalhes e no formulário (bloqueados). Coluna na lista só com "Exibir na lista".
- "Copiar" não leva estes valores para o registo novo.
- Só processos com registos em `process_records`.

Implementação: `appgenesis/services/system_fields.py`, `granted_object_fields_v1`.
