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
- Campos do administrador vêm da configuração, nunca do código: é campo do administrador todo o campo
  da Configuração dos campos de Contactos que **não existe em Meus dados** (fora as colunas da pessoa e
  o Estado). Hoje: Departamento (`custom_departamento`) e Cargo (`custom_funcao`). Gravam em
  `contactos__<chave sem custom_>` (ex.: `contactos__departamento`, `contactos__funcao`); Estado em
  `contactos__estado` (`ativo`/`inativo`). O prefixo fora de `custom_` impede a Limpeza de dados
  ocultos de Meus dados de os apagar. Criar um campo novo só em Contactos torna-o editável aqui.
- A chave interna nunca deriva da descrição: renomear o campo (ex.: Função → Cargo) mantém a chave e os
  dados gravados. Sem a configuração de Meus dados, nenhum campo fica editável.

## Comportamento

- Lista e formulário de Contactos usam os grupos de Meus dados (Dados pessoais, agregado familiar,
  morada, treinamento) e por último Dados departamentais.
- Todos os campos ficam só de exibição, exceto os campos do administrador e o Estado. O servidor
  ignora qualquer outro valor enviado.
- Sem botão Criar; criar registo em `membresia` é recusado.
- `record_id` do contacto: `p<entity_members.id>`. `created_by_user_id` é o utilizador da pessoa
  (Condição "Registo do utilizador" mostra o próprio contacto).

## Migração (2026-12-11, entidade 1001)

Os registos antigos de Contactos (`process_records`, `membresia`) foram copiados para Meus dados só onde
estava vazio, ligados pelo email. Contactos sem pessoa com login ficaram fora (backup).

Implementação: `appgenesis/services/contactos_view.py`.

## Notas

- Whatsapp / Number whatsapp: removidos de Meus dados, de Contactos e dos dados das pessoas (2026-12-11, a pedido).
- Multiplicar (agregado) num Grupo: o bloco fica no fim do grupo do campo dono e recolhe com ele; com o
  campo dono só de exibição, o bloco não mostra + / remover (`appendQuantityBlockInGroupV1`).
- O Objeto do perfil só pode reduzir os campos editáveis (campos do administrador ∩ Objeto); nunca torna editável um dado de Meus dados.
- Inativos escondem-se por perfil (Ocultar: `membresia.__inativos`), configuração, não código.

## Multiplicar no administrador (2026-12-14)

- Departamento + Cargo podem repetir-se como um bloco (Multiplicar, regra `departamento_cargo`).
- Os blocos ficam em `quantity__membresia__<regra>` (JSON), não em `contactos__*`.
- Lista: cada bloco numa linha, pares "Departamento — Cargo" separados por vírgula, na coluna do primeiro campo repetido.
- Manual com "+" e "−", até ao máximo do grupo; sem campo de quantidade ligado.
