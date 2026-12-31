import { createContext, use, useCallback, useEffect, useMemo, useRef, useState, type PropsWithChildren } from 'react';
import { AppState } from 'react-native';

import type { AdamTurn } from '@/adam';
import * as api from '@/api';
import { restorePushConsent } from '@/push';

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
  bell: api.Bell;
  refreshBell: () => Promise<void>;
  /** null enquanto não se sabe, ou quando a função da pessoa não dá o Adam. */
  adam: api.AdamStatus | null;
  refreshAdam: () => Promise<void>;
  /** A conversa fica só na memória, como no site: sair da conta ou fechar o app apaga-a. */
  adamTurns: AdamTurn[];
  setAdamTurns: (change: (turns: AdamTurn[]) => AdamTurn[]) => void;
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

  const [bell, setBell] = useState<api.Bell>(api.NO_BELL);
  const refreshBell = useCallback(async () => {
    const home = await api.getHome().catch(() => null);
    if (home) setBell(home.bell);
  }, []);
  const [adam, setAdam] = useState<api.AdamStatus | null>(null);
  const [adamTurns, setAdamTurns] = useState<AdamTurn[]>([]);
  // Sem ligação fica o que já se sabia; quem decide se a pessoa pode usar o Adam é sempre o servidor.
  const refreshAdam = useCallback(async () => {
    const status = await api.getAdam().catch(() => null);
    if (status) setAdam(status);
  }, []);
  // Perfil e menus vêm do servidor: o que o site muda (perfil, menus, campos) entra ao voltar à app.
  const loadSignedIn = useCallback(async () => {
    const [profile, menus] = await Promise.all([api.getProfile(), api.getMenus()]);
    setState((current) => (current.status === 'in' ? { ...current, profile, menus } : current));
    void refreshBell();
    void refreshAdam();
  }, [refreshBell, refreshAdam]);
  const signedInRef = useRef(false);
  useEffect(() => {
    signedInRef.current = state.status === 'in';
  }, [state.status]);
  useEffect(() => {
    if (state.status !== 'in') return undefined;
    void restorePushConsent().catch(() => undefined);
    let active = true;
    void api.getHome().then((home) => {
      if (active) setBell(home.bell);
    }).catch(() => undefined);
    void api.getAdam().then((status) => {
      if (active) setAdam(status);
    }).catch(() => undefined);
    return () => {
      active = false;
      // Outra pessoa pode entrar a seguir neste telemóvel.
      setAdam(null);
      setAdamTurns([]);
    };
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
      bell: state.status === 'in' ? bell : api.NO_BELL,
      refreshBell,
      adam: state.status === 'in' && adam?.available ? adam : null,
      refreshAdam,
      adamTurns,
      setAdamTurns,
    }),
    [state, follow, loadSignedIn, bell, refreshBell, adam, refreshAdam, adamTurns],
  );

  return <SessionContext value={value}>{children}</SessionContext>;
}
