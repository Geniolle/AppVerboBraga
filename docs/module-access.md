# Module Access — Referência Técnica

Updated: 2026-12-27

## Visão Geral

O AppGenesis usa um sistema de módulos configuráveis para controlar o acesso a funcionalidades pagas.

## Tabelas

### `app_modules`

Registo de todos os módulos disponíveis na plataforma.

| Coluna | Tipo | Descrição |
|---|---|---|
| `module_key` | `VARCHAR` | Chave única do módulo (ex. `tesouraria`) |
| `module_name` | `VARCHAR` | Nome legível |
| `is_core` | `BOOLEAN` | Se `True`, o módulo é sempre acessível sem entitlement |
| `is_active` | `BOOLEAN` | Se `False`, o módulo está globalmente desativado |

### `entity_module_entitlements`

Registo de acesso por entidade a módulos não-core.

| Coluna | Tipo | Descrição |
|---|---|---|
| `entity_id` | `INTEGER` | FK para `entities.id` |
| `module_key` | `VARCHAR` | Chave do módulo |
| `status` | `VARCHAR` | `"active"` ou `"inactive"` |
| `starts_at` | `TIMESTAMP` | Data de início do acesso (opcional) |
| `expires_at` | `TIMESTAMP` | Data de expiração do acesso (opcional) |

## Módulos Registados

| `module_key` | `is_core` | Estado |
|---|---|---|
| `home` | ✅ Core | Ativo |
| `administrativo` | ✅ Core | Ativo |
| `meu_perfil` | ✅ Core | Ativo |
| `tesouraria` | ❌ Pago | Planeado — sem rotas funcionais ainda |
| `livraria` | ❌ Pago | Ativo na entidade Nº 1000 (`docs/specs/livraria-entidades-v1.md`): menus, acesso, tabelas, catálogo, importação da folha, compras e stock (`docs/specs/livraria-pos-v1.md`) |
| `cantina` | ❌ Pago | Ativo na entidade Nº 1000: ponto de venda, catálogo com menus, compras, stock, caixa, relatórios e importação da folha (`docs/specs/cantina-pos-v1.md`) |
| `mercadorias` | ❌ Pago | Em construção, por instalar: stock dos cabazes e do material de uso ou consumo (`docs/specs/mercadorias-v1.md`) |

## Função de Resolução

```python
from appgenesis.domains.modules.permissions import resolve_module_access

result = resolve_module_access(session, entity_id, "tesouraria")
# -> ModuleAccessGranted(module_key="tesouraria")
# -> ModuleAccessDenied(reason="...")
```

### Regras de Resolução

1. Se o módulo não existir ou estiver `is_active=False` → **Negado**.
2. Se o módulo for `is_core=True` → **Concedido** (sem verificar entitlement).
3. Se não existir `entity_module_entitlements` com `status="active"` → **Negado**.
4. Se o acesso ainda não começou (`starts_at > now`) → **Negado**.
5. Se o acesso expirou (`expires_at < now`) → **Negado**.
6. Caso contrário → **Concedido**.

## Menus que abrem um módulo

`appgenesis/modules/menus.py` diz que módulo e que rota pertencem a cada menu. `drop_unavailable_module_menus_v1` tira do menu lateral, do app e do Adam os menus cujo módulo a entidade não tem ativo, mesmo para quem vê todos os menus. A rota usa a mesma regra e responde 403.

Um módulo ativa-se por entidade em Administrativo → Entidade → Processos adicionais (`entity_module_toggles.py`). Só a Owner o muda, e só quando o grupo vem no formulário (`module_toggles_present`). A lista vem de `app_modules`. Regras próprias de um módulo ao ligar ou desligar ficam nesse serviço, como a da Livraria.

## Módulo Tesouraria — Estado Atual

O módulo `tesouraria` está registado em `app_modules` com `is_core=False, is_active=True`.

**Não existem rotas FastAPI para `/tesouraria` ou qualquer subpath.**

As referências a rotas de Tesouraria no seed (`scripts/modules/seed_app_modules.py`) são
placeholders para implementação futura. A decisão de não criar UI falsa está documentada
no [ADR-003](file:///c:/workspace/AppVerboBraga/gsd/adr/ADR-003-module-entitlement-strategy.md).

## Contrato Para Implementações Futuras

Quando um módulo pago for implementado:

1. Criar rotas reais em `appgenesis/routes/<module_key>/`.
2. Cada rota deve chamar `resolve_module_access` antes de servir conteúdo.
3. Se `ModuleAccessDenied`, retornar erro `403 Forbidden`.
4. O menu lateral deve verificar o acesso antes de renderizar entradas do módulo.
5. Nunca confiar no frontend para esconder módulos pagos.

Nas entidades que não são a Owner, os menus de um módulo inativo também não aparecem na lista de Definições nem no «Processo relacionado» dos tickets (`drop_inactive_module_rows_v1`). A Owner vê-os sempre, para os configurar.
