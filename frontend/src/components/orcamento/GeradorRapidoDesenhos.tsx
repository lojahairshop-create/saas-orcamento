"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { CheckCircle2, FileDown, ZoomIn, ZoomOut, Plus, Trash2, AlertTriangle, Calculator } from "lucide-react";

type MaterialCat = { id: string; nome: string; tipo: string; preco_kg: number; densidade: number };
type ChapaCat = { id: string; descricao: string; largura: number; comprimento: number };
type LaserCat = { id: string; material: string; espessura: number; avanco: number; peck: number };
type CustoCat = { id?: string; operacao: string; custo_hora: number };

export type ExtracaoLocalItem = {
  arquivo_id: string;
  arquivo: string;
  sha256: string;
  total_paginas: number | null;
  tipo_pagina: string;
  codigo: string;
  descricao: string;
  quantidade: number;
  origem_quantidade: string;
  material_id: string;
  material_nome: string;
  material_tipo: string;
  material_confirmado_texto: boolean;
  espessura_mm: number;
  espessura_confirmada_texto: boolean;
  largura_mm: number | null;
  comprimento_mm: number | null;
  cotas_candidatas_mm: number[];
  chapa_id: string;
  setup_min: number;
  operacoes: { nome: string; tempo_min: number; custo_hora: number; motivo?: string }[];
  texto_resumo: string;
  miniatura_png: string | null;
  avisos: string[];
};

export type ExtracaoLocalResposta = {
  modo: string;
  idioma_ocr: string | null;
  cliente_sugerido: string | null;
  arquivos_ignorados_zip?: string[];
  itens: ExtracaoLocalItem[];
  catalogo: {
    materiais: MaterialCat[];
    chapas: ChapaCat[];
    laser: LaserCat[];
    custos: CustoCat[];
  };
};

type OpEdit = {
  nome: string;
  tempo: string;
  base: "unitario" | "lote";
};

type LinhaRapida = {
  arquivo: string;
  codigo: string;
  descricao: string;
  quantidade: string;
  material_id: string;
  espessura: string;
  largura: string;
  comprimento: string;
  perimetroManual: string;
  entradas: string;
  setupLoteMin: string;
  custoExtraLote: string;
  custoExtraDesc: string;
  beneficiamento: boolean;
  ops: OpEdit[];
  cotasCandidatas: number[];
  miniaturaPng: string | null;
  textoResumo: string;
  materialConfirmado: boolean;
  espessuraConfirmada: boolean;
};

type PreviaRevisao = {
  completo: boolean;
  fingerprint: string;
  total_preco: number;
  total_nf: number;
  total_tributos: number;
  total_comissao: number;
  total_peso: number;
  total_custo_mp: number;
  total_fabricacao: number;
  total_custo_extra?: number;
  total_reserva_tecnica?: number;
  bins_utilizados?: {
    dimensao?: [number, number];
    analise_cobranca?: { percentual_cobrado: number; motivo: string; custo_mp_chapa?: number };
  }[];
  items_calculados?: {
    custo_mp: number;
    total_fabricacao: number;
    reserva_tecnica?: number;
    tempo_corte_laser: number;
    preco_unitario_com_imp: number;
    preco_total: number;
    total_nf: number;
  }[];
};

type OrcamentoSalvo = {
  id: string;
  numero: string;
  status: string;
  total_nf: number;
  total_preco: number;
};

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
const UFS = ["AC","AL","AP","AM","BA","CE","DF","ES","GO","MA","MT","MS","MG","PA","PB","PR","PE","PI","RJ","RN","RS","RO","RR","SC","SP","SE","TO"];
const ESPESSURAS_RAPIDAS = [1.0, 1.5, 2.0, 2.5, 3.0, 3.18, 4.75, 6.35, 8.0, 9.53, 12.7];

const brl = (v: number) =>
  (Number.isFinite(v) ? v : 0).toLocaleString("pt-BR", { style: "currency", currency: "BRL" });

const inputCls =
  "block w-full mt-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm text-slate-900 focus:border-teal-600 focus:outline-none";

