// Linha que se desliza para a esquerda e mostra a lixeira no canto. Um registo de cada vez.
// Sem gestos nativos extra: PanResponder e Animated do próprio React Native.
import { useEffect, useMemo, useState, type ReactNode } from 'react';
import { Animated, PanResponder, Pressable, StyleSheet, View } from 'react-native';

import { Icon, usePalette } from '@/ui';

const REVEAL = 76;

export function SwipeRow({ enabled, onDelete, children, label }: {
  enabled: boolean;
  onDelete: () => void;
  children: ReactNode;
  label: string;
}) {
  const palette = usePalette();
  const [x] = useState(() => new Animated.Value(0));
  // Estado do gesto num objeto (não em variáveis reatribuídas): posição de partida e último valor.
  const [track] = useState(() => ({ base: 0, value: 0 }));

  useEffect(() => {
    const id = x.addListener(({ value }) => {
      track.value = value;
    });
    return () => x.removeListener(id);
  }, [x, track]);

  const pan = useMemo(() => {
    const settle = (to: number) => {
      track.base = to;
      Animated.spring(x, { toValue: to, useNativeDriver: true, friction: 9, tension: 90 }).start();
    };
    return PanResponder.create({
      onMoveShouldSetPanResponder: (_, gesture) =>
        enabled && Math.abs(gesture.dx) > 12 && Math.abs(gesture.dx) > Math.abs(gesture.dy) * 1.5,
      onPanResponderGrant: () => {
        track.base = track.value;
      },
      onPanResponderMove: (_, gesture) => {
        x.setValue(Math.max(-REVEAL, Math.min(0, track.base + gesture.dx)));
      },
      onPanResponderRelease: (_, gesture) => {
        settle(track.base + gesture.dx < -REVEAL / 2 ? -REVEAL : 0);
      },
      onPanResponderTerminate: () => settle(track.base),
    });
  }, [enabled, x, track]);

  if (!enabled) return <>{children}</>;

  return (
    <View style={styles.wrap}>
      <View style={[styles.behind, { backgroundColor: palette.error }]}>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={`Eliminar ${label}`}
          onPress={() => {
            track.base = 0;
            Animated.spring(x, { toValue: 0, useNativeDriver: true, friction: 9, tension: 90 }).start();
            onDelete();
          }}
          style={styles.trash}>
          <Icon name="ui-trash" size={24} color={palette.onPrimary} />
        </Pressable>
      </View>
      <Animated.View style={{ transform: [{ translateX: x }], backgroundColor: palette.bg }} {...pan.panHandlers}>
        {children}
      </Animated.View>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { overflow: 'hidden' },
  behind: { ...StyleSheet.absoluteFill, alignItems: 'flex-end', justifyContent: 'center' },
  trash: { width: REVEAL, height: '100%', alignItems: 'center', justifyContent: 'center' },
});
