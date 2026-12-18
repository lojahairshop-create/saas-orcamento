"use client";

import { useState } from "react";
import AppLayout from "@/components/layout/AppLayout";
import { FileText, Sparkles, AlertTriangle } from "lucide-react";
import SimulacaoAgente from "@/components/orcamento/SimulacaoAgente";
import { RegistrarCorrecao, ReferenciasMemoria, CentralMemoria, type Referencia } from "@/components/orcamento/MemoriaAgente";

type Sugestao = {nome:string;evidencia:string;tempo_min:number|null;base:'unitario'|'lote'|null;justificativa:string};
type Drawing = { roteiro?:Sugestao[]; material: string | null; espessura_mm: number | null; largura_mm: number | null; comprimento_mm: number | null; evidencia: string; revisao: string | null };
type Blank = {status:string;motivo?:string;origem?:string;largura_mm?:number;comprimento_mm?:number;fator_k?:number;deducao_dobra_mm?:number;evidencia?:string;evidencia_abas_externas?:string};
type Item = { blank?:Blank|null; codigo: string; quantidade: number | null; arquivo: string | null; desenho: Drawing | null; pendencias: string[]; status: string; referencias_memoria?: Referencia[] };
type Result = { somente_desenhos?:boolean; itens: Item[]; pendencias: string[]; liberado_para_orcamento: boolean };
const base = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
const memoria = process.env.NEXT_PUBLIC_AGENTE_IA_MEMORIA_HABILITADA === "true";

