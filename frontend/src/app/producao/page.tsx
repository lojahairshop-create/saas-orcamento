"use client";
import { useEffect,useState } from "react";
import Link from "next/link";
import AppLayout from "@/components/layout/AppLayout";
import { producao,producaoHabilitada,type OrdemResumo } from "@/lib/producao";
export default function ProducaoPage(){
  const [rows,setRows]=useState<OrdemResumo[]>([]);
  const [offset,setOffset]=useState(0);
  const [loading,setLoading]=useState(true);
  const [erro,setErro]=useState("");
  useEffect(()=>{
    if(!producaoHabilitada)return;
    let active=true;setLoading(true);setErro("");
    producao.listar(offset).then(r=>{if(active)setRows(r)}).catch(e=>{if(active)setErro(e.message)}).finally(()=>{if(active)setLoading(false)});
    return()=>{active=false};
  },[offset]);
  return <AppLayout><div className="max-w-5xl mx-auto space-y-5">
    <header><h1 className="text-2xl font-semibold text-slate-900">Ordens de produção</h1><p className="text-sm text-slate-500">Ordens geradas a partir dos orçamentos aprovados.</p></header>
    {!producaoHabilitada?<p>Produção indisponível neste ambiente.</p>:loading?<p>Carregando...</p>:erro?<p role="alert" className="text-red-700">{erro}</p>:<>
      {rows.length===0&&<p className="text-sm text-slate-500">Nenhuma ordem nesta página.</p>}
      {rows.map(r=><Link key={r.id} href={"/producao/"+r.id} className="block rounded-xl bg-white border border-slate-200 p-4 hover:border-teal-500"><div className="flex flex-wrap justify-between gap-2"><strong>{r.numero}</strong><span className="text-xs text-amber-800">Aguardando conferência</span></div><p className="text-sm">{r.cliente_nome} · Orçamento {r.orcamento_numero}</p><p className="text-xs text-slate-500">Prazo: {r.prazo_entrega||"A definir"} · {new Date(r.created_at).toLocaleDateString("pt-BR")}</p></Link>)}
      <div className="flex justify-between text-sm"><button disabled={!offset} onClick={()=>setOffset(Math.max(0,offset-50))} className="disabled:opacity-30">Anterior</button><button disabled={rows.length<50} onClick={()=>setOffset(offset+50)} className="disabled:opacity-30">Próxima</button></div>
    </>}
  </div></AppLayout>;
}
