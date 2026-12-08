# Agente local de Presenças

Serviço Python que lê a câmera da entrada, reconhece os membros com consentimento e envia as
presenças ao servidor AppGenesis. Só processa vídeo dentro das janelas de captura dos cultos do
dia. Vídeo e frames nunca são gravados em disco; os recortes de rostos desconhecidos só saem
pela fila local cifrada e são enviados ao servidor.

## Instalação

Requer Python 3.12. O agente importa `appgenesis/services/attendance_face_engine.py`, por isso
corre a partir de uma cópia do repositório (alternativa: copiar para a máquina `agents/presencas/`
e esse ficheiro, mantendo os caminhos `agents/presencas/` e `appgenesis/services/`).

```
python -m venv .venv
.venv\Scripts\activate            # Linux: source .venv/bin/activate
pip install -r agents/presencas/requirements.txt
python scripts/operations/download_face_models.py
```

Os modelos (YuNet e SFace, do `opencv/opencv_zoo`) ficam em `ml_models/`.

## Configuração (variáveis de ambiente)

| Variável | Obrigatória | Descrição |
| --- | --- | --- |
| `PRESENCAS_SERVER_URL` | sim | URL base do servidor AppGenesis (`https://...`). |
| `PRESENCAS_DEVICE_TOKEN` | sim | Token do dispositivo, gerado no módulo Presenças (mostrado uma só vez). |
| `PRESENCAS_VIDEO_SOURCE` | sim | URL RTSP da câmera, índice da webcam (`0`) ou caminho de um ficheiro de vídeo. |
| `PRESENCAS_QUEUE_KEY` | sim | Chave Fernet que cifra a fila offline. |
| `PRESENCAS_MODELS_DIR` | não | Pasta dos modelos. Padrão: `ml_models/` do repositório. |
| `PRESENCAS_QUEUE_PATH` | não | Ficheiro da fila. Padrão: `presencas_queue.db` na pasta atual. |
| `PRESENCAS_MATCH_THRESHOLD` | não | Limiar de semelhança (cosseno). Padrão `0.363`. |
| `PRESENCAS_FPS` | não | Frames processados por segundo. Padrão `5`. |

Gerar a chave da fila (guardar em local seguro; trocá-la torna a fila existente ilegível e o
agente recusa arrancar com a chave errada, sem apagar nada):

```
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

## Arranque

```
set PYTHONPATH=.
python -m agents.presencas
```

Se faltar uma variável obrigatória, o agente indica qual e termina. Se o servidor responder 401
(token revogado), o agente regista o erro em log e termina com código diferente de zero. Reiniciá-lo automaticamente (serviço com restart) não resolve: gere um novo token no módulo e atualize `PRESENCAS_DEVICE_TOKEN`. Sem internet, as presenças e os rostos em
aberto ficam na fila cifrada e são reenviados quando o servidor voltar.

## Relógio (NTP)

O relógio da máquina tem de estar certo: sincronização automática da hora ligada (NTP; no
Windows, "Definir a hora automaticamente"). O agente pede os cultos do dia pela data local
(Lisboa) e o servidor recusa (422) datas que não sejam hoje, ontem ou amanhã; com o relógio
errado o agente não captura nada e regista "Sincronização falhou" no log. A hora das presenças
também vem deste relógio.

## Posição da câmera

- Câmera IP RTSP de 2 a 4 MP, na porta de entrada, à altura do rosto.
- Num ponto de passagem estreito, para que as pessoas passem uma a uma e de frente.
- Evitar contraluz (porta com luz forte atrás das pessoas) e ângulos acima de cerca de 30 graus.
- Hardware alvo: mini PC Intel N100, 16 GB, só CPU.

## Teste sem câmera IP

- Webcam do portátil: `PRESENCAS_VIDEO_SOURCE=0`.
- Ficheiro de vídeo: `PRESENCAS_VIDEO_SOURCE=C:\caminho\teste.mp4` (reinicia quando termina).

O servidor tem de ter um culto cuja janela de captura inclua o momento do teste. Fora das janelas,
o agente não lê vídeo. Uma presença conta após 3 frames seguidos com o mesmo membro reconhecido.
