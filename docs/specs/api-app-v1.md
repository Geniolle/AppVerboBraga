# API do aplicativo (v1)

Ligação do app Android/iPhone ao Gênesis: login, aparelhos, menus e registos (ver, criar, editar, mudar o estado e eliminar).

## Regras

1. **A configuração é só do site.** `administrativo`, `sessoes`, `empresa`, `perfil`, `perfil_de_autorizacao` e
   `funcoes_administrativas` nunca saem na API, seja qual for o perfil (`SITE_ONLY_MENU_KEYS`).
2. **O app nunca mostra mais do que o site.** Menus, abas, campos e registos vêm de `resolve_actor_processes_v1`
   (`services/page.py`), a mesma função que alimenta a página. A opção Aplicativo só reduz.
3. **Um valor só sai se o campo for visível para a pessoa naquele registo:** Objeto do perfil, abas ocultas, campos
   ocultos pela função e Campos Subsequentes. A pesquisa corre depois disso, e uma aba de consulta só aparece a
   quem vê o campo da condição.
4. **Só `Authorization: Bearer`.** O cookie do site é ignorado; por isso `/api/mobile/v1/` não passa pela
   verificação de origem (`services/csrf.py`).
5. **Falha fechada:** menu desconhecido, sem acesso ou desligado responde sempre 404, sem dizer qual é o caso.

## Sessão do app

| Token | Duração | Onde fica |
|---|---|---|
| Acesso | 15 minutos | Só no app; assinado com `APP_SECRET_KEY` |
| Renovação | 30 dias sem uso, 180 dias no total | Cofre do telemóvel; na BD só o hash (`mobile_sessions`) |

- O token de renovação muda a cada uso. O anterior serve mais 60 segundos, para o caso de a resposta se perder na
  rede. Fora disso, um token antigo fecha o aparelho, porque pode ter sido copiado.
- **O app tem de fazer uma renovação de cada vez.**
- Cada pedido passa por `get_current_user`: conta inativa, palavra-passe nova, vínculo retirado ou entidade inativa
  fecham o app no pedido seguinte.
- O limite de tentativas do login é o do site, na mesma contagem.
- **Sair usa o token de renovação**, para funcionar mesmo com o de acesso expirado.
- No máximo 10 aparelhos por conta, somando as entidades; o seguinte fecha o que está há mais tempo sem uso.

## Endereços (`/api/mobile/v1`)

