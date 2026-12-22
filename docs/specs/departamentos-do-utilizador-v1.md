# Fonte de lista "Departamentos do utilizador" (v1)

Configuração dos campos > campo tipo Lista > **Fonte dos dados = Departamentos do utilizador**.

- Opções = departamentos ativos da entidade que o utilizador tem em Meus dados › Dados departamentais (atribuído em Contactos, `contactos__departamento`; senão `custom_departamento`).
- Quem tem uma função com acesso a todos os menus vê todos os departamentos ativos.
- Sem departamento em Meus dados: lista vazia.
- Só uma opção: vem escolhida num registo sem valor.
- Um registo com outro departamento mantém o valor gravado ao editar.
- É um filtro da lista no ecrã, não uma permissão: o servidor não valida o valor.
