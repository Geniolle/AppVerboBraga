# Transportes de configuração (requests estilo SAP)

Objetivo: nenhuma configuração feita num ambiente fica esquecida no outro. Cada gravação de
configuração cai numa **request**; a request é liberada e transportada para o outro ambiente.

## Ambiente

- `APP_ENVIRONMENT` = `staging` ou `production` (definido em `docker-compose.staging.yml` /
  `docker-compose.prod.yml`).
- Sem valor válido (dev, CI): Transportes **desligado**. A aba não aparece e as gravações seguem livres.

## Requests

- Nome: `<PREFIXO><6 dígitos>` + descrição obrigatória. `STGK000001` (staging), `PRDK000001` (produção).
- Numeração sequencial por ambiente (`support_ticket_counters`, chave `transport_<ambiente>`); nunca reutiliza,
  mesmo após eliminar.
- Estados: **aberta** (recebe objetos, pode retirar objetos ou eliminar) → **liberada** (imutável; o conteúdo
  final de cada objeto fica guardado). Na liberação, o administrador escolhe o destino (por defeito, o outro
  ambiente); o envio direto não aplica a configuração.
- Cada utilizador grava só nas suas requests e tem uma **request atual**. A barra no topo só aparece nos menus onde se grava configuração (Administrativo, Definições, Perfil de autorização); no Home, o card **Transportes** mostra o ambiente, a request atual (selo "Por resolver" só quando há requests abertas ou importações por aplicar), as requests abertas e as importações por aplicar.

## Gravação obrigatória

- Rotas de configuração (menus, campos, listas, regras, sessões, departamentos) têm
  `@track_config_transport_v1`. Funções e perfis de autorização não: gravam sem request.
- Exceção local: **Campos adicionais** (criar, editar, ordenar e remover) grava sem request quando a entidade ativa possui a linha
  efetiva do menu. A edição continua sujeita à permissão de editar Definições e à confirmação
  de limpeza de dados ocultos. Menus Default do owner partilhados por várias entidades continuam
  a exigir request. A configuração local não é registada nem importada para outros ambientes.
- Sem request atual: as restantes gravações vigiadas são recusadas ("Escolha ou crie uma request…").
- O registo é automático: compara as tabelas de configuração antes/depois e regista os objetos alterados.

## Objeto

- **Menu inteiro** (`sidebar_menu_settings`, por `menu_key` + Nº da entidade dona; menus partilhados pertencem
  ao owner), **dados da entidade** (`entity_menu_data`), **departamentos**, **cargos**.
- **Não viajam** as autorizações (`authorization_functions`, `authorization_profile_fields`): guardam utilizadores e
  registos de cada ambiente (ids diferentes). Ficam fora do registo, da comparação e do alinhamento; um ficheiro
  antigo que as traga mostra-as bloqueadas.
- Um objeto só pode estar numa request aberta. Se outra request aberta já o tem, a gravação é **desfeita** e o
  utilizador vê qual request o bloqueia. Liberar a request solta o objeto.
- Fora dos transportes: dados da entidade (nome, logo), criação/eliminação de entidades, utilizadores, membros,
  registos e módulos.

## Permissões

- Criar/escolher/eliminar requests: quem pode editar configuração (ação editar em Definições).
- Liberar: administrador da entidade. Importar (fase 2): administrador; objetos globais só o owner.

## Entrega direta e revisão (fase 4)

- A aplicação envia o conteúdo canónico da request por HTTPS para o destino, assinado com HMAC-SHA256 sobre
  timestamp e corpo. Os dois servidores usam `TRANSPORT_SHARED_SECRET` (segredo dedicado, mínimo 32 caracteres)
  e endereços `TRANSPORT_PEER_URL_STAGING` / `TRANSPORT_PEER_URL_PRODUCTION`.
- O destino valida assinatura, janela de cinco minutos, checksum, ambiente e Nº da entidade. `delivery_id` é
  único nos dois ambientes; reenvios do mesmo conteúdo devolvem a receção existente e conteúdo divergente é recusado.
- A receção cria estado **recebida**, sem diff e sem escrita de configuração. Um administrador do destino clica
  **Rever diferenças**; só depois de calcular o diff é apresentada a ação **Aplicar**, que revalida permissões
  e diferenças no momento da gravação.
- Uma falha de rede não desfaz a liberação: fica registada e o administrador pode reenviar com a mesma chave idempotente.
- A configuração é por ambiente e não contém segredos no banco, payload ou interface. O envio direto exige que
  o segredo e os dois URLs estejam instalados nos `.env` de staging e produção.

## Importação (fase 2, compatibilidade)

- Request liberada: "Descarregar ficheiro" gera `<código>.json` com SHA-256 do conteúdo canónico.
- No outro ambiente, Administrativo > Transportes > "Importar request": o ficheiro é verificado
  (formato, SHA-256, ambiente diferente do atual) e fica uma importação "pendente" com o diff por objeto.
- Cada objeto vai para a entidade com o mesmo Nº. Bloqueado (não aplicado) quando: a entidade não existe;
  é da entidade owner e quem importa não é o owner do sistema; não é a entidade de quem importa;
  está numa request aberta neste ambiente.
- Menus: compara label, ativo/eliminado e cada chave do `menu_config`. Dados da entidade: o JSON inteiro.
  Departamentos/cargos: por nome; os que só existem no destino ficam.
- Aviso antes de aplicar: request já importada antes, e quantas pessoas/registos a limpeza de dados
  ocultos apagará (simulada numa transação desfeita).
- "Aplicar importação" recalcula o diff, guarda a fotografia das linhas afetadas, aplica e corre a limpeza.
- "Desfazer importação" repõe essa fotografia (configuração). Dados apagados pela limpeza não voltam:
  para esses, o backup da base de dados feito antes.
- Estados: pendente, aplicada, desfeita, cancelada.

## Comparar e alinhar ambientes (fase 3)

- "Exportar" (administrador) descarrega o estado completo da configuração deste ambiente (`kind: estado`,
  SHA-256). Carregado em "Importar" no outro ambiente, fica uma importação "comparacao", só de leitura:
  diff por objeto, objetos que só existem lá e objetos que só existem cá. Não se aplica; "Arquivar" fecha-a.
- "Alinhar" cria uma request normal (STGK/PRDK) com todos os objetos que o utilizador pode transportar
  (owner: todos; administrador de entidade: os da sua entidade). Objetos noutra request aberta ficam de
  fora e a mensagem diz quantos. Depois: liberar, descarregar e importar no outro ambiente (diff antes de
  aplicar, como qualquer request).

## Fases

1. Ambiente, requests, request atual, registo automático, bloqueio, liberar.
2. (feita) Download do ficheiro (JSON + SHA-256), importar com diff, aviso de limpeza de dados ocultos, snapshot e
   "Desfazer importação".
3. (feita) Exportar estado completo + comparar ambientes; request inicial de alinhamento.
4. Entrega direta autenticada, recebimento pendente e revisão/aplicação manual por administrador.
