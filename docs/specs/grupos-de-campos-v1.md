# Grupos de campos dentro da aba (v1)

## Objetivo

Dividir uma aba de processo (ex.: Igreja › Colaborador › Contactos) em secções com título, como "Dados pessoais", sem chevron nem recolher.

## Configuração

1. **Campos adicionais**: criar um item do tipo **Grupo (dentro da aba)** com o nome da secção. Não tem obrigatoriedade nem valor.
2. **Configuração dos campos**: ao editar um campo, escolher o **Grupo do campo**. Vazio = campo solto, como antes.
3. A ordem segue a ordem dos campos (arrastar). Os campos de um grupo aparecem juntos, logo a seguir ao título, a partir do primeiro campo do grupo.

O grupo é do processo, não da aba: se tiver campos em duas abas, o título aparece em cada uma delas.

## Formulário

- Título a toda a largura, sem chevron e sem recolher: os campos do grupo ficam sempre visíveis e no envio.
- A Ocupação da linha aplica-se aos campos visíveis, logo dentro do grupo aberto.
- Vale para todos os processos (formulário de edição e vista de leitura) e para Meus dados (um título por aba onde o grupo tem campos).

## Dados

- Item de Campos adicionais com `field_type: "group"`.
- Cada campo de dados guarda `field_group: <chave do grupo>` (gravado pelo layout da Configuração dos campos, `layout_field_group`). Grupo inexistente ou vazio remove a chave; pedido sem `layout_field_group` preserva o valor gravado.
- O Grupo nunca entra em `process_visible_fields`, nas opções selecionáveis, nem nas listas de campos das regras subsequentes.
- O filtro do Objeto de autorização (campos por perfil) mantém sempre os itens Cabeçalho e Grupo: são títulos, não campos de dados.

## Implementação

- Servidor: `normalizers.py` (tipo), `additional_field_service.py` (normalização e layout), `field_handlers.py` (`layout_field_group`), `page_handler.py` (`process_field_group_options`), `page.py` (Meus dados).
- Cliente: `applyProcessFieldGroupsV1` em `static/js/new_user/06_dynamic_process_card.js` (única implementação), estilo em `11_process_lists_agenda.css` (`process-field-group-title-v1`).
- Testes: `tests/test_grupos_campos_v1.py`.
