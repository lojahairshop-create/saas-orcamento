"use client";
import {useEffect,useState,useRef} from "react";
import Link from "next/link";
import {reservas,type ChapaOP,type RetalhoMedido} from "@/lib/reservaProducao";

type RetalhoDraft={x:string;y:string;largura:string;comprimento:string};
const CAMPOS_RETALHO:readonly [keyof RetalhoDraft,string,number][]=[
  ["x","X (mm)",0],
  ["y","Y (mm)",0],
  ["largura","Largura (mm)",0.01],
  ["comprimento","Comprimento (mm)",0.01],
];

function parseRetalhos(drafts:RetalhoDraft[]):RetalhoMedido[]|null{
  const out:RetalhoMedido[]=[];
  for(const d of drafts){
    const vals=[d.x,d.y,d.largura,d.comprimento].map(s=>s.trim()===""?NaN:Number(s));
    if(vals.some(v=>!Number.isFinite(v))||vals[0]<0||vals[1]<0||vals[2]<=0||vals[3]<=0)return null;
    out.push({x:vals[0],y:vals[1],largura:vals[2],comprimento:vals[3]});
  }
  return out;
}

function ConferirChapa({op,chapa,onChange}:{op:string;chapa:ChapaOP;onChange:(c:ChapaOP)=>void}){
  const [retalhos,setRetalhos]=useState<RetalhoDraft[]>([]);
  const [confirmado,setConfirmado]=useState(false);
  const [recebida,setRecebida]=useState(false);
  const [acao,setAcao]=useState<"corte"|"liberar">("corte");
  const [erro,setErro]=useState("");
  const [busy,setBusy]=useState(false);
  const lock=useRef(false);
  const terminal=["consumida","liberada"].includes(chapa.estado);
  async function executar(){
    if(lock.current||!confirmado)return;
    const medidos=acao==="corte"?parseRetalhos(retalhos):[];
    if(medidos===null){setErro("Preencha X, Y, largura e comprimento válidos em todos os retalhos medidos.");return;}
    lock.current=true;setBusy(true);setErro("");
    try{onChange(await reservas.confirmar(op,chapa.id,{acao,confirmado:true,compra_recebida:recebida,retalhos:medidos}));}
    catch(e){setErro(e instanceof Error?e.message:"Erro ao confirmar movimento.");}
    finally{lock.current=false;setBusy(false);}
  }
  const retalhosRegistrados=chapa.confirmacao?.retalhos||[];
  return <section className="border rounded-lg p-4 space-y-3">
    <h3 className="font-semibold">Chapa {chapa.indice+1} · {chapa.material} {chapa.tipo_material} · {chapa.espessura} mm</h3>
    <p>{chapa.largura} × {chapa.comprimento} mm · {chapa.origem==="estoque"?"Estoque próprio":chapa.origem==="compra"?"Compra":"Cliente"} · {({"reservada":"Reservada","compra_pendente":"Aguardando compra","cliente":"Material do cliente","consumida":"Corte confirmado","liberada":"Reserva liberada"} as Record<string,string>)[chapa.estado]}</p>
    {terminal&&<div className="rounded-lg bg-teal-50/70 border border-teal-200 p-3 text-xs text-teal-950 space-y-1">
      {chapa.estado==="consumida"&&chapa.origem==="cliente"?<p className="font-medium">Corte do material do cliente confirmado. Nenhuma baixa ou cadastro de retalho no estoque próprio.</p>:chapa.estado==="consumida"?<>
        <p className="font-medium">Baixa definitiva registrada.{retalhosRegistrados.length>0?` ${retalhosRegistrados.length} retalho(s) físico(s) cadastrado(s) no estoque:`:` Nenhum retalho cadastrado.`}</p>
        {retalhosRegistrados.map((r,i)=><p key={i}>Retalho {i+1}: {r.largura.toFixed(2)} × {r.comprimento.toFixed(2)} mm (X {r.x.toFixed(2)}, Y {r.y.toFixed(2)})</p>)}
      </>:<p className="font-medium">Reserva devolvida ao saldo disponível do estoque.</p>}
      {chapa.origem!=="cliente"&&<Link href="/estoque" className="inline-block underline font-medium text-teal-800 pt-1">Conferir saldo em Estoque de Chapas</Link>}
    </div>}
    {!terminal&&<form className="space-y-3" onSubmit={e=>{e.preventDefault();void executar()}}>
      {chapa.origem==="estoque"&&<label className="block text-sm">Movimentação<select className="block border rounded p-2 mt-1" value={acao} disabled={busy} onChange={e=>{setAcao(e.target.value as "corte"|"liberar");setConfirmado(false);setRetalhos([])}}><option value="corte">Confirmar corte realizado</option><option value="liberar">Liberar chapa não cortada</option></select></label>}
      {chapa.origem==="compra"&&<label className="block text-sm"><input type="checkbox" checked={recebida} disabled={busy} onChange={e=>setRecebida(e.target.checked)}/> Chapa comprada e recebida fisicamente</label>}
      {acao==="corte"&&chapa.origem!=="cliente"&&<div className="space-y-2">
        <p className="font-medium text-sm">Retalhos reais medidos (mm)</p>
        <p className="text-xs text-slate-600">Informe posição X/Y na chapa original e medidas reais, somente nas faixas externas previstas. Não registre sobras estimadas.</p>
        {chapa.candidatos.map((c,i)=><div key={i} className="flex flex-wrap items-center gap-2 text-xs text-slate-700">
          <span>Faixa {i+1}: X {c.x.toFixed(2)}, Y {c.y.toFixed(2)} · {c.largura.toFixed(2)} × {c.comprimento.toFixed(2)} mm</span>
          {retalhos.length<100&&<button type="button" disabled={busy} onClick={()=>{setConfirmado(false);setRetalhos(rs=>[...rs,{x:c.x.toFixed(2),y:c.y.toFixed(2),largura:"",comprimento:""}])}} className="underline text-teal-700">Usar origem X/Y da Faixa {i+1}</button>}
        </div>)}
        {retalhos.map((r,i)=><div key={i} className="grid grid-cols-2 sm:grid-cols-5 gap-2 items-end">
          {CAMPOS_RETALHO.map(([k,rotulo,minVal])=><label key={k} className="text-xs text-slate-700">{rotulo}<input type="number" required min={minVal} step="0.01" placeholder={k==="x"||k==="y"?"0.00":"Medida real"} value={r[k]} disabled={busy} className="block w-full border rounded p-2 mt-1" onChange={e=>{setConfirmado(false);setErro("");setRetalhos(rs=>rs.map((a,n)=>n===i?{...a,[k]:e.target.value}:a))}}/></label>)}
          <button type="button" disabled={busy} onClick={()=>{setConfirmado(false);setRetalhos(rs=>rs.filter((_,n)=>n!==i))}} className="text-red-700 text-sm py-2">Remover</button>
        </div>)}
        {!!chapa.candidatos.length&&retalhos.length<100&&<button type="button" disabled={busy} onClick={()=>{setConfirmado(false);setRetalhos(rs=>[...rs,{x:"",y:"",largura:"",comprimento:""}])}} className="border rounded px-3 py-2 text-sm hover:bg-slate-50">Adicionar retalho medido</button>}
        {!retalhos.length&&<p className="text-sm text-slate-600">Nenhum retalho será cadastrado.</p>}
      </div>}
      {chapa.origem==="cliente"&&<p className="text-sm">As sobras pertencem ao cliente e não entram no estoque da empresa.</p>}
      <label className="block text-sm"><input type="checkbox" checked={confirmado} disabled={busy} onChange={e=>setConfirmado(e.target.checked)}/> {acao==="liberar"?"Confirmo que esta chapa não foi cortada.":"Confirmo que o corte foi realizado e as sobras físicas foram conferidas."}</label>
      <button disabled={busy||!confirmado||(chapa.origem==="compra"&&!recebida)} className="bg-teal-700 text-white rounded px-3 py-2 text-sm disabled:opacity-40">{busy?"Confirmando…":acao==="liberar"?"Devolver reserva":chapa.origem==="cliente"?"Confirmar corte do material do cliente":"Confirmar baixa definitiva"}</button>
    </form>}
    {erro&&<p role="alert" className="text-red-700 text-sm">{erro}</p>}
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
