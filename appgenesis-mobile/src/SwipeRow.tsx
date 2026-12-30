// Linha que se desliza para a esquerda e mostra a lixeira no canto. Um registo de cada vez.
// Sem gestos nativos extra: PanResponder e Animated do próprio React Native.
import { useMemo, useState, type ReactNode } from 'react';
import { Animated, PanResponder, Pressable, StyleSheet, View } from 'react-native';

import { Icon, usePalette } from '@/ui';

const REVEAL = 76;

// Sem driver nativo: o dedo e a animação mexem no mesmo valor, e o toque na lixeira cai onde ela se vê.
const slide = (x: Animated.Value, to: number) =>
  Animated.spring(x, { toValue: to, useNativeDriver: false, friction: 9, tension: 90 }).start();

export function SwipeRow({ enabled, onDelete, children, label }: {
  enabled: boolean;
  onDelete: () => void;
  children: ReactNode;
  label: string;
}) {
  const palette = usePalette();
  const [x] = useState(() => new Animated.Value(0));

  const pan = useMemo(() => {
    const settle = () => {
      x.flattenOffset();
      x.stopAnimation((value) => slide(x, value < -REVEAL / 2 ? -REVEAL : 0));
    };
    return PanResponder.create({
      // Captura: o gesto horizontal ganha ao toque que abre o registo.
      onMoveShouldSetPanResponderCapture: (_, gesture) =>
        Math.abs(gesture.dx) > 8 && Math.abs(gesture.dx) > Math.abs(gesture.dy) * 1.5,
      onPanResponderGrant: () => {
        x.stopAnimation();
        x.extractOffset();
      },
      onPanResponderMove: (_, gesture) => x.setValue(gesture.dx),
      onPanResponderRelease: settle,
      onPanResponderTerminate: settle,
      // A lista não fica com o gesto a meio.
      onPanResponderTerminationRequest: () => false,
    });
  }, [x]);

  if (!enabled) return <>{children}</>;

  const range = { inputRange: [-REVEAL, 0], extrapolate: 'clamp' as const };
  const row = x.interpolate({ ...range, outputRange: [-REVEAL, 0] });
  const trash = x.interpolate({ ...range, outputRange: [0, REVEAL] });
  return (
    <View style={styles.wrap} {...pan.panHandlers}>
      <Animated.View style={{ transform: [{ translateX: row }] }}>{children}</Animated.View>
      <Animated.View style={[styles.trash, { backgroundColor: palette.error, transform: [{ translateX: trash }] }]}>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={`Eliminar ${label}`}
          onPress={() => {
            slide(x, 0);
            onDelete();
          }}
          style={styles.press}>
          <Icon name="ui-trash" size={24} color={palette.onPrimary} />
        </Pressable>
      </Animated.View>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { overflow: 'hidden' },
  trash: { position: 'absolute', top: 0, bottom: 0, right: 0, width: REVEAL },
  press: { flex: 1, alignItems: 'center', justifyContent: 'center' },
});
