"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  Paperclip,
  Send,
  FileDown,
  FileText,
  Image as ImageIcon,
  Settings2,
  RotateCcw,
  KeyRound,
  Globe,
  CheckCircle2,
  AlertTriangle,
  X,
  ExternalLink,
} from "lucide-react";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

type ComponenteMP = {
  especificacao: string;
  formato_comercial: string;
  consumo_bruto: string;
  preco_unitario_pesquisado: string;
  fonte_preco: string;
  custo_lote: number;
};

type ProcessoMem = {
  processo: string;
  tempo_unitario_min: number;
  tempo_total_min: number;
  custo_hora: number;
  custo_lote: number;
  justificativa: string;
  preparacao_lote_min?: number | null;
  execucao_unitaria_min?: number | null;
  origem_tempo?: "estimativa_tecnica" | "medicao_informada";
  referencia_tempo?: string;
};

type ItemMemoria = {
  item: number;
  codigo: string;
  descricao: string;
  titulo_comercial: string;
  dimensao_exibicao: string;
  quantidade: number;
  material_principal: string;
  espessura_mm: number;
  aproveitamento_e_perdas: string;
  componentes_mp: ComponenteMP[];
  processos: ProcessoMem[];
  custo_mp_lote: number;
  custo_processos_lote: number;
  tempo_total_fabricacao_min?: number;
  demais_custos_lote: number;
  demais_custos_detalhe: string;
  custo_direto_lote: number;
  reserva_tecnica_lote: number;
  lucro_lote: number;
  impostos_lote: number;
  valor_unitario: number;
  valor_total: number;
};

type MemoriaCalculo = {
  parametros: {
    reserva_tecnica_pct: number;
    lucro_pct: number;
    impostos_pct: number;
    divisor_impostos: number;
    formula: string;
  };
  totais: {
    custo_mp: number;
    custo_processos: number;
    demais_custos: number;
    custo_direto: number;
    reserva_tecnica: number;
    lucro: number;
    impostos: number;
    preco_venda_total: number;
  };
  divergencias_tecnicas: string[];
  itens: ItemMemoria[];
};

type OrcamentoResumo = {
  id: string;
  numero: string;
  status: string;
  cliente_nome: string;
  total_preco: number;
  total_nf: number;
};

type AnexoPreview = {
  file: File;
  previewUrl: string | null;
};

type MensagemChat = {
  id: string;
  role: "user" | "assistant";
  texto: string;
  anexosNomes?: string[];
  anexosThumbs?: string[];
  usouWeb?: boolean;
  orcamento?: OrcamentoResumo | null;
  memoria?: MemoriaCalculo | null;
  erro?: boolean;
};

const brl = (v: number) =>
  (Number.isFinite(v) ? v : 0).toLocaleString("pt-BR", { style: "currency", currency: "BRL" });

