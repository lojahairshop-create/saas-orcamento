"use client";

import { useEffect, useState } from "react";
import AppLayout from "@/components/layout/AppLayout";
import { FileText, Sparkles, AlertTriangle, CheckCircle2, KeyRound } from "lucide-react";
import SimulacaoAgente from "@/components/orcamento/SimulacaoAgente";
import ChatOrcamentistaFF from "@/components/orcamento/ChatOrcamentistaFF";
import {
  RegistrarCorrecao,
  ReferenciasMemoria,
  CentralMemoria,
  type Referencia,
} from "@/components/orcamento/MemoriaAgente";
import ImportarContornos from "@/components/nesting/ImportarContornos";
import {fontesSugestao,type SugestaoContorno} from "@/utils/sugestaoContorno";
import PlanificacaoAvancada from "@/components/orcamento/PlanificacaoAvancada";
import ConferenciaPDF, { type ConferenciaPDFResultado } from "@/components/orcamento/ConferenciaPDF";
import GeradorRapidoDesenhos, { type ExtracaoLocalResposta } from "@/components/orcamento/GeradorRapidoDesenhos";
import RevisaoDivergencias from "@/components/orcamento/RevisaoDivergencias";
import { api } from "@/lib/api";
import { ParametroDobra, PlanificacaoResultado, RevisaoPlanificacaoComercialPayload } from "@/types";
import { formatarNumeroCalibrado } from "@/utils/parametrosDobra";
import {
  aplicarRevisaoPlanificacaoNoItem,
  reabrirDivergencias,
  type ConferenciaDivergencias,
  chaveIntegracaoSimulacao,
  GeometriaExtraida,
  podeLiberarSimulacao,
  RevisaoPlanificacaoConfirmada,
  rotuloOrigemK,
  rotuloOrigemPlanificacao,
} from "@/utils/planificacaoAgente";

type Sugestao = {
  nome: string;
  evidencia: string;
  tempo_min: number | null;
  base: "unitario" | "lote" | null;
  justificativa: string;
};

type Drawing = {
  roteiro?: Sugestao[];
  material: string | null;
  espessura_mm: number | null;
  largura_mm: number | null;
  comprimento_mm: number | null;
  evidencia: string;
  revisao: string | null;
  descricao?: string | null;
  geometria?: GeometriaExtraida | null;
  sugestao_contorno?: SugestaoContorno | null;
};

type Item = {
  blank?: PlanificacaoResultado | null;
  codigo: string;
  quantidade: number | null;
  arquivo: string | null;
  desenho: Drawing | null;
  pendencias: string[];
  status: string;
  referencias_memoria?: Referencia[];
  pedido?: { material: string | null; espessura_mm: number | null; evidencia: string };
  conferencia_divergencias?: ConferenciaDivergencias | null;
  revisao_planificacao?: {
    confirmado_em: string;
    correcoes: string[];
    comercial?: RevisaoPlanificacaoComercialPayload;
  } | null;
};

type Result = {
  somente_desenhos?: boolean;
  itens: Item[];
  pendencias: string[];
  liberado_para_orcamento: boolean;
};

const base = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
const memoria = process.env.NEXT_PUBLIC_AGENTE_IA_MEMORIA_HABILITADA === "true";

