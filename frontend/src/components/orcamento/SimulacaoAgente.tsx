"use client";
import {useEffect,useState,useRef} from "react";

type Item={codigo:string;quantidade:number|null;status:string;desenho:{material:string|null;espessura_mm:number|null;largura_mm:number|null;comprimento_mm:number|null;descricao?:string|null}|null};
type Material={id:string;nome:string;tipo:string;preco_kg:number;densidade:number};
type Chapa={id:string;descricao:string;largura:number;comprimento:number};
type Catalogo={materiais:Material[];chapas:Chapa[]};
type Linha={material_id:string;chapa_id:string;perimetro:string;entradas:string;setup:string;cliente:boolean};
type Resultado={completo:boolean;total_custo_mp?:number;total_fabricacao?:number;total_preco?:number;total_nf?:number;bins_utilizados?:{analise_cobranca?:{decisao:string;percentual_cobrado:number;custo_mp_chapa:number;motivo:string}}[]};
const base=process.env.NEXT_PUBLIC_API_URL||"http://localhost:8000";
const norm=(s:string)=>s.normalize("NFD").replace(/[\u0300-\u036f]/g,"").trim().toUpperCase();
const candidatos=(i:Item,c:Catalogo)=>c.materiais.filter(m=>[norm(m.tipo),norm(m.nome+" "+m.tipo)].includes(norm(i.desenho?.material||"")));
const brl=(n:number)=>n.toLocaleString("pt-BR",{style:"currency",currency:"BRL"});
const field="block w-full mt-1 rounded-lg border border-slate-300 bg-white p-2 text-sm";

