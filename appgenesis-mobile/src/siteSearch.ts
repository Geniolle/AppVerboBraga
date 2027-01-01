// Busca automática no site do fornecedor: só com um título já escrito, e não logo depois de o livro ter sido escolhido.
export const AUTO_SEARCH_MIN_LENGTH = 3;

export function shouldAutoSearch(title: string, picked: string, minLength = AUTO_SEARCH_MIN_LENGTH): boolean {
  const query = title.trim();
  return query.length >= minLength && query !== picked.trim();
}
