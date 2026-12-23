# Escala de trabalho v1 (fase 1)

Objetivo: mostrar as datas de culto de um mês para um departamento. Não grava escalas, colaboradores,
funções, disponibilidades nem notificações (fases seguintes).

## Datas

- Dias de culto = calendário da entidade da sessão (Administrativo > Dados da empresa > Dados organizativos,
  `dias_de_culto` com `calendario_ativo`). Sem calendário ativo ou sem dias: lista vazia e mensagem.
- Só entram os dias configurados (dias ocultos ficam de fora). Ordem cronológica, sem datas duplicadas.
- Rótulos dos dias = rótulos configurados em Dados organizativos (sem rótulo, o da estrutura fixa).
- Mês sem cultos: lista vazia e mensagem "Não há cultos neste mês."
- Exceções ao calendário (datas extra ou suprimidas) não existem no calendário atual: não são aplicadas.
  Ficam para decidir com o dono do projeto.

## Acesso

- Menu com chave interna `escala` (o rótulo "Escala" é editável). Exige Exibir nesse menu (`can_act_on_menu_v1`).
- Departamento: só os departamentos ativos onde a pessoa tem vínculo ativo. Quem tem função com todos os
  menus vê todos os departamentos ativos da entidade (mesma regra de "Departamentos do utilizador").
- Fora disso: 403. Mês ou ano inválidos: 422/400.
- A entidade vem sempre da sessão, nunca do pedido.

## API

`GET /api/escala/datas?department_id=<id>&year=<ano>&month=<mês>`

```json
{
  "departamento": {"id": 3, "nome": "Infantil"},
  "ano": 2026, "mes": 12,
  "datas": [{"data": "2026-12-02", "data_formatada": "02/12/2026", "dia_semana": "Quarta"}],
  "mensagem": ""
}
```

Código: `appgenesis/services/escala_view.py` (cálculo e acesso), `appgenesis/routes/escala.py` (rota).
Testes: `tests/test_escala_v1.py` (cálculo puro, incluindo dezembro de 2026 com quarta e domingo).

## Ecrã

- Painel no cartão do processo, só no menu Escala (`static/js/new_user/17_escala_v1.js`): departamento, ano e mês;
  "Ver datas" mostra a lista. Os departamentos vêm de `GET /api/escala/opcoes`.
- Abrir `/users/new?menu=escala` diretamente também mostra o painel.
- O título do cartão continua "Processo" (genérico); o botão Editar fica oculto neste menu.

## Pendente nesta fase

- Exceções ao calendário (datas extra ou suprimidas): não existem; não implementadas.
- Teste de acesso negado com utilizador sem função ou só com departamentos próprios: não coberto por teste de BD.
- Configuração do menu, da aba "Criar Escala", dos campos e das autorizações: feita pelas ferramentas
  existentes (Definições > menu, Configuração dos campos, Perfil de autorização).