export default function AgenteIA() {
  const [pedido, setPedido] = useState("");
  const [instrucoesExtras, setInstrucoesExtras] = useState("");
  const [arquivos, setArquivos] = useState<File[]>([]);
  const [consentimento, setConsentimento] = useState(false);
  const [busy, setBusy] = useState(false);
  const [conferenciaPDF, setConferenciaPDF] = useState<ConferenciaPDFResultado | null>(null);
  const [lendoPDF, setLendoPDF] = useState(false);
  const [extraindoLocal, setExtraindoLocal] = useState(false);
  const [extracaoLocal, setExtracaoLocal] = useState<ExtracaoLocalResposta | null>(null);
  const [openaiConfigurada, setOpenaiConfigurada] = useState<boolean | null>(null);
  const [permiteConfigurarLocal, setPermiteConfigurarLocal] = useState(false);
  const [chaveMascarada, setChaveMascarada] = useState<string | null>(null);
  const [modeloAtivo, setModeloAtivo] = useState("gpt-4o");
  const [chaveInput, setChaveInput] = useState("");
  const [modeloInput, setModeloInput] = useState("gpt-4o");
  const [salvandoChave, setSalvandoChave] = useState(false);
  const [mostrarFormChave, setMostrarFormChave] = useState(false);
  const [usarIAAutomatica, setUsarIAAutomatica] = useState(true);
  const [erro, setErro] = useState("");
  const [resultadoOriginal, setResultadoOriginal] = useState<Result | null>(null);
  const [resultado, setResultado] = useState<Result | null>(null);
  const [modoCotas,setModoCotas]=useState(false);

  // Cadastro calibrado de parâmetros de dobra do usuário autenticado
  const [parametrosDobra, setParametrosDobra] = useState<ParametroDobra[]>([]);
  const [erroParametrosDobra, setErroParametrosDobra] = useState<string | null>(null);

  // Controle de revisão humana e invalidação de prévias anteriores
  const [itensEmEdicao, setItensEmEdicao] = useState<Set<number>>(new Set());
  const [versaoPlanificacao, setVersaoPlanificacao] = useState(0);
  const [bloqueioComercial, setBloqueioComercial] = useState(false);
  const [avisoInvalidacao, setAvisoInvalidacao] = useState<string | null>(null);

  useEffect(() => {
    let ativo = true;
    const savedConsent = sessionStorage.getItem("mc_openai_consent") === "true";
    if (savedConsent) setConsentimento(true);
    const token = localStorage.getItem("token");
    if (token) {
      fetch(base + "/agente-ia/status", {
        headers: { Authorization: "Bearer " + token },
      })
        .then((r) => (r.ok ? r.json() : null))
        .then((st) => {
          if (ativo && st) {
            setOpenaiConfigurada(Boolean(st.openai_configurada));
            setPermiteConfigurarLocal(Boolean(st.permite_configurar_local));
            setChaveMascarada(st.chave_mascarada || null);
            if (st.modelo) {
              setModeloAtivo(st.modelo);
              setModeloInput(st.modelo);
            }
          }
        })
        .catch(() => {});
    }
    api
      .getParametrosDobra()
      .then((lista) => {
        if (ativo) {
          setParametrosDobra(lista || []);
          setErroParametrosDobra(null);
        }
      })
      .catch(() => {
        if (ativo) {
          setParametrosDobra([]);
          setErroParametrosDobra(
            "Não foi possível consultar a lista de parâmetros de dobra cadastrados; o backend ainda validará o cadastro durante o cálculo."
          );
        }
      });
    return () => {
      ativo = false;
    };
  }, []);

  const total = arquivos.reduce((s, f) => s + f.size, 0);
  const arquivosValidos = arquivos.length > 0 && arquivos.length <= 30 && total <= 30 * 1024 * 1024;
  const valido = arquivosValidos && consentimento && !lendoPDF && !extraindoLocal;

  async function salvarChaveOpenAI() {
    if (!chaveInput.trim() || salvandoChave) return;
    setSalvandoChave(true);
    setErro("");
    try {
      const token = localStorage.getItem("token");
      if (!token) throw new Error("Sua sessão expirou. Entre novamente.");
      const res = await fetch(base + "/agente-ia/configurar-provedor-local", {
        method: "POST",
        headers: {
          Authorization: "Bearer " + token,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ api_key: chaveInput.trim(), modelo: modeloInput }),
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(typeof data.detail === "string" ? data.detail : "Não foi possível salvar a chave OpenAI.");
      }
      setOpenaiConfigurada(true);
      setChaveMascarada(data.chave_mascarada || "configurada");
      setModeloAtivo(data.modelo || modeloInput);
      setChaveInput("");
      setMostrarFormChave(false);
      setConsentimento(true);
      sessionStorage.setItem("mc_openai_consent", "true");
      if (arquivos.length > 0) {
        void extrairAutomatico(arquivos, pedido, true, true);
      }
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Erro ao salvar chave OpenAI.");
    } finally {
      setSalvandoChave(false);
    }
  }

  async function removerChaveOpenAI() {
    if (salvandoChave) return;
    setSalvandoChave(true);
    setErro("");
    try {
      const token = localStorage.getItem("token");
      if (!token) throw new Error("Sua sessão expirou.");
      const res = await fetch(base + "/agente-ia/configurar-provedor-local", {
        method: "DELETE",
        headers: { Authorization: "Bearer " + token },
      });
      const data = await res.json();
      setOpenaiConfigurada(Boolean(data.openai_configurada));
      setChaveMascarada(data.chave_mascarada || null);
      setMostrarFormChave(false);
    } catch {
      setErro("Não foi possível remover a chave local.");
    } finally {
      setSalvandoChave(false);
    }
  }

  async function extrairAutomatico(
    listaArquivos: File[],
    textoSolicitacao = pedido,
    forcarIA?: boolean,
    consentimentoExplicito?: boolean
  ) {
    const somaBytes = listaArquivos.reduce((s, f) => s + f.size, 0);
    if (
      listaArquivos.length === 0 ||
      listaArquivos.length > 30 ||
      somaBytes > 30 * 1024 * 1024 ||
      busy ||
      bloqueioComercial
    ) {
      return;
    }
    setExtraindoLocal(true);
    setErro("");
    try {
      const token = localStorage.getItem("token");
      if (!token) throw new Error("Sua sessão expirou. Entre novamente.");

      const podeUsarIA =
        (forcarIA ?? (Boolean(openaiConfigurada) && usarIAAutomatica)) &&
        (consentimentoExplicito ?? consentimento) &&
        listaArquivos.length <= 20 &&
        somaBytes <= 24 * 1024 * 1024;

      const body = new FormData();
      if (textoSolicitacao.trim()) {
        body.append("solicitacao", textoSolicitacao);
      }
      if (podeUsarIA) {
        body.append("autorizacao", "true");
        if (instrucoesExtras.trim()) {
          body.append("instrucoes_extras", instrucoesExtras.trim());
        }
      }
      listaArquivos.forEach((f) => body.append("arquivos", f));

      const rota = podeUsarIA ? "/agente-ia/extrair-orcamento-ia" : "/agente-ia/extrair-orcamento-local";
      const res = await fetch(base + rota, {
        method: "POST",
        headers: { Authorization: "Bearer " + token },
        body,
        signal: AbortSignal.timeout(150000),
      });
      const data = await res.json();
      if (!res.ok) {
        // Se a chamada OpenAI falhar (ex: saldo/quota 429 ou chave inválida), avisa claramente e faz fallback local!
        if (podeUsarIA) {
          const msgIA = typeof data.detail === "string" ? data.detail : "Falha na leitura OpenAI.";
          setErro(msgIA + " Exibindo leitura local (PDF + OCR) para você não ficar travado.");
          const fbBody = new FormData();
          if (textoSolicitacao.trim()) fbBody.append("solicitacao", textoSolicitacao);
          listaArquivos.forEach((f) => fbBody.append("arquivos", f));
          const fbRes = await fetch(base + "/agente-ia/extrair-orcamento-local", {
            method: "POST",
            headers: { Authorization: "Bearer " + token },
            body: fbBody,
            signal: AbortSignal.timeout(120000),
          });
          if (fbRes.ok) {
            setExtracaoLocal((await fbRes.json()) as ExtracaoLocalResposta);
            return;
          }
        }
        throw new Error(typeof data.detail === "string" ? data.detail : "Falha ao ler os PDFs enviados.");
      }
      setExtracaoLocal(data as ExtracaoLocalResposta);
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível processar os desenhos enviados.");
    } finally {
      setExtraindoLocal(false);
    }
  }

  async function conferirLocalmente() {
    if (!arquivosValidos || busy || lendoPDF || bloqueioComercial) return;
    setLendoPDF(true);
    setErro("");
    setConferenciaPDF(null);
    try {
      const token = localStorage.getItem("token");
      if (!token) throw new Error("Sua sessão expirou. Entre novamente.");
      const body = new FormData();
      arquivos.forEach(f => body.append("arquivos", f));
      const res = await fetch(base + "/agente-ia/conferir-pdfs", {
        method: "POST", headers: {Authorization: "Bearer " + token}, body,
        signal: AbortSignal.timeout(120000)
      });
      const data = await res.json();
      if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Falha na leitura local.");
      setConferenciaPDF(data as ConferenciaPDFResultado);
    } catch(e) {
      setErro(e instanceof Error ? e.message : "Não foi possível conferir os PDFs.");
    } finally { setLendoPDF(false); }
  }

  function alterarConferenciaDivergencias(indice: number, novo: Item) {
    setResultado(prev => prev ? {...prev, itens:prev.itens.map((it,j)=>j===indice?novo:it)} : prev);
    setVersaoPlanificacao(v=>v+1);
    setAvisoInvalidacao("Conferência técnica alterada. Confira novamente antes de simular.");
  }

  function limparAnalise() {
    setResultado(null);
    setResultadoOriginal(null);
    setModoCotas(false);
    setItensEmEdicao(new Set());
    setVersaoPlanificacao((v) => v + 1);
    setAvisoInvalidacao(null);
  }

  async function analisar() {
    if (!valido || busy || bloqueioComercial) return;
    setBusy(true);
    setErro("");
    limparAnalise();
    try {
      const token = localStorage.getItem("token");
      if (!token) throw new Error("Sua sessão expirou. Entre novamente.");
      const body = new FormData();
      body.append("solicitacao", pedido);
      body.append("autorizacao", "true");
      if (instrucoesExtras.trim()) {
        body.append("instrucoes_extras", instrucoesExtras.trim());
      }
      arquivos.forEach((f) => body.append("arquivos", f));
      const res = await fetch(base + "/agente-ia/analisar", {
        method: "POST",
        headers: { Authorization: "Bearer " + token },
        body,
        signal: AbortSignal.timeout(150000),
      });
      const data = await res.json();
      if (!res.ok)
        throw new Error(typeof data.detail === "string" ? data.detail : "Falha na análise.");
      const parsed = data as Result;
      setResultadoOriginal(parsed);
      setResultado(parsed);
      setModoCotas(Boolean(process.env.NEXT_PUBLIC_TRUE_SHAPE_PREVIEW_HABILITADO==="true"&&fontesSugestao(parsed.itens,parsed.pendencias).some(f=>f.sugestao.elegivel)));
      setVersaoPlanificacao((v) => v + 1);
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível analisar.");
    } finally {
      setBusy(false);
    }
  }

  function marcarItemEmEdicao(indice: number, emEdicao: boolean) {
    setItensEmEdicao((prev) => {
      const next = new Set(prev);
      if (emEdicao) next.add(indice);
      else next.delete(indice);
      return next;
    });
    if (emEdicao) {
      setVersaoPlanificacao((v) => v + 1);
      setAvisoInvalidacao(
        "Planificação em revisão não confirmada: qualquer prévia comercial anterior foi invalidada até confirmação humana."
      );
    }
  }

  function confirmarPlanificacaoItem(indice: number, revisao: RevisaoPlanificacaoConfirmada) {
    setResultado((prev) => {
      if (!prev) return prev;
      const novosItens = prev.itens.map((it, idx) =>
        idx === indice
          ? aplicarRevisaoPlanificacaoNoItem(it, revisao, Boolean(prev.somente_desenhos))
          : it
      );
      return { ...prev, itens: novosItens };
    });
    setItensEmEdicao((prev) => {
      const next = new Set(prev);
      next.delete(indice);
      return next;
    });
    setVersaoPlanificacao((v) => v + 1);
    setAvisoInvalidacao(
      "Planificação confirmada e integrada ao item. Qualquer prévia comercial anterior foi invalidada; confira novamente para simular."
    );
  }

  function restaurarItemOriginal(indice: number) {
    if (!resultadoOriginal?.itens[indice]) return;
    setResultado((prev) => {
      if (!prev) return prev;
      const novosItens = prev.itens.map((it, idx) =>
        idx === indice ? resultadoOriginal.itens[indice] : it
      );
      return { ...prev, itens: novosItens };
    });
    setItensEmEdicao((prev) => {
      const next = new Set(prev);
      next.delete(indice);
      return next;
    });
    setVersaoPlanificacao((v) => v + 1);
    setAvisoInvalidacao(
      "Extração original restaurada. Qualquer prévia comercial anterior foi invalidada."
    );
  }

  if (process.env.NEXT_PUBLIC_AGENTE_IA_HABILITADO !== "true") {
    return (
      <AppLayout>
        <p className="text-slate-600">Agente IA indisponível neste ambiente.</p>
      </AppLayout>
    );
  }

  const simulacaoLiberada =
    process.env.NEXT_PUBLIC_AGENTE_IA_SIMULACAO_HABILITADA === "true" &&
    podeLiberarSimulacao(resultado, itensEmEdicao);

  const sugestoesContorno=resultado?fontesSugestao(resultado.itens,resultado.pendencias):[];
  const temSugestoes=process.env.NEXT_PUBLIC_TRUE_SHAPE_PREVIEW_HABILITADO==="true"&&sugestoesContorno.length>0;
  const usandoCotas=temSugestoes&&modoCotas;
  const chaveSimulacao = resultado
    ? chaveIntegracaoSimulacao(resultado.itens, versaoPlanificacao)
    : "v0";

  return (
    <AppLayout>
      <div className="max-w-5xl mx-auto space-y-5">
        <ChatOrcamentistaFF />

        <details className="rounded-2xl border border-slate-200 bg-white p-4">
          <summary className="cursor-pointer text-xs font-semibold text-slate-600 hover:text-slate-900">
            Ferramentas auxiliares de engenharia (Base de Conhecimento permanente, OCR manual e Planificação calibrada por fator K)
          </summary>
          <div className="mt-4 space-y-6">
        <header className="space-y-2">
          <div className="flex items-center gap-2 text-teal-700 text-sm font-medium">
            <Sparkles size={18} /> Assistente industrial · Prévia
          </div>
          <h1 className="text-3xl font-semibold tracking-tight text-slate-900">
            Orçamento inteligente
          </h1>
          <p className="text-sm text-slate-500">
            Envie os desenhos, com ou sem a solicitação comercial. Confira os dados extraídos,
            revise a planificação de peças dobradas com confirmação humana e valide as divergências.
          </p>
        </header>

        <section className="rounded-2xl border border-slate-200 bg-white p-6 space-y-5">
          {/* Barra de configuração e status da chave OpenAI (GPT Vision) */}
          <div className="rounded-xl border border-teal-200 bg-teal-50/40 p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                <KeyRound className="h-4 w-4 text-teal-700" />
                {openaiConfigurada ? (
                  <span>
                    IA OpenAI (GPT Vision) Ativa ·{" "}
                    <span className="font-mono text-xs text-teal-800">
                      {modeloAtivo} ({chaveMascarada || "configurada"})
                    </span>
                  </span>
                ) : (
                  <span>Ativar IA OpenAI (GPT Vision) para leitura visual completa dos desenhos</span>
                )}
              </div>
              {permiteConfigurarLocal && openaiConfigurada && (
                <div className="flex items-center gap-2 text-xs">
                  <button
                    type="button"
                    onClick={() => setMostrarFormChave((v) => !v)}
                    className="text-teal-700 font-medium underline"
                  >
                    {mostrarFormChave ? "Cancelar" : "Trocar chave / modelo"}
                  </button>
                  <button
                    type="button"
                    onClick={removerChaveOpenAI}
                    disabled={salvandoChave}
                    className="text-red-700 underline"
                  >
                    Desativar
                  </button>
                </div>
              )}
            </div>

            {permiteConfigurarLocal && (!openaiConfigurada || mostrarFormChave) && (
              <div className="grid sm:grid-cols-12 gap-2.5 items-end">
                <label className="text-xs font-medium text-slate-700 sm:col-span-7">
                  Chave da API OpenAI (salva apenas neste computador, fora do Git)
                  <input
                    type="password"
                    autoComplete="off"
                    placeholder="Cole sua chave sk-proj-..."
                    value={chaveInput}
                    onChange={(e) => setChaveInput(e.target.value)}
                    className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-mono"
                  />
                </label>
                <label className="text-xs font-medium text-slate-700 sm:col-span-3">
                  Modelo Vision
                  <select
                    value={modeloInput}
                    onChange={(e) => setModeloInput(e.target.value)}
                    className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-2.5 py-2 text-sm"
                  >
                    <option value="gpt-4o">gpt-4o (Recomendado)</option>
                    <option value="gpt-4.1">gpt-4.1</option>
                    <option value="gpt-4o-mini">gpt-4o-mini (Rápido)</option>
                  </select>
                </label>
                <button
                  type="button"
                  disabled={!chaveInput.trim() || salvandoChave}
                  onClick={salvarChaveOpenAI}
                  className="sm:col-span-2 rounded-lg bg-teal-700 px-3 py-2 text-sm font-semibold text-white hover:bg-teal-800 disabled:opacity-40 cursor-pointer"
                >
                  {salvandoChave ? "Salvando..." : "Ativar IA"}
                </button>
              </div>
            )}

            {openaiConfigurada && (
              <div className="flex flex-col sm:flex-row sm:items-center gap-3 pt-1 text-xs text-slate-700">
                <label className="flex items-center gap-2 cursor-pointer font-medium">
                  <input
                    type="checkbox"
                    checked={consentimento && usarIAAutomatica}
                    onChange={(e) => {
                      const on = e.target.checked;
                      setConsentimento(on);
                      setUsarIAAutomatica(on);
                      sessionStorage.setItem("mc_openai_consent", on ? "true" : "false");
                    }}
                  />
                  Ler desenhos automaticamente com OpenAI (GPT Vision) ao selecionar os PDFs (autorizo envio à OpenAI)
                </label>
              </div>
            )}
          </div>

          <label className="block text-sm font-medium">
            Solicitação do cliente (opcional)
            <textarea
              disabled={busy || lendoPDF || bloqueioComercial}
              value={pedido}
              maxLength={20000}
              onChange={(e) => {
                setPedido(e.target.value);
                limparAnalise();
              }}
              rows={6}
              placeholder="Cole o pedido, se tiver. Sem pedido, informe as quantidades após a análise."
              className="block mt-2 w-full rounded-xl border border-slate-200 p-3 font-normal"
            />
          </label>
          <label className="block text-sm font-medium">
            Prompt / orientações adicionais para a IA nesta análise (opcional)
            <textarea
              disabled={busy || lendoPDF || bloqueioComercial}
              value={instrucoesExtras}
              maxLength={4000}
              onChange={(e) => {
                setInstrucoesExtras(e.target.value);
                limparAnalise();
              }}
              rows={2}
              placeholder="Ex: Considere acabamento escovado em sentido único, ou ignore carimbo do cliente X. Para regras permanentes, salve na Base de Conhecimento abaixo."
              className="block mt-2 w-full rounded-xl border border-slate-200 p-3 font-normal text-sm"
            />
            {memoria && (
              <span className="block mt-1 text-xs font-normal text-slate-500">
                Quer ensinar uma regra permanente para todas as análises?{" "}
                <a href="#base-conhecimento" className="text-teal-700 font-medium underline">
                  Abrir Base de Conhecimento da IA ↓
                </a>
              </span>
            )}
          </label>
          <label className="block rounded-xl border border-dashed border-slate-300 p-5 text-center text-sm font-medium cursor-pointer">
            <FileText className="mx-auto mb-2 text-teal-600" />
            Selecionar desenhos PDF ou pasta compactada (.zip)
            <input
              type="file"
              accept=".pdf,.zip,application/pdf,application/zip,application/x-zip-compressed"
              multiple
              disabled={busy || lendoPDF || extraindoLocal || bloqueioComercial}
              onChange={(e) => {
                const selecionados = Array.from(e.target.files || []);
                setArquivos(selecionados);
                setConferenciaPDF(null);
                setExtracaoLocal(null);
                limparAnalise();
                if (selecionados.length > 0) {
                  void extrairAutomatico(selecionados, pedido);
                }
              }}
              className="block mx-auto mt-3 max-w-full text-sm"
            />
            <span className="block mt-2 text-xs text-slate-500">
              Aceita múltiplos PDFs ou pasta compactada (.zip) — até 30 PDFs / 30 MiB na conferência local (até 20 PDFs / 24 MiB na análise IA).
            </span>
          </label>
          {arquivos.length > 0 && (
            <ul className="text-sm text-slate-600 space-y-1">
              {arquivos.map((f, i) => (
                <li key={i}>{f.name}</li>
              ))}
            </ul>
          )}
          {arquivos.length > 30 || total > 30 * 1024 * 1024 ? (
            <p role="alert" className="text-sm text-amber-800">
              Reduza a quantidade ou tamanho dos arquivos (máximo 30 arquivos / 30 MiB).
            </p>
          ) : null}

          {extraindoLocal && (
            <div className="flex items-center gap-3 rounded-xl border border-teal-200 bg-teal-50 px-4 py-3 text-sm font-medium text-teal-900">
              <div className="h-4 w-4 animate-spin rounded-full border-2 border-teal-700 border-t-transparent" />
              <span>
                {openaiConfigurada && consentimento && usarIAAutomatica
                  ? `Analisando visualmente ${arquivos.length} desenho(s) na OpenAI (GPT Vision) e calculando orçamento...`
                  : `Lendo ${arquivos.length} arquivo(s) localmente e preparando os itens do orçamento...`}
              </span>
            </div>
          )}

          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={() => extrairAutomatico(arquivos, pedido)}
              disabled={!arquivosValidos || busy || lendoPDF || extraindoLocal || bloqueioComercial}
              className="rounded-xl bg-teal-700 text-white px-5 py-2.5 text-sm font-semibold hover:bg-teal-800 disabled:opacity-40 cursor-pointer"
            >
              {extraindoLocal
                ? "Processando desenhos..."
                : openaiConfigurada && consentimento && usarIAAutomatica
                ? "Ler desenhos com IA OpenAI e montar orçamento"
                : "Extrair desenhos localmente e montar orçamento"}
            </button>
            {openaiConfigurada && (
              <button
                type="button"
                disabled={!valido || busy || bloqueioComercial}
                onClick={analisar}
                className="rounded-xl border border-teal-700 text-teal-800 bg-white px-4 py-2.5 text-xs font-semibold hover:bg-teal-50 disabled:opacity-40 cursor-pointer"
              >
                {busy ? "Analisando..." : "Modo Engenharia Detalhado (Planificação / Divergências)"}
              </button>
            )}
            <button
              type="button"
              onClick={conferirLocalmente}
              disabled={!arquivosValidos || busy || lendoPDF || extraindoLocal || bloqueioComercial}
              className="rounded-xl border border-slate-300 text-slate-700 px-4 py-2.5 text-xs font-medium hover:bg-slate-50 disabled:opacity-40 cursor-pointer"
            >
              {lendoPDF ? "Lendo OCR detalhado..." : "Inspecionar OCR / região do PDF"}
            </button>
          </div>
          {erro && (
            <p role="alert" className="text-sm text-red-700">
              {erro}
            </p>
          )}
        </section>

        {extracaoLocal && !resultado && (
          <GeradorRapidoDesenhos
            dados={extracaoLocal}
            onRecarregar={() => extrairAutomatico(arquivos, pedido)}
          />
        )}

        {conferenciaPDF && <ConferenciaPDF resultado={conferenciaPDF} arquivos={arquivos} disabled={busy || bloqueioComercial} />}

        {resultado && (
          <section className="space-y-3">
            <h2 className="text-xl font-semibold">Conferência técnica</h2>
            <p className="text-sm text-slate-500">
              Pré-análise: nenhum preço foi calculado e nenhum orçamento foi gravado.
            </p>
            {resultado.somente_desenhos && (
              <p className="text-sm text-slate-600">
                Análise somente dos desenhos. Informe as quantidades comerciais na prévia de custos;
                nenhuma quantidade foi presumida.
              </p>
            )}
            {avisoInvalidacao && (
              <p
                role="status"
                className="flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-900"
              >
                <AlertTriangle size={16} className="shrink-0 mt-0.5 text-amber-600" />
                <span>{avisoInvalidacao}</span>
              </p>
            )}
            {resultado.pendencias.map((p, i) => (
              <p key={i} className="flex gap-2 text-sm text-amber-800">
                <AlertTriangle size={16} className="shrink-0" />
                {p}
              </p>
            ))}

            {resultado.itens.map((item, i) => {
              const abrirPlanificacaoPadrao =
                item.blank?.status === "pendente" || item.desenho?.geometria?.tipo === "dobrada";
              return (
                <article
                  key={i}
                  className="bg-white rounded-xl border border-slate-200 p-4 space-y-3"
                >
                  <div className="flex justify-between gap-2">
                    <h3 className="font-semibold">
                      {item.codigo} · {item.quantidade ?? "Quantidade pendente"}
                    </h3>
                    <span
                      className={
                        item.status === "bloqueado"
                          ? "text-xs text-amber-800"
                          : "text-xs text-slate-500"
                      }
                    >
                      {item.status === "bloqueado"
                        ? "Pendência"
                        : item.status === "quantidade_pendente"
                        ? "Quantidade a informar"
                        : "Revisar extração"}
                    </span>
                  </div>

                  {item.desenho && (
                    <p className="text-sm">
                      {item.desenho.material ?? "Material pendente"} ·{" "}
                      {item.desenho.espessura_mm ?? "?"} mm ·{" "}
                      <span className="text-slate-600">
                        Dimensões gerais no desenho: {item.desenho.largura_mm ?? "?"} ×{" "}
                        {item.desenho.comprimento_mm ?? "?"} mm
                      </span>
                    </p>
                  )}

                  {item.blank && (
                    <div className="rounded-lg border border-slate-200 p-3 text-sm space-y-1.5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <strong>Dimensões de corte (blank planificado)</strong>
                        {item.revisao_planificacao && (
                          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2 py-0.5 text-[11px] font-medium text-emerald-800">
                            <CheckCircle2 className="h-3.5 w-3.5" /> Revisão humana confirmada
                          </span>
                        )}
                      </div>
                      {item.blank.status === "conferir" ? (
                        <>
                          <p>
                            <span className="font-mono font-semibold">
                              {item.blank.largura_mm != null
                                ? formatarNumeroCalibrado(item.blank.largura_mm)
                                : "?"}{" "}
                              ×{" "}
                              {item.blank.comprimento_mm != null
                                ? formatarNumeroCalibrado(item.blank.comprimento_mm)
                                : "?"}{" "}
                              mm
                            </span>{" "}
                            · {rotuloOrigemPlanificacao(item.blank.origem)}
                          </p>
                          {item.blank.linhas_dobra_mm && item.blank.linhas_dobra_mm.length > 0 && (
                            <p className="text-xs text-slate-700">
                              Linhas de dobra:{" "}
                              <span className="font-mono">
                                {item.blank.linhas_dobra_mm
                                  .map((pos, idx) => `LD${idx + 1}=${formatarNumeroCalibrado(pos)} mm`)
                                  .join(" · ")}
                              </span>
                            </p>
                          )}
                          {item.blank.fator_k != null && (
                            <p className="text-xs text-slate-700">
                              K = {formatarNumeroCalibrado(item.blank.fator_k, 4)}
                              {item.blank.dobras_resolvidas?.[0]?.origem_k
                                ? ` · ${rotuloOrigemK(item.blank.dobras_resolvidas[0].origem_k)}`
                                : ""}
                              {item.blank.dobras_resolvidas?.[0]?.ferramenta
                                ? ` (${item.blank.dobras_resolvidas[0].ferramenta})`
                                : ""}
                            </p>
                          )}
                          {item.blank.deducao_dobra_mm != null && (
                            <p className="text-xs text-slate-700">
                              Dedução da dobra: {item.blank.deducao_dobra_mm.toFixed(2)} mm
                              {item.blank.evidencia_abas_externas
                                ? ` · ${item.blank.evidencia_abas_externas}`
                                : ""}
                            </p>
                          )}
                          {item.blank.perimetro_blank_mm != null && (
                            <p className="text-xs text-slate-700">
                              Recortes confirmados: perímetro total{" "}
                              {item.blank.perimetro_blank_mm.toFixed(2)} mm ·{" "}
                              {item.blank.entradas_laser} entrada(s) laser
                            </p>
                          )}
                          {item.blank.alertas_fabricacao &&
                            item.blank.alertas_fabricacao.map((al, aIdx) => (
                              <p key={aIdx} className="text-xs text-amber-800">
                                ⚠ {al}
                              </p>
                            ))}
                          <p className="text-xs text-slate-500">
                            {item.blank.evidencia}
                            {item.blank.evidencia_fator_k
                              ? ` · K: ${item.blank.evidencia_fator_k}`
                              : ""}{" "}
                            · Conferência obrigatória.
                          </p>
                          {item.revisao_planificacao &&
                            item.revisao_planificacao.correcoes.length > 0 && (
                              <p className="text-xs text-emerald-800">
                                Correções confirmadas:{" "}
                                {item.revisao_planificacao.correcoes.join(" | ")}
                              </p>
                            )}
                        </>
                      ) : (
                        <p className="text-amber-800">{item.blank.motivo}</p>
                      )}
                    </div>
                  )}

                  {/* Planificação avançada integrada ao item */}
                  {item.desenho && (
                    <fieldset disabled={busy || lendoPDF || bloqueioComercial} className="min-w-0">
                    <PlanificacaoAvancada
                      key={`${item.codigo}-${item.arquivo ?? i}-${resultadoOriginal ? "orig" : "none"}`}
                      titulo="Planificação avançada — revisar cotas, dobras, ferramenta e confirmar blank"
                      desenho={item.desenho}
                      blankAtual={item.blank}
                      parametrosDobra={parametrosDobra}
                      erroParametrosDobra={erroParametrosDobra}
                      padraoAberto={abrirPlanificacaoPadrao}
                      modoIntegracao="item"
                      possuiRevisaoAplicada={Boolean(item.revisao_planificacao)}
                      onConfirmar={(revisao) => confirmarPlanificacaoItem(i, revisao)}
                      onRestaurarOriginal={() => restaurarItemOriginal(i)}
                      onEditarNaoConfirmado={(emEdicao) => marcarItemEmEdicao(i, emEdicao)}
                    />
                    </fieldset>
                  )}

                  <RevisaoDivergencias key={JSON.stringify([item.codigo,item.desenho?.material,item.desenho?.espessura_mm,item.pendencias,item.conferencia_divergencias])} item={item}
                    disabled={busy || lendoPDF || bloqueioComercial || itensEmEdicao.has(i)}
                    onResolver={novo=>alterarConferenciaDivergencias(i,novo)}
                    onReabrir={()=>alterarConferenciaDivergencias(i,reabrirDivergencias(item))}
                  />
                  {item.pendencias.map((p, j) => (
                    <p key={j} className="text-sm text-amber-800">
                      {p}
                    </p>
                  ))}

                  {item.desenho && (
                    <details className="text-xs text-slate-500">
                      <summary className="cursor-pointer">Ver fonte</summary>
                      <p className="mt-2">
                        {item.arquivo} · revisão {item.desenho.revisao ?? "não identificada"}
                      </p>
                      <p>{item.desenho.evidencia}</p>
                    </details>
                  )}

                  {item.desenho?.roteiro && item.desenho.roteiro.length > 0 && (
                    <details className="text-sm text-slate-600">
                      <summary className="cursor-pointer">
                        Roteiro sugerido · {item.desenho.roteiro.length} operações
                      </summary>
                      {item.desenho.roteiro.map((op, j) => (
                        <div key={j} className="border-t mt-2 pt-2">
                          <strong>{op.nome}</strong>
                          <p className="text-xs">
                            {op.evidencia} · {op.justificativa}
                          </p>
                          <p className="text-xs">
                            {op.tempo_min == null || !op.base
                              ? "Tempo pendente"
                              : op.tempo_min +
                                " min " +
                                (op.base === "lote" ? "por lote" : "por peça") +
                                " — estimativa a conferir"}
                          </p>
                        </div>
                      ))}
                    </details>
                  )}

                  {memoria && (
                    <>
                      <ReferenciasMemoria referencias={item.referencias_memoria ?? []} />
                      <RegistrarCorrecao item={item} />
                    </>
                  )}
                </article>
              );
            })}
          </section>
        )}

        {temSugestoes&&<div className="flex flex-wrap gap-2">
          <button type="button" disabled={bloqueioComercial||busy||lendoPDF||usandoCotas} className="rounded border px-3 py-2 text-sm disabled:opacity-50" onClick={()=>{if(window.confirm("Trocar o fluxo invalida prévias não salvas. Continuar?"))setModoCotas(true)}}>Usar contornos e miolos</button>
          <button type="button" disabled={bloqueioComercial||busy||lendoPDF||!usandoCotas} className="rounded border px-3 py-2 text-sm disabled:opacity-50" onClick={()=>{if(window.confirm("Trocar o fluxo descarta o lote de contornos não salvo. Continuar?"))setModoCotas(false)}}>Usar prévia retangular</button>
        </div>}
        {usandoCotas&&itensEmEdicao.size===0&&(
          <section className="space-y-2">
            <h2 className="text-xl font-semibold">Arranjo a partir das cotas sugeridas</h2>
            <p className="text-sm text-slate-600">A proposta não confirma a geometria. Revise dimensões, raios e recortes no mesmo formulário usado para contornos manuais.</p>
            <ImportarContornos key={"cotas-"+chaveSimulacao} sugestoes={sugestoesContorno} onBloqueioExterno={setBloqueioComercial}/>
          </section>
        )}

        {!usandoCotas&&simulacaoLiberada && resultado && (
          <SimulacaoAgente key={chaveSimulacao} itens={resultado.itens} onBloqueio={setBloqueioComercial} />
        )}

        {/* Planificação direta calibrada (sem necessidade de envio de PDF à IA externa) */}
        <section id="planificacao-direta" className="rounded-2xl border border-slate-200 bg-white p-5 space-y-2">
          <p className="text-xs text-slate-500">
            Deseja conferir o desenvolvimento de uma peça dobrada diretamente com a tabela
            calibrada de dobras, sem enviar arquivos à IA externa?
          </p>
          <PlanificacaoAvancada
            titulo="Planificação avançada direta (consulta POST /agente-ia/planificar)"
            parametrosDobra={parametrosDobra}
            erroParametrosDobra={erroParametrosDobra}
            padraoAberto={false}
            modoIntegracao="avulso"
          />
        </section>

        {memoria && <CentralMemoria />}
          </div>
        </details>
      </div>
    </AppLayout>
  );
}
