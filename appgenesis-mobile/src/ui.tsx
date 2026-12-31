// Peças comuns a todos os ecrãs. Cores do site (static/css/new_user/01_base_layout.css), em claro e escuro.
import { usePathname, useRouter } from 'expo-router';
import { createContext, useContext, useEffect, useState, type ReactNode } from 'react';
import {
  ActivityIndicator,
  AccessibilityInfo,
  Animated,
  Image,
  KeyboardAvoidingView,
  Modal,
  Platform,
  Pressable,
  StyleSheet,
  Text as NativeText,
  useColorScheme,
  View,
  type StyleProp,
  type TextProps,
  type ViewStyle,
} from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { SvgXml } from 'react-native-svg';

import { photoUri, type Menu } from '@/api';
import { initials, shortLabel, type CardData } from '@/format';
import { ICONS } from '@/icons';
import { useSession, useSignedIn } from '@/session';

const LENS_INSET = 4;

const LIGHT = {
  bg: '#e9ecf8', card: '#f4f5f9', line: '#dfe2ea', text: '#171a26', muted: '#5f6678',
  primary: '#3f51b5', onPrimary: '#ffffff', tint: '#e9ecfb', error: '#a02a2a', errorBg: '#fdeeee',
  warn: '#6b4e00', warnBg: '#fdf0c8', ok: '#1c6538', okBg: '#def3e4',
  glass: 'rgba(255,255,255,0.6)', glassLine: 'rgba(255,255,255,0.9)', orbA: '#c5cbf3', orbB: '#f3cfe2',
};
const DARK: typeof LIGHT = {
  bg: '#0c0e18', card: '#1a1d26', line: '#2f3443', text: '#f1f2f7', muted: '#a0a6b8',
  primary: '#aeb6ff', onPrimary: '#14172b', tint: '#262b49', error: '#ffb0a8', errorBg: '#3b1f1f',
  warn: '#f3d98b', warnBg: '#3b3317', ok: '#98dbae', okBg: '#1a3625',
  glass: 'rgba(255,255,255,0.08)', glassLine: 'rgba(255,255,255,0.18)', orbA: '#2a2f6b', orbB: '#4a1f45',
};
export type Palette = typeof LIGHT;

// A entrada é sempre de noite, como o login do site (static/css/login.css), seja qual for o tema do telemóvel.
const NIGHT: Palette = {
  ...DARK, bg: '#02040c', text: '#f4f7ff', muted: '#c3cde2', primary: '#a9c6ff', onPrimary: '#ffffff',
  glass: 'rgba(5,9,22,0.5)', glassLine: 'rgba(255,255,255,0.34)',
};
const FixedPalette = createContext<Palette | null>(null);
export function Night({ children }: { children: ReactNode }) {
  return <FixedPalette.Provider value={NIGHT}>{children}</FixedPalette.Provider>;
}

export function usePalette(): Palette {
  const fixed = useContext(FixedPalette);
  const scheme = useColorScheme();
  return fixed ?? (scheme === 'dark' ? DARK : LIGHT);
}

const SIZES = { small: 14, body: 16, title: 17, heading: 20, screen: 28 } as const;

export function Text({
  size = 'body', tone = 'text', bold, style, ...props
}: TextProps & { size?: keyof typeof SIZES; tone?: keyof Palette; bold?: boolean }) {
  const palette = usePalette();
  const fontSize = SIZES[size];
  return (
    <NativeText
      {...props}
      style={[{ color: palette[tone], fontSize, lineHeight: fontSize * 1.35, fontWeight: bold ? '600' : '400' }, style]}
    />
  );
}

export function Icon({ name, size = 24, color }: { name: string; size?: number; color: string }) {
  const body = ICONS[name] ?? ICONS['file-text'];
  return (
    <SvgXml
      xml={`<svg viewBox="0 0 24 24" fill="${color}">${body}</svg>`}
      width={size}
      height={size}
      accessible={false}
    />
  );
}

export function Card({ children, style }: { children: ReactNode; style?: StyleProp<ViewStyle> }) {
  const palette = usePalette();
  return (
    <View style={[styles.card, { backgroundColor: palette.glass, borderColor: palette.glassLine }, style]}>
      {children}
    </View>
  );
}

