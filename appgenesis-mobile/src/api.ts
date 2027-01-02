// Ligação a /api/mobile/v1. Regras do servidor: docs/specs/api-app-v1.md
import type { InvoiceLine, InvoiceProduct } from '@/fatura';
import { readRefreshToken, writeRefreshToken } from '@/vault';

export type Entity = { id: number; name: string; logo_url: string };
export type Profile = { user: { id: number; name: string; email: string; photo_url?: string }; entity: Entity };
export type EntityChoice = { entity_id: number; entity_user_id: number; entity_name: string };
export type Menu = {
  key: string;
  label: string;
  section: string;
  icon: string;
  kind: 'registos' | 'site';
  view: 'lista' | 'calendario';
  shortcut: boolean;
  actions: string[];
};
export type Field = {
  key: string;
  label: string;
  type: string;
  tab: string;
  in_list: boolean;
  supported: boolean;
};
export type AppRecord = { id: string; tab: string; state: string; values: Record<string, string>; actions?: string[] };
export type Tab = { key: string; label: string };
export type RecordPage = {
  menu: { key: string; label: string };
  tabs: Tab[];
  // Perfil com "Ocultar registos inativos": o servidor já não manda inativos; não se mostra o separador.
  hide_inactive_records?: boolean;
  create_tabs: Tab[];
  fields: Field[];
  records: AppRecord[];
  total: number;
  limit: number;
  offset: number;
};
export type RecordAction = 'editar' | 'responder' | 'estado' | 'eliminar';
export type RecordDetail = {
  menu: { key: string; label: string };
  fields: Field[];
  record: AppRecord;
  actions: RecordAction[];
};
export type FormField = {
  key: string;
  label: string;
  type: string;
  supported: boolean;
  editable: boolean;
  required: boolean;
  /** Ao mudar, muda outros campos: pede-se o formulário outra vez. */
  refresh: boolean;
  value: string;
  options?: string[];
  multiple?: boolean;
  max_length?: number;
};
export type RecordForm = {
  menu: { key: string; label: string };
  tab: string;
  tabs: Tab[];
  record_id: string;
  fields: FormField[];
  site_only: boolean;
};
/** Meus dados: os campos de uma aba e os grupos de linhas (ex.: filhos, departamentos). */
export type FormRow = { id: string; fields: FormField[] };
export type FormGroup = {
  key: string;
  label: string;
  item_label: string;
  /** Número de linhas pedido noutro campo (quantity_label). null: acrescenta-se e remove-se aqui. */
  count: number | null;
  quantity_label: string;
  max: number;
  can_add: boolean;
  rows: FormRow[];
  blank: FormField[];
};
export type ProfileForm = RecordForm & { groups: FormGroup[]; can_edit: boolean };
export type RowValues = { id: string; values: Record<string, string> };
export type FormRequest = { record_id?: string; tab?: string; values?: Record<string, string> };
export type Saved = { message: string; record_id: string };
/** Início: os cartões do Home do site. O app desenha-os sem conhecer os processos. */
export type HomeLink = { menu: string; record: string };
export type HomeTag = { label: string; tone: string };
export type HomeButton = {
  action: string;
  menu: string;
  record: string;
  label: string;
  about: string;
  answer: string;
  soft: boolean;
  confirm: { title: string; message: string } | null;
};
export type HomePlace = {
  record: string;
  label: string;
  options: { id: string; label: string }[];
  empty: string;
  open: HomeLink | null;
};
export type HomeRow = {
  text: string;
  detail: string;
  tag: HomeTag | null;
  open: HomeLink | null;
  buttons: HomeButton[];
  places: HomePlace[];
};
export type HomeGroup = { title: string; tone: string; rows: HomeRow[]; empty: string };
export type HomeCard = {
  key: string;
  title: string;
  count: number | null;
  note: string;
  icon: string;
  /** Cor do ícone: vermelho, amarelo ou vazio (cor normal). Só o ícone muda de cor. */
  tone?: string;
  tag: HomeTag | null;
  open: HomeLink | null;
  /** Menus que este cartão já resume. */
  menus: string[];
  groups: HomeGroup[];
  /** Mostra o botão que lê o QR do ponto de venda. */
  scan?: boolean;
};
/** Campanha da livraria em vigor, já em texto. */
export type Campaign = { id: number; title: string; offer: string; message: string; until: string };
export type Device = {
  id: string;
  name: string;
  platform: string;
  entity_name: string;
  last_seen_at: number;
  current: boolean;
};
export type DeviceInfo = { name: string; platform: string; app_version: string };
export type RecordQuery = { tab?: string; state?: string; q?: string; limit?: number; offset?: number };

