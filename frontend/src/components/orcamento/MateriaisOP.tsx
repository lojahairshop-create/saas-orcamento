"use client";
import {useEffect,useState,useRef} from "react";
import {reservas,type ChapaOP,type RetalhoMedido} from "@/lib/reservaProducao";

function ConferirChapa({op,chapa,onChange}:{op:string;chapa:ChapaOP;onChange:(c:ChapaOP)=>void}){
  const [retalhos,setRetalhos]=useState<RetalhoMedido[]>([]);
  const [confirmado,setConfirmado]=useState(false);
  const [recebida,setRecebida]=useState(false);
  const [acao,setAcao]=useState<"corte"|"liberar">("corte");
  const [erro,setErro]=useState("");
  const [busy,setBusy]=useState(false);
  const lock=useRef(false);
  const terminal=["consumida","liberada"].includes(chapa.estado);
  async function executar(){
    if(lock.current||!confirmado)return;
    lock.current=true;setBusy(true);setErro("");
    try{onChange(await reservas.confirmar(op,chapa.id,{acao,confirmado:true,compra_recebida:recebida,retalhos:acao==="corte"?retalhos:[]}));}
    catch(e){setErro(e instanceof Error?e.message:"Erro ao confirmar movimento.");}
    finally{lock.current=false;setBusy(false);}
  }
  return <section className="border rounded-lg p-4 space-y-3">
    <h3 className="font-semibold">Chapa {chapa.indice+1} · {chapa.material} {chapa.tipo_material} · {chapa.espessura} mm</h3>
    <p>{chapa.largura} × {chapa.comprimento} mm · {chapa.origem==="estoque"?"Estoque próprio":chapa.origem==="compra"?"Compra":"Cliente"} · {({"reservada":"Reservada","compra_pendente":"Aguardando compra","cliente":"Material do cliente","consumida":"Corte confirmado","liberada":"Reserva liberada"} as Record<string,string>)[chapa.estado]}</p>
    {!terminal&&<form className="space-y-3" onSubmit={e=>{e.preventDefault();void executar()}}>
      {chapa.origem==="estoque"&&<label className="block text-sm">Movimentação<select className="block border rounded p-2" value={acao} disabled={busy} onChange={e=>{setAcao(e.target.value as "corte"|"liberar");setConfirmado(false);setRetalhos([])}}><option value="corte">Confirmar corte realizado</option><option value="liberar">Liberar chapa não cortada</option></select></label>}
      {chapa.origem==="compra"&&<label className="block"><input type="checkbox" checked={recebida} disabled={busy} onChange={e=>setRecebida(e.target.checked)}/> Chapa comprada e recebida fisicamente</label>}
      {acao==="corte"&&chapa.origem!=="cliente"&&<div className="space-y-2">
        <p className="font-medium">Retalhos reais medidos (mm)</p>
        <p className="text-xs text-slate-600">Informe posição X/Y na chapa original e medidas reais, somente nas faixas externas previstas. Não registre sobras estimadas.</p>
        {chapa.candidatos.map((c,i)=><p key={i} className="text-xs">Faixa {i+1}: X {c.x.toFixed(2)}, Y {c.y.toFixed(2)} · {c.largura.toFixed(2)} × {c.comprimento.toFixed(2)}</p>)}
        {retalhos.map((r,i)=><div key={i} className="grid grid-cols-2 sm:grid-cols-5 gap-2">
          {(["x","y","largura","comprimento"] as const).map(k=><label key={k} className="text-xs">{k}<input type="number" required min={k==="x"||k==="y"?0:0.01} step="0.01" value={r[k]} disabled={busy} className="block w-full border rounded p-2" onChange={e=>{setConfirmado(false);setRetalhos(rs=>rs.map((a,n)=>n===i?{...a,[k]:e.target.value===""?NaN:Number(e.target.value)}:a))}}/></label>)}
          <button type="button" disabled={busy} onClick={()=>{setConfirmado(false);setRetalhos(rs=>rs.filter((_,n)=>n!==i))}} className="text-red-700 text-sm">Remover</button>
        </div>)}
        {!!chapa.candidatos.length&&retalhos.length<100&&<button type="button" disabled={busy} onClick={()=>{setConfirmado(false);setRetalhos(rs=>[...rs,{x:0,y:0,largura:0,comprimento:0}])}} className="border rounded px-3 py-2 text-sm">Adicionar retalho medido</button>}
        {!retalhos.length&&<p className="text-sm">Nenhum retalho será cadastrado.</p>}
      </div>}
      {chapa.origem==="cliente"&&<p className="text-sm">As sobras pertencem ao cliente e não entram no estoque da empresa.</p>}
      <label className="block text-sm"><input type="checkbox" checked={confirmado} disabled={busy} onChange={e=>setConfirmado(e.target.checked)}/> {acao==="liberar"?"Confirmo que esta chapa não foi cortada.":"Confirmo que o corte foi realizado e as sobras físicas foram conferidas."}</label>
      <button disabled={busy||!confirmado||(chapa.origem==="compra"&&!recebida)} className="bg-teal-700 text-white rounded px-3 py-2 text-sm disabled:opacity-40">{busy?"Confirmando…":acao==="liberar"?"Devolver reserva":"Confirmar baixa definitiva"}</button>
    </form>}
    {erro&&<p role="alert" className="text-red-700">{erro}</p>}
  </section>;
}
export default function MateriaisOP({id}:{id:string}){
  const [chapas,setChapas]=useState<ChapaOP[]|null>(null);
  const [erro,setErro]=useState("");
  useEffect(()=>{let ativo=true;reservas.chapas(id).then(cs=>{if(ativo)setChapas(cs)}).catch(e=>{if(ativo)setErro(e.message)});return()=>{ativo=false}},[id]);
  return <article className="print:hidden bg-white border rounded-xl p-5 space-y-3">
    <h2 className="text-lg font-semibold">Reserva e corte de materiais</h2>
    {erro?<p role="alert">{erro}</p>:!chapas?<p>Consultando…</p>:!chapas.length?<p>OP anterior ao fluxo de reservas. Nenhuma movimentação automática disponível.</p>:chapas.map(c=><ConferirChapa key={c.id} op={id} chapa={c} onChange={a=>setChapas(cs=>cs?.map(x=>x.id===a.id?a:x)||[])}/>)}
  </article>
}
