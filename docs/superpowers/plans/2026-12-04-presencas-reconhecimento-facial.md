# Presenças por reconhecimento facial — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Módulo Presenças no AppGenesis + agente local que reconhece membros consentidos na entrada do culto, guarda rostos em aberto para associação e alerta a equipa pastoral sobre ausências seguidas.

**Architecture:** Servidor FastAPI (AppGenesis) guarda cultos, consentimentos, embeddings cifrados, presenças e rostos em aberto, expõe uma API autenticada por token de dispositivo e corre um job a cada 5 min (timer systemd). O agente (`agents/presencas/`) corre num mini PC na igreja, lê RTSP/webcam/ficheiro, reconhece com OpenCV YuNet+SFace e envia só presenças e recortes de desconhecidos. Motor facial partilhado num módulo sem dependências do app.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2, Alembic, Jinja2, pytest, `opencv-python-headless` (FaceDetectorYN + FaceRecognizerSF), `numpy`, `cryptography` (Fernet), `httpx`, `zoneinfo`.

**Spec:** `docs/specs/presencas-reconhecimento-facial-v1.md`

## Global Constraints

- Criar branch nova a partir de `master` (`feat/presencas-facial`); a branch atual tem trabalho de suporte por commitar.
- Tudo com `entity_id`; toda leitura/escrita filtra pela entidade da sessão ou do dispositivo.
- UI identifica membros pelo Nº do membro; `id` só interno.
- Sem texto de exemplo em placeholders. Listas paginadas usam o rodapé "Mais / Menos".
- Texto de UI em português de Portugal, com o vocabulário já usado no app ("detetado").
- Fuso: `Europe/Lisbon` (`zoneinfo.ZoneInfo`); BD guarda UTC (`DateTime(timezone=True)`).
- Modelos: `face_detection_yunet_2023mar.onnx` (MIT) e `face_recognition_sface_2021dec.onnx` (Apache 2.0) de `opencv/opencv_zoo`. Proibido usar modelos InsightFace.
- Embedding: 128 floats, cosseno; limiar padrão `0.363`; presença após `3` frames seguidos.
- Rosto em aberto expira `7` dias após a data da ocorrência. Presenças apagadas após `24` meses.
- Alerta: ausentes há `>= N` cultos seguidos, `N` padrão `2`. Relatório 30 min após o fim do culto. Envio automático no dia seguinte às `12:00` Lisboa se ninguém clicar "Revisão concluída".
- Fotos de cadastro nunca gravadas em disco nem na BD. Embeddings e recortes cifrados com Fernet; chave em `ATTENDANCE_DATA_KEY` (env), nunca na BD.
- Nenhum nome de membro em mensagens WhatsApp; só contagem e link.
- Migrations aditivas e idempotentes, no estilo de `migrations/versions/mtfase0_09_support_ticket_code.py` (`_has_table`/`_has_column`); `down_revision` = saída de `alembic heads` no momento.
- Após mudar código: `graphify update .`.

## Review Focus

1. Consentimento revogado depois da última sincronização do agente: o servidor recusa presenças e rostos para esse membro? Esperado: presença de membro sem consentimento ativo é ignorada (Task 5, `test_records_ignore_member_without_active_consent`).
2. Agente offline que envia dados atrasados: presença chega depois do alerta enviado. Esperado: aceite, alerta não é reenviado (Task 8, `test_tick_does_not_resend_alert_after_late_record`); rosto em aberto de ocorrência já expirada é recusado (Task 6, `test_store_open_face_rejects_expired_occurrence`).
3. Rosto em aberto associado a quem já tem presença na mesma ocorrência. Esperado: sem erro, sem duplicado, recorte apagado (Task 6, `test_associate_when_record_exists_is_idempotent`).
4. Mudança de hora (último domingo de março/outubro) e deteção perto do limite da janela. Esperado: janela interpretada em hora de Lisboa (Task 4, `test_window_uses_lisbon_time_across_dst`).
5. Foto de cadastro sem rosto ou com várias pessoas. Esperado: erro claro, nada gravado (Task 3, `test_add_embedding_rejects_no_face_and_many_faces`).

---

## Parte A — Servidor (AppGenesis)

### Task 1: Modelo de dados, cifra e configuração

**Files:**
- Create: `appgenesis/models/attendance.py`
- Modify: `appgenesis/models/__init__.py` (exportar novos modelos)
- Modify: `appgenesis/models/member.py` (`MemberEntity.track_attendance`)
- Create: `migrations/versions/presencas01_attendance_tables.py`
- Create: `appgenesis/services/attendance_crypto.py`
- Modify: `appgenesis/config/settings.py` (`ATTENDANCE_DATA_KEY`, `ATTENDANCE_MODELS_DIR`, `ATTENDANCE_WHATSAPP_TEMPLATE_NAME`, `ATTENDANCE_WHATSAPP_TEMPLATE_LANGUAGE`)
- Modify: `requirements.txt` (`cryptography>=43,<46`, `opencv-python-headless>=4.10,<5`, `numpy>=2,<3`)
- Test: `tests/test_attendance_models_v1.py`

