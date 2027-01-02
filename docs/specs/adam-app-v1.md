# Adam no app (v1)

O app usa o Adam do site: o mesmo motor (`appgenesis/domains/adam/`), as mesmas permissões, respostas, confirmações e histórico.

## Regras

1. **Quem vê.** A mesma configuração do site: Adam ativo na entidade (Administrativo > Adam) e um perfil de autorização com
   Menu de origem **Adam** e **Exibir**. Não há interruptor à parte para o app. O botão fica no cabeçalho, ao lado do sino.
2. **O servidor decide sempre.** Esconder o botão não dá segurança: cada pedido volta a verificar sessão, entidade e permissões.
3. **Alterações.** Só para administradores e sempre com Confirmar. Ativar e configurar o Adam faz-se só no site.
4. **Conversa.** O texto não é guardado: fica na memória do app e apaga-se ao sair ou fechar. O histórico de pedidos e o pedido em
   curso (10 minutos) são os do site.
5. **Instruções.** A ajuda sobre um menu descreve os botões do app. Um menu que não abre no app leva o aviso
   "Este menu só está disponível no site."
6. **Preencher registos.** A opção «Ajudar a preencher registos por conversa» ainda só funciona no site; no app, o mesmo pedido recebe
   os passos do menu.
7. **Fonte única.** Campos, listas e rótulos vêm do servidor (`forms.py`, `presentation.py`). Nem o site nem o app têm cópias.

## Microfone

O botão ao lado de Enviar escreve o que a pessoa diz. Só aparece com a opção do site **Administrativo → Adam →
«Permitir perguntas por voz»** ligada na entidade (`voice` em `/adam/status`, desligada por defeito) e se o telemóvel tiver
reconhecimento de voz. O microfone do site está em `docs/adam/README.md`.

1. **Nada se envia sozinho.** O texto fica na caixa, para rever. Enquanto ouve, não se escreve nem se envia.
2. **Áudio.** O servidor do Gênesis só recebe o texto. A app não grava nem guarda o áudio.
3. **No aparelho primeiro.** Com um português instalado, o reconhecimento não sai do telemóvel. Sem ele, usa o serviço de voz do
   telemóvel, que pode enviar a voz para fora (na maioria, a Google); a app avisa e pede para continuar uma vez por pessoa.
4. **Língua.** O português do telemóvel (pt-PT ou pt-BR); noutra língua, pt-PT.

## Endereços (`/api/mobile/v1/adam`)

| Método | Caminho | Para quê |
|---|---|---|
| GET | `/status` | `available`, capacidades, sugestões iniciais e histórico |
| GET | `/form` | Campos de um pedido. `capability`, `fields` (os que faltam), `department` |
| POST | `/ask` | Pergunta: `message`, `capability`, `params`, `suggested` |
| POST | `/confirm` | `confirmation` e `cancel`. O código serve uma vez |

O site tem os mesmos em `/api/adam`, com a sessão do browser. Um campo com `refresh: true` muda as pessoas à escolha: pede-se o
formulário outra vez com o novo `department`.

## Código

`routes/mobile_adam.py`, `appgenesis-mobile/src/adam.ts`, `appgenesis-mobile/src/MicButton.tsx` e `appgenesis-mobile/src/app/(app)/adam.tsx`.

Testes: `tests/test_mobile_adam_v1.py`, `tests/adam/test_forms_v1.py` e `appgenesis-mobile/tests/adam.test.mjs`.
