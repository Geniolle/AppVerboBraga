# Presenças por reconhecimento facial (v1)

Módulo **Presenças**: uma câmera na entrada da igreja reconhece os membros que consentiram,
regista quem esteve em cada culto e, no fim, envia à equipa pastoral um relatório de presentes
e ausentes. O objetivo é pastoral: descobrir depressa quem deixou de vir (doença, necessidade)
para entrar em contacto.

Decisões fechadas com o responsável em 2026-12-04. Não há fase só manual: o método manual
atual da igreja é falho e não é replicado aqui.

## 1. Âmbito

Dentro:

- Cultos recorrentes e avulsos por entidade, com janela de captura na entrada.
- Consentimento biométrico por membro (registado e revogável).
- Agente local (mini PC + câmera IP) que reconhece rostos e envia presenças ao servidor.
- Fila de **rostos em aberto** (pessoas detetadas mas não reconhecidas) para associar a membros.
- Relatório por culto e alerta de ausências por WhatsApp.

Fora (v1):

- Check-in manual e botão "estava presente". Ausente = não reconhecido nem associado.
- Menores de idade (fase 2, com consentimento dos pais).
- Contagem ou rastreio de visitantes entre cultos.
- Captura na saída.
- Rascunhos de termo de consentimento e AIPD: a igreja trata da parte legal (RGPD/CNPD).

## 2. Regras de privacidade (obrigatórias no código)

Biometria e vínculo religioso são dados de categoria especial (RGPD art. 9.º). Ser membro
**não** é consentimento. O sistema garante:

1. Só tem embedding guardado quem tem consentimento ativo registado (data, versão do termo,
   quem registou, origem: `self` ou `admin`).
2. Revogar apaga na hora todos os embeddings do membro no servidor; o agente apaga-os na
   sincronização seguinte. O histórico de presenças fica.
3. Fotos de cadastro (selfie ou foto do admin) são apagadas logo após o cálculo do embedding.
4. Rosto em aberto: recorte cifrado, visível só a quem tem permissão no módulo. Apagado quando
   associado (vira embedding), quando marcado "não é membro / ignorar", ou **7 dias** após o
   culto, o que vier primeiro.
5. Associar rosto em aberto só a membro com consentimento ativo. Sem consentimento, a tela
   avisa e o rosto fica em aberto (até expirar).
6. Rostos em aberto agrupam-se **só dentro do mesmo culto**. Nunca ligar desconhecidos entre
   cultos.
7. Vídeo nunca sai da igreja e nunca é gravado. Só saem do agente: presenças (membro + hora)
   e recortes de rostos em aberto.
8. Presenças guardadas **24 meses**; depois apagadas por job. Pedido de apagamento RGPD apaga
   consentimento, embeddings e presenças do membro.
9. Embeddings e recortes cifrados em repouso (chave fora da BD, em variável de ambiente).

## 3. Conceitos e dados

Tudo com `entity_id` (multi-tenant, ver `modelo-dados-multi-tenant.md`). Membros tratados pelo
Nº do membro na UI; `id` só interno.

| Tabela | Campos principais |
|---|---|
| `attendance_services` | culto recorrente ou avulso: nome, dia da semana ou data, hora início/fim, janela de captura início/fim, ativo |
| `attendance_occurrences` | um culto numa data: `service_id`, data, janela efetiva, estado (`aberto`, `em_revisao`, `concluido`), `review_completed_at`, `alert_sent_at` |
| `attendance_records` | presença: `occurrence_id`, `member_id`, `detected_at`, origem (`facial`, `associacao`), score; único por (`occurrence_id`, `member_id`) |
| `face_consents` | `member_id`, versão do termo, `granted_at`, `granted_by_user_id`, origem, `revoked_at` |
| `face_embeddings` | `member_id`, vetor cifrado, modelo/versão, origem (`cadastro`, `associacao`), `created_at` |
| `open_faces` | `occurrence_id`, recorte cifrado, embedding cifrado, nº de capturas, primeiro/último visto, estado (`aberto`, `associado`, `ignorado`), `expires_at` |
| `attendance_devices` | agente: nome, hash do token, último contacto, ativo |
| `attendance_settings` | por entidade: módulo ligado, nº de cultos seguidos para alerta (padrão **2**), responsáveis que recebem o alerta |

