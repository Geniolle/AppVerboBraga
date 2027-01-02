# Matriz de cobertura

Inventário funcional baseado no código da aplicação em master, commit b4886621. O inventário agrupa funcionalidades por superfície e distingue consultas, diagnósticos e escritas. A disponibilidade depende de contexto e permissões. Os rótulos reais provêm das configurações da entidade.

| Área | Fonte oficial | Capacidades implementadas | Limites |
|---|---|---|---|
| Entidade e sessão | services/session.py, permissions.py | Contexto backend | Sem criação/edição de entidades |
| Utilizadores e colaboradores | models/entity_scoped.py, services/contactos_view.py | user.diagnose, user.create, collaborator.count, function.assign_user, function.remove_user, authorization.list | Criação pendente sem envio de convite; consulta e atribuição para utilizadores comuns vinculados |
| Departamentos | DepartmentsAdminRepository | department.list, .diagnose, .create, .update_description, .delete | Inclui department.set_status e eliminação (só inativos, sem vínculos) |
| Cargos | organization_options, active_role_values | role.list, .diagnose | Sem alteração da lista de cargos |
| Vínculos | services/department_memberships.py | user.assign_department, user.remove_department, team.list, department.leader, department.memberships | Configuração simples e autorização integral; preserva os restantes vínculos. Nas consultas, o administrador vê a entidade e o líder só os departamentos que lidera. Não atribui nem mostra os cargos do departamento de cada pessoa (`positions`), mas preserva-os |
| Funções | FunctionsAdminRepository | function.list, .create, .assign_profile, .remove_profile, .assign_user, .remove_user, .set_status, .bind_department_role, .clear_binding | Funções locais comuns, sem alterar funções protegidas ou acesso do ator |
| Perfis de autorização | AuthorizationProfileAdminRepository | profile.list, .diagnose, .create, .set_status, authorization.diagnose, configuration.check | Cria perfil de consulta de registos próprios e altera estado de perfil local; sem eliminação ou escalada |
| Menus e sessões | menu_settings.py, services/page.py | menu.list, menu.create, session.list, menu.check_visibility, authorization.diagnose | Cria pasta configurável Owner; sem editar/eliminar menus ou sessões |
| Processos e subprocessos | menu_settings.py, services/process_records_service.py | process.guide, process.diagnose, record.fill | Passos, abas e campos que a pessoa vê, com condições; contagem de campos e condições. Sem ler registos; edição permanece na interface |
| Campos, listas e grupos | services/process_settings/ | process.diagnose, field.diagnose, field.diagnose_record, field.create_text, list.diagnose, list.create_manual, list.add_option | Campo de texto opcional e lista manual em menus Owner; restantes tipos pela interface |
| Condições e objetos | services/access_filter.py, services/profile.py | authorization.diagnose, authorization.scope, menu.check_visibility, condition.create_readonly | Condição de igualdade com efeito só leitura em dois campos de texto visíveis Owner; condições de ocultação continuam manuais |
| Módulos | domains/modules/permissions.py | module.diagnose e filtro de disponibilidade | Sem configurar entitlements |
| Configuração administrativa | admin_subprocesses/, transport_requests.py | transport.list, transport.create, transport.select e alterações administrativas registadas | Registo oficial de objetos e bloqueio de requests; sem libertação/importação/exportação de requests |
| Mensagens da Agenda | routes/messages.py, services/whatsapp_settings.py | Nenhuma capacidade Adam | Credenciais ficam cifradas e só são geridas na interface administrativa; envio externo exige ação explícita e não é exposto ao Adam |
| Histórico e auditoria | entity_menu_data, Adam | Histórico por ator, confirmação, cancelamento | Histórico resumido, sem exportação ou consulta de outros atores |
| Monitorização | configuration.check | Perfis indisponíveis em funções locais | Sem tarefas de fundo, usa pedidos de verificação controlados |
| App móvel | routes/mobile_adam.py | As mesmas capacidades, permissões e confirmações do site | Ativar e configurar o Adam só no site |
| Ajuda e dependências | Adam/catalog.py, knowledge.py | knowledge.explain | Três tópicos estruturados |

## Cobertura quantitativa

O catálogo contém 52 capacidades registadas, incluindo 24 operações de escrita. O [inventário de superfícies HTTP](INVENTORY.md) documenta as 54 superfícies administrativas de escrita e mede a cobertura parcial de 12 (22.2%). Uma percentagem global de todas as funcionalidades dinâmicas não é justificável sem inventariar as configurações de cada entidade.

## Dependências

```mermaid
flowchart TD
    E[Entidade ativa] --> U[Utilizador autorizado]
    U --> V[Vínculo departamental]
    D[Departamento] --> V
    C[Cargo] --> V
    V --> F[Função efetiva]
    M[Atribuição manual ou base] --> F
    F --> P[Perfil de autorização]
    P --> ME[Menu]
    P --> A[Ações]
    P --> O[Condições e objetos]
    ME --> PR[Processo configurável]
    O --> PR
    MO[Módulo e entitlement] --> ME
```

A resolução de funções e autorizações utiliza o motor atual do AppGenesis. O grafo descreve relações funcionais e não constitui uma fonte paralela de permissões.

## Pendente

- Livraria (`docs/specs/livraria-pos-v1.md`): os menus seguem o módulo e o acesso da pessoa, e `module.diagnose` já reconhece o módulo. O Catálogo (com os fornecedores e a pesquisa do ISBN e da capa no site deles, e o Scanner, que lê o livro por fotografia, no site e no app), as Compras e stock, o Ponto de venda (com o crédito e as dívidas) e a Caixa (com as entregas à Tesouraria, as formas de pagamento, as campanhas, os pontos e vouchers e as definições) têm ecrã próprio e gravam-se só nele, tal como a importação da folha. Os Relatórios são só de leitura, no ecrã deles. O check-in por QR (`docs/specs/livraria-pontos-v1.md`) só o faz a própria pessoa. O nome, o logótipo e as entidades que compram na loja (`docs/specs/livraria-entidades-v1.md`) mudam-se só em Caixa > Definições. Não há capacidades de catálogo, vendas, stock, caixa, campanhas ou pontos.
- Cantina (`docs/specs/cantina-pos-v1.md`): os menus seguem o módulo e o acesso da pessoa, e `module.diagnose` reconhece o módulo. O Adam ainda não explica nem opera os ecrãs da Cantina, incluindo as faturas enviadas, que só se leem, reveem e registam em Compras e stock > Faturas.
- Mercadorias (`docs/specs/mercadorias-v1.md`): igual à Cantina. Os menus seguem o módulo e o acesso da pessoa, e o Adam não explica nem opera os ecrãs, incluindo o Scanner na app e os valores iniciais dele. Um departamento com saídas registadas não se elimina; o Adam recebe a mesma recusa (`in_supplies`).
- Blocos do líder no Home (`docs/specs/home-lider-v1.md`): o Adam ainda não explica nem configura estes blocos. Por decidir e implementar numa etapa do Adam.
