"use client";
import {useEffect,useState,useRef} from "react";
import {api} from "@/lib/api";
import NestingViewerAdapter from "./NestingViewerAdapter";
import type {CanonicalNestingDocument} from "@/types/nestingCanonical";

type XY=[number,number];
type Contorno={filename:string;outer:XY[];holes:XY[][];largura:number;comprimento:number;area_liquida_mm2:number;tolerancia_mm:number};
type Linha=Contorno&{id:string;quantidade:number};
type Geometria={id:string;outer:XY[];holes:XY[][];bounds:[number,number,number,number];source_metadata:{codigo:string}};
type Pos={part_id:string;x:number;y:number;rotation:number};
type Cenario={formato:XY;chapas:{id:string;dimensao:XY;placements:Pos[];aproveitamento_percentual:number}[];completo:boolean;faltantes:string[];quantidade_chapas:number;area_comprada_mm2:number;aproveitamento_percentual:number};
type Resultado={resultado:{melhor_indice:number;cenarios:Cenario[];completo:boolean;criterio:string};geometrias:Geometria[]};
type Formato={id:string;largura:number;comprimento:number};
const base=process.env.NEXT_PUBLIC_API_URL||"http://localhost:8000";
async function request<T>(path:string,body:FormData|string):Promise<T>{
  const token=localStorage.getItem("token");
  if(!token)throw new Error("Sessão expirada.");
  const res=await fetch(base+"/engenharia/"+path,{method:"POST",headers:{Authorization:"Bearer "+token,...(typeof body==="string"?{"Content-Type":"application/json"}:{})},body,signal:AbortSignal.timeout(90000)});
  const data=await res.json();
  if(!res.ok)throw new Error(typeof data.detail==="string"?data.detail:"Dados inválidos.");
  return data as T;
}
export default function ImportarContornos(){
  const [linhas,setLinhas]=useState<Linha[]>([]);
  const [formatos,setFormatos]=useState<Formato[]>([]);
  const [selecionados,setSelecionados]=useState<string[]>([]);
  const [gap,setGap]=useState("5");
  const [rotacao,setRotacao]=useState("livre");
  const [mm,setMm]=useState(false),[homogeneo,setHomogeneo]=useState(false);
  const [busy,setBusy]=useState(false),[erro,setErro]=useState("");
  const [resultado,setResultado]=useState<Resultado|null>(null);
  const [cenario,setCenario]=useState(0);
  const lock=useRef(false);
  useEffect(()=>{let ativo=true;api.getMedidasChapas().then(r=>{if(ativo)setFormatos(r.map(f=>({id:String(f.id),largura:Number(f.largura),comprimento:Number(f.comprimento)})))}).catch(()=>{if(ativo)setErro("Não foi possível carregar os formatos cadastrados.")});return()=>{ativo=false}},[]);
  function invalidar(){setResultado(null)}
  async function importar(arquivos:File[]){
    if(lock.current||!arquivos.length)return;
    if(arquivos.length+linhas.length>20){setErro("Até 20 DXFs por lote de prévia.");return}
    lock.current=true;setBusy(true);setErro("");invalidar();setHomogeneo(false);
    try{
      const novas:Linha[]=[];
      for(const f of arquivos){
        if(f.size>2*1024*1024||!f.name.toLowerCase().endsWith(".dxf"))throw new Error(f.name+": envie DXF de até 2 MiB.");
        const form=new FormData();form.append("file",f);
        const c=await request<Contorno>("processar-dxf?contorno=true&confirmar_mm="+mm,form);
        novas.push({...c,id:crypto.randomUUID(),quantidade:1});
      }
      setLinhas(l=>[...l,...novas]);
    }catch(e){setErro(e instanceof Error?e.message:"Falha na leitura do DXF.")}
    finally{lock.current=false;setBusy(false)}
  }
  const qtd=linhas.reduce((s,l)=>s+l.quantidade,0);
  const vertices=linhas.reduce((s,l)=>s+l.quantidade*(l.outer.length+l.holes.reduce((n,h)=>n+h.length,0)),0);
  const valido=homogeneo&&linhas.length>0&&linhas.every(l=>Number.isInteger(l.quantidade)&&l.quantidade>0)&&qtd<=60&&vertices<=3000&&selecionados.length>0&&selecionados.length<=4&&gap.trim()!==""&&Number.isFinite(Number(gap))&&Number(gap)>=0&&Number(gap)<=100;
  async function otimizar(){
    if(!valido||lock.current)return;
    lock.current=true;setBusy(true);setErro("");invalidar();
    try{
      const fs=formatos.filter(f=>selecionados.includes(f.id)).map(f=>[f.largura,f.comprimento]);
      const r=await request<Resultado>("nesting-contorno",JSON.stringify({itens:linhas.map(l=>({id:l.id,outer:l.outer,holes:l.holes,quantidade:l.quantidade})),chapa_l:fs[0][0],chapa_c:fs[0][1],formatos:fs,gap:Number(gap)+0.1,tolerancia_mm:.05,rotacoes:rotacao==="livre"?null:rotacao==="180"?[0,180]:[0]}));
      setResultado(r);setCenario(r.resultado.melhor_indice);
    }catch(e){setErro(e instanceof Error?e.message:"Falha na otimização.")}
    finally{lock.current=false;setBusy(false)}
  }
  const c=resultado?.resultado.cenarios[cenario];
  const doc:CanonicalNestingDocument={sheets:(c?.chapas||[]).map(ch=>({id:ch.id,width:ch.dimensao[0],height:ch.dimensao[1],utilization:ch.aproveitamento_percentual,placements:ch.placements.map(p=>{
    const g=resultado!.geometrias.find(g=>g.id===p.part_id)!;
    const nome=linhas.find(l=>l.id===g.source_metadata.codigo)?.filename||g.id;
    return {id:p.part_id,name:nome,x:p.x,y:p.y,rotation:p.rotation,width:g.bounds[2]-g.bounds[0],height:g.bounds[3]-g.bounds[1],polygon:{points:g.outer.flat(),holes:g.holes.map(h=>h.flat()),closed:true}};
  })}))};
  return <section className="rounded-xl border bg-white p-4 space-y-4">
    <header><h2 className="font-semibold text-slate-900">Arranjo por contorno real</h2><p className="text-xs text-slate-500">Prévia de homologação · um DXF por peça · contornos fechados · sem baixa de estoque.</p></header>
    <fieldset disabled={busy} className="space-y-3">
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={mm} onChange={e=>setMm(e.target.checked)}/>Confirmo milímetros quando o DXF não informa unidade.</label>
      <label className="block rounded-lg border border-dashed p-3 text-sm">Adicionar desenhos DXF<input type="file" accept=".dxf" multiple className="block mt-2 max-w-full" onChange={e=>{const fs=Array.from(e.target.files||[]);e.target.value="";importar(fs)}}/></label>
      {linhas.map(l=><div key={l.id} className="flex flex-wrap gap-3 items-center border-b pb-2 text-sm"><div className="flex-1 min-w-40"><strong>{l.filename}</strong><p className="text-xs text-slate-500">{l.largura.toFixed(2)} × {l.comprimento.toFixed(2)} mm · {l.holes.length} recortes internos</p></div><label className="text-xs">Qtd.<input type="number" min="1" max="60" step="1" value={l.quantidade||""} className="block border rounded p-1 w-20" onChange={e=>{setLinhas(a=>a.map(i=>i.id===l.id?{...i,quantidade:Number(e.target.value)}:i));invalidar()}}/></label><button type="button" className="text-xs text-red-700" onClick={()=>{setLinhas(a=>a.filter(i=>i.id!==l.id));invalidar()}}>Remover</button></div>)}
      <p className="text-xs text-slate-500">{qtd} peças · {vertices} vértices expandidos (limites: 60 e 3.000).</p>
      <div><p className="text-sm font-medium">Formatos comerciais (até 4)</p><div className="flex flex-wrap gap-2 mt-2">{formatos.map(f=><label key={f.id} className="flex gap-1 rounded border px-2 py-1 text-sm"><input type="checkbox" checked={selecionados.includes(f.id)} disabled={selecionados.length>=4&&!selecionados.includes(f.id)} onChange={e=>{setSelecionados(a=>e.target.checked?[...a,f.id]:a.filter(i=>i!==f.id));invalidar()}}/>{f.largura} × {f.comprimento}</label>)}</div></div>
      <div className="grid sm:grid-cols-2 gap-3"><label className="text-sm">Folga (mm)<input className="block border rounded p-2 w-full" type="number" min="0" max="100" step=".1" value={gap} onChange={e=>{setGap(e.target.value);invalidar()}}/></label><label className="text-sm">Rotação permitida<select className="block border rounded p-2 w-full" value={rotacao} onChange={e=>{setRotacao(e.target.value);invalidar()}}><option value="livre">Livre — sem restrição de sentido</option><option value="180">0° e 180° — direção preservada</option><option value="0">Sem rotação</option></select></label></div>
      <p className="text-xs text-slate-500">Aproximação de curvas: tolerância nominal 0,05 mm; folga adicional de 0,1 mm. Confirme as restrições de fabricação.</p>
      <label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={homogeneo} onChange={e=>{setHomogeneo(e.target.checked);invalidar()}}/>Confirmo mesmo material, liga, espessura e preço/kg entre formatos e peças; contornos representam blanks para corte.</label>
      <button type="button" disabled={!valido||busy} onClick={otimizar} className="rounded-lg bg-teal-700 text-white px-4 py-2 text-sm disabled:opacity-40">{busy?"Processando…":"Comparar arranjos"}</button>
    </fieldset>
    {erro&&<p role="alert" className="text-sm text-red-700">{erro}</p>}
    {resultado&&<div className="space-y-3 border-t pt-3">
      <p className="text-sm font-medium">{resultado.resultado.completo?"Melhor cenário completo encontrado":"Nenhuma solução completa no limite de busca"}</p><p className="text-xs text-slate-500">{resultado.resultado.criterio}</p>
      <div className="flex flex-wrap gap-2">{resultado.resultado.cenarios.map((s,i)=><button type="button" key={i} onClick={()=>setCenario(i)} className={"rounded-lg border p-3 text-left text-sm "+(i===cenario?"border-teal-600 bg-teal-50":"")}><strong>{s.formato.join(" × ")} mm</strong><p>{s.quantidade_chapas} chapas · {s.aproveitamento_percentual.toFixed(1)}%</p><p>{(s.area_comprada_mm2/1e6).toFixed(3)} m² · {s.completo?"Completo":s.faltantes.length+" faltantes"}</p>{i===resultado.resultado.melhor_indice&&s.completo&&<p className="text-teal-800">Menor área comprada</p>}</button>)}</div>
      {c?.chapas.length? <NestingViewerAdapter key={cenario} nesting={[]} contornos={doc} isPreviewMode readOnly/>:null}
      {c&&!c.completo&&<p className="text-sm text-amber-800">Peças não posicionadas: {c.faltantes.length}. Não utilizar como orçamento ou arranjo final.</p>}
      <p className="text-xs text-slate-500">Prévia geométrica; ainda não libera fabricação, não gera CNC e não altera preços ou estoque.</p>
    </div>}
  </section>
}
