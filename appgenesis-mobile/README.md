# App Gênesis (Android e iPhone)

App em Expo SDK 58 / React Native, ligado a `/api/mobile/v1`. Regras do servidor: `docs/specs/api-app-v1.md`.

O app mostra, cria, edita, inativa e elimina registos, conforme o perfil de cada pessoa. A configuração faz-se só no site.

## Correr

```
npm install
copy .env.example .env.local     (e escrever a morada do servidor)
npm start
```

`npm run check` corre os tipos, o lint e os testes.

A versão web serve só para testar os ecrãs. A API não aceita pedidos de outra origem, por isso o app compilado
(`npx expo export -p web`) tem de ser servido na mesma morada que a API.

## APK de teste

O GitHub corre `npm run check` e gera o APK em cada pedido que muda esta pasta (`.github/workflows/app-mobile.yml`).
O ficheiro `genesis-teste-apk` fica 14 dias na página da execução, em **Actions > App móvel**.

- Liga-se à **produção**. O que se grava no app fica gravado no site.
- Usa o identificador provisório `pt.appgenesis.teste` e uma chave de teste pública. Instalar só o ficheiro
  descarregado do GitHub e desinstalá-lo antes de instalar a versão da loja.

## Regras

- **Sessão:** só o token de renovação fica guardado, no cofre do telemóvel (`src/vault.ts`). Muda a cada uso, por isso
  há uma só renovação de cada vez (`src/api.ts`).
- **Sem internet** a sessão mantém-se. Só o servidor a termina.
- **Menus e campos vêm do servidor.** Não criar um ecrã por menu.
- **Formulários:** campos, opções e obrigatórios vêm do servidor (`src/RecordForm.tsx`). Não repetir regras no app.
- **O que o app não sabe desenhar** (`kind: "site"`, `supported: false`) mostra o nome e indica o site.
- **Câmara:** lê códigos no check-in, no ponto de venda e no catálogo. Só os Scanners de livros (`src/app/(app)/scanner.tsx`) e de
  mercadorias (`src/app/(app)/mercadorias.tsx`) tiram fotografias, quando a pessoa carrega no botão.
- **Campanhas da livraria:** aviso ao abrir o Início, uma vez por campanha, pessoa e telemóvel (`src/Campaigns.tsx`). Não são
  notificações: com o app fechado, nada aparece.
- **Endereços nos registos:** só se abrem `http(s)`, telefone e email (`linkFor`).
- **Ícones dos menus:** gerados do catálogo do site com `python appgenesis-mobile/scripts/generate_icons.py`.

## Por decidir antes de enviar às lojas

Nome, ícone e identificador (`ios.bundleIdentifier`, `android.package`). O nome, o ícone e o `android.package` atuais são provisórios.
Textos, imagens, formulários e passos: `docs/app-lojas.md`.
