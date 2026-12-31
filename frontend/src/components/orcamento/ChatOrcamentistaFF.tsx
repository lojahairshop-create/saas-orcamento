"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { api } from "@/lib/api";
import NumeroOrcamento from "@/components/orcamento/NumeroOrcamento";
import {
  Paperclip,
  Send,
  FileDown,
  FileText,
  Image as ImageIcon,
  Settings2,
  RotateCcw,
  Globe,
  CheckCircle2,
  AlertTriangle,
  X,
  ExternalLink,
  BookMarked,
  ShieldCheck,
  Building2,
  SlidersHorizontal,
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
  updated_at?: string;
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
  // Status seguro do provedor (sem jamais expor qualquer caractere da chave na UI)
  const [openaiConfigurada, setOpenaiConfigurada] = useState<boolean | null>(null);
  const [modeloAtivo, setModeloAtivo] = useState("gpt-4o");

  // Prompt Mestre Comercial (editável rapidamente ou em Configurações → IA & Prompt)
  const [promptMestre, setPromptMestre] = useState("");
  const [promptPadrao, setPromptPadrao] = useState("");
  const [promptPersonalizado, setPromptPersonalizado] = useState(false);
  const [abrirPrompt, setAbrirPrompt] = useState(false);
  const [salvandoPrompt, setSalvandoPrompt] = useState(false);
  const [avisoPrompt, setAvisoPrompt] = useState<string | null>(null);

  // Padronização progressiva / calibração rápida de chão de fábrica
  const [abrirPadrao, setAbrirPadrao] = useState(false);
  const [padraoTitulo, setPadraoTitulo] = useState("");
  const [padraoCategoria, setPadraoCategoria] = useState("tempo");
  const [padraoInstrucao, setPadraoInstrucao] = useState("");
  const [salvandoPadrao, setSalvandoPadrao] = useState(false);
  const [avisoPadrao, setAvisoPadrao] = useState<{ ok: boolean; texto: string } | null>(null);
  const [regrasAtivasQtd, setRegrasAtivasQtd] = useState<number>(0);

  // Sugestões de clientes recentes para seleção ágil
  const [clientesRecentes, setClientesRecentes] = useState<string[]>([]);

  // Estado da conversa e orçamento ativo da sessão
  const [mensagens, setMensagens] = useState<MensagemChat[]>([]);
  const [estadoOrcamento, setEstadoOrcamento] = useState<unknown>(null);
  const [orcamentoAtivo, setOrcamentoAtivo] = useState<OrcamentoResumo | null>(null);
  const [numerosPendentes, setNumerosPendentes] = useState<Record<string, boolean>>({});
  const [clienteNome, setClienteNome] = useState("");

  // Sessão / renovação inline caso o token tenha expirado sem refresh_token
  const [sessaoExpirada, setSessaoExpirada] = useState(false);
  const [loginEmail, setLoginEmail] = useState("");
  const [loginSenha, setLoginSenha] = useState("");
  const [renovandoSessao, setRenovandoSessao] = useState(false);
  const [erroLoginInline, setErroLoginInline] = useState<string | null>(null);

  // Composer
  const [texto, setTexto] = useState("");
  const [anexos, setAnexos] = useState<AnexoPreview[]>([]);
  const [enviando, setEnviando] = useState(false);
  const [arrastando, setArrastando] = useState(false);
  const [abrindoPdf, setAbrindoPdf] = useState<string | null>(null);

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const fimChatRef = useRef<HTMLDivElement | null>(null);
  const printSeqRef = useRef(1);

  async function carregarContextoInicial() {
    const stRes = await api.fetchAuth(`${API_BASE}/agente-ia/status`);
    if (stRes.status === 401) {
      setSessaoExpirada(true);
      return;
    }
    setSessaoExpirada(false);
    if (stRes.ok) {
      const st = await stRes.json();
      setOpenaiConfigurada(Boolean(st.openai_configurada));
      if (st.modelo) setModeloAtivo(st.modelo);
    }

    const [pmRes, memRes, orcsRes] = await Promise.all([
      api.fetchAuth(`${API_BASE}/agente-ia/prompt-mestre`).catch(() => null),
      api.fetchAuth(`${API_BASE}/agente-ia/memoria?offset=0`).catch(() => null),
      api.getOrcamentos(undefined, 1, 30).catch(() => null),
    ]);

    if (pmRes?.ok) {
      const pm = await pmRes.json();
      setPromptMestre(pm.prompt || pm.padrao || "");
      setPromptPadrao(pm.padrao || "");
      setPromptPersonalizado(Boolean(pm.personalizado));
    }

    if (memRes?.ok) {
      const mem = await memRes.json();
      if (Array.isArray(mem)) {
        setRegrasAtivasQtd(mem.filter((r: any) => r?.ativo).length);
      }
    }

    if (orcsRes?.items?.length) {
      const unicos = Array.from(
        new Set(
          orcsRes.items
            .map((o: any) => String(o?.cliente_nome || "").trim())
            .filter((n: string) => n && n !== "Cliente Geral" && n !== "Cliente Industrial")
        )
      ).slice(0, 20);
      setClientesRecentes(unicos);
    }
  }

  useEffect(() => {
    const savedEmail = localStorage.getItem("user_email") || "teste@metalcut.example.com";
    setLoginEmail(savedEmail);
    carregarContextoInicial().catch(() => {});
  }, []);

  async function renovarSessaoInline(e?: React.FormEvent) {
    if (e) e.preventDefault();
    if (!loginEmail.trim() || !loginSenha || renovandoSessao) return;
    setRenovandoSessao(true);
    setErroLoginInline(null);
    try {
      await api.login(loginEmail.trim(), loginSenha);
      setLoginSenha("");
      setSessaoExpirada(false);
      await carregarContextoInicial();
    } catch (err) {
      setErroLoginInline(err instanceof Error ? err.message : "E-mail ou senha inválidos.");
    } finally {
      setRenovandoSessao(false);
    }
  }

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

  async function salvarPrompt(textoSalvar: string) {
    if (salvandoPrompt) return;
    setSalvandoPrompt(true);
    setAvisoPrompt(null);
    try {
      const res = await api.fetchAuth(`${API_BASE}/agente-ia/prompt-mestre`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ prompt: textoSalvar }),
      });
      if (res.status === 401) {
        setSessaoExpirada(true);
        throw new Error("Sessão expirada. Confirme sua senha acima.");
      }
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Erro ao salvar prompt.");
      setPromptMestre(data.prompt);
      setPromptPersonalizado(Boolean(data.personalizado));
      setAvisoPrompt(
        textoSalvar.trim()
          ? "Prompt comercial salvo para todos os próximos orçamentos."
          : "Prompt comercial padrão restaurado."
      );
    } catch (e) {
      setAvisoPrompt(e instanceof Error ? e.message : "Falha ao salvar prompt.");
    } finally {
      setSalvandoPrompt(false);
    }
  }

  async function salvarPadraoMemoria(e?: React.FormEvent) {
    if (e) e.preventDefault();
    const instrucaoLimpa = padraoInstrucao.trim();
    if (!instrucaoLimpa || salvandoPadrao) return;
    setSalvandoPadrao(true);
    setAvisoPadrao(null);
    try {
      const res = await api.fetchAuth(`${API_BASE}/agente-ia/memoria`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          escopo: "pontual",
          campo: padraoCategoria,
          codigo: (padraoTitulo.trim() || "PADRAO_INDUSTRIAL").slice(0, 120),
          revisao: null,
          material: null,
          espessura_mm: null,
          anterior: "instrucao_operador",
          corrigido: instrucaoLimpa.slice(0, 500),
          motivo: "Padrão / calibração registrada diretamente no Chat Orçamentista.",
        }),
      });
      if (res.status === 401) {
        setSessaoExpirada(true);
        throw new Error("Sessão expirada. Renove o login acima.");
      }
      const data = await res.json();
      if (!res.ok) {
        throw new Error(typeof data.detail === "string" ? data.detail : "Não foi possível salvar padrão.");
      }
      setPadraoTitulo("");
      setPadraoInstrucao("");
      setRegrasAtivasQtd((q) => q + 1);
      setAvisoPadrao({
        ok: true,
        texto: "Padrão salvo na memória permanente da IA. Ele será aplicado automaticamente nos próximos orçamentos.",
      });
    } catch (err) {
      setAvisoPadrao({
        ok: false,
        texto: err instanceof Error ? err.message : "Erro ao salvar padrão.",
      });
    } finally {
      setSalvandoPadrao(false);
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

  async function abrirPDF(orcId: string, rota: "html" | "relatorio-html") {
    const key = `${orcId}:${rota}`;
    setAbrindoPdf(key);
    try {
      const qs = rota === "html" ? "?exibir_processos=false" : "";
      const ok = await api.abrirDocumentoHtml(`/orcamentos/${orcId}/${rota}${qs}`);
      if (!ok) {
        setSessaoExpirada(true);
      }
    } finally {
      setAbrindoPdf(null);
    }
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
      if (!localStorage.getItem("token") && !localStorage.getItem("refresh_token")) {
        setSessaoExpirada(true);
        setTexto(textoEnvio);
        setAnexos(anexosEnvio);
        setMensagens((prev) => prev.filter((m) => m.id !== msgUser.id));
        return;
      }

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

      const res = await api.fetchAuth(`${API_BASE}/agente-ia/chat-orcamento`, {
        method: "POST",
        body,
        signal: AbortSignal.timeout(260000),
      });
      if (res.status === 401) {
        setSessaoExpirada(true);
        setTexto(textoEnvio);
        setAnexos(anexosEnvio);
        setMensagens((prev) => prev.filter((m) => m.id !== msgUser.id));
        return;
      }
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
        texto: data.resposta_chat || "Orçamento calculado conforme critérios comerciais configurados.",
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
      className={`flex flex-col rounded-xl border bg-white shadow-xs overflow-hidden transition-colors h-[calc(100vh-13.5rem)] min-h-[540px] ${
        arrastando ? "border-teal-600 ring-2 ring-teal-500/25" : "border-slate-200"
      }`}
    >
      {/* Barra Superior de Operação — Cliente + Status Seguro + Ferramentas */}
      <div className="flex flex-wrap items-center justify-between gap-2.5 border-b border-slate-200 bg-slate-50/90 px-4 py-2.5">
        <div className="flex flex-wrap items-center gap-2.5">
          {/* Seleção rápida de Cliente */}
          <div className="flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 shadow-2xs focus-within:border-teal-600">
            <Building2 className="h-3.5 w-3.5 text-slate-400 shrink-0" />
            <input
              type="text"
              list="clientes-recentes-ff"
              value={clienteNome}
              onChange={(e) => setClienteNome(e.target.value)}
              placeholder="Cliente (opcional — ou detectado no desenho)"
              className="w-56 sm:w-64 bg-transparent text-xs font-medium text-slate-800 placeholder:text-slate-400 focus:outline-none"
            />
            <datalist id="clientes-recentes-ff">
              {clientesRecentes.map((c) => (
                <option key={c} value={c} />
              ))}
            </datalist>
          </div>

          {openaiConfigurada === true && (
            <span className="inline-flex items-center gap-1.5 rounded-md border border-emerald-200 bg-emerald-50 px-2 py-1 text-[11px] font-semibold text-emerald-800">
              <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" />
              {modeloAtivo} · Pesquisa Web
            </span>
          )}
          {openaiConfigurada === false && (
            <Link
              href="/configuracoes?tab=ia"
              className="inline-flex items-center gap-1.5 rounded-md border border-amber-300 bg-amber-50 px-2.5 py-1 text-[11px] font-semibold text-amber-900 hover:bg-amber-100"
            >
              <AlertTriangle className="h-3.5 w-3.5 text-amber-600" />
              Configurar provedor IA em Configurações →
            </Link>
          )}

          {orcamentoAtivo && (
            <span className="inline-flex items-center gap-1.5 rounded-md bg-slate-900 px-2.5 py-1 text-[11px] font-semibold text-white tabular-nums">
              {orcamentoAtivo.numero} · {brl(orcamentoAtivo.total_preco)}
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => {
              setAbrirPadrao((v) => !v);
              setAbrirPrompt(false);
            }}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium cursor-pointer transition-colors ${
              abrirPadrao
                ? "border-slate-900 bg-slate-900 text-white"
                : "border-slate-200 bg-white text-slate-700 hover:bg-slate-100"
            }`}
          >
            <BookMarked className="h-3.5 w-3.5" />
            Ensinar Padrão{regrasAtivasQtd > 0 ? ` (${regrasAtivasQtd})` : ""}
          </button>

          <button
            type="button"
            onClick={() => {
              setAbrirPrompt((v) => !v);
              setAbrirPadrao(false);
            }}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium cursor-pointer transition-colors ${
              abrirPrompt
                ? "border-teal-700 bg-teal-700 text-white"
                : "border-slate-200 bg-white text-slate-700 hover:bg-slate-100"
            }`}
          >
            <SlidersHorizontal className="h-3.5 w-3.5" />
            Prompt Comercial{promptPersonalizado ? " • Editado" : ""}
          </button>

          <Link
            href="/configuracoes?tab=ia"
            title="Gerenciar credencial protegida, Prompt Mestre e Base de Conhecimento"
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-100 hover:text-slate-900"
          >
            <Settings2 className="h-3.5 w-3.5" />
            <span className="hidden lg:inline">Config. IA</span>
          </Link>

          {mensagens.length > 0 && (
            <button
              type="button"
              onClick={reiniciarConversa}
              disabled={enviando}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-40 cursor-pointer"
            >
              <RotateCcw className="h-3.5 w-3.5" /> Novo
            </button>
          )}
        </div>
      </div>

      {/* Faixa de renovação rápida de sessão caso o token tenha expirado */}
      {sessaoExpirada && (
        <form
          onSubmit={renovarSessaoInline}
          className="border-b border-amber-300 bg-amber-50 px-4 py-3 space-y-2"
        >
          <div className="flex items-center gap-2 text-xs font-semibold text-amber-950">
            <AlertTriangle className="h-4 w-4 text-amber-600 shrink-0" />
            <span>
              Sessão expirada. Confirme sua senha abaixo para continuar sem perder a conversa:
            </span>
          </div>
          <div className="grid sm:grid-cols-12 gap-2 items-end">
            <label className="text-xs font-medium text-amber-950 sm:col-span-5">
              E-mail
              <input
                type="email"
                value={loginEmail}
                onChange={(e) => setLoginEmail(e.target.value)}
                className="mt-1 block w-full rounded-lg border border-amber-300 bg-white px-3 py-1.5 text-sm text-slate-900"
              />
            </label>
            <label className="text-xs font-medium text-amber-950 sm:col-span-5">
              Senha
              <input
                type="password"
                placeholder="Sua senha"
                value={loginSenha}
                onChange={(e) => setLoginSenha(e.target.value)}
                className="mt-1 block w-full rounded-lg border border-amber-300 bg-white px-3 py-1.5 text-sm text-slate-900"
              />
            </label>
            <button
              type="submit"
              disabled={renovandoSessao || !loginSenha}
              className="sm:col-span-2 rounded-lg bg-amber-700 px-3 py-1.5 text-sm font-semibold text-white hover:bg-amber-800 disabled:opacity-40 cursor-pointer"
            >
              {renovandoSessao ? "Entrando..." : "Renovar"}
            </button>
          </div>
          {erroLoginInline && <p className="text-xs font-medium text-red-700">{erroLoginInline}</p>}
        </form>
      )}

      {/* Painel rápido de Padronização Progressiva / Calibração de Fábrica */}
      {abrirPadrao && (
        <form
          onSubmit={salvarPadraoMemoria}
          className="border-b border-slate-200 bg-slate-50 px-4 py-3.5 space-y-2.5"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <strong className="text-xs font-bold uppercase tracking-wider text-slate-800">
                Ensinar Padrão ou Calibração de Fábrica à IA
              </strong>
              <p className="text-xs text-slate-500">
                Cada padrão salvo aqui entra automaticamente no contexto de todos os próximos orçamentos.
              </p>
            </div>
            <Link
              href="/configuracoes?tab=ia"
              className="text-xs font-semibold text-teal-700 hover:underline"
            >
              Ver todos os padrões ({regrasAtivasQtd}) →
            </Link>
          </div>
          <div className="grid sm:grid-cols-12 gap-2.5">
            <input
              type="text"
              value={padraoTitulo}
              onChange={(e) => setPadraoTitulo(e.target.value)}
              maxLength={120}
              placeholder="Título curto (ex: Solda TIG Inox 304 #4mm)"
              className="sm:col-span-4 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900 focus:border-teal-600 focus:outline-none"
            />
            <select
              value={padraoCategoria}
              onChange={(e) => setPadraoCategoria(e.target.value)}
              className="sm:col-span-3 rounded-lg border border-slate-300 bg-white px-2.5 py-2 text-xs text-slate-900 focus:border-teal-600 focus:outline-none"
            >
              <option value="tempo">Calibração de tempo</option>
              <option value="processo">Processo / Roteiro</option>
              <option value="retalho">Material / Aproveitamento</option>
              <option value="outro">Regra comercial / Padrão</option>
            </select>
            <input
              type="text"
              value={padraoInstrucao}
              onChange={(e) => setPadraoInstrucao(e.target.value)}
              maxLength={500}
              placeholder="Regra ou medição real (ex: Placa guia 4mm inox 304: preparação 10 min + TIG 6 min/un. conforme medição 05/2026)"
              className="sm:col-span-5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900 focus:border-teal-600 focus:outline-none"
            />
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2">
            {avisoPadrao ? (
              <span className={`text-xs font-medium ${avisoPadrao.ok ? "text-emerald-700" : "text-red-700"}`}>
                {avisoPadrao.texto}
              </span>
            ) : (
              <span className="text-[11px] text-slate-500">
                Dica: informe preparação fixa (min/lote) + execução unitária (min/peça) para máxima assertividade.
              </span>
            )}
            <button
              type="submit"
              disabled={salvandoPadrao || !padraoInstrucao.trim()}
              className="rounded-lg bg-slate-900 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-40 cursor-pointer"
            >
              {salvandoPadrao ? "Salvando..." : "Salvar Padrão Permanente"}
            </button>
          </div>
        </form>
      )}

      {/* Painel recolhível do Prompt Mestre Comercial */}
      {abrirPrompt && (
        <div className="border-b border-slate-200 bg-slate-50 px-4 py-3.5 space-y-2.5 max-h-[50vh] overflow-y-auto shrink-0">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <strong className="text-xs font-bold uppercase tracking-wider text-slate-800">
                Prompt Mestre Comercial
              </strong>
              <p className="text-xs text-slate-500">
                Aplicado automaticamente em todo cálculo (junto com a política de calibração de tempos setup + execução unitária).
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={salvandoPrompt || !promptMestre}
                onClick={() => {
                  setPromptMestre("");
                  setAvisoPrompt(null);
                }}
                className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-100 disabled:opacity-40 cursor-pointer"
              >
                Limpar
              </button>
              {(promptPersonalizado || promptMestre.trim() !== promptPadrao.trim()) && (
                <button
                  type="button"
                  disabled={salvandoPrompt}
                  onClick={() => salvarPrompt("")}
                  className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100 cursor-pointer"
                >
                  Restaurar Padrão
                </button>
              )}
              <button
                type="button"
                disabled={salvandoPrompt || !promptMestre.trim()}
                onClick={() => salvarPrompt(promptMestre)}
                className="rounded-lg bg-teal-700 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-teal-800 disabled:opacity-40 cursor-pointer"
              >
                {salvandoPrompt ? "Salvando..." : "Salvar Prompt"}
              </button>
            </div>
          </div>
          <textarea
            rows={9}
            value={promptMestre}
            onChange={(e) => {
              setPromptMestre(e.target.value);
              if (avisoPrompt) setAvisoPrompt(null);
            }}
            placeholder="Digite ou cole aqui seu prompt comercial..."
            className="block w-full rounded-lg border border-slate-300 bg-white p-3 font-mono text-xs text-slate-800 leading-relaxed focus:border-teal-600 focus:outline-none"
          />
          <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
            <span className="text-slate-400 tabular-nums">
              {promptMestre.length.toLocaleString("pt-BR")} / 30.000 caracteres
            </span>
            {avisoPrompt && <p className="text-xs font-medium text-teal-800">{avisoPrompt}</p>}
          </div>
        </div>
      )}

      {/* Área de Mensagens do Chat */}
      <div className="flex-1 overflow-y-auto p-4 sm:p-6 space-y-5 bg-[#f8fafc]">
        {mensagens.length === 0 ? (
          <div className="max-w-2xl mx-auto my-6 rounded-xl border border-slate-200 bg-white p-6 space-y-4 shadow-2xs">
            <div className="space-y-1.5">
              <div className="flex items-center gap-2">
                <span className="inline-flex h-2 w-2 rounded-full bg-teal-600" />
                <span className="text-[11px] font-bold uppercase tracking-wider text-teal-700">
                  Orçamentista Industrial Autônomo
                </span>
              </div>
              <h2 className="text-base font-bold text-slate-900">
                Envie desenhos, pasta .ZIP, lista de materiais ou print da tabela
              </h2>
              <p className="text-xs text-slate-600 leading-relaxed">
                Arraste PDFs técnicos ou <code className="rounded bg-slate-100 px-1 py-0.5 font-mono text-[11px]">.zip</code>,
                cole uma lista de peças ou pressione{" "}
                <kbd className="rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 text-[11px] font-semibold text-slate-700">
                  Ctrl+V
                </kbd>{" "}
                com um print. O motor consulta preços comerciais na web, calcula matéria-prima, processos com separação
                de preparação fixa + execução unitária, aplica sua fórmula comercial configurada e já salva o orçamento pronto para PDF e aprovação.
              </p>
            </div>
            <div className="grid sm:grid-cols-3 gap-2.5 pt-1 text-xs">
              <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-3">
                <span className="font-semibold text-slate-800 block">1. Anexos aceitos</span>
                <span className="text-slate-500 text-[11px]">PDF técnico, .ZIP, PNG/JPG, Ctrl+V, CSV/TXT</span>
              </div>
              <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-3">
                <span className="font-semibold text-slate-800 block">2. Cálculo padronizado</span>
                <span className="text-slate-500 text-[11px]">Prompt comercial + calibração de tempos + regras salvas</span>
              </div>
              <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-3">
                <span className="font-semibold text-slate-800 block">3. Saída imediata</span>
                <span className="text-slate-500 text-[11px]">Orçamento salvo + PDF oficial + Memória Pág. 2</span>
              </div>
            </div>
          </div>
        ) : (
          mensagens.map((m) =>
            m.role === "user" ? (
              <div key={m.id} className="flex justify-end">
                <div className="max-w-2xl rounded-xl bg-slate-900 text-white px-4 py-3 space-y-2 shadow-xs">
                  {m.anexosThumbs && m.anexosThumbs.length > 0 && (
                    <div className="flex flex-wrap gap-2">
                      {m.anexosThumbs.map((url, idx) => (
                        <img
                          key={idx}
                          src={url}
                          alt="Print enviado"
                          className="h-24 w-auto rounded-md border border-white/20 object-cover"
                        />
                      ))}
                    </div>
                  )}
                  {m.anexosNomes && m.anexosNomes.length > 0 && (
                    <div className="flex flex-wrap gap-1.5">
                      {m.anexosNomes.map((nome, idx) => (
                        <span
                          key={idx}
                          className="inline-flex items-center gap-1 rounded bg-white/15 px-2 py-0.5 text-[11px] font-medium"
                        >
                          <FileText className="h-3 w-3" /> {nome}
                        </span>
                      ))}
                    </div>
                  )}
                  <p className="text-sm leading-relaxed whitespace-pre-wrap">{m.texto}</p>
                </div>
              </div>
            ) : (
              <div key={m.id} className="flex justify-start">
                <div
                  className={`w-full max-w-4xl rounded-xl border p-4 sm:p-5 space-y-4 shadow-2xs ${
                    m.erro ? "border-red-200 bg-red-50 text-red-900" : "border-slate-200 bg-white text-slate-900"
                  }`}
                >
                  {/* Cartão Executivo do Orçamento Gerado */}
                  {m.orcamento && (
                    <div className="rounded-lg border border-slate-200 border-l-4 border-l-teal-600 bg-slate-50/70 p-4 space-y-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2.5 text-slate-900">
                          <CheckCircle2 className="h-5 w-5 text-teal-600 shrink-0" />
                          <div>
                            <div className="flex flex-wrap items-center gap-2">
                              <strong className="text-sm font-bold">{m.orcamento.numero}</strong>
                              <span className="text-slate-300">·</span>
                              <strong className="text-sm font-bold text-teal-800 tabular-nums">
                                {brl(m.orcamento.total_preco)}
                              </strong>
                            </div>
                            <span className="block text-xs text-slate-500">
                              Cliente: {m.orcamento.cliente_nome}
                              {m.usouWeb ? " · Preços pesquisados na web" : ""}
                            </span>
                          </div>
                        </div>
                        <button
                          type="button"
                          onClick={() => {
                            setPadraoTitulo(`Padrão ${m.orcamento?.numero || "Industrial"}`);
                            setPadraoCategoria("tempo");
                            setAbrirPadrao(true);
                            setAbrirPrompt(false);
                          }}
                          className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2.5 py-1.5 text-[11px] font-semibold text-slate-700 hover:bg-slate-100 cursor-pointer"
                        >
                          <BookMarked className="h-3.5 w-3.5 text-teal-700" />
                          Salvar Padrão / Calibração
                        </button>
                      </div>
                      <NumeroOrcamento
                        id={m.orcamento.id} numero={m.orcamento.numero} status={m.orcamento.status}
                        versao={m.orcamento.updated_at} disabled={enviando || abrindoPdf !== null}
                        onPendenteChange={(pendente) => setNumerosPendentes((prev) => prev[m.id] === pendente ? prev : { ...prev, [m.id]: pendente })}
                        onSalvo={(salvo) => {
                          setMensagens((prev) => prev.map((msg) => msg.orcamento?.id === salvo.id
                            ? { ...msg, orcamento: { ...msg.orcamento, numero: salvo.numero, updated_at: salvo.updated_at } } : msg));
                          setOrcamentoAtivo((prev) => prev?.id === salvo.id
                            ? { ...prev, numero: salvo.numero, updated_at: salvo.updated_at } : prev);
                        }}
                      />
                      <div className="flex flex-wrap gap-2">
                        <button
                          type="button"
                          disabled={abrindoPdf === `${m.orcamento.id}:html` || numerosPendentes[m.id]}
                          onClick={() => abrirPDF(m.orcamento!.id, "html")}
                          className="inline-flex items-center gap-1.5 rounded-lg bg-teal-700 px-3.5 py-2 text-xs font-semibold text-white hover:bg-teal-800 disabled:opacity-50 cursor-pointer"
                        >
                          <FileDown className="h-3.5 w-3.5" />
                          {abrindoPdf === `${m.orcamento.id}:html` ? "Abrindo..." : "PDF Comercial (Layout Oficial)"}
                        </button>
                        <button
                          type="button"
                          disabled={abrindoPdf === `${m.orcamento.id}:relatorio-html` || numerosPendentes[m.id]}
                          onClick={() => abrirPDF(m.orcamento!.id, "relatorio-html")}
                          className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3.5 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50 cursor-pointer"
                        >
                          <FileDown className="h-3.5 w-3.5" />
                          {abrindoPdf === `${m.orcamento.id}:relatorio-html` ? "Abrindo..." : "Memória + Tempos (Pág. 2)"}
                        </button>
                        <Link
                          href={`/orcamentos/${encodeURIComponent(m.orcamento.id)}`}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-100"
                        >
                          <ExternalLink className="h-3.5 w-3.5" /> Abrir Orçamento
                        </Link>
                      </div>
                    </div>
                  )}

                  {/* Resposta explicativa */}
                  <p className="text-sm leading-relaxed text-slate-700 whitespace-pre-wrap">{m.texto}</p>

                  {/* Alertas / Divergências técnicas */}
                  {m.memoria && m.memoria.divergencias_tecnicas.length > 0 && (
                    <div className="rounded-lg border border-amber-200 bg-amber-50/70 p-3 space-y-1">
                      <div className="flex items-center gap-1.5 text-xs font-bold text-amber-900">
                        <AlertTriangle className="h-3.5 w-3.5 text-amber-600" />
                        Divergências / Pontos de Conferência Técnica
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
                      <div className="overflow-x-auto rounded-lg border border-slate-200">
                        <table className="w-full text-left text-xs">
                          <thead className="bg-slate-900 text-slate-100">
                            <tr>
                              <th className="px-3 py-2 text-center font-semibold">Item</th>
                              <th className="px-3 py-2 font-semibold">Código</th>
                              <th className="px-3 py-2 font-semibold">Descrição</th>
                              <th className="px-3 py-2 text-center font-semibold">Qtd</th>
                              <th className="px-3 py-2 text-right font-semibold">Valor Unit.</th>
                              <th className="px-3 py-2 text-right font-semibold">Valor Total</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-slate-200">
                            {m.memoria.itens.map((it) => (
                              <tr key={it.item} className="even:bg-slate-50/60">
                                <td className="px-3 py-2 text-center font-semibold text-slate-700 tabular-nums">{it.item}</td>
                                <td className="px-3 py-2 font-mono text-slate-700">{it.codigo || "—"}</td>
                                <td className="px-3 py-2 font-medium text-slate-900">{it.descricao}</td>
                                <td className="px-3 py-2 text-center tabular-nums">{it.quantidade}</td>
                                <td className="px-3 py-2 text-right whitespace-nowrap tabular-nums">{brl(it.valor_unitario)}</td>
                                <td className="px-3 py-2 text-right font-bold text-slate-900 whitespace-nowrap tabular-nums">
                                  {brl(it.valor_total)}
                                </td>
                              </tr>
                            ))}
                            <tr className="border-t-2 border-slate-300 bg-slate-100 font-bold text-slate-900">
                              <td colSpan={5} className="px-3 py-2.5 text-right uppercase text-[11px] tracking-wider">
                                Valor Geral do Orçamento
                              </td>
                              <td className="px-3 py-2.5 text-right whitespace-nowrap tabular-nums">
                                {brl(m.memoria.totais.preco_venda_total)}
                              </td>
                            </tr>
                          </tbody>
                        </table>
                      </div>

                      {/* Memória de Cálculo Discriminada */}
                      <details className="rounded-lg border border-slate-200 bg-slate-50/60 p-3.5 text-xs space-y-3">
                        <summary className="cursor-pointer font-semibold text-slate-800 select-none">
                          Memória de Cálculo Discriminada ({m.memoria.parametros.formula})
                        </summary>

                        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 pt-2">
                          <div className="rounded-md bg-white p-2.5 border border-slate-200">
                            <span className="text-[11px] text-slate-500 block">Matéria-Prima</span>
                            <strong className="text-slate-900 tabular-nums">{brl(m.memoria.totais.custo_mp)}</strong>
                          </div>
                          <div className="rounded-md bg-white p-2.5 border border-slate-200">
                            <span className="text-[11px] text-slate-500 block">Processos</span>
                            <strong className="text-slate-900 tabular-nums">{brl(m.memoria.totais.custo_processos)}</strong>
                          </div>
                          <div className="rounded-md bg-white p-2.5 border border-slate-200">
                            <span className="text-[11px] text-slate-500 block">
                              Demais + Reserva ({m.memoria.parametros.reserva_tecnica_pct}%)
                            </span>
                            <strong className="text-slate-900 tabular-nums">
                              {brl(m.memoria.totais.demais_custos + m.memoria.totais.reserva_tecnica)}
                            </strong>
                          </div>
                          <div className="rounded-md bg-white p-2.5 border border-slate-200">
                            <span className="text-[11px] text-slate-500 block">
                              Lucro ({m.memoria.parametros.lucro_pct}%) + Imp. ({m.memoria.parametros.impostos_pct}%)
                            </span>
                            <strong className="text-slate-900 tabular-nums">
                              {brl(m.memoria.totais.lucro + m.memoria.totais.impostos)}
                            </strong>
                          </div>
                        </div>

                        <div className="space-y-2.5">
                          {m.memoria.itens.map((it) => (
                            <div key={it.item} className="rounded-md border border-slate-200 bg-white p-3 space-y-2">
                              <div className="flex flex-wrap justify-between gap-2 border-b border-slate-100 pb-1.5">
                                <strong className="text-slate-900">
                                  Item {it.item} · {it.titulo_comercial} ({it.quantidade} un.)
                                </strong>
                                <span className="font-bold text-teal-800 tabular-nums">
                                  Unit.: {brl(it.valor_unitario)} · Lote: {brl(it.valor_total)}
                                </span>
                              </div>
                              <p className="text-slate-600">
                                <strong>Material / Aproveitamento:</strong> {it.material_principal} ·{" "}
                                {it.aproveitamento_e_perdas}
                              </p>

                              {it.componentes_mp.length > 0 && (
                                <div>
                                  <strong className="text-slate-700 tabular-nums">
                                    Matéria-Prima ({brl(it.custo_mp_lote)}):
                                  </strong>
                                  <ul className="list-disc pl-5 text-slate-600 space-y-0.5 mt-0.5">
                                    {it.componentes_mp.map((c, ci) => (
                                      <li key={ci}>
                                        <strong>{c.especificacao}</strong> ({c.formato_comercial}) — {c.consumo_bruto} ·{" "}
                                        {c.preco_unitario_pesquisado} → <strong className="tabular-nums">{brl(c.custo_lote)}</strong>{" "}
                                        <span className="text-slate-400">[{c.fonte_preco}]</span>
                                      </li>
                                    ))}
                                  </ul>
                                </div>
                              )}

                              {it.processos.length > 0 && (
                                <div>
                                  <strong className="text-slate-700 tabular-nums">
                                    Processos e Tempos (
                                    {it.tempo_total_fabricacao_min ??
                                      it.processos.reduce((soma, p) => soma + p.tempo_total_min, 0)}{" "}
                                    min no lote · {brl(it.custo_processos_lote)}):
                                  </strong>
                                  <ul className="list-disc pl-5 text-slate-600 space-y-1 mt-1">
                                    {it.processos.map((p, pi) => (
                                      <li key={pi}>
                                        <strong>{p.processo}:</strong>{" "}
                                        <span className="tabular-nums">
                                          {p.tempo_unitario_min} min/un. ({p.tempo_total_min} min total) ×{" "}
                                          {brl(p.custo_hora)}/h = <strong>{brl(p.custo_lote)}</strong>
                                        </span>
                                        {p.justificativa ? ` — ${p.justificativa}` : ""}
                                        <span className="block text-[11px] text-slate-500">
                                          {p.preparacao_lote_min != null && p.execucao_unitaria_min != null
                                            ? `Preparação fixa: ${p.preparacao_lote_min} min · Execução: ${p.execucao_unitaria_min} min/un. · `
                                            : "Tempo médio (sem decomposição) · "}
                                          <span
                                            className={
                                              p.origem_tempo === "medicao_informada"
                                                ? "font-semibold text-emerald-700"
                                                : "text-slate-500"
                                            }
                                          >
                                            {p.origem_tempo === "medicao_informada"
                                              ? "Medição informada"
                                              : "Estimativa técnica"}
                                          </span>
                                          {p.referencia_tempo ? ` — ${p.referencia_tempo}` : ""}
                                        </span>
                                      </li>
                                    ))}
                                  </ul>
                                </div>
                              )}

                              <p className="text-[11px] text-slate-500 pt-1.5 border-t border-slate-100 tabular-nums">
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
            <div className="rounded-xl border border-teal-200 bg-teal-50/80 px-4 py-3 text-xs font-medium text-teal-900 flex items-center gap-3">
              <div className="h-4 w-4 animate-spin rounded-full border-2 border-teal-700 border-t-transparent shrink-0" />
              <span>
                Analisando desenhos/lista, consultando preços comerciais, calibrando processos e consolidando o orçamento oficial...
              </span>
            </div>
          </div>
        )}

        <div ref={fimChatRef} />
      </div>

      {/* Barra Inferior de Composição */}
      <div className="border-t border-slate-200 bg-white p-3 sm:p-4 space-y-2" onPaste={handlePaste}>
        {anexos.length > 0 && (
          <div className="flex flex-wrap gap-1.5 pb-1">
            {anexos.map((a, idx) => (
              <div
                key={idx}
                className="flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs text-slate-800"
              >
                {a.previewUrl ? (
                  <img src={a.previewUrl} alt={a.file.name} className="h-7 w-7 rounded object-cover border border-slate-200" />
                ) : a.file.type.startsWith("image/") ? (
                  <ImageIcon className="h-3.5 w-3.5 text-teal-700" />
                ) : (
                  <FileText className="h-3.5 w-3.5 text-teal-700" />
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
            className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-slate-300 bg-slate-50 px-3 py-2.5 text-xs font-semibold text-slate-700 hover:bg-slate-100 disabled:opacity-40 cursor-pointer shrink-0"
          >
            <Paperclip className="h-4 w-4 text-teal-700" />
            <span className="hidden sm:inline">Anexar</span>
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
                ? "Anexe PDFs/ZIP, cole um print (Ctrl+V) ou digite a lista de peças e pressione Enter..."
                : "Peça ajustes (ex: 'muda item 2 para 10 un.', 'TIG real foi 5 min/un.', 'remover pintura') ou envie mais desenhos..."
            }
            className="flex-1 resize-none rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-teal-600 focus:ring-2 focus:ring-teal-600/15 focus:outline-none"
          />

          <button
            type="button"
            disabled={enviando || (!texto.trim() && anexos.length === 0)}
            onClick={enviarMensagem}
            className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-teal-700 px-4 py-2.5 text-sm font-semibold text-white hover:bg-teal-800 disabled:opacity-40 cursor-pointer shrink-0"
          >
            <Send className="h-4 w-4" />
            <span className="hidden sm:inline">Calcular</span>
          </button>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400 px-0.5">
          <span>
            Arraste PDFs ou pastas <strong className="text-slate-600">.zip</strong>, ou pressione{" "}
            <strong className="text-slate-600">Ctrl+V</strong> para colar prints.
          </span>
          <span className="inline-flex items-center gap-1 text-slate-500">
            <Globe className="h-3 w-3 text-teal-600" />
            Fórmula comercial ativa · Credencial protegida no backend
          </span>
        </div>
      </div>
    </div>
  );
}
