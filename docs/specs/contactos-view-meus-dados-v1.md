# Contactos como view de Meus dados (v1)

## Regra

Não há dois lugares com a mesma informação. Meus dados (utilizador logado) é a única fonte e o único sítio
onde se editam os dados pessoais. Contactos (menu `membresia`, administrador) só os mostra.

## Fonte

- Pessoas: `entity_members` da entidade, sem `deleted_at` e sem a conta de suporte.
- Campos fixos de Meus dados vêm das colunas: `custom_nome` = `full_name`, `custom_email` = `email`,
  `custom_telefone` = `primary_phone`, `custom_data_nascimento` = `birth_date`.
- Campos adicionais: as mesmas chaves `custom_*` de Meus dados (`profile_custom_fields`).
- Multiplicar (agregado): `quantity__meu_perfil__<regra>` aparece com a chave da regra.
- Campos do administrador (só em Contactos): Departamento e Função em `contactos__departamento` /
  `contactos__funcao`; Estado em `contactos__estado` (`ativo`/`inativo`). O prefixo fora de `custom_`
  impede a Limpeza de dados ocultos de Meus dados de os apagar.

## Comportamento

- Lista e formulário de Contactos usam os grupos de Meus dados (Dados pessoais, agregado familiar,
  morada, treinamento) e por último Dados departamentais.
- Todos os campos ficam só de exibição, exceto Departamento, Função e Estado. O servidor ignora
  qualquer outro valor enviado.
- Sem botão Criar; criar registo em `membresia` é recusado.
- `record_id` do contacto: `p<entity_members.id>`. `created_by_user_id` é o utilizador da pessoa
  (Condição "Registo do utilizador" mostra o próprio contacto).

## Migração (2026-12-11, entidade 1001)

Os registos antigos de Contactos (`process_records`, `membresia`) foram copiados para Meus dados só onde
estava vazio, ligados pelo email. Contactos sem pessoa com login ficaram fora (backup).

Implementação: `appgenesis/services/contactos_view.py`.

## Notas

- "Whatsapp" de Contactos passou a `custom_tem_whatsapp` ("Tem WhatsApp") em Meus dados: um campo adicional
  com rótulo/chave igual a um campo fixo (WhatsApp = estado de verificação) não aparece em Meus dados.
- Multiplicar (agregado) num Grupo: o bloco fica no fim do grupo do campo dono e recolhe com ele; com o
  campo dono só de exibição, o bloco não mostra + / remover (`appendQuantityBlockInGroupV1`).
