# Pendências no Home e no sino (v1)

## Regra
Fica na configuração do processo (`menu_config.pending_rule`), editada em Definições > configurar o menu > Campos Subsequentes > **Pendências no Home e no sino**. Só aparece em processos tipo lista.

| Chave | Significado |
|---|---|
| `field_key`, `value` | o que abre a pendência (ex.: Informar incidente = Sim) |
| `done_field_key`, `done_value` | o que a fecha (ex.: Status incidente = Concluído) |
| `initial_value` | opcional: ao gravar um registo que abre a pendência sem o campo que fecha, este fica com este valor (ex.: Em espera) |
| `title` | assunto da pendência no sino e em "Para resolver" do líder (vazio = nome do menu) |

Pendente = registo ativo, com o campo que abre no valor indicado e o campo que fecha ainda sem o seu. Acentos e maiúsculas não contam; num campo sim/não escreve-se "Sim" ou "Não".

**Sem regra:** numa vista "os meus registos" (`docs/specs/minhas-escalas-v1.md`) está pendente o que a própria pessoa ainda não respondeu. Vê quem pode Editar esse menu e alterar o campo da resposta. O card tem o selo "Por confirmar" e mostra logo as linhas, cada uma com os botões das opções de resposta (sem opções na lista, **Responder** abre o registo).

## Quem vê
Só pelas permissões, nunca pelo nome da função: menu visível, ação **Editar**, Condição "todos os registos" e Objeto com alteração do campo que fecha nos registos de outras pessoas.

## Onde aparece
- Home: um card por processo, estilo painel (ícone do menu, selo "Por resolver", contagem grande, nome, "Última:" com as três primeiras colunas de **Exibir na lista** do registo mais recente). Com 1 pendência: **Abrir** direto (`?open_record=<id>`). Com mais: chevron "Ver as N pendências" abre a lista, cada uma com **Abrir** e rodapé Mais/Menos. O **Resumo geral do sistema** e **Últimos utilizadores criados** são só do Owner. Nas outras entidades, o administrador que tem a aba Utilizador vê o card **Convites por aceitar**: as contas em Pendente da entidade ativa (3 nomes e "Ver mais (N)") e **Abrir** para Administrativo > Utilizador. A conta sai do card quando a pessoa aceita o convite; o primeiro login não é registado. Sem pendências nem estes cards aparece "Sem pendências.". Quem tem o menu Serviços e suporte vê sempre o card de suporte: pedidos em aberto, selo "Resposta nova"/"Por responder" e **Abrir ticket** (abre o formulário de nova solicitação, `support_new=1`) ou, para o Owner, **Ver tickets**. Markup: `templates/partials/home_summary_card_v1.html`.
- Sino: soma as pendências ao número do suporte; o clique abre um popup (nunca muda de página) com até 5 pendências (título do bloco, as três primeiras colunas e **Abrir**), a linha "Suporte: N novidade(s)", **Ver todas** acima de 5 e "Sem notificações." quando não há nada. Fecha com clique fora ou Esc. Markup: `templates/partials/app_shell/user_avatar_v1.html`.

- Avisos de módulos: um módulo pode juntar cartões próprios ao Home e ao sino (`module_alert`), ligados em `home_cards.py`. Ex.: Mercadorias (`docs/specs/mercadorias-v1.md`, 4.7).

Sair da pendência é concluir, não é ver. Sem email nem WhatsApp. Código: `appgenesis/services/pending_records.py`.
