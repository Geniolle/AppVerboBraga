// Folha que lê um código de barras e fecha.
import { CameraView, useCameraPermissions } from 'expo-camera';
import * as Linking from 'expo-linking';
import { useEffect, useRef } from 'react';
import { StyleSheet, View } from 'react-native';

import { Button, Sheet, Text } from '@/ui';

export function BarcodeSheet({ onCode, onClose }: { onCode: (code: string) => void; onClose: () => void }) {
  const [permission, ask] = useCameraPermissions();
  // A câmara envia o mesmo código várias vezes: só a primeira leitura conta.
  const done = useRef(false);
  useEffect(() => {
    if (permission && !permission.granted && permission.canAskAgain) void ask();
  }, [permission, ask]);
  return (
    <Sheet title="Ler o código de barras" onClose={onClose}>
      {permission?.granted ? (
        <View style={styles.frame}>
          <CameraView
            style={styles.fill}
            accessibilityLabel="Câmara a ler o código de barras"
            barcodeScannerSettings={{ barcodeTypes: ['ean13', 'ean8', 'upc_a', 'code128'] }}
            onBarcodeScanned={({ data }) => {
              if (done.current) return;
              done.current = true;
              onCode(data);
            }}
          />
        </View>
      ) : null}
      {permission && !permission.granted ? (
        <>
          <Text>Para ler o código, a app precisa da câmara.</Text>
          <Button
            label={permission.canAskAgain ? 'Usar a câmara' : 'Abrir as definições'}
            onPress={() => void (permission.canAskAgain ? ask() : Linking.openSettings())}
          />
        </>
      ) : null}
      <Button plain label="Cancelar" onPress={onClose} />
    </Sheet>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  frame: { height: 260, borderRadius: 12, overflow: 'hidden' },
});