Em `member_entities` (ou settings por membro): `track_attendance` boolean, padrão `true`.
O admin desliga para quem não faz sentido acompanhar (ex.: mora longe).

**Esperados num culto** = membros com vínculo ativo à entidade, `member_status = active` e
`track_attendance = true`.

**Dois cultos no mesmo dia**: a presença vai para a ocorrência cuja janela de captura contém
`detected_at`. Fora de qualquer janela: descartada.

## 4. Agente local (igreja)

- Hardware alvo: mini PC Intel N100, 16 GB, só CPU. Câmera IP RTSP 2–4 MP na porta, à altura
  do rosto, num ponto de passagem estreito.
- Software: serviço Python com OpenCV (`opencv-python-headless`): deteção YuNet
  (`face_detection_yunet_2023mar.onnx`, licença MIT) e reconhecimento SFace
  (`face_recognition_sface_2021dec.onnx`, Apache 2.0), embedding de 128 floats, semelhança
  por cosseno (limiar inicial 0.363). **Não** usar modelos pré-treinados InsightFace: são só
  para investigação não comercial.
- Só processa vídeo dentro das janelas de captura das ocorrências do dia (baixa do servidor).
- Reconhecimento: conta presença após **3 frames seguidos** com match acima do limiar
  (limiar configurável no agente, padrão 0.363). Uma presença por membro por ocorrência.
- Qualidade mínima da captura (antes de qualquer match): lado do rosto ≥ 80 px no frame e
  nitidez (variância do Laplaciano do recorte) ≥ 30. Abaixo disso a face é descartada.
  Valores provisórios: afinar no teste real.
- Desconhecido: agrupa capturas da mesma pessoa na ocorrência e envia **um** rosto em aberto
  (melhor recorte + embedding). Nada guardado localmente após envio.
- Dedup de rostos em aberto no servidor: soma a um rosto existente se cosseno ≥ 0.25
  (`OPEN_FACE_MERGE_THRESHOLD`), mais permissivo que o reconhecimento (0.363). Valor provisório.
- Sincroniza embeddings da sua entidade (inclui remoções por revogação) antes de cada janela
  e periodicamente.
- Sem internet: guarda presenças e rostos em aberto em fila local cifrada e reenvia ao voltar.
- Autenticação: token por dispositivo, gerado no módulo (mostrado uma vez, guardado em hash).
- Testável sem hardware: fonte de vídeo pode ser webcam do portátil ou ficheiro de vídeo.

## 5. Servidor (AppGenesis)

API do agente (token de dispositivo, escopo da entidade do dispositivo):

- `GET` ocorrências do dia e janelas.
- `GET` embeddings ativos da entidade (conjunto completo; o agente substitui o seu e assim
  apaga revogados).
- `POST` presenças (idempotente por `occurrence_id` + `member_id`).
- `POST` rostos em aberto.
- Módulo desligado (ou sem configuração): ocorrências e embeddings vêm vazios (o agente larga
  janelas e galeria); presenças e rostos respondem 2xx sem gravar (o agente esvazia a fila).
- Ocorrências: só aceita a data de hoje (Lisboa) ± 1 dia; outra data = 422 (relógio do agente errado).
- Embeddings: só de membros com consentimento ativo **e** vínculo ativo à entidade.
- Sem `ATTENDANCE_DATA_KEY`: embeddings e rostos em aberto respondem 503 (o agente guarda na fila
  e tenta depois).

Cálculo de embedding no servidor (cadastro): mesmo motor e modelos do agente
(`appgenesis/services/attendance_face_engine.py`, partilhado). Implica `opencv-python-headless`
e os dois ficheiros `.onnx` na imagem `web` (há wheels ARM64).

