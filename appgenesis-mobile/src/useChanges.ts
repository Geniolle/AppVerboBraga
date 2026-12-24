import { useFocusEffect } from 'expo-router';
import { useCallback, useRef, useState } from 'react';

const last = { version: 0, message: '' };

/** Chamar depois de gravar: os ecrãs por baixo atualizam-se quando voltarem a aparecer. */
export function recordChanged(message: string) {
  last.version += 1;
  last.message = message;
}

/** Recarrega quando algo foi gravado noutro ecrã e devolve a mensagem do servidor, para mostrar uma vez. */
export function useChanges(reload: () => unknown): string {
  const seen = useRef<number | null>(null);
  const [message, setMessage] = useState('');
  useFocusEffect(
    useCallback(() => {
      if (seen.current !== null && seen.current !== last.version) {
        setMessage(last.message);
        last.message = '';
        void reload();
      }
      seen.current = last.version;
    }, [reload]),
  );
  return message;
}