| Método | Caminho | Para quê |
|---|---|---|
| POST | `/auth/login` | Email, palavra-passe, aparelho e `login_directory` (o "@entidade" do site, opcional). Devolve os tokens ou `status: escolher_entidade` |
| POST | `/auth/choose-entity` | Mesma palavra-passe em várias entidades: escolher uma |
| POST | `/auth/refresh` | Renovar os tokens |
| POST | `/auth/logout` | Sair neste aparelho, com o token de renovação |
| GET | `/me` | Pessoa e entidade |
| POST | `/me/form` | Uma aba de Meus dados para os valores atuais. Não grava. `tab`, `values` |
| POST | `/me/data` | Gravar uma aba de Meus dados: `tab`, `values` e `groups`, só com o que mudou |
| GET | `/devices` | Aparelhos ligados a esta conta, em todas as entidades |
| POST | `/devices/{id}/revoke` | Fechar um aparelho da própria conta |
| GET | `/menus` | Menus do app, ordem, ícone, atalhos e ações do perfil |
| GET | `/home` | Cartões do Início, já na ordem do Home do site, e `campaigns`, as campanhas da livraria em vigor (`docs/specs/livraria-campanhas-v1.md`) |
| POST | `/home/actions` | Botão de um cartão: `action`, `menu`, `record_id`, `answer` |
| POST | `/bookstore/checkin` | Check-in na livraria: `token` do QR do ponto de venda. Recusado: `CHECKIN_RECUSADO` (409). `docs/specs/livraria-pontos-v1.md` |
| GET | `/supplies/scanner` | Mercadorias: produtos com stock e, para quem regista, listas e valores iniciais. `docs/specs/mercadorias-v1.md` (secção 11) |
| POST | `/supplies/scanner/ler` | Ler até três fotografias (`fotos`). Não grava. Falha: `LEITURA_RECUSADA` (422) |
| POST | `/supplies/scanner/registar` | Gravar a entrada ou a saída confirmada. O mesmo `request_key` grava uma vez. Recusado: `MOVIMENTO_RECUSADO` (409) |
| GET, POST | `/canteen/faturas` | Faturas de compra da Cantina: ver as que estão por rever e enviar fotografias ou um PDF. `docs/specs/cantina-pos-v1.md` |
| GET | `/canteen/faturas/{n}`, `/estado`, `/paginas/{p}` | O que se leu, o estado da leitura e uma página |
| POST | `/canteen/faturas/{n}/ler`, `/registar`, `/descartar` | Ler outra vez, registar a compra ou apagar |
| GET | `/menus/{menu}/records` | Abas, campos e registos. `tab`, `state`, `q`, `limit` (máx. 100), `offset` |
| GET | `/menus/{menu}/records/{id}` | Um registo e as ações que a pessoa tem nele |
| POST | `/menus/{menu}/form` | Formulário para os valores atuais. Não grava. `record_id`, `tab`, `values` |
| POST | `/menus/{menu}/records` | Criar: `tab` e `values` |
| POST | `/menus/{menu}/records/{id}` | Editar: `values`, só com o que mudou |
| POST | `/menus/{menu}/records/{id}/state` | `state`: `ativo` ou `inativo` |
| POST | `/menus/{menu}/records/{id}/delete` | Eliminar um registo inativo |
| GET, POST | `/adam/status`, `/adam/form`, `/adam/ask`, `/adam/confirm` | Adam, o assistente do site. `docs/specs/adam-app-v1.md` |

Erros: `{"detail": {"code": "SESSAO_TERMINADA", "message": "Entre novamente."}}`. O app decide pelo `code`.

`kind: "site"` num menu, ou `supported: false` num campo, quer dizer que o app não o sabe desenhar: mostra o nome e
aponta para o site.

## Gravar

Código: `services/mobile_forms.py`. Quem grava é o serviço do site (`docs/specs/gravacao-registos-v1.md`); aqui não há regras de
negócio repetidas.

1. **O servidor diz o que mostrar.** `/form` devolve os campos visíveis para aqueles valores, com opções, `required`, `editable` e
   `refresh`. Quando muda um campo com `refresh: true`, o app volta a pedir o formulário.
2. **Só se mexe no que se vê.** Um registo que a pessoa não vê responde 404. `create_tabs` e `actions` dizem o que pode fazer; o
   servidor volta a verificar ao gravar.
3. **Nada se apaga por o app não o mostrar.** Campos escondidos pelo perfil, listas de linhas e grupos Multiplicar mantêm o valor
   gravado. Um campo escondido pelos Campos Subsequentes perde o valor, como no site.
4. **Opções iguais às do site**, incluindo pessoas e funções por departamento. Um valor fora da lista é recusado; um valor já gravado
   que saiu da lista mantém-se.
5. **"Os meus registos"** (ex.: Minhas escalas): só se altera a resposta (`actions: ["responder"]`).
6. **Só no site:** Equipa, Contactos, processos guardados na ficha da pessoa e registos novos com um campo obrigatório que o app não
   desenha (`site_only: true`).

Erros: `RECUSADO` (422, a mensagem é para a pessoa), `SEM_PERMISSAO` (403), `NAO_ENCONTRADO` (404) e `SO_NO_SITE` (409).

## Meus dados

A minha conta > Atualizar os meus dados. São os dados do site, não uma cópia: a leitura e a gravação usam a mesma
pessoa na entidade (`entity_members`) e o mesmo serviço (`personal_profile_save.py`), por isso o que muda num lado vê-se
logo no outro.

- Abas, campos, rótulos, listas, obrigatórios e regras vêm da configuração do menu Meus dados. Exige `exibir` para ver e
  `editar` para gravar; sem `editar`, `can_edit` é falso e nada se altera.
