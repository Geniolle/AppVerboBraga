import { ExpoSpeechRecognitionModule as Speech, useSpeechRecognitionEvent } from 'expo-speech-recognition';
import { useEffect, useRef, useState } from 'react';
import { AppState, Linking, Pressable, StyleSheet } from 'react-native';

import { speechChoice } from '@/adam';
import { useSignedIn } from '@/session';
import { Confirm, Icon, usePalette } from '@/ui';
import { readVoiceAccepted, writeVoiceAccepted } from '@/vault';

const NOT_ALLOWED = 'A app não tem acesso ao microfone.';
const ERRORS: Record<string, string> = {
  'no-speech': 'Não ouvi nada. Toque no microfone e fale.',
  'speech-timeout': 'Não ouvi nada. Toque no microfone e fale.',
  network: 'Sem ligação para reconhecer a voz. Escreva a mensagem.',
  'not-allowed': NOT_ALLOWED,
};
const FAILED = 'Não foi possível reconhecer a voz. Escreva a mensagem.';
const LOOKUP_MS = 3000;

type Choice = { lang: string; onDevice: boolean };

/** Alguns telemóveis não dizem que línguas têm, ou nunca respondem: aí conta como não instalada. */
async function findChoice(): Promise<Choice> {
  const none: string[] = [];
  const installed = await Promise.race([
    Speech.getSupportedLocales({}).then((found) => found.installedLocales, () => none),
    new Promise<string[]>((resolve) => setTimeout(() => resolve(none), LOOKUP_MS)),
  ]);
  return speechChoice(Speech.supportsOnDeviceRecognition() ? installed : none, Intl.DateTimeFormat().resolvedOptions().locale);
}

/** Escreve na caixa o que a pessoa diz. O áudio não é gravado nem vai para o servidor do Gênesis. */
export function MicButton({ text, disabled, onText, onListening, onError }: {
  text: string;
  disabled: boolean;
  onText: (written: string, heard: string) => void;
  onListening: (value: boolean) => void;
  onError: (message: string) => void;
}) {
  const palette = usePalette();
  const signedIn = useSignedIn();
  const person = signedIn ? `${signedIn.profile.entity.id}_${signedIn.profile.user.id}` : '';
  const [available] = useState(() => Speech.isRecognitionAvailable());
  const [active, setActive] = useState(false);
  const [notice, setNotice] = useState<Choice | null>(null);
  const [denied, setDenied] = useState(false);
  // O que já estava escrito quando se começou a falar.
  const written = useRef('');
  const mounted = useRef(true);
  const preparing = useRef(false);

  const change = (value: boolean) => {
    setActive(value);
    onListening(value);
  };
  useSpeechRecognitionEvent('result', (event) => onText(written.current, event.results[0]?.transcript ?? ''));
  useSpeechRecognitionEvent('end', () => change(false));
  useSpeechRecognitionEvent('error', (event) => {
    if (event.error !== 'aborted') onError(ERRORS[event.error] ?? FAILED);
  });
  useEffect(() => {
    mounted.current = true;
    // O microfone nunca fica ligado fora deste ecrã.
    const background = AppState.addEventListener('change', (state) => {
      if (state === 'background') Speech.abort();
    });
    return () => {
      mounted.current = false;
      background.remove();
      Speech.abort();
      // A opção pode ser desligada no site a meio: a caixa de escrita volta a ficar livre.
      onListening(false);
    };
  }, [onListening]);

  useEffect(() => {
    // Tocou numa sugestão enquanto falava: o que se ouvir depois já não é para esta mensagem.
    if (disabled) Speech.abort();
  }, [disabled]);

  const listen = async (choice: Choice) => {
    const permission = await Speech.requestPermissionsAsync();
    if (!mounted.current) return;
    if (!permission.granted) {
      if (permission.canAskAgain) onError(NOT_ALLOWED);
      else setDenied(true);
      return;
    }
    written.current = text;
    change(true);
    Speech.start({
      lang: choice.lang,
      requiresOnDeviceRecognition: choice.onDevice,
      interimResults: true,
      maxAlternatives: 1,
      contextualStrings: signedIn?.menus.map((menu) => menu.label),
    });
  };
  // Trava: um segundo toque enquanto se prepara não abre dois pedidos.
  const once = async (task: () => Promise<void>) => {
    if (preparing.current) return;
    preparing.current = true;
    onError('');
    try {
      await task();
    } catch {
      if (mounted.current) {
        change(false);
        onError(FAILED);
      }
    } finally {
      preparing.current = false;
    }
  };
  const press = () => {
    if (active) return Speech.stop();
    void once(async () => {
      const choice = await findChoice();
      if (!mounted.current) return;
      if (!choice.onDevice && !(await readVoiceAccepted(person))) setNotice(choice);
      else await listen(choice);
    });
  };

  if (!available) return null;
  return (
    <>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={active ? 'Parar de ouvir' : 'Falar com o Adam'}
        accessibilityState={{ disabled, selected: active }}
        disabled={disabled}
        onPress={press}
        style={[styles.button, { backgroundColor: active ? palette.primary : palette.card, opacity: disabled ? 0.4 : 1 }]}>
        <Icon name={active ? 'ui-stop' : 'ui-mic'} color={active ? palette.onPrimary : palette.primary} />
      </Pressable>
      {notice ? (
        <Confirm
          title="A sua voz pode sair do telemóvel"
          message="Este telemóvel não tem o português instalado para reconhecer a voz. O serviço de voz do telemóvel, normalmente o da Google, pode receber o que disser. O Gênesis só recebe o texto que enviar."
          action="Continuar"
          onConfirm={() => void once(async () => {
            await writeVoiceAccepted(person);
            await listen(notice);
          })}
          onClose={() => setNotice(null)}
        />
      ) : null}
      {denied ? (
        <Confirm
          title="Microfone desligado"
          message="Para falar com o Adam, permita o microfone nas definições do telemóvel."
          action="Abrir definições"
          onConfirm={() => void Linking.openSettings()}
          onClose={() => setDenied(false)}
        />
      ) : null}
    </>
  );
}

const styles = StyleSheet.create({
  button: { width: 48, height: 48, borderRadius: 24, alignItems: 'center', justifyContent: 'center' },
});
