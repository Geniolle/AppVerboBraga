# UI Style Guide

Este guia define o padrao visual minimo para campos e botoes no AppGenesis.

## Fonte da verdade

- Tokens globais: `static/css/ui-standards.css`
- Implementacao por pagina:
  - `static/css/new_user/*.css` (antigo `new_user.css`, por componente; a ordem numerada é a cascata)
  - `static/css/login.css`
  - `static/css/user_invite_accept.css`

## Entrada (login) em vidro

O login, a escolha da entidade, as páginas da palavra-passe e o convite partilham `static/css/login.css`: fundo do universo (`static/img/login-universo.webp`, gerado para o projeto, sem direitos de terceiros), cartão em vidro e texto claro. As cores vêm das variáveis do topo desse ficheiro; uma cor clara fixa num campo ou num cartão deixa o texto ilegível. Quem pede menos transparência no sistema recebe o cartão opaco. `user_invite_accept.css` só tem o que o convite acrescenta.

## Campos (input/select/textarea)

- Altura padrao de controle: `42px`
- Padding horizontal: `12px`
- Border radius: `6px`
- Tamanho de fonte: `14px`
- Borda padrao: `#cfd5df`
- Focus:
  - cor da borda `#8fb4e7`
  - ring `0 0 0 3px rgba(47, 108, 229, 0.14)`

Tokens usados:

- `--ui-control-height`
- `--ui-control-padding-x`
- `--ui-control-border-radius`
- `--ui-control-border-color`
- `--ui-control-focus-border`
- `--ui-control-focus-ring`

## Botoes padrao de acao

- Border radius: `6px`
- Fonte: `14px`
- Peso: `600`
- Padding horizontal: `15px`
- Line-height: `1.2`

Tokens usados:

- `--ui-button-padding-x`
- `--ui-button-border-radius`
- `--ui-button-font-size`
- `--ui-button-font-weight`
- `--ui-button-line-height`

## Espacamento entre campos empilhados (regra global)

Campos do editor "Layout do campo" (Ocupacao no formulario, Ocupacao da linha, etc.) ficam em coluna flex com `gap: 12px` em `.process-field-layout-body-v1`. O espaco entre o select de cima e o rotulo do campo seguinte deve ser igual ao espaco entre rotulo e select. Novo campo de layout herda isso automaticamente; nao usar margens soltas.

## Excecoes permitidas

- Botoes iconicos compactos (`.table-icon-btn`, paginacao, remover item) podem manter tamanho proprio.
- Componentes de navegacao (topbar/menu) nao devem herdar estilo de botoes de formulario.

## Regra de manutencao

Quando criar nova tela:

1. Reutilizar os tokens de `ui-standards.css`.
2. Evitar valores hardcoded para tamanho de campo e botao.
3. Se precisar de variacao, criar classe derivada mantendo os tokens base.

## Paginacao de tabelas e listas (regra global)

Toda tabela ou lista paginada usa o rodape "Mais / Menos" do controlador partilhado.
Especificacao completa (medidas, regras e como ligar): `docs/specs/rodape-paginacao-mais-menos.md`.