**Interfaces:**
- Produces (modelos, todos com `entity_id` FK `entities.id`, ids `BigInteger().with_variant(Integer(), "sqlite")`):
  - `AttendanceSettings`: `entity_id` (PK), `enabled: bool=False`, `absence_streak_threshold: int=2`, `alert_member_ids: Text` (JSON lista de `members.id`), `consent_term_text: Text`, `consent_term_version: int=0`.
  - `AttendanceService`: `id`, `entity_id`, `name`, `weekday: int|None` (0=segunda), `service_date: date|None` (avulso), `start_time`, `end_time`, `capture_start`, `capture_end` (`Time`), `active: bool`. Check: exatamente um de `weekday`/`service_date`.
  - `AttendanceOccurrence`: `id`, `entity_id`, `service_id`, `occurrence_date: date`, `capture_start_at`, `capture_end_at`, `ends_at` (UTC), `status` em `ATTENDANCE_STATUSES = ("aberto", "em_revisao", "concluido")`, `review_completed_at`, `alert_sent_at`. Unique (`service_id`, `occurrence_date`).
  - `AttendanceRecord`: `id`, `entity_id`, `occurrence_id`, `member_id`, `detected_at`, `source` em `("facial", "associacao")`, `score: float|None`. Unique (`occurrence_id`, `member_id`).
  - `FaceConsent`: `id`, `entity_id`, `member_id`, `term_version`, `source` em `("self", "admin")`, `granted_at`, `granted_by_user_id`, `revoked_at`.
  - `FaceEmbedding`: `id`, `entity_id`, `member_id`, `vector_encrypted: LargeBinary`, `model_version: str`, `source` em `("cadastro", "associacao")`, `created_at`.
  - `OpenFace`: `id`, `entity_id`, `occurrence_id`, `crop_encrypted: LargeBinary|None`, `vector_encrypted: LargeBinary|None`, `capture_count`, `first_seen_at`, `last_seen_at`, `status` em `("aberto", "associado", "ignorado")`, `expires_at`, `resolved_member_id`, `resolved_by_user_id`.
  - `AttendanceDevice`: `id`, `entity_id`, `name`, `token_hash: str(64)` unique, `last_seen_at`, `active`.
  - `MemberEntity.track_attendance: bool`, default/server_default `true`.
- Produces: `attendance_crypto.encrypt_bytes(data: bytes) -> bytes`, `decrypt_bytes(token: bytes) -> bytes`, `encode_vector(vec: Sequence[float]) -> bytes` (float32 → cifrado), `decode_vector(blob: bytes) -> list[float]`. Sem chave: `AttendanceKeyMissingError`.

- [ ] **Step 1: Write the failing tests**

```python
def test_record_unique_per_occurrence_and_member(db): ...  # segundo insert -> IntegrityError
def test_member_entity_tracks_attendance_by_default(db): ...  # MemberEntity novo -> track_attendance is True
def test_vector_roundtrip_is_encrypted(monkeypatch):
    monkeypatch.setattr(settings, "ATTENDANCE_DATA_KEY", Fernet.generate_key().decode())
    blob = encode_vector([0.5] * 128)
    assert b"\x00\x00\x00?" not in blob and decode_vector(blob) == pytest.approx([0.5] * 128)
def test_missing_key_raises(monkeypatch):
    monkeypatch.setattr(settings, "ATTENDANCE_DATA_KEY", "")
    with pytest.raises(AttendanceKeyMissingError): encrypt_bytes(b"x")
def test_service_requires_weekday_xor_date(db): ...  # ambos None -> IntegrityError
```

Fixture `db` igual a `tests/test_support_tickets_v1.py` (sqlite em memória, `PRAGMA foreign_keys=ON`, entidades 1 e 2).

- [ ] **Step 2: Run** `pytest tests/test_attendance_models_v1.py -v` — Expected: FAIL (import error).
- [ ] **Step 3: Implement** modelos, crypto (Fernet; ler `settings.ATTENDANCE_DATA_KEY` a cada chamada para os testes poderem trocar) e migration `presencas01` (cria tabelas + coluna `member_entities.track_attendance` `server_default=true`).
- [ ] **Step 4: Run** `pytest tests/test_attendance_models_v1.py -v` e `alembic upgrade head` numa BD local de teste — Expected: PASS, upgrade sem erro, segundo `upgrade` idempotente.
- [ ] **Step 5: Commit** `feat(presencas): modelo de dados, cifra e configuracao`

---

### Task 2: Motor facial partilhado

**Files:**
- Create: `appgenesis/services/attendance_face_engine.py` (importa só `cv2`, `numpy`, stdlib; **nunca** `appgenesis.*`, para o agente o usar sem o app)
- Create: `scripts/operations/download_face_models.py` (descarrega os 2 `.onnx` do opencv_zoo para `ATTENDANCE_MODELS_DIR`, verifica SHA-256 fixado no script)
- Modify: `Dockerfile` (correr o download no build; modelos em `/app/ml_models`)
- Test: `tests/test_attendance_face_engine_v1.py`

