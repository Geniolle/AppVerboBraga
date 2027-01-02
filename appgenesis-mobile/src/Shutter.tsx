// Câmara com botão de disparo, para os ecrãs que leem fotografias.
import { CameraView, useCameraPermissions } from 'expo-camera';
import * as Linking from 'expo-linking';
import { useEffect, useRef, useState } from 'react';
import { Platform, StyleSheet, View } from 'react-native';

import { Button, ErrorNote, Skeleton, Text } from '@/ui';

// O servidor reduz a 1600 píxeis: maior só demora a enviar. O Android usa o tamanho 4:3 mais próximo que o telemóvel tiver.
const PHOTO_SIZE = '2560x1920';

export function Shutter({ label, subject, size = PHOTO_SIZE, onPhoto }: {
  label: string; subject: string; size?: string; onPhoto: (uri: string) => void;
}) {
  const [permission, ask] = useCameraPermissions();
  const camera = useRef<CameraView>(null);
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => {
    if (permission && !permission.granted && permission.canAskAgain) void ask();
  }, [permission, ask]);

  if (!permission) return <Skeleton height={380} radius={20} />;
  if (!permission.granted) {
    return (
      <View style={styles.block}>
        <Text>Para fotografar {subject}, a app precisa da câmara.</Text>
        <Button
          label={permission.canAskAgain ? 'Usar a câmara' : 'Abrir as definições'}
          onPress={() => void (permission.canAskAgain ? ask() : Linking.openSettings())}
        />
      </View>
    );
  }
  const shoot = async () => {
    setBusy(true);
    setError('');
    try {
      const photo = await camera.current?.takePictureAsync({ quality: 0.7 });
      if (!photo) throw new Error();
      onPhoto(photo.uri);
    } catch {
      setError('Não foi possível tirar a fotografia. Tente outra vez.');
    } finally {
      setBusy(false);
    }
  };
  return (
    <View style={styles.block}>
      <View style={styles.frame}>
        <CameraView
          ref={camera}
          style={styles.fill}
          facing="back"
          pictureSize={Platform.OS === 'android' ? size : undefined}
          accessibilityLabel={`Câmara para fotografar ${subject}`}
          onCameraReady={() => setReady(true)}
          onMountError={() => setError('Não foi possível abrir a câmara. Feche as outras apps que a usam e tente de novo.')}
        />
      </View>
      <ErrorNote message={error} />
      <Button label={label} busy={busy} disabled={!ready} onPress={() => void shoot()} />
    </View>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  block: { gap: 16 },
  // A mesma proporção da fotografia: o que se vê é o que se envia.
  frame: { aspectRatio: 3 / 4, width: '100%', maxWidth: 420, alignSelf: 'center', borderRadius: 20, overflow: 'hidden' },
});
