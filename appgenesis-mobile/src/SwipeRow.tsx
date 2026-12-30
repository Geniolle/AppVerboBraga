// Linha que se desliza para a esquerda e mostra a lixeira no canto. Um registo de cada vez.
// Sem gestos nativos extra: PanResponder e Animated do próprio React Native.
import { useMemo, useRef, useState, type ReactNode } from 'react';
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
  const offset = useRef(0);

  const snap = (to: number) => {
    offset.current = to;
    Animated.spring(x, { toValue: to, useNativeDriver: true, friction: 9, tension: 90 }).start();
  };

  const pan = useMemo(
    () =>
      PanResponder.create({
        onMoveShouldSetPanResponder: (_, gesture) =>
          enabled && Math.abs(gesture.dx) > 12 && Math.abs(gesture.dx) > Math.abs(gesture.dy) * 1.5,
        onPanResponderMove: (_, gesture) => {
          x.setValue(Math.max(-REVEAL, Math.min(0, offset.current + gesture.dx)));
        },
        onPanResponderRelease: (_, gesture) => {
          const end = offset.current + gesture.dx;
          snap(end < -REVEAL / 2 ? -REVEAL : 0);
        },
        onPanResponderTerminate: () => snap(offset.current),
      }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [enabled, x],
  );

  if (!enabled) return <>{children}</>;

  return (
    <View style={styles.wrap}>
      <View style={[styles.behind, { backgroundColor: palette.error }]}>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={`Eliminar ${label}`}
          onPress={() => {
            snap(0);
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
  behind: { ...StyleSheet.absoluteFillObject, alignItems: 'flex-end', justifyContent: 'center' },
  trash: { width: REVEAL, height: '100%', alignItems: 'center', justifyContent: 'center' },
});