/** Fundo com profundidade para o efeito de vidro: duas manchas suaves atrás do conteúdo. */
export function Orbs() {
  const palette = usePalette();
  return (
    <View pointerEvents="none" style={StyleSheet.absoluteFill} importantForAccessibility="no-hide-descendants">
      <View style={[styles.orb, styles.orbTop, { backgroundColor: palette.orbA }]} />
      <View style={[styles.orb, styles.orbBottom, { backgroundColor: palette.orbB }]} />
    </View>
  );
}

// Cores das etiquetas do site: vermelho quando falta uma pessoa, amarelo no que está por resolver.
const TAG_TONES: Record<string, ['error' | 'warn' | 'ok', 'errorBg' | 'warnBg' | 'okBg']> = {
  vermelho: ['error', 'errorBg'], amarelo: ['warn', 'warnBg'], verde: ['ok', 'okBg'],
};

export function Tag({ label, tone }: { label: string; tone: string }) {
  const palette = usePalette();
  const [color, background] = TAG_TONES[tone] ?? ['muted', 'tint'];
  return (
    <View style={[styles.tag, { backgroundColor: palette[background] }]}>
      <Text size="small" bold tone={color}>{label}</Text>
    </View>
  );
}

export function Button({
  label, accessibilityLabel, onPress, busy, disabled, plain, soft, tone = 'primary', style,
}: {
  label: string; accessibilityLabel?: string; onPress: () => void; busy?: boolean; disabled?: boolean; plain?: boolean;
  soft?: boolean; tone?: 'primary' | 'error'; style?: StyleProp<ViewStyle>;
}) {
  const palette = usePalette();
  const background = plain ? 'transparent' : soft ? palette[tone === 'error' ? 'errorBg' : 'tint'] : palette[tone];
  const color = plain || soft ? palette[tone] : palette.onPrimary;
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel}
      accessibilityState={{ busy, disabled: busy || disabled }}
      disabled={busy || disabled}
      onPress={onPress}
      style={({ pressed }) => [
        styles.button,
        { backgroundColor: background, opacity: disabled ? 0.4 : pressed || busy ? 0.7 : 1 },
        style,
      ]}>
      {busy ? (
        <ActivityIndicator color={color} accessibilityLabel={label} />
      ) : (
        <Text bold style={[styles.center, { color }]}>{label}</Text>
      )}
    </Pressable>
  );
}

export function Chip({ label, selected, onPress }: { label: string; selected: boolean; onPress: () => void }) {
  const palette = usePalette();
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ selected }}
      onPress={onPress}
      style={[styles.chip, { backgroundColor: selected ? palette.primary : palette.card }]}>
      <Text bold={selected} style={{ color: selected ? palette.onPrimary : palette.text }}>{label}</Text>
    </Pressable>
  );
}

/** Duas vistas da mesma lista, por exemplo "A seguir" e "Anteriores". */
export function Segments({ labels, second, onChange }: { labels: [string, string]; second: boolean; onChange: (second: boolean) => void }) {
  const palette = usePalette();
  return (
    <View style={[styles.segments, { backgroundColor: palette.card }]}>
      {labels.map((label, index) => {
        const selected = second === (index === 1);
        return (
          <Pressable
            key={label}
            accessibilityRole="button"
            accessibilityState={{ selected }}
            onPress={() => onChange(index === 1)}
            style={[styles.segment, { backgroundColor: selected ? palette.tint : 'transparent' }]}>
            <Text bold={selected} tone={selected ? 'primary' : 'muted'}>{label}</Text>
          </Pressable>
        );
      })}
    </View>
  );
}

/** Ação principal de uma lista: flutua, para a lista ocupar o ecrã todo. */
export type FloatingAction = { label: string; onPress: () => void };

