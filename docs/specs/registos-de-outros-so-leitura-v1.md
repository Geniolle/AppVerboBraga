# Registos de outros só para consulta (v1)

- Configuração: nos perfis de autorização do processo, o Objeto marca os campos com "alterar só no próprio registo" (`:c`).
- Quando, somando os perfis do utilizador, há campos `:c` e nenhum campo alterável nos registos de outros, o registo criado por outra pessoa fica só para consulta: sem Editar nem Eliminar, e o servidor recusa alterar, inativar e eliminar.
- Atenção: um perfil só de visualização **sem Objeto** dá acesso sem restrição de campos e anula o `:c`. Esse perfil tem de ter o Objeto com os campos em "visualizar" (`:v`).
- Um campo novo no processo tem de ser acrescentado ao Objeto desses perfis.
- Funções com "todos os menus" (Owner, Administração) editam tudo.
- Estado do registo: quem tem Objeto sem o campo Estado não o vê no formulário nem como coluna na lista.
- Objeto com o campo Estado em "visualizar": o Estado aparece no formulário, bloqueado como os outros campos.
