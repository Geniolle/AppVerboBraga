# API do aplicativo (v1)

Ligação do app Android/iPhone ao Gênesis. Etapa 1: login, aparelhos, menus e **leitura** de registos.
O app ainda não grava nada por aqui.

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
| GET | `/devices` | Aparelhos ligados a esta conta, em todas as entidades |
| POST | `/devices/{id}/revoke` | Fechar um aparelho da própria conta |
| GET | `/menus` | Menus do app, ordem, ícone, atalhos e ações do perfil |
| GET | `/menus/{menu}/records` | Abas, campos e registos. `tab`, `state`, `q`, `limit` (máx. 100), `offset` |
| GET | `/menus/{menu}/records/{id}` | Um registo |

Erros: `{"detail": {"code": "SESSAO_TERMINADA", "message": "Entre novamente."}}`. O app decide pelo `code`.

`kind: "site"` num menu, ou `supported: false` num campo, quer dizer que o app não o sabe desenhar: mostra o nome e
aponta para o site.

## Opção Aplicativo (Definições > Menu > editar > Geral)

Guarda-se em `menu_config["mobile_app"]`; sem nada gravado, o menu não aparece no app.

- **Mostrar no aplicativo**
- **Atalho na barra de baixo:** no máximo 2 por entidade.
- **Ordem:** 1 a 999; vazio fica no fim.
- **Mostrar registos em:** Lista ou Calendário (este só com um campo de data).

Só a entidade dona do menu altera a opção; num menu partilhado, é a que o criou.

## Limites conhecidos

- Grupos Multiplicar e campos de linhas (`rows`) vão com `supported: false`.
- Menus com ecrã próprio (Home, Meus dados, Serviços e suporte) vão com `kind: "site"`.
- Cada pedido de registos carrega os menus todos, como a página do site. Rever se ficar lento.

## Testes

`tests/test_api_app_v1.py`: colaborador, líder e administrador contra os registos da página do site.
