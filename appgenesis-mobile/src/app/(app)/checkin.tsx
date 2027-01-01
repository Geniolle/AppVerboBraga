// Check-in na livraria: a câmara lê o QR do ponto de venda. Regras: docs/specs/livraria-pontos-v1.md
import { CameraView, useCameraPermissions } from 'expo-camera';
import * as Linking from 'expo-linking';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { useEffect, useRef, useState } from 'react';
import { ScrollView, StyleSheet, View } from 'react-native';

import * as api from '@/api';
import { checkinToken } from '@/format';
import { useSignedIn } from '@/session';
import { Button, ErrorNote, Placeholder, Screen, Skeleton, Text } from '@/ui';

export default function Checkin() {
  const signedIn = useSignedIn();
  const router = useRouter();
  // t: o código, quando a câmara do telemóvel abriu a página do site e a pessoa escolheu a app.
  const { t } = useLocalSearchParams<{ t?: string }>();
  const [linked, setLinked] = useState(t ?? '');
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState('');
  const [error, setError] = useState('');
  // A câmara repete a mesma leitura muitas vezes por segundo.
  const reading = useRef(false);
  if (!signedIn) return null;

  const confirm = async (token: string) => {
    reading.current = true;
    setBusy(true);
    setError('');
    try {
      setDone((await api.checkIn(token)).message);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Não foi possível fazer o check-in.');
    } finally {
      setBusy(false);
    }
  };
  const scanned = (text: string) => {
    if (reading.current) return;
    const token = checkinToken(text);
    if (token) return void confirm(token);
    reading.current = true;
    setError('Este código não é de check-in. Leia o que está no ecrã do ponto de venda.');
  };
  const again = () => {
    reading.current = false;
    setLinked('');
    setError('');
  };

  let content;
  if (done) {
    content = (
      <Placeholder icon="book-open" title={done} message="Pode voltar ao balcão." action="Voltar ao Início" onAction={() => router.dismissTo('/')} />
    );
  } else if (error) {
    content = (
      <View style={styles.block}>
        <ErrorNote message={error} />
        <Button label="Ler outro código" onPress={again} />
      </View>
    );
  } else if (busy) {
    content = <CheckinSkeleton />;
  } else if (linked) {
    content = (
      <View style={styles.block}>
        <Text>Ao confirmar, esta compra fica ligada a si. Na livraria, dá pontos.</Text>
        <Button label="Fazer check-in" onPress={() => void confirm(linked)} />
      </View>
    );
  } else {
    content = <Scanner onRead={scanned} />;
  }
  return (
    <Screen title="Check-in" subtitle={signedIn.profile.entity.name} back>
      <ScrollView contentContainerStyle={styles.content}>
        {content}
        {done ? null : (
          <Text size="small" tone="muted">
            Na loja veem o seu nome e o que tiver por pagar. Na livraria, também os seus pontos e vouchers.
          </Text>
        )}
      </ScrollView>
    </Screen>
  );
}

// Forma do ecrã enquanto carrega: linha de texto e moldura da câmara (frame) ou bloco de confirmação.
function CheckinSkeleton({ frame }: { frame?: boolean }) {
  return (
    <View style={styles.block}>
      <Skeleton height={18} width="70%" />
      {frame ? <Skeleton height={300} radius={20} /> : <Skeleton height={44} radius={12} />}
    </View>
  );
}

function Scanner({ onRead }: { onRead: (text: string) => void }) {
  const [permission, ask] = useCameraPermissions();
  const [failed, setFailed] = useState(false);
  // Pede a câmara logo ao abrir o ecrã, sem exigir mais um toque.
  useEffect(() => {
    if (permission && !permission.granted && permission.canAskAgain) void ask();
  }, [permission, ask]);
  if (!permission) return <CheckinSkeleton frame />;
  if (!permission.granted) {
    return (
      <View style={styles.block}>
        <Text>Para ler o código do ponto de venda, a app precisa da câmara. Aqui não tira fotografias.</Text>
        <Button
          label={permission.canAskAgain ? 'Usar a câmara' : 'Abrir as definições'}
          onPress={() => void (permission.canAskAgain ? ask() : Linking.openSettings())}
        />
      </View>
    );
  }
  if (failed) return <ErrorNote message="Não foi possível abrir a câmara. Feche as outras apps que a usam e tente de novo." />;
  return (
    <View style={styles.block}>
      <Text>Aponte para o código QR no ecrã do ponto de venda. Aqui não se leem livros.</Text>
      <View style={styles.frame}>
        <CameraView
          style={styles.camera}
          accessibilityLabel="Câmara a ler o código"
          barcodeScannerSettings={{ barcodeTypes: ['qr'] }}
          onBarcodeScanned={({ data }) => onRead(data)}
          onMountError={() => setFailed(true)}
        />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  content: { paddingHorizontal: 20, paddingTop: 8, paddingBottom: 28, gap: 20 },
  block: { gap: 16 },
  frame: { aspectRatio: 1, width: '100%', maxWidth: 420, alignSelf: 'center', borderRadius: 20, overflow: 'hidden' },
  camera: { flex: 1 },
});
