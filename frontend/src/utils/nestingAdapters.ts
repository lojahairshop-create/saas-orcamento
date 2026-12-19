import {
  CanonicalNestingDocument,
  CanonicalNestingSheet,
  CanonicalNestingPlacement,
} from "../types/nestingCanonical";

export function adaptBudgetNesting(
  nestingJson: any[],
  itens: any[] = []
): CanonicalNestingDocument {
  if (!nestingJson || !Array.isArray(nestingJson)) {
    return { sheets: [] };
  }

  const itensPorId = new Map<string, { item: any; index: number }>();
  const itensPorCodigo = new Map<string, { item: any; index: number }>();
  itens.forEach((it, idx) => {
    if (it?.id != null) itensPorId.set(String(it.id), { item: it, index: idx });
    const cod = it?.source_metadata?.codigo;
    if (typeof cod === "string" && cod.trim()) itensPorCodigo.set(cod, { item: it, index: idx });
  });

  const sheets: CanonicalNestingSheet[] = nestingJson.map((bin, binIndex) => {
    const dimensao = bin.dimensao || [3000, 1500];
    const width = Number(dimensao[0]) || 3000;
    const height = Number(dimensao[1]) || 1500;
    const sourceType =
      bin.origem === "estoque"
        ? bin.tipo_registro || "estoque"
        : bin.origem || bin.tipo;
    const utilization =
      bin.nesting_result?.aproveitamento_percentual ??
      bin.aproveitamento_percentual ??
      bin.analise_cobranca?.aproveitamento_percentual;

    // 1. Contorno real (True Shape / contorno_inteligente)
    if (bin.modo_cobranca === "contorno_inteligente" || Array.isArray(bin.placements)) {
      const rawContourPlacements: any[] = Array.isArray(bin.placements) ? bin.placements : [];
      const placements: CanonicalNestingPlacement[] = rawContourPlacements.map(
        (p: any, pIndex: number) => {
          const partId = String(p.part_id || `peca-${pIndex}`);
          const sep = partId.lastIndexOf("_");
          const codigo = sep > 0 ? partId.slice(0, sep) : partId;
          const match = itensPorCodigo.get(codigo);
          const itemInfo = match?.item;
          const outer = itemInfo?.source_metadata?.outer;
          const holes = itemInfo?.source_metadata?.holes;
          const polygon =
            Array.isArray(outer) && outer.length >= 3
              ? {
                  id: `poly-${bin.id || binIndex}-${partId}`,
                  points: outer.flat().map(Number),
                  holes: Array.isArray(holes)
                    ? holes.filter((h: any) => Array.isArray(h) && h.length >= 3).map((h: any) => h.flat().map(Number))
                    : [],
                  closed: true as const,
                }
              : undefined;

          return {
            id: `${bin.id || binIndex}-${partId}-${pIndex}`,
            sourceItemIndex: match?.index,
            name: itemInfo?.descricao || codigo,
            x: Number(p.x) || 0,
            y: Number(p.y) || 0,
            width: Number(itemInfo?.largura) || 0,
            height: Number(itemInfo?.comprimento) || 0,
            rotation: Number(p.rotation) || 0,
            engineRotated: Boolean(p.rotation && p.rotation % 360 !== 0),
            polygon,
            material: itemInfo?.material,
            thickness: itemInfo?.espessura != null ? Number(itemInfo.espessura) : undefined,
          };
        }
      );

      const fallbackItem =
        Array.isArray(bin.source_item_ids) && bin.source_item_ids.length > 0
          ? itensPorId.get(String(bin.source_item_ids[0]))?.item
          : undefined;
      const sheetMaterial = placements[0]?.material || fallbackItem?.material;
      const sheetThickness =
        placements[0]?.thickness ?? (fallbackItem?.espessura != null ? Number(fallbackItem.espessura) : undefined);

      return {
        id: bin.id || `sheet-${binIndex}`,
        width,
        height,
        utilization: utilization != null ? Number(utilization) : undefined,
        sourceType,
        material: sheetMaterial,
        thickness: sheetThickness,
        placements,
      };
    }

    // 2. Placements retangulares clássicos / revisão inteligente
    const rawPlacements = bin.nesting_result?.pecas_posicionadas || [];
    const placements: CanonicalNestingPlacement[] = rawPlacements.map(
      (peca: any, pecaIndex: number) => {
        // sourceItemIndex is the 'id' in the bin's placement
        const sourceItemIndex = typeof peca.id === "number" ? peca.id : parseInt(peca.id, 10);
        let name = `Peça ${peca.id}`;
        let material = undefined;
        let thickness = undefined;

        if (!isNaN(sourceItemIndex) && itens[sourceItemIndex]) {
          const itemInfo = itens[sourceItemIndex];
          name = itemInfo.descricao || name;
          material = itemInfo.material;
          thickness = itemInfo.espessura;
        }

        // Stabilize ID for React/Konva rendering
        const stableId = `${bin.id || binIndex}-${sourceItemIndex}-${pecaIndex}`;

        return {
          id: stableId,
          sourceItemIndex: isNaN(sourceItemIndex) ? undefined : sourceItemIndex,
          name,
          x: peca.x,
          y: peca.y,
          width: peca.w || 0,
          height: peca.h || 0,
          rotation: 0,
          engineRotated: Boolean(peca.rotacionado),
          // Explicitly leaving polygon undefined if absent
          polygon: peca.polygon,
          material,
          thickness,
        };
      }
    );

    // Infer sheet material/thickness from its first placement if possible (bins are homogeneous)
    const sheetMaterial = placements.length > 0 ? placements[0].material : undefined;
    const sheetThickness = placements.length > 0 ? placements[0].thickness : undefined;

    return {
      id: bin.id || `sheet-${binIndex}`,
      width,
      height,
      utilization,
      sourceType,
      material: sheetMaterial,
      thickness: sheetThickness,
      placements,
    };
  });

  return { sheets };
}
