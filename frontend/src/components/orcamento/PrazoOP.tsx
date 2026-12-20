"use client";
import {useEffect,useState} from "react";
import {reservas,reservaHabilitada,type PreviaReserva,type PlanoReserva,type Escolha} from "@/lib/reservaProducao";

function hojeSP() {
  const partes = new Intl.DateTimeFormat("en-CA", {timeZone:"America/Sao_Paulo", year:"numeric",month:"2-digit",day:"2-digit"}).formatToParts(new Date());
  const get = (t:string)=>partes.find(p=>p.type===t)?.value;
  return [get("year"),get("month"),get("day")].join("-");
}
export default function PrazoOP({id,numero,busy,onCancel,onConfirm}:{id:string;numero:string;busy:boolean;onCancel:()=>void;onConfirm:(prazo:string,plano?:PlanoReserva)=>void}) {
  const [prazo,setPrazo]=useState("");
  const [previa,setPrevia]=useState<PreviaReserva|null>(null);
  const [escolhas,setEscolhas]=useState<Record<number,string>>({});
  const [erro,setErro]=useState("");
  const [versao,setVersao]=useState(0);
  useEffect(()=>{
    if(!reservaHabilitada)return;
    let active=true;setPrevia(null);setErro("");setEscolhas({});
    reservas.plano(id).then(p=>{if(active){setPrevia(p);setEscolhas(Object.fromEntries(p.chapas.map(c=>[c.indice,c.estoque_id_fixo||c.origem_fixa||""])));}}).catch(e=>{if(active)setErro(e.message)});
    return()=>{active=false};
  },[id,versao]);
  const chapas:Escolha[]=previa?.chapas.map(c=>{
    const v=escolhas[c.indice];
    return {indice:c.indice,origem:v==="cliente"?"cliente":v==="compra"?"compra":"estoque",estoque_id:v==="cliente"||v==="compra"?null:v||null};
  })||[];
  const exigencias:Record<string,number>={};
  chapas.forEach(c=>{if(c.estoque_id)exigencias[c.estoque_id]=(exigencias[c.estoque_id]||0)+1});
  const planoValido=!!previa&&previa.chapas.every(c=>{
    const v=escolhas[c.indice];
    return v==="cliente"||v==="compra"||c.opcoes.some(o=>o.id===v&&o.quantidade>=exigencias[v]);
  });
  const min=hojeSP();
  const valido= /^\d{4}-\d{2}-\d{2}$/.test(prazo) && prazo>=min && (!reservaHabilitada||planoValido);
  return <div className="fixed inset-0 z-50 bg-slate-900/40 flex items-center justify-center p-4">
    <section role="dialog" aria-modal="true" aria-labelledby="prazo-op-titulo" className="w-full max-w-xl max-h-[90vh] overflow-y-auto rounded-2xl bg-white p-6 shadow-xl">
      <h2 id="prazo-op-titulo" className="text-lg font-semibold">Prazo de entrega</h2>
      <p className="mt-1 text-sm text-slate-500">Orçamento {numero}. Informe a data de entrega da ordem de produção.</p>
      <form className="mt-5 space-y-4" onSubmit={e=>{e.preventDefault();if(valido&&!busy)onConfirm(prazo,previa?{fingerprint:previa.fingerprint,chapas}:undefined)}}>
        <label className="block text-sm font-medium">Data de entrega<input type="date" required autoFocus min={min} value={prazo} disabled={busy} onChange={e=>setPrazo(e.target.value)} className="block w-full mt-2 rounded-lg border border-slate-300 p-3"/></label>
        <p className="text-xs text-slate-500">O prazo comercial do orçamento não será alterado.</p>
        {reservaHabilitada&&<section className="border-t pt-3 space-y-3">
          <h3 className="font-semibold">Materiais da OP</h3>
          {erro?<p role="alert" className="text-red-700 text-sm">{erro}</p>:!previa?<p>Consultando arranjo e estoque…</p>:previa.chapas.map(c=><label key={c.indice} className="block text-sm border rounded-lg p-3">
            <span className="font-medium">Chapa {c.indice+1} · {c.material} {c.tipo_material} · {c.espessura} mm</span>
            <span className="block text-slate-600">{c.largura} × {c.comprimento} mm</span>
            <select aria-label={`Origem chapa ${c.indice+1}`} className="w-full border rounded p-2 mt-2" value={escolhas[c.indice]||""} disabled={busy||!!c.origem_fixa} onChange={e=>setEscolhas(x=>({...x,[c.indice]:e.target.value}))}>
              <option value="">Selecione a origem</option>
              {c.origem_fixa==="cliente"?<option value="cliente">Material do cliente</option>:<>
                {!c.estoque_id_fixo&&<option value="compra">Compra necessária</option>}
                {c.opcoes.map(o=><option key={o.id} value={o.id}>{o.tipo_registro==="retalho"?"Retalho":"Chapa inteira"} · {o.quantidade} disponíveis · {o.id.slice(0,8)}</option>)}
                {c.estoque_id_fixo&&!c.opcoes.length&&<option value={c.estoque_id_fixo}>Estoque indisponível</option>}
              </>}
            </select>
          </label>)}
          {previa&&!planoValido&&<p className="text-sm text-amber-800">Defina todas as origens e confira o saldo disponível.</p>}
          <button type="button" disabled={busy} onClick={()=>setVersao(v=>v+1)} className="text-sm underline">Atualizar disponibilidade</button>
          <p className="text-xs text-slate-500">A reserva não é baixa definitiva. As sobras só entrarão no estoque após conferência física.</p>
        </section>}
        <div className="flex justify-end gap-2">
          <button type="button" disabled={busy} onClick={onCancel} className="rounded-lg border px-4 py-2 text-sm">Cancelar</button>
          <button type="submit" disabled={busy||!valido} className="rounded-lg bg-teal-700 text-white px-4 py-2 text-sm disabled:opacity-40">{busy?"Gerando...":"Aprovar e gerar OP"}</button>
        </div>
      </form>
    </section>
  </div>
}
