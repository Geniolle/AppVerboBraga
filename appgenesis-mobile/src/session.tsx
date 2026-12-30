import { createContext, use, useCallback, useEffect, useMemo, useRef, useState, type PropsWithChildren } from 'react';
import { AppState } from 'react-native';

import * as api from '@/api';

type State =
  | { status: 'loading' }
  | { status: 'offline'; message: string }
  | { status: 'out'; notice: string }
  | { status: 'in'; profile: api.Profile; menus: api.Menu[] };

type SessionValue = {
  state: State;
  retry: () => void;
  enter: (profile: api.Profile) => Promise<void>;
  leave: () => Promise<void>;
  reloadMenus: () => Promise<void>;
  setPhoto: (photoUrl: string) => void;
  setUser: (user: { name: string; email: string }) => void;
};

const SessionContext = createContext<SessionValue | null>(null);

export function useSession(): SessionValue {
  const value = use(SessionContext);
  if (!value) throw new Error('useSession fora do SessionProvider');
  return value;
}

/** Para os ecrãs dentro de (app), que só existem com a sessão aberta. */
export function useSignedIn() {
  const { state } = useSession();
  return state.status === 'in' ? state : null;
}

const messageOf = (error: unknown) => (error instanceof Error ? error.message : 'Não foi possível abrir o app.');

async function signedInState(profile: api.Profile): Promise<State> {
  return { status: 'in', profile, menus: await api.getMenus() };
}

/** Estado novo, ou null se a sessão terminou: aí quem muda é o setSessionEndedHandler. */
function settle(pending: Promise<State>): Promise<State | null> {
  return pending.catch((error: unknown): State | null =>
    error instanceof api.ApiError && error.code === api.SESSION_ENDED
      ? null
      : { status: 'offline', message: messageOf(error) },
  );
}

async function restoredState(): Promise<State> {
  const profile = await api.restore();
  return profile ? signedInState(profile) : { status: 'out', notice: '' };
}

export function SessionProvider({ children }: PropsWithChildren) {
  const [state, setState] = useState<State>({ status: 'loading' });

  const follow = useCallback(
    (pending: Promise<State>) => settle(pending).then((next) => {
      if (next) setState(next);
    }),
    [],
  );

  useEffect(() => {
    api.setSessionEndedHandler(() =>
      setState({ status: 'out', notice: 'A sessão terminou neste aparelho. Entre novamente.' }),
    );
    void follow(restoredState());
  }, [follow]);

  // Perfil e menus vêm do servidor: o que o site muda (perfil, menus, campos) entra ao voltar à app.
  const loadSignedIn = useCallback(async () => {
    const [profile, menus] = await Promise.all([api.getProfile(), api.getMenus()]);
    setState((current) => (current.status === 'in' ? { ...current, profile, menus } : current));
  }, []);
  const signedInRef = useRef(false);
  useEffect(() => {
    signedInRef.current = state.status === 'in';
  }, [state.status]);
  useEffect(() => {
    const change = AppState.addEventListener('change', (status) => {
      if (status === 'active' && signedInRef.current) void loadSignedIn().catch(() => undefined);
    });
    return () => change.remove();
  }, [loadSignedIn]);

  const value = useMemo<SessionValue>(
    () => ({
      state,
      retry: () => {
        setState({ status: 'loading' });
        void follow(restoredState());
      },
      enter: (profile) => follow(signedInState(profile)),
      leave: async () => {
        await api.logout();
        setState({ status: 'out', notice: '' });
      },
      setPhoto: (photoUrl) => {
        setState((current) => (current.status === 'in'
          ? { ...current, profile: { ...current.profile, user: { ...current.profile.user, photo_url: photoUrl } } }
          : current));
      },
      setUser: (user) => {
        setState((current) => (current.status === 'in'
          ? { ...current, profile: { ...current.profile, user: { ...current.profile.user, ...user } } }
          : current));
      },
      reloadMenus: loadSignedIn,
    }),
    [state, follow, loadSignedIn],
  );

  return <SessionContext value={value}>{children}</SessionContext>;
}
