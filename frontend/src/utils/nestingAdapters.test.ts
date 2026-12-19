import { describe, it, expect } from "vitest";
import { adaptBudgetNesting } from './nestingAdapters';

describe('nestingAdapters', () => {
  it('1 e 7. nesting vazio e orcamento legado', () => {
    expect(adaptBudgetNesting([], [])).toEqual({ sheets: [] });
    expect(adaptBudgetNesting(null as any, [])).toEqual({ sheets: [] });
    expect(adaptBudgetNesting(undefined as any, [])).toEqual({ sheets: [] });
  });

  it('2. um bin / uma peça', () => {
    const nestingJson = [{
      tipo: 'chapa_nova',
      id: 'bin_1',
      dimensao: [3000, 1500],
      nesting_result: {
        aproveitamento_percentual: 50,
        pecas_posicionadas: [{ id: 0, x: 10, y: 10, w: 100, h: 200, rotacionado: false }]
      }
    }];
    const itens = [{ descricao: 'Peca 1', material: 'Aço', espessura: 2 }];

    const result = adaptBudgetNesting(nestingJson, itens);
    expect(result.sheets.length).toBe(1);
    const sheet = result.sheets[0];
    expect(sheet.width).toBe(3000);
    expect(sheet.height).toBe(1500);
    expect(sheet.utilization).toBe(50);
    expect(sheet.material).toBe('Aço');
    expect(sheet.thickness).toBe(2);
    
    expect(sheet.placements.length).toBe(1);
    const placement = sheet.placements[0];
    expect(placement.id).toBe('bin_1-0-0');
    expect(placement.name).toBe('Peca 1');
    expect(placement.x).toBe(10);
    expect(placement.width).toBe(100);
    expect(placement.rotation).toBe(0);
  });

  it('3. vários bins', () => {
    const nestingJson = [
      { id: 'b1', dimensao: [1, 1], nesting_result: { pecas_posicionadas: [] } },
      { id: 'b2', dimensao: [2, 2], nesting_result: { pecas_posicionadas: [] } }
    ];
    const result = adaptBudgetNesting(nestingJson, []);
    expect(result.sheets.length).toBe(2);
  });

  it('4. peça rotacionada', () => {
    const nestingJson = [{
      nesting_result: {
        pecas_posicionadas: [{ id: 0, rotacionado: true }]
      }
    }];
    const result = adaptBudgetNesting(nestingJson, []);
    expect(result.sheets[0].placements[0].rotation).toBe(0);
    expect(result.sheets[0].placements[0].engineRotated).toBe(true);
  });

  it('5. sourceItemIndex válido', () => {
    const nestingJson = [{ nesting_result: { pecas_posicionadas: [{ id: '1' }] } }];
    const itens = [null, { material: 'Inox' }];
    const result = adaptBudgetNesting(nestingJson, itens);
    expect(result.sheets[0].placements[0].sourceItemIndex).toBe(1);
    expect(result.sheets[0].placements[0].material).toBe('Inox');
  });

  it('6. sourceItemIndex inválido', () => {
    const nestingJson = [{ nesting_result: { pecas_posicionadas: [{ id: 'invalido' }] } }];
    const result = adaptBudgetNesting(nestingJson, []);
    expect(result.sheets[0].placements[0].sourceItemIndex).toBeUndefined();
    expect(result.sheets[0].placements[0].name).toBe('Peça invalido');
  });

  it('8 e 9. bin sem aproveitamento e dimensões válidas', () => {
    const nestingJson = [{ dimensao: [2000, 1000] }]; // No nesting_result
    const result = adaptBudgetNesting(nestingJson, []);
    expect(result.sheets[0].utilization).toBeUndefined();
    expect(result.sheets[0].width).toBe(2000);
    expect(result.sheets[0].height).toBe(1000);
    expect(result.sheets[0].placements).toEqual([]);
  });

  it('10. ausência de polygon', () => {
    const nestingJson = [{ nesting_result: { pecas_posicionadas: [{ id: 0 }] } }];
    const result = adaptBudgetNesting(nestingJson, []);
    expect(result.sheets[0].placements[0].polygon).toBeUndefined();
  });

  it('não muta parâmetros originais', () => {
    const nestingJson = [{ id: 'b1', dimensao: [1000, 1000], nesting_result: { pecas_posicionadas: [{ id: 0 }] } }];
    const itens = [{ material: 'Ouro' }];
    const cloneNesting = JSON.parse(JSON.stringify(nestingJson));
    const cloneItens = JSON.parse(JSON.stringify(itens));

    adaptBudgetNesting(nestingJson, itens);

    expect(nestingJson).toEqual(cloneNesting);
    expect(itens).toEqual(cloneItens);
  });

  it('11. adapta contorno_inteligente com polígonos reais, furos, rotação e origem de estoque', () => {
    const nestingJson = [{
      id: 'chapa-1',
      modo_cobranca: 'contorno_inteligente',
      dimensao: [1000, 1200],
      origem: 'estoque',
      tipo_registro: 'inteira',
      aproveitamento_percentual: 16.8,
      source_item_ids: ['it-1', 'it-2'],
      placements: [
        { part_id: 'MOLDURA_0', x: 5.1, y: 5.1, rotation: 0 },
        { part_id: 'INSERTO_L_0', x: 520, y: 10, rotation: 180 },
      ],
    }];
    const itens = [
      {
        id: 'it-1',
        descricao: 'MOLDURA - moldura.dxf',
        material: 'INOX',
        espessura: 2,
        largura: 500,
        comprimento: 400,
        source_metadata: {
          codigo: 'MOLDURA',
          outer: [[0, 0], [500, 0], [500, 400], [0, 400]],
          holes: [[[90, 90], [410, 90], [410, 310], [90, 310]]],
        },
      },
      {
        id: 'it-2',
        descricao: 'INSERTO_L - inserto.dxf',
        material: 'INOX',
        espessura: 2,
        largura: 160,
        comprimento: 100,
        source_metadata: {
          codigo: 'INSERTO_L',
          outer: [[0, 0], [160, 0], [160, 45], [55, 45], [55, 100], [0, 100]],
          holes: [],
        },
      },
    ];

    const doc = adaptBudgetNesting(nestingJson, itens);
    expect(doc.sheets).toHaveLength(1);
    const sheet = doc.sheets[0];
    expect(sheet.width).toBe(1000);
    expect(sheet.height).toBe(1200);
    expect(sheet.utilization).toBe(16.8);
    expect(sheet.sourceType).toBe('inteira');
    expect(sheet.material).toBe('INOX');
    expect(sheet.thickness).toBe(2);
    expect(sheet.placements).toHaveLength(2);
    expect(sheet.placements[0].name).toBe('MOLDURA - moldura.dxf');
    expect(sheet.placements[0].polygon?.points).toEqual([0, 0, 500, 0, 500, 400, 0, 400]);
    expect(sheet.placements[0].polygon?.holes).toEqual([[90, 90, 410, 90, 410, 310, 90, 310]]);
    expect(sheet.placements[1].rotation).toBe(180);
    expect(sheet.placements[1].engineRotated).toBe(true);
  });
});
