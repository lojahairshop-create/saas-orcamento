"use client";
import {useEffect,useRef,useState} from "react";
import Link from "next/link";

const base=process.env.NEXT_PUBLIC_API_URL||"http://localhost:8000";
const field="block w-full rounded-lg border border-slate-300 p-2 mt-1 text-sm";
type Pedido={chave:string;fingerprint:string;simulacao:unknown;cliente_nome:string;condicao_pagamento:string;prazo_entrega:string;frete:"FOB"|"CIF";validade:number;confirmado:true};
type Salvo={id:string;numero:string;status:string};
export type DadosRascunho={cliente:string;pagamento:string;prazo:string;frete:"FOB"|"CIF";validade:string};

export default function SalvarRascunhoAgente({fingerprint,simulacao,bloqueio,desatualizar,dados,onDados,endpoint="rascunho"}:{fingerprint:string;simulacao:unknown;bloqueio:(v:boolean)=>void;desatualizar:()=>void;dados:DadosRascunho;onDados:(patch:Partial<DadosRascunho>)=>void;endpoint?:string}){
  const {cliente,pagamento,prazo,frete,validade}=dados;
  const [tentativa,setTentativa]=useState<Pedido|null>(null);
  const [salvo,setSalvo]=useState<Salvo|null>(null);
  const [busy,setBusy]=useState(false),[erro,setErro]=useState("");
  const lock=useRef(false);
  const valido=!!cliente.trim()&&!!pagamento.trim()&&!!prazo.trim()&&Number.isInteger(Number(validade))&&Number(validade)>=1&&Number(validade)<=365;
  useEffect(()=>()=>bloqueio(false),[bloqueio]);
  async function salvar(){
    if(lock.current||salvo||(!tentativa&&!valido))return;
    lock.current=true;setBusy(true);setErro("");bloqueio(true);
    let pedido:Pedido|null=tentativa;
    try{
      if(!pedido){
        pedido={chave:crypto.randomUUID(),fingerprint,simulacao,cliente_nome:cliente.trim(),condicao_pagamento:pagamento.trim(),prazo_entrega:prazo.trim(),frete,validade:Number(validade),confirmado:true};
        setTentativa(pedido);
      }
      const token=localStorage.getItem("token");
      if(!token)throw new Error("Sessão expirada. Entre novamente antes de repetir.");
      const res=await fetch(base+"/agente-ia/"+endpoint,{method:"POST",headers:{Authorization:"Bearer "+token,"Content-Type":"application/json"},body:JSON.stringify(pedido),signal:AbortSignal.timeout(120000)});
      const data=await res.json();
      if(!res.ok){
        if(res.status===409){setErro("Dados alterados ou solicitação em conflito. Confira a lista de orçamentos antes de recalcular.");return;}
        if(res.status===422){setTentativa(null);bloqueio(false);}
        throw new Error(typeof data.detail==="string"?data.detail:"Não foi possível confirmar o salvamento.");
      }
      if(!data.id||!data.numero)throw new Error("Salvamento não confirmado. Repita a mesma solicitação.");
      setSalvo(data as Salvo);
    }catch(e){setErro(e instanceof Error?e.message:"Falha ao confirmar. Repita a mesma solicitação.");if(!pedido)bloqueio(false);}
    finally{lock.current=false;setBusy(false);}
  }
  return <section className="rounded-xl border border-teal-200 p-4 space-y-3">
    <h3 className="font-semibold">Gerar orçamento</h3>
    {salvo?<div className="space-y-3"><p className="text-sm text-teal-800">Orçamento {salvo.numero} criado ou recuperado com sucesso. Status: {salvo.status}.</p><Link href={"/orcamentos/"+encodeURIComponent(salvo.id)} className="inline-block rounded-lg bg-teal-700 px-4 py-2 text-white text-sm">Abrir orçamento e exportar PDF original</Link></div>:<>
      <p className="text-xs text-slate-500">Cria um rascunho para conferência, sem aprovar, movimentar estoque ou gerar OP.</p>
      <fieldset disabled={busy||!!tentativa} className="grid sm:grid-cols-2 gap-3">
        <label className="text-xs">Cliente<input className={field} value={cliente} maxLength={200} onChange={e=>onDados({cliente:e.target.value})}/></label>
        <label className="text-xs">Condição de pagamento<input className={field} value={pagamento} maxLength={200} onChange={e=>onDados({pagamento:e.target.value})}/></label>
        <label className="text-xs">Prazo comercial<input className={field} value={prazo} maxLength={200} onChange={e=>onDados({prazo:e.target.value})}/></label>
        <label className="text-xs">Frete<select className={field} value={frete} onChange={e=>onDados({frete:e.target.value as DadosRascunho["frete"]})}><option>FOB</option><option>CIF</option></select></label>
        <label className="text-xs">Validade (dias úteis)<input type="number" min="1" max="365" step="1" className={field} value={validade} onChange={e=>onDados({validade:e.target.value})}/></label>
      </fieldset>
      {erro&&<p role="alert" className="text-sm text-red-700">{erro}</p>}
      {tentativa&&<p className="text-xs text-amber-800">Solicitação preservada para evitar duplicidade. Se a resposta falhar, repita sem alterar os dados; confira a lista antes de iniciar outra.</p>}
      <div className="flex flex-wrap gap-2"><button type="button" disabled={busy||(!tentativa&&!valido)} onClick={salvar} className="rounded-lg bg-teal-700 text-white px-4 py-2 text-sm disabled:opacity-40">{busy?"Salvando…":tentativa?"Repetir mesma solicitação":"Gerar orçamento"}</button>
      {tentativa&&!busy&&<Link href="/orcamentos" className="rounded-lg border px-3 py-2 text-sm">Conferir lista de orçamentos</Link>}
      {tentativa&&erro&&!busy&&<button type="button" className="text-xs text-slate-700 underline" onClick={()=>{if(window.confirm("Confirme que verificou a lista e que não há orçamento criado para esta solicitação.")){desatualizar()}}}>Recalcular após conferência</button>}</div>
    </>}
  </section>
}