export default function AgenteIA() {
  const [pedido, setPedido] = useState("");
  const [arquivos, setArquivos] = useState<File[]>([]);
  const [consentimento, setConsentimento] = useState(false);
  const [busy, setBusy] = useState(false);
  const [erro, setErro] = useState("");
  const [resultado, setResultado] = useState<Result | null>(null);
  const total = arquivos.reduce((s, f) => s + f.size, 0);
  const valido = arquivos.length > 0 && arquivos.length <= 8 && total <= 12 * 1024 * 1024 && consentimento;
  async function analisar() {
    if (!valido || busy) return;
    setBusy(true); setErro(""); setResultado(null);
    try {
      const token = localStorage.getItem("token");
      if (!token) throw new Error("Sua sessão expirou. Entre novamente.");
      const body = new FormData();
      body.append("solicitacao", pedido); body.append("autorizacao", "true");
      arquivos.forEach(f => body.append("arquivos", f));
      const res = await fetch(base + "/agente-ia/analisar", { method: "POST", headers: { Authorization: "Bearer " + token }, body, signal: AbortSignal.timeout(150000) });
      const data = await res.json();
      if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Falha na análise.");
      setResultado(data as Result);
    } catch (e) { setErro(e instanceof Error ? e.message : "Não foi possível analisar."); }
    finally { setBusy(false); }
  }
  if (process.env.NEXT_PUBLIC_AGENTE_IA_HABILITADO !== "true") return <AppLayout><p className="text-slate-600">Agente IA indisponível neste ambiente.</p></AppLayout>;
  return <AppLayout><div className="max-w-4xl mx-auto space-y-6">
    <header className="space-y-2"><div className="flex items-center gap-2 text-teal-700 text-sm font-medium"><Sparkles size={18}/> Assistente industrial · Prévia</div><h1 className="text-3xl font-semibold tracking-tight text-slate-900">Orçamento inteligente</h1><p className="text-sm text-slate-500">Envie os desenhos, com ou sem a solicitação comercial. Confira os dados extraídos e as divergências.</p></header>
    <section className="rounded-2xl border border-slate-200 bg-white p-6 space-y-5">
      <label className="block text-sm font-medium">Solicitação do cliente (opcional)<textarea disabled={busy} value={pedido} maxLength={20000} onChange={e=>{setPedido(e.target.value);setResultado(null)}} rows={6} placeholder="Cole o pedido, se tiver. Sem pedido, informe as quantidades após a análise." className="block mt-2 w-full rounded-xl border border-slate-200 p-3 font-normal"/></label>
      <label className="block rounded-xl border border-dashed border-slate-300 p-5 text-center text-sm font-medium cursor-pointer"><FileText className="mx-auto mb-2 text-teal-600"/>Selecionar desenhos PDF<input type="file" accept=".pdf,application/pdf" multiple disabled={busy} onChange={e=>{setArquivos(Array.from(e.target.files || []));setResultado(null)}} className="block mx-auto mt-3 max-w-full text-sm"/><span className="block mt-2 text-xs text-slate-500">Até 8 PDFs, 12 MiB no total.</span></label>
      {arquivos.length > 0 && <ul className="text-sm text-slate-600 space-y-1">{arquivos.map((f,i)=><li key={i}>{f.name}</li>)}</ul>}
      {arquivos.length > 8 || total > 12 * 1024 * 1024 ? <p role="alert" className="text-sm text-amber-800">Reduza a quantidade ou tamanho dos arquivos.</p> : null}
      <label className="flex gap-2 items-start text-xs text-slate-600"><input type="checkbox" checked={consentimento} disabled={busy} onChange={e=>setConsentimento(e.target.checked)}/>Tenho autorização para enviar estes documentos ao provedor externo de IA (OpenAI).</label>
      <button type="button" disabled={!valido||busy} onClick={analisar} className="rounded-xl bg-teal-700 text-white px-5 py-3 text-sm font-medium disabled:opacity-40">{busy?"Analisando documentos...":"Analisar desenhos"}</button>
      {erro && <p role="alert" className="text-sm text-red-700">{erro}</p>}
    </section>
    {resultado && <section className="space-y-3"><h2 className="text-xl font-semibold">Conferência técnica</h2><p className="text-sm text-slate-500">Pré-análise: nenhum preço foi calculado e nenhum orçamento foi gravado.</p>
      {resultado.somente_desenhos && <p className="text-sm text-slate-600">Análise somente dos desenhos. Informe as quantidades comerciais na prévia de custos; nenhuma quantidade foi presumida.</p>}
      {resultado.pendencias.map((p,i)=><p key={i} className="flex gap-2 text-sm text-amber-800"><AlertTriangle size={16} className="shrink-0"/>{p}</p>)}
      {resultado.itens.map((item,i)=><article key={i} className="bg-white rounded-xl border border-slate-200 p-4 space-y-2"><div className="flex justify-between gap-2"><h3 className="font-semibold">{item.codigo} · {item.quantidade ?? "Quantidade pendente"}</h3><span className={item.status==="bloqueado"?"text-xs text-amber-800":"text-xs text-slate-500"}>{item.status==="bloqueado"?"Pendência":item.status==="quantidade_pendente"?"Quantidade a informar":"Revisar extração"}</span></div>{item.desenho && <p className="text-sm">{item.desenho.material ?? "Material pendente"} · {item.desenho.espessura_mm ?? "?"} mm · {item.desenho.largura_mm ?? "?"} × {item.desenho.comprimento_mm ?? "?"} mm</p>}{item.blank && <div className="rounded-lg border border-slate-200 p-3 text-sm"><strong>Dimensões de corte</strong>{item.blank.status==="conferir"?<><p>{item.blank.largura_mm?.toFixed(2)} × {item.blank.comprimento_mm?.toFixed(2)} mm · {item.blank.origem==="desenvolvimento_abas_externas"?"Desenvolvimento por abas externas":item.blank.origem==="desenvolvimento_tangente"?"Desenvolvimento calculado":"Cota explícita"}</p>{item.blank.fator_k!=null&&<p className="text-xs">K = {item.blank.fator_k}</p>}{item.blank.deducao_dobra_mm!=null&&<p className="text-xs">Dedução da dobra: {item.blank.deducao_dobra_mm.toFixed(2)} mm · {item.blank.evidencia_abas_externas}</p>}<p className="text-xs text-slate-500">{item.blank.evidencia} · Conferência obrigatória.</p></>:<p className="text-amber-800">{item.blank.motivo}</p>}</div>}{item.pendencias.map((p,j)=><p key={j} className="text-sm text-amber-800">{p}</p>)}{item.desenho && <details className="text-xs text-slate-500"><summary className="cursor-pointer">Ver fonte</summary><p className="mt-2">{item.arquivo} · revisão {item.desenho.revisao ?? "não identificada"}</p><p>{item.desenho.evidencia}</p></details>}{item.desenho?.roteiro && item.desenho.roteiro.length>0 && <details className="text-sm text-slate-600"><summary className="cursor-pointer">Roteiro sugerido · {item.desenho.roteiro.length} operações</summary>{item.desenho.roteiro.map((op,j)=><div key={j} className="border-t mt-2 pt-2"><strong>{op.nome}</strong><p className="text-xs">{op.evidencia} · {op.justificativa}</p><p className="text-xs">{op.tempo_min==null||!op.base?'Tempo pendente':op.tempo_min+' min '+(op.base==='lote'?'por lote':'por peça')+' — estimativa a conferir'}</p></div>)}</details>}{memoria && <><ReferenciasMemoria referencias={item.referencias_memoria ?? []}/><RegistrarCorrecao item={item}/></>}</article>)}
    </section>}
    {process.env.NEXT_PUBLIC_AGENTE_IA_SIMULACAO_HABILITADA === "true" && resultado && resultado.pendencias.length===0 && resultado.itens.length>0 && resultado.itens.every(i=>(i.status==="revisar_extracao" || (resultado.somente_desenhos && i.status==="quantidade_pendente" && i.quantidade===null)) && i.desenho && i.blank?.status==="conferir" && i.pendencias.length===0) && <SimulacaoAgente itens={resultado.itens}/>}
    {memoria && <CentralMemoria/>}
  </div></AppLayout>;
}