/** Botão + à direita, acima da barra de baixo. Toque abre balões de vidro com as ações; o + roda para × e fecha. */
export function FloatingButton({ actions, bottom }: { actions: FloatingAction[]; bottom: number }) {
  const palette = usePalette();
  const [open, setOpen] = useState(false);
  return (
    <View pointerEvents="box-none" style={[styles.floatWrap, { bottom }]}>
      {open ? actions.map((action) => (
        <Pressable
          key={action.label}
          accessibilityRole="button"
          accessibilityLabel={action.label}
          onPress={() => {
            setOpen(false);
            action.onPress();
          }}
          style={({ pressed }) => [styles.floatAction, { backgroundColor: palette.glass, borderColor: palette.glassLine, opacity: pressed ? 0.8 : 1 }]}>
          <Text bold>{action.label}</Text>
        </Pressable>
      )) : null}
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={open ? 'Fechar' : 'Mais opções'}
        accessibilityState={{ expanded: open }}
        onPress={() => setOpen((value) => !value)}
        style={({ pressed }) => [styles.floatButton, { backgroundColor: palette.primary, opacity: pressed ? 0.85 : 1 }]}>
        <View style={{ transform: [{ rotate: open ? '45deg' : '0deg' }] }}>
          <Icon name="ui-plus" size={30} color={palette.onPrimary} />
        </View>
      </Pressable>
    </View>
  );
}

/** Treme curto quando surge um erro. Sem movimento se o sistema pedir reduzir animações. */
export function ErrorNote({ message }: { message: string }) {
  const palette = usePalette();
  const [shake] = useState(() => new Animated.Value(0));
  useEffect(() => {
    if (!message) return;
    let cancelled = false;
    AccessibilityInfo.isReduceMotionEnabled().then((reduce) => {
      if (cancelled || reduce) return;
      shake.setValue(0);
      Animated.sequence([
        Animated.timing(shake, { toValue: 8, duration: 50, useNativeDriver: true }),
        Animated.timing(shake, { toValue: -8, duration: 50, useNativeDriver: true }),
        Animated.timing(shake, { toValue: 6, duration: 50, useNativeDriver: true }),
        Animated.timing(shake, { toValue: -6, duration: 50, useNativeDriver: true }),
        Animated.timing(shake, { toValue: 0, duration: 50, useNativeDriver: true }),
      ]).start();
    });
    return () => {
      cancelled = true;
    };
  }, [message, shake]);
  if (!message) return null;
  return (
    <Animated.View
      accessibilityRole="alert"
      accessibilityLiveRegion="polite"
      style={[styles.note, { backgroundColor: palette.errorBg, transform: [{ translateX: shake }] }]}>
      <Text tone="error">{message}</Text>
    </Animated.View>
  );
}

export function Notice({ message }: { message: string }) {
  const palette = usePalette();
  if (!message) return null;
  return (
    <View accessibilityLiveRegion="polite" style={[styles.note, { backgroundColor: palette.tint }]}>
      <Text>{message}</Text>
    </View>
  );
}

/** Folha que sobe do fundo: opções, calendário e confirmações. */
export function Sheet({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const palette = usePalette();
  const insets = useSafeAreaInsets();
  return (
    <Modal transparent animationType="fade" onRequestClose={onClose}>
      <KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : 'height'} style={styles.sheetArea}>
        <Pressable accessibilityRole="button" accessibilityLabel="Fechar" onPress={onClose} style={styles.backdrop} />
        <View
          accessibilityViewIsModal
          style={[styles.sheet, { backgroundColor: palette.bg, paddingBottom: insets.bottom + 16 }]}>
          <Text accessibilityRole="header" size="heading" bold>{title}</Text>
          {children}
        </View>
      </KeyboardAvoidingView>
    </Modal>
  );
}

export function Confirm({
  title, message, action, danger, onConfirm, onClose,
}: { title: string; message: string; action: string; danger?: boolean; onConfirm: () => void; onClose: () => void }) {
  return (
    <Sheet title={title} onClose={onClose}>
      <Text>{message}</Text>
      <Button label={action} tone={danger ? 'error' : 'primary'} onPress={() => { onClose(); onConfirm(); }} />
      <Button plain label="Cancelar" onPress={onClose} />
    </Sheet>
  );
}

/** Vazio, erro ou a carregar: ocupa o lugar do conteúdo e diz o que fazer. */
// Bloco cinzento a pulsar, com a forma do conteúdo que vai aparecer.
export function Skeleton({ height = 16, width = '100%', radius = 8 }: { height?: number; width?: number | `${number}%`; radius?: number }) {
  const palette = usePalette();
  const [pulse] = useState(() => new Animated.Value(0.45));
  useEffect(() => {
    const loop = Animated.loop(
      Animated.sequence([
        Animated.timing(pulse, { toValue: 1, duration: 700, useNativeDriver: true }),
        Animated.timing(pulse, { toValue: 0.45, duration: 700, useNativeDriver: true }),
      ]),
    );
    loop.start();
    return () => loop.stop();
  }, [pulse]);
  return <Animated.View accessibilityLabel="A carregar" style={{ height, width, borderRadius: radius, backgroundColor: palette.tint, opacity: pulse }} />;
}