type Tokens = { access_token: string; refresh_token: string; expires_in: number };
type LoginResponse =
  | ({ status: 'ok' } & Tokens & Profile)
  | { status: 'escolher_entidade'; token: string; entities: EntityChoice[] };

export class ApiError extends Error {
  readonly code: string;

  constructor(code: string, message: string) {
    super(message);
    this.code = code;
  }
}

export const SESSION_ENDED = 'SESSAO_TERMINADA';
export const SITE_URL = (process.env.EXPO_PUBLIC_API_URL ?? '').replace(/\/+$/, '');
const API = `${SITE_URL}/api/mobile/v1`;
const TIMEOUT_MS = 20_000;

// ---------------------------------------------------------------------------
// Pedidos
// ---------------------------------------------------------------------------
async function send<T>(path: string, init: RequestInit = {}, timeout = TIMEOUT_MS): Promise<T> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);
  let response: Response;
  let body: unknown;
  try {
    response = await fetch(API + path, {
      ...init,
      credentials: 'omit',
      signal: controller.signal,
      headers: { Accept: 'application/json', ...(typeof init.body === 'string' ? { 'Content-Type': 'application/json' } : {}), ...init.headers },
    });
    body = await response.json().catch(() => null);
  } catch (error) {
    const reason = error instanceof Error ? `${error.name}: ${error.message}` : String(error);
    throw new ApiError('SEM_LIGACAO', `Sem ligação ao Gênesis. Verifique a internet e tente de novo. [${init.method ?? 'GET'} ${path}] ${reason}`);
  } finally {
    clearTimeout(timer);
  }
  if (response.ok && body !== null) return body as T;
  const detail = (body as { detail?: { code?: string; message?: string } } | null)?.detail;
  throw new ApiError(
    detail?.code ?? 'ERRO_SERVIDOR',
    detail?.message ?? 'O Gênesis não respondeu como esperado. Tente daqui a pouco.',
  );
}

const post = <T>(path: string, data: unknown) =>
  send<T>(path, { method: 'POST', body: JSON.stringify(data) });

// ---------------------------------------------------------------------------
// Sessão
// ---------------------------------------------------------------------------
type Session = { access: string; refresh: string; expiresAt: number };
let session: Session | null = null;
let refreshing: Promise<Session> | null = null;
let onEnded: () => void = () => {};

export function setSessionEndedHandler(handler: () => void) {
  onEnded = handler;
}

async function keep(tokens: Tokens): Promise<Session> {
  const next = {
    access: tokens.access_token,
    refresh: tokens.refresh_token,
    expiresAt: Date.now() + tokens.expires_in * 1000,
  };
  session = next;
  await writeRefreshToken(next.refresh);
  return next;
}

async function forget() {
  session = null;
  await writeRefreshToken(null);
}

async function renew(refreshToken: string): Promise<Session> {
  try {
    return await keep(await post<Tokens>('/auth/refresh', { refresh_token: refreshToken }));
  } catch (error) {
    // Só o servidor termina a sessão. Sem internet, o token continua guardado.
    if (error instanceof ApiError && error.code === SESSION_ENDED) {
      await forget();
      onEnded();
    }
    throw error;
  }
}

// O token de renovação muda a cada uso: duas renovações ao mesmo tempo fechavam o aparelho.
function renewOnce(refreshToken: string): Promise<Session> {
  refreshing ??= renew(refreshToken).finally(() => {
    refreshing = null;
  });
  return refreshing;
}

