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
} from "lucide-react";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

type StatusIA = {
  habilitado: boolean;
  openai_configurada: boolean;
  modelo: string | null;
  origem_credencial: string | null;
  permite_configurar_local: boolean;
  ocr_disponivel: boolean;
  idioma_ocr: string | null;
};

export default function ConfiguracaoIATab() {
  const [status, setStatus] = useState<StatusIA | null>(null);
  const [loading, setLoading] = useState(true);

  // Credencial protegida (write-only — nunca exibimos nenhum caractere da chave)
  const [novaChave, setNovaChave] = useState("");
  const [modelo, setModelo] = useState("gpt-4o");
  const [salvandoCred, setSalvandoCred] = useState(false);
  const [msgCred, setMsgCred] = useState<{ ok: boolean; texto: string } | null>(null);

  // Prompt Mestre FF Caldeiraria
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
        if (st.modelo) setModelo(st.modelo);
      }
      if (pmRes.ok) {
        const pm = await pmRes.json();
        setPrompt(pm.prompt || "");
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

  async function salvarCredencial() {
    if (salvandoCred) return;
    if (!status?.openai_configurada && !novaChave.trim()) {
      setMsgCred({ ok: false, texto: "Informe uma chave de API válida para ativar o provedor." });
      return;
    }
    setSalvandoCred(true);
    setMsgCred(null);
    try {
      const payload: Record<string, string> = { modelo };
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
              modelo: data.modelo || modelo,
              origem_credencial: data.origem_credencial || prev.origem_credencial,
            }
          : prev
      );
      setMsgCred({
        ok: true,
        texto: payload.api_key
          ? `Credencial protegida no servidor local e modelo ${data.modelo || modelo} ativado.`
          : `Modelo atualizado para ${data.modelo || modelo} mantendo a credencial protegida.`,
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
          ? "Prompt Mestre salvo e ativo para todos os próximos cálculos."
          : "Prompt Mestre original da FF Caldeiraria restaurado.",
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
      {/* 1. Segurança e Provedor de IA */}
      <Card
        header={
          <div className="flex flex-wrap items-center justify-between gap-2 w-full">
            <div className="flex items-center gap-2">
              <Lock className="h-4 w-4 text-teal-700" />
              <span>Provedor de IA & Segurança de Credencial</span>
            </div>
            {status?.openai_configurada ? (
              <span className="inline-flex items-center gap-1.5 rounded-md border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-xs font-semibold text-emerald-800">
                <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" />
                Conectado · Credencial Protegida ({status.origem_credencial === "ambiente" ? "Variável do Servidor" : "Cofre Local"})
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
          <p className="text-xs text-slate-600 leading-relaxed">
            A chave da API nunca é enviada ao navegador nem gravada no repositório Git. Todas as chamadas à OpenAI
            acontecem exclusivamente no backend autenticado.
          </p>

          {status?.permite_configurar_local ? (
            <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-4 space-y-3">
              <div className="grid grid-cols-1 md:grid-cols-12 gap-3 items-end">
                <label className="md:col-span-6 text-xs font-semibold text-slate-700">
                  {status.openai_configurada ? "Substituir chave OpenAI (opcional — campo somente escrita)" : "Nova chave OpenAI (somente escrita)"}
                  <input
                    type="password"
                    autoComplete="new-password"
                    placeholder={status.openai_configurada ? "Deixe em branco para manter a chave atual protegida" : "Cole sua chave de API OpenAI"}
                    value={novaChave}
                    onChange={(e) => setNovaChave(e.target.value)}
                    className="mt-1.5 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-mono text-slate-900 focus:border-teal-600 focus:outline-none"
                  />
                </label>

                <label className="md:col-span-3 text-xs font-semibold text-slate-700">
                  Modelo ativo
                  <select
                    value={modelo}
                    onChange={(e) => setModelo(e.target.value)}
                    className="mt-1.5 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-teal-600 focus:outline-none"
                  >
                    <option value="gpt-4o">gpt-4o (Recomendado)</option>
                    <option value="gpt-4.1">gpt-4.1</option>
                    <option value="gpt-4o-mini">gpt-4o-mini</option>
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
                  {status.openai_configurada && status.origem_credencial === "local" && (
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

              {msgCred && (
                <div
                  className={`flex items-center gap-2 text-xs font-medium ${
                    msgCred.ok ? "text-emerald-700" : "text-red-700"
                  }`}
                >
                  {msgCred.ok ? <CheckCircle2 className="h-4 w-4 shrink-0" /> : <AlertTriangle className="h-4 w-4 shrink-0" />}
                  <span>{msgCred.texto}</span>
                </div>
              )}
            </div>
          ) : (
            <div className="rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 text-xs text-slate-600">
              Em ambiente de produção, a credencial é gerenciada exclusivamente via variável de ambiente protegida no servidor
              (<code className="font-mono text-slate-800">OPENAI_API_KEY</code>) e não pode ser alterada pela interface web.
            </div>
          )}
        </div>
      </Card>

      {/* 2. Prompt Mestre FF Caldeiraria */}
      <Card
        header={
          <div className="flex flex-wrap items-center justify-between gap-2 w-full">
            <div>
              <span>Prompt Mestre Comercial · FF Caldeiraria</span>
              <span className="ml-2 inline-flex items-center rounded-md bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">
                {personalizado ? "Personalizado" : "Padrão FF"}
              </span>
            </div>
            <div className="flex items-center gap-2">
              {personalizado && (
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  disabled={salvandoPrompt}
                  onClick={() => salvarPrompt("")}
                >
                  <RotateCcw className="h-3.5 w-3.5 mr-1.5" />
                  Restaurar Padrão FF
                </Button>
              )}
              <Button
                type="button"
                size="sm"
                loading={salvandoPrompt}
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
            A política de calibração de tempos (separação entre preparação fixa do lote e execução unitária, bloqueio de
            processos duplicados e conferência matemática determinística) permanece ativa automaticamente no backend.
          </p>
          <textarea
            rows={14}
            value={prompt || promptPadrao}
            onChange={(e) => setPrompt(e.target.value)}
            className="block w-full rounded-lg border border-slate-300 bg-white p-3.5 font-mono text-xs text-slate-800 leading-relaxed focus:border-teal-600 focus:ring-2 focus:ring-teal-600/15 focus:outline-none"
          />
          {msgPrompt && (
            <p className={`text-xs font-medium ${msgPrompt.ok ? "text-emerald-700" : "text-red-700"}`}>
              {msgPrompt.texto}
            </p>
          )}
        </div>
      </Card>

      {/* 3. Base de Conhecimento e Calibrações Permanentes */}
      <CentralMemoria />
    </div>
  );
}