// Lugar das linhas enquanto carrega: mostra a forma do conteúdo, sem roda a girar.
export function SkeletonList({ rows = 4 }: { rows?: number }) {
  return (
    <View style={styles.skeletonList}>
      {Array.from({ length: rows }, (_, index) => (
        <View key={index} style={styles.skeletonRow}>
          <Skeleton height={16} width="55%" />
          <Skeleton height={12} width="85%" />
        </View>
      ))}
    </View>
  );
}

export function Placeholder({
  loading, icon, title, message, action, onAction,
}: { loading?: boolean; icon?: string; title?: string; message?: string; action?: string; onAction?: () => void }) {
  const palette = usePalette();
  if (loading) {
    return <SkeletonList />;
  }
  return (
    <View style={styles.placeholder}>
      {icon ? (
        <View style={[styles.emptyIcon, { backgroundColor: palette.tint }]}><Icon name={icon} size={30} color={palette.primary} /></View>
      ) : null}
      {title ? <Text size="title" bold style={styles.center}>{title}</Text> : null}
      {message ? <Text tone="muted" style={styles.center}>{message}</Text> : null}
      {action && onAction ? <Button plain label={action} onPress={onAction} /> : null}
    </View>
  );
}

// ---------------------------------------------------------------------------
// Moldura: título em cima, navegação em baixo
// ---------------------------------------------------------------------------
export function Screen({
  title, subtitle, back, onBack, children,
}: { title: string; subtitle?: string; back?: boolean; onBack?: () => void; children: ReactNode }) {
  const palette = usePalette();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const signedIn = useSignedIn();
  const goBack = () => (router.canGoBack() ? router.back() : router.replace('/'));
  return (
    <View style={[styles.fill, { backgroundColor: palette.bg, paddingTop: insets.top }]}>
      <Orbs />
      <View style={styles.header}>
        {back ? (
          <Pressable accessibilityRole="button" accessibilityLabel="Voltar" onPress={onBack ?? goBack} style={[styles.touch, styles.backTouch]}>
            <Icon name="ui-back" color={palette.text} />
          </Pressable>
        ) : null}
        <View style={styles.fill}>
          <Text accessibilityRole="header" size={back ? 'heading' : 'screen'} bold numberOfLines={2}>{title}</Text>
          {subtitle ? <Text size="small" tone="muted" numberOfLines={1}>{subtitle}</Text> : null}
        </View>
        {!back && signedIn ? <AdamButton /> : null}
        {!back && signedIn ? <BellButton /> : null}
        {!back && signedIn ? (
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="A minha conta"
            onPress={() => router.push('/conta')}
            style={[styles.touch, styles.avatar, { backgroundColor: palette.tint }]}>
            <Avatar name={signedIn.profile.user.name} photo={signedIn.profile.user.photo_url} size={44} />
          </Pressable>
        ) : null}
      </View>
      <View style={[styles.fill, back ? null : { paddingBottom: insets.bottom + 96 }]}>{children}</View>
      {back ? null : <BottomBar />}
    </View>
  );
}

export const menuPath = (menu: Pick<Menu, 'key'>) => `/m/${encodeURIComponent(menu.key)}` as const;

