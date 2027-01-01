# App Gênesis nas lojas

Material para a Google Play e a App Store. Regras confirmadas nas páginas oficiais em 2026-12-24.

## 1. Decidir primeiro

| Decisão | Recomendação | Porquê |
|---|---|---|
| De quem é a conta nas lojas | Da organização, não de uma pessoa | A regra dos 12 testadores durante 14 dias é das contas pessoais novas da Google; só uma organização pode pedir à Apple isenção da anuidade |
| Identificador | `pt.verbodavidabraga.genesis`, igual nas duas lojas | Não se pode mudar depois de publicado |
| Nome | Gênesis, até 30 letras | Pode mudar mais tarde. Na App Store o nome tem de estar livre |
| Quem responde pelos dados | Nome legal, morada e email da organização | Vai na política de privacidade |
| Distribuição | Loja aberta, só entra quem já tem conta | O app não tem registo |

## 2. Só a organização pode fazer

1. Google Play Console: 25 USD, uma vez.
2. Apple Developer Program: 99 USD por ano. Uma entidade sem fins lucrativos pode pedir isenção; a página não diz em que países.
3. Aprovar a política de privacidade (secção 5) e publicá-la no site. As duas lojas exigem o endereço.
4. Criar uma conta de demonstração para quem avalia o app, **numa entidade só com dados inventados**. Não pode expirar.
5. Guardar a chave de assinatura Android fora do Git e em dois sítios.

## 3. Textos

**Nome:** Gênesis

**Descrição curta (Google, até 80):** As suas escalas, a agenda e os registos da igreja, no telemóvel.

**Subtítulo (Apple, até 30):** Escalas e agenda da igreja

**Palavras-chave (Apple, até 100 bytes):** `igreja,escalas,agenda,voluntários,ausências,ensaio,equipa,culto`

**Descrição:**

> O Gênesis leva para o telemóvel o que a sua equipa já faz no site.
>
> - Veja quando está de escala e responda se pode ir.
> - Consulte a agenda.
> - Avise uma ausência.
> - Crie e edite registos, conforme o seu perfil.
>
> Cada pessoa vê só os menus a que tem acesso. O que muda no app muda também no site.
>
> Para entrar, precisa de uma conta criada pela sua organização. O app não tem registo de novas contas.

**Notas para quem avalia:** O app é para membros de uma organização que já usam o site. As contas são criadas pela administração;
não há registo no app. Conta de demonstração, só com dados inventados: *(preencher na loja, nunca neste ficheiro)*.

## 4. Imagens e formulários

| Peça | Google Play | App Store |
|---|---|---|
| Ícone | 512 × 512, PNG | 1024 × 1024, vai dentro do app |
| Imagem de destaque | 1024 × 500, sem transparência | Não há |
| Capturas | 2 a 8, lados entre 320 e 3840; o maior até 2,3 vezes o menor | 1206 × 2622 ou 1179 × 2556, sem transparência |
| iPad | Não se aplica | Só se o app suportar iPad. A 0.2.1 não suporta: nunca foi testada em iPad |

**Dados que o app envia** (Segurança dos dados na Google, Privacidade na Apple):

| Dado | Para quê | Partilhado com terceiros |
|---|---|---|
| Nome e email | Conta | Não |
| Textos, datas e escolhas dos registos | Funcionamento | Não |
| Compras na livraria com check-in: livros, valores, pontos e vouchers | Pontos e descontos | Não |
| Fotografias de livros, só de quem cria livros no catálogo | Preencher a ficha do livro | Sim: serviço de leitura da Anthropic |
| Nome e sistema do telemóvel, versão do app, último uso | Lista de aparelhos ligados | Não |

A câmara lê o código do check-in e os códigos dos livros sem gravar nem enviar imagens. No Scanner de livros, tira fotografias quando a
pessoa carrega no botão: seguem para o servidor e para o serviço de leitura, e só a capa recortada fica guardada, no catálogo.

Sem publicidade, sem estatísticas e sem localização. Tudo cifrado em trânsito (HTTPS). A palavra-passe serve só para entrar e não
fica guardada no telemóvel. Um registo pode conter dados sensíveis, como o motivo de uma ausência: rever as respostas com quem
responde pelos dados.

**Eliminar a conta:** as duas lojas exigem-no aos apps onde se criam contas. O Gênesis não cria contas, por isso, pelo texto da
regra, não se aplica. As páginas não falam de contas criadas pela administração; por segurança, a política explica como pedir.

**Versão Android:** a Google exige Android 16 (API 36) aos apps novos. O app já o usa.

## 5. Rascunho da política de privacidade

**Por aprovar.** O que está entre parênteses retos só a organização sabe. Não publicar antes de o confirmar.

> **Política de privacidade do app Gênesis**
>
> **Quem é responsável.** [Nome legal, NIPC, morada]. Contacto para questões de dados: [email].
>
> **Que dados usamos.** Nome, email, a organização e os departamentos a que pertence; os registos que cria ou consulta, como
> escalas, ausências e reportes; as compras na livraria em que faz check-in, com os pontos e os vouchers; o nome e o sistema do telemóvel, a versão do app e a data do último uso.
>
> **Para quê.** Para entrar na conta, organizar as atividades e mostrar que aparelhos estão ligados. Não usamos os dados para
> publicidade nem os vendemos.
>
> **Com que fundamento.** [Fundamento legal, a confirmar pela organização. Os dados podem revelar convicções religiosas, que têm
> proteção especial.]
>
> **Quem os vê.** As pessoas da organização com permissão para isso e os prestadores que alojam o serviço, a nosso pedido:
> [lista de prestadores e países].
>
> **Durante quanto tempo.** Enquanto a conta existir e depois [prazo]. A ligação de um telemóvel acaba ao sair, ou sozinha por
> falta de uso.
>
> **Segurança.** As comunicações são cifradas. O telemóvel guarda no seu cofre uma chave de acesso, nunca a palavra-passe.
>
> **Os seus direitos.** Pode pedir para ver, corrigir, levar ou apagar os seus dados, incluindo a conta, por [email]. Respondemos
> em [prazo, no máximo um mês]. Pode reclamar à Comissão Nacional de Proteção de Dados (cnpd.pt).
>
> **Alterações.** Última atualização: [data].

## 6. Experimentar antes das lojas

- **Android, já:** instalar o APK de teste (`appgenesis-mobile/README.md`).
- **Android, pela Google:** teste interno, até 100 pessoas por email.
- **iPhone, sem pagar:** a app gratuita Expo Go, com o projeto a correr num computador ligado. Serve para uma demonstração.
- **iPhone, a sério:** TestFlight, com a conta paga da Apple. Até 100 pessoas da equipa sem avaliação; as de fora esperam pela
  aprovação da primeira versão. Cada versão dura 90 dias.

## 7. Depois das decisões

1. Mudar `android.package` e criar `ios.bundleIdentifier` em `appgenesis-mobile/app.json`.
2. Android: gerar o `.aab` com `./gradlew :app:bundleRelease`, assinado com a chave da organização, e enviar para o teste interno.
3. iPhone: compilar num Mac ou no serviço da Expo (EAS) e enviar para o TestFlight.
4. Quem instalou o APK de teste desinstala-o antes de instalar a versão da loja.