- O serviço do site trata um campo em falta como vazio. O servidor junta o que a pessoa mudou a tudo o que está gravado,
  incluindo os campos que o perfil dela esconde: gravar uma aba sem mudanças não altera nada.
- `groups`: grupos Multiplicar. `{regra: [{id, values}]}`, com o grupo inteiro; linha nova sem `id`, linha que falta
  apaga-se. `count` é o número de linhas pedido noutro campo (`null`: acrescenta-se à mão). Nos departamentos só se
  alteram a disponibilidade e a ligação.
- Telefone novo escreve-se com o indicativo (`+351...`); o país acompanha o indicativo, como no site.
- Mudar o email muda o email de entrada e mantém a sessão do aparelho.

## Início: os cartões do Home do site

- **Mesma origem:** `build_home_blocks_v1` (`services/home_cards.py`) monta os dados para a página e para o app. A ordem, os títulos e os blocos ligados vêm de Definições > Home, como no site.
- **Ordem:** blocos do líder (por omissão: Para resolver, Aguardando confirmação, A seguir, A minha equipa) e depois os cartões de cada processo.
- **Forma:** `mobile_home.py` devolve cartão > grupos > linhas > botões. O app desenha sem conhecer os processos: um processo novo no Home do site aparece no app sem versão nova.
- **Cartões do líder, como no site:** o cartão "Ausências por confirmar" existe sempre que houver ausências (com ou sem "Para resolver" ligado); "Para resolver" tem um cartão por processo. Ícone (`icon`) e cor do ícone (`tone`: `vermelho`, `amarelo` ou vazio) vêm do servidor.
- **`open`** só vem para registos que a pessoa pode abrir no app; sem ele, a linha é só texto.
- **`menus`** diz que menus o cartão já resume. O app mostra por baixo só os atalhos que nenhum cartão resume.
- **Ações:** `answer` (responder à escala), `accept` (aceitar uma troca), `seen_swap`, `seen_absence`. Uma ausência por confirmar traz `open` para a escala, onde o líder troca a pessoa; `places` vem sempre vazio (o app 0.4.0 ainda o lê). São as mesmas regras e permissões da página (`services/scale_actions.py`).
- **Só no app:** o cartão "Pontos da livraria" (`livraria-pontos`), o último, com os pontos e os vouchers da própria pessoa. Só com o módulo Livraria ativo e os pontos ligados. `scan: true` mostra o botão do check-in.
- **Só no site:** apoio, transportes e resumo do sistema.

## Opção Aplicativo (Definições > Menu > editar > Geral)

Guarda-se em `menu_config["mobile_app"]`; sem nada gravado, o menu não aparece no app.

- **Mostrar no aplicativo**
- **Atalho na barra de baixo:** no máximo 2 por entidade.
- **Ordem:** 1 a 999; vazio fica no fim.
- **Mostrar registos em:** Lista ou Calendário (este só com um campo de data).
- **Campos na lista do aplicativo:** os campos com Exibir na lista, todos marcados por omissão. Um campo desmarcado
  sai da lista do app (`in_list: false`) e continua no detalhe do registo e na lista do site. Guarda-se em `list_hidden`.
  Fica sempre pelo menos um.

Só a entidade dona do menu altera a opção; num menu partilhado, é a que o criou.

## Limites conhecidos

- Grupos Multiplicar e campos de linhas (`rows`) vão com `supported: false`: não se veem nem se alteram no app.
- Criar não é repetível sem risco: se a resposta se perder, o app pede para confirmar na lista antes de repetir.
- Menus com ecrã próprio (Home, Meus dados, Serviços e suporte) vão com `kind: "site"`. Meus dados abre-se em A minha conta, por `/me/form`.
- Meus dados: a ligação de escala só se altera se a lista trouxer pessoas do departamento da linha; senão vê-se.
- Cada pedido de registos carrega os menus todos, como a página do site. Rever se ficar lento.

## Testes

`tests/test_api_app_meus_dados_v1.py`: Meus dados (gravar sem mudanças não altera nada, grupos, email, telefone, permissões).

`tests/test_api_app_v1.py`: colaborador, líder e administrador contra os registos da página do site, e a gravação
com cada perfil.