function BottomBar() {
  const palette = usePalette();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const pathname = usePathname();
  const menus = useSignedIn()?.menus ?? [];
  const items = [
    { path: '/' as const, label: 'Início', name: 'Início', icon: 'house' },
    ...menus
      .filter((menu) => menu.shortcut && menu.kind === 'registos')
      .map((menu) => ({ path: menuPath(menu), label: shortLabel(menu.label), name: menu.label, icon: menu.icon })),
    { path: '/menu' as const, label: 'Menu', name: 'Menu', icon: 'ui-menu' },
  ];
  const selectedIndex = Math.max(0, items.findIndex((item) => decodeURIComponent(pathname) === decodeURIComponent(item.path)));
  const [trackWidth, setTrackWidth] = useState(0);
  const itemWidth = items.length ? (trackWidth - LENS_INSET * 2) / items.length : 0;
  // A lente desliza com mola até ao item ativo, como a barra de vidro líquido do iOS.
  const [lens] = useState(() => new Animated.Value(selectedIndex));
  useEffect(() => {
    Animated.spring(lens, { toValue: selectedIndex, useNativeDriver: true, friction: 9, tension: 110 }).start();
  }, [lens, selectedIndex]);
  const open = (path: (typeof items)[number]['path']) => {
    if (path === pathname) return;
    // O Início fica sempre por baixo: o botão "voltar" do Android regressa a ele.
    if (path === '/') router.dismissTo('/');
    else if (pathname === '/') router.push(path);
    else router.replace(path);
  };
  return (
    <View pointerEvents="box-none" style={[styles.barWrap, { paddingBottom: insets.bottom + 10 }]}>
      <View
        accessibilityRole="tablist"
        onLayout={(event) => setTrackWidth(event.nativeEvent.layout.width)}
        style={[styles.bar, { backgroundColor: palette.glass, borderColor: palette.glassLine }]}>
        {itemWidth > 0 ? (
          <Animated.View
            pointerEvents="none"
            style={[
              styles.lens,
              {
                width: itemWidth,
                backgroundColor: palette.glassLine,
                transform: [{ translateX: Animated.multiply(lens, itemWidth) }],
              },
            ]}
          />
        ) : null}
        {items.map((item, index) => {
          const selected = index === selectedIndex;
          const color = selected ? palette.primary : palette.muted;
          return (
            <Pressable
              key={item.path}
              accessibilityRole="tab"
              accessibilityLabel={item.name}
              accessibilityState={{ selected }}
              onPress={() => open(item.path)}
              style={({ pressed }) => [styles.barItem, { opacity: pressed ? 0.7 : 1 }]}>
              <Icon name={item.icon} size={24} color={color} />
              <Text size="small" bold={selected} numberOfLines={1} maxFontSizeMultiplier={1.3} style={{ color }}>
                {item.label}
              </Text>
            </Pressable>
          );
        })}
      </View>
    </View>
  );
}

// ---------------------------------------------------------------------------
// Registo numa lista: data, título e o resto numa linha
// ---------------------------------------------------------------------------
/** Caixa de seleção para eliminar em massa. Desativada quando o registo não pode ser eliminado. */
export function Check({ checked, disabled, label }: { checked: boolean; disabled?: boolean; label: string }) {
  const palette = usePalette();
  return (
    <View
      accessibilityRole="checkbox"
      accessibilityLabel={label}
      accessibilityState={{ checked, disabled }}
      style={[styles.check, { borderColor: palette.primary, backgroundColor: checked ? palette.primary : 'transparent', opacity: disabled ? 0.35 : 1 }]}>
      {checked ? <Icon name="ui-check" size={18} color={palette.onPrimary} /> : null}
    </View>
  );
}

export function RecordRow({ card, first, onPress, leading }: { card: CardData; first?: boolean; onPress: () => void; leading?: ReactNode }) {
  const palette = usePalette();
  const weekday = card.date ? card.date.long.split(',')[0] : '';
  const details = [weekday, ...card.lines].filter(Boolean).join(', ');
  return (
    <Pressable
      accessibilityRole="button"
      onPress={onPress}
      style={({ pressed }) => [
        styles.record,
        !first && { borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: palette.line },
        pressed && { opacity: 0.6 },
      ]}>
      {leading}
      {card.date ? (
        <View style={styles.date}>
          <Text bold maxFontSizeMultiplier={1.3} style={styles.dateDay}>{card.date.day}</Text>
          <Text size="small" tone="muted" maxFontSizeMultiplier={1.3}>{card.date.month}</Text>
        </View>
      ) : null}
      <View style={styles.fill}>
        <Text size="title" bold numberOfLines={2}>{card.title}</Text>
        {details ? <Text size="small" tone="muted" numberOfLines={2}>{details}</Text> : null}
        {card.inactive ? <Text size="small" bold tone="muted">Inativo</Text> : null}
      </View>
      <Icon name="ui-next" color={palette.muted} />
    </Pressable>
  );
}

