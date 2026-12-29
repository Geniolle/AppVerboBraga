# Objeto de autorização por aba (v1)

Estado: proposta. Sem código nesta etapa.

## 1. Problema

O Objeto de um perfil (`profile.objeto`) guarda tokens `processo.campo` (`:v` = só visualizar).
O acesso a um campo é o **mesmo em todas as abas** do processo, e é a **união** dos perfis aplicáveis
(`object_field_modes_v1`, `access_filter.py`).

Caso real: Reporte Infantil.
- Aba **Reporte sala**: formulário com Status incidente e Resolução do incidente.
- Aba de consulta **Reporte ocorrência** (`query_tabs`): mesmos registos, filtrados. É aqui que o líder
  deve tratar o incidente.
- O líder vê Status e Resolução também na aba Reporte sala. Tirar os campos do perfil de sala apaga-os
  também na consulta. Juntar uma segunda função com os campos abre-os na sala (união).

Causa: o Objeto não tem aba. Consultas (`query_tabs`) não entram no Objeto nem no select de Cabeçalho
(`profile.py:636-644`, de propósito: "não tem campos e deixaria o Objeto vazio (acesso total)").

## 2. Objetivo

Um campo pode ser concedido **só numa aba**. Uma consulta pode ter o seu próprio Objeto, com os campos
da seção de origem. Perfis sem aba (token antigo) continuam a valer como hoje.

## 3. Modelo

Token novo: `processo.campo@aba` (ex.: `app_reporte.custom_status@custom_reporte_ocorrencia`), com
`:v` opcional no fim (`app_reporte.custom_status@custom_reporte_ocorrencia:v`).

- `aba` = chave de Cabeçalho ou de consulta (`query_tabs[].key`).
- Sem `@aba` = token antigo: vale em todas as abas (compatibilidade, perfis em produção não mudam).
- `@todos` = todas as abas do processo.

Regras:
1. Um campo é visível/editável numa aba se existir um perfil aplicável com `exibir` cujo Objeto tenha o
   token desse campo com `@aba` igual à aba, ou sem `@aba`, ou `@todos`.
2. Consulta: campo visível na consulta se o token tiver `@` com a chave da consulta. Os campos mostrados
   na consulta são os da seção de origem (`source_section`), com o mesmo modo (exibir/editar).
3. Editar (alterar) só se o perfil tiver `editar` e o token não tiver `:v`. Consulta não grava nada
   (`query_tabs.py`: "não grava nada de novo").
4. Save (`process_record_save.py`) usa a aba do formulário aberto. Sem aba conhecida, usa só tokens sem
   `@aba` ou `@todos` (fail closed). Nunca a união com tokens de outras abas.
5. Ocultar (`abas_ocultas`) e Condição (`registo_utilizador`, `departamento_funcao`, `todos_registos`)
   não mudam.

## 4. Pontos de código afetados

Leitura (acesso):
- `access_filter.py`: `object_field_modes_v1`, `object_field_levels_v1`, `allowed_object_fields_v1`,
  `granted_object_fields_v1`. Ganham parâmetro `tab` opcional. Sem `tab`, comportamento atual (união
  dos tokens sem `@`, mais `@todos`).
- Consumidores sem aba (`page.py`, `scale_swaps.py`, `pending_records.py`, `auto_scale/publish.py`,
  `message_form.py`, `adam/*`): mantêm a chamada atual. Revisão caso a caso antes de mudar.

Configuração (perfil):
- `services/profile.py`: `resolve_auth_object_options_v1` inclui consultas (`query_tabs`) com os campos
  da `source_section`, e gera o valor `campo@consulta`.
- `templates/macros/admin_subprocess.html`: linhas do Objeto com `data-groups` por aba (já existe).
- `auth_profile.py`: validação do Objeto contra o Cabeçalho (já existe; aceita consultas).
- `static/js/modules/auth_profile_menu_origin_filter_v1.js`: sem alteração (já refaz listas multi).

Formulário e lista:
- `page_handler.py`, `process_tabs.py`, `mobile_forms.py`: passam a aba ativa aos níveis de campo.

## 5. Compatibilidade e dados

- Nenhuma migration. `profile.objeto` é texto já existente.
- Perfis em produção (`Reporte Infantil (Líder)` etc.) têm tokens sem `@aba`. Não mudam.
- Para o caso do líder: (a) perfil sala sem Status/Resolução; (b) perfil consulta com `custom_status@…`
  e `custom_resolucao_do_incidente@…`. Só depois de implementado.

## 6. Fases (um PR cada)

1. **Modelo e leitura**: `parse` de `@aba`, `object_field_modes_v1(tab=…)`, testes unitários sem
   mudança de comportamento para tokens antigos.
2. **Configuração**: consultas no select de Objeto e no select de Cabeçalho; tokens `@aba` gravados.
3. **Formulário e lista**: níveis por aba na página e na consulta; teste de Selenium só se mudar layout.
4. **Save**: validação por aba; teste de que Status não grava a partir do formulário da sala.
5. **Adam e diagnósticos**: `domains/adam/*` com a aba quando aplicável.

Cada fase: spec atualizado, testes da fase, CI verde, merge só com pedido explícito.

## 7. Testes obrigatórios

- Token sem `@aba` = comportamento atual (união, `:v`, `@todos`).
- Consulta com token `@consulta`: campo visível na consulta, oculto na sala.
- Save pela sala de campo concedido só na consulta: 403 / campo mantido.
- Perfil de sala sem Status: campo oculto na sala; líder com perfil de consulta vê na consulta.
- Mojibake: nenhum `Ã`, `Â`, `�` nos textos.

## 8. Riscos

- Controlo de acesso: erro aqui expõe dados. Fail closed em todas as dúvidas.
- Consumidores sem aba continuam com união: documentado acima, revisão antes da fase 3.
- Perfil de consulta sem campos da seção de origem = acesso total (regra atual). Na configuração,
  exigir pelo menos um campo.

## 9. Pendente

- Decisão: Status e Resolução ficam na seção Reporte sala (com `@todos` ou sem aba) e a consulta só os
  mostra? Ou saem da sala (campos só da consulta)? Depende da resposta antes da fase 3.
