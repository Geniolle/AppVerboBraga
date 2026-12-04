# Colunas responsivas (regra global)

Todas as colunas do sistema (grids de campos, cards, formularios e listas de colunas dentro de `.content`) devem se adaptar ao tamanho da tela. Vale para as colunas atuais e para as criadas no futuro.

## Regra

1. Todo grid de colunas dentro de `.content` deve ter `grid` ou `columns` no nome da classe (ex.: `personal-grid`, `form-columns`).
2. A regra global fica em `static/css/new_user/12_colunas_responsivas_v1.css`, carregada por ultimo em `templates/new_user.html`.
3. Breakpoints:
   - ate 1100px: colunas via `repeat(auto-fit, minmax(min(100%, 280px), 1fr))`; filhos perdem `grid-column` fixo.
   - ate 720px: uma coluna (`minmax(0, 1fr)`).
4. Nao criar `grid-template-columns` fixo com 3+ colunas sem breakpoint. Nao usar ID seletor para colunas sem `@media`.
5. Tabelas seguem o scroll horizontal de `05_responsive.css` (`min-width` da tabela).

## Por que

Regras com ID (ex.: `#dynamic-process-card .personal-grid`) vencem a grade generica e ficavam com 3 colunas em telas estreitas. A regra global usa `!important` para vencer esses casos.

## Como validar

- Redimensionar para 900px e 600px na pagina afetada; campos devem empilhar ou reorganizar.
- Teste: `tests/test_colunas_responsivas_v1.py`.
