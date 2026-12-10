# ID do utilizador por entidade — v1

## Regra

- O ID que o utilizador vê é o **ID na entidade**: `entity_users.id`, sequencial **por entidade**
  (`entity_sequences`). Repete-se entre entidades: a mesma pessoa pode ser o ID 2 numa entidade e o ID 40 noutra.
- `users.id` (sequencial global do sistema) é só interno: nunca se mostra no ecrã.
- Ao trocar de entidade, o ID mostrado passa a ser o dessa entidade.
- Vale para os ecrãs atuais e futuros que mostrem o ID do utilizador (mesma lógica das entidades: mostra-se o
  Nº da entidade, o `id` é interno).

## Onde

- Utilizador logado: `current_user.entity_user_id` (`get_current_user` em `appgenesis/services/session.py`,
  com `get_entity_user_number(session, entity_id, login_email)`).
- Listas de utilizadores: chave `entity_user_id` em cada linha (`_resolve_scoped_users` em
  `appgenesis/services/page.py`), a entidade da linha é a entidade ativa/da ligação do membro.
- Ecrãs: menu do avatar (`templates/partials/app_shell/user_avatar_v1.html`) e "Últimos utilizadores criados"
  na Home (`templates/new_user.html`).
- Sem ficha na entidade: não se mostra ID (avatar) ou mostra-se `-` (listas).
