# Módulo na função administrativa (v1)

## Regra

- A **função administrativa** tem o campo **Módulo** (`module_key`), o primeiro a ser verificado no acesso.
- Lista: `—` (vazio) e depois os processos adicionais de `app_modules`, em ordem A-Z.
- Vazio: a função vale para todas as entidades.
- Preenchido: a função só dá acesso se o módulo estiver **ativo na entidade** (`entity_module_entitlements`). Se estiver inativo, a função sai antes de se ler o perfil de autorização.
- Só o **Owner na entidade 1000** vê e grava o campo. Nas outras entidades o campo não aparece e o valor guardado não muda.
- O **perfil de autorização não tem Módulo**.
- Uma função base (ex.: Dados Básicos) também pode ter Módulo.

## Implementação

- Campo: `FUNCTIONS_ADMIN_TECHNICAL_FIELDS` (`appgenesis/admin_subprocesses/registry.py`), primeiro campo, input `functions_module_key`.
- Gravação: `FunctionsAdminRepository.save_row` (`_module_key_from_payload_v1`), que valida contra `list_configurable_modules_v1` e a permissão `pode_gerir_modulos`.
- Acesso: `_functions_with_active_module_v1` em `appgenesis/services/access_filter.py`, chamado por `effective_functions_v1`. Todas as leituras de acesso passam por ele.
- Perfil: `AuthorizationProfileAdminRepository` já não filtra por módulo.

## Migração

`scripts/operations/migrate_modulo_perfil_para_funcao_v1.py`: copia o Módulo dos perfis para as funções que os usam e remove `__modulo` dos perfis. Sem `--apply` só mostra. Funções com perfis de Módulos diferentes ou com "todos os perfis" não mudam e aparecem no relatório.