async function authorized<T>(path: string, init: RequestInit = {}, timeout = TIMEOUT_MS): Promise<T> {
  let current = refreshing ? await refreshing : session;
  if (!current) throw new ApiError(SESSION_ENDED, 'Entre novamente.');
  if (current.expiresAt - Date.now() < 30_000) current = await renewOnce(current.refresh);
  const call = (access: string) =>
    send<T>(path, { ...init, headers: { Authorization: `Bearer ${access}` } }, timeout);
  try {
    return await call(current.access);
  } catch (error) {
    if (!(error instanceof ApiError) || error.code !== SESSION_ENDED) throw error;
    // Outro pedido pode já ter renovado entretanto.
    const latest: Session | null = session;
    if (!latest) throw error;
    const fresh = latest.access === current.access ? await renewOnce(latest.refresh) : latest;
    return call(fresh.access);
  }
}

const profileOf = ({ user, entity }: Profile): Profile => ({ user, entity });

async function finishLogin(response: LoginResponse) {
  if (response.status !== 'ok') return response;
  await keep(response);
  return { status: 'ok' as const, profile: profileOf(response) };
}

export async function login(email: string, password: string, directory: string, device: DeviceInfo) {
  return finishLogin(
    await post<LoginResponse>('/auth/login', { email, password, login_directory: directory, device }),
  );
}

export async function chooseEntity(token: string, choice: EntityChoice, device: DeviceInfo) {
  return finishLogin(
    await post<LoginResponse>('/auth/choose-entity', {
      token,
      entity_id: choice.entity_id,
      entity_user_id: choice.entity_user_id,
      device,
    }),
  );
}

/** Reabre a sessão guardada. null: não há sessão, é preciso entrar. */
export async function restore(): Promise<Profile | null> {
  if (!session) {
    const stored = await readRefreshToken();
    if (!stored) return null;
    await renewOnce(stored);
  }
  return authorized<Profile>('/me');
}

export async function logout(): Promise<void> {
  const refresh = (await refreshing?.catch(() => null))?.refresh ?? session?.refresh ?? (await readRefreshToken());
  await forget();
  // Sem internet sai-se à mesma; o aparelho pode ser desligado noutro telemóvel, em Conta.
  if (refresh) await post('/auth/logout', { refresh_token: refresh }).catch(() => undefined);
}

// ---------------------------------------------------------------------------
// Leitura
// ---------------------------------------------------------------------------
export const getMenus = () => authorized<{ menus: Menu[] }>('/menus').then((data) => data.menus);
export const getProfile = () => authorized<Profile>('/me');

// Sino: o mesmo número e as mesmas pendências do sino do site.
export type BellItem = { menu: string; record: string; title: string; text: string };
export type Bell = { pending_total: number; support_unread_total: number; items: BellItem[] };
export const NO_BELL: Bell = { pending_total: 0, support_unread_total: 0, items: [] };

export const getHome = () =>
  authorized<{ cards: HomeCard[]; campaigns?: Campaign[]; bell?: Bell }>('/home').then((data) => ({
    cards: data.cards, campaigns: data.campaigns ?? [], bell: data.bell ?? NO_BELL,
  }));

export const getDevices = () => authorized<{ devices: Device[] }>('/devices').then((data) => data.devices);

export const revokeDevice = (id: string) =>
  authorized(`/devices/${encodeURIComponent(id)}/revoke`, { method: 'POST' });

// Notificações push: o interruptor da Minha conta.
export type PushSetting = { has_token: boolean; enabled: boolean };

export const getPushSetting = () => authorized<PushSetting>('/push/setting');

export const registerPushToken = (token: string) =>
  authorized('/push/token', { method: 'POST', body: JSON.stringify({ token }) });

export const setPushEnabled = (enabled: boolean) =>
  authorized('/push/setting', { method: 'POST', body: JSON.stringify({ enabled }) });

export function getRecords(menu: string, query: RecordQuery = {}) {
  const search = Object.entries(query)
    .filter(([, value]) => value !== undefined && value !== '')
    .map(([key, value]) => `${key}=${encodeURIComponent(value)}`)
    .join('&');
  return authorized<RecordPage>(`/menus/${encodeURIComponent(menu)}/records${search ? `?${search}` : ''}`);
}

export const getRecord = (menu: string, id: string) =>
  authorized<RecordDetail>(`/menus/${encodeURIComponent(menu)}/records/${encodeURIComponent(id)}`);

const PAGE = 100;
const MAX_CALENDAR_PAGES = 10;

