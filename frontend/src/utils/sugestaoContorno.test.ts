import {describe,it,expect} from "vitest";
import {fontesSugestao,podePreencherSugestao,rascunhoDaSugestao,evidenciaSugestao,evidenciasCotas,type FonteSugestao,type SugestaoContorno} from "./sugestaoContorno";
import {montarContornoCotas} from "./contornoCotas";
const c=(valor:number,evidencia="p. 1 cota")=>({valor,evidencia});
function sugestao():SugestaoContorno{return {
  vista:"plana",pagina:1,evidencia_vista:"Vista plana p. 1",formato_externo:"retangular_arredondado",
  largura_mm:c(100),comprimento_mm:c(80),raio_inferior_esquerdo:c(0),raio_inferior_direito:c(0),
  raio_superior_direito:c(3),raio_superior_esquerdo:null,recortes:[{tipo:"circulo",evidencia:"Ø10",x_mm:c(20),y_mm:null,largura_mm:c(10),altura_mm:null,raio_mm:null,angulo_graus:null}],
  avaliacao_recortes:"indicados",pendencias:[],elegivel:true,motivos_bloqueio:[],arquivo_sha256:"a".repeat(64)
};}
const fonte=():FonteSugestao=>({chave:"0",codigo:"TESTE",arquivo:"teste.pdf",revisao:"A",quantidade:null,
  material:"INOX A 304",espessura_mm:3,descricao:null,roteiro:[],sugestao:sugestao(),pendenciasComerciais:[]});
describe("Sugestão de cotas do PDF",()=>{
  it("preenche somente cotas evidenciadas, não confirma blank nem recortes",()=>{
    const r=rascunhoDaSugestao(fonte());
    expect(r.largura).toBe("100");expect(r.raios).toEqual(["0","0","3",""]);
    expect(r.recortes[0]).toMatchObject({x:"20",y:"",largura:"10"});
    expect(r.blank).toBe(false);expect(r.conferido).toBe(false);
    expect(()=>montarContornoCotas(r)).toThrow("Confirme");
    expect(()=>montarContornoCotas({...r,blank:true,conferido:true})).toThrow("raio");
  });
  it("zero sem evidência fica vazio",()=>{
    const f=fonte();f.sugestao.raio_inferior_esquerdo=c(0," ");
    expect(rascunhoDaSugestao(f).raios[0]).toBe("");
  });
  it("bloqueia candidato inelegível, sem hash ou não suportado",()=>{
    const f=fonte();f.sugestao.arquivo_sha256=null;expect(podePreencherSugestao(f)).toBe(false);
    f.sugestao=sugestao();f.sugestao.elegivel=false;expect(()=>rascunhoDaSugestao(f)).toThrow();
    f.sugestao=sugestao();f.sugestao.recortes[0].tipo="outro";expect(podePreencherSugestao(f)).toBe(false);
  });
  it("preserva fonte imutável no contrato de cotas confirmado",()=>{
    const f=fonte();const r=rascunhoDaSugestao(f);
    r.raios[3]="3";r.recortes[0].y="25";r.blank=true;r.conferido=true;
    const p=montarContornoCotas({...r,evidencia:evidenciaSugestao(f,r.evidencia)});
    expect(p.evidencia).toContain("teste.pdf · p. 1 · rev. A");
    expect(p.evidencia).toContain("a".repeat(64));
    expect(p.recortes[0]).toMatchObject({x_mm:20,y_mm:25,diametro_mm:10});
    expect(evidenciasCotas(f.sugestao).find(e=>e.nome.includes("centro Y"))?.cota).toBeNull();
  });
  it("mantém a quantidade pendente e não libera preço com divergência ou revisão",()=>{
    const base={codigo:"TESTE",arquivo:"teste.pdf",quantidade:null,status:"quantidade_pendente",pendencias:[] as string[],
      desenho:{material:"INOX A 304",espessura_mm:3,revisao:"A",sugestao_contorno:sugestao()}};
    expect(fontesSugestao([base],[])[0].quantidade).toBeNull();
    expect(fontesSugestao([base],[])[0].pendenciasComerciais).toEqual([]);
    expect(fontesSugestao([{...base,conferencia_divergencias:{confirmado:true}}],[])[0].pendenciasComerciais.length).toBeGreaterThan(0);
    expect(fontesSugestao([{...base,revisao_planificacao:{}}],[])[0].sugestao.elegivel).toBe(false);
    expect(fontesSugestao([{...base,pendencias:["Material divergente"]}],[])[0].pendenciasComerciais).toContain("Material divergente");
  });
});
