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

export function nomePoliticaEstoque(politica: string): string {
  if (politica === "compra") return "Somente compra";
  if (politica === "compacto") return "Arranjo compacto";
  return "Priorizar estoque";
}

export interface FormatoChapaRef {
  id: string;
  largura: number;
  comprimento: number;
}

export interface ChapaEstoqueOrigem {
  dimensao: [number, number];
  origem: "estoque" | "compra";
  tipo_registro: string;
  estoque_id: string | null;
  chapa_id?: string | null;
  placements: { part_id: string; x: number; y: number; rotation: number; mirror_x?: boolean; mirror_y?: boolean }[];
}

export interface CenarioEstoqueOrigem {
  politica: string;
  completo: boolean;
  chapas: ChapaEstoqueOrigem[];
}

export interface ChapaComercialPayload {
  placements: { part_id: string; x: number; y: number; rotation: number; mirror_x: boolean; mirror_y: boolean }[];
  origem?: "compra" | "estoque";
  tipo_registro?: string;
  estoque_id?: string | null;
  chapa_id?: string | null;
  dimensao?: [number, number];
}

/** Resolve o ID de cadastro de chapa comercial para uma chapa de compra nova sem adivinhar formato ambíguo. */
export function resolverChapaIdCompra(
  chapa: Pick<ChapaEstoqueOrigem, "chapa_id" | "dimensao">,
  formatosSelecionados: readonly FormatoChapaRef[],
): string | undefined {
  if (chapa.chapa_id) {
    const exato = formatosSelecionados.find(
      (f) => f.id === chapa.chapa_id && f.largura === chapa.dimensao[0] && f.comprimento === chapa.dimensao[1],
    );
    if (exato) return exato.id;
  }
  const candidatos = formatosSelecionados.filter(
    (f) => f.largura === chapa.dimensao[0] && f.comprimento === chapa.dimensao[1],
  );
  return candidatos.length === 1 ? candidatos[0].id : undefined;
}

/** Converte chapas de um cenário de estoque/compra em payload comercial auditável pelo backend. */
export function converterChapasEstoqueComercial(
  chapas: readonly ChapaEstoqueOrigem[],
  formatosSelecionados: readonly FormatoChapaRef[],
): ChapaComercialPayload[] | null {
  const convertidas: ChapaComercialPayload[] = [];
  for (const ch of chapas) {
    const placements = ch.placements.map((p) => ({
      part_id: p.part_id,
      x: p.x,
      y: p.y,
      rotation: p.rotation,
      mirror_x: Boolean(p.mirror_x),
      mirror_y: Boolean(p.mirror_y),
    }));
    if (ch.origem === "estoque") {
      if (!ch.estoque_id) return null;
      convertidas.push({
        placements,
        origem: "estoque",
        tipo_registro: ch.tipo_registro,
        estoque_id: ch.estoque_id,
        chapa_id: null,
        dimensao: ch.dimensao,
      });
    } else {
      const cid = resolverChapaIdCompra(ch, formatosSelecionados);
      if (!cid) return null;
      convertidas.push({
        placements,
        origem: "compra",
        tipo_registro: "inteira",
        estoque_id: null,
        chapa_id: cid,
        dimensao: ch.dimensao,
      });
    }
  }
  return convertidas;
}

/** Monta os cenários completos de estoque + compra prontos para comparação econômica comercial. */
export function montarCenariosEstoqueEconomicos(
  cenarios: readonly CenarioEstoqueOrigem[],
  formatosSelecionados: readonly FormatoChapaRef[],
) {
  return cenarios
    .map((s, idx) => {
      if (!s.completo || !s.chapas.length) return null;
      const chapas = converterChapasEstoqueComercial(s.chapas, formatosSelecionados);
      if (!chapas) return null;
      const primeiroCompra = chapas.find((ch) => ch.origem === "compra" && ch.chapa_id);
      return {
        indice: idx,
        cenario_id: `estoque-${s.politica}-${idx}`,
        nome: nomePoliticaEstoque(s.politica),
        politica: s.politica,
        chapa_id: primeiroCompra?.chapa_id ?? null,
        formato: s.chapas[0].dimensao,
        chapas,
      };
    })
    .filter((x): x is NonNullable<typeof x> => x !== null);
}
