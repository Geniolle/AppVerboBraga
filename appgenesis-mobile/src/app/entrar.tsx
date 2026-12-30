import Constants from 'expo-constants';
import * as Device from 'expo-device';
import { useRef, useState, type ComponentRef, type ReactNode, type Ref } from 'react';
import {
  Image, KeyboardAvoidingView, Platform, Pressable, ScrollView, StyleSheet, TextInput, View, type LayoutRectangle,
  type TextInputProps,
} from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import * as api from '@/api';
import { useSession } from '@/session';
import { Button, ErrorNote, Icon, Night, Text, usePalette } from '@/ui';
import { Waves } from '@/Waves';

import logo from '../../assets/icon.png';
import universe from '../../assets/universo.webp';

const device: api.DeviceInfo = {
  name: Device.deviceName ?? Device.modelName ?? 'Telemóvel',
  platform: Platform.OS,
  app_version: Constants.expoConfig?.version ?? '',
};

type InputHandle = ComponentRef<typeof TextInput>;
type Choice = { token: string; entities: api.EntityChoice[] };

export default function SignIn() {
  return <Night><SignInForm /></Night>;
}

function SignInForm() {
  const { state, enter } = useSession();
  const palette = usePalette();
  const insets = useSafeAreaInsets();
  const passwordInput = useRef<InputHandle>(null);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [choice, setChoice] = useState<Choice | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [area, setArea] = useState<LayoutRectangle | null>(null);
  const [card, setCard] = useState<LayoutRectangle | null>(null);

  async function run(request: () => ReturnType<typeof api.login>) {
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      const result = await request();
      setPassword('');
      if (result.status === 'ok') return await enter(result.profile);
      setChoice(result);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Não foi possível entrar.');
    } finally {
      setBusy(false);
    }
  }

  function submit() {
    if (!email.trim() || !password) return setError('Escreva o email e a palavra-passe.');
    void run(() => api.login(email.trim(), password, '', device));
  }

  const notice = state.status === 'out' ? state.notice : '';
  return (
    <View style={[styles.fill, { backgroundColor: palette.bg }]} onLayout={(event) => setArea(event.nativeEvent.layout)}>
      <Image source={universe} accessible={false} resizeMode="cover" style={styles.universe} />
      <Waves height={300} tones={[palette.primary, palette.orbB]} />
      <KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : 'height'} style={styles.fill}>
        <ScrollView
          keyboardShouldPersistTaps="handled"
          contentContainerStyle={[styles.content, { paddingTop: insets.top + 32, paddingBottom: insets.bottom + 24 }]}>
          <View style={styles.form} onLayout={(event) => setCard(event.nativeEvent.layout)}>
            <View pointerEvents="none" style={styles.glass}>
              {area && card ? (
                // Vidro: a mesma imagem do fundo, desfocada e no mesmo sítio, sem módulo nativo de desfoque.
                <Image
                  source={universe} accessible={false} resizeMode="cover" blurRadius={18}
                  style={{ position: 'absolute', left: -card.x, top: -card.y, width: area.width, height: area.height }}
                />
              ) : null}
              <View style={styles.tint} />
            </View>
            <Image source={logo} accessible={false} style={styles.logo} />
            <Text accessibilityRole="header" bold style={styles.brand}>Gênesis</Text>
            {choice ? (
              <>
                <Text size="heading" bold>Escolha a entidade</Text>
                <Text tone="muted">A sua conta dá acesso a mais do que uma.</Text>
                <ErrorNote message={error} />
                {choice.entities.map((entity) => (
                  <Pressable
                    key={entity.entity_id}
                    accessibilityRole="button"
                    accessibilityState={{ busy, disabled: busy }}
                    disabled={busy}
                    onPress={() => void run(() => api.chooseEntity(choice.token, entity, device))}
                    style={({ pressed }) => [styles.entity, { backgroundColor: palette.glass, borderColor: palette.glassLine, borderWidth: 1, opacity: pressed || busy ? 0.6 : 1 }]}>
                    <Text size="title" bold style={styles.fill}>{entity.entity_name}</Text>
                    <Icon name="ui-next" color={palette.muted} />
                  </Pressable>
                ))}
                <Button plain label="Voltar" onPress={() => { setChoice(null); setError(''); }} />
              </>
            ) : (
              <>
                <Text size="heading" bold>Bem-vindo de volta</Text>
                <Text tone="muted">Continue de onde parou. Use o mesmo email e palavra-passe do site.</Text>
                <ErrorNote message={error || notice} />
                <Input
                  label="Email" value={email} onChangeText={setEmail} keyboardType="email-address"
                  autoComplete="email" textContentType="username" returnKeyType="next"
                  onSubmitEditing={() => passwordInput.current?.focus()}
                />
                <Input
                  label="Palavra-passe" value={password} onChangeText={setPassword} inputRef={passwordInput}
                  secureTextEntry={!showPassword} autoComplete="current-password" textContentType="password"
                  returnKeyType="go" onSubmitEditing={submit}
                >
                  <Pressable
                    accessibilityRole="button"
                    accessibilityLabel={showPassword ? 'Esconder palavra-passe' : 'Mostrar palavra-passe'}
                    onPress={() => setShowPassword(!showPassword)}
                    style={styles.show}>
                    <Text size="small" bold tone="primary">{showPassword ? 'Esconder' : 'Mostrar'}</Text>
                  </Pressable>
                </Input>
                <Button label="Entrar" busy={busy} onPress={submit} style={styles.enter} />
              </>
            )}
          </View>
        </ScrollView>
      </KeyboardAvoidingView>
    </View>
  );
}

function Input({
  label, inputRef, children, ...props
}: TextInputProps & { label: string; inputRef?: Ref<InputHandle>; children?: ReactNode }) {
  const palette = usePalette();
  return (
    <View style={styles.field}>
      <Text size="small" bold>{label}</Text>
      <View style={[styles.box, { backgroundColor: palette.glass, borderColor: palette.glassLine }]}>
        <TextInput
          ref={inputRef}
          accessibilityLabel={label}
          autoCapitalize="none"
          autoCorrect={false}
          placeholderTextColor={palette.muted}
          {...props}
          style={[styles.input, { color: palette.text }]}
        />
        {children}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  content: { flexGrow: 1, justifyContent: 'center', paddingHorizontal: 16 },
  universe: { position: 'absolute', width: '100%', height: '100%' },
  form: { gap: 16, width: '100%', maxWidth: 440, alignSelf: 'center', padding: 22 },
  glass: {
    position: 'absolute', left: 0, top: 0, right: 0, bottom: 0, overflow: 'hidden', borderRadius: 24, borderWidth: 1,
    borderColor: 'rgba(255,255,255,0.24)',
  },
  tint: { flex: 1, backgroundColor: 'rgba(40,48,78,0.42)' },
  enter: { backgroundColor: '#2f6ce5' },
  logo: { width: 68, height: 68, borderRadius: 18 },
  brand: { fontSize: 34, lineHeight: 42 },
  entity: { flexDirection: 'row', alignItems: 'center', gap: 12, minHeight: 64, borderRadius: 16, paddingHorizontal: 18, paddingVertical: 12 },
  show: { minHeight: 48, justifyContent: 'center', paddingHorizontal: 14 },
  field: { gap: 6 },
  box: { flexDirection: 'row', alignItems: 'center', borderWidth: 1, borderRadius: 16 },
  input: { flex: 1, minWidth: 0, minHeight: 54, paddingHorizontal: 16, fontSize: 17 },
});