**Interfaces:**
- Produces:
  - `MODEL_VERSION = "yunet2023mar+sface2021dec"`, `DEFAULT_MATCH_THRESHOLD = 0.363`
  - `class FaceEngine: __init__(self, models_dir: Path, det_score: float = 0.8)`
  - `FaceEngine.detect(image_bgr: np.ndarray) -> list[DetectedFace]`, `DetectedFace(box: tuple[int,int,int,int], score: float, landmarks: np.ndarray)`
  - `FaceEngine.embed(image_bgr, face: DetectedFace) -> list[float]` (alignCrop + feature, normalizado L2)
  - `FaceEngine.embed_single(image_bytes: bytes) -> list[float]` — exatamente um rosto; senão `NoFaceError` / `MultipleFacesError`; imagem inválida → `InvalidImageError`
  - `cosine(a: Sequence[float], b: Sequence[float]) -> float`
  - `best_match(vec, gallery: list[tuple[int, list[float]]], threshold: float) -> tuple[int, float] | None` (member_id, score)

- [ ] **Step 1: Write the failing tests**

```python
def test_cosine_identical_and_orthogonal(): assert cosine(v, v) == pytest.approx(1.0); assert cosine(e1, e2) == pytest.approx(0.0)
def test_best_match_respects_threshold(): ...  # abaixo de 0.363 -> None; acima -> (member_id, score) do maior
needs_models = pytest.mark.skipif(not MODELS_DIR.joinpath("face_recognition_sface_2021dec.onnx").exists(), reason="modelos ausentes")
@needs_models
def test_embed_single_blank_image_raises_no_face(): ...  # np.zeros((480,640,3)) codificado em JPEG
@needs_models
def test_embed_single_invalid_bytes(): ...  # b"nao-e-imagem" -> InvalidImageError
```

- [ ] **Step 2: Run** `pytest tests/test_attendance_face_engine_v1.py -v` — Expected: FAIL.
- [ ] **Step 3: Implement** com `cv2.FaceDetectorYN.create(model, "", (w,h), score_threshold=det_score)` + `setInputSize` por frame, `cv2.FaceRecognizerSF.create(model, "")`, `alignCrop`, `feature`. Escrever o script de download e a linha no `Dockerfile`.
- [ ] **Step 4: Run** `python scripts/operations/download_face_models.py && pytest tests/test_attendance_face_engine_v1.py -v` — Expected: PASS (sem skips).
- [ ] **Step 5: Commit** `feat(presencas): motor facial YuNet+SFace partilhado`

---

### Task 3: Consentimento e embeddings de membros

**Files:**
- Create: `appgenesis/services/attendance_consent.py`
- Test: `tests/test_attendance_consent_v1.py`

**Interfaces:**
- Consumes: modelos e crypto (Task 1); `FaceEngine.embed_single`, `MODEL_VERSION` (Task 2).
- Produces:
  - `get_active_consent(session, *, entity_id: int, member_id: int) -> FaceConsent | None`
  - `grant_consent(session, *, entity_id, member_id, source: str, granted_by_user_id: int) -> FaceConsent` — usa `AttendanceSettings.consent_term_version`; termo vazio/versão 0 → `ConsentTermMissingError`; membro sem vínculo ativo à entidade → `MemberNotInEntityError`; já ativo → devolve o existente.
  - `revoke_consent(session, *, entity_id, member_id) -> None` — marca `revoked_at` e apaga todos os `FaceEmbedding` do membro na entidade.
  - `add_member_embedding(session, *, entity_id, member_id, image_bytes: bytes, source: str, embed: Callable[[bytes], list[float]]) -> FaceEmbedding` — sem consentimento ativo → `ConsentRequiredError`. Bytes da imagem só em memória.
  - `erase_member_attendance_data(session, *, entity_id, member_id) -> None` — apaga consentimentos, embeddings, presenças e rostos resolvidos para o membro (pedido RGPD).
  - `update_consent_term(session, *, entity_id, text: str) -> int` — grava texto e incrementa versão.

- [ ] **Step 1: Write the failing tests**

```python
def test_grant_requires_term(db): ...            # sem termo -> ConsentTermMissingError
def test_grant_records_version_and_actor(db): ... # version == settings.consent_term_version, source "admin", granted_by_user_id
def test_revoke_deletes_embeddings(db): ...       # 2 embeddings -> revoke -> 0, consent.revoked_at not None
def test_add_embedding_requires_consent(db): ...  # ConsentRequiredError
def test_add_embedding_rejects_no_face_and_many_faces(db): ...  # embed fake levanta NoFaceError / MultipleFacesError -> propaga, 0 linhas
def test_add_embedding_scoped_to_entity(db): ...  # membro só ligado à entidade 2 -> MemberNotInEntityError na entidade 1
def test_erase_member_attendance_data(db): ...    # tudo do membro apagado; outro membro intacto
```

- [ ] **Step 2: Run** `pytest tests/test_attendance_consent_v1.py -v` — Expected: FAIL.
- [ ] **Step 3: Implement** as funções acima.
- [ ] **Step 4: Run** — Expected: PASS.
- [ ] **Step 5: Commit** `feat(presencas): consentimento biometrico e embeddings`

---

