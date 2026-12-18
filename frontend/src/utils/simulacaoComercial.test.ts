import {describe, expect, it} from "vitest";
import {contextosPrecificacao, formatoDoCenario, valorVigente} from "./simulacaoComercial";

const dados = {
  material: "AC-1020", espessura: 3, cliente: false, uf: "SP", margem: 30,
  ipi: 5, comissao: 3, linhas: [{quantidade: 2, setup: 10, operacoes: [{nome:"DOBRA",tempo:7,base:"unitario"}]}],
};
const base = {
  itens: [{id:"P1",outer:[[0,0],[100,0],[100,50],[0,50]],holes:[]}],
  gap: 5.1, rotacoes: null as number[]|null,
};
const a = {...base, indice: 0, chapa_id:"A", completo:true, chapas:[{placements:[{part_id:"P1:0",x:5.1,y:5.1,rotation:0}]}]};
const b = {...a, indice: 1, chapa_id:"B", chapas:[{placements:[{part_id:"P1:0",x:10,y:10,rotation:90}]}]};
const c = {...b, indice: 2, chapa_id:"C", completo:false, chapas:[]};
const cenarios = [a,b].map(({indice,chapa_id,chapas})=>({indice,chapa_id,chapas}));

describe("Contexto comercial ao alternar cenários",()=>{
  it("mantém a comparação dos formatos mas não o orçamento de outra chapa",()=>{
    const ka=contextosPrecificacao(dados,a,cenarios);
    const kb=contextosPrecificacao(dados,b,cenarios);
    expect(ka.comparacao).toBe(kb.comparacao);
    expect(ka.previa).not.toBe(kb.previa);
    const prev={contexto:ka.previa,valor:{fingerprint:"A",payload:{chapa_id:"A"}}};
    expect(valorVigente(prev,ka.previa)).toEqual(prev.valor);
    expect(valorVigente(prev,kb.previa)).toBeNull();
    expect(valorVigente({contexto:ka.comparacao,valor:[100,80]},kb.comparacao)).toEqual([100,80]);
  });
  it("mantém a lista comparada ao inspecionar uma solução incompleta, sem reutilizar preço",()=>{
    const ka=contextosPrecificacao(dados,a,cenarios);
    const kc=contextosPrecificacao(dados,c,cenarios);
    expect(kc.comparacao).toBe(ka.comparacao);
    expect(valorVigente({contexto:ka.previa,valor:100},kc.previa)).toBeNull();
  });
  it.each([
    ["material",{...dados,material:"INOX"}],
    ["espessura",{...dados,espessura:6}],
    ["material do cliente",{...dados,cliente:true}],
    ["margem",{...dados,margem:40}],
    ["UF",{...dados,uf:"MG"}],
    ["IPI",{...dados,ipi:10}],
    ["comissão",{...dados,comissao:5}],
    ["quantidade",{...dados,linhas:[{...dados.linhas[0],quantidade:4}]}],
    ["setup",{...dados,linhas:[{...dados.linhas[0],setup:99}]}],
    ["tempo de operação",{...dados,linhas:[{...dados.linhas[0],operacoes:[{nome:"DOBRA",tempo:90,base:"unitario"}]}]}],
    ["base do tempo",{...dados,linhas:[{...dados.linhas[0],operacoes:[{nome:"DOBRA",tempo:7,base:"lote"}]}]}],
  ])("invalida respostas anteriores após alterar %s",(_,alterado)=>{
    const k1=contextosPrecificacao(dados,a,cenarios);
    const k2=contextosPrecificacao(alterado,a,cenarios);
    expect(valorVigente({contexto:k1.previa,valor:100},k2.previa)).toBeNull();
    expect(valorVigente({contexto:k1.comparacao,valor:100},k2.comparacao)).toBeNull();
  });
  it("não reaproveita comparação com geometria, folga, rotação ou candidatos modificados",()=>{
    const k=contextosPrecificacao(dados,a,cenarios);
    for(const alterado of [{...a,gap:6}, {...a,rotacoes:[0]}, {...a,itens:[]}]) {
      expect(contextosPrecificacao(dados,alterado,cenarios).comparacao).not.toBe(k.comparacao);
    }
    expect(contextosPrecificacao(dados,a,cenarios.slice(0,1)).comparacao).not.toBe(k.comparacao);
    expect(contextosPrecificacao(dados,a,[...cenarios,{...cenarios[0],indice:2,chapa_id:"C"}]).comparacao).not.toBe(k.comparacao);
  });
  it("preserva o contexto equivalente sem depender de identidade de objetos React",()=>{
    expect(contextosPrecificacao(dados,a,cenarios)).toEqual(contextosPrecificacao(structuredClone(dados),structuredClone(a),structuredClone(cenarios)));
    expect(valorVigente(null,"qualquer")).toBeNull();
  });
  it("protege também a prévia legada de blanks retangulares",()=>{
    const k1=contextosPrecificacao(dados);
    const k2=contextosPrecificacao({...dados,margem:50});
    expect(valorVigente({contexto:k1.previa,valor:900},k2.previa)).toBeNull();
  });
});
describe("Vínculo entre formato comercial e cenário geométrico",()=>{
  const formatos=[{id:"A",largura:1000,comprimento:2000},{id:"B",largura:1000,comprimento:2000},{id:"C",largura:1500,comprimento:3000}];
  it("preserva dois IDs de cadastro distintos com as mesmas cotas",()=>{
    expect(formatoDoCenario(formatos,0,[1000,2000])?.id).toBe("A");
    expect(formatoDoCenario(formatos,1,[1000,2000])?.id).toBe("B");
    expect(formatoDoCenario(formatos,2,[1500,3000])?.id).toBe("C");
  });
  it("rejeita dimensões divergentes e índices inexistentes sem escolher outro cadastro",()=>{
    expect(formatoDoCenario(formatos,0,[1500,3000])).toBeUndefined();
    expect(formatoDoCenario(formatos,2,[3000,1500])).toBeUndefined();
    expect(formatoDoCenario(formatos,3,[1000,2000])).toBeUndefined();
  });
});
