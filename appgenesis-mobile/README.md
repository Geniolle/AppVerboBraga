# App Gênesis (Android e iPhone)

App em Expo SDK 58 / React Native, ligado a `/api/mobile/v1`. Regras do servidor: `docs/specs/api-app-v1.md`.

Nesta versão o app **só mostra dados**: entrar, Início, Menu, registos, detalhe e conta. A configuração faz-se no site.

## Correr

```
npm install
copy .env.example .env.local     (e escrever a morada do servidor)
npm start
```

`npm run check` corre os tipos, o lint e os testes.

A versão web serve só para testar os ecrãs. A API não aceita pedidos de outra origem, por isso o app compilado
(`npx expo export -p web`) tem de ser servido na mesma morada que a API.

## Regras

- **Sessão:** só o token de renovação fica guardado, no cofre do telemóvel (`src/vault.ts`). Muda a cada uso, por isso
  há uma só renovação de cada vez (`src/api.ts`).
- **Sem internet** a sessão mantém-se. Só o servidor a termina.
- **Menus e campos vêm do servidor.** Não criar um ecrã por menu.
- **O que o app não sabe desenhar** (`kind: "site"`, `supported: false`) mostra o nome e indica o site.
- **Endereços nos registos:** só se abrem `http(s)`, telefone e email (`linkFor`).
- **Ícones dos menus:** gerados do catálogo do site com `python appgenesis-mobile/scripts/generate_icons.py`.

## Por decidir antes de enviar às lojas

Nome, ícone e identificador (`ios.bundleIdentifier`, `android.package`). O nome e o ícone atuais são provisórios.