/** Todos os registos de um menu em calendário: o servidor ordena por criação, não por data. */
export async function getAllRecords(menu: string, query: RecordQuery = {}): Promise<RecordPage> {
  const first = await getRecords(menu, { ...query, limit: PAGE });
  const records = [...first.records];
  for (let page = 1; page < MAX_CALENDAR_PAGES && page * PAGE < first.total; page += 1) {
    records.push(...(await getRecords(menu, { ...query, limit: PAGE, offset: page * PAGE })).records);
  }
  return { ...first, records };
}

// ---------------------------------------------------------------------------
// Gravação
// ---------------------------------------------------------------------------
const recordsPath = (menu: string, id = '') =>
  `/menus/${encodeURIComponent(menu)}/records${id ? `/${encodeURIComponent(id)}` : ''}`;

export const getForm = (menu: string, request: FormRequest) =>
  authorized<RecordForm>(`/menus/${encodeURIComponent(menu)}/form`, { method: 'POST', body: JSON.stringify(request) });

async function write(path: string, data: unknown = {}): Promise<Saved> {
  try {
    return await authorized<Saved>(path, { method: 'POST', body: JSON.stringify(data) });
  } catch (error) {
    // A resposta pode perder-se depois de o servidor gravar: repetir às cegas criava dois registos.
    if (error instanceof ApiError && error.code === 'SEM_LIGACAO') {
      throw new ApiError(error.code, 'A ligação falhou. Antes de repetir, veja na lista se já ficou gravado.');
    }
    throw error;
  }
}

export const createRecord = (menu: string, tab: string, values: Record<string, string>) =>
  write(recordsPath(menu), { tab, values });

export const updateRecord = (menu: string, id: string, values: Record<string, string>) =>
  write(recordsPath(menu, id), { values });

export const setRecordState = (menu: string, id: string, state: 'ativo' | 'inativo') =>
  write(`${recordsPath(menu, id)}/state`, { state });

export const runHomeAction = (button: HomeButton, choices: Record<string, string> = {}) =>
  write('/home/actions', {
    action: button.action, menu: button.menu, record_id: button.record, answer: button.answer, choices,
  });

/** Repetir é seguro: o servidor aceita o mesmo código da mesma pessoa. */
export const checkIn = (token: string) =>
  authorized<{ message: string }>('/bookstore/checkin', { method: 'POST', body: JSON.stringify({ token }) });

export const deleteRecord = (menu: string, id: string) => write(`${recordsPath(menu, id)}/delete`);

// Meus dados: os mesmos do site. Repetir a gravação é seguro, por isso não passa por write().
export const getMyData = (tab: string, values: Record<string, string> = {}) =>
  authorized<ProfileForm>('/me/form', { method: 'POST', body: JSON.stringify({ tab, values }) });

export const saveMyData = (tab: string, values: Record<string, string>, groups: Record<string, RowValues[]>) =>
  authorized<{ message: string; user: { name: string; email: string } }>('/me/data', {
    method: 'POST', body: JSON.stringify({ tab, values, groups }),
  });

// Foto de perfil: a mesma do site. O servidor devolve o caminho /static/profile_photos/...
export const photoUri = (path?: string) => (path ? `${SITE_URL}${path}` : '');

export async function uploadPhoto(uri: string, mimeType: string) {
  // Blob real em vez de { uri, name, type }: o FormData do Expo rejeita o objeto ("Unsupported FormDataPart").
  const file = await fetch(uri).then((response) => response.blob());
  const form = new FormData();
  form.append('foto', file, `foto.${mimeType.split('/')[1] ?? 'jpg'}`);
  return authorized<{ photo_url: string }>('/me/photo', { method: 'POST', body: form });
}

export const removePhoto = () => authorized<{ photo_url: string }>('/me/photo', { method: 'DELETE' });