async function req<T>(path:string,body?:unknown):Promise<T>{
  const token=localStorage.getItem("token");
  if(!token)throw new Error("Sessão expirada.");
  const res=await fetch(base+"/agente-ia/"+path,{method:body?"POST":"GET",headers:{Authorization:"Bearer "+token,...(body?{"Content-Type":"application/json"}:{})},...(body?{body:JSON.stringify(body)}:{}),signal:AbortSignal.timeout(120000),cache:"no-store"});
  const data=await res.json();
  if(!res.ok)throw new Error(typeof data.detail==="string"?data.detail:"Confira os dados informados.");
  return data as T;
}
export default function SimulacaoAgente({itens}:{itens:Item[]}){
  const [cat,setCat]=useState<Catalogo|null>(null);
  const [linhas,setLinhas]=useState<Linha[]>([]);
  const [estado,setEstado]=useState("SP");
  const [margem,setMargem]=useState(""),[ipi,setIpi]=useState(""),[comissao,setComissao]=useState("");
  const [confirmado,setConfirmado]=useState(false);
  const [busy,setBusy]=useState(false),[erro,setErro]=useState("");
  const [resultado,setResultado]=useState<Resultado|null>(null);
  const lock=useRef(false);
  useEffect(()=>{
    let ativo=true;
    req<Catalogo>("catalogo").then(c=>{
      if(!ativo)return;
      setCat(c);
      setLinhas(itens.map(i=>{const ms=candidatos(i,c);return {material_id:ms.length===1?ms[0].id:"",chapa_id:"",perimetro:"",entradas:"",setup:"",cliente:false}}));
    }).catch(e=>{if(ativo)setErro(e.message)});
    return()=>{ativo=false};
  },[itens]);
  function editar(i:number,patch:Partial<Linha>){setLinhas(a=>a.map((l,j)=>j===i?{...l,...patch}:l));setResultado(null);setConfirmado(false)}
  const valido=!!cat&&linhas.length===itens.length&&itens.length>0&&confirmado&&[margem,ipi,comissao].every(v=>v.trim()!==""&&Number.isFinite(Number(v))&&Number(v)>=0)&&linhas.every(l=>l.material_id&&l.chapa_id&&l.perimetro.trim()!==""&&Number(l.perimetro)>0&&l.entradas.trim()!==""&&Number.isInteger(Number(l.entradas))&&Number(l.entradas)>0&&l.setup.trim()!==""&&Number(l.setup)>=0);
  async function simular(){
    if(!valido||lock.current)return;
    lock.current=true;setBusy(true);setErro("");setResultado(null);
    try{
      const r=await req<Resultado>("simular",{estado,margem:Number(margem)/100,ipi:Number(ipi)/100,comissao:Number(comissao)/100,itens:itens.map((i,j)=>{const l=linhas[j],d=i.desenho!;return{codigo:i.codigo,descricao:d.descricao||i.codigo,material_desenho:d.material,material_id:l.material_id,chapa_id:l.chapa_id,espessura:d.espessura_mm,largura:d.largura_mm,comprimento:d.comprimento_mm,quantidade:i.quantidade,perimetro:Number(l.perimetro),entradas:Number(l.entradas),setup_lote_min:Number(l.setup),material_cliente:l.cliente,desenho_conferido:true,chapa_plana_somente_laser:true,preco_chapa_conferido:true}})});
      setResultado(r);
    }catch(e){setErro(e instanceof Error?e.message:"Falha na simulação.")}
    finally{lock.current=false;setBusy(false)}
  }
  return <section className="rounded-2xl border border-slate-200 bg-white p-5 space-y-4">
    <h2 className="text-lg font-semibold">Prévia de custos</h2>
    <p className="text-sm text-slate-500">Somente chapas retangulares planas com corte laser e preparação. Não usar para peças que exigem outros processos. Nenhum orçamento será salvo.</p>
    {erro&&<p role="alert" className="text-sm text-red-700">{erro}</p>}
    {cat&&linhas.length===itens.length&&<fieldset disabled={busy} className="space-y-4">
      {itens.map((i,j)=>{const l=linhas[j],ms=candidatos(i,cat);return <article key={j} className="rounded-xl border border-slate-200 p-4 space-y-3">
        <h3 className="font-medium">{i.codigo} · {i.quantidade} un.</h3>
        <div className="grid sm:grid-cols-2 gap-3">
          <label className="text-xs">Material correspondente<select className={field} value={l.material_id} onChange={e=>editar(j,{material_id:e.target.value})}><option value="">Selecione</option>{ms.map(m=><option key={m.id} value={m.id}>{m.nome} {m.tipo} · {brl(m.preco_kg)}/kg</option>)}</select></label>
          <label className="text-xs">Chapa comercial<select className={field} value={l.chapa_id} onChange={e=>editar(j,{chapa_id:e.target.value})}><option value="">Selecione</option>{cat.chapas.map(c=><option key={c.id} value={c.id}>{c.largura} × {c.comprimento} mm</option>)}</select></label>
          {!ms.length&&<p className="text-xs text-amber-800">Nenhuma correspondência exata no cadastro de materiais.</p>}
          {([["perimetro","Perímetro total por peça (mm)"],["entradas","Entradas laser por peça"],["setup","Preparação do lote (min)"]] as const).map(([k,label])=><label key={k} className="text-xs">{label}<input className={field} type="number" min={k==="setup"?0:1} step={k==="entradas"?1:"any"} value={l[k]} onChange={e=>editar(j,{[k]:e.target.value})}/></label>)}
        </div><label className="flex gap-2 text-xs"><input type="checkbox" checked={l.cliente} onChange={e=>editar(j,{cliente:e.target.checked})}/>Material fornecido pelo cliente</label>
      </article>})}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <label className="text-xs">UF<select className={field} value={estado} onChange={e=>{setEstado(e.target.value);setResultado(null)}}>{["AC","AL","AP","AM","BA","CE","DF","ES","GO","MA","MT","MS","MG","PA","PB","PR","PE","PI","RJ","RN","RS","RO","RR","SC","SP","SE","TO"].map(v=><option key={v}>{v}</option>)}</select></label>
        {([{label:"Margem sobre custo (%)",v:margem,set:setMargem},{label:"IPI (%)",v:ipi,set:setIpi},{label:"Comissão (%)",v:comissao,set:setComissao}]).map(x=><label key={x.label} className="text-xs">{x.label}<input type="number" min="0" step="0.1" className={field} value={x.v} onChange={e=>{x.set(e.target.value);setResultado(null)}}/></label>)}
      </div>
      <p className="text-xs text-slate-500">A prévia segue a fórmula comercial vigente do SaaS, não a fórmula provisória 5% / 35% / 32% do prompt.</p>
      <label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={confirmado} onChange={e=>{setConfirmado(e.target.checked);setResultado(null)}}/>Conferi os desenhos, os perímetros, os processos e os preços por kg de chapa no cadastro. Confirmo que não há outros processos ou custos necessários nesta prévia.</label>
      <button type="button" disabled={!valido||busy} onClick={simular} className="rounded-lg bg-teal-700 text-white px-4 py-2 disabled:opacity-40">{busy?"Calculando...":"Simular custos"}</button>
    </fieldset>}
    {resultado&&(!resultado.completo?<p className="text-sm text-amber-800">Arranjo incompleto. Confira dimensões e formatos de chapa; não há preço final.</p>:<div className="border-t pt-4 space-y-2 text-sm">
      <p>Matéria-prima: {brl(resultado.total_custo_mp??0)}</p><p>Fabricação: {brl(resultado.total_fabricacao??0)}</p><p>Venda estimada: {brl(resultado.total_preco??0)}</p><p className="text-xl font-semibold">Total NF estimado: {brl(resultado.total_nf??0)}</p>
      {resultado.bins_utilizados?.map((b,j)=>b.analise_cobranca&&<p key={j} className="text-xs text-slate-600">Chapa {j+1}: {b.analise_cobranca.percentual_cobrado.toFixed(2)}% · {b.analise_cobranca.motivo}</p>)}
    </div>)}
  </section>
}
