"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";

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
  const res = await api.fetchAuth(base + "/agente-ia/memoria" + path, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init.headers || {}) },
    signal: AbortSignal.timeout(20000),
  });
  if (res.status === 401) throw new Error("Sua sessão expirou. Faça login novamente.");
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
  const [rows, setRows] = useState<Referencia[]>([]);
  const [offset, setOffset] = useState(0);
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [erro, setErro] = useState("");
  const [titulo, setTitulo] = useState("");
  const [categoria, setCategoria] = useState("outro");
  const [instrucao, setInstrucao] = useState("");
  const [contexto, setContexto] = useState("");
  const [material, setMaterial] = useState("");
  const [espessura, setEspessura] = useState("");
  const [salvando, setSalvando] = useState(false);
  const [avisoOk, setAvisoOk] = useState("");

  async function carregar(pagina: number) {
    setBusy(true); setErro("");
    try {
      const data = await request<Referencia[]>("?offset=" + pagina);
      setRows(data);
      setOffset(pagina);
      setLoaded(true);
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Erro ao consultar.");
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    carregar(0);
  }, []);

  async function ensinarRegra() {
    const texto = instrucao.trim();
    if (salvando || !texto) return;
    setSalvando(true); setErro(""); setAvisoOk("");
    try {
      const matLimpo = material.trim() || null;
      const espNum = espessura.trim() ? Number(espessura.trim().replace(",", ".")) : null;
      if (espNum !== null && (!Number.isFinite(espNum) || espNum <= 0)) {
        throw new Error("Informe uma espessura válida em mm ou deixe em branco.");
      }
      const usarReferencia = Boolean(matLimpo && espNum !== null);
      const escopo = usarReferencia ? "referencia" : "pontual";
      const campo = usarReferencia && ["material", "espessura", "quantidade"].includes(categoria) ? "outro" : categoria;
      const criado = await request<Referencia>("", {
        method: "POST",
        body: JSON.stringify({
          escopo,
          campo,
          codigo: (titulo.trim() || "INSTRUCAO_GERAL").slice(0, 120),
          revisao: null,
          material: usarReferencia ? matLimpo : null,
          espessura_mm: usarReferencia ? espNum : null,
          anterior: "instrucao_operador",
          corrigido: texto.slice(0, 500),
          motivo: (contexto.trim() || "Orientação cadastrada pelo operador na base de conhecimento.").slice(0, 1000),
        }),
      });
      setRows((prev) => [criado, ...prev]);
      setTitulo("");
      setInstrucao("");
      setContexto("");
      setMaterial("");
      setEspessura("");
      setAvisoOk("Instrução salva na base de conhecimento da IA. Ela será aplicada automaticamente nas próximas análises.");
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Falha ao salvar instrução.");
    } finally {
      setSalvando(false);
    }
  }

  async function desativar(id: string) {
    setBusy(true); setErro("");
    try {
      await request<{ desativado: boolean }>("/" + encodeURIComponent(id) + "/desativar", { method: "POST" });
      setRows((prev) => prev.map((r) => (r.id === id ? { ...r, ativo: false } : r)));
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Erro ao desativar.");
    } finally {
      setBusy(false);
    }
  }

  const inputCls = "block w-full mt-1 rounded-lg border border-slate-200 bg-white p-2.5 text-sm font-normal";

  return (
    <section id="base-conhecimento" className="bg-white border border-slate-200 rounded-2xl p-6 space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">Ensinar a IA · Base de Conhecimento</h2>
          <p className="text-xs text-slate-500">
            Cadastre regras, padrões da fábrica e orientações permanentes para ajustar o conhecimento da IA.
            Regras nunca substituem cotas reais do desenho nem inventam medidas.
          </p>
        </div>
        <button
          type="button"
          disabled={busy}
          onClick={() => carregar(0)}
          className="text-xs font-medium text-teal-700 hover:underline"
        >
          {busy ? "Atualizando..." : "Atualizar lista"}
        </button>
      </div>

      <div className="rounded-xl border border-teal-100 bg-teal-50/40 p-4 space-y-3">
        <div className="grid sm:grid-cols-2 gap-3">
          <label className="block text-xs font-medium text-slate-700">
            Título curto (opcional)
            <input
              className={inputCls}
              value={titulo}
              maxLength={120}
              disabled={salvando}
              placeholder="Ex: Padrão Inox Escovado"
              onChange={(e) => setTitulo(e.target.value)}
            />
          </label>
          <label className="block text-xs font-medium text-slate-700">
            Categoria
            <select
              className={inputCls}
              value={categoria}
              disabled={salvando}
              onChange={(e) => setCategoria(e.target.value)}
            >
              <option value="outro">Regra geral / Prompt</option>
              <option value="processo">Processo / Roteiro</option>
              <option value="tempo">Tempo de fabricação</option>
              <option value="retalho">Aproveitamento / Chapa</option>
            </select>
          </label>
        </div>

        <label className="block text-xs font-medium text-slate-700">
          Prompt / instrução para ensinar à IA *
          <textarea
            className={inputCls}
            rows={3}
            maxLength={500}
            disabled={salvando}
            value={instrucao}
            placeholder="Ex: Sempre que o desenho mencionar 'AISI 304 escovado', sugerir rebarbação e preservar sentido da fibra (0°/180°)."
            onChange={(e) => setInstrucao(e.target.value)}
          />
          <span className="block mt-1 text-[11px] font-normal text-slate-500">
            {instrucao.length}/500 caracteres
          </span>
        </label>

        <div className="grid sm:grid-cols-3 gap-3">
          <label className="block text-xs font-medium text-slate-700 sm:col-span-1">
            Material (opcional)
            <input
              className={inputCls}
              value={material}
              maxLength={120}
              disabled={salvando}
              placeholder="Ex: INOX A 304"
              onChange={(e) => setMaterial(e.target.value)}
            />
          </label>
          <label className="block text-xs font-medium text-slate-700 sm:col-span-1">
            Espessura mm (opcional)
            <input
              className={inputCls}
              type="number"
              step="0.01"
              min="0.01"
              value={espessura}
              disabled={salvando}
              placeholder="Ex: 2.0"
              onChange={(e) => setEspessura(e.target.value)}
            />
          </label>
          <label className="block text-xs font-medium text-slate-700 sm:col-span-1">
            Motivo / contexto (opcional)
            <input
              className={inputCls}
              value={contexto}
              maxLength={1000}
              disabled={salvando}
              placeholder="Ex: Padrão interno de acabamento"
              onChange={(e) => setContexto(e.target.value)}
            />
          </label>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            disabled={salvando || !instrucao.trim()}
            onClick={ensinarRegra}
            className="rounded-lg bg-teal-700 text-white px-4 py-2 text-xs font-semibold hover:bg-teal-800 disabled:opacity-40 cursor-pointer"
          >
            {salvando ? "Salvando..." : "Salvar instrução na memória da IA"}
          </button>
          {avisoOk && <span role="status" className="text-xs font-medium text-emerald-800">{avisoOk}</span>}
        </div>
      </div>

      {erro && <p role="alert" className="text-sm text-red-700">{erro}</p>}

      <div className="space-y-2">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
          Conhecimento registrado ({rows.filter((r) => r.ativo).length} ativo(s))
        </h3>
        {loaded && rows.length === 0 && (
          <p className="text-sm text-slate-500">Nenhuma instrução ou correção registrada ainda.</p>
        )}
        {rows.map((r) => {
          const ehPrompt = r.anterior === "instrucao_operador";
          return (
            <article key={r.id} className="border-t border-slate-100 pt-3 text-sm space-y-1">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-medium text-slate-800">
                  {r.codigo} · {ehPrompt ? "Prompt do operador" : nomeEscopo(r.escopo)} · {r.campo}
                  {r.material ? ` · ${r.material}` : ""}
                  {r.espessura_mm ? ` ${r.espessura_mm} mm` : ""}
                </span>
                <span
                  className={`text-xs font-medium px-2 py-0.5 rounded-full ${
                    r.ativo ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-500"
                  }`}
                >
                  {r.ativo ? "Ativo" : "Desativado"}
                </span>
              </div>
              <p className="text-slate-700">{ehPrompt ? r.corrigido : `${r.anterior} → ${r.corrigido}`}</p>
              <p className="text-xs text-slate-500">{r.motivo}</p>
              {r.ativo && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => desativar(r.id)}
                  className="text-xs text-red-700 hover:underline disabled:opacity-40 cursor-pointer"
                >
                  Desativar instrução
                </button>
              )}
            </article>
          );
        })}
      </div>

      {loaded && (offset > 0 || rows.length >= 50) && (
        <div className="flex justify-between pt-2 border-t border-slate-100">
          <button
            disabled={busy || offset === 0}
            onClick={() => carregar(Math.max(0, offset - 50))}
            className="text-xs text-teal-700 disabled:opacity-30"
          >
            Anterior
          </button>
          <button
            disabled={busy || rows.length < 50}
            onClick={() => carregar(offset + 50)}
            className="text-xs text-teal-700 disabled:opacity-30"
          >
            Próxima
          </button>
        </div>
      )}
    </section>
  );
}