// O mesmo desenho do site (static/images/adam/adam.svg).
const ADAM_SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64" role="img" aria-label="Adam"><defs><linearGradient id="a" x2="1" y2="1"><stop stop-color="#f8fcff"/><stop offset="1" stop-color="#95b9de"/></linearGradient></defs><path d="M32 6v8M29 6h6" stroke="#416789" stroke-width="3" stroke-linecap="round"/><rect x="7" y="15" width="50" height="39" rx="17" fill="url(#a)" stroke="#486c92" stroke-width="2"/><rect x="13" y="22" width="38" height="25" rx="11" fill="#203f60"/><circle cx="23" cy="33" r="4" fill="#9de9ed"/><circle cx="41" cy="33" r="4" fill="#9de9ed"/><path d="M28 39q4 4 8 0" fill="none" stroke="#baf5e9" stroke-width="2" stroke-linecap="round"/><path d="M18 53v4m28-4v4" stroke="#486c92" stroke-width="4" stroke-linecap="round"/></svg>';

export function AdamFace({ size }: { size: number }) {
  return <SvgXml xml={ADAM_SVG} width={size} height={size} accessible={false} />;
}

/** Só aparece a quem o servidor diz que pode usar o Adam, com a mesma configuração do site. */
function AdamButton() {
  const router = useRouter();
  const { adam } = useSession();
  if (!adam) return null;
  return (
    <Pressable accessibilityRole="button" accessibilityLabel="Abrir Adam, o assistente" onPress={() => router.push('/adam')} style={styles.touch}>
      <AdamFace size={32} />
    </Pressable>
  );
}

// Sino do cabeçalho: o mesmo número e as mesmas pendências do sino do site (docs/specs/pendencias-home-sino-v1.md).
const BELL_PATH = 'M12 22a2 2 0 0 0 2-2h-4a2 2 0 0 0 2 2zm6-6V11a6 6 0 0 0-5-5.91V4a1 1 0 0 0-2 0v1.09A6 6 0 0 0 6 11v5l-2 2v1h16v-1l-2-2z';