### Task 4: Cultos, ocorrências e janela de captura

**Files:**
- Create: `appgenesis/services/attendance_schedule.py`
- Test: `tests/test_attendance_schedule_v1.py`

**Interfaces:**
- Consumes: modelos (Task 1).
- Produces:
  - `LISBON = ZoneInfo("Europe/Lisbon")`
  - `save_service(session, *, entity_id, data: dict) -> AttendanceService` — valida `start_time < end_time`, `capture_start < capture_end`; erros com `ValueError` e mensagem em português.
  - `ensure_occurrences_for_date(session, *, entity_id: int, day: date) -> list[AttendanceOccurrence]` — idempotente; recorrentes ativos com `weekday == day.weekday()` + avulsos com `service_date == day`; converte horas locais de Lisboa para UTC.
  - `find_occurrence_for_detection(session, *, entity_id, detected_at: datetime) -> AttendanceOccurrence | None` — ocorrência cuja janela `[capture_start_at, capture_end_at]` contém `detected_at`.
  - `list_occurrences_for_agent(session, *, entity_id, day: date) -> list[dict]` — `{"id", "service_name", "capture_start_at", "capture_end_at"}` ISO UTC.

- [ ] **Step 1: Write the failing tests**

```python
def test_ensure_is_idempotent(db): ...                   # 2 chamadas -> 1 ocorrência
def test_two_services_same_day_route_by_window(db): ...   # 09:30-10:30 e 11:00-12:00; deteção 11:15 -> segundo
def test_detection_outside_windows_is_none(db): ...
def test_window_uses_lisbon_time_across_dst(db): ...      # 2027-03-28 (muda hora): janela 10:00 Lisboa == 09:00 UTC
def test_other_entity_occurrence_not_found(db): ...
```

- [ ] **Step 2: Run** — Expected: FAIL. - [ ] **Step 3: Implement.** - [ ] **Step 4: Run** — Expected: PASS.
- [ ] **Step 5: Commit** `feat(presencas): cultos e janelas de captura`

---

### Task 5: Dispositivos e API do agente

**Files:**
- Create: `appgenesis/services/attendance_devices.py`
- Create: `appgenesis/routes/attendance/__init__.py`, `appgenesis/routes/attendance/api.py`
- Modify: `appgenesis/app.py` (`include_router`)
- Test: `tests/test_attendance_api_v1.py` (padrão de `tests/test_support_routes_v1.py`: `StaticPool` + `monkeypatch` de `SessionLocal`, `TestClient`)

**Interfaces:**
- Consumes: Tasks 1–4.
- Produces:
  - `create_device(session, *, entity_id, name) -> tuple[AttendanceDevice, str]` — token `secrets.token_urlsafe(32)`, guarda `sha256` hex; token devolvido só aqui.
  - `authenticate_device(session, token: str) -> AttendanceDevice | None` — ativo; atualiza `last_seen_at`.
  - `revoke_device(session, *, entity_id, device_id) -> None`
  - `record_presences(session, *, entity_id, items: list[dict]) -> dict` — `{"accepted": n, "ignored": n}`; ignora fora de janela, membro fora da entidade, membro sem consentimento ativo; idempotente pelo unique.
  - Rotas (header `Authorization: Bearer <token>`; 401 sem/inválido; JSON):
    - `GET /api/attendance/v1/occurrences?date=YYYY-MM-DD`
    - `GET /api/attendance/v1/embeddings` → `{"model_version", "items": [{"member_id", "vector"}]}` (todos os ativos da entidade, decifrados)
    - `POST /api/attendance/v1/records` body `{"items": [{"member_id", "detected_at", "score"}]}`
  - Helper `require_device(request, session) -> AttendanceDevice` (401) reutilizado pela rota de rostos da Task 6.

- [ ] **Step 1: Write the failing tests**

```python
def test_requires_valid_token(client): ...                     # 401 sem header e com token errado
def test_revoked_device_rejected(client): ...
def test_embeddings_only_from_device_entity(client): ...        # entidade 2 não vê vetores da 1
def test_records_idempotent_and_scoped(client): ...             # mesmo item 2x -> 1 linha; member de outra entidade -> ignored
def test_records_ignore_member_without_active_consent(client): ...
def test_records_outside_window_ignored(client): ...
```

- [ ] **Step 2: Run** — Expected: FAIL. - [ ] **Step 3: Implement.** - [ ] **Step 4: Run** — Expected: PASS.
- [ ] **Step 5: Commit** `feat(presencas): API autenticada do agente`

---

### Task 6: Rostos em aberto e associação

**Files:**
- Create: `appgenesis/services/attendance_open_faces.py`
- Modify: `appgenesis/routes/attendance/api.py` — `POST /api/attendance/v1/open-faces` multipart: `occurrence_id`, `crop` (JPEG ≤ 200 KB), `vector` (JSON 128 floats), `capture_count`, `first_seen_at`, `last_seen_at`; usa `require_device`.
- Test: `tests/test_attendance_open_faces_v1.py`, `tests/test_attendance_api_v1.py` (acrescentar)

