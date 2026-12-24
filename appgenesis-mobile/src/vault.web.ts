// A versão web serve só para testar os ecrãs. O browser não tem cofre: a sessão vive em memória
// e termina ao recarregar a página.
let stored: string | null = null;

export async function readRefreshToken(): Promise<string | null> {
  return stored;
}

export async function writeRefreshToken(token: string | null): Promise<void> {
  stored = token;
}