export default function GeradorRapidoDesenhos({
  dados,
  onRecarregar,
}: {
  dados: ExtracaoLocalResposta;
  onRecarregar?: () => void;
}) {
  const { catalogo } = dados;
  const chapaInicial =
    dados.itens[0]?.chapa_id ||
    catalogo.chapas[0]?.id ||
    "";

  const [linhas, setLinhas] = useState<LinhaRapida[]>([]);
  const [zoomIdx, setZoomIdx] = useState<number | null>(null);

  // Cabeçalho comercial pré-preenchido com parâmetros FF Caldeiraria
  const [clienteNome, setClienteNome] = useState(dados.cliente_sugerido || "Cliente Industrial");
  const [estado, setEstado] = useState("SP");
  const [chapaPadraoId, setChapaPadraoId] = useState(String(chapaInicial));
  const [reservaTecnicaPct, setReservaTecnicaPct] = useState("5");
  const [margemPct, setMargemPct] = useState("35");
  const [ipiPct, setIpiPct] = useState("5");
  const [comissaoPct, setComissaoPct] = useState("3");
  const [condicaoPagamento, setCondicaoPagamento] = useState("28 DDL");
  const [prazoEntrega, setPrazoEntrega] = useState("10 dias úteis");
  const [frete, setFrete] = useState<"FOB" | "CIF">("FOB");
  const [validadeDias, setValidadeDias] = useState("15");

  const [calculando, setCalculando] = useState(false);
  const [previa, setPrevia] = useState<PreviaRevisao | null>(null);
  const [erroCalculo, setErroCalculo] = useState<string | null>(null);

  const [salvando, setSalvando] = useState(false);
  const [salvo, setSalvo] = useState<OrcamentoSalvo | null>(null);
  const [erroSalvar, setErroSalvar] = useState<string | null>(null);
  const calcSeq = useRef(0);

  useEffect(() => {
    setClienteNome(dados.cliente_sugerido || "Cliente Industrial");
    setSalvo(null);
    setPrevia(null);
    setErroCalculo(null);
    setErroSalvar(null);
    setLinhas(
      dados.itens.map((it) => ({
        arquivo: it.arquivo,
        codigo: it.codigo,
        descricao: it.descricao,
        quantidade: String(it.quantidade || 1),
        material_id: it.material_id || String(catalogo.materiais[0]?.id || ""),
        espessura: String(it.espessura_mm || 2),
        largura: it.largura_mm != null ? String(it.largura_mm) : "",
        comprimento: it.comprimento_mm != null ? String(it.comprimento_mm) : "",
        perimetroManual: "",
        entradas: "1",
        setupLoteMin: String(it.setup_min ?? 15),
        custoExtraLote: "0",
        custoExtraDesc: "",
        beneficiamento: false,
        ops: (it.operacoes || []).map((o) => ({
          nome: o.nome,
          tempo: String(o.tempo_min || 5),
          base: "unitario",
        })),
        cotasCandidatas: it.cotas_candidatas_mm || [],
        miniaturaPng: it.miniatura_png,
        textoResumo: it.texto_resumo || "",
        materialConfirmado: it.material_confirmado_texto,
        espessuraConfirmada: it.espessura_confirmada_texto,
      }))
    );
  }, [dados, catalogo.materiais]);

  const operacoesDisponiveis = catalogo.custos
    .map((c) => ({ operacao: c.operacao.trim().toUpperCase(), custo_hora: Number(c.custo_hora) }))
    .filter((c) => !["CORTE LASER", "SET-UP", "SETUP"].includes(c.operacao) && c.custo_hora > 0);

  function atualizarLinha(idx: number, patch: Partial<LinhaRapida>) {
    setLinhas((prev) => prev.map((l, i) => (i === idx ? { ...l, ...patch } : l)));
    setSalvo(null);
  }

  function removerLinha(idx: number) {
    if (linhas.length <= 1) return;
    setLinhas((prev) => prev.filter((_, i) => i !== idx));
    setSalvo(null);
  }

  function aplicarCotaRapida(idx: number, valor: number) {
    const l = linhas[idx];
    if (!l.largura.trim() || Number(l.largura) <= 0) {
      atualizarLinha(idx, { largura: String(valor) });
    } else if (!l.comprimento.trim() || Number(l.comprimento) <= 0) {
      atualizarLinha(idx, { comprimento: String(valor) });
    } else {
      atualizarLinha(idx, { largura: l.comprimento, comprimento: String(valor) });
    }
  }

  function alternarOperacao(idx: number, nomeOp: string) {
    const l = linhas[idx];
    const jaTem = l.ops.some((o) => o.nome === nomeOp);
    if (jaTem) {
      atualizarLinha(idx, { ops: l.ops.filter((o) => o.nome !== nomeOp) });
    } else {
      atualizarLinha(idx, {
        ops: [...l.ops, { nome: nomeOp, tempo: "5", base: "unitario" }],
      });
    }
  }

  function atualizarOp(idx: number, opIdx: number, patch: Partial<OpEdit>) {
    const l = linhas[idx];
    atualizarLinha(idx, {
      ops: l.ops.map((o, k) => (k === opIdx ? { ...o, ...patch } : o)),
    });
  }

  // Verifica quais itens ainda precisam de Largura x Comprimento
  const pendentesDimensao = linhas
    .map((l, idx) => ({ codigo: l.codigo || `Item ${idx + 1}`, idx, ok: Number(l.largura) > 0 && Number(l.comprimento) > 0 }))
    .filter((x) => !x.ok);

  const chapaSelecionada =
    catalogo.chapas.find((c) => String(c.id) === chapaPadraoId) || catalogo.chapas[0];

  function montarOrcamentoPayload(fingerprint?: string) {
    const margem = Math.max(0, Number(margemPct) || 0) / 100;
    const reserva = Math.min(0.5, Math.max(0, Number(reservaTecnicaPct) || 0) / 100);
    const ipi = Math.min(0.5, Math.max(0, Number(ipiPct) || 0) / 100);
    const comissao = Math.min(0.5, Math.max(0, Number(comissaoPct) || 0) / 100);
    const setupCusto =
      catalogo.custos.find((c) => c.operacao.trim().toUpperCase() === "SET-UP")?.custo_hora ?? 10;

    const itensPayload = linhas.map((l) => {
      const qtd = Math.max(1, Math.round(Number(l.quantidade) || 1));
      const larg = Number(l.largura) || 0;
      const comp = Number(l.comprimento) || 0;
      const perAuto = larg > 0 && comp > 0 ? 2 * (larg + comp) : 0;
      const per = Number(l.perimetroManual) > 0 ? Number(l.perimetroManual) : perAuto;
      const ent = Math.max(1, Math.round(Number(l.entradas) || 1));
      const mat =
        catalogo.materiais.find((m) => String(m.id) === l.material_id) || catalogo.materiais[0];
      const esp = Number(l.espessura) || 2.0;
      const setupLote = Math.max(0, Number(l.setupLoteMin) || 0);
      const extraLote = Math.max(0, Number(l.custoExtraLote) || 0);

      const operacoesItem: { nome: string; tempo_min: number; custo_hora?: number }[] = [];
      if (setupLote > 0) {
        operacoesItem.push({
          nome: "SET-UP",
          tempo_min: setupLote / qtd,
          custo_hora: Number(setupCusto),
        });
      }
      for (const op of l.ops) {
        const t = Number(op.tempo) || 0;
        if (!op.nome || t <= 0) continue;
        const ch =
          catalogo.custos.find((c) => c.operacao.trim().toUpperCase() === op.nome)?.custo_hora;
        operacoesItem.push({
          nome: op.nome,
          tempo_min: op.base === "unitario" ? t : t / qtd,
          ...(ch ? { custo_hora: Number(ch) } : {}),
        });
      }

      const tituloLimpo = l.descricao.trim()
        ? l.descricao.trim().startsWith(l.codigo.trim())
          ? l.descricao.trim()
          : `${l.codigo.trim()} - ${l.descricao.trim()}`
        : l.codigo.trim();

      return {
        descricao: tituloLimpo,
        material: mat?.nome || "AÇO CARBONO",
        tipo_material: mat?.tipo || null,
        espessura: esp,
        largura: larg,
        comprimento: comp,
        perimetro: per,
        num_entradas: ent,
        quantidade: qtd,
        chapa_l: Number(chapaSelecionada?.largura || 1200),
        chapa_c: Number(chapaSelecionada?.comprimento || 3000),
        preco_kg: l.beneficiamento ? 0 : Number(mat?.preco_kg || 0),
        margem_lucro: margem,
        beneficiamento: l.beneficiamento,
        chapa_arranjada: false,
        custo_extra: extraLote > 0 ? extraLote / qtd : 0,
        operacoes: operacoesItem,
        origem_material: l.beneficiamento ? "cliente" : "chapa_inteira",
        source_metadata: {
          codigo: l.codigo.trim(),
          arquivo: l.arquivo,
          origem: "extracao_local_pdf",
          ...(reserva > 0 ? { reserva_tecnica_pct: reserva } : {}),
          ...(extraLote > 0 ? { custo_extra_lote: extraLote } : {}),
          ...(extraLote > 0 && l.custoExtraDesc.trim()
            ? { custo_extra_descricao: l.custoExtraDesc.trim() }
            : {}),
        },
      };
    });

    return {
      cliente: {
        nome: clienteNome.trim() || "Cliente Industrial",
        estado,
      },
      itens: itensPayload,
      tipo_venda: "pecas",
      ipi_rate: ipi,
      taxa_comissao: comissao,
      reserva_tecnica_pct: reserva,
      modo_cobranca_nesting: "inteligente" as const,
      condicao_pagamento: condicaoPagamento.trim() || "A combinar",
      prazo_entrega: prazoEntrega.trim() || "A combinar",
      frete,
      validade: Math.max(1, Math.min(365, Math.round(Number(validadeDias) || 15))),
      usar_nesting_2d: false,
      ...(fingerprint
        ? {
            comparison_validation_required: true,
            simulation_fingerprint: fingerprint,
          }
        : {}),
    };
  }

  // Cálculo automático com debounce sempre que todas as peças têm largura e comprimento > 0
  useEffect(() => {
    if (linhas.length === 0 || pendentesDimensao.length > 0) {
      setPrevia(null);
      setErroCalculo(null);
      return;
    }
    const seq = ++calcSeq.current;
    const timer = setTimeout(async () => {
      setCalculando(true);
      setErroCalculo(null);
      try {
        const token = localStorage.getItem("token");
        if (!token) throw new Error("Sessão expirada. Faça login novamente.");
        const payload = montarOrcamentoPayload();
        const res = await fetch(`${API_BASE}/orcamentos/revisao-nesting`, {
          method: "POST",
          headers: {
            Authorization: `Bearer ${token}`,
            "Content-Type": "application/json",
          },
          body: JSON.stringify(payload),
        });
        const data = await res.json();
        if (seq !== calcSeq.current) return;
        if (!res.ok) {
          throw new Error(typeof data.detail === "string" ? data.detail : "Erro ao calcular prévia.");
        }
        setPrevia(data as PreviaRevisao);
      } catch (e) {
        if (seq !== calcSeq.current) return;
        setPrevia(null);
        setErroCalculo(e instanceof Error ? e.message : "Falha no cálculo automático.");
      } finally {
        if (seq === calcSeq.current) setCalculando(false);
      }
    }, 350);

    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    linhas,
    estado,
    chapaPadraoId,
    reservaTecnicaPct,
    margemPct,
    ipiPct,
    comissaoPct,
  ]);

  async function gerarOrcamentoAgora() {
    if (salvando || pendentesDimensao.length > 0) return;
    setSalvando(true);
    setErroSalvar(null);
    try {
      const token = localStorage.getItem("token");
      if (!token) throw new Error("Sessão expirada. Faça login novamente.");

      // Garante fingerprint fresco da revisão inteligente antes de gravar
      let fp = previa?.fingerprint;
      let completo = previa?.completo;
      if (!fp) {
        const revRes = await fetch(`${API_BASE}/orcamentos/revisao-nesting`, {
          method: "POST",
          headers: {
            Authorization: `Bearer ${token}`,
            "Content-Type": "application/json",
          },
          body: JSON.stringify(montarOrcamentoPayload()),
        });
        const revData = await revRes.json();
        if (!revRes.ok) {
          throw new Error(typeof revData.detail === "string" ? revData.detail : "Falha ao validar cálculo.");
        }
        setPrevia(revData as PreviaRevisao);
        fp = revData.fingerprint;
        completo = revData.completo;
      }

      if (!completo) {
        throw new Error(
          "Alguma peça excede as dimensões da chapa comercial selecionada. Escolha um formato de chapa maior antes de gerar o orçamento."
        );
      }

      const createPayload = montarOrcamentoPayload(fp);
      const res = await fetch(`${API_BASE}/orcamentos/`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify(createPayload),
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(typeof data.detail === "string" ? data.detail : "Não foi possível gerar o orçamento.");
      }
      setSalvo(data as OrcamentoSalvo);
    } catch (e) {
      setErroSalvar(e instanceof Error ? e.message : "Erro ao salvar orçamento.");
    } finally {
      setSalvando(false);
    }
  }

  function abrirImpressao(rota: "html" | "relatorio-html") {
    if (!salvo) return;
    const token = localStorage.getItem("token") || "";
    const extra = rota === "html" ? "&exibir_processos=true" : "";
    window.open(`${API_BASE}/orcamentos/${salvo.id}/${rota}?token=${encodeURIComponent(token)}${extra}`, "_blank");
  }

  return (
    <section className="rounded-2xl border-2 border-teal-600/30 bg-white p-5 shadow-sm space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 pb-3">
        <div>
          <span className="inline-flex items-center gap-1.5 rounded-full bg-teal-50 px-2.5 py-0.5 text-xs font-semibold text-teal-800">
            <Calculator className="h-3.5 w-3.5" /> {linhas.length} desenho(s) carregado(s) ·{" "}
            {dados.modo === "openai_vision" ? "Leitura Visual OpenAI (GPT Vision)" : "Leitura Local (PDF + OCR)"}
          </span>
          <h2 className="text-lg font-bold text-slate-900 mt-1">
            Montagem Rápida do Orçamento (Layout Oficial FF Caldeiraria)
          </h2>
          <p className="text-xs text-slate-500">
            Confira as dimensões ao lado da miniatura de cada PDF, marque os processos necessários e clique em{" "}
            <strong>Gerar Orçamento Oficial Agora</strong>.
          </p>
        </div>
        {onRecarregar && (
          <button
            type="button"
            onClick={onRecarregar}
            className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            Reprocessar PDFs
          </button>
        )}
      </div>

      {dados.arquivos_ignorados_zip && dados.arquivos_ignorados_zip.length > 0 && (
        <p className="rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2 text-xs text-amber-900">
          {dados.arquivos_ignorados_zip.length} arquivo(s) não-PDF ignorado(s) no ZIP (
          {dados.arquivos_ignorados_zip.slice(0, 6).join(", ")}).
        </p>
      )}

      {/* Parâmetros comerciais globais */}
      <div className="rounded-xl bg-slate-50 border border-slate-200 p-4 space-y-3">
        <h3 className="text-xs font-bold uppercase tracking-wider text-slate-700">
          1. Cliente, Chapa & Parâmetros Comerciais (FF Caldeiraria)
        </h3>
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <label className="text-xs font-medium text-slate-700 col-span-2">
            Cliente
            <input
              type="text"
              className={inputCls}
              value={clienteNome}
              onChange={(e) => {
                setClienteNome(e.target.value);
                setSalvo(null);
              }}
              placeholder="Nome do cliente / empresa"
            />
          </label>
          <label className="text-xs font-medium text-slate-700">
            UF
            <select
              className={inputCls}
              value={estado}
              onChange={(e) => {
                setEstado(e.target.value);
                setSalvo(null);
              }}
            >
              {UFS.map((uf) => (
                <option key={uf} value={uf}>
                  {uf}
                </option>
              ))}
            </select>
          </label>
          <label className="text-xs font-medium text-slate-700">
            Formato de Chapa Padrão
            <select
              className={inputCls}
              value={chapaPadraoId}
              onChange={(e) => {
                setChapaPadraoId(e.target.value);
                setSalvo(null);
              }}
            >
              {catalogo.chapas.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.largura} × {c.comprimento} mm
                </option>
              ))}
            </select>
          </label>
          <label className="text-xs font-medium text-slate-700">
            Reserva Técnica (%)
            <input
              type="number"
              min="0"
              max="50"
              step="0.5"
              className={inputCls}
              value={reservaTecnicaPct}
              onChange={(e) => {
                setReservaTecnicaPct(e.target.value);
                setSalvo(null);
              }}
            />
          </label>
          <label className="text-xs font-medium text-slate-700">
            Lucro s/ Custo (%)
            <input
              type="number"
              min="0"
              step="0.5"
              className={inputCls}
              value={margemPct}
              onChange={(e) => {
                setMargemPct(e.target.value);
                setSalvo(null);
              }}
            />
          </label>
          <label className="text-xs font-medium text-slate-700">
            IPI (%)
            <input
              type="number"
              min="0"
              max="50"
              step="0.5"
              className={inputCls}
              value={ipiPct}
              onChange={(e) => {
                setIpiPct(e.target.value);
                setSalvo(null);
              }}
            />
          </label>
          <label className="text-xs font-medium text-slate-700">
            Comissão (%)
            <input
              type="number"
              min="0"
              max="50"
              step="0.5"
              className={inputCls}
              value={comissaoPct}
              onChange={(e) => {
                setComissaoPct(e.target.value);
                setSalvo(null);
              }}
            />
          </label>
          <label className="text-xs font-medium text-slate-700">
            Condição de Pagamento
            <input
              type="text"
              className={inputCls}
              value={condicaoPagamento}
              onChange={(e) => {
                setCondicaoPagamento(e.target.value);
                setSalvo(null);
              }}
            />
          </label>
          <label className="text-xs font-medium text-slate-700">
            Prazo de Entrega
            <input
              type="text"
              className={inputCls}
              value={prazoEntrega}
              onChange={(e) => {
                setPrazoEntrega(e.target.value);
                setSalvo(null);
              }}
            />
          </label>
          <label className="text-xs font-medium text-slate-700">
            Frete
            <select
              className={inputCls}
              value={frete}
              onChange={(e) => {
                setFrete(e.target.value as "FOB" | "CIF");
                setSalvo(null);
              }}
            >
              <option value="FOB">FOB</option>
              <option value="CIF">CIF</option>
            </select>
          </label>
          <label className="text-xs font-medium text-slate-700">
            Validade (dias)
            <input
              type="number"
              min="1"
              max="365"
              className={inputCls}
              value={validadeDias}
              onChange={(e) => {
                setValidadeDias(e.target.value);
                setSalvo(null);
              }}
            />
          </label>
        </div>
      </div>

      {/* Lista de Peças / Desenhos */}
      <div className="space-y-4">
        <h3 className="text-xs font-bold uppercase tracking-wider text-slate-700">
          2. Peças Extraídas dos PDFs ({linhas.length})
        </h3>

        {linhas.map((l, idx) => {
          const largNum = Number(l.largura) || 0;
          const compNum = Number(l.comprimento) || 0;
          const dimOk = largNum > 0 && compNum > 0;
          const perimetroExibido =
            Number(l.perimetroManual) > 0
              ? Number(l.perimetroManual)
              : dimOk
              ? 2 * (largNum + compNum)
              : 0;
          const calcItem = previa?.items_calculados?.[idx];
          const ampliado = zoomIdx === idx;

          return (
            <article
              key={`${l.arquivo}-${idx}`}
              className={`rounded-xl border p-4 space-y-3 transition-colors ${
                dimOk ? "border-slate-200 bg-white" : "border-amber-300 bg-amber-50/30"
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="inline-flex h-6 w-6 items-center justify-center rounded-full bg-slate-900 text-xs font-bold text-white">
                    {idx + 1}
                  </span>
                  <strong className="text-sm text-slate-900">{l.arquivo}</strong>
                  {dimOk ? (
                    <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-[11px] font-semibold text-emerald-800">
                      Pronto para calcular
                    </span>
                  ) : (
                    <span className="rounded-full bg-amber-200 px-2 py-0.5 text-[11px] font-semibold text-amber-900">
                      Informe Largura × Comprimento
                    </span>
                  )}
                </div>
                <div className="flex items-center gap-3">
                  {calcItem && dimOk && (
                    <span className="text-xs font-bold text-teal-800 bg-teal-50 border border-teal-200 rounded-lg px-2.5 py-1">
                      Unit.: {brl(calcItem.preco_unitario_com_imp)} · Total: {brl(calcItem.preco_total)}
                    </span>
                  )}
                  {linhas.length > 1 && (
                    <button
                      type="button"
                      onClick={() => removerLinha(idx)}
                      className="text-xs text-red-600 hover:underline inline-flex items-center gap-1"
                    >
                      <Trash2 className="h-3.5 w-3.5" /> Remover
                    </button>
                  )}
                </div>
              </div>

              <div className={`grid gap-4 ${ampliado ? "grid-cols-1" : "md:grid-cols-12"}`}>
                {/* Miniatura do PDF */}
                {l.miniaturaPng && (
                  <div className={ampliado ? "w-full" : "md:col-span-4"}>
                    <div className="rounded-lg border border-slate-200 bg-slate-50 p-2 space-y-1.5">
                      <div className="flex items-center justify-between text-[11px] text-slate-600">
                        <span>Visualização do desenho</span>
                        <button
                          type="button"
                          onClick={() => setZoomIdx(ampliado ? null : idx)}
                          className="inline-flex items-center gap-1 font-semibold text-teal-700 hover:underline"
                        >
                          {ampliado ? (
                            <>
                              <ZoomOut className="h-3.5 w-3.5" /> Reduzir
                            </>
                          ) : (
                            <>
                              <ZoomIn className="h-3.5 w-3.5" /> Ampliar desenho
                            </>
                          )}
                        </button>
                      </div>
                      <img
                        src={`data:image/png;base64,${l.miniaturaPng}`}
                        alt={`Prévia de ${l.arquivo}`}
                        onClick={() => setZoomIdx(ampliado ? null : idx)}
                        className={`w-full rounded border border-slate-200 bg-white object-contain cursor-zoom-in ${
                          ampliado ? "max-h-[620px]" : "max-h-56"
                        }`}
                      />
                    </div>
                  </div>
                )}

                {/* Campos editáveis da peça */}
                <div className={l.miniaturaPng && !ampliado ? "md:col-span-8 space-y-3" : "space-y-3"}>
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
                    <label className="text-xs font-medium text-slate-700">
                      Código
                      <input
                        type="text"
                        className={inputCls}
                        value={l.codigo}
                        onChange={(e) => atualizarLinha(idx, { codigo: e.target.value })}
                      />
                    </label>
                    <label className="text-xs font-medium text-slate-700 col-span-2">
                      Descrição da Peça
                      <input
                        type="text"
                        className={inputCls}
                        value={l.descricao}
                        onChange={(e) => atualizarLinha(idx, { descricao: e.target.value })}
                      />
                    </label>
                    <label className="text-xs font-medium text-slate-700">
                      Quantidade
                      <input
                        type="number"
                        min="1"
                        step="1"
                        className={inputCls}
                        value={l.quantidade}
                        onChange={(e) => atualizarLinha(idx, { quantidade: e.target.value })}
                      />
                    </label>

                    <label className="text-xs font-medium text-slate-700 col-span-2">
                      Material {!l.materialConfirmado && <span className="text-amber-700">(conferir)</span>}
                      <select
                        className={inputCls}
                        value={l.material_id}
                        onChange={(e) =>
                          atualizarLinha(idx, { material_id: e.target.value, materialConfirmado: true })
                        }
                      >
                        {catalogo.materiais.map((m) => (
                          <option key={m.id} value={m.id}>
                            {m.nome} {m.tipo} · {brl(m.preco_kg)}/kg
                          </option>
                        ))}
                      </select>
                    </label>

                    <label className="text-xs font-medium text-slate-700 col-span-2">
                      Espessura (mm) {!l.espessuraConfirmada && <span className="text-amber-700">(conferir)</span>}
                      <input
                        type="number"
                        min="0.1"
                        max="100"
                        step="0.01"
                        className={inputCls}
                        value={l.espessura}
                        onChange={(e) =>
                          atualizarLinha(idx, { espessura: e.target.value, espessuraConfirmada: true })
                        }
                      />
                      <span className="mt-1 flex flex-wrap gap-1">
                        {ESPESSURAS_RAPIDAS.map((esp) => (
                          <button
                            key={esp}
                            type="button"
                            onClick={() =>
                              atualizarLinha(idx, { espessura: String(esp), espessuraConfirmada: true })
                            }
                            className={`rounded px-1.5 py-0.5 text-[10px] border ${
                              Number(l.espessura) === esp
                                ? "bg-teal-700 text-white border-teal-700"
                                : "bg-slate-100 text-slate-700 border-slate-200 hover:bg-slate-200"
                            }`}
                          >
                            {esp}
                          </button>
                        ))}
                      </span>
                    </label>

                    <label className="text-xs font-medium text-slate-700">
                      Largura blank (mm) *
                      <input
                        type="number"
                        min="1"
                        step="0.1"
                        placeholder="Ex: 200"
                        className={`${inputCls} ${!largNum ? "!border-amber-500 !bg-amber-50/50" : ""}`}
                        value={l.largura}
                        onChange={(e) => atualizarLinha(idx, { largura: e.target.value })}
                      />
                    </label>

                    <label className="text-xs font-medium text-slate-700">
                      Comprimento blank (mm) *
                      <input
                        type="number"
                        min="1"
                        step="0.1"
                        placeholder="Ex: 350"
                        className={`${inputCls} ${!compNum ? "!border-amber-500 !bg-amber-50/50" : ""}`}
                        value={l.comprimento}
                        onChange={(e) => atualizarLinha(idx, { comprimento: e.target.value })}
                      />
                    </label>

                    <label className="text-xs font-medium text-slate-700">
                      Set-up do lote (min)
                      <input
                        type="number"
                        min="0"
                        step="1"
                        className={inputCls}
                        value={l.setupLoteMin}
                        onChange={(e) => atualizarLinha(idx, { setupLoteMin: e.target.value })}
                      />
                    </label>

                    <label className="text-xs font-medium text-slate-700">
                      Consumíveis / Extras (R$)
                      <input
                        type="number"
                        min="0"
                        step="0.01"
                        className={inputCls}
                        value={l.custoExtraLote}
                        onChange={(e) => atualizarLinha(idx, { custoExtraLote: e.target.value })}
                      />
                    </label>
                  </div>

                  {/* Chips de cotas detectadas no PDF para preenchimento em 1 clique */}
                  {l.cotasCandidatas.length > 0 && (
                    <div className="flex flex-wrap items-center gap-1.5 text-xs">
                      <span className="text-slate-500">Números lidos no PDF (clique para usar em Largura/Comprimento):</span>
                      {l.cotasCandidatas.map((cota) => (
                        <button
                          key={cota}
                          type="button"
                          onClick={() => aplicarCotaRapida(idx, cota)}
                          className="rounded-md border border-teal-300 bg-teal-50 px-2 py-0.5 text-xs font-mono font-semibold text-teal-900 hover:bg-teal-100"
                        >
                          {cota} mm
                        </button>
                      ))}
                    </div>
                  )}

                  {/* Processos adicionais em 1 clique */}
                  <div className="space-y-2 pt-1 border-t border-slate-100">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="text-xs font-medium text-slate-600 mr-1">
                        Processos além do Corte Laser{perimetroExibido > 0 ? ` (${perimetroExibido.toFixed(0)} mm)` : ""}:
                      </span>
                      {operacoesDisponiveis.map((opCat) => {
                        const ativa = l.ops.some((o) => o.nome === opCat.operacao);
                        return (
                          <button
                            key={opCat.operacao}
                            type="button"
                            onClick={() => alternarOperacao(idx, opCat.operacao)}
                            className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-medium border transition-colors ${
                              ativa
                                ? "bg-teal-700 text-white border-teal-700"
                                : "bg-white text-slate-700 border-slate-300 hover:bg-slate-50"
                            }`}
                          >
                            <Plus className={`h-3 w-3 ${ativa ? "rotate-45" : ""}`} />
                            {opCat.operacao}
                          </button>
                        );
                      })}
                    </div>

                    {l.ops.length > 0 && (
                      <div className="grid sm:grid-cols-2 gap-2">
                        {l.ops.map((op, opIdx) => (
                          <div
                            key={op.nome}
                            className="flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs"
                          >
                            <strong className="text-slate-800 min-w-[95px] truncate" title={op.nome}>
                              {op.nome}
                            </strong>
                            <input
                              type="number"
                              min="0.1"
                              step="0.5"
                              value={op.tempo}
                              onChange={(e) => atualizarOp(idx, opIdx, { tempo: e.target.value })}
                              className="w-16 rounded border border-slate-300 bg-white px-1.5 py-1 text-xs"
                            />
                            <span className="text-slate-500">min</span>
                            <select
                              value={op.base}
                              onChange={(e) =>
                                atualizarOp(idx, opIdx, { base: e.target.value as "unitario" | "lote" })
                              }
                              className="rounded border border-slate-300 bg-white px-1.5 py-1 text-xs"
                            >
                              <option value="unitario">/ peça</option>
                              <option value="lote">/ lote</option>
                            </select>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>

                  {/* Opções avançadas recolhidas (perímetro manual, beneficiamento, texto lido) */}
                  <details className="text-xs text-slate-500">
                    <summary className="cursor-pointer hover:text-slate-700">
                      Ajustes finos (perímetro com furos, entradas laser, material do cliente, texto lido)
                    </summary>
                    <div className="mt-2 grid sm:grid-cols-3 gap-2.5">
                      <label className="text-xs">
                        Perímetro manual por peça (mm)
                        <input
                          type="number"
                          min="0"
                          step="1"
                          placeholder={dimOk ? `${(2 * (largNum + compNum)).toFixed(0)} (automático)` : "Automático 2×(L+C)"}
                          className={inputCls}
                          value={l.perimetroManual}
                          onChange={(e) => atualizarLinha(idx, { perimetroManual: e.target.value })}
                        />
                      </label>
                      <label className="text-xs">
                        Entradas do laser por peça
                        <input
                          type="number"
                          min="1"
                          step="1"
                          className={inputCls}
                          value={l.entradas}
                          onChange={(e) => atualizarLinha(idx, { entradas: e.target.value })}
                        />
                      </label>
                      <label className="flex items-center gap-2 text-xs pt-5 text-slate-700">
                        <input
                          type="checkbox"
                          checked={l.beneficiamento}
                          onChange={(e) => atualizarLinha(idx, { beneficiamento: e.target.checked })}
                        />
                        Material fornecido pelo cliente
                      </label>
                    </div>
                    {l.textoResumo && (
                      <pre className="mt-2 max-h-28 overflow-auto whitespace-pre-wrap rounded bg-slate-50 p-2 text-[11px] text-slate-600 border border-slate-200">
                        {l.textoResumo}
                      </pre>
                    )}
                  </details>
                </div>
              </div>
            </article>
          );
        })}
      </div>

      {/* Barra inferior de resumo financeiro em tempo real + botão único de geração */}
      <div className="rounded-2xl border border-teal-200 bg-teal-50/50 p-4 space-y-3">
        {pendentesDimensao.length > 0 ? (
          <div className="flex items-start gap-2 text-sm text-amber-900">
            <AlertTriangle className="h-5 w-5 shrink-0 text-amber-600 mt-0.5" />
            <div>
              <strong>Falta informar Largura × Comprimento em {pendentesDimensao.length} peça(s):</strong>{" "}
              {pendentesDimensao.map((p) => p.codigo).join(", ")}.
              <p className="text-xs text-amber-800 mt-0.5">
                Olhe a imagem do desenho ao lado de cada item (ou clique em &ldquo;Ampliar desenho&rdquo;) e preencha Largura e Comprimento em mm — o preço e o botão de gerar orçamento liberam na hora.
              </p>
            </div>
          </div>
        ) : calculando ? (
          <p className="text-sm font-medium text-teal-800">Calculando aproveitamento de chapas, tempos e impostos...</p>
        ) : erroCalculo ? (
          <p role="alert" className="text-sm text-red-700 font-medium">
            {erroCalculo}
          </p>
        ) : previa ? (
          <div className="space-y-2">
            <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 text-xs">
              <div className="rounded-lg bg-white p-2.5 border border-slate-200">
                <span className="text-slate-500 block">Matéria-Prima</span>
                <strong className="text-sm text-slate-900">{brl(previa.total_custo_mp)}</strong>
              </div>
              <div className="rounded-lg bg-white p-2.5 border border-slate-200">
                <span className="text-slate-500 block">Fabricação / Processos</span>
                <strong className="text-sm text-slate-900">{brl(previa.total_fabricacao)}</strong>
              </div>
              <div className="rounded-lg bg-white p-2.5 border border-slate-200">
                <span className="text-slate-500 block">Reserva + Extras</span>
                <strong className="text-sm text-slate-900">
                  {brl((previa.total_reserva_tecnica || 0) + (previa.total_custo_extra || 0))}
                </strong>
              </div>
              <div className="rounded-lg bg-white p-2.5 border border-slate-200">
                <span className="text-slate-500 block">Tributos + IPI</span>
                <strong className="text-sm text-slate-900">{brl(previa.total_tributos)}</strong>
              </div>
              <div className="rounded-lg bg-teal-700 p-2.5 text-white col-span-2 sm:col-span-1">
                <span className="text-teal-100 block text-[11px]">TOTAL NF (c/ IPI)</span>
                <strong className="text-base">{brl(previa.total_nf)}</strong>
              </div>
            </div>
            {previa.bins_utilizados && previa.bins_utilizados.length > 0 && (
              <p className="text-xs text-slate-600">
                Aproveitamento de chapas: <strong>{previa.bins_utilizados.length} chapa(s)</strong>{" "}
                {previa.bins_utilizados
                  .map((b, i) =>
                    b.analise_cobranca
                      ? `[Chapa ${i + 1}: ${b.analise_cobranca.percentual_cobrado.toFixed(1)}% cobrado]`
                      : ""
                  )
                  .filter(Boolean)
                  .join(" · ")}
              </p>
            )}
          </div>
        ) : null}

        {erroSalvar && (
          <p role="alert" className="text-sm font-medium text-red-700">
            {erroSalvar}
          </p>
        )}

        {salvo ? (
          <div className="rounded-xl border-2 border-emerald-500 bg-emerald-50 p-4 space-y-3">
            <div className="flex items-center gap-2 text-emerald-900">
              <CheckCircle2 className="h-5 w-5 text-emerald-600 shrink-0" />
              <strong className="text-base">
                Orçamento {salvo.numero} gerado com sucesso! ({brl(salvo.total_nf)})
              </strong>
            </div>
            <div className="flex flex-wrap gap-2.5">
              <Link
                href={`/orcamentos/${encodeURIComponent(salvo.id)}`}
                className="inline-flex items-center gap-1.5 rounded-xl bg-teal-700 px-4 py-2.5 text-sm font-semibold text-white hover:bg-teal-800"
              >
                Abrir Orçamento Completo
              </Link>
              <button
                type="button"
                onClick={() => abrirImpressao("html")}
                className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900 px-4 py-2.5 text-sm font-semibold text-white hover:bg-slate-800"
              >
                <FileDown className="h-4 w-4" /> Exportar PDF Comercial (Layout Oficial)
              </button>
              <button
                type="button"
                onClick={() => abrirImpressao("relatorio-html")}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-white px-4 py-2.5 text-sm font-semibold text-slate-800 hover:bg-slate-50"
              >
                <FileDown className="h-4 w-4" /> Relatório de Custos + Tempos de Fabricação
              </button>
            </div>
          </div>
        ) : (
          <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
            <span className="text-xs text-slate-600">
              Gera o orçamento oficial no banco com numeração automática, layout comercial FF Caldeiraria e Página 2 de tempos.
            </span>
            <button
              type="button"
              disabled={salvando || calculando || pendentesDimensao.length > 0 || linhas.length === 0}
              onClick={gerarOrcamentoAgora}
              className="rounded-xl bg-teal-700 px-6 py-3 text-sm font-bold text-white shadow-sm hover:bg-teal-800 disabled:opacity-40 cursor-pointer"
            >
              {salvando ? "Gerando Orçamento..." : "Gerar Orçamento Oficial Agora"}
            </button>
          </div>
        )}
      </div>
    </section>
  );
}