**Interfaces:**
- Consumes: Tasks 1, 3, 5.
- Produces:
  - `OPEN_FACE_TTL_DAYS = 7`
  - `store_open_face(session, *, entity_id, occurrence_id, crop: bytes, vector: list[float], capture_count: int, first_seen_at, last_seen_at) -> OpenFace` — `expires_at` = fim do dia `occurrence_date + 7` (Lisboa, em UTC); ocorrência de outra entidade → `LookupError`; já expirada → `OpenFaceExpiredError`.
  - `list_open_faces(session, *, entity_id, occurrence_id) -> list[dict]` — só `status="aberto"`, sem vetor; recorte decifrado em base64 para o template.
  - `associate_open_face(session, *, entity_id, open_face_id, member_id, actor_user_id) -> AttendanceRecord` — sem consentimento ativo → `ConsentRequiredError` (rosto fica aberto); cria `FaceEmbedding(source="associacao")` a partir do vetor guardado; cria presença `source="associacao"` se não existir; apaga `crop_encrypted` e `vector_encrypted`; `status="associado"`.
  - `ignore_open_face(session, *, entity_id, open_face_id, actor_user_id) -> None` — apaga recorte e vetor; `status="ignorado"`.
  - `purge_expired_open_faces(session, *, now: datetime) -> int` — apaga linhas `aberto` com `expires_at <= now` (linha inteira).

- [ ] **Step 1: Write the failing tests**

```python
def test_associate_requires_consent(db): ...                    # ConsentRequiredError, status continua "aberto", recorte intacto
def test_associate_creates_record_and_embedding_and_drops_crop(db): ...
def test_associate_when_record_exists_is_idempotent(db): ...     # presença facial prévia -> sem duplicado, rosto "associado"
def test_ignore_drops_crop_and_vector(db): ...
def test_purge_expired(db): ...                                  # now = expires_at -> apagado; antes -> mantém
def test_store_open_face_rejects_expired_occurrence(db): ...
def test_other_entity_cannot_associate(db): ...                  # LookupError
def test_open_face_rejects_oversized_crop(client): ...           # API: 413
```

- [ ] **Step 2: Run** — Expected: FAIL. - [ ] **Step 3: Implement.** - [ ] **Step 4: Run** — Expected: PASS (e `pytest tests/test_attendance_api_v1.py` continua PASS).
- [ ] **Step 5: Commit** `feat(presencas): rostos em aberto e associacao`

---

### Task 7: Relatório e alerta WhatsApp

**Files:**
- Create: `appgenesis/services/attendance_report.py`
- Create: `appgenesis/services/attendance_alerts.py`
- Modify: `appgenesis/services/whatsapp.py` — extrair `send_whatsapp_template(recipient_phone: str, template_name: str, language: str, body_params: list[str]) -> tuple[bool, str, str]`; `send_whatsapp_verification_template` passa a chamá-la (comportamento igual).
- Test: `tests/test_attendance_report_v1.py`, `tests/test_whatsapp_services.py` (ajustar se necessário)

**Interfaces:**
- Consumes: Tasks 1, 4, 6.
- Produces:
  - `expected_member_ids(session, *, entity_id, on: date) -> set[int]` — `MemberEntity.status="active"`, `Member.member_status="active"`, `track_attendance`, `entry_date` nula ou `<= on`.
  - `absence_streak(session, *, entity_id, member_id, up_to_occurrence_id) -> int` — nº de ocorrências seguidas (da entidade, por `capture_start_at` desc, até esta inclusive, só após `entry_date`) sem presença.
  - `build_occurrence_report(session, *, entity_id, occurrence_id) -> dict` — `{"occurrence", "present": [{"member_number", "name", "detected_at", "source"}], "not_detected": [...], "flagged": [{..., "streak"}], "open_faces_count", "threshold"}`; `flagged` = `streak >= AttendanceSettings.absence_streak_threshold`, ordenado por `streak` desc.
  - `send_absence_alert(session, *, entity_id, occurrence_id, send=send_whatsapp_template) -> int` — se `alert_sent_at` já definido → 0; um envio por membro em `alert_member_ids` com telefone; params `[data dd/mm/aaaa, nº flagged, N, link]`, link `f"{settings.APP_PUBLIC_URL}/users/new?menu=presencas&occurrence={id}#presencas-relatorio-card"`; marca `alert_sent_at` e `status="concluido"`; devolve nº enviados.

- [ ] **Step 1: Write the failing tests**

```python
def test_expected_excludes_inactive_untracked_and_other_entity(db): ...
def test_streak_counts_consecutive_absences_only(db): ...  # ausente, presente, ausente, ausente -> 2
def test_streak_ignores_occurrences_before_entry_date(db): ...
def test_report_flags_at_threshold(db): ...                 # N=2: streak 2 flagged, streak 1 não
def test_alert_never_includes_member_names(db): ...         # fake send captura params; nenhum nome nos params
def test_alert_sent_once(db): ...                           # 2 chamadas -> send chamado só na primeira
```

- [ ] **Step 2: Run** — Expected: FAIL. - [ ] **Step 3: Implement.** - [ ] **Step 4: Run** `pytest tests/test_attendance_report_v1.py tests/test_whatsapp_services.py -v` — Expected: PASS.
- [ ] **Step 5: Commit** `feat(presencas): relatorio e alerta de ausencias`

