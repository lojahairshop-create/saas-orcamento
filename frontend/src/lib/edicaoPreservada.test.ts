import {describe,it,expect} from 'vitest';
import {alteracoesOrcamento} from './edicaoPreservada';
import type {Orcamento} from '@/types';
const original={id:'SYN',numero:'SYN-1',condicao_pagamento:'28DDL',itens:[{descricao:'Peça',quantidade:2,margem_lucro:0,chapa_l:0,custo_mp:50,preco_total:123.45,operacoes:[{nome:'SOLDAGEM TIG',tempo_min:3,custo_hora:125},{nome:'POLIMENTO',tempo_min:4,custo_hora:98}],source_metadata:{modo_calculo:'chat_ff_caldeiraria',componentes_mp:[{especificacao:'Tubo',custo_lote:50}],pedido_linear:{itens:['SYN']}}}]} as unknown as Orcamento;
describe('Edição sem perda da composição',()=>{
  it('sem alterações não envia atualização ou recálculo',()=>expect(alteracoesOrcamento(original,structuredClone(original))).toEqual({}));
  it('editar pagamento não reenviar itens',()=>expect(alteracoesOrcamento(original,{...original,condicao_pagamento:'30DDL'})).toEqual({condicao_pagamento:'30DDL'}));
  it('alterar descrição conserva operações, custos, zeros e fontes',()=>{const novo=structuredClone(original);novo.itens[0].descricao='Nome corrigido';const p=alteracoesOrcamento(original,novo);expect(p.itens).toEqual([{...original.itens[0],descricao:'Nome corrigido'}]);expect(original.itens[0].descricao).toBe('Peça');});
});

describe('Proteção contra sobrescrita',()=>{
  it('envia a versão aberta junto às alterações',()=>{
    const base={...original,updated_at:'2026-01-01T12:00:00Z'};
    expect(alteracoesOrcamento(base,{...base,frete:'CIF'})).toEqual({frete:'CIF',versao:base.updated_at});
  });
  it('não cria atualização só por existir uma versão',()=>{
    const base={...original,updated_at:'2026-01-01T12:00:00Z'};
    expect(alteracoesOrcamento(base,structuredClone(base))).toEqual({});
  });
});
