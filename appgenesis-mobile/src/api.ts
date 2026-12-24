// Ligação a /api/mobile/v1. Regras do servidor: docs/specs/api-app-v1.md
import { readRefreshToken, writeRefreshToken } from '@/vault';

export type Entity = { id: number; name: string; logo_url: string };
export type Profile = { user: { id: number; name: string; email: string }; entity: Entity };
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
export type AppRecord = { id: string; tab: string; state: string; values: Record<string, string> };
export type RecordPage = {
  menu: { key: string; label: string };
  tabs: { key: string; label: string }[];
  fields: Field[];
  records: AppRecord[];
  total: number;
  limit: number;
  offset: number;
};
export type RecordDetail = { menu: { key: string; label: string }; fields: Field[]; record: AppRecord };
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
async function send<T>(path: string, init: RequestInit = {}): Promise<T> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);
  let response: Response;
  let body: unknown;
  try {
    response = await fetch(API + path, {
      ...init,
      credentials: 'omit',
      signal: controller.signal,
      headers: { Accept: 'application/json', 'Content-Type': 'application/json', ...init.headers },
    });
    body = await response.json().catch(() => null);
  } catch {
    throw new ApiError('SEM_LIGACAO', 'Sem ligação ao Gênesis. Verifique a internet e tente de novo.');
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

async function authorized<T>(path: string, init: RequestInit = {}): Promise<T> {
  let current = refreshing ? await refreshing : session;
  if (!current) throw new ApiError(SESSION_ENDED, 'Entre novamente.');
  if (current.expiresAt - Date.now() < 30_000) current = await renewOnce(current.refresh);
  const call = (access: string) =>
    send<T>(path, { ...init, headers: { Authorization: `Bearer ${access}` } });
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

export const getDevices = () => authorized<{ devices: Device[] }>('/devices').then((data) => data.devices);

export const revokeDevice = (id: string) =>
  authorized(`/devices/${encodeURIComponent(id)}/revoke`, { method: 'POST' });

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
