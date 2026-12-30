// Entrada do app: logo e nome com ondas em gradiente e um pulso de carregamento.
// Quando a sessão fica pronta, desaparece em fade e dá lugar ao ecrã seguinte.
import { useEffect, useRef } from 'react';
import { ActivityIndicator, Animated, Easing, Image, StyleSheet, View } from 'react-native';

import { Text, usePalette } from '@/ui';
import { Waves } from '@/Waves';

import logo from '../assets/icon.png';

export function Splash({ done, onDone }: { done: boolean; onDone: () => void }) {
  const palette = usePalette();
  const fade = useRef(new Animated.Value(1)).current;
  const pulse = useRef(new Animated.Value(1)).current;

  useEffect(() => {
    const loop = Animated.loop(
      Animated.sequence([
        Animated.timing(pulse, { toValue: 1.08, duration: 700, easing: Easing.inOut(Easing.ease), useNativeDriver: true }),
        Animated.timing(pulse, { toValue: 1, duration: 700, easing: Easing.inOut(Easing.ease), useNativeDriver: true }),
      ]),
    );
    loop.start();
    return () => loop.stop();
  }, [pulse]);

  useEffect(() => {
    if (!done) return;
    Animated.timing(fade, { toValue: 0, duration: 450, useNativeDriver: true }).start(() => onDone());
  }, [done, fade, onDone]);

  return (
    <Animated.View style={[styles.fill, { backgroundColor: palette.bg, opacity: fade }]}>
      <Waves height={520} tones={[palette.primary, palette.orbB]} style={styles.bottom} />
      <View style={styles.center}>
        <Animated.View style={[styles.logoWrap, { transform: [{ scale: pulse }] }]}>
          <Image source={logo} accessible={false} style={styles.logo} />
        </Animated.View>
        <Text accessibilityRole="header" bold size="heading">Gênesis</Text>
        <ActivityIndicator color={palette.primary} style={styles.loader} accessibilityLabel="A carregar" />
      </View>
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  fill: { ...StyleSheet.absoluteFillObject, alignItems: 'center', justifyContent: 'center' },
  bottom: { top: undefined, bottom: 0 },
  center: { alignItems: 'center', gap: 14 },
  logoWrap: { width: 112, height: 112, borderRadius: 28, alignItems: 'center', justifyContent: 'center', overflow: 'hidden' },
  logo: { width: 112, height: 112 },
  loader: { marginTop: 18 },
});
