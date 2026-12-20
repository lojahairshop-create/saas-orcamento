export type RecorteTipo = "circulo" | "retangulo" | "oblongo";
export type RecorteCotas =
  | {tipo:"circulo";x_mm:number;y_mm:number;diametro_mm:number}
  | {tipo:"retangulo";x_mm:number;y_mm:number;largura_mm:number;altura_mm:number;raio_mm:number;angulo_graus:number}
  | {tipo:"oblongo";x_mm:number;y_mm:number;comprimento_total_mm:number;largura_mm:number;angulo_graus:number};
export type ContornoCotasPayload = {
  referencia:string;evidencia:string;confirmar_blank:true;confirmar_recortes:true;
  largura_mm:number;comprimento_mm:number;raios_cantos_mm:[number,number,number,number];
  recortes:RecorteCotas[];
};
export type ContornoCotasResultado = {
  filename:string;outer:[number,number][];holes:[number,number][][];largura:number;comprimento:number;
  area_liquida_mm2:number;perimetro:number;num_entradas:number;tolerancia_mm:number;
  origem:"cotas_confirmadas";cotas_confirmadas:ContornoCotasPayload;liberado_para_fabricacao:false;
};
export type RecorteRascunho = {tipo:RecorteTipo;x:string;y:string;largura:string;altura:string;raio:string;angulo:string};
export type CotasRascunho = {
  referencia:string;evidencia:string;largura:string;comprimento:string;raios:[string,string,string,string];
  recortes:RecorteRascunho[];blank:boolean;conferido:boolean;
};
export const novoRecorte = (tipo:RecorteTipo):RecorteRascunho => ({tipo,x:"",y:"",largura:"",altura:"",raio:"",angulo:""});
export const novasCotas = ():CotasRascunho => ({referencia:"",evidencia:"",largura:"",comprimento:"",raios:["","","",""],recortes:[],blank:false,conferido:false});

function numero(s:string,nome:string,min=0,max=20000){
  const t=s.trim().replace(",",".");
  if(!/^\d+(?:\.\d+)?$/.test(t))throw new Error("Informe "+nome+".");
  const n=Number(t);
  if(!Number.isFinite(n)||n<min||n>max)throw new Error(nome+" fora dos limites.");
  return n;
}
export function montarContornoCotas(c:CotasRascunho):ContornoCotasPayload {
  if(!c.referencia.trim()||!c.evidencia.trim())throw new Error("Informe a referência e a evidência das cotas.");
  if(!c.blank||!c.conferido)throw new Error("Confirme as dimensões planificadas e todos os recortes.");
  if(c.recortes.length>30)throw new Error("Limite de 30 recortes.");
  const w=numero(c.largura,"largura do blank",.01),h=numero(c.comprimento,"comprimento do blank",.01);
  const raios=c.raios.map((r,i)=>numero(r,"raio do canto "+(i+1))) as ContornoCotasPayload["raios_cantos_mm"];
  const [a,b,d,e]=raios;
  if(a+b>w||d+e>w||a+e>h||b+d>h)throw new Error("Os raios adjacentes excedem os lados do blank.");
  const recortes=c.recortes.map((r,i):RecorteCotas=>{
    const n=(v:string,label:string,min=0,max=20000)=>numero(v,"recorte "+(i+1)+" — "+label,min,max);
    const centro={x_mm:n(r.x,"centro X"),y_mm:n(r.y,"centro Y")};
    if(r.tipo==="circulo")return {tipo:r.tipo,...centro,diametro_mm:n(r.largura,"diâmetro",.01)};
    const largura=n(r.largura,"largura",.01),altura=n(r.altura,r.tipo==="oblongo"?"comprimento total":"altura",.01);
    const angulo=n(r.angulo,"ângulo",0,360);
    if(angulo===360)throw new Error("Informe um ângulo menor que 360°.");
    if(r.tipo==="oblongo"){
      if(altura<=largura)throw new Error("O comprimento total do oblongo deve superar a largura.");
      return {tipo:r.tipo,...centro,largura_mm:largura,comprimento_total_mm:altura,angulo_graus:angulo};
    }
    const raio=n(r.raio,"raio dos cantos");
    if(2*raio>Math.min(largura,altura))throw new Error("Raio do recorte excede suas dimensões.");
    return {tipo:r.tipo,...centro,largura_mm:largura,altura_mm:altura,raio_mm:raio,angulo_graus:angulo};
  });
  return {referencia:c.referencia.trim(),evidencia:c.evidencia.trim(),confirmar_blank:true,confirmar_recortes:true,largura_mm:w,comprimento_mm:h,raios_cantos_mm:raios,recortes};
}
