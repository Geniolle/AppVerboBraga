# Sincronizar textos ao mudar o nome de um menu (v1)

## Regra

Ao gravar um novo nome de menu (`update_sidebar_menu_label`), os textos visíveis **exatamente iguais ao nome antigo** (sem diferença de maiúsculas/acentos) mudam para o novo nome no mesmo momento:

- `process_list_config.singular_label`, `plural_label` e `admin_subprocess_plural_label` do menu;
- cabeçalhos (Campos adicionais tipo Cabeçalho) com esse nome;
- nome dos perfis de autorização (`custom_perfil`, `custom_nome_do_perfil`) cujo menu de origem é esse menu, em todas as entidades que têm o menu.

## Fora do âmbito

- Chaves internas (`menu_key`, `__key`, chaves de campos) nunca mudam.
- Campos de dados com o mesmo texto (ex.: campo "Membresia" em Frequência dos cultos) e textos de outros menus ficam.

## Implementação

`appgenesis/services/process_settings/menu_rename_sync.py`; testes em `tests/test_menu_rename_sync_v1.py`.
