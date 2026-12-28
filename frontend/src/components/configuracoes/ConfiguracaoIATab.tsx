"use client";

import React, { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Card } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { CentralMemoria } from "@/components/orcamento/MemoriaAgente";
import {
  ShieldCheck,
  ShieldAlert,
  Lock,
  Save,
  RotateCcw,
  Trash2,
  CheckCircle2,
  AlertTriangle,
  Cpu,
  RefreshCw,
} from "lucide-react";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

type ModeloInfo = {
  id: string;
  nome: string;
  tier: string;
  custo_input_1m_usd: number;
  custo_output_1m_usd: number;
  resumo: string;
};

type StatusIA = {
  habilitado: boolean;
  openai_configurada: boolean;
  modelo: string | null;
  origem_credencial: string | null;
  permite_configurar_local: boolean;
  modelos_disponiveis?: ModeloInfo[];
  ocr_disponivel: boolean;
  idioma_ocr: string | null;
};

const MODELOS_FALLBACK: ModeloInfo[] = [
  {
    id: "gpt-6.2-sol",
    nome: "GPT-6.2 Sol (Recomendado · Equilíbrio Atual)",
    tier: "recomendado",
    custo_input_1m_usd: 2.0,
    custo_output_1m_usd: 10.0,
    resumo: "20% mais barato na entrada que o 4o e mesmo preço na saída, com inteligência de geração 6.2.",
  },
  {
    id: "gpt-6.1-sol",
    nome: "GPT-6.1 Sol (Equilibrado · Geração 6.1)",
    tier: "recomendado",
    custo_input_1m_usd: 2.0,
    custo_output_1m_usd: 10.0,
    resumo: "Alta precisão em desenhos técnicos e regras comerciais, mais barato na entrada que o 4o.",
  },
  {
    id: "gpt-6.1-terra",
    nome: "GPT-6.1 Terra (Rápido e Econômico)",
    tier: "economico",
    custo_input_1m_usd: 1.0,
    custo_output_1m_usd: 5.0,
    resumo: "Metade do custo do 4o, ideal para alto volume de cotações com geração 6.1.",
  },
  {
    id: "gpt-6.3-astra",
    nome: "GPT-6.3 Astra (Flagship · Máxima Precisão)",
    tier: "premium",
    custo_input_1m_usd: 8.0,
    custo_output_1m_usd: 40.0,
    resumo: "Topo de linha absoluto para conjuntos soldados muito complexos (~3,5x o custo do 4o).",
  },
  {
    id: "gpt-6.2-astra",
    nome: "GPT-6.2 Astra (Alta Precisão · Geração 6.2)",
    tier: "premium",
    custo_input_1m_usd: 8.0,
    custo_output_1m_usd: 40.0,
    resumo: "Raciocínio avançado de geração 6.2 para projetos críticos (~3,5x o custo do 4o).",
  },
  {
    id: "gpt-6-luna",
    nome: "GPT-6 Luna (Ultra Econômico)",
    tier: "economico",
    custo_input_1m_usd: 0.1,
    custo_output_1m_usd: 0.5,
    resumo: "Custo mínimo da geração 6 para listas simples e alto volume.",
  },
  {
    id: "gpt-5.4",
    nome: "GPT-5.4 (Avançado · Geração 5.4)",
    tier: "avancado",
    custo_input_1m_usd: 2.5,
    custo_output_1m_usd: 15.0,
    resumo: "Excelente alternativa caso a geração 6 ainda não esteja liberada na sua conta OpenAI.",
  },
  {
    id: "gpt-5.4-mini",
    nome: "GPT-5.4 Mini (Econômico · Geração 5.4)",
    tier: "economico",
    custo_input_1m_usd: 0.75,
    custo_output_1m_usd: 4.5,
    resumo: "Cerca de 60% mais barato que o 4o, rápido para o dia a dia.",
  },
  {
    id: "gpt-5.2",
    nome: "GPT-5.2 (Raciocínio Profissional)",
    tier: "avancado",
    custo_input_1m_usd: 1.75,
    custo_output_1m_usd: 14.0,
    resumo: "30% mais barato na entrada que o 4o, forte em análise técnica.",
  },
  {
    id: "gpt-5",
    nome: "GPT-5 (Equilibrado · Geração 5)",
    tier: "padrao",
    custo_input_1m_usd: 1.25,
    custo_output_1m_usd: 10.0,
    resumo: "50% mais barato na leitura de PDFs/imagens que o 4o.",
  },
  {
    id: "gpt-4.1",
    nome: "GPT-4.1 (Rápido · Sem Reasoning Longo)",
    tier: "padrao",
    custo_input_1m_usd: 2.0,
    custo_output_1m_usd: 8.0,
    resumo: "20% mais barato que o 4o e segue prompts longos com alta fidelidade.",
  },
  {
    id: "gpt-4o",
    nome: "GPT-4o (Legado)",
    tier: "legado",
    custo_input_1m_usd: 2.5,
    custo_output_1m_usd: 10.0,
    resumo: "Geração anterior mantida apenas para compatibilidade.",
  },
];

