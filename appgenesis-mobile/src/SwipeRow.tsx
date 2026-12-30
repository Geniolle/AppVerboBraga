// Linha que se desliza para a esquerda e mostra a lixeira no canto. Um registo de cada vez.
// Sem gestos nativos extra: PanResponder e Animated do próprio React Native.
import { useMemo, useState, type ReactNode } from 'react';
import { Animated, PanResponder, Pressable, StyleSheet, View } from 'react-native';

import { Icon, usePalette } from '@/ui';

const REVEAL = 76;

// Posição atual do Animated.Value (fechado 0, aberto -REVEAL).
function position(value: Animated.Value): number {
  return (value as unknown as { __getValue: () => number }).__getValue();
}

export function SwipeRow({ enabled, onDelete, children, label }: {
  enabled: boolean;
  onDelete: () => void;
  children: ReactNode;
  label: string;
}) {
  const palette = usePalette();
  const [x] = useState(() => new Animated.Value(0));

  const pan = useMemo(() => {
    const spring = (to: number) =>
      Animated.spring(x, { toValue: to, useNativeDriver: true, friction: 9, tension: 90 }).start();
    return PanResponder.create({
      onMoveShouldSetPanResponder: (_, gesture) =>
        enabled && Math.abs(gesture.dx) > 12 && Math.abs(gesture.dx) > Math.abs(gesture.dy) * 1.5,
      onPanResponderMove: (_, gesture) => {
        x.setValue(Math.max(-REVEAL, Math.min(0, position(x) + gesture.dx)));
      },
      onPanResponderRelease: (_, gesture) => {
        spring(position(x) < -REVEAL / 2 ? -REVEAL : 0);
      },
      onPanResponderTerminate: () => spring(0),
    });
  }, [enabled, x]);

  if (!enabled) return <>{children}</>;

  return (
    <View style={styles.wrap}>
      <View style={[styles.behind, { backgroundColor: palette.error }]}>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={`Eliminar ${label}`}
          onPress={() => {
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
