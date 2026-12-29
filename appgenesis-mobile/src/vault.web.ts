// A versão web serve só para testar os ecrãs. O browser não tem cofre: a sessão vive em memória
// e termina ao recarregar a página.
let stored: string | null = null;

export async function readRefreshToken(): Promise<string | null> {
  return stored;
}

export async function writeRefreshToken(token: string | null): Promise<void> {
  stored = token;
}

const seen = new Map<string, number[]>();

export async function readSeenCampaigns(person: string): Promise<number[]> {
  return seen.get(person) ?? [];
}

export async function writeSeenCampaigns(person: string, ids: number[]): Promise<void> {
  seen.set(person, ids);
}
