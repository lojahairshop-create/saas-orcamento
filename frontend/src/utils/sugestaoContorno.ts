import {novasCotas,novoRecorte,type CotasRascunho,type RecorteTipo} from "./contornoCotas";

type Cota = {valor:number;evidencia:string}|null;
type Recorte = {tipo:RecorteTipo|"outro"|"indeterminado";evidencia:string;x_mm:Cota;y_mm:Cota;largura_mm:Cota;altura_mm:Cota;raio_mm:Cota;angulo_graus:Cota};
export type SugestaoContorno = {
  vista:"plana"|"desenvolvimento"|"indeterminada";pagina:number|null;evidencia_vista:string;
  formato_externo:"retangular"|"retangular_arredondado"|"outro"|"indeterminado";
  largura_mm:Cota;comprimento_mm:Cota;raio_inferior_esquerdo:Cota;raio_inferior_direito:Cota;raio_superior_direito:Cota;raio_superior_esquerdo:Cota;
  recortes:Recorte[];avaliacao_recortes:"indicados"|"nenhum_indicado"|"incertos"|"nao_suportados";
  pendencias:string[];elegivel:boolean;motivos_bloqueio:string[];arquivo_sha256:string|null;
};
type SugestaoOperacao = {nome:string;evidencia:string;tempo_min:number|null;base:"unitario"|"lote"|null;justificativa:string};
export type FonteSugestao = {
  chave:string;codigo:string;arquivo:string;revisao:string|null;quantidade:number|null;
  material:string|null;espessura_mm:number|null;descricao:string|null;roteiro:SugestaoOperacao[];
  sugestao:SugestaoContorno;pendenciasComerciais:string[];
};
type Item = {
  codigo:string;arquivo:string|null;quantidade:number|null;status:string;pendencias:string[];
  conferencia_divergencias?:unknown;revisao_planificacao?:unknown;
  desenho:{revisao:string|null;material:string|null;espessura_mm:number|null;descricao?:string|null;roteiro?:SugestaoOperacao[];sugestao_contorno?:SugestaoContorno|null}|null;
};
export function fontesSugestao(itens:Item[],pendenciasGerais:string[]):FonteSugestao[]{
  return itens.flatMap((i,idx)=>{
    const d=i.desenho,s=d?.sugestao_contorno;
    if(!s||!d||!i.arquivo)return [];
    const problemas=[...pendenciasGerais,...i.pendencias];
    if(i.conferencia_divergencias)problemas.push("Registro de divergência requer conferência no fluxo comercial do agente.");
    if(i.revisao_planificacao)problemas.push("A planificação revisada substitui a extração original; confira se a proposta de cotas ainda se aplica.");
    if(!["revisar_extracao","quantidade_pendente"].includes(i.status))problemas.push("Item com pendência técnica.");
    if(!d.material?.trim()||!d.espessura_mm||d.espessura_mm<=0)problemas.push("Material ou espessura não confirmados.");
    // Não carregar uma proposta de uma revisão de planificação anterior.
    const sugestao=i.revisao_planificacao?{...s,elegivel:false,motivos_bloqueio:[...s.motivos_bloqueio,"Planificação alterada: a proposta pertence à vista original."]}:s;
    return [{chave:String(idx),codigo:i.codigo,arquivo:i.arquivo,revisao:d.revisao,quantidade:i.quantidade,
      material:d.material,espessura_mm:d.espessura_mm,descricao:d.descricao??null,roteiro:d.roteiro??[],
      sugestao,pendenciasComerciais:[...new Set(problemas)]}];
  });
}
export function podePreencherSugestao(f:FonteSugestao){
  const s=f.sugestao;
  return s.elegivel===true&&!!s.pagina&&s.pagina>0&&!!s.evidencia_vista.trim()
    &&/^[a-f0-9]{64}$/.test(s.arquivo_sha256??"")&&!!f.codigo.trim()&&f.codigo.length<=100
    &&["retangular","retangular_arredondado"].includes(s.formato_externo)&&s.avaliacao_recortes!=="nao_suportados"&&s.recortes.length<=30
    &&s.recortes.every(r=>["circulo","retangulo","oblongo"].includes(r.tipo));
}
const valor=(c:Cota,min=0,max=20000)=>c&&c.evidencia.trim()&&Number.isFinite(c.valor)&&c.valor>=min&&c.valor<=max?String(c.valor):"";
export function rascunhoDaSugestao(f:FonteSugestao):CotasRascunho{
  if(!podePreencherSugestao(f))throw new Error("Proposta não elegível para reconstrução por cotas.");
  const s=f.sugestao;
  return {...novasCotas(),referencia:f.codigo,evidencia:s.evidencia_vista.slice(0,Math.min(150,500-evidenciaSugestao(f,"").length)),
    largura:valor(s.largura_mm,.01),comprimento:valor(s.comprimento_mm,.01),
    raios:[valor(s.raio_inferior_esquerdo),valor(s.raio_inferior_direito),valor(s.raio_superior_direito),valor(s.raio_superior_esquerdo)],
    recortes:s.recortes.map(r=>({...novoRecorte(r.tipo as RecorteTipo),
      x:valor(r.x_mm),y:valor(r.y_mm),largura:valor(r.largura_mm,.01),
      altura:r.tipo==="circulo"?"":valor(r.altura_mm,.01),
      raio:r.tipo==="retangulo"?valor(r.raio_mm):"",
      angulo:r.tipo==="circulo"?"":valor(r.angulo_graus,0,359.9999999)}))};
}
export function evidenciaSugestao(f:FonteSugestao,complemento:string):string{
  // Prefixo não editável; não promete que o provedor leu corretamente o PDF.
  const s=f.sugestao;
  const prefixo=`PDF: ${f.arquivo.slice(0,180)} · p. ${s.pagina} · rev. ${(f.revisao??"não identificada").slice(0,80)} · SHA-256 ${s.arquivo_sha256} · sugestão IA conferida pelo operador. `;
  const evidencia=prefixo+complemento.trim();
  if(evidencia.length>500)throw new Error("Reduza o complemento de evidência para preservar a referência completa do PDF.");
  return evidencia;
}
export function evidenciasCotas(s:SugestaoContorno):{nome:string;cota:Cota}[]{
  const campos:[string,Cota][]=[
    ["Largura X",s.largura_mm],["Comprimento Y",s.comprimento_mm],
    ["Raio inferior esquerdo",s.raio_inferior_esquerdo],["Raio inferior direito",s.raio_inferior_direito],
    ["Raio superior direito",s.raio_superior_direito],["Raio superior esquerdo",s.raio_superior_esquerdo]
  ];
  s.recortes.forEach((r,i)=>{
    const nome=`Recorte ${i+1} (${r.tipo})`;
    campos.push([nome+" · centro X",r.x_mm],[nome+" · centro Y",r.y_mm],[nome+(r.tipo==="circulo"?" · diâmetro":" · largura"),r.largura_mm]);
    if(r.tipo!=="circulo")campos.push([nome+(r.tipo==="oblongo"?" · comprimento total":" · altura"),r.altura_mm],[nome+" · ângulo",r.angulo_graus]);
    if(r.tipo==="retangulo")campos.push([nome+" · raio",r.raio_mm]);
  });
  return campos.map(([nome,cota])=>({nome,cota}));
}