Jobs (padrão do projeto: timer systemd em `scripts/operations/systemd/` a chamar um comando
no contentor `web`), a cada 5 minutos:

- Criar ocorrências do dia a partir dos cultos recorrentes.
- 30 min após o fim do culto: gerar relatório e passar ocorrência a `em_revisao`.
- Enviar alerta quando o admin clica "revisão concluída", ou automaticamente no **dia seguinte
  às 12h** (Europe/Lisbon) se ninguém concluir. O envio automático não acontece se a ocorrência
  não tiver nenhuma presença nem nenhum rosto (câmara ou agente parados): a ocorrência fecha
  sem alerta e o relatório avisa "Nenhuma deteção neste culto: verifique a câmara e o agente.".
- Apagar rostos (qualquer estado) com mais de 7 dias e presenças com mais de 24 meses, em todas
  as entidades, mesmo com o módulo desligado.
- Apagar um membro apaga os seus dados de presença; apagar uma entidade apaga todas as tabelas
  de presenças dela.

## 6. Telas

1. **Cultos**: CRUD de cultos recorrentes e avulsos (janela de captura incluída). O fim da
   captura não pode passar mais de 30 minutos do fim do culto (a revisão abre nesse momento).
2. **Ocorrência / relatório**: presentes (hora, origem), não detetados, destaque para quem está
   ausente há N ou mais cultos seguidos (N das settings), contador "N rostos em aberto",
   botão **Revisão concluída**.
3. **Rostos em aberto**: grelha de recortes por ocorrência; ações **Associar a membro**
   (pesquisa por nome ou Nº do membro; só membros com consentimento) e **Não é membro / ignorar**.
   Associar cria presença com origem `associacao` e um embedding novo para o membro.
4. **Consentimento**:
   - Em "Meu perfil": aceitar termo (versão atual) + selfie opcional; revogar num clique.
   - No admin do membro: registar termo assinado + tirar/carregar foto.
5. **Dispositivos**: criar/revogar token do agente, ver último contacto.
6. **Configuração**: ligar módulo, N de cultos seguidos, responsáveis do alerta (só
   administradores da entidade, que conseguem abrir o link do relatório),
   `track_attendance` por membro.

Listas paginadas usam o rodapé "Mais / Menos" (`rodape-paginacao-mais-menos.md`).
Campos sem texto de exemplo nos placeholders.

## 7. Alerta por WhatsApp

- A WhatsApp Cloud API não envia para grupos e mensagens iniciadas pela empresa exigem
  template aprovado. Por isso: uma mensagem por responsável, com template aprovado
  (ex.: "Relatório do culto {data}: {n} ausentes há {N}+ cultos. Ver: {link}").
- Nomes de ausentes **não** vão na mensagem; ficam atrás do link (login obrigatório).
- Reutiliza a configuração de `appgenesis/services/whatsapp.py`, com um novo template.

## 8. Arranque

Nos primeiros cultos quase ninguém tem embedding: vão surgir dezenas de rostos em aberto. O
fluxo de associação faz o cadastro inicial. Como só se associa a quem tem consentimento, a
igreja recolhe os consentimentos **antes** do primeiro culto (registo em massa no admin).

## 9. Ordem de desenvolvimento

1. Modelo de dados, migrations e settings do módulo.
2. Consentimento (perfil + admin) e cálculo de embedding no servidor.
3. API do agente + agente com fonte webcam/vídeo (teste sem hardware).
4. Rostos em aberto e associação.
5. Relatório, jobs e alerta WhatsApp.
6. Teste no local com câmera e mini PC; afinar limiar e posição da câmera.

## 10. Riscos

- Precisão: boné, rosto de lado, entrada em grupo. Mitigar com posição da câmera e
  ponto de passagem estreito; o relatório diz "não detetado".
- Sobrecarga de revisão nos primeiros cultos (ver secção 8).
- Peso do OpenCV + modelos (~40 MB) na imagem `web`.
- Template WhatsApp depende de aprovação da Meta.
