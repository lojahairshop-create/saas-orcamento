import type { Orcamento } from "@/types";
export function alteracoesOrcamento(original:Orcamento, atual:Orcamento):Record<string,unknown>{
  const payload:Record<string,unknown>={};
  for(const campo of ['numero','condicao_pagamento','prazo_entrega','frete','validade','observacoes'] as const)
    if(atual[campo]!==original[campo])payload[campo]=atual[campo];
  if(JSON.stringify(atual.itens)!==JSON.stringify(original.itens))payload.itens=atual.itens;
  if(Object.keys(payload).length && original.updated_at)payload.versao=original.updated_at;
  return payload;
}

const camposMP=['quantidade','material','tipo_material','espessura','largura','comprimento','beneficiamento','origem_material','preco_kg'] as const;
export function baseMateriaPrima(item:Orcamento['itens'][number]):Record<string,unknown>{
  return Object.fromEntries(camposMP.map(c=>[c,item[c]??null]));
}
export function mudouMateriaPrima(a:Orcamento['itens'][number],b:Orcamento['itens'][number]){
  return JSON.stringify(baseMateriaPrima(a))!==JSON.stringify(baseMateriaPrima(b));
}
