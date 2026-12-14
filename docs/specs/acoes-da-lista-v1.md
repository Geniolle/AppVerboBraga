# Ações da lista por aba

Administrativo > Menu > processo tipo lista > **Ações da lista**: para cada aba (de dados ou de consulta) escolhem-se as ações da coluna Ações: **Copiar**, **Editar**, **Eliminar**. Tudo marcado por defeito; **Exibir detalhes** existe sempre.

- Uma aba de consulta herda o que estiver desligado na aba de origem.
- Inativar/Ativar não está na lista: estas listas não têm esse botão; o estado muda no campo Estado do formulário.
- O processo define que ações existem; o perfil de autorização continua a definir quem as usa.
- Sem Editar, o registo abre só em visualização e o servidor recusa a alteração. Eliminar desligado também é recusado no servidor. Copiar só esconde o botão (é um registo novo, igual ao "+").
- Gravado em `menu_config["list_actions_off"]` = `{aba: [ações desligadas]}`.
- Implementação: `appgenesis/services/list_actions.py`.