export function BellButton() {
  const palette = usePalette();
  const router = useRouter();
  const { bell, refreshBell } = useSession();
  const [open, setOpen] = useState(false);
  const total = bell.pending_total + bell.support_unread_total;
  const openRecord = (menu: string, record: string) => {
    setOpen(false);
    router.push(`/m/${encodeURIComponent(menu)}/${encodeURIComponent(record)}` as never);
  };
  const openAll = () => {
    setOpen(false);
    router.push('/');
  };
  return (
    <>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={total ? `Notificações, ${total}` : 'Notificações'}
        onPress={() => {
          setOpen(true);
          void refreshBell();
        }}
        style={styles.touch}>
        <SvgXml
          xml={`<svg viewBox="0 0 24 24" fill="${palette.text}"><path d="${BELL_PATH}"/></svg>`}
          width={24}
          height={24}
          accessible={false}
        />
        {total ? (
          <View style={[styles.badge, { backgroundColor: palette.primary }]}>
            <Text size="small" bold tone="onPrimary">{total > 99 ? '99+' : String(total)}</Text>
          </View>
        ) : null}
      </Pressable>
      {open ? (
        <Sheet title="Notificações" onClose={() => setOpen(false)}>
          {total === 0 ? <Text tone="muted">Sem notificações.</Text> : null}
          {bell.items.map((item) => (
            <Pressable
              key={`${item.menu}-${item.record}`}
              accessibilityRole="button"
              accessibilityLabel={`Abrir ${item.title}`}
              onPress={() => openRecord(item.menu, item.record)}
              style={styles.bellRow}>
              <Text bold numberOfLines={1}>{item.title}</Text>
              {item.text ? <Text size="small" tone="muted" numberOfLines={2}>{item.text}</Text> : null}
            </Pressable>
          ))}
          {bell.support_unread_total > 0 ? (
            <Text size="small" tone="muted">{`Suporte: ${bell.support_unread_total} novidade(s)`}</Text>
          ) : null}
          {bell.pending_total > bell.items.length ? (
            <Button label="Ver todas" plain onPress={openAll} />
          ) : null}
        </Sheet>
      ) : null}
    </>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1, minWidth: 0 },
  card: { borderRadius: 20, padding: 18, borderWidth: 1 },
  orb: { position: 'absolute', width: 260, height: 260, borderRadius: 130, opacity: 0.55 },
  orbTop: { top: -90, right: -80 },
  orbBottom: { bottom: -120, left: -100 },
  tag: { alignSelf: 'flex-start', borderRadius: 14, paddingHorizontal: 12, paddingVertical: 4 },
  button: { minHeight: 52, borderRadius: 16, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 18, paddingVertical: 10 },
  chip: { minHeight: 44, borderRadius: 22, paddingHorizontal: 16, justifyContent: 'center' },
  segments: { flexDirection: 'row', borderRadius: 14, padding: 4 },
  segment: { flex: 1, minHeight: 44, borderRadius: 11, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 8 },
  floatWrap: { position: 'absolute', right: 20, alignItems: 'flex-end', gap: 12 },
  floatButton: {
    width: 60, height: 60, borderRadius: 30, alignItems: 'center', justifyContent: 'center',
    boxShadow: '0 4px 14px rgba(0,0,0,0.22)',
  },
  floatAction: { minHeight: 48, borderRadius: 24, borderWidth: 1, paddingHorizontal: 22, justifyContent: 'center' },
  check: { width: 26, height: 26, borderRadius: 8, borderWidth: 2, alignItems: 'center', justifyContent: 'center', marginRight: 2 },
  emptyIcon: { width: 64, height: 64, borderRadius: 32, alignItems: 'center', justifyContent: 'center', marginBottom: 8 },
  note: { borderRadius: 14, padding: 14 },
  placeholder: { paddingVertical: 48, paddingHorizontal: 24, gap: 8, alignItems: 'center' },
  skeletonList: { paddingHorizontal: 20, paddingVertical: 12, gap: 20 },
  skeletonRow: { gap: 8 },
  center: { textAlign: 'center' },
  header: { flexDirection: 'row', alignItems: 'center', gap: 8, paddingHorizontal: 20, paddingVertical: 12, minHeight: 68 },
  touch: { width: 44, height: 44, alignItems: 'center', justifyContent: 'center' },
  avatar: { borderRadius: 22 },
  badge: { position: 'absolute', top: 4, right: 2, minWidth: 18, height: 18, borderRadius: 9, paddingHorizontal: 4, alignItems: 'center', justifyContent: 'center' },
  bellRow: { paddingVertical: 10, gap: 2 },
  barWrap: { position: 'absolute', left: 0, right: 0, bottom: 0, paddingHorizontal: 16, alignItems: 'center' },
  bar: { flexDirection: 'row', width: '100%', borderRadius: 32, borderWidth: 1, paddingVertical: 6, paddingHorizontal: LENS_INSET, overflow: 'hidden', shadowColor: '#000', shadowOpacity: 0.12, shadowRadius: 18, shadowOffset: { width: 0, height: 6 }, elevation: 6 },
  lens: { position: 'absolute', top: 6, bottom: 6, left: LENS_INSET, borderRadius: 26 },
  barItem: { flex: 1, minWidth: 0, alignItems: 'center', justifyContent: 'center', gap: 2, minHeight: 56 },
  record: { flexDirection: 'row', alignItems: 'center', gap: 16, minHeight: 72, paddingVertical: 14 },
  date: { minWidth: 40, alignItems: 'center' },
  dateDay: { fontSize: 23, lineHeight: 27 },
  backTouch: { marginLeft: -10 },
  sheetArea: { flex: 1, justifyContent: 'flex-end' },
  backdrop: { ...StyleSheet.absoluteFill, backgroundColor: 'rgba(0,0,0,0.45)' },
  sheet: {
    maxHeight: '85%', width: '100%', maxWidth: 560, alignSelf: 'center', gap: 14, padding: 20,
    borderTopLeftRadius: 28, borderTopRightRadius: 28,
  },
});

/** Foto de perfil do site; sem foto, as iniciais no mesmo círculo. */
export function Avatar({ name, photo, size }: { name: string; photo?: string; size: number }) {
  const palette = usePalette();
  const uri = photoUri(photo);
  return (
    <View style={{ width: size, height: size, borderRadius: size / 2, overflow: 'hidden', backgroundColor: palette.tint, alignItems: 'center', justifyContent: 'center' }}>
      {uri ? (
        <Image source={{ uri }} accessibilityIgnoresInvertColors style={{ width: size, height: size }} />
      ) : (
        <Text bold tone="primary" maxFontSizeMultiplier={1.2}>{initials(name)}</Text>
      )}
    </View>
  );
}
