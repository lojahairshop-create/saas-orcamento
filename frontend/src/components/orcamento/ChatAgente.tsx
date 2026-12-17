"use client";
import {useState,useRef} from "react";

export type ContextoChat={linhas:{codigo:string;quantidade:number;material:string;espessura:number|null;cliente:boolean;setup:number|null;operacoes:{nome:string;tempo:number|null;base:'unitario'|'lote'|null}[]}[];margem_pct:number|null};
export type PropostaChat={codigo:string|null;campo:'quantidade'|'material_cliente'|'setup_lote_min'|'tempo_operacao'|'margem_pct';operacao:string|null;numero:number|null;booleano:boolean|null;base:'unitario'|'lote'|null;anterior:unknown};
type Mensagem={papel:'usuario'|'agente';texto:string};
type Resposta={resposta:string;propostas:PropostaChat[]};
const base=process.env.NEXT_PUBLIC_API_URL||"http://localhost:8000";
const nomes={quantidade:"Quantidade",material_cliente:"Material do cliente",setup_lote_min:"Preparação (min/lote)",tempo_operacao:"Tempo de operação",margem_pct:"Margem (%)"};
function mostrar(v:unknown):string{
  if(v===null||v===undefined)return "Não informado";
  if(typeof v==='boolean')return v?"Sim":"Não";
  if(typeof v==='object'&&"tempo" in v&&"base" in v)return mostrar(v.tempo)+" min "+(v.base==='lote'?"por lote":v.base==='unitario'?"por peça":"(base pendente)");
  return String(v);
}
export default function ChatAgente({contexto,aplicar,disabled}:{contexto:ContextoChat;aplicar:(p:PropostaChat[])=>void;disabled:boolean}){
  const [mensagem,setMensagem]=useState("");
  const [historico,setHistorico]=useState<Mensagem[]>([]);
  const [consentimento,setConsentimento]=useState(false);
  const [busy,setBusy]=useState(false);
  const [erro,setErro]=useState("");
  const [pendente,setPendente]=useState<{propostas:PropostaChat[];snapshot:string}|null>(null);
  const lock=useRef(false);
  const snapshot=JSON.stringify(contexto);
  async function enviar(){
    if(disabled||!consentimento||!mensagem.trim()||lock.current||pendente)return;
    const texto=mensagem.trim();
    lock.current=true;setBusy(true);setErro("");setMensagem("");
    const h:Mensagem[]=[...historico,{papel:'usuario',texto}];
    setHistorico(h.slice(-20));
    try{
      const token=localStorage.getItem("token");
      if(!token)throw new Error("Sessão expirada.");
      const res=await fetch(base+"/agente-ia/chat",{method:"POST",headers:{Authorization:"Bearer "+token,"Content-Type":"application/json"},body:JSON.stringify({...contexto,mensagem:texto,historico:historico.slice(-8),autorizacao:true}),signal:AbortSignal.timeout(80000)});
      const data=await res.json();
      if(!res.ok)throw new Error(typeof data.detail==="string"?data.detail:"Não foi possível consultar o agente.");
      const r=data as Resposta;
      setHistorico([...h,{papel:'agente',texto:r.resposta}].slice(-20) as Mensagem[]);
      if(r.propostas.length)setPendente({propostas:r.propostas,snapshot});
    }catch(e){setErro(e instanceof Error?e.message:"Falha no chat.");setMensagem(texto)}
    finally{lock.current=false;setBusy(false)}
  }
  function confirmar(){
    if(!pendente||disabled||busy||pendente.snapshot!==snapshot)return;
    aplicar(pendente.propostas);setPendente(null);
    setHistorico(h=>[...h,{papel:'agente' as const,texto:"Alterações aplicadas à prévia. Confira e recalcule os custos."}].slice(-20));
  }
  return <section className="rounded-xl border border-teal-100 bg-slate-50 p-4 space-y-3">
    <h3 className="font-semibold text-teal-800">Conversar com o orçamentista</h3>
    <p className="text-xs text-slate-500">Peça alterações de quantidade, origem da matéria-prima, tempo de fabricação ou margem. Nada é salvo automaticamente.</p>
    <div aria-live="polite" className="max-h-80 overflow-y-auto space-y-2">
      {historico.map((m,i)=><div key={i} className={"rounded-lg p-3 text-sm whitespace-pre-wrap "+(m.papel==="usuario"?"bg-teal-100 ml-6":"bg-white border mr-6")}><span className="block text-xs font-medium mb-1">{m.papel==="usuario"?"Você":"Agente"}</span>{m.texto}</div>)}
    </div>
    {pendente&&<div className="rounded-lg border bg-white p-3 space-y-2 text-sm">
      <strong>Propostas para conferência</strong>
      {pendente.propostas.map((p,i)=><div className="border-t pt-2" key={i}><p className="font-medium">{p.codigo||"Orçamento"} · {nomes[p.campo]} {p.operacao||""}</p><p>{mostrar(p.anterior)} → {mostrar(p.campo==="tempo_operacao"?{tempo:p.numero,base:p.base}:p.campo==="material_cliente"?p.booleano:p.numero)}</p></div>)}
      {pendente.snapshot!==snapshot&&<p className="text-amber-800">A prévia mudou. Descarte e peça novamente.</p>}
      <div className="flex gap-2"><button type="button" className="rounded bg-teal-700 px-3 py-2 text-white disabled:opacity-40" disabled={disabled||busy||pendente.snapshot!==snapshot} onClick={confirmar}>Aplicar à prévia</button><button type="button" className="rounded border px-3 py-2" disabled={busy} onClick={()=>setPendente(null)}>Descartar</button></div>
    </div>}
    {erro&&<p role="alert" className="text-xs text-red-700">{erro}</p>}
    <label className="flex items-start gap-2 text-xs text-slate-600"><input type="checkbox" checked={consentimento} onChange={e=>setConsentimento(e.target.checked)} disabled={busy}/>Autorizo o envio da conversa e dos dados técnicos desta prévia ao provedor de IA. Não inclua informações confidenciais desnecessárias.</label>
    <form className="flex flex-col gap-2" onSubmit={e=>{e.preventDefault();enviar()}}><textarea className="rounded-lg border bg-white p-3 text-sm" rows={2} maxLength={3000} value={mensagem} onChange={e=>setMensagem(e.target.value)} placeholder="Ex.: A peça P-01 terá 50 unidades. O cliente fornece o material." disabled={busy||disabled||!!pendente}/><button type="submit" disabled={busy||disabled||!!pendente||!consentimento||!mensagem.trim()} className="self-end rounded-lg bg-teal-700 text-white px-4 py-2 text-sm disabled:opacity-40">{busy?"Analisando…":"Enviar"}</button></form>
  </section>
}