---

### Task 8: Job periódico (timer systemd)

**Files:**
- Create: `appgenesis/services/attendance_jobs.py`
- Create: `scripts/operations/attendance_tick.py` (abre `SessionLocal`, chama `run_attendance_tick(session, now=datetime.now(UTC))`, commit, log)
- Create: `scripts/operations/systemd/appgenesis-presencas.service`, `appgenesis-presencas.timer` (`OnCalendar=*:0/5`, `Persistent=true`; `ExecStart=/usr/bin/sudo /usr/bin/docker exec appverbobraga-web-prod python -m scripts.operations.attendance_tick`, `User=ubuntu`, como o backup)
- Modify: `docs/operations/production-deploy.md` (secção do timer: instalar, verificar com `systemctl list-timers appgenesis-presencas.timer`)
- Test: `tests/test_attendance_jobs_v1.py`

**Interfaces:**
- Consumes: Tasks 4, 6, 7.
- Produces: `run_attendance_tick(session, *, now: datetime, send=send_whatsapp_template) -> dict` com contadores. Para cada entidade com `AttendanceSettings.enabled`:
  1. `ensure_occurrences_for_date` para o dia de hoje em Lisboa.
  2. `aberto` com `now >= ends_at + 30 min` → `em_revisao`.
  3. `em_revisao` com `review_completed_at` definido, ou `now >=` dia seguinte a `occurrence_date` às 12:00 Lisboa → `send_absence_alert`.
  4. `purge_expired_open_faces`.
  5. Apagar `AttendanceRecord` com `detected_at <` `now` menos 24 meses (mesmo dia/mês, ano − 2; 29/02 → 28/02).

- [ ] **Step 1: Write the failing tests**

```python
def test_tick_moves_to_review_30_min_after_end(db): ...      # 29 min -> aberto; 30 -> em_revisao
def test_tick_sends_after_review_completed(db): ...
def test_tick_auto_sends_next_day_noon_lisbon(db): ...       # 11:59 -> não; 12:00 -> sim
def test_tick_skips_disabled_entities(db): ...
def test_tick_does_not_resend_alert_after_late_record(db): ...
def test_tick_purges_records_older_than_24_months(db): ...
```

- [ ] **Step 2: Run** — Expected: FAIL. - [ ] **Step 3: Implement.** - [ ] **Step 4: Run** — Expected: PASS.
- [ ] **Step 5: Commit** `feat(presencas): job periodico e timer systemd`

---

### Task 9: Menu Presenças — administração (Cultos, Dispositivos, Configuração, Consentimentos)

**Files:**
- Modify: `appgenesis/services/process_tabs.py` — menu `presencas` com `ProcessTabConfig`s: `relatorio` (`#presencas-relatorio-card`), `rostos` (`#presencas-rostos-card`), `cultos` (`#presencas-cultos-card`), `consentimentos` (`#presencas-consentimentos-card`), `dispositivos` (`#presencas-dispositivos-card`), `configuracao` (`#presencas-configuracao-card`), todas `"custom"`, como `servicos_e_suporte`.
- Modify: `appgenesis/routes/profile/page_handler.py` — âncora inicial e contexto `build_attendance_context(...)` (mesmo ponto onde entra `build_support_context`).
- Create: `appgenesis/services/attendance_page.py` — `build_attendance_context(session, *, entity_id, is_admin: bool, occurrence_id: str = "") -> dict`.
- Create: `appgenesis/routes/attendance/router.py` — POSTs de formulário (redirect 303 para `/users/new?menu=presencas...`, padrão `_redirect` de `routes/support/router.py`): guardar/desativar culto, criar/revogar dispositivo (token mostrado uma vez via flash na sessão), guardar configuração (ligar módulo, N, responsáveis, texto do termo), registar/revogar consentimento de membro com foto (upload, `add_member_embedding`), registar consentimento em massa para membros selecionados (termo assinado em papel, sem foto), alternar `track_attendance`, apagar dados de presença do membro (pedido RGPD, `erase_member_attendance_data`, com confirmação).
- Create: `templates/partials/attendance/` (`cultos.html`, `dispositivos.html`, `configuracao.html`, `consentimentos.html`) e incluir em `templates/new_user.html` junto às secções de suporte.
- Modify: `static/js/modules/process_menu_config_builder_v1.js`, `static/js/modules/process_menu_runtime_v1.js` — tratar `presencas` como `servicos_e_suporte`.
- Test: `tests/test_attendance_routes_v1.py`

**Interfaces:**
- Consumes: Tasks 1–5, 7.
- Acesso v1: só admin da entidade (`is_entity_admin_v1`); outros → redirect com erro. Owner com ligação de suporte em modo leitura não altera nada (`entity_permissions["support_read_only"]`).

- [ ] **Step 1: Write the failing tests**

