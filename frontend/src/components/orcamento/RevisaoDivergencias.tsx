"use client";

import {useState} from "react";
import {type ItemAgentePlanificavel, PENDENCIA_MATERIAL, PENDENCIA_ESPESSURA, resolverDivergencias} from "@/utils/planificacaoAgente";

export default function RevisaoDivergencias<T extends ItemAgentePlanificavel>({item, disabled, onResolver, onReabrir}:{
  item:T; disabled:boolean; onResolver:(item:T)=>void; onReabrir:()=>void;
}) {
  const [motivo,setMotivo]=useState("");
  const [confirmado,setConfirmado]=useState(false);
  const [erro,setErro]=useState("");
  const r=item.conferencia_divergencias;
  const material=item.pendencias.includes(PENDENCIA_MATERIAL);
  const espessura=item.pendencias.includes(PENDENCIA_ESPESSURA);
  if(r) return <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-xs space-y-2">
    <p className="font-medium text-emerald-900">Divergência conferida: prevalece o desenho vigente.</p>
    {r.campos.includes("material")&&<p>Material da lista: {r.material_lista} → desenho: {r.material_confirmado}</p>}
    {r.campos.includes("espessura")&&<p>Espessura da lista: {r.espessura_lista_mm} mm → desenho: {r.espessura_confirmada_mm} mm</p>}
    <p>Justificativa: {r.justificativa}</p>
    <button type="button" disabled={disabled} onClick={()=>{setMotivo("");setConfirmado(false);setErro("");onReabrir()}} className="text-teal-800 underline">Reabrir conferência</button>
  </div>;
  if(!material&&!espessura) return null;
  if(!item.pedido||!item.desenho) return null;
  return <fieldset disabled={disabled} className="rounded-lg border border-amber-200 bg-amber-50 p-3 space-y-3 text-sm">
    <h4 className="font-medium">Resolver divergência técnica</h4>
    <table className="w-full text-left text-xs"><thead><tr><th className="pb-2">Campo</th><th className="pb-2">Lista do cliente</th><th className="pb-2">Desenho vigente</th></tr></thead><tbody>
      {material&&<tr><td>Material</td><td>{item.pedido.material??"Não identificado"}</td><td>{item.desenho.material??"Pendente"}</td></tr>}
      {espessura&&<tr><td>Espessura</td><td>{item.pedido.espessura_mm??"?"} mm</td><td>{item.desenho.espessura_mm??"?"} mm</td></tr>}
    </tbody></table>
    <label className="block text-xs">Justificativa da decisão (ex.: revisão B confirmada pelo cliente)
      <textarea rows={2} maxLength={500} value={motivo} onChange={e=>{setMotivo(e.target.value);setConfirmado(false)}} className="block w-full mt-1 rounded border p-2" />
    </label>
    <label className="flex gap-2 items-start text-xs"><input type="checkbox" checked={confirmado} onChange={e=>setConfirmado(e.target.checked)}/>Conferi o desenho vigente e confirmo seus requisitos técnicos. As quantidades comerciais continuam as da solicitação.</label>
    <button type="button" disabled={!confirmado||!motivo.trim()} onClick={()=>{try{onResolver(resolverDivergencias(item,motivo,confirmado));setErro("");setMotivo("");setConfirmado(false)}catch(e){setErro(e instanceof Error?e.message:"Confira os valores.")}}} className="rounded bg-teal-700 text-white px-3 py-2 text-xs disabled:opacity-40">Confirmar desenho vigente</button>
    {erro&&<p role="alert" className="text-xs text-red-700">{erro}</p>}
  </fieldset>;
}
