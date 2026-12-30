// Ondas em gradiente que deslizam sem fim. Três camadas com velocidades diferentes, como no login do vídeo.
// O sinal tem o período da largura do ecrã: a volta ao início não se vê. Sem animação se o sistema pedir reduzir movimento.
import { useEffect, useState } from 'react';
import { Animated, Easing, StyleSheet, useWindowDimensions, View, type StyleProp, type ViewStyle } from 'react-native';
import Svg, { Defs, LinearGradient, Path, Stop } from 'react-native-svg';

export type WaveTones = [string, string];

const LAYERS = [
  { amp: 28, phase: 0, speed: 9000, opacity: 0.95 },
  { amp: 36, phase: 2.1, speed: 13000, opacity: 0.6 },
  { amp: 18, phase: 4.2, speed: 7000, opacity: 0.4 },
];

function wavePath(width: number, height: number, amp: number, phase: number): string {
  const mid = height * 0.35;
  let d = `M0 ${mid}`;
  for (let x = 0; x <= width * 2; x += 8) {
    const y = mid + amp * Math.sin((2 * Math.PI * x) / width + phase);
    d += ` L${x} ${y.toFixed(1)}`;
  }
  return `${d} L${width * 2} ${height} L0 ${height} Z`;
}

export function Waves({ height, tones, style }: { height: number; tones: WaveTones; style?: StyleProp<ViewStyle> }) {
  const { width } = useWindowDimensions();
  return (
    <View pointerEvents="none" style={[StyleSheet.absoluteFill, { height, overflow: 'hidden' }, style]}>
      {LAYERS.map((layer, index) => (
        <Layer key={index} width={width} height={height} tones={tones} {...layer} />
      ))}
    </View>
  );
}

function Layer({
  width, height, tones, amp, phase, speed, opacity,
}: { width: number; height: number; tones: WaveTones; amp: number; phase: number; speed: number; opacity: number }) {
  const [shift] = useState(() => new Animated.Value(0));
  useEffect(() => {
    const loop = Animated.loop(
      Animated.timing(shift, { toValue: 1, duration: speed, easing: Easing.linear, useNativeDriver: true }),
    );
    loop.start();
    return () => loop.stop();
  }, [shift, speed]);
  return (
    <Animated.View
      style={{
        position: 'absolute', left: 0, top: 0, width: width * 2, height, opacity,
        transform: [{ translateX: shift.interpolate({ inputRange: [0, 1], outputRange: [0, -width] }) }],
      }}>
      <Svg width={width * 2} height={height}>
        <Defs>
          <LinearGradient id="wave" x1="0" y1="0" x2="1" y2="0">
            <Stop offset="0" stopColor={tones[0]} />
            <Stop offset="1" stopColor={tones[1]} />
          </LinearGradient>
        </Defs>
        <Path d={wavePath(width, height, amp, phase)} fill="url(#wave)" />
      </Svg>
    </Animated.View>
  );
}