```python
def test_non_admin_cannot_post(client): ...
def test_read_only_support_link_cannot_post(client): ...
def test_create_device_shows_token_once(client): ...          # primeira página mostra token; reload não
def test_consent_with_photo_creates_embedding_without_storing_photo(client, tmp_path): ...  # engine fake; nenhum ficheiro novo em STATIC_DIR
def test_settings_term_edit_bumps_version(client): ...
def test_bulk_consent_for_selected_members(client): ...
def test_erase_member_data_requires_confirmation(client): ...
def test_context_lists_members_by_member_number(db): ...
```

- [ ] **Step 2: Run** — Expected: FAIL. - [ ] **Step 3: Implement.** - [ ] **Step 4: Run** `pytest tests/test_attendance_routes_v1.py -v` + abrir `/users/new?menu=presencas` no browser (skill `run`) e confirmar abas, rodapé "Mais / Menos" nas listas, sem placeholders de exemplo.
- [ ] **Step 5: Commit** `feat(presencas): menu e administracao do modulo`

---

### Task 10: Relatório e Rostos em aberto (ecrãs)

**Files:**
- Modify: `appgenesis/services/attendance_page.py` (ocorrências recentes, relatório, rostos)
- Modify: `appgenesis/routes/attendance/router.py` — `associar` (`open_face_id`, `member_number`), `ignorar`, `revisao-concluida`
- Create: `templates/partials/attendance/relatorio.html`, `rostos.html`
- Test: `tests/test_attendance_routes_v1.py` (acrescentar)

**Interfaces:**
- Consumes: Tasks 6, 7, 9. Associação por Nº do membro (resolve para `member_id` na entidade).

- [ ] **Step 1: Write the failing tests**

```python
def test_associate_by_member_number(client): ...
def test_associate_without_consent_shows_warning_and_keeps_open(client): ...
def test_review_completed_sets_timestamp(client): ...
def test_report_shows_open_faces_count_and_flagged(client): ...
```

- [ ] **Step 2: Run** — Expected: FAIL. - [ ] **Step 3: Implement.** - [ ] **Step 4: Run** + verificação no browser com dados de seed.
- [ ] **Step 5: Commit** `feat(presencas): relatorio e rostos em aberto`

---

### Task 11: Consentimento em "Meu perfil"

**Files:**
- Modify: contexto e template da aba de "Meu perfil" (`appgenesis/routes/profile/page_handler.py`, `templates/new_user.html`) — bloco "Reconhecimento facial" visível só se o módulo estiver ligado na entidade da sessão: mostra o termo, botão aceitar (selfie opcional via `<input type="file" accept="image/*" capture="user">`), estado atual e botão revogar.
- Modify: `appgenesis/routes/attendance/router.py` — `POST /users/attendance/my-consent` e `/users/attendance/my-consent/revoke` (membro só sobre si mesmo).
- Test: `tests/test_attendance_routes_v1.py` (acrescentar)

- [ ] **Step 1: Write the failing tests**

```python
def test_member_grants_own_consent_source_self(client): ...
def test_member_cannot_target_other_member(client): ...   # member_id no form é ignorado; usa o do utilizador
def test_member_revoke_deletes_embeddings(client): ...
def test_block_hidden_when_module_disabled(client): ...
```

- [ ] **Step 2: Run** — Expected: FAIL. - [ ] **Step 3: Implement.** - [ ] **Step 4: Run** — Expected: PASS.
- [ ] **Step 5: Commit** `feat(presencas): consentimento em Meu perfil`

---

## Parte B — Agente local (`agents/presencas/`)

Instalação no mini PC: clone do repositório, `pip install -r agents/presencas/requirements.txt` (`opencv-python-headless`, `numpy`, `httpx`, `cryptography`), `python scripts/operations/download_face_models.py`, serviço systemd/Windows a correr `python -m agents.presencas`. O agente importa só `appgenesis.services.attendance_face_engine`.

### Task 12: Rastreador e fila offline (lógica pura)

**Files:**
- Create: `agents/__init__.py`, `agents/presencas/__init__.py`, `agents/presencas/tracker.py`, `agents/presencas/queue.py`, `agents/presencas/requirements.txt`
- Test: `tests/agents/test_presencas_tracker_v1.py`, `tests/agents/test_presencas_queue_v1.py`

**Interfaces:**
- Consumes: `cosine`, `best_match`, `DEFAULT_MATCH_THRESHOLD` (Task 2).
- Produces:
  - `PresenceTracker(gallery: list[tuple[int, list[float]]], threshold: float = 0.363, confirm_frames: int = 3, unknown_timeout_s: float = 10.0)`
  - `PresenceTracker.feed(faces: list[FaceObs], now: datetime) -> list[Event]`; `FaceObs(vector: list[float], crop_jpeg: bytes, quality: float)`; `Event = PresenceEvent(member_id, detected_at, score) | OpenFaceEvent(vector, crop_jpeg, capture_count, first_seen_at, last_seen_at)`.
  - Regras: membro confirmado após `confirm_frames` frames **seguidos** com match ao mesmo membro; uma presença por membro por ocorrência. Desconhecido: junta ao cluster desconhecido com `cosine >= threshold` (vetor do cluster = média normalizada), senão cria cluster; cluster sem ver há `unknown_timeout_s` → `OpenFaceEvent` com o recorte de maior `quality`; cluster que passa a casar com a galeria é descartado.
  - `PresenceTracker.reset()` — limpa estado (nova ocorrência). `flush(now) -> list[Event]` — emite clusters pendentes.
  - `OutboxQueue(path: Path, key: bytes)` — SQLite local, payload cifrado Fernet: `put(kind: str, payload: bytes)`, `peek(limit) -> list[tuple[int, str, bytes]]`, `ack(ids)`.

