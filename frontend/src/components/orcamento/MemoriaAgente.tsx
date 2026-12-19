"use client";
import { useState } from "react";

const base = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
export type Referencia = {
  id: string; escopo: string; campo: string; codigo: string; revisao: string | null;
  anterior: string; corrigido: string; motivo: string; ativo: boolean;
  material: string | null; espessura_mm: number | null; created_at: string;
};
type Contexto = {
  codigo: string; desenho: { revisao: string | null; material: string | null; espessura_mm: number | null } | null;
};
const campos = [
  ["tempo","Tempo de fabricação"],["processo","Processo"],["retalho","Aproveitamento comercial"],
  ["material","Material"],["espessura","Espessura"],["quantidade","Quantidade"],["outro","Outro"]
];
const nomeEscopo = (e: string) => e === "peca" ? "Peça e revisão" : e === "referencia" ? "Material e espessura" : "Pontual";

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = localStorage.getItem("token");
  if (!token) throw new Error("Sua sessão expirou.");
  const res = await fetch(base + "/agente-ia/memoria" + path, {
    ...init, headers: { Authorization: "Bearer " + token, "Content-Type": "application/json" },
    signal: AbortSignal.timeout(20000)
  });
  const data = await res.json();
  if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Confira os dados ou tente novamente.");
  return data as T;
}

export function ReferenciasMemoria({ referencias }: { referencias: Referencia[] }) {
  if (!referencias.length) return null;
  return <details className="rounded-lg border border-teal-100 bg-teal-50/40 p-3">
    <summary className="cursor-pointer text-sm font-medium text-teal-800">{referencias.length} experiência(s) anterior(es)</summary>
    <p className="text-xs text-slate-600 mt-2">Referências para conferência. Nenhum dado técnico ou preço foi alterado.</p>
    {referencias.map(r => <div key={r.id} className="mt-3 text-sm border-t border-teal-100 pt-2">
      <span className="font-medium">{nomeEscopo(r.escopo)} · {r.campo}</span>
      <p>{r.codigo} · {r.anterior} → {r.corrigido}</p><p className="text-xs text-slate-500">{r.motivo}</p>
    </div>)}
  </details>;
}

export function RegistrarCorrecao({ item }: { item: Contexto }) {
  const [campo, setCampo] = useState("tempo");
  const [escopo, setEscopo] = useState("pontual");
  const [anterior,setAnterior] = useState("");
  const [corrigido,setCorrigido] = useState("");
  const [motivo,setMotivo] = useState("");
  const [busy,setBusy] = useState(false);
  const [msg,setMsg] = useState("");
  const [erro,setErro] = useState(false);
  const d = item.desenho;
  const reutilizavel = !!d?.material && !!d.espessura_mm && !["material","espessura","quantidade"].includes(campo);
  async function salvar() {
    if (busy || !corrigido.trim() || !motivo.trim() || anterior.trim() === corrigido.trim()) return;
    setBusy(true); setMsg(""); setErro(false);
    try {
      await request<Referencia>("", {method:"POST",body:JSON.stringify({
        escopo, campo, codigo:item.codigo, revisao:d?.revisao ?? null, material:d?.material ?? null,
        espessura_mm:d?.espessura_mm ?? null, anterior, corrigido, motivo
      })});
      setMsg("Correção registrada. " + (escopo === "pontual" ? "Não será reutilizada." : "Será consultada em contextos compatíveis."));
      setAnterior(""); setCorrigido(""); setMotivo("");
    } catch(e) { setErro(true); setMsg(e instanceof Error?e.message:"Falha ao salvar."); }
    finally { setBusy(false); }
  }
  const inputClass="block w-full mt-1 rounded-lg border border-slate-200 bg-white p-2 text-sm";
  return <details className="rounded-lg border border-slate-200 p-3">
    <summary className="cursor-pointer text-sm font-medium text-slate-700">Ensinar uma correção à IA</summary>
    <div className="mt-3 space-y-3">
      <p className="text-xs text-slate-500">Registre uma decisão confirmada por você. A correção não altera automaticamente este orçamento.</p>
      <label className="block text-xs">O que mudou?<select className={inputClass} value={campo} disabled={busy} onChange={e=>{setCampo(e.target.value);setEscopo("pontual")}}>{campos.map(([v,l])=><option key={v} value={v}>{l}</option>)}</select></label>
      <div className="grid sm:grid-cols-2 gap-3">
        <label className="text-xs">Valor anterior<input className={inputClass} value={anterior} maxLength={500} disabled={busy} onChange={e=>setAnterior(e.target.value)}/></label>
        <label className="text-xs">Valor corrigido<input className={inputClass} value={corrigido} maxLength={500} disabled={busy} onChange={e=>setCorrigido(e.target.value)}/></label>
      </div>
      <label className="block text-xs">Por que corrigiu?<textarea className={inputClass} value={motivo} maxLength={1000} rows={2} disabled={busy} onChange={e=>setMotivo(e.target.value)}/></label>
      <label className="block text-xs">Quando utilizar novamente?<select className={inputClass} value={escopo} disabled={busy} onChange={e=>setEscopo(e.target.value)}>
        <option value="pontual">Somente registrar esta ocorrência</option>
        {reutilizavel && d?.revisao && <option value="peca">Esta peça e revisão</option>}
        {reutilizavel && <option value="referencia">Referência para mesmo material e espessura</option>}
      </select></label>
      <button type="button" disabled={busy || !corrigido.trim() || !motivo.trim() || anterior.trim()===corrigido.trim() || !item.codigo.trim()} onClick={salvar} className="rounded-lg bg-teal-700 text-white px-4 py-2 text-xs font-medium disabled:opacity-40">{busy?"Registrando...":"Confirmar aprendizado"}</button>
      {msg && <p role="status" className={erro?"text-xs text-red-700":"text-xs text-teal-800"}>{msg}</p>}
    </div>
  </details>;
}

