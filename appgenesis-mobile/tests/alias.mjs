// O Node corre TypeScript sozinho; falta-lhe o atalho "@/". O cofre é trocado pelo de memória.
import { registerHooks } from 'node:module';

const SRC = new URL('../src/', import.meta.url);

registerHooks({
  resolve(specifier, context, next) {
    if (!specifier.startsWith('@/')) return next(specifier, context);
    const name = specifier === '@/vault' ? 'vault.web' : specifier.slice(2);
    return next(new URL(`${name}.ts`, SRC).href, context);
  },
});