- [ ] **Step 1: Write the failing tests**

```python
def test_presence_needs_three_consecutive_frames(): ...   # 2 frames + 1 sem rosto + 2 -> nada; 3 seguidos -> 1 PresenceEvent
def test_presence_emitted_once_per_member(): ...
def test_unknown_frames_cluster_into_one_open_face(): ...  # 20 frames da mesma pessoa desconhecida -> 1 OpenFaceEvent, capture_count 20, melhor qualidade
def test_two_unknown_people_two_open_faces(): ...
def test_reset_forgets_unknowns_between_occurrences(): ...
def test_queue_survives_restart_and_is_encrypted(tmp_path): ...  # reabrir -> itens lá; bytes do ficheiro sem o payload em claro
```

Vetores sintéticos: base ortonormal + ruído pequeno, normalizados.

- [ ] **Step 2: Run** `pytest tests/agents -v` — Expected: FAIL. - [ ] **Step 3: Implement.** - [ ] **Step 4: Run** — Expected: PASS.
- [ ] **Step 5: Commit** `feat(presencas): rastreador e fila offline do agente`

---

### Task 13: Execução do agente (vídeo, janelas, sincronização, envio)

**Files:**
- Create: `agents/presencas/config.py` (env: `PRESENCAS_SERVER_URL`, `PRESENCAS_DEVICE_TOKEN`, `PRESENCAS_VIDEO_SOURCE` — URL RTSP, índice de webcam ou caminho de ficheiro —, `PRESENCAS_MODELS_DIR`, `PRESENCAS_QUEUE_PATH`, `PRESENCAS_QUEUE_KEY`, `PRESENCAS_MATCH_THRESHOLD=0.363`, `PRESENCAS_FPS=5`; falta de obrigatória → erro claro ao arrancar)
- Create: `agents/presencas/client.py`, `agents/presencas/runner.py`, `agents/presencas/__main__.py`, `agents/presencas/README.md` (instalação, posição da câmera, teste com webcam/vídeo)
- Test: `tests/agents/test_presencas_runner_v1.py`

**Interfaces:**
- Consumes: API (Task 5), tracker e fila (Task 12), `FaceEngine` (Task 2).
- Produces:
  - `ApiClient(base_url, token, transport=None)`: `occurrences(day) -> list[dict]`, `embeddings() -> list[tuple[int, list[float]]]`, `post_records(items)`, `post_open_face(item)`; HTTP 401 → `DeviceRejectedError` (parar e registar em log).
  - `Runner(config, client, engine, frame_source: Callable[[], np.ndarray | None], clock: Callable[[], datetime])`, `run_once() -> None` (um ciclo): sincroniza galeria antes de cada janela e a cada 10 min (substitui a galeria inteira); fora de janela não lê vídeo; dentro, lê frame a `PRESENCAS_FPS`, `engine.detect` + `embed`, `tracker.feed`; eventos → `OutboxQueue`; esvazia fila com `ack` só após 2xx; no fim da janela `flush` + `reset`.
  - Vídeo e frames nunca gravados em disco.

- [ ] **Step 1: Write the failing tests** (`httpx.MockTransport`, engine e frame source falsos, relógio controlado)

```python
def test_no_frames_read_outside_window(): ...
def test_gallery_replaced_on_sync_removes_revoked(): ...    # 2ª sincronização sem membro X -> tracker não o reconhece
def test_events_queued_when_server_down_then_sent(): ...    # 503 -> fica na fila; 200 -> ack
def test_unauthorized_stops_runner(): ...
def test_window_end_flushes_open_faces(): ...
```

- [ ] **Step 2: Run** — Expected: FAIL. - [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `pytest tests/agents -v` — Expected: PASS. Depois teste manual: servidor local, entidade de teste com culto cuja janela é agora, `PRESENCAS_VIDEO_SOURCE=0` (webcam), associar o próprio rosto em aberto e confirmar presença `facial` no ciclo seguinte.
- [ ] **Step 5: Commit** `feat(presencas): agente local com camera RTSP/webcam`

---

## Fecho

- [ ] `pytest -q` completo verde; `graphify update .`.
- [ ] Verificação no browser de todas as abas do menu Presenças e do bloco em "Meu perfil".
- [ ] Pendências fora do código, para o responsável: criar e aprovar na Meta o template `ATTENDANCE_WHATSAPP_TEMPLATE_NAME` com 4 parâmetros; gerar `ATTENDANCE_DATA_KEY` (`Fernet.generate_key()`) no `.env` de produção e guardá-la em local seguro (perdê-la = perder todos os embeddings); instalar o timer em produção; recolher consentimentos antes do primeiro culto.