// ---------------------------------------------------------------------------
// Adam: o assistente do site, com as mesmas permissões e respostas (docs/specs/adam-app-v1.md)
// ---------------------------------------------------------------------------
export type AdamCapability = { key: string; label: string; fields: string[]; writes: boolean };
export type AdamStatus = {
  /** Opção «Permitir perguntas por voz» da entidade, no site. Um servidor antigo não a envia: conta como desligada. */
  voice?: boolean;
  available: boolean;
  capabilities: AdamCapability[];
  /** Capacidades a oferecer ao abrir a conversa. */
  suggestions: string[];
  history: { time: string; capability: string; state: string }[];
};
export type AdamField = {
  name: string;
  label: string;
  type: 'text' | 'list';
  options: { value: string; label: string }[];
  prompt: string;
  max_length: number;
  /** Ao mudar, mudam as pessoas à escolha: pede-se o formulário outra vez. */
  refresh: boolean;
};
export type AdamForm = { capability: string; label: string; fields: AdamField[] };
export type AdamReply = {
  state: string;
  message: string;
  lines?: { label: string; value: string }[][];
  steps?: { title: string; items: { label: string; text: string }[] };
  capabilities?: AdamCapability[];
  /** As capacidades são sugestões para a frase escrita: escolher uma reenvia a frase. */
  suggested?: boolean;
  capability?: string;
  fields?: string[];
  options?: string[];
  option_field?: string;
  confirmation?: string;
  more?: AdamReply[];
};
export type AdamQuestion = { message: string; capability?: string; params?: Record<string, string>; suggested?: boolean };

export const getAdam = () => authorized<AdamStatus>('/adam/status');

export const askAdam = (question: AdamQuestion) =>
  authorized<AdamReply>('/adam/ask', { method: 'POST', body: JSON.stringify(question) });

export const getAdamForm = (capability: string, fields: string[], department = '') =>
  authorized<AdamForm>(
    `/adam/form?capability=${encodeURIComponent(capability)}&fields=${encodeURIComponent(fields.join(','))}&department=${encodeURIComponent(department)}`,
  );

/** O código serve uma vez: repetir depois de uma falha de ligação nunca grava duas vezes. */
export const confirmAdam = (confirmation: string, cancel: boolean) =>
  authorized<AdamReply>('/adam/confirm', { method: 'POST', body: JSON.stringify({ confirmation, cancel }) });

// Ponto de venda: o mesmo serviço do site. Regras: docs/specs/livraria-pos-v1.md (secção App).
export type PosBook = {
  number: number; title: string; price: number; stock: number; sold: number; cover: string;
  author: string; publisher: string; category: string; campaign: number; campaign_guest: number; codes: string[];
};
export type PosMethod = { id: number; name: string; cash: boolean };
export type PosCash = { number: number; stale: boolean; opened_by: string; sales: number; expected: number };
export type PosState = {
  can_sell: boolean;
  can_void: boolean;
  sell_without_stock: boolean;
  books: PosBook[];
  methods: PosMethod[];
  cash: PosCash | null;
};
export type PosLine = { book: number; title: string; price: number; campaign: number; quantity: number };
export type PosSaleBody = {
  request_id: string;
  lines: { book: number; quantity: number; price: number; percent: number; campaign: number }[];
  payments: { method: number; amount: number; tendered: number | null }[];
};
export type PosSale = { number: number; total: number };

export type CatalogBook = {
  number: number; title: string; price: number; stock: number; availability: 'ok' | 'low' | 'out';
  availability_label: string; author: string; publisher: string; category: string; cover: string; codes: string[];
};

/** scanner: só para quem pode criar livros, com o serviço de leitura ligado. */
export type Supplier = { id: number; name: string };
export type Catalog = {
  books: CatalogBook[];
  scanner?: { categories: { id: number; name: string }[]; suppliers: Supplier[] } | null;
};
export type ReadName = { name: string; similar: string };
export type ScannedBook = {
  existing: ''; same_title: string; title: string; isbn: string; barcode: string; author: ReadName; publisher: ReadName;
  cover: string; notes: string[];
};
export type NewBook = {
  title: string; author: string; publisher: string; category: number | null; isbn: string; barcode: string; price: string;
  cover: string;
};

export const getCatalog = () => authorized<Catalog>('/bookstore/catalogo');

// O servidor espera até 50 segundos pela leitura; o resto é para enviar as fotografias.
const SCAN_TIMEOUT_MS = 90_000;
// O servidor recusa pedidos acima de 6 MB, sem dizer porquê.
const MAX_SCAN_BYTES = 5.5 * 1024 * 1024;

