# Plano de teste no staging (utilizadores de teste)

Ambiente: `https://staging.verbodavidabraga.pt` (ver `docs/operations/production-deploy.md`, secção "Ambiente de testes").
Entidade 1001. Utilizadores de teste: Admin Teste (administrador da 1001, `legado`), Líder Teste e Colaborador Teste.
Credenciais só no servidor (`/home/ubuntu/.appgenesis-staging-test-users`).

O resultado esperado vem sempre da configuração (Configuração dos campos, Campos subsequentes,
Ocupação da linha, Multiplicar, perfis de autorização e funções), nunca de valores fixos.

## Fase 1 — Colaborador: Meus dados

| # | Passo | Esperado (configuração) | Resultado 2026-12-11 |
|---|---|---|---|
| 1.1 | Entrar como Colaborador | Menus: Home, Meus dados, Agenda, Ausências | OK |
| 1.2 | Abas iniciais (sem dados) | Dados pessoais, Dados de morada, Dados de treinamento; agregado oculto | OK |
| 1.3 | Indicador de obrigatórios em falta | Ponto vermelho nas abas com obrigatórios vazios | OK (some ao gravar) |
| 1.4 | Grelha da edição | Padrão = 3 campos por linha; campo sozinho ocupa a linha | OK |
| 1.5 | Solteiro(a) + Tem filhos Não | Sem "Indique quantos filhos"; sem aba agregado | OK |
| 1.6 | Solteiro(a) + Tem filhos Sim | Mostra "Indique quantos filhos" e aba agregado | OK |
| 1.7 | Casado(a) / União de facto | Aba agregado visível | OK |
| 1.8 | Linha "Tem filhos?" + "Indique quantos" | 2 campos visíveis na linha = metade cada | OK |
| 1.9 | Agregado com Casado(a) + filhos | Nome do cônjuge, Data do casamento, bloco Multiplicar (Nome + Data nascimento) | OK |
| 1.10 | Agregado com Casado(a) sem filhos | Só cônjuge e data do casamento | OK |
| 1.11 | Multiplicar: botão "+" / "−" | Acrescenta/remove linhas (máx. 10) | OK (2 filhos gravados) |
| 1.12 | Morada | 3 por linha; Andar/fração opcional; País A-Z (253 países) | OK |
| 1.13 | Obrigatório vazio | Formulário recusa gravar (campo inválido) | OK |
| 1.14 | Treinamento | 5 interruptores + texto, 3 por linha | OK |
| 1.15 | Persistência | Todos os campos em `entity_members.profile_custom_fields`; `contactos__*` intactos | OK |

### Desvios encontrados

1. **Datas do agregado em formato ISO** na visualização (`2015-06-13`), enquanto Dados pessoais mostra `20/05/1990`.
2. **Mensagem de sucesso** diz sempre "Dados pessoais atualizados com sucesso", mesmo nas abas de agregado, morada e treinamento.
3. **Botão "Gravar"** em Meus dados; o resto do sistema (ex.: Contactos) usa "Guardar".
4. **Interruptores** mostram o texto "Ativo" também quando estão desligados.
5. **Multiplicar não segue "Indique quantos filhos"**: a regra tem `quantity_field_key` vazio, por isso o número de linhas é manual ("+"). Decidir se deve gerar tantas linhas quantos filhos indicados.
6. **Telefone** passa a ser gravado com espaço (`+351 900000003`) depois de editar.
7. A **visualização** (fora da edição) mostra 2 campos por linha; a edição segue a Ocupação da linha.
8. Só no staging: logo da entidade e foto sem imagem (os uploads não são copiados).

Correções: 1, 2, 3, 4, 6 e 7 corrigidos (PR `fix/meus-dados-desvios`). 5 por decidir: o modo Multiplicar ligado a um
campo de quantidade foi removido do código, por isso não se resolve só pela configuração.

## Fase 2 — Líder: funções e acessos

Por fazer. Validar o que o Líder vê e o que não pode fazer (menus, ações por perfil de autorização,
campos só de leitura em Contactos), com base nas funções atribuídas.

## Fase 3 — Administrador

Por fazer.
