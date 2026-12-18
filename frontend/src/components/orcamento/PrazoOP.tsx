"use client";
import {useState} from "react";

function hojeSP() {
  const partes = new Intl.DateTimeFormat("en-CA", {timeZone:"America/Sao_Paulo", year:"numeric",month:"2-digit",day:"2-digit"}).formatToParts(new Date());
  const get = (t:string)=>partes.find(p=>p.type===t)?.value;
  return [get("year"),get("month"),get("day")].join("-");
}
export default function PrazoOP({numero,busy,onCancel,onConfirm}:{numero:string;busy:boolean;onCancel:()=>void;onConfirm:(prazo:string)=>void}) {
  const [prazo,setPrazo]=useState("");
  const min=hojeSP();
  const valido= /^\d{4}-\d{2}-\d{2}$/.test(prazo) && prazo>=min;
  return <div className="fixed inset-0 z-50 bg-slate-900/40 flex items-center justify-center p-4">
    <section role="dialog" aria-modal="true" aria-labelledby="prazo-op-titulo" className="w-full max-w-sm rounded-2xl bg-white p-6 shadow-xl">
      <h2 id="prazo-op-titulo" className="text-lg font-semibold">Prazo de entrega</h2>
      <p className="mt-1 text-sm text-slate-500">Orçamento {numero}. Informe a data de entrega da ordem de produção.</p>
      <form className="mt-5 space-y-4" onSubmit={e=>{e.preventDefault();if(valido&&!busy)onConfirm(prazo)}}>
        <label className="block text-sm font-medium">Data de entrega<input type="date" required autoFocus min={min} value={prazo} disabled={busy} onChange={e=>setPrazo(e.target.value)} className="block w-full mt-2 rounded-lg border border-slate-300 p-3"/></label>
        <p className="text-xs text-slate-500">O prazo comercial do orçamento não será alterado.</p>
        <div className="flex justify-end gap-2">
          <button type="button" disabled={busy} onClick={onCancel} className="rounded-lg border px-4 py-2 text-sm">Cancelar</button>
          <button type="submit" disabled={busy||!valido} className="rounded-lg bg-teal-700 text-white px-4 py-2 text-sm disabled:opacity-40">{busy?"Gerando...":"Aprovar e gerar OP"}</button>
        </div>
      </form>
    </section>
  </div>
}