async function photoForm(photos: [string, string][], advice: string): Promise<FormData> {
  const form = new FormData();
  let total = 0;
  for (const [name, uri] of photos) {
    if (!uri) continue;
    const photo = await fetch(uri).then((response) => response.blob());
    total += photo.size;
    form.append(name, photo, `${name}.jpg`);
  }
  if (total > MAX_SCAN_BYTES) throw new ApiError('FOTOS_GRANDES', `As fotografias são grandes demais. ${advice}`);
  return form;
}

/** Lê as fotografias. Não grava nada: repetir é seguro. */
export async function scanBook(front: string, back: string) {
  const form = await photoForm([['capa', front], ['contracapa', back]], 'Tire outras, um pouco mais longe do livro.');
  return authorized<ScannedBook | { existing: string }>(
    '/bookstore/catalogo/scanner', { method: 'POST', body: form }, SCAN_TIMEOUT_MS);
}

export type SiteBook = { title: string; isbns: string[]; cover: string };
export type SiteSearch = { incomplete: boolean; results: SiteBook[] };

/** Procura o livro no site do fornecedor pelo título; o ISBN igual sobe ao topo. Não grava nada. */
export const searchSite = (supplier: number, title: string, isbn: string) =>
  authorized<SiteSearch>('/bookstore/catalogo/procurar', { method: 'POST', body: JSON.stringify({ supplier, title, isbn }) });

/** A capa que o site mostrou. O token vem da pesquisa e só serve para esta entidade. */
export const siteCover = (token: string) =>
  authorized<{ cover: string }>('/bookstore/catalogo/capa-encontrada', { method: 'POST', body: JSON.stringify({ token }) });

export const saveScannedBook = (book: NewBook) => write('/bookstore/catalogo/livros', book);

export type CashMovement = { kind: string; amount: number; notes: string; at: string; by: string };
export type CashState = {
  number: number; opened_at: string; opened_by: string; stale: boolean; opening: number; drawer_sales: number;
  drawer_debts: number; credit: number; other_methods: { name: string; amount: number }[];
  other_refunds: { name: string; amount: number }[]; reinforcement: number; handover: number; refund: number;
  expected: number; sales: number; movements: CashMovement[];
};
export type CaixaState = {
  can_manage: boolean;
  suggested_opening: number;
  denominations: number[];
  cash: CashState | null;
};
export type CaixaClosed = { number: number; expected: number; counted: number; delivered: number };

export const getCaixa = () => authorized<CaixaState>('/bookstore/caixa');

export const openCaixa = (amount: number) =>
  authorized<CaixaState>('/bookstore/caixa/abrir', { method: 'POST', body: JSON.stringify({ amount }) });

export const moveCaixa = (body: { kind: 'reinforcement' | 'handover'; amount: number; notes: string }) =>
  authorized<CaixaState>('/bookstore/caixa/movimento', { method: 'POST', body: JSON.stringify(body) });

export const closeCaixa = (body: {
  number: number; expected: number; pieces: Record<number, number>; notes: string; delivered: number;
}) => authorized<CaixaState & { closed: CaixaClosed }>('/bookstore/caixa/fechar', { method: 'POST', body: JSON.stringify(body) });

export const getPos = () => authorized<{ state: PosState }>('/bookstore/pos/estado').then((data) => data.state);

export const sellPos = (body: PosSaleBody) =>
  authorized<{ state: PosState; sale: PosSale }>('/bookstore/pos/venda', { method: 'POST', body: JSON.stringify(body) });

// ---------------------------------------------------------------------------
// Mercadorias
// ---------------------------------------------------------------------------
export type Named = { id: number; name: string };
export type SuppliesProduct = { number: number; name: string; stock: number };
/** register: só para quem regista. scanner: o serviço de leitura está ligado. */
export type SuppliesStart = {
  products: SuppliesProduct[];
  register: {
    scanner: boolean; max_photos: number; can_create_products: boolean;
    categories: Named[]; reasons: Named[]; departments: Named[];
    defaults: { origin: string; reason_id: number | null; department_id: number | null };
  } | null;
};
export type SuppliesRead = {
  product: number | null; name: string; quantity: number; sure: boolean;
  similar: { number: number; name: string } | null;
};
export type SuppliesRegister = {
  request_key: string; direction: 'entry' | 'exit'; origin: string; supplier: string; total: string;
  reason: number | null; department: number | null; notes: string;
  lines: { product: number | null; name: string; category: number | null; quantity: number; expires_on: string }[];
};