export function CentralMemoria() {
  const [rows,setRows] = useState<Referencia[]>([]);
  const [offset,setOffset] = useState(0);
  const [loaded,setLoaded] = useState(false);
  const [busy,setBusy] = useState(false);
  const [erro,setErro] = useState("");
  async function carregar(pagina: number) {
    setBusy(true); setErro("");
    try { const data=await request<Referencia[]>("?offset="+pagina); setRows(data); setOffset(pagina); setLoaded(true); }
    catch(e) { setErro(e instanceof Error?e.message:"Erro ao consultar."); }
    finally {setBusy(false);}
  }
  async function desativar(id:string) {
    setBusy(true); setErro("");
    try { await request<{desativado:boolean}>("/"+encodeURIComponent(id)+"/desativar",{method:"POST"}); setRows(prev=>prev.map(r=>r.id===id?{...r,ativo:false}:r)); }
    catch(e) {setErro(e instanceof Error?e.message:"Erro ao desativar.");}
    finally {setBusy(false);}
  }
  return <section className="bg-white border border-slate-200 rounded-2xl p-5 space-y-3">
    <div className="flex flex-wrap items-center justify-between gap-2"><div><h2 className="font-semibold">Memória da IA</h2><p className="text-xs text-slate-500">Consulte e desative aprendizados registrados.</p></div><button type="button" disabled={busy} onClick={()=>carregar(0)} className="text-sm font-medium text-teal-700">{busy?"Carregando...":loaded?"Atualizar":"Consultar memória"}</button></div>
    {erro && <p role="alert" className="text-sm text-red-700">{erro}</p>}
    {loaded && rows.length===0 && <p className="text-sm text-slate-500">Nenhum registro nesta página.</p>}
    {rows.map(r=><article key={r.id} className="border-t border-slate-100 pt-3 text-sm space-y-1">
      <div className="flex justify-between gap-2"><span className="font-medium">{r.codigo} · {nomeEscopo(r.escopo)} · {r.campo}</span><span className="text-xs text-slate-500">{r.ativo?"Ativo":"Desativado"}</span></div>
      <p>{r.anterior} → {r.corrigido}</p><p className="text-xs text-slate-500">{r.motivo}</p>
      {r.ativo && <button type="button" disabled={busy} onClick={()=>desativar(r.id)} className="text-xs text-red-700 disabled:opacity-40">Desativar referência</button>}
    </article>)}
    {loaded && <div className="flex justify-between"><button disabled={busy||offset===0} onClick={()=>carregar(Math.max(0,offset-50))} className="text-xs text-teal-700 disabled:opacity-30">Anterior</button><button disabled={busy||rows.length<50} onClick={()=>carregar(offset+50)} className="text-xs text-teal-700 disabled:opacity-30">Próxima</button></div>}
  </section>;
}