export default function ChatOrcamentistaFF() {
  // Status da chave OpenAI
  const [openaiConfigurada, setOpenaiConfigurada] = useState<boolean | null>(null);
  const [permiteConfigLocal, setPermiteConfigLocal] = useState(false);
  const [chaveMascarada, setChaveMascarada] = useState<string | null>(null);
  const [modeloAtivo, setModeloAtivo] = useState("gpt-4o");
  const [chaveInput, setChaveInput] = useState("");
  const [modeloInput, setModeloInput] = useState("gpt-4o");
  const [salvandoChave, setSalvandoChave] = useState(false);
  const [abrirConfigIA, setAbrirConfigIA] = useState(false);

  // Prompt Mestre FF Caldeiraria (editável pelo usuário)
  const [promptMestre, setPromptMestre] = useState("");
  const [promptPadrao, setPromptPadrao] = useState("");
  const [promptPersonalizado, setPromptPersonalizado] = useState(false);
  const [abrirPrompt, setAbrirPrompt] = useState(false);
  const [salvandoPrompt, setSalvandoPrompt] = useState(false);
  const [avisoPrompt, setAvisoPrompt] = useState<string | null>(null);

  // Estado da conversa e orçamento ativo da sessão
  const [mensagens, setMensagens] = useState<MensagemChat[]>([]);
  const [estadoOrcamento, setEstadoOrcamento] = useState<unknown>(null);
  const [orcamentoAtivo, setOrcamentoAtivo] = useState<OrcamentoResumo | null>(null);
  const [clienteNome, setClienteNome] = useState("");

  // Composer
  const [texto, setTexto] = useState("");
  const [anexos, setAnexos] = useState<AnexoPreview[]>([]);
  const [enviando, setEnviando] = useState(false);
  const [arrastando, setArrastando] = useState(false);

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const fimChatRef = useRef<HTMLDivElement | null>(null);
  const printSeqRef = useRef(1);

  useEffect(() => {
    const token = localStorage.getItem("token");
    if (!token) return;
    const headers = { Authorization: "Bearer " + token };

    fetch(`${API_BASE}/agente-ia/status`, { headers })
      .then((r) => (r.ok ? r.json() : null))
      .then((st) => {
        if (!st) return;
        const ok = Boolean(st.openai_configurada);
        setOpenaiConfigurada(ok);
        setPermiteConfigLocal(Boolean(st.permite_configurar_local));
        setChaveMascarada(st.chave_mascarada || null);
        if (st.modelo) {
          setModeloAtivo(st.modelo);
          setModeloInput(st.modelo);
        }
        if (!ok && st.permite_configurar_local) {
          setAbrirConfigIA(true);
        }
      })
      .catch(() => {});

    fetch(`${API_BASE}/agente-ia/prompt-mestre`, { headers })
      .then((r) => (r.ok ? r.json() : null))
      .then((pm) => {
        if (!pm) return;
        setPromptMestre(pm.prompt || "");
        setPromptPadrao(pm.padrao || "");
        setPromptPersonalizado(Boolean(pm.personalizado));
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    fimChatRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [mensagens, enviando]);

  function adicionarArquivos(novos: File[]) {
    if (!novos.length) return;
    const preparados: AnexoPreview[] = novos.map((file) => ({
      file,
      previewUrl: file.type.startsWith("image/") ? URL.createObjectURL(file) : null,
    }));
    setAnexos((prev) => [...prev, ...preparados].slice(0, 30));
  }

  function removerAnexo(idx: number) {
    setAnexos((prev) => {
      const alvo = prev[idx];
      if (alvo?.previewUrl) URL.revokeObjectURL(alvo.previewUrl);
      return prev.filter((_, i) => i !== idx);
    });
  }

  function handlePaste(e: React.ClipboardEvent) {
    const items = Array.from(e.clipboardData?.items || []);
    const imagensColadas: File[] = [];
    for (const item of items) {
      if (item.kind === "file" && item.type.startsWith("image/")) {
        const blob = item.getAsFile();
        if (blob) {
          const ext = blob.type.includes("jpeg") ? "jpg" : blob.type.includes("webp") ? "webp" : "png";
          const nome = `print-lista-${printSeqRef.current++}.${ext}`;
          imagensColadas.push(new File([blob], nome, { type: blob.type }));
        }
      }
    }
    if (imagensColadas.length > 0) {
      adicionarArquivos(imagensColadas);
    }
  }

  async function salvarChave() {
    if (!chaveInput.trim() || salvandoChave) return;
    setSalvandoChave(true);
    try {
      const token = localStorage.getItem("token");
      if (!token) throw new Error("Sessão expirada.");
      const res = await fetch(`${API_BASE}/agente-ia/configurar-provedor-local`, {
        method: "POST",
        headers: {
          Authorization: "Bearer " + token,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ api_key: chaveInput.trim(), modelo: modeloInput }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Chave inválida.");
      setOpenaiConfigurada(true);
      setChaveMascarada(data.chave_mascarada || "configurada");
      setModeloAtivo(data.modelo || modeloInput);
      setChaveInput("");
      setAbrirConfigIA(false);
    } catch (e) {
      alert(e instanceof Error ? e.message : "Erro ao salvar chave OpenAI.");
    } finally {
      setSalvandoChave(false);
    }
  }

  async function salvarPrompt(textoSalvar: string) {
    if (salvandoPrompt) return;
    setSalvandoPrompt(true);
    setAvisoPrompt(null);
    try {
      const token = localStorage.getItem("token");
      if (!token) throw new Error("Sessão expirada.");
      const res = await fetch(`${API_BASE}/agente-ia/prompt-mestre`, {
        method: "PUT",
        headers: {
          Authorization: "Bearer " + token,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ prompt: textoSalvar }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Erro ao salvar prompt.");
      setPromptMestre(data.prompt);
      setPromptPersonalizado(Boolean(data.personalizado));
      setAvisoPrompt(textoSalvar.trim() ? "Prompt salvo para todos os próximos cálculos." : "Prompt original FF Caldeiraria restaurado.");
    } catch (e) {
      setAvisoPrompt(e instanceof Error ? e.message : "Falha ao salvar prompt.");
    } finally {
      setSalvandoPrompt(false);
    }
  }

  function reiniciarConversa() {
    anexos.forEach((a) => a.previewUrl && URL.revokeObjectURL(a.previewUrl));
    setMensagens([]);
    setEstadoOrcamento(null);
    setOrcamentoAtivo(null);
    setClienteNome("");
    setTexto("");
    setAnexos([]);
  }

  function abrirPDF(orcId: string, rota: "html" | "relatorio-html") {
    const token = localStorage.getItem("token") || "";
    const extra = rota === "html" ? "&exibir_processos=false" : "";
    window.open(`${API_BASE}/orcamentos/${orcId}/${rota}?token=${encodeURIComponent(token)}${extra}`, "_blank");
  }

  async function enviarMensagem() {
    if (enviando) return;
    if (!texto.trim() && anexos.length === 0) return;

    const textoEnvio = texto.trim();
    const anexosEnvio = [...anexos];
    const thumbsUsuario = anexosEnvio.filter((a) => a.previewUrl).map((a) => a.previewUrl!);

    const msgUser: MensagemChat = {
      id: crypto.randomUUID(),
      role: "user",
      texto: textoEnvio || "Segue(m) desenho(s) / lista em anexo para cálculo completo do orçamento.",
      anexosNomes: anexosEnvio.map((a) => a.file.name),
      anexosThumbs: thumbsUsuario,
    };

    const historicoAnterior = mensagens
      .filter((m) => !m.erro)
      .slice(-10)
      .map((m) => ({ role: m.role, content: m.texto }));

    setMensagens((prev) => [...prev, msgUser]);
    setTexto("");
    setAnexos([]);
    setEnviando(true);

    try {
      const token = localStorage.getItem("token");
      if (!token) throw new Error("Sua sessão expirou. Faça login novamente.");

      const body = new FormData();
      body.append("mensagem", textoEnvio);
      body.append("historico_json", JSON.stringify(historicoAnterior));
      if (estadoOrcamento) {
        body.append("estado_orcamento_json", JSON.stringify(estadoOrcamento));
      }
      if (orcamentoAtivo?.id) {
        body.append("orcamento_id", orcamentoAtivo.id);
      }
      if (clienteNome.trim()) {
        body.append("cliente_nome", clienteNome.trim());
      }
      if (promptMestre.trim()) {
        body.append("prompt_mestre", promptMestre.trim());
      }
      anexosEnvio.forEach((a) => body.append("arquivos", a.file));

      const res = await fetch(`${API_BASE}/agente-ia/chat-orcamento`, {
        method: "POST",
        headers: { Authorization: "Bearer " + token },
        body,
        signal: AbortSignal.timeout(260000),
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(typeof data.detail === "string" ? data.detail : "Não foi possível concluir o cálculo no chat.");
      }

      if (data.estado_orcamento) {
        setEstadoOrcamento(data.estado_orcamento);
      }
      if (data.orcamento) {
        setOrcamentoAtivo(data.orcamento as OrcamentoResumo);
        if (!clienteNome.trim() && data.orcamento.cliente_nome && data.orcamento.cliente_nome !== "Cliente Industrial") {
          setClienteNome(data.orcamento.cliente_nome);
        }
      }

      const msgBot: MensagemChat = {
        id: crypto.randomUUID(),
        role: "assistant",
        texto: data.resposta_chat || "Orçamento calculado conforme critérios da FF Caldeiraria.",
        usouWeb: Boolean(data.usou_pesquisa_web),
        orcamento: (data.orcamento as OrcamentoResumo) || null,
        memoria: (data.memoria_calculo as MemoriaCalculo) || null,
      };
      setMensagens((prev) => [...prev, msgBot]);
    } catch (e) {
      setMensagens((prev) => [
        ...prev,
        {
          id: crypto.randomUUID(),
          role: "assistant",
          texto: e instanceof Error ? e.message : "Erro ao processar solicitação.",
          erro: true,
        },
      ]);
    } finally {
      setEnviando(false);
    }
  }

  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        setArrastando(true);
      }}
      onDragLeave={() => setArrastando(false)}
      onDrop={(e) => {
        e.preventDefault();
        setArrastando(false);
        const dropped = Array.from(e.dataTransfer.files || []);
        adicionarArquivos(dropped);
      }}
      className={`flex flex-col rounded-2xl border bg-white shadow-sm overflow-hidden transition-colors ${
        arrastando ? "border-teal-600 ring-2 ring-teal-500/30" : "border-slate-200"
      }`}
    >
      {/* Barra Superior Compacta estilo ChatGPT */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-slate-50/80 px-4 py-3">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-base font-bold text-slate-900">Chat Orçamentista · FF Caldeiraria</h1>
          {openaiConfigurada ? (
            <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2.5 py-0.5 text-xs font-semibold text-emerald-800">
              <Globe className="h-3.5 w-3.5" /> {modeloAtivo} + Pesquisa Web
            </span>
          ) : (
            <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2.5 py-0.5 text-xs font-semibold text-amber-900">
              Chave OpenAI pendente
            </span>
          )}
          {orcamentoAtivo && (
            <span className="inline-flex items-center gap-1 rounded-full bg-teal-700 px-2.5 py-0.5 text-xs font-semibold text-white">
              {orcamentoAtivo.numero} · {brl(orcamentoAtivo.total_preco)}
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setAbrirPrompt((v) => !v)}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-semibold cursor-pointer ${
              abrirPrompt
                ? "border-teal-700 bg-teal-700 text-white"
                : "border-slate-300 bg-white text-slate-700 hover:bg-slate-100"
            }`}
          >
            <Settings2 className="h-3.5 w-3.5" />
            Prompt FF Caldeiraria {promptPersonalizado ? "(Editado)" : ""}
          </button>

          {permiteConfigLocal && (
            <button
              type="button"
              onClick={() => setAbrirConfigIA((v) => !v)}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100 cursor-pointer"
            >
              <KeyRound className="h-3.5 w-3.5" />
              {openaiConfigurada ? chaveMascarada || "Chave IA" : "Configurar Chave"}
            </button>
          )}

          {mensagens.length > 0 && (
            <button
              type="button"
              onClick={reiniciarConversa}
              disabled={enviando}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-40 cursor-pointer"
            >
              <RotateCcw className="h-3.5 w-3.5" /> Novo Orçamento
            </button>
          )}
        </div>
      </div>

      {/* Painel recolhível de Chave OpenAI */}
      {permiteConfigLocal && abrirConfigIA && (
        <div className="border-b border-teal-200 bg-teal-50/50 px-4 py-3 space-y-2">
          <div className="grid sm:grid-cols-12 gap-2 items-end">
            <label className="text-xs font-medium text-slate-700 sm:col-span-7">
              Chave da API OpenAI (salva apenas neste computador, fora do Git)
              <input
                type="password"
                placeholder="sk-proj-..."
                value={chaveInput}
                onChange={(e) => setChaveInput(e.target.value)}
                className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-mono"
              />
            </label>
            <label className="text-xs font-medium text-slate-700 sm:col-span-3">
              Modelo
              <select
                value={modeloInput}
                onChange={(e) => setModeloInput(e.target.value)}
                className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm"
              >
                <option value="gpt-4o">gpt-4o (Recomendado)</option>
                <option value="gpt-4.1">gpt-4.1</option>
                <option value="gpt-4o-mini">gpt-4o-mini</option>
              </select>
            </label>
            <button
              type="button"
              disabled={!chaveInput.trim() || salvandoChave}
              onClick={salvarChave}
              className="sm:col-span-2 rounded-lg bg-teal-700 px-3 py-1.5 text-sm font-semibold text-white hover:bg-teal-800 disabled:opacity-40 cursor-pointer"
            >
              {salvandoChave ? "Salvando..." : "Salvar Chave"}
            </button>
          </div>
        </div>
      )}

      {/* Painel recolhível do Prompt Mestre FF Caldeiraria */}
      {abrirPrompt && (
        <div className="border-b border-slate-200 bg-slate-50 px-4 py-3 space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <strong className="text-xs font-bold uppercase tracking-wider text-slate-800">
                Prompt Mestre do Chat (FF Caldeiraria)
              </strong>
              <p className="text-xs text-slate-500">
                Este prompt é enviado automaticamente em todos os orçamentos. Você pode ajustar valores/hora, margens ou regras e salvar.
              </p>
            </div>
            <div className="flex items-center gap-2">
              {promptPersonalizado && (
                <button
                  type="button"
                  disabled={salvandoPrompt}
                  onClick={() => salvarPrompt("")}
                  className="rounded-lg border border-slate-300 bg-white px-3 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
                >
                  Restaurar Padrão FF
                </button>
              )}
              <button
                type="button"
                disabled={salvandoPrompt}
                onClick={() => salvarPrompt(promptMestre)}
                className="rounded-lg bg-teal-700 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-teal-800"
              >
                {salvandoPrompt ? "Salvando..." : "Salvar Prompt"}
              </button>
            </div>
          </div>
          <textarea
            rows={10}
            value={promptMestre || promptPadrao}
            onChange={(e) => setPromptMestre(e.target.value)}
            className="block w-full rounded-xl border border-slate-300 bg-white p-3 font-mono text-xs text-slate-800 leading-relaxed"
          />
          {avisoPrompt && <p className="text-xs font-medium text-teal-800">{avisoPrompt}</p>}
        </div>
      )}

      {/* Área de Mensagens do Chat */}
      <div className="flex-1 min-h-[440px] max-h-[68vh] overflow-y-auto p-4 sm:p-6 space-y-5 bg-slate-50/30">
        {mensagens.length === 0 ? (
          <div className="max-w-2xl mx-auto my-8 rounded-2xl border border-dashed border-slate-300 bg-white p-6 text-center space-y-3">
            <h2 className="text-lg font-bold text-slate-900">
              Jogue os desenhos, pasta ZIP, lista ou print — igual no ChatGPT
            </h2>
            <p className="text-sm text-slate-600 leading-relaxed">
              Anexe PDFs dos desenhos (ou <code className="bg-slate-100 px-1 rounded">.zip</code>), cole a lista de peças ou aperte{" "}
              <kbd className="rounded border bg-slate-100 px-1.5 py-0.5 text-xs font-semibold">Ctrl+V</kbd> para colar um print da tabela.
              A IA pesquisa os preços comerciais na internet (chapas, tubos, barras, perfis, fixadores), calcula todos os processos pela fórmula da{" "}
              <strong>FF Caldeiraria</strong> e já entrega o <strong>PDF oficial pronto</strong>.
            </p>
            <div className="flex flex-wrap justify-center gap-2 pt-2 text-xs text-slate-500">
              <span className="rounded-full bg-slate-100 px-3 py-1">PDFs + Pastas .ZIP</span>
              <span className="rounded-full bg-slate-100 px-3 py-1">Prints Ctrl+V / PNG / JPG</span>
              <span className="rounded-full bg-slate-100 px-3 py-1">Chapas, Tubos, Barras e Conjuntos</span>
              <span className="rounded-full bg-slate-100 px-3 py-1">Pesquisa de Preços na Web</span>
            </div>
          </div>
        ) : (
          mensagens.map((m) =>
            m.role === "user" ? (
              <div key={m.id} className="flex justify-end">
                <div className="max-w-2xl rounded-2xl bg-slate-900 text-white px-4 py-3 space-y-2 shadow-sm">
                  {m.anexosThumbs && m.anexosThumbs.length > 0 && (
                    <div className="flex flex-wrap gap-2">
                      {m.anexosThumbs.map((url, idx) => (
                        <img
                          key={idx}
                          src={url}
                          alt="Print enviado"
                          className="h-24 w-auto rounded-lg border border-white/20 object-cover"
                        />
                      ))}
                    </div>
                  )}
                  {m.anexosNomes && m.anexosNomes.length > 0 && (
                    <div className="flex flex-wrap gap-1.5">
                      {m.anexosNomes.map((nome, idx) => (
                        <span
                          key={idx}
                          className="inline-flex items-center gap-1 rounded-md bg-white/15 px-2 py-0.5 text-xs font-medium"
                        >
                          <FileText className="h-3 w-3" /> {nome}
                        </span>
                      ))}
                    </div>
                  )}
                  <p className="text-sm whitespace-pre-wrap">{m.texto}</p>
                </div>
              </div>
            ) : (
              <div key={m.id} className="flex justify-start">
                <div
                  className={`w-full max-w-4xl rounded-2xl border p-4 sm:p-5 space-y-4 shadow-sm ${
                    m.erro ? "border-red-200 bg-red-50 text-red-900" : "border-slate-200 bg-white text-slate-900"
                  }`}
                >
                  {/* Cartão do PDF Oficial Pronto no topo da resposta */}
                  {m.orcamento && (
                    <div className="rounded-xl border-2 border-emerald-500 bg-emerald-50/80 p-4 space-y-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2 text-emerald-950">
                          <CheckCircle2 className="h-5 w-5 text-emerald-600 shrink-0" />
                          <div>
                            <strong className="text-sm sm:text-base">
                              Orçamento {m.orcamento.numero} pronto — Total: {brl(m.orcamento.total_preco)}
                            </strong>
                            <span className="block text-xs text-emerald-800">
                              Cliente: {m.orcamento.cliente_nome}
                              {m.usouWeb ? " · Preços comerciais pesquisados na internet" : ""}
                            </span>
                          </div>
                        </div>
                      </div>
                      <div className="flex flex-wrap gap-2">
                        <button
                          type="button"
                          onClick={() => abrirPDF(m.orcamento!.id, "html")}
                          className="inline-flex items-center gap-1.5 rounded-xl bg-teal-700 px-4 py-2.5 text-xs sm:text-sm font-bold text-white shadow-sm hover:bg-teal-800 cursor-pointer"
                        >
                          <FileDown className="h-4 w-4" /> Baixar PDF do Orçamento (Layout Oficial)
                        </button>
                        <button
                          type="button"
                          onClick={() => abrirPDF(m.orcamento!.id, "relatorio-html")}
                          className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900 px-4 py-2.5 text-xs sm:text-sm font-semibold text-white hover:bg-slate-800 cursor-pointer"
                        >
                          <FileDown className="h-4 w-4" /> PDF Memória Discriminada + Tempos (Pág. 2)
                        </button>
                        <Link
                          href={`/orcamentos/${encodeURIComponent(m.orcamento.id)}`}
                          className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-xs sm:text-sm font-semibold text-slate-800 hover:bg-slate-50"
                        >
                          <ExternalLink className="h-4 w-4" /> Abrir no Sistema
                        </Link>
                      </div>
                    </div>
                  )}

                  {/* Texto explicativo do assistente */}
                  <p className="text-sm leading-relaxed whitespace-pre-wrap">{m.texto}</p>

                  {/* Alertas / Divergências técnicas */}
                  {m.memoria && m.memoria.divergencias_tecnicas.length > 0 && (
                    <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 space-y-1">
                      <div className="flex items-center gap-1.5 text-xs font-bold text-amber-900">
                        <AlertTriangle className="h-4 w-4 text-amber-600" />
                        Observações / Divergências Técnicas Identificadas
                      </div>
                      <ul className="list-disc pl-5 text-xs text-amber-900 space-y-0.5">
                        {m.memoria.divergencias_tecnicas.map((d, i) => (
                          <li key={i}>{d}</li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {/* Tabela Resumo do Orçamento (Padrão Página 1) */}
                  {m.memoria && m.memoria.itens.length > 0 && (
                    <div className="space-y-3">
                      <div className="overflow-x-auto rounded-xl border border-slate-200">
                        <table className="w-full text-left text-xs">
                          <thead className="bg-slate-900 text-white">
                            <tr>
                              <th className="px-3 py-2 text-center">Item</th>
                              <th className="px-3 py-2">Código</th>
                              <th className="px-3 py-2">Descrição</th>
                              <th className="px-3 py-2 text-center">Qtd</th>
                              <th className="px-3 py-2 text-right">Valor Unit.</th>
                              <th className="px-3 py-2 text-right">Valor Total</th>
                            </tr>
                          </thead>
                          <tbody>
                            {m.memoria.itens.map((it) => (
                              <tr key={it.item} className="border-t border-slate-200 even:bg-slate-50">
                                <td className="px-3 py-2 text-center font-semibold">{it.item}</td>
                                <td className="px-3 py-2 font-mono">{it.codigo}</td>
                                <td className="px-3 py-2 font-medium">{it.descricao}</td>
                                <td className="px-3 py-2 text-center">{it.quantidade}</td>
                                <td className="px-3 py-2 text-right whitespace-nowrap">{brl(it.valor_unitario)}</td>
                                <td className="px-3 py-2 text-right font-bold whitespace-nowrap">{brl(it.valor_total)}</td>
                              </tr>
                            ))}
                            <tr className="border-t-2 border-slate-300 bg-slate-100 font-bold text-slate-900">
                              <td colSpan={5} className="px-3 py-2.5 text-right">
                                VALOR GERAL DO ORÇAMENTO:
                              </td>
                              <td className="px-3 py-2.5 text-right whitespace-nowrap">
                                {brl(m.memoria.totais.preco_venda_total)}
                              </td>
                            </tr>
                          </tbody>
                        </table>
                      </div>

                      {/* Memória de Cálculo Discriminada (Todos os valores destrinchados) */}
                      <details open className="rounded-xl border border-slate-200 bg-slate-50/70 p-3.5 text-xs space-y-3">
                        <summary className="cursor-pointer font-bold text-slate-800">
                          Memória de Cálculo Discriminada ({m.memoria.parametros.formula})
                        </summary>

                        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 pt-1">
                          <div className="rounded-lg bg-white p-2 border border-slate-200">
                            <span className="text-slate-500 block">Matéria-Prima Total</span>
                            <strong>{brl(m.memoria.totais.custo_mp)}</strong>
                          </div>
                          <div className="rounded-lg bg-white p-2 border border-slate-200">
                            <span className="text-slate-500 block">Processos / Fabricação</span>
                            <strong>{brl(m.memoria.totais.custo_processos)}</strong>
                          </div>
                          <div className="rounded-lg bg-white p-2 border border-slate-200">
                            <span className="text-slate-500 block">
                              Demais + Reserva ({m.memoria.parametros.reserva_tecnica_pct}%)
                            </span>
                            <strong>
                              {brl(m.memoria.totais.demais_custos + m.memoria.totais.reserva_tecnica)}
                            </strong>
                          </div>
                          <div className="rounded-lg bg-white p-2 border border-slate-200">
                            <span className="text-slate-500 block">
                              Lucro ({m.memoria.parametros.lucro_pct}%) + Imp. ({m.memoria.parametros.impostos_pct}%)
                            </span>
                            <strong>{brl(m.memoria.totais.lucro + m.memoria.totais.impostos)}</strong>
                          </div>
                        </div>

                        <div className="space-y-2.5">
                          {m.memoria.itens.map((it) => (
                            <div key={it.item} className="rounded-lg border border-slate-200 bg-white p-3 space-y-2">
                              <div className="flex flex-wrap justify-between gap-2 border-b border-slate-100 pb-1.5">
                                <strong>
                                  Item {it.item} · {it.titulo_comercial} ({it.quantidade} un.)
                                </strong>
                                <span className="font-bold text-teal-800">
                                  Unit.: {brl(it.valor_unitario)} · Lote: {brl(it.valor_total)}
                                </span>
                              </div>
                              <p className="text-slate-600">
                                <strong>Material / Aproveitamento:</strong> {it.material_principal} ·{" "}
                                {it.aproveitamento_e_perdas}
                              </p>

                              {it.componentes_mp.length > 0 && (
                                <div>
                                  <strong className="text-slate-700">Matéria-Prima ({brl(it.custo_mp_lote)}):</strong>
                                  <ul className="list-disc pl-5 text-slate-600 space-y-0.5 mt-0.5">
                                    {it.componentes_mp.map((c, ci) => (
                                      <li key={ci}>
                                        <strong>{c.especificacao}</strong> ({c.formato_comercial}) — {c.consumo_bruto} ·{" "}
                                        {c.preco_unitario_pesquisado} → <strong>{brl(c.custo_lote)}</strong>{" "}
                                        <span className="text-slate-400">[{c.fonte_preco}]</span>
                                      </li>
                                    ))}
                                  </ul>
                                </div>
                              )}

                              {it.processos.length > 0 && (
                                <div>
                                  <strong className="text-slate-700">
                                    Processos e Tempos ({it.tempo_total_fabricacao_min ?? it.processos.reduce((soma, p) => soma + p.tempo_total_min, 0)} min no lote · {brl(it.custo_processos_lote)}):
                                  </strong>
                                  <ul className="list-disc pl-5 text-slate-600 space-y-0.5 mt-0.5">
                                    {it.processos.map((p, pi) => (
                                      <li key={pi}>
                                        <strong>{p.processo}:</strong> {p.tempo_unitario_min} min/un. ({p.tempo_total_min}{" "}
                                        min total) × {brl(p.custo_hora)}/h = <strong>{brl(p.custo_lote)}</strong>{" "}
                                        {p.justificativa ? `— ${p.justificativa}` : ""}
                                        <span className="block text-[11px] text-slate-500">
                                          {p.preparacao_lote_min != null && p.execucao_unitaria_min != null
                                            ? `Preparação fixa: ${p.preparacao_lote_min} min · Execução: ${p.execucao_unitaria_min} min/un. · `
                                            : "Tempo médio informado (sem decomposição) · "}
                                          {p.origem_tempo === "medicao_informada"
                                            ? "Medição informada pelo operador"
                                            : "Estimativa técnica"}
                                          {p.referencia_tempo ? ` — ${p.referencia_tempo}` : ""}
                                        </span>
                                      </li>
                                    ))}
                                  </ul>
                                </div>
                              )}

                              <p className="text-[11px] text-slate-500 pt-1 border-t border-slate-100">
                                Custo direto: {brl(it.custo_direto_lote)}
                                {it.demais_custos_lote > 0
                                  ? ` (incl. ${brl(it.demais_custos_lote)} extras: ${it.demais_custos_detalhe})`
                                  : ""}{" "}
                                · Reserva: {brl(it.reserva_tecnica_lote)} · Lucro: {brl(it.lucro_lote)} · Impostos:{" "}
                                {brl(it.impostos_lote)}
                              </p>
                            </div>
                          ))}
                        </div>
                      </details>
                    </div>
                  )}
                </div>
              </div>
            )
          )
        )}

        {enviando && (
          <div className="flex justify-start">
            <div className="rounded-2xl border border-teal-200 bg-teal-50 px-4 py-3 text-sm font-medium text-teal-900 flex items-center gap-3">
              <div className="h-4 w-4 animate-spin rounded-full border-2 border-teal-700 border-t-transparent" />
              <span>
                Lendo desenhos/lista, pesquisando preços comerciais na web, calculando todos os processos e gerando o PDF oficial...
              </span>
            </div>
          </div>
        )}

        <div ref={fimChatRef} />
      </div>

      {/* Barra Inferior de Composição (Estilo ChatGPT com Ctrl+V de Print + Anexos) */}
      <div className="border-t border-slate-200 bg-white p-3 sm:p-4 space-y-2.5" onPaste={handlePaste}>
        {anexos.length > 0 && (
          <div className="flex flex-wrap gap-2 pb-1">
            {anexos.map((a, idx) => (
              <div
                key={idx}
                className="flex items-center gap-2 rounded-xl border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs text-slate-800"
              >
                {a.previewUrl ? (
                  <img src={a.previewUrl} alt={a.file.name} className="h-8 w-8 rounded object-cover border" />
                ) : a.file.type.startsWith("image/") ? (
                  <ImageIcon className="h-4 w-4 text-teal-700" />
                ) : (
                  <FileText className="h-4 w-4 text-teal-700" />
                )}
                <span className="max-w-[180px] truncate font-medium">{a.file.name}</span>
                <button
                  type="button"
                  onClick={() => removerAnexo(idx)}
                  className="text-slate-400 hover:text-red-600 cursor-pointer"
                  title="Remover anexo"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            ))}
          </div>
        )}

        <div className="flex items-end gap-2">
          <input
            ref={fileInputRef}
            type="file"
            multiple
            accept=".pdf,.zip,.png,.jpg,.jpeg,.webp,.txt,.csv,application/pdf,application/zip,image/*"
            className="hidden"
            onChange={(e) => {
              adicionarArquivos(Array.from(e.target.files || []));
              e.target.value = "";
            }}
          />
          <button
            type="button"
            disabled={enviando}
            onClick={() => fileInputRef.current?.click()}
            title="Anexar desenhos PDF, pasta .ZIP, imagens ou lista"
            className="inline-flex items-center justify-center gap-1.5 rounded-xl border border-slate-300 bg-slate-50 px-3 py-3 text-xs font-semibold text-slate-700 hover:bg-slate-100 disabled:opacity-40 cursor-pointer shrink-0"
          >
            <Paperclip className="h-4 w-4 text-teal-700" />
            <span className="hidden sm:inline">Anexar PDF / ZIP / Print</span>
          </button>

          <textarea
            rows={2}
            disabled={enviando}
            value={texto}
            onChange={(e) => setTexto(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                void enviarMensagem();
              }
            }}
            placeholder={
              mensagens.length === 0
                ? "Cole a lista de peças, dê Ctrl+V em um print, anexe os PDFs/ZIP e aperte Enter para gerar o orçamento completo..."
                : "Peça qualquer ajuste (ex: 'muda o item 2 pra 10 peças', 'cliente Metalúrgica Alfa', 'tira a pintura') ou envie mais desenhos..."
            }
            className="flex-1 resize-none rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 focus:border-teal-600 focus:outline-none"
          />

          <button
            type="button"
            disabled={enviando || (!texto.trim() && anexos.length === 0)}
            onClick={enviarMensagem}
            className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-teal-700 px-4 py-3 text-sm font-bold text-white shadow-sm hover:bg-teal-800 disabled:opacity-40 cursor-pointer shrink-0"
          >
            <Send className="h-4 w-4" />
            <span className="hidden sm:inline">Calcular</span>
          </button>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500 px-1">
          <span>
            Dica: cole prints direto com <strong>Ctrl+V</strong> ou arraste PDFs e pastas <strong>.zip</strong> para esta janela.
          </span>
          <label className="inline-flex items-center gap-1.5">
            <span>Cliente (opcional):</span>
            <input
              type="text"
              value={clienteNome}
              onChange={(e) => setClienteNome(e.target.value)}
              placeholder="Detectado do desenho/chat"
              className="rounded border border-slate-200 px-2 py-0.5 text-xs text-slate-800 w-44 focus:border-teal-600 focus:outline-none"
            />
          </label>
        </div>
      </div>
    </div>
  );
}