export const getSupplies = () => authorized<SuppliesStart>('/supplies/scanner');

/** Lê as fotografias. Não grava nada: repetir é seguro. */
export async function readSupplies(photos: string[]) {
  const form = await photoForm(photos.map((uri) => ['fotos', uri]), 'Use menos fotografias de cada vez.');
  return authorized<{ lines: SuppliesRead[] }>('/supplies/scanner/ler', { method: 'POST', body: form }, SCAN_TIMEOUT_MS);
}

/** Repetir com o mesmo request_key é seguro: o servidor grava uma vez. */
export const registerSupplies = (body: SuppliesRegister) =>
  authorized<{ message: string }>('/supplies/scanner/registar', { method: 'POST', body: JSON.stringify(body) });

// ---------------------------------------------------------------------------
// Faturas da Cantina. Regras: docs/specs/cantina-pos-v1.md
// ---------------------------------------------------------------------------
export type InvoiceState = 'reading' | 'failed' | 'pending' | 'done';
export type InvoiceRow = {
  number: number; state: InvoiceState; state_label: string; sent: string; by: string; supplier: string; invoice: string; total: string;
};
export type InvoiceDraft = {
  supplier: string; date: string; invoice: string; total: string; notes: string; lines: InvoiceLine[];
};
export type Invoice = {
  number: number; state: InvoiceState; problem: string; draft: InvoiceDraft; pages: number[];
  /** A compra que já tem esta fatura. */
  repeated: number | null;
  products: InvoiceProduct[]; can_save: boolean; can_discard: boolean; can_create_products: boolean;
};
export type InvoiceFile = { uri: string; name: string };

const INVOICES = '/canteen/faturas';
const invoicePath = (number: number) => `${INVOICES}/${number}`;

export const getInvoices = () =>
  authorized<{ can_send: boolean; max_photos: number; invoices: InvoiceRow[] }>(INVOICES);
export const getInvoice = (number: number) => authorized<Invoice>(invoicePath(number));
export const getInvoiceState = (number: number) => authorized<{ state: InvoiceState }>(`${invoicePath(number)}/estado`);
/** Vazio num PDF: vê-se no site. */
export const getInvoicePage = (number: number, page: number) =>
  authorized<{ image: string }>(`${invoicePath(number)}/paginas/${page}`, {}, SCAN_TIMEOUT_MS);

/** Envia as fotografias ou o PDF. A leitura corre no servidor; aqui só se espera pelo envio. */
export async function sendInvoice(files: InvoiceFile[]) {
  const form = new FormData();
  let total = 0;
  for (const { uri, name } of files) {
    const content = await fetch(uri).then((response) => response.blob());
    total += content.size;
    form.append('ficheiro', content, name);
  }
  if (total > MAX_SCAN_BYTES) {
    throw new ApiError('FOTOS_GRANDES', 'Os ficheiros são grandes demais. Envie menos fotografias ou um PDF até 5 MB.');
  }
  try {
    return await authorized<{ number: number }>(INVOICES, { method: 'POST', body: form }, SCAN_TIMEOUT_MS);
  } catch (error) {
    if (error instanceof ApiError && error.code === 'SEM_LIGACAO') {
      throw new ApiError(error.code, 'A ligação falhou. Antes de repetir, veja na lista se a fatura já chegou.');
    }
    throw error;
  }
}

export const readInvoiceAgain = (number: number) =>
  authorized<{ number: number }>(`${invoicePath(number)}/ler`, { method: 'POST' });
export const discardInvoice = (number: number) => write(`${invoicePath(number)}/descartar`);
export const registerInvoice = (number: number, draft: InvoiceDraft) =>
  write(`${invoicePath(number)}/registar`, {
    ...draft,
    lines: draft.lines.map(({ choice, packages, units, paid, text, weighed, name, barcode, price, is_final }) => ({
      choice, packages, units, paid, text, weighed, name, barcode, price, is_final,
    })),
  });
