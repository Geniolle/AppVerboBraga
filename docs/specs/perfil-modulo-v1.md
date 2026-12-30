# Perfil de autorização com Módulo (v1)

## Problema

Um perfil de autorização específico de um processo adicional (ex.: Vendedor da Livraria) deve existir
como default para todas as entidades, mas só aparecer onde esse processo está ativo.

## Regras

- **Campo Módulo** no perfil de autorização (Administrativo > Perfil de autorização). A lista vem de
  `app_modules` (processos adicionais, não core, ativos), em ordem A-Z. Nunca lista fixa no código.
- **Vazio** (padrão): o perfil aparece em todas as entidades, como antes.
- **Preenchido**: o perfil só aparece, e só dá acesso, na entidade que tem o módulo com
  `entity_module_entitlements.status = active`.
- **Inativo**: o perfil continua atribuído às funções, mas não aparece nem é aplicado até o módulo voltar a ser ativado.
- **Ativar e desativar processos adicionais**: só o Owner, com a entidade 1000 como contexto ativo
  (`pode_gerir_modulos_v1`). Qualquer outra entidade ou outro administrador não altera a ativação.
  A entidade ativa noutra sessão nunca liga nem desliga módulos.
- **Perfil Default do Owner** (scope `all`) com Módulo: cada entidade que o vê decide pelo seu próprio módulo, não pelo do Owner.

## Implementação

- `appgenesis/services/entity_module_toggles.py`: `list_configurable_modules_v1`, `module_active_v1`, `pode_gerir_modulos_v1`.
- `appgenesis/admin_subprocesses/repositories/auth_profile_repository.py`: valor `__modulo` na linha do perfil;
  `list_rows` filtra pelo módulo da entidade que vê o perfil.
- `appgenesis/admin_subprocesses/registry.py` e `appgenesis/services/auth_profile_entity_scope.py`: campo `module_key`.
- `appgenesis/routes/profile/handlers/auth_profile.py`: valida o módulo contra a lista configurada.
- `appgenesis/routes/entities/update_handler.py` e `page_handler.py`: gravação e visibilidade dos processos adicionais só para o Owner na 1000.

Sem migration: o valor é guardado nos dados do menu Administrativo, como os restantes campos do perfil.

## Pendente

- Adam (AGENTS.md secção 19): o catálogo de perfis deve conhecer o campo `module_key` antes de ser usado por ações do Adam.
