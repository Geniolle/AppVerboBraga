import { SplashScreen, Stack } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import { StyleSheet, View } from 'react-native';

import { SessionProvider, useSession } from '@/session';
import { Button, Placeholder, usePalette } from '@/ui';

void SplashScreen.preventAutoHideAsync();

export default function RootLayout() {
  return (
    <SessionProvider>
      <StatusBar style="auto" />
      <Navigator />
    </SessionProvider>
  );
}

function Navigator() {
  const { state, retry, leave } = useSession();
  const palette = usePalette();
  if (state.status !== 'loading') SplashScreen.hide();
  if (state.status === 'loading' || state.status === 'offline') {
    return (
      <View style={[styles.center, { backgroundColor: palette.bg }]}>
        {state.status === 'loading' ? (
          <Placeholder loading />
        ) : (
          <>
            <Placeholder title="Não foi possível abrir" message={state.message} action="Tentar de novo" onAction={retry} />
            <Button plain label="Sair" onPress={() => void leave()} />
          </>
        )}
      </View>
    );
  }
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
