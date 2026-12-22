# Inventário das superfícies administrativas de escrita

Levantamento estático dos decoradores HTTP dos domínios profile, users, entities, empresa e mensagens. Os endpoints podem agregar várias operações e os menus dinâmicos contêm configurações dependentes da entidade. A tabela não representa uma autorização para invocar endpoints arbitrários.

Das 54 superfícies inventariadas, 12 (22.2%) têm pelo menos uma operação de escrita integrada no Adam. A cobertura de cada uma é parcial, pois combina operações ou validações cuja cobertura integral ainda não foi comprovada.

| Endpoint | Fonte | Cobertura de escrita |
|---|---|---|
| `/empresa/update` | `appgenesis/routes/empresa/update_handler.py` | Manual; caso de uso ou validações ainda não integrados |
| `/entities/delete` | `appgenesis/routes/entities/delete_handler.py` | Manual; caso de uso ou validações ainda não integrados |
| `/entities/new` | `appgenesis/routes/entities/create_handler.py` | Manual; caso de uso ou validações ainda não integrados |
| `/entities/update` | `appgenesis/routes/entities/update_handler.py` | Manual; caso de uso ou validações ainda não integrados |
| `/settings/menu/create` | `appgenesis/routes/profile/process_settings/general_handlers.py` | Parcial — menu.create (apenas nova pasta Owner) |
| `/settings/menu/dados-empresa-config` | `appgenesis/routes/profile/process_settings/field_handlers.py` | Manual; regras de configuração partilhada e/ou âmbito de edição a integrar |
| `/settings/menu/delete` | `appgenesis/routes/profile/process_settings/general_handlers.py` | Manual; regras de configuração partilhada e/ou âmbito de edição a integrar |
| `/settings/menu/edit` | `appgenesis/routes/profile/process_settings/general_handlers.py` | Manual; regras de configuração partilhada e/ou âmbito de edição a integrar |
| `/settings/menu/expiry-field` | `appgenesis/routes/profile/process_settings/subsequent_field_handlers.py` | Manual; regras de configuração partilhada e/ou âmbito de edição a integrar |
| `/settings/menu/field-move` | `appgenesis/routes/profile/process_settings/additional_field_handlers.py` | Manual; regras de configuração partilhada e/ou âmbito de edição a integrar |
| `/settings/menu/list-actions` | `appgenesis/routes/profile/process_settings/subsequent_field_handlers.py` | Manual; regras de configuração partilhada e/ou âmbito de edição a integrar |
| `/settings/menu/menu-delete` | `appgenesis/routes/profile/handlers/menu_subprocess.py` | Manual; regras de configuração partilhada e/ou âmbito de edição a integrar |
| `/settings/menu/menu-move` | `appgenesis/routes/profile/handlers/menu_subprocess.py` | Manual; regras de configuração partilhada e/ou âmbito de edição a integrar |
| `/settings/menu/menu-save` | `appgenesis/routes/profile/handlers/menu_subprocess.py` | Manual; regras de configuração partilhada e/ou âmbito de edição a integrar |
| `/settings/menu/move` | `appgenesis/routes/profile/process_settings/general_handlers.py` | Manual; regras de configuração partilhada e/ou âmbito de edição a integrar |
| `/settings/menu/pending-rule` | `appgenesis/routes/profile/process_settings/subsequent_field_handlers.py` | Manual; regras de configuração partilhada e/ou âmbito de edição a integrar |
| `/settings/menu/process-additional-fields` | `appgenesis/routes/profile/process_settings/additional_field_handlers.py` | Parcial — field.create_text (campo opcional Owner, sem alteração de dados ocultos) |
| `/settings/menu/process-fields` | `appgenesis/routes/profile/process_settings/field_handlers.py` | Manual; regras de configuração partilhada e/ou âmbito de edição a integrar |
| `/settings/menu/process-lists` | `appgenesis/routes/profile/process_settings/list_handlers.py` | Parcial — list.create_manual, list.add_option (lista manual Owner) |
| `/settings/menu/process-subsequent-fields` | `appgenesis/routes/profile/process_settings/subsequent_field_handlers.py` | Parcial — condition.create_readonly (condição de igualdade, campos de texto Owner) |
| `/settings/menu/query-tab` | `appgenesis/routes/profile/process_settings/subsequent_field_handlers.py` | Manual; regras de configuração partilhada e/ou âmbito de edição a integrar |
| `/settings/menu/rotulos-subprocessos-config` | `appgenesis/routes/profile/process_settings/field_handlers.py` | Manual; regras de configuração partilhada e/ou âmbito de edição a integrar |
| `/settings/menu/session` | `appgenesis/routes/profile/process_settings/field_handlers.py` | Manual; regras de configuração partilhada e/ou âmbito de edição a integrar |
| `/settings/menu/sidebar-section-delete` | `appgenesis/routes/profile/handlers/sidebar_sections.py` | Manual; regras de configuração partilhada e/ou âmbito de edição a integrar |
| `/settings/menu/sidebar-section-move-one` | `appgenesis/routes/profile/handlers/sidebar_sections.py` | Manual; regras de configuração partilhada e/ou âmbito de edição a integrar |
| `/settings/menu/sidebar-section-save` | `appgenesis/routes/profile/handlers/sidebar_sections.py` | Manual; regras de configuração partilhada e/ou âmbito de edição a integrar |
| `/settings/menu/sidebar-sections` | `appgenesis/routes/profile/handlers/sidebar_sections.py` | Manual; regras de configuração partilhada e/ou âmbito de edição a integrar |
| `/settings/menu/unique-fields` | `appgenesis/routes/profile/process_settings/subsequent_field_handlers.py` | Manual; regras de configuração partilhada e/ou âmbito de edição a integrar |
| `/settings/mensagens/save` | `appgenesis/routes/messages.py` | Manual; configuração de credenciais permanece na interface administrativa |
| `/settings/mensagens/send-test` | `appgenesis/routes/messages.py` | Manual; envio externo exige ação explícita na interface e não é exposto ao Adam |
| `/transportes/alignment` | `appgenesis/routes/profile/handlers/transports.py` | Manual; infraestrutura de transporte reutilizada nos casos de configuração |
| `/transportes/create` | `appgenesis/routes/profile/handlers/transports.py` | Parcial — transport.create (request própria) |
| `/transportes/current` | `appgenesis/routes/profile/handlers/transports.py` | Parcial — transport.select (request própria aberta) |
| `/transportes/delete` | `appgenesis/routes/profile/handlers/transports.py` | Manual; infraestrutura de transporte reutilizada nos casos de configuração |
| `/transportes/import` | `appgenesis/routes/profile/handlers/transports.py` | Manual; infraestrutura de transporte reutilizada nos casos de configuração |
| `/transportes/import/apply` | `appgenesis/routes/profile/handlers/transports.py` | Manual; infraestrutura de transporte reutilizada nos casos de configuração |
| `/transportes/import/cancel` | `appgenesis/routes/profile/handlers/transports.py` | Manual; infraestrutura de transporte reutilizada nos casos de configuração |
| `/transportes/import/undo` | `appgenesis/routes/profile/handlers/transports.py` | Manual; infraestrutura de transporte reutilizada nos casos de configuração |
| `/transportes/release` | `appgenesis/routes/profile/handlers/transports.py` | Manual; infraestrutura de transporte reutilizada nos casos de configuração |
| `/transportes/remove-object` | `appgenesis/routes/profile/handlers/transports.py` | Manual; infraestrutura de transporte reutilizada nos casos de configuração |
| `/users/delete` | `appgenesis/routes/users/delete_handler.py` | Manual; caso de uso ou validações ainda não integrados |
| `/users/departments/delete` | `appgenesis/routes/profile/handlers/admin_lists.py` | Manual; caso de uso ou validações ainda não integrados |
| `/users/departments/save` | `appgenesis/routes/profile/handlers/admin_lists.py` | Parcial — department.create, department.update_description, department.set_status, department.delete, department.memberships (leitura). O alterar departamento (`department.update`) foi removido do Adam (PR #948) |
| `/users/functions/delete` | `appgenesis/routes/profile/handlers/admin_lists.py` | Manual; caso de uso ou validações ainda não integrados |
| `/users/functions/save` | `appgenesis/routes/profile/handlers/admin_lists.py` | Parcial — function.create, function.assign_profile, function.remove_profile, function.set_status, function.bind_department_role, function.clear_binding (funções locais) |
| `/users/generate-invite` | `appgenesis/routes/users/resend_handler.py` | Manual; caso de uso ou validações ainda não integrados |
| `/users/new` | `appgenesis/routes/users/create_handler.py` | Parcial — user.create (conta pendente, sem envio de convite) |
| `/users/profile/auth-profile-delete` | `appgenesis/routes/profile/handlers/auth_profile.py` | Manual; caso de uso ou validações ainda não integrados |
| `/users/profile/auth-profile-save` | `appgenesis/routes/profile/handlers/auth_profile.py` | Parcial — profile.create, profile.set_status (perfis locais, sem escalada de privilégio) |
| `/users/profile/personal` | `appgenesis/routes/profile/handlers/personal.py` | Manual; caso de uso ou validações ainda não integrados |
| `/users/profile/process-data` | `appgenesis/routes/profile/handlers/process_data.py` | Parcial — user.assign_department, user.remove_department (Contactos simples) |
| `/users/profile/whatsapp/verify` | `appgenesis/routes/profile/handlers/personal.py` | Manual; caso de uso ou validações ainda não integrados |
| `/users/resend-invite` | `appgenesis/routes/users/resend_handler.py` | Manual; caso de uso ou validações ainda não integrados |
| `/users/update` | `appgenesis/routes/users/update_handler.py` | Parcial — function.assign_user, function.remove_user (atribuição manual local) |
