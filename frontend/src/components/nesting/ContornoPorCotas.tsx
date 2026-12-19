"use client";
import {useState,useRef} from "react";
import {montarContornoCotas,novasCotas,novoRecorte,type CotasRascunho,type RecorteRascunho,type RecorteTipo,type ContornoCotasPayload,type ContornoCotasResultado} from "@/utils/contornoCotas";

import {evidenciaSugestao,evidenciasCotas,podePreencherSugestao,rascunhoDaSugestao,type FonteSugestao} from "@/utils/sugestaoContorno";

const field="block w-full mt-1 rounded border border-slate-300 bg-white px-2 py-1.5 text-sm";
const cantos=["Inferior esquerdo","Inferior direito","Superior direito","Superior esquerdo"];
function Medida({label,value,onChange}:{label:string;value:string;onChange:(v:string)=>void}){
  return <label className="block text-xs text-slate-700">{label}<input className={field} inputMode="decimal" value={value} onChange={e=>onChange(e.target.value)}/></label>;
}
export default function ContornoPorCotas({onGerar,onAdicionar,onBusy,limite,sugestoes}:{onGerar:(c:ContornoCotasPayload)=>Promise<ContornoCotasResultado>;onAdicionar:(c:ContornoCotasResultado,fonte?:FonteSugestao)=>void;onBusy:(v:boolean)=>void;limite:boolean;sugestoes?:FonteSugestao[]}){
  const [c,setC]=useState(novasCotas);
  const [escolhida,setEscolhida]=useState("");
  const fonte=sugestoes?.find(f=>f.chave===escolhida);
  function selecionar(chave:string){
    const f=sugestoes?.find(s=>s.chave===chave);
    setEscolhida(chave);setPreview(null);setErro("");
    setC(f&&podePreencherSugestao(f)?rascunhoDaSugestao(f):novasCotas());
  }
  function payload(){
    if(sugestoes&&(!fonte||!podePreencherSugestao(fonte)))throw new Error("Selecione uma proposta elegível.");
    return montarContornoCotas(fonte?{...c,evidencia:evidenciaSugestao(fonte,c.evidencia)}:c);
  }
  const [preview,setPreview]=useState<ContornoCotasResultado|null>(null);
  const [erro,setErro]=useState("");
  const [busy,setBusy]=useState(false);
  const [tipo,setTipo]=useState<RecorteTipo>("circulo");
  const lock=useRef(false);
  const revisao=useRef("");
  function editar(p:Partial<CotasRascunho>){
    setC(a=>({...a,...p}));setPreview(null);setErro("");
  }
  function recorte(i:number,p:Partial<RecorteRascunho>){
    editar({recortes:c.recortes.map((r,j)=>i===j?{...r,...p}:r),conferido:false});
  }
  async function gerar(){
    if(lock.current||limite)return;
    setPreview(null);setErro("");
    try{
      const pedido=payload();
      lock.current=true;setBusy(true);onBusy(true);
      const resultado=await onGerar(pedido);
      revisao.current=JSON.stringify(pedido);
      setPreview(resultado);
    }catch(e){setErro(e instanceof Error?e.message:"Não foi possível gerar o contorno.")}
    finally{lock.current=false;setBusy(false);onBusy(false)}
  }
  function adicionar(){
    if(!preview||limite||lock.current)return;
    // Geração assíncrona e confirmação devem pertencer à mesma revisão.
    try{
      if(JSON.stringify(payload())!==revisao.current){
        setPreview(null);setErro("As cotas foram alteradas. Gere novamente.");return;
      }
      onAdicionar(preview,fonte);setPreview(null);setC(novasCotas());setEscolhida("");setErro("");
    }catch(e){setErro(e instanceof Error?e.message:"Confira os dados.")}
  }
  return <details className="rounded-lg border p-3 text-sm">
    <summary className="cursor-pointer font-medium text-slate-900">{sugestoes?"Revisar cotas sugeridas pela IA":"Criar contorno por cotas (PDF sem vetor ou sem DXF)"}</summary>
    <div className="mt-3 space-y-3">
      {sugestoes&&<div className="space-y-2">
        <label className="block text-xs">Peça da análise<select className={field} value={escolhida} onChange={e=>selecionar(e.target.value)}>
          <option value="">Selecione uma peça</option>
          {sugestoes.map(f=><option key={f.chave} value={f.chave} disabled={!podePreencherSugestao(f)}>{f.codigo} · {f.arquivo}{!podePreencherSugestao(f)?" — bloqueada":""}</option>)}
        </select></label>
        {sugestoes.filter(f=>!podePreencherSugestao(f)).map(f=><p key={f.chave} className="text-xs text-amber-800">{f.codigo}: {f.sugestao.motivos_bloqueio.join(" ")||"Fonte ou geometria insuficiente."}</p>)}
        {fonte&&<>
          <p className="text-xs text-slate-700">{fonte.arquivo} · p. {fonte.sugestao.pagina} · rev. {fonte.revisao??"?"} · {fonte.material??"Material pendente"} · {fonte.espessura_mm??"?"} mm</p>
          <p className="text-xs text-amber-800">Valores sugeridos não são medições verificadas. Campos vazios exigem cotas; confira todos os recortes e o desenho original.</p>
          {fonte.sugestao.avaliacao_recortes==="incertos"&&<p className="text-xs text-amber-800">Presença ou quantidade de recortes incerta; inspecione a vista antes de confirmar.</p>}
          {fonte.sugestao.pendencias.map((p,i)=><p key={i} className="text-xs text-amber-800">{p}</p>)}
          <details className="text-xs text-slate-600"><summary>Ver evidência de cada cota</summary>
            <p className="mt-1">{fonte.sugestao.evidencia_vista}</p>
            {evidenciasCotas(fonte.sugestao).map(({nome,cota})=><p className="border-t py-1" key={nome}><strong>{nome}:</strong> {cota?cota.valor+" · "+cota.evidencia:"não identificada"}</p>)}
          </details>
        </>}
      </div>}
      {(!sugestoes||fonte)&&<>
      <p className="text-xs text-slate-600">Use as cotas do blank planificado confirmado. Origem no canto inferior esquerdo; X horizontal, Y vertical. Todos os valores em mm. Não use dimensões finais de uma peça dobrada.</p>
      <label className="block text-xs">Referência da peça<input className={field} maxLength={120} readOnly={!!fonte} value={c.referencia} onChange={e=>editar({referencia:e.target.value,blank:false,conferido:false})}/></label>
      <label className="block text-xs">{fonte?"Complemento de evidência / revisão das cotas":"Evidência — desenho, página, revisão ou planificação conferida"}<input className={field} maxLength={500} value={c.evidencia} onChange={e=>editar({evidencia:e.target.value,blank:false,conferido:false})}/></label>
      <div className="grid grid-cols-2 gap-2">
        <Medida label="Largura X (mm)" value={c.largura} onChange={largura=>editar({largura,blank:false,conferido:false})}/>
        <Medida label="Comprimento Y (mm)" value={c.comprimento} onChange={comprimento=>editar({comprimento,blank:false,conferido:false})}/>
      </div>
      <div className="space-y-2"><div className="flex flex-wrap justify-between gap-2"><p className="text-xs font-medium">Raios dos cantos (0 para canto reto)</p><button type="button" className="text-xs text-teal-800 underline" onClick={()=>editar({raios:["0","0","0","0"],blank:false,conferido:false})}>Quatro cantos retos</button></div>
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">{cantos.map((nome,i)=><Medida key={nome} label={nome} value={c.raios[i]} onChange={v=>editar({raios:c.raios.map((r,j)=>i===j?v:r) as CotasRascunho["raios"],blank:false,conferido:false})}/>)}</div></div>
      <div className="space-y-2 rounded-lg border p-3">
        <div className="flex flex-wrap gap-2 items-center"><p className="font-medium flex-1">Recortes internos ({c.recortes.length}/30)</p>
        <select className="border rounded p-1 text-xs bg-white" aria-label="Tipo de recorte" value={tipo} onChange={e=>setTipo(e.target.value as RecorteTipo)}><option value="circulo">Furo circular</option><option value="retangulo">Recorte retangular</option><option value="oblongo">Oblongo</option></select>
        <button type="button" className="rounded border px-2 py-1 text-xs" disabled={c.recortes.length>=30} onClick={()=>editar({recortes:[...c.recortes,novoRecorte(tipo)],conferido:false})}>Adicionar recorte</button></div>
        {c.recortes.map((r,i)=><div key={i} className="bg-slate-50 p-2 rounded space-y-2">
          <div className="flex justify-between gap-2"><span className="text-xs font-medium">Recorte {i+1} · {r.tipo}</span><button type="button" className="text-xs text-red-700" onClick={()=>editar({recortes:c.recortes.filter((_,j)=>j!==i),conferido:false})}>Remover recorte</button></div>
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
            <Medida label="Centro X (mm)" value={r.x} onChange={x=>recorte(i,{x})}/>
            <Medida label="Centro Y (mm)" value={r.y} onChange={y=>recorte(i,{y})}/>
            <Medida label={r.tipo==="circulo"?"Diâmetro (mm)":"Largura (mm)"} value={r.largura} onChange={largura=>recorte(i,{largura})}/>
            {r.tipo!=="circulo"&&<>
              <Medida label={r.tipo==="oblongo"?"Comprimento total (mm)":"Altura (mm)"} value={r.altura} onChange={altura=>recorte(i,{altura})}/>
              {r.tipo==="retangulo"&&<Medida label="Raio dos 4 cantos (mm)" value={r.raio} onChange={raio=>recorte(i,{raio})}/>}
              <Medida label="Ângulo anti-horário (°)" value={r.angulo} onChange={angulo=>recorte(i,{angulo})}/>
            </>}
          </div>
          {r.tipo==="oblongo"&&<p className="text-xs text-slate-600">0° = eixo maior horizontal.</p>}
        </div>)}
        {!c.recortes.length&&<p className="text-xs text-slate-500">Nenhum recorte informado. Confirme abaixo se a peça realmente não possui recortes.</p>}
      </div>
      <label className="flex gap-2 items-start text-xs"><input type="checkbox" checked={c.blank} onChange={e=>editar({blank:e.target.checked})}/>Confirmei o blank planificado, inclusive os raios externos.</label>
      <label className="flex gap-2 items-start text-xs"><input type="checkbox" checked={c.conferido} onChange={e=>editar({conferido:e.target.checked})}/>Conferi todos os recortes, suas dimensões e posições (ou a ausência deles).</label>
      <button type="button" disabled={busy||limite} className="rounded bg-slate-800 text-white px-3 py-2 text-xs disabled:opacity-50" onClick={gerar}>{busy?"Gerando…":"Gerar prévia por cotas"}</button>
      {limite&&<p className="text-xs text-amber-800">Limite de 20 referências no lote.</p>}
      {erro&&<p role="alert" className="text-xs text-red-700">{erro}</p>}
      {preview&&<div className="rounded-lg border p-3 space-y-3">
        <svg role="img" aria-label="Prévia do blank por cotas" viewBox={`0 0 ${preview.largura} ${preview.comprimento}`} className="w-full h-48 bg-slate-50">
          <path transform={`translate(0 ${preview.comprimento}) scale(1 -1)`} d={[preview.outer,...preview.holes].map(r=>"M "+r.map(p=>p.join(" ")).join(" L ")+" Z").join(" ")} fill="#99d6cf" fillRule="evenodd" stroke="#0f766e" strokeWidth="1" vectorEffect="non-scaling-stroke"/>
        </svg>
        <p className="text-xs tabular-nums">{preview.largura.toFixed(2)} × {preview.comprimento.toFixed(2)} mm · Área líquida {preview.area_liquida_mm2.toFixed(2)} mm² · Perímetro {preview.perimetro.toFixed(2)} mm · {preview.num_entradas} entradas</p>
        <p className="text-xs text-amber-800">Curvas aproximadas com tolerância geométrica de 0,05 mm. Prévia para orçamento, não liberação de fabricação.</p>
        <button type="button" disabled={limite} className="rounded bg-teal-700 text-white px-3 py-2 text-sm disabled:opacity-50" onClick={adicionar}>Conferir prévia e adicionar ao arranjo</button>
      </div>}
      </>}
    </div>
  </details>;
}
