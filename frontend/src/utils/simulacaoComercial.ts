/** Vincula respostas de preço aos dados realmente enviados, e não ao estado visual. */
export type RespostaContextual<T> = { contexto: string; valor: T };

export function contextosPrecificacao<T extends {itens: unknown; gap: number; rotacoes: unknown}>(
  dados: unknown, arranjo?: T, cenarios?: unknown,
): { previa: string; comparacao: string } {
  // Os dados de entrada são objetos JSON com ordem de propriedades determinística.
  // A chave é local, não substitui o fingerprint comercial emitido pelo backend.
  return {
    previa: JSON.stringify([dados, arranjo]),
    comparacao: JSON.stringify([dados, arranjo?.itens, arranjo?.gap, arranjo?.rotacoes, cenarios]),
  };
}

export function valorVigente<T>(resposta: RespostaContextual<T> | null, contexto: string): T | null {
  return resposta?.contexto === contexto ? resposta.valor : null;
}

/** O backend retorna cenários na ordem dos formatos solicitados.
 * Dois cadastros podem ter dimensões iguais: preserve o ID por posição e verifique as cotas.
 */
export function formatoDoCenario<T extends { largura: number; comprimento: number }>(
  formatos: readonly T[], indice: number, dimensao: readonly [number, number],
): T | undefined {
  const formato = formatos[indice];
  return formato?.largura === dimensao[0] && formato.comprimento === dimensao[1] ? formato : undefined;
}
