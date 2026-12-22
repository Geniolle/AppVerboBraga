# Estado da implementação do Adam

## Referência e âmbito

Ramo local `codex/projeto-adam`, worktree separado a partir de master b4886621. As alterações anteriores do checkout principal foram preservadas. Nenhuma publicação, PR, push ou alteração de dados em produção. A validação utiliza contas fictícias e PostgreSQL descartável local.

## Entregas implementadas

- Motor determinístico de intenção, catálogo fechado com 49 capacidades (24 de escrita), orientação funcional e grafo de dependências.
- Contexto autenticado, permissões e módulos existentes, vinculação à entidade selecionada, CSRF, limites de pedidos e suporte read-only bloqueado.
- Diagnósticos de colaboradores, funções, perfis, departamentos, cargos, menus, campos, opções de lista, registos e módulos.
- Criação e estado de departamento, descrição, utilizador pendente, perfil de consulta de registos próprios e estado de perfil local.
- Funções comuns, atribuições manuais, associação automática por departamento/cargo, remoção de vínculos e preservação dos restantes acessos.
- Configuração estrutural Owner de novos menus, campos de texto opcionais, listas manuais e condições de só leitura, com revalidação e rollback quando o serviço oficial indica tratamento de dados ocultos.
- Requests de configuração próprias, seleção, controlo de bloqueios e registo oficial de objetos. Estado privado do Adam excluído dos snapshots e imports.
- Planos de confirmação única, expiração, revalidação e histórico por ator. Widget em português integrado no painel, recursos estáticos nos quatro idiomas existentes, personagem, navegação e modo preventivo por pedido.

## Evidências de validação

- Referência inicial local com 83 testes direcionados aprovados.
- Regressão final da aplicação pelo comando de CI (12 exclusões da configuração atual), 1.385 testes aprovados, 8 ignorados e 2 avisos de depreciação de dependências. A execução incluiu o código de todas as 44 capacidades.
- 72 testes dirigidos aprovados na execução final (12 opcionais ignorados pelo comando local e validados nas execuções dedicadas), incluindo a associação manual e automática, transporte, âmbito Owner, campos/condições, revalidação e rollback.
- Pyflakes, validação sintática JavaScript e git diff --check concluídos.
- PostgreSQL descartável em Docker, com criação de departamentos, confirmação concorrente, cancelamento, consulta isolada, criação de utilizador pendente e funções.
- Simulação local de staging com transportes ativos. O teste HTTP autenticado criou e selecionou requests e criou efetivamente menu, lista, opções, dois campos, condição e departamento. A inspeção da base descartável confirmou os tipos de objetos menu e departments e zero objetos de estado privado Adam.
- Teste HTTP autenticado com dois colaboradores fictícios ativos, mesmo nome, menu e perfil dedicados. O Adam distinguiu a referência ambígua, a ausência de vínculo e a ausência de acesso. A atribuição automática passou a conceder acesso após o vínculo correto; a atribuição manual manteve o acesso após retirar o vínculo; retirar a atribuição manual revogou o acesso.
- Validação web desktop e móvel em Chromium local, tanto no painel real como nos testes do widget. O fluxo HTTP e os testes de interface foram reexecutados na versão final.
- Testes HTTP adicionais verificaram a rejeição de intenção desconhecida e operação sem autorização, reconhecimento de configuração criada pela rota administrativa nativa, invalidação de plano concorrente, bloqueio de objetos reservados por outra request, alerta fundamentado de função com referência inválida e isolamento efetivo em duas sessões autenticadas do mesmo utilizador.
- Dez cenários de teste HTTP real distintos e dois testes de componente do widget passaram; abrangem os cenários funcionais indicados na tabela. O cenário de erro técnico foi exercitado com falha injetada na rota.
- Alembic check em base PostgreSQL recém-migrada identificou as mesmas quatro divergências existentes no master de referência (índice e tabela process_records, default da entidade menu fields, e tipo de support_entity_link_events.link_id). Nenhuma migração/modelo foi alterado.

## Cenários de aceitação

| Cenário | Evidência disponível | Estado |
|---|---|---|
| 1 — Colaborador ativo com vínculo | HTTP autenticado e diagnóstico após vínculo real | Aprovado no âmbito testado |
| 2 — Vínculo ausente, correção e revalidação | HTTP autenticado, vínculo real e acesso derivado | Aprovado |
| 3 — Função necessária ausente | HTTP autenticado, diagnóstico de menu antes e depois do vínculo | Aprovado |
| 4 — Departamento inativo | HTTP autenticado, mudança de estado e diagnóstico | Aprovado |
| 5 — Menu sem autorização | HTTP autenticado, evidência de ausência de concessão | Aprovado |
| 6 — Criação de função | HTTP autenticado, repositório oficial | Aprovado |
| 7 — Funcionalidade desconhecida | HTTP autenticado, intenção desconhecida e chave arbitrária rejeitada | Aprovado |
| 8 — Nomes semelhantes | HTTP autenticado com duas contas homónimas | Aprovado |
| 9 — Operação não autorizada | HTTP anónimo, execução desativada numa entidade autenticada e revogação antes da confirmação em teste de rota | Aprovado |
| 10 — Repetição | HTTP autenticado, ausência de duplicados nas operações testadas | Aprovado |
| 11 — Configuração manual reconhecida | POST autenticado da rota administrativa oficial, seguido de consulta no Adam | Aprovado |
| 12 — Alteração entre plano e confirmação | Plano Adam, gravação manual concorrente pela rota oficial e confirmação bloqueada | Aprovado |
| 13 — Erro técnico | Teste de rota com falha injetada e resposta estruturada | Aprovado em integração de rota; falta E2E num servidor separado com falha controlada |
| 14 — Monitorização preventiva | HTTP autenticado, função fictícia com perfil indisponível, alerta deduplicado e referência preservada | Aprovado |
| 15 — Entidades múltiplas | Mesmo utilizador fictício autenticado pelo fluxo oficial em duas entidades, listas isoladas e política de execução independente | Aprovado |

## Limitações e trabalho restante

O Adam cobre parcialmente 12 das 52 superfícies administrativas HTTP inventariadas (23,1%). A matriz em COVERAGE.md e INVENTORY.md detalha a cobertura. O modelo atual privilegia operações de configuração aditivas ou reversíveis e a validação pelo código oficial. Faltam, entre outros, edição genérica de menus e sessões, tipos de campo adicionais, listas automáticas, condições que ocultam dados, layouts, ações avançadas, administração granular de perfis e funções, gestão de entidades, importação/libertação de requests e casos de Contactos com validações particulares.

O conhecimento funcional tem três temas estruturados e não inventaria todas as regras de cada processo disponível na aplicação. A monitorização é por pedido, com deduplicação e intervalo por ator. O histórico é limitado a cem eventos; não há exportação administrativa completa. Os diagnósticos e rótulos funcionais permanecem em português.

O staging externo não foi utilizado. A validação ocorreu numa instalação local real configurada com APP_ENVIRONMENT=staging para exercitar transportes. Os containers, a rede e os dados de teste descartáveis foram removidos após a validação. Os resultados e as capturas de ecrã permanecem disponíveis.

**Estado global — parcialmente concluído.** O catálogo e as operações registadas estão implementados e validados no âmbito descrito. A cobertura integral e os cenários E2E restantes continuam pendentes.
