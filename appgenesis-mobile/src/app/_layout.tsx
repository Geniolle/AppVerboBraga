import { SplashScreen, Stack, useRouter } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import { useCallback, useEffect, useState } from 'react';
import { StyleSheet, useColorScheme, View } from 'react-native';

import { SessionProvider, useSession } from '@/session';
import { listenPushTaps } from '@/push';
import { Splash } from '@/Splash';
import { Button, Placeholder, usePalette } from '@/ui';

void SplashScreen.preventAutoHideAsync();

export default function RootLayout() {
  const router = useRouter();
  useEffect(() => listenPushTaps((menu, record) => router.push(`/m/${encodeURIComponent(menu)}/${encodeURIComponent(record)}` as never)), [router]);
  return (
    <SessionProvider>
      <Bar />
      <Navigator />
    </SessionProvider>
  );
}

function Bar() {
  const scheme = useColorScheme();
  const style = useSession().state.status === 'out' ? 'light' : 'auto'; // a entrada é sempre escura
  useEffect(() => {
    // Ao mudar entre claro e escuro com o app aberto, o Android volta à cor antiga: repete-se depois.
    const timer = setTimeout(() => StatusBar.setStyle(style), 600);
    return () => clearTimeout(timer);
  }, [scheme, style]);
  return <StatusBar style={style} />;
}

function Navigator() {
  const { state, retry, leave } = useSession();
  const palette = usePalette();
  const [splash, setSplash] = useState(true);
  const finishSplash = useCallback(() => setSplash(false), []);
  if (state.status !== 'loading') SplashScreen.hide();
  if (state.status === 'offline') {
    return (
      <View style={[styles.center, { backgroundColor: palette.bg }]}>
        <Placeholder title="Não foi possível abrir" message={state.message} action="Tentar de novo" onAction={retry} />
        <Button plain label="Sair" onPress={() => void leave()} />
      </View>
    );
  }
  // A entrada fica até a sessão estar pronta e até o fade acabar.
  if (splash) return <Splash done={state.status !== 'loading'} onDone={finishSplash} />;
  const signedIn = state.status === 'in';
  return (
    <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: palette.bg } }}>
      <Stack.Protected guard={signedIn}>
        <Stack.Screen name="(app)" />
      </Stack.Protected>
      <Stack.Protected guard={!signedIn}>
        <Stack.Screen name="entrar" />
      </Stack.Protected>
    </Stack>
  );
}

const styles = StyleSheet.create({ center: { flex: 1, justifyContent: 'center' } });