export default function ConfiguracaoIATab() {
  const [status, setStatus] = useState<StatusIA | null>(null);
  const [loading, setLoading] = useState(true);

  // Credencial protegida (write-only — nunca exibimos nenhum caractere da chave)
  const [novaChave, setNovaChave] = useState("");
  const [modelo, setModelo] = useState("gpt-6.2-sol");
  const [modeloCustom, setModeloCustom] = useState("");
  const [usarCustom, setUsarCustom] = useState(false);
  const [modelosConta, setModelosConta] = useState<string[]>([]);
  const [sincronizando, setSincronizando] = useState(false);
  const [salvandoCred, setSalvandoCred] = useState(false);
  const [msgCred, setMsgCred] = useState<{ ok: boolean; texto: string } | null>(null);

  // Prompt Mestre Comercial
  const [prompt, setPrompt] = useState("");
  const [promptPadrao, setPromptPadrao] = useState("");
  const [personalizado, setPersonalizado] = useState(false);
  const [salvandoPrompt, setSalvandoPrompt] = useState(false);
  const [msgPrompt, setMsgPrompt] = useState<{ ok: boolean; texto: string } | null>(null);

  async function carregar() {
    setLoading(true);
    try {
      const [stRes, pmRes] = await Promise.all([
        api.fetchAuth(`${API_BASE}/agente-ia/status`),
        api.fetchAuth(`${API_BASE}/agente-ia/prompt-mestre`),
      ]);
      if (stRes.ok) {
        const st: StatusIA = await stRes.json();
        setStatus(st);
        const lista = st.modelos_disponiveis?.length ? st.modelos_disponiveis : MODELOS_FALLBACK;
        if (st.modelo) {
          const existeCatalogo = lista.some((m) => m.id === st.modelo);
          if (existeCatalogo) {
            setModelo(st.modelo);
            setUsarCustom(false);
          } else {
            setModeloCustom(st.modelo);
            setUsarCustom(true);
          }
        }
      }
      if (pmRes.ok) {
        const pm = await pmRes.json();
        const inicial = pm.prompt || pm.padrao || "";
        setPrompt(inicial);
        setPromptPadrao(pm.padrao || "");
        setPersonalizado(Boolean(pm.personalizado));
      }
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    carregar().catch(() => {});
  }, []);

  const modelosCatalogo =
    status?.modelos_disponiveis && status.modelos_disponiveis.length > 0
      ? status.modelos_disponiveis
      : MODELOS_FALLBACK;

  const extrasConta = modelosConta.filter((id) => !modelosCatalogo.some((m) => m.id === id));
  const modeloEfetivo = usarCustom ? modeloCustom.trim() : modelo;
  const modeloSelecionadoInfo = modelosCatalogo.find((m) => m.id === modeloEfetivo) || null;

  async function sincronizarModelosConta() {
    if (sincronizando) return;
    setSincronizando(true);
    setMsgCred(null);
    try {
      const res = await api.fetchAuth(`${API_BASE}/agente-ia/modelos-conta`);
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Não foi possível consultar sua conta OpenAI.");
      const lista: string[] = Array.isArray(data.modelos) ? data.modelos : [];
      setModelosConta(lista);
      setMsgCred({
        ok: true,
        texto: `${lista.length} modelo(s) ativo(s) encontrados na sua conta OpenAI. Modelos liberados estão marcados com ✓ no seletor.`,
      });
    } catch (err) {
      setMsgCred({ ok: false, texto: err instanceof Error ? err.message : "Erro ao consultar modelos da conta." });
    } finally {
      setSincronizando(false);
    }
  }

  async function salvarCredencial() {
    if (salvandoCred) return;
    if (!status?.openai_configurada && !novaChave.trim()) {
      setMsgCred({ ok: false, texto: "Informe uma chave de API válida para ativar o provedor." });
      return;
    }
    if (!modeloEfetivo) {
      setMsgCred({ ok: false, texto: "Selecione ou informe o ID do modelo OpenAI." });
      return;
    }
    setSalvandoCred(true);
    setMsgCred(null);
    try {
      const payload: Record<string, string> = { modelo: modeloEfetivo };
      if (novaChave.trim()) {
        payload.api_key = novaChave.trim();
      }
      const res = await api.fetchAuth(`${API_BASE}/agente-ia/configurar-provedor-local`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Não foi possível salvar a configuração.");
      setNovaChave("");
      setStatus((prev) =>
        prev
          ? {
              ...prev,
              openai_configurada: Boolean(data.openai_configurada),
              modelo: data.modelo || modeloEfetivo,
              origem_credencial: data.origem || prev.origem_credencial,
            }
          : prev
      );
      setMsgCred({
        ok: true,
        texto: payload.api_key
          ? `Credencial protegida no servidor local e modelo ${data.modelo || modeloEfetivo} ativado.`
          : `Modelo atualizado para ${data.modelo || modeloEfetivo} mantendo sua credencial protegida.`,
      });
    } catch (err) {
      setMsgCred({ ok: false, texto: err instanceof Error ? err.message : "Erro ao salvar credencial." });
    } finally {
      setSalvandoCred(false);
    }
  }

  async function removerCredencialLocal() {
    if (!window.confirm("Remover a credencial OpenAI armazenada localmente? O chat IA ficará pausado até nova configuração.")) {
      return;
    }
    setSalvandoCred(true);
    setMsgCred(null);
    try {
      const res = await api.fetchAuth(`${API_BASE}/agente-ia/configurar-provedor-local`, {
        method: "DELETE",
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Erro ao remover credencial.");
      setNovaChave("");
      await carregar();
      setMsgCred({ ok: true, texto: "Credencial local removida com segurança." });
    } catch (err) {
      setMsgCred({ ok: false, texto: err instanceof Error ? err.message : "Erro ao remover credencial." });
    } finally {
      setSalvandoCred(false);
    }
  }

  async function salvarPrompt(textoSalvar: string) {
    if (salvandoPrompt) return;
    setSalvandoPrompt(true);
    setMsgPrompt(null);
    try {
      const res = await api.fetchAuth(`${API_BASE}/agente-ia/prompt-mestre`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ prompt: textoSalvar }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Erro ao salvar Prompt Mestre.");
      setPrompt(data.prompt || "");
      setPersonalizado(Boolean(data.personalizado));
      setMsgPrompt({
        ok: true,
        texto: textoSalvar.trim()
          ? "Prompt comercial salvo e ativo para todos os próximos cálculos."
          : "Prompt comercial padrão restaurado.",
      });
    } catch (err) {
      setMsgPrompt({ ok: false, texto: err instanceof Error ? err.message : "Falha ao salvar prompt." });
    } finally {
      setSalvandoPrompt(false);
    }
  }

  if (loading) {
    return (
      <div className="h-48 flex items-center justify-center">
        <div className="animate-spin rounded-full h-7 w-7 border-2 border-teal-700 border-t-transparent" />
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-6">
      {/* 1. Segurança, Modelo e Provedor de IA */}
      <Card
        header={
          <div className="flex flex-wrap items-center justify-between gap-2 w-full">
            <div className="flex items-center gap-2">
              <Lock className="h-4 w-4 text-teal-700" />
              <span>Provedor de IA, Modelo & Segurança</span>
            </div>
            {status?.openai_configurada ? (
              <span className="inline-flex items-center gap-1.5 rounded-md border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-xs font-semibold text-emerald-800">
                <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" />
                Conectado · {status.modelo} ({status.origem_credencial === "env" ? "Servidor" : "Cofre Local"})
              </span>
            ) : (
              <span className="inline-flex items-center gap-1.5 rounded-md border border-amber-200 bg-amber-50 px-2.5 py-1 text-xs font-semibold text-amber-900">
                <ShieldAlert className="h-3.5 w-3.5 text-amber-600" />
                Não configurado
              </span>
            )}
          </div>
        }
      >
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs text-slate-600 leading-relaxed max-w-3xl">
              A chave da API nunca é enviada ao navegador nem gravada no repositório Git. Você pode alternar entre modelos
              GPT-6.3, GPT-6.2, GPT-6.1, GPT-5 e GPT-4.1 a qualquer momento sem redigitar a chave.
            </p>
            {status?.openai_configurada && (
              <Button
                type="button"
                size="sm"
                variant="outline"
                loading={sincronizando}
                onClick={sincronizarModelosConta}
              >
                <RefreshCw className="h-3.5 w-3.5 mr-1.5" />
                Sincronizar modelos da minha conta
              </Button>
            )}
          </div>

          {status?.permite_configurar_local ? (
            <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-4 space-y-3.5">
              <div className="grid grid-cols-1 md:grid-cols-12 gap-3 items-end">
                <label className="md:col-span-4 text-xs font-semibold text-slate-700">
                  {status.openai_configurada
                    ? "Substituir chave OpenAI (opcional)"
                    : "Nova chave OpenAI (somente escrita)"}
                  <input
                    type="password"
                    autoComplete="new-password"
                    placeholder={
                      status.openai_configurada
                        ? "Deixe em branco para manter a chave atual"
                        : "Cole sua chave de API OpenAI"
                    }
                    value={novaChave}
                    onChange={(e) => setNovaChave(e.target.value)}
                    className="mt-1.5 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-mono text-slate-900 focus:border-teal-600 focus:outline-none"
                  />
                </label>

                <label className="md:col-span-5 text-xs font-semibold text-slate-700">
                  Modelo OpenAI
                  <select
                    value={usarCustom ? "__custom__" : modelo}
                    onChange={(e) => {
                      if (e.target.value === "__custom__") {
                        setUsarCustom(true);
                      } else {
                        setUsarCustom(false);
                        setModelo(e.target.value);
                      }
                    }}
                    className="mt-1.5 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-teal-600 focus:outline-none"
                  >
                    <optgroup label="Catálogo Recomendado (GPT-6 / GPT-5 / GPT-4.1)">
                      {modelosCatalogo.map((m) => {
                        const ativoNaConta = modelosConta.includes(m.id);
                        return (
                          <option key={m.id} value={m.id}>
                            {ativoNaConta ? "✓ " : ""}
                            {m.nome}
                          </option>
                        );
                      })}
                    </optgroup>
                    {extrasConta.length > 0 && (
                      <optgroup label="Outros modelos liberados na sua conta OpenAI">
                        {extrasConta.map((id) => (
                          <option key={id} value={id}>
                            ✓ {id}
                          </option>
                        ))}
                      </optgroup>
                    )}
                    <optgroup label="Avançado">
                      <option value="__custom__">Outro modelo (digitar ID exato da OpenAI)...</option>
                    </optgroup>
                  </select>
                </label>

                <div className="md:col-span-3 flex gap-2">
                  <Button
                    type="button"
                    onClick={salvarCredencial}
                    loading={salvandoCred}
                    className="flex-1"
                  >
                    <Save className="h-3.5 w-3.5 mr-1.5" />
                    Salvar
                  </Button>
                  {status.openai_configurada && status.origem_credencial === "local_file" && (
                    <Button
                      type="button"
                      variant="outline"
                      title="Remover credencial local"
                      disabled={salvandoCred}
                      onClick={removerCredencialLocal}
                      className="px-2.5 text-red-600 hover:bg-red-50 hover:border-red-200"
                    >
                      <Trash2 className="h-4 w-4" />
                    </Button>
                  )}
                </div>
              </div>

              {usarCustom && (
                <label className="block text-xs font-semibold text-slate-700">
                  ID exato do modelo na API OpenAI
                  <input
                    type="text"
                    value={modeloCustom}
                    onChange={(e) => setModeloCustom(e.target.value)}
                    placeholder="Ex: gpt-6.2-sol, gpt-6.1-sol, gpt-6.3-astra..."
                    className="mt-1.5 block w-full max-w-md rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-mono text-slate-900 focus:border-teal-600 focus:outline-none"
                  />
                </label>
              )}

              {modeloSelecionadoInfo && (
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 bg-white px-3.5 py-2.5 text-xs">
                  <div className="flex items-start gap-2 text-slate-700">
                    <Cpu className="h-4 w-4 text-teal-700 shrink-0 mt-0.5" />
                    <div>
                      <strong className="text-slate-900">{modeloSelecionadoInfo.id}</strong>
                      <span className="text-slate-400 mx-1.5">·</span>
                      <span>{modeloSelecionadoInfo.resumo}</span>
                    </div>
                  </div>
                  <div className="text-[11px] font-mono text-slate-500 tabular-nums shrink-0">
                    Entrada: ${modeloSelecionadoInfo.custo_input_1m_usd.toFixed(2)}/1M · Saída: $
                    {modeloSelecionadoInfo.custo_output_1m_usd.toFixed(2)}/1M
                  </div>
                </div>
              )}

              {msgCred && (
                <div
                  className={`flex items-center gap-2 text-xs font-medium ${
                    msgCred.ok ? "text-emerald-700" : "text-red-700"
                  }`}
                >
                  {msgCred.ok ? (
                    <CheckCircle2 className="h-4 w-4 shrink-0" />
                  ) : (
                    <AlertTriangle className="h-4 w-4 shrink-0" />
                  )}
                  <span>{msgCred.texto}</span>
                </div>
              )}
            </div>
          ) : (
            <div className="rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 text-xs text-slate-600">
              Em produção, a credencial e o modelo são gerenciados exclusivamente via variáveis de ambiente no servidor
              (<code className="font-mono text-slate-800">OPENAI_API_KEY</code> e{" "}
              <code className="font-mono text-slate-800">AGENTE_IA_MODELO</code>).
            </div>
          )}
        </div>
      </Card>

      {/* 2. Prompt Mestre Comercial */}
      <Card
        header={
          <div className="flex flex-wrap items-center justify-between gap-2 w-full">
            <div>
              <span>Prompt Mestre Comercial</span>
              <span className="ml-2 inline-flex items-center rounded-md bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">
                {personalizado ? "Personalizado" : "Padrão"}
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Button
                type="button"
                size="sm"
                variant="ghost"
                disabled={salvandoPrompt || !prompt}
                onClick={() => {
                  setPrompt("");
                  setMsgPrompt(null);
                }}
              >
                Limpar
              </Button>
              {(personalizado || prompt.trim() !== promptPadrao.trim()) && (
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  disabled={salvandoPrompt}
                  onClick={() => salvarPrompt("")}
                >
                  <RotateCcw className="h-3.5 w-3.5 mr-1.5" />
                  Restaurar Padrão
                </Button>
              )}
              <Button
                type="button"
                size="sm"
                loading={salvandoPrompt}
                disabled={!prompt.trim()}
                onClick={() => salvarPrompt(prompt)}
              >
                <Save className="h-3.5 w-3.5 mr-1.5" />
                Salvar Prompt
              </Button>
            </div>
          </div>
        }
      >
        <div className="space-y-3">
          <p className="text-xs text-slate-600">
            Regras de pesquisa de matéria-prima, custos/hora e formação de preço enviadas automaticamente em toda cotação.
            Edite livremente ou clique em <strong>Limpar</strong> para colar um novo prompt. A política de calibração de
            tempos (preparação fixa do lote + execução unitária, bloqueio de processos duplicados e conferência matemática
            determinística) permanece ativa no backend.
          </p>
          <textarea
            rows={14}
            value={prompt}
            onChange={(e) => {
              setPrompt(e.target.value);
              if (msgPrompt) setMsgPrompt(null);
            }}
            placeholder="Digite ou cole aqui o seu prompt comercial (regras de materiais, processos, custos/hora e fórmula de preço)..."
            className="block w-full rounded-lg border border-slate-300 bg-white p-3.5 font-mono text-xs text-slate-800 leading-relaxed focus:border-teal-600 focus:ring-2 focus:ring-teal-600/15 focus:outline-none"
          />
          <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
            <span className="text-slate-400 tabular-nums">
              {prompt.length.toLocaleString("pt-BR")} / 30.000 caracteres
            </span>
            {msgPrompt && (
              <p className={`text-xs font-medium ${msgPrompt.ok ? "text-emerald-700" : "text-red-700"}`}>
                {msgPrompt.texto}
              </p>
            )}
          </div>
        </div>
      </Card>

      {/* 3. Base de Conhecimento e Calibrações Permanentes */}
      <CentralMemoria />
    </div>
  );
}
