"use client";

import React, { useState, useEffect, useRef, Suspense } from "react";
import EditorPreservado from "@/components/orcamento/EditorPreservado";
import AppLayout from "@/components/layout/AppLayout";
import { Card } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { Select } from "@/components/ui/Select";
import { Table, TableRow, TableCell } from "@/components/ui/Table";
import DxfUploader from "@/components/orcamento/DxfUploader";
import { Modal } from "@/components/ui/Modal";
import NestingReviewEditor from "@/components/orcamento/NestingReviewEditor";
import NestingComparisonModal from "@/components/orcamento/NestingComparisonModal";
import NestingPreviewModal from "@/components/orcamento/NestingPreviewModal";
import ChatOrcamentistaFF from "@/components/orcamento/ChatOrcamentistaFF";
import { SimulacaoComparacaoResponse } from "@/types";
import { api } from "@/lib/api";
import { CONDICOES_GERAIS_PADRAO } from "@/lib/condicoesPadrao";
import { producaoHabilitada } from "@/lib/producao";
import { DXFResult, Material, Orcamento } from "@/types";
import {
  calcularArea,
  calcularPesoUnitario,
  calcularPesoChapa,
  calcularPecasPorChapa,
  calcularQtdChapas,
  calcularSobra,
  calcularCustoMP,
  calcularTempoCorteLaser,
  calcularTotalFabricacao,
  calcularCustoBasico,
  calcularValorVendaSemImp,
  calcularPrecoComImpostos,
  obterParametrosLaser,
} from "@/lib/calculo";
import {
  User,
  Plus,
  Trash2,
  ChevronRight,
  ChevronLeft,
  DollarSign,
  Layers,
  Sparkles,
  CheckCircle,
  X,
  Edit,
  SlidersHorizontal,
} from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";

function NovoOrcamentoWizardContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const editId = searchParams.get("id");
  const [orcamentoPreservado,setOrcamentoPreservado]=useState<Orcamento|null>(null);
  const [versaoEdicao,setVersaoEdicao]=useState<string|undefined>();
  const modoParam = searchParams.get("modo");
  const iaHabilitada = process.env.NEXT_PUBLIC_AGENTE_IA_HABILITADO === "true";
  const [modoCriacao, setModoCriacao] = useState<"ia" | "manual">(() => {
    if (editId || modoParam === "manual") return "manual";
    return iaHabilitada ? "ia" : "manual";
  });
  const [step, setStep] = useState(1);
  const [reviewOpen, setReviewOpen] = useState(false);
  const loadedReview = useRef<any>(null);
  const [reviewResult, setReviewResult] = useState<any>(null);
  const [reviewMode, setReviewMode] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  // --- Step 1: Cliente Info ---
  const [comparacaoModalOpen, setComparacaoModalOpen] = useState(false);
  const [previewModalOpen, setPreviewModalOpen] = useState(false);
  const [simulacaoResult, setSimulacaoResult] = useState<SimulacaoComparacaoResponse | null>(null);
  const [simulacaoLoading, setSimulacaoLoading] = useState(false);
  const [comparacaoStale, setComparacaoStale] = useState(false);
  const [simulationFingerprint, setSimulationFingerprint] = useState<string | null>(null);
  const [comparisonValidationRequired, setComparisonValidationRequired] = useState(false);
  const [nestingJsonPreview, setNestingJsonPreview] = useState<any[] | null>(null);

  const handleSimularComparacao = async () => {
    setSimulacaoLoading(true);
    setComparacaoStale(false);
    try {
      const clienteNomeFinal = cliente.nome.trim() || "Cliente Geral";
      const payload = {
        cliente: { ...cliente, nome: clienteNomeFinal },
        tipo_venda: tipoVenda,
        ipi_rate: ipiRate,
        taxa_comissao: taxaComissao,
        itens: itens.map(it => ({
          ...it,
          beneficiamento: !!it.beneficiamento,
        }))
      };
      const res = await api.simularComparacao(payload);
      setSimulacaoResult(res);
    } catch (err: any) {
      console.error(err);
      alert(err.message || "Erro ao executar simulação");
    } finally {
      setSimulacaoLoading(false);
    }
  };

  const handleSelectScenario = (cenario: "classico" | "nesting") => {
    if (!simulacaoResult) return;
    const selected = simulacaoResult[cenario];

    setUsarNesting2d(cenario === "nesting");
    setComparacaoStale(false);
    setSimulationFingerprint(selected.fingerprint || null);
    setComparisonValidationRequired(true);

    setCalculado((prev: any) => ({
      ...prev,
      total_custo_mp: selected.total_custo_mp,
      total_fabricacao: selected.total_fabricacao,
      total_preco: selected.total_preco,
      total_nf: selected.total_nf,
      total_tributos: selected.total_tributos,
      total_peso: selected.total_peso,
      total_comissao: selected.total_comissao,
    }));

    setComparacaoModalOpen(false);
  };

  const [nestingStatus, setNestingStatus] = useState(false);
  const [usarNesting2d, setUsarNesting2d] = useState(false);

  const [cliente, setCliente] = useState({
    nome: "",
    email: "",
    telefone: "",
    cnpj: "",
    endereco: "",
    cidade: "",
    estado: "SP",
  });
  const [tipoVenda, setTipoVenda] = useState("pecas");
  const [ipiRate, setIpiRate] = useState(0.05);
  const [taxaComissao, setTaxaComissao] = useState(0.03);
  const [condicaoPagamento, setCondicaoPagamento] = useState("28ddl");
  const [prazoEntrega, setPrazoEntrega] = useState("10 dias úteis");
  const [validade, setValidade] = useState(7);
  const [reservaTecnicaPct, setReservaTecnicaPct] = useState<number>(0);
  const [observacoes, setObservacoes] = useState(CONDICOES_GERAIS_PADRAO);
  const [numeroOrcamento, setNumeroOrcamento] = useState("");
  const [frete, setFrete] = useState("FOB");

  // --- Step 2: Lista de Peças ---
  const [itens, setItens] = useState<any[]>([]);
  const [selectedItemIds, setSelectedItemIds] = useState<string[]>([]);
  const [bulkModalOpen, setBulkModalOpen] = useState(false);
  const [bulkNewMaterial, setBulkNewMaterial] = useState<string>("");
  const [bulkNewEspessura, setBulkNewEspessura] = useState<string>("");
  const [bulkNewQuantidade, setBulkNewQuantidade] = useState<string>("");

  // Tempos das operações para edição em massa
  const [bulkTempoSetup, setBulkTempoSetup] = useState<string>("");
  const [bulkTempoDobra, setBulkTempoDobra] = useState<string>("");
  const [bulkTempoCaldeiraria, setBulkTempoCaldeiraria] = useState<string>("");
  const [bulkTempoSolda, setBulkTempoSolda] = useState<string>("");
  const [bulkTempoGuilhotina, setBulkTempoGuilhotina] = useState<string>("");
  const [bulkTempoUsinagem, setBulkTempoUsinagem] = useState<string>("");
  const [bulkTempoMontagem, setBulkTempoMontagem] = useState<string>("");

  const [materiais, setMateriais] = useState<Material[]>([]);
  const [custosOperacao, setCustosOperacao] = useState<{ [key: string]: number }>({});
  const [dxfItemsToConfigure, setDxfItemsToConfigure] = useState<any[] | null>(null);
  const [editingPecaId, setEditingPecaId] = useState<string | null>(null);
  const [hasEditedNestingDimensions, setHasEditedNestingDimensions] = useState(false);

  // Peça que está sendo editada/adicionada no form manual
  const [novaPeca, setNovaPeca] = useState({
    descricao: "",
    num_desenho: "",
    material: "AÇO CARBONO",
    tipo_material: "S 1020",
    espessura: 3.18,
    largura: 0.0,
    comprimento: 0.0,
    perimetro: 0.0,
    num_entradas: 1,
    quantidade: 1,
    chapa_l: 1200,
    chapa_c: 2400,
    preco_kg: 2.00,
    margem_lucro: 0.30,
    origem_material: "chapa_inteira",
    beneficiamento: false,
    chapa_arranjada: false,
    tempo_corte: 0.0,
    custo_extra: 0.0,

    // Tempos das operações (minutos) e Pintura (R$)
    valor_pintura: 0.0,
    preco_pintura_kg: 0.0,
    valor_final: 0.0,
    tempo_setup: 0.0,
    tempo_dobra: 0.0,
    tempo_caldeiraria: 0.0,
    tempo_solda: 0.0,
    tempo_guilhotina: 0.0,
    tempo_usinagem: 0.0,
    tempo_montagem: 0.0,

    observacoes: "",
  });

  const [sugestaoEstoque, setSugestaoEstoque] = useState<any>(null);
  const [margemGeralPct, setMargemGeralPct] = useState<number>(30);

  const handleUpdateMargemGeral = (val: string | number) => {
    const num = typeof val === "number" ? val : parseFloat(val);
    const safePct = isNaN(num) ? 0 : num;
    setMargemGeralPct(safePct);

    const decimal = safePct / 100;
    const updated = itens.map(it => {
      if (it.ia_preservado && it.ia_snapshot && !(Number(it.valor_final || 0) > 0)) {
        const impPct = Number(it.source_metadata?.impostos_pct_override ?? 0.32);
        const divImp = Math.max(0.05, 1.0 - impPct);
        const vendaSemImp = Number(it.ia_snapshot.custo_basico || 0) * (1.0 + decimal);
        const precoTotal = vendaSemImp / divImp;
        const qtd = Math.max(1, Number(it.quantidade || 1));
        const precoUnit = precoTotal / qtd;
        return {
          ...it,
          margem_lucro: decimal,
          ia_snapshot: {
            ...it.ia_snapshot,
            valor_venda_sem_imp: vendaSemImp,
            preco_unitario_com_imp: precoUnit,
            preco_total: precoTotal,
            total_tributos: precoTotal - vendaSemImp,
            total_nf: precoTotal,
          },
        };
      }
      return {
        ...it,
        margem_lucro: decimal,
      };
    });
    setItens(updated);
    try {
      processarCalculoLocal(updated);
    } catch (err) {
      console.error("Erro ao recalcular margem geral:", err);
    }
  };

  // Keep-alive ping para evitar logout por ociosidade / Render dormir
  useEffect(() => {
    const interval = setInterval(async () => {
      try {
        await api.getMe();
      } catch (err) {
        console.warn("Ping keepalive:", err);
      }
    }, 120000); // 2 minutos
    return () => clearInterval(interval);
  }, []);

  // Carregar materiais e custos padrão do backend no início
  useEffect(() => {
    async function loadNestingStatus() {
      try {
        const res = await api.getNestingStatus();
        setNestingStatus(res.habilitado);
      } catch (err) {
        console.warn("Erro ao carregar status do nesting:", err);
      }
    }
    async function loadMateriais() {
      try {
        const list = await api.getMateriais();
        if (list && list.length > 0) {
          setMateriais(list);
          const firstMat = list[0];
          setNovaPeca(prev => ({
            ...prev,
            material: firstMat.nome,
            tipo_material: firstMat.tipo,
            preco_kg: firstMat.preco_kg
          }));
        }
      } catch (err) {
        console.error("Erro ao carregar materiais, usando backup local:", err);
      }
    }
    async function loadCustos() {
      try {
        const list = await api.getCustosOperacao();
        const map: { [key: string]: number } = {};
        list.forEach(c => {
          map[c.operacao] = parseFloat(c.custo_hora.toString());
        });
        setCustosOperacao(map);
      } catch (err) {
        console.error("Erro ao carregar custos operacionais:", err);
      }
    }
    loadMateriais();
    loadCustos();
    loadNestingStatus();
  }, []);

  // Buscar sugestões de chapa/retalho no estoque
  useEffect(() => {
    async function fetchSugestao() {
      if (
        novaPeca.largura > 0 &&
        novaPeca.comprimento > 0 &&
        novaPeca.espessura > 0 &&
        novaPeca.quantidade > 0
      ) {
        try {
          const res = await api.obterSugestaoEstoque({
            material: novaPeca.material,
            espessura: novaPeca.espessura,
            largura: novaPeca.largura,
            comprimento: novaPeca.comprimento,
            quantidade: novaPeca.quantidade,
          });
          setSugestaoEstoque(res);
        } catch (err) {
          console.error("Erro ao buscar sugestão de estoque:", err);
          setSugestaoEstoque(null);
        }
      } else {
        setSugestaoEstoque(null);
      }
    }
    fetchSugestao();
  }, [
    novaPeca.material,
    novaPeca.espessura,
    novaPeca.largura,
    novaPeca.comprimento,
    novaPeca.quantidade,
  ]);

  // Carregar orçamento se estiver no modo edição
  useEffect(() => {
    if (!editId) return;
    async function loadEditOrcamento() {
      try {
        setLoading(true);
        const data = await api.getOrcamento(editId!);
        setVersaoEdicao(data.updated_at);
        if(data.itens.some(i=>i.source_metadata?.modo_calculo==="chat_ff_caldeiraria")){setOrcamentoPreservado(data);return;}

        // Preencher informações do cliente
        setCliente({
          nome: data.cliente.nome || "",
          email: data.cliente.email || "",
          telefone: data.cliente.telefone || "",
          cnpj: data.cliente.cnpj || "",
          endereco: data.cliente.endereco || "",
          cidade: data.cliente.cidade || "",
          estado: data.cliente.estado || "SP",
        });

        setTipoVenda(data.tipo_venda || "pecas");
        setIpiRate(data.ipi_rate ?? 0.05);
        setTaxaComissao(data.taxa_comissao ?? 0.03);
        setCondicaoPagamento(data.condicao_pagamento || "30 dias");
        setPrazoEntrega(data.prazo_entrega || "15 dias úteis");
        setValidade(data.validade ?? 30);
        setObservacoes(data.observacoes && data.observacoes.trim() ? data.observacoes : CONDICOES_GERAIS_PADRAO);
        setNumeroOrcamento(data.numero || "");
        setFrete(data.frete || "FOB");
        setUsarNesting2d(!!data.usar_nesting_2d);

        // Mapear itens de volta preservando integralmente valores, operações e metadados gerados pela IA
        const getTempo = (ops: any[], name: string) => {
          const op = ops.find(o => o.nome === name);
          return op ? op.tempo_min : 0.0;
        };

        let reservaDetectada = Number(data.reserva_tecnica_pct || 0);
        const mappedItens = data.itens.map((it: any) => {
          const opsOriginais = Array.isArray(it.operacoes) ? it.operacoes : [];
          const metaOriginal = it.source_metadata && typeof it.source_metadata === "object" ? { ...it.source_metadata } : null;
          const custoMpNum = Number(it.custo_mp || 0);
          const totalFabNum = Number(it.total_fabricacao || 0);
          const custoBasicoNum = Number(it.custo_basico || 0);
          const custoExtraNum = Number(it.custo_extra || 0);
          const qtdNum = Math.max(1, Number(it.quantidade || 1));
          const vendaSemImpNum = Number(it.valor_venda_sem_imp || 0);
          const precoUnitNum = Number(it.preco_unitario_com_imp || 0);
          const precoTotalNum = Number(it.preco_total || 0);
          const tributosNum = Number(it.total_tributos || 0);
          const tempoLaserTotal = Number(it.tempo_corte_laser || 0);

          const isItemIA =
            metaOriginal?.modo_calculo === "chat_ff_caldeiraria" ||
            (!it.beneficiamento && Number(it.preco_kg || 0) === 0 && custoMpNum > 0 && precoTotalNum > 0);

          let metaEfetivo = metaOriginal;
          if (isItemIA) {
            const custoDireto = custoMpNum + totalFabNum + custoExtraNum * qtdNum;
            const resPctItem =
              metaOriginal?.reserva_tecnica_pct != null
                ? Number(metaOriginal.reserva_tecnica_pct)
                : custoDireto > 0 && custoBasicoNum > custoDireto + 0.01
                ? Number(((custoBasicoNum - custoDireto) / custoDireto).toFixed(4))
                : 0.05;
            if (resPctItem > reservaDetectada) reservaDetectada = resPctItem;

            const impPctItem =
              metaOriginal?.impostos_pct_override != null
                ? Number(metaOriginal.impostos_pct_override)
                : precoTotalNum > 0 && vendaSemImpNum > 0
                ? Number(((precoTotalNum - vendaSemImpNum) / precoTotalNum).toFixed(4))
                : 0.32;

            const opsCostSum = opsOriginais.reduce((acc: number, op: any) => {
              const t = Number(op?.tempo_min || 0);
              const ch = Number(op?.custo_hora ?? 0);
              return acc + ((t * qtdNum) / 60.0) * ch;
            }, 0);
            const custoHoraLaserInf =
              metaOriginal?.custo_hora_laser != null
                ? Number(metaOriginal.custo_hora_laser)
                : tempoLaserTotal > 0 && totalFabNum > opsCostSum + 0.01
                ? Number((((totalFabNum - opsCostSum) * 60.0) / tempoLaserTotal).toFixed(2))
                : undefined;

            metaEfetivo = {
              ...(metaOriginal || {}),
              modo_calculo: "chat_ff_caldeiraria",
              ocultar_detalhes_pdf_comercial: metaOriginal?.ocultar_detalhes_pdf_comercial ?? true,
              custo_mp_lote_ff: metaOriginal?.custo_mp_lote_ff ?? custoMpNum,
              reserva_tecnica_pct: resPctItem,
              impostos_pct_override: impPctItem,
              quantidade_calibracao_ff: metaOriginal?.quantidade_calibracao_ff ?? qtdNum,
              ...(custoHoraLaserInf !== undefined ? { custo_hora_laser: custoHoraLaserInf } : {}),
            };
          }

          return {
            id: it.id || `item-${Date.now()}-${Math.random().toString(36).substr(2, 9)}`,
            descricao: it.descricao || "",
            num_desenho: "",
            material: it.material || "AÇO CARBONO",
            tipo_material: it.tipo_material || "",
            espessura: it.espessura || 0,
            largura: it.largura || 0,
            comprimento: it.comprimento || 0,
            perimetro: it.perimetro || 0,
            num_entradas: it.num_entradas ?? (tempoLaserTotal > 0 ? 1 : 0),
            quantidade: qtdNum,
            chapa_l: it.chapa_l || 1200,
            chapa_c: it.chapa_c || 2400,
            preco_kg: it.preco_kg || 0,
            margem_lucro: it.margem_lucro ?? 0.3,
            origem_material: it.origem_material || "chapa_inteira",
            vetor_svg: it.vetor_svg || null,
            beneficiamento: !!it.beneficiamento,
            chapa_arranjada: !!it.chapa_arranjada,
            tempo_corte: it.tempo_corte || 0.0,
            custo_extra: custoExtraNum,
            valor_pintura: it.valor_pintura ?? it.preco_pintura_kg ?? 0.0,
            preco_pintura_kg: it.preco_pintura_kg ?? it.valor_pintura ?? 0.0,
            valor_final: it.valor_final ?? 0.0,
            tempo_setup: getTempo(opsOriginais, "SET-UP"),
            tempo_dobra: getTempo(opsOriginais, "DOBRA"),
            tempo_caldeiraria: getTempo(opsOriginais, "CALDEIRARIA"),
            tempo_solda: getTempo(opsOriginais, "SOLDA"),
            tempo_guilhotina: getTempo(opsOriginais, "GUILHOTINA"),
            tempo_usinagem: getTempo(opsOriginais, "USINAGEM INTERNA"),
            tempo_montagem: getTempo(opsOriginais, "MONTAGEM"),
            observacoes: it.observacoes || "",
            source_metadata: metaEfetivo,
            operacoes_originais: opsOriginais,
            ia_preservado: isItemIA,
            ia_snapshot: isItemIA
              ? {
                  custo_mp: custoMpNum,
                  total_fabricacao: totalFabNum,
                  custo_basico: custoBasicoNum,
                  valor_venda_sem_imp: vendaSemImpNum,
                  preco_unitario_com_imp: precoUnitNum,
                  preco_total: precoTotalNum,
                  total_tributos: tributosNum,
                  peso_total: Number(it.peso_total || 0),
                  total_nf: Number(it.total_nf || precoTotalNum),
                }
              : null,
          };
        });

        setReservaTecnicaPct(reservaDetectada);
        if (mappedItens.length > 0 && mappedItens[0].margem_lucro != null) {
          setMargemGeralPct(Math.round(Number(mappedItens[0].margem_lucro) * 100));
        }

        if (data.nesting_json?.[0]?.modo_cobranca) {
          loadedReview.current = {...data, bins_utilizados: data.nesting_json};
        }
        setItens(mappedItens);
      } catch (err) {
        console.error("Erro ao carregar orçamento para edição:", err);
        alert("Erro ao carregar orçamento para edição.");
      } finally {
        setLoading(false);
      }
    }
    loadEditOrcamento();
  }, [editId]);

  const handleAddPeca = () => {
    if (!novaPeca.descricao) {
      alert("Informe pelo menos a descrição da peça.");
      return;
    }

    if (editingPecaId) {
      setItens(
        itens.map((it) => {
          if (it.id !== editingPecaId) return it;
          if (it.ia_preservado && it.ia_snapshot) {
            const precoOriginalArred = Number(it.ia_snapshot.preco_unitario_com_imp.toFixed(2));
            const novoValorFinal = Number(novaPeca.valor_final || 0);
            const qtdNova = Math.max(1, Number(novaPeca.quantidade || 1));
            const mudouValorManual = novoValorFinal > 0 && Math.abs(novoValorFinal - precoOriginalArred) > 0.005;
            const mudouQtd = qtdNova !== Number(it.quantidade || 1);

            // Se o operador zerou valor_final e colocou preço/kg para recalcular manualmente, libera o modo IA
            if (novoValorFinal <= 0 && Number(novaPeca.preco_kg || 0) > 0) {
              return {
                ...novaPeca,
                id: editingPecaId,
                ia_preservado: false,
                ia_snapshot: null,
                source_metadata: null,
                operacoes_originais: null,
              };
            }

            // Preserva custos/operações da IA; se editou preço unitário ou quantidade, aplica o novo preço unitário
            const unitEfetivo = mudouValorManual ? novoValorFinal : it.ia_snapshot.preco_unitario_com_imp;
            const totalEfetivo = unitEfetivo * qtdNova;
            const impPct = Number(it.source_metadata?.impostos_pct_override ?? 0.32);
            const vendaSemImpNova = totalEfetivo * (1.0 - impPct);
            const valorFinalPersistir =
              mudouValorManual || mudouQtd ? Number(unitEfetivo.toFixed(2)) : Number(it.valor_final || 0);

            return {
              ...it,
              ...novaPeca,
              id: editingPecaId,
              valor_final: valorFinalPersistir,
              source_metadata: it.source_metadata
                ? { ...it.source_metadata, quantidade_calibracao_ff: qtdNova }
                : null,
              operacoes_originais: it.operacoes_originais,
              ia_preservado: true,
              ia_snapshot: {
                ...it.ia_snapshot,
                preco_unitario_com_imp: unitEfetivo,
                preco_total: totalEfetivo,
                valor_venda_sem_imp: mudouValorManual || mudouQtd ? vendaSemImpNova : it.ia_snapshot.valor_venda_sem_imp,
                total_tributos: mudouValorManual || mudouQtd ? totalEfetivo - vendaSemImpNova : it.ia_snapshot.total_tributos,
                total_nf: totalEfetivo,
              },
            };
          }
          return { ...novaPeca, id: editingPecaId };
        })
      );
      setEditingPecaId(null);
    } else {
      setItens([...itens, { ...novaPeca, id: Date.now().toString() + Math.random().toString(36).substr(2, 9) }]);
    }
    setHasEditedNestingDimensions(true);

    // Reset form peça mantendo material/configurações anteriores
    setNovaPeca(prev => ({
      ...prev,
      descricao: "",
      num_desenho: "",
      largura: 0,
      comprimento: 0,
      perimetro: 0,
      num_entradas: 1,
      quantidade: 1,
      origem_material: "chapa_inteira",
      beneficiamento: false,
      chapa_arranjada: false,
      tempo_corte: 0,
      custo_extra: 0,
      valor_pintura: 0.0,
      preco_pintura_kg: 0.0,
      valor_final: 0.0,
      tempo_setup: 0.0,
      tempo_dobra: 0.0,
      tempo_caldeiraria: 0.0,
      tempo_solda: 0.0,
      tempo_guilhotina: 0.0,
      tempo_usinagem: 0.0,
      tempo_montagem: 0.0,
      observacoes: ""
    }));
  };

  const handleRemovePeca = (id: string) => {
    setItens(itens.filter(it => it.id !== id));
    if (editingPecaId === id) {
      setEditingPecaId(null);
    }
    setHasEditedNestingDimensions(true);
  };

  const handleEditPeca = (item: any) => {
    setNovaPeca({
      descricao: item.descricao || "",
      num_desenho: item.num_desenho || "",
      material: item.material || "AÇO CARBONO",
      tipo_material: item.tipo_material || "",
      espessura: item.espessura ?? 3.18,
      largura: item.largura ?? 0,
      comprimento: item.comprimento ?? 0,
      perimetro: item.perimetro ?? 0,
      num_entradas: item.num_entradas ?? 1,
      quantidade: item.quantidade ?? 1,
      chapa_l: item.chapa_l ?? 1200,
      chapa_c: item.chapa_c ?? 2400,
      preco_kg: item.preco_kg ?? 2.00,
      margem_lucro: item.margem_lucro ?? 0.30,
      origem_material: item.origem_material || "chapa_inteira",
      beneficiamento: !!item.beneficiamento,
      chapa_arranjada: !!item.chapa_arranjada,
      tempo_corte: item.tempo_corte ?? 0,
      custo_extra: item.custo_extra ?? 0,
      valor_pintura: item.valor_pintura ?? item.preco_pintura_kg ?? 0,
      preco_pintura_kg: item.preco_pintura_kg ?? item.valor_pintura ?? 0,
      valor_final:
        item.valor_final && item.valor_final > 0
          ? item.valor_final
          : item.ia_preservado && item.ia_snapshot
          ? Number(item.ia_snapshot.preco_unitario_com_imp.toFixed(2))
          : 0,
      tempo_setup: item.tempo_setup ?? 0,
      tempo_dobra: item.tempo_dobra ?? 0,
      tempo_caldeiraria: item.tempo_caldeiraria ?? 0,
      tempo_solda: item.tempo_solda ?? 0,
      tempo_guilhotina: item.tempo_guilhotina ?? 0,
      tempo_usinagem: item.tempo_usinagem ?? 0,
      tempo_montagem: item.tempo_montagem ?? 0,
      observacoes: item.observacoes || ""
    });
    setEditingPecaId(item.id);

    // Rolar a tela suavemente para o formulário de peças
    const element = document.getElementById("peca-form-card");
    if (element) {
      element.scrollIntoView({ behavior: "smooth" });
    }
  };

  const handleOpenBulkEdit = () => {
    setBulkNewMaterial("");
    setBulkNewEspessura("");
    setBulkNewQuantidade("");
    setBulkTempoSetup("");
    setBulkTempoDobra("");
    setBulkTempoCaldeiraria("");
    setBulkTempoSolda("");
    setBulkTempoGuilhotina("");
    setBulkTempoUsinagem("");
    setBulkTempoMontagem("");
    setBulkModalOpen(true);
  };

  const handleApplyBulkEdit = () => {
    if (selectedItemIds.length === 0) return;

    const updatedItens = itens.map((it) => {
      if (selectedItemIds.includes(it.id)) {
        let mat = it.material;
        let esp = it.espessura;
        let qty = it.quantidade;
        let setup = it.tempo_setup;
        let dobra = it.tempo_dobra;
        let caldeiraria = it.tempo_caldeiraria;
        let solda = it.tempo_solda;
        let guilhotina = it.tempo_guilhotina;
        let usinagem = it.tempo_usinagem;
        let montagem = it.tempo_montagem;
        let precoKg = it.preco_kg;
        let tipoMat = it.tipo_material;

        if (bulkNewMaterial) {
          mat = bulkNewMaterial;
          const matched = materiais.find(m => m.nome === bulkNewMaterial);
          tipoMat = matched ? matched.tipo : tipoMat;
          precoKg = matched ? matched.preco_kg : precoKg;
        }

        if (bulkNewEspessura) {
          const parsedEsp = parseFloat(String(bulkNewEspessura).replace(",", "."));
          if (!isNaN(parsedEsp)) {
            esp = parsedEsp;
          }
        }

        if (bulkNewQuantidade) {
          const parsedQty = parseInt(String(bulkNewQuantidade), 10);
          if (!isNaN(parsedQty)) {
            qty = parsedQty;
          }
        }

        if (bulkTempoSetup) {
          const parsed = parseFloat(String(bulkTempoSetup).replace(",", "."));
          if (!isNaN(parsed)) setup = parsed;
        }
        if (bulkTempoDobra) {
          const parsed = parseFloat(String(bulkTempoDobra).replace(",", "."));
          if (!isNaN(parsed)) dobra = parsed;
        }
        if (bulkTempoCaldeiraria) {
          const parsed = parseFloat(String(bulkTempoCaldeiraria).replace(",", "."));
          if (!isNaN(parsed)) caldeiraria = parsed;
        }
        if (bulkTempoSolda) {
          const parsed = parseFloat(String(bulkTempoSolda).replace(",", "."));
          if (!isNaN(parsed)) solda = parsed;
        }
        if (bulkTempoGuilhotina) {
          const parsed = parseFloat(String(bulkTempoGuilhotina).replace(",", "."));
          if (!isNaN(parsed)) guilhotina = parsed;
        }
        if (bulkTempoUsinagem) {
          const parsed = parseFloat(String(bulkTempoUsinagem).replace(",", "."));
          if (!isNaN(parsed)) usinagem = parsed;
        }
        if (bulkTempoMontagem) {
          const parsed = parseFloat(String(bulkTempoMontagem).replace(",", "."));
          if (!isNaN(parsed)) montagem = parsed;
        }

        return {
          ...it,
          material: mat,
          tipo_material: tipoMat,
          preco_kg: precoKg,
          espessura: esp,
          quantidade: qty,
          tempo_setup: setup,
          tempo_dobra: dobra,
          tempo_caldeiraria: caldeiraria,
          tempo_solda: solda,
          tempo_guilhotina: guilhotina,
          tempo_usinagem: usinagem,
          tempo_montagem: montagem,
        };
      }
      return it;
    });

    setItens(updatedItens);
    setSelectedItemIds([]);
    setBulkModalOpen(false);
    setHasEditedNestingDimensions(true);
  };

  const handleDxfSuccess = (dxfs: DXFResult[]) => {
    const mapped = dxfs.map((dxf, index) => {
      const defaultMaterial = materiais.find(m => m.nome === "AÇO CARBONO") || materiais[0];
      return {
        id: `dxf-${Date.now()}-${index}-${Math.random().toString(36).substr(2, 9)}`,
        descricao: dxf.filename ? dxf.filename.replace(/\.dxf$/i, "") : `Peça DXF ${index + 1}`,
        num_desenho: "",
        material: defaultMaterial ? defaultMaterial.nome : "AÇO CARBONO",
        tipo_material: defaultMaterial ? defaultMaterial.tipo : "S 1020",
        espessura: 3.18,
        largura: dxf.largura,
        comprimento: dxf.comprimento,
        perimetro: dxf.perimetro,
        num_entradas: dxf.num_entradas,
        quantidade: 1,
        chapa_l: 1200,
        chapa_c: 2400,
        preco_kg: defaultMaterial ? defaultMaterial.preco_kg : 2.00,
        margem_lucro: 0.30,
        beneficiamento: false,
        origem_material: "chapa_inteira",
        vetor_svg: (dxf as any).vetor_svg,
        source_metadata: (dxf as any).source_metadata,

        // Tempos padrão (iniciam em 0 para peças importadas por DXF)
        tempo_setup: 0.0,
        tempo_dobra: 0.0,
        tempo_caldeiraria: 0.0,
        tempo_solda: 0.0,
        tempo_guilhotina: 0.0,
        tempo_usinagem: 0.0,
        tempo_montagem: 0.0,

        observacoes: "",
      };
    });
    setDxfItemsToConfigure(mapped);
  };

  // --- Step 3: Cálculos e Revisão ---
  const [calculado, setCalculado] = useState<any>(null);

  const processarCalculoLocal = (itensList?: any[]) => {
    // Simular o cálculo do backend localmente para pré-visualização instantânea.
    // Impostos dependendo do Estado e Tipo de Venda
    // 7% ICMS se AC, AL, AP, AM, BA, CE, ES, GO, MA, MT, MS, PA, PB, PE, PI, RN, RO, RR, SE, TO, ZFM
    // 12% se MG, PR, RJ, RS, SC, SP(equipamento)
    // 18% se SP(peças)
    const targetItens = itensList || itens;

    let icmsRate = 0.18;
    const est7 = ["AC", "AL", "AP", "AM", "BA", "CE", "ES", "GO", "MA", "MT", "MS", "PA", "PB", "PE", "PI", "RN", "RO", "RR", "SE", "TO", "ZFM"];
    const est12 = ["MG", "PR", "RJ", "RS", "SC"];

    const estado = cliente?.estado || "SP";
    if (est7.includes(estado)) {
      icmsRate = 0.07;
    } else if (est12.includes(estado) || (estado === "SP" && tipoVenda === "equipamento")) {
      icmsRate = 0.12;
    }

    const totalImpostos = icmsRate + 0.0065 + 0.03 + 0.0108 + 0.012; // ICMS + PIS + COFINS + CSLL + IRPJ
    const fatorCalculo = 1.0 - totalImpostos;

    let totalPreco = 0.0;
    let totalCustoMp = 0.0;
    let totalFabricacao = 0.0;
    let totalPeso = 0.0;
    let totalTributosAcum = 0.0;

    const itensCalculados = targetItens.map((item) => {
      // Preserva integralmente os valores gerados pela IA enquanto o item não for recalculado manualmente
      if (item.ia_preservado && item.ia_snapshot) {
        const snap = item.ia_snapshot;
        const qtd = Math.max(1, Number(item.quantidade || 1));
        const valorFinal = Number(item.valor_final || 0);
        const precoUnitComImp = valorFinal > 0 ? valorFinal : Number(snap.preco_unitario_com_imp || 0);
        const precoTotalItem = precoUnitComImp * qtd;
        const custoMp = Number(snap.custo_mp || 0);
        const totalFab = Number(snap.total_fabricacao || 0);
        const pesoTotal = Number(snap.peso_total || 0);
        const impPct = Number(item.source_metadata?.impostos_pct_override ?? 0.32);
        const vendaSemImp =
          valorFinal > 0 ? precoTotalItem * (1.0 - impPct) : Number(snap.valor_venda_sem_imp || precoTotalItem * (1.0 - impPct));
        const tributosItem = precoTotalItem - vendaSemImp;

        totalPreco += precoTotalItem;
        totalCustoMp += custoMp;
        totalFabricacao += totalFab;
        totalPeso += pesoTotal;
        totalTributosAcum += tributosItem;

        return {
          ...item,
          beneficiamento: !!item.beneficiamento,
          chapa_arranjada: !!item.chapa_arranjada,
          valor_final: valorFinal,
          peso_total: pesoTotal,
          custo_basico: Number(snap.custo_basico || 0),
          valor_venda_sem_imp: vendaSemImp,
          preco_unitario_com_imp: precoUnitComImp,
          preco_total: precoTotalItem,
          custo_mp: custoMp,
          total_fabricacao: totalFab,
          custo_extra: item.custo_extra || 0.0,
          tempo_corte: item.tempo_corte || 0.0,
        };
      }

      const matNome = item.material || "AÇO CARBONO";
      // 1. Velocidade de avanço baseada em material e espessura do cadastro de parâmetros laser
      const { velocidade: avanco, peck } = obterParametrosLaser(matNome, item.espessura || 0);

      // 2. Tempo corte laser (retorna tempo total do lote arredondado para cima, ou usa o tempo_corte manual)
      const tempoCorteManual = item.tempo_corte || 0.0;
      const tempoLaserTotal = tempoCorteManual > 0.0
        ? tempoCorteManual * (item.quantidade || 1)
        : calcularTempoCorteLaser(item.perimetro || 0, avanco, item.num_entradas || 1, peck, item.quantidade || 1);

      // 3. Área e Peso
      const mat = matNome.toUpperCase().trim();
      const densidade = mat.includes("INOX") ? 8.2 : (mat.includes("ALUM") ? 3.2 : 7.86);

      const chapaArranjada = !!item.chapa_arranjada;
      let area = 0;
      let pesoUnit = 0;
      let pesoTotal = 0;

      if (chapaArranjada) {
        const largCalc = item.chapa_l || 1200;
        const compCalc = (item.comprimento || 0) + 20.0;
        area = (largCalc / 1000.0) * (compCalc / 1000.0);
        pesoUnit = item.espessura * largCalc * compCalc * densidade / 1000000.0;
        pesoTotal = item.quantidade * pesoUnit;
      } else {
        area = calcularArea(item.largura, item.comprimento);
        pesoUnit = calcularPesoUnitario(item.largura, item.comprimento, item.espessura);
        const pad = Math.max(item.espessura, 5.0);
        pesoTotal = item.quantidade * (item.espessura * (item.largura + pad) * (item.comprimento + pad) * densidade / 1000000.0);
      }

      // 4. Aproveitamento de chapa
      const pecasChapa = calcularPecasPorChapa(item.chapa_l, item.chapa_c, item.largura, item.comprimento, item.espessura);
      const qtdChapas = calcularQtdChapas(item.quantidade, pecasChapa);
      const sobra = calcularSobra(pecasChapa, qtdChapas, item.quantidade);
      const retalho = sobra * pesoUnit;

      // 5. Custo Matéria Prima (com IPI rate)
      const beneficiamento = !!item.beneficiamento;
      const custoMp = beneficiamento ? 0.0 : calcularCustoMP(pesoTotal, item.preco_kg, ipiRate);

      // 6. Fabricação (tempos e custos de hora reais ou default R$ 10.00/h + Pintura R$/kg)
      const getCusto = (nome: string) => custosOperacao[nome] ?? 10.00;

      const operacoes = [
        { tempo_min: tempoLaserTotal, custo_hora: getCusto("CORTE LASER") },
        { tempo_min: (item.tempo_setup || 0) * item.quantidade, custo_hora: getCusto("SET-UP") },
        { tempo_min: (item.tempo_dobra || 0) * item.quantidade, custo_hora: getCusto("DOBRA") },
        { tempo_min: (item.tempo_caldeiraria || 0) * item.quantidade, custo_hora: getCusto("CALDEIRARIA") },
        { tempo_min: (item.tempo_solda || 0) * item.quantidade, custo_hora: getCusto("SOLDA") },
        { tempo_min: (item.tempo_guilhotina || 0) * item.quantidade, custo_hora: getCusto("GUILHOTINA") },
        { tempo_min: (item.tempo_usinagem || 0) * item.quantidade, custo_hora: getCusto("USINAGEM INTERNA") },
        { tempo_min: (item.tempo_montagem || 0) * item.quantidade, custo_hora: getCusto("MONTAGEM") },
      ];
      const custoPintura = (item.valor_pintura || 0.0) > 0
        ? (item.valor_pintura || 0.0) * item.quantidade
        : pesoTotal * (item.preco_pintura_kg || 0.0);
      const totalFab = calcularTotalFabricacao(operacoes) + custoPintura;

      // 7. Pricing (adiciona o custo_extra)
      const custoExtraTotal = (item.custo_extra || 0.0) * item.quantidade;
      const custoBasico = calcularCustoBasico(totalFab, custoMp) + custoExtraTotal;
      const vendaSemImp = calcularValorVendaSemImp(custoBasico, item.margem_lucro);
      const vendaSemImpUnit = item.quantidade > 0 ? vendaSemImp / item.quantidade : 0;

      const valorFinal = item.valor_final || 0.0;
      let precoUnitComImp = 0.0;
      let precoTotalItem = 0.0;

      if (valorFinal > 0) {
        precoUnitComImp = valorFinal;
        precoTotalItem = valorFinal * (item.quantidade || 1);
      } else {
        precoUnitComImp = calcularPrecoComImpostos(vendaSemImpUnit, totalImpostos);
        precoTotalItem = precoUnitComImp * item.quantidade;
      }

      totalPreco += precoTotalItem;
      totalCustoMp += custoMp;
      totalFabricacao += totalFab;
      totalPeso += pesoTotal;
      totalTributosAcum += precoTotalItem * totalImpostos;

      return {
        ...item,
        beneficiamento,
        chapa_arranjada: chapaArranjada,
        valor_final: valorFinal,
        peso_total: pesoTotal,
        custo_basico: custoBasico,
        valor_venda_sem_imp: vendaSemImp,
        preco_unitario_com_imp: precoUnitComImp,
        preco_total: precoTotalItem,
        custo_mp: custoMp,
        total_fabricacao: totalFab,
        custo_extra: item.custo_extra || 0.0,
        tempo_corte: item.tempo_corte || 0.0,
      };
    });

    const valorIpi = totalPreco * ipiRate;
    const totalNf = totalPreco + valorIpi;
    const totalTributos = totalTributosAcum;
    const totalComissao = (totalPreco * fatorCalculo) * taxaComissao;

    const resultadoLocal = {
      itens: itensCalculados,
      total_preco: totalPreco,
      total_custo_mp: totalCustoMp,
      total_fabricacao: totalFabricacao,
      total_peso: totalPeso,
      total_tributos: totalTributos,
      total_nf: totalNf,
      total_comissao: totalComissao,
    };
    setCalculado(resultadoLocal);
    return resultadoLocal;
  };

  useEffect(() => {
    if (step === 3 && itens.length > 0 && !reviewResult) {
      processarCalculoLocal();
    }
  }, [step, ipiRate, taxaComissao]);

  useEffect(() => {
    if (loadedReview.current) {
      setReviewResult(loadedReview.current);
      setReviewMode(loadedReview.current.bins_utilizados[0].modo_cobranca);
      setCalculado(loadedReview.current);
      setComparisonValidationRequired(true);
      setComparacaoStale(true);
      loadedReview.current = null;
      return;
    }
    setReviewResult(null);
    setReviewMode(null);
    if (simulationFingerprint) {
      setComparacaoStale(true);
      setSimulationFingerprint(null);
      setSimulacaoResult(null);
    }
  }, [itens, ipiRate, taxaComissao, tipoVenda, cliente.estado]);

  const reviewPayload = () => ({
    cliente: {...cliente, nome: cliente.nome.trim() || "Cliente Geral"},
    tipo_venda: tipoVenda, ipi_rate: ipiRate, taxa_comissao: taxaComissao,
    itens: itens.map(it => ({
          vetor_svg: it.vetor_svg || null,
          source_metadata: it.source_metadata || null,
          descricao: it.descricao || "Peça sem descrição",
          material: it.material || "AÇO CARBONO",
          tipo_material: it.tipo_material || "",
          espessura: it.espessura || 0,
          largura: it.largura || 0,
          comprimento: it.comprimento || 0,
          perimetro: it.perimetro || 0,
          num_entradas: it.num_entradas ?? (it.tempo_corte > 0 ? 1 : 0),
          quantidade: it.quantidade || 1,
          chapa_l: it.chapa_l || 1200,
          chapa_c: it.chapa_c || 2400,
          preco_kg: it.preco_kg || 0,
          margem_lucro: it.margem_lucro ?? 0.30,
          origem_material: it.origem_material || "chapa_inteira",
          beneficiamento: !!it.beneficiamento,
          custo_extra: it.custo_extra || 0,
          tempo_corte: it.tempo_corte || 0,
          preco_pintura_kg: it.valor_pintura || it.preco_pintura_kg || 0,
          valor_pintura: it.valor_pintura || it.preco_pintura_kg || 0,
          valor_final: it.valor_final || 0,
          observacoes: it.observacoes || "",
          operacoes:
            it.ia_preservado && Array.isArray(it.operacoes_originais)
              ? it.operacoes_originais
              : [
                  { nome: "DOBRA", tempo_min: it.tempo_dobra || 0 },
                  { nome: "SOLDA", tempo_min: it.tempo_solda || 0 },
                  { nome: "GUILHOTINA", tempo_min: it.tempo_guilhotina || 0 },
                  { nome: "USINAGEM INTERNA", tempo_min: it.tempo_usinagem || 0 },
                  { nome: "MONTAGEM", tempo_min: it.tempo_montagem || 0 },
                ],
        }))
  });

  const handleSave = async (status: string) => {
    if (itens.length === 0) {
      alert("Por favor, adicione pelo menos uma peça ao orçamento antes de salvar.");
      setStep(2);
      return;
    }

    if (comparisonValidationRequired && (comparacaoStale || !simulationFingerprint)) {
      alert("O cálculo precisa ser comparado novamente antes de salvar.");
      return;
    }

    const clienteNomeFinal = cliente.nome.trim() || "Cliente Geral";
    const clientePayload = {
      ...cliente,
      nome: clienteNomeFinal,
    };

    setLoading(true);
    try {
      const payload = {
        numero: numeroOrcamento.trim() || undefined,
        cliente: clientePayload,
        tipo_venda: tipoVenda,
        ipi_rate: ipiRate,
        taxa_comissao: taxaComissao,
        reserva_tecnica_pct: reservaTecnicaPct > 0 ? reservaTecnicaPct : undefined,
        condicao_pagamento: condicaoPagamento,
        prazo_entrega: prazoEntrega,
        frete,
        validade,
        observacoes,
        usar_nesting_2d: reviewMode ? false : usarNesting2d,
        modo_cobranca_nesting: reviewMode,
        layout_revisao: reviewResult?.bins_utilizados,
        simulation_fingerprint: simulationFingerprint,
        comparison_validation_required: comparisonValidationRequired,
        itens: reviewPayload().itens
      };

      let resultId = editId;
      if (editId) {
        await api.updateOrcamento(editId,{...payload,versao:versaoEdicao});
      } else {
        const result = await api.createOrcamento(payload);
        resultId = result.id;
      }

      // Atualizar status
      if (resultId && !(status === "aprovado" && producaoHabilitada)) {
        await api.updateStatus(resultId, status);
      }

      router.push(`/orcamentos/${resultId}`);
    } catch (err: any) {
      console.error("Erro ao salvar orçamento:", err);
      if (err?.message?.includes("409") || err?.status === 409) {
          setComparacaoStale(true);
          setSimulationFingerprint(null);
          alert(err?.message || "O cálculo mudou desde a comparação. Compare novamente antes de salvar.");
        } else {
        alert(err?.message || "Erro ao salvar orçamento. Verifique os dados inseridos.");
      }
    } finally {
      setLoading(false);
    }
  };

  const formatCurrency = (val: number | undefined | null) => {
    if (val === undefined || val === null || isNaN(val)) return "R$ 0,00";
    return val.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
  };

  if(orcamentoPreservado)return <EditorPreservado original={orcamentoPreservado}/>;

  return (
    <AppLayout>
      <div className="flex flex-col gap-5">
        {/* Header Unificado: Orçamentista IA + Lançamento Manual em um só lugar */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-xl font-bold text-slate-900 tracking-tight">
              {editId ? "Editar Orçamento" : "Novo Orçamento"}
            </h1>
            <p className="text-xs text-slate-500 mt-0.5">
              {modoCriacao === "ia" && !editId
                ? "Envie desenhos, ZIP ou prints no chat para gerar o orçamento completo automaticamente"
                : "Lançamento manual detalhado com importação DXF, arranjo de chapas e cálculo por margem"}
            </p>
          </div>

          {!editId && iaHabilitada && (
            <div className="inline-flex items-center rounded-lg border border-slate-200 bg-slate-100/90 p-1">
              <button
                type="button"
                onClick={() => setModoCriacao("ia")}
                className={`inline-flex items-center gap-1.5 rounded-md px-3.5 py-1.5 text-xs font-semibold transition-all cursor-pointer ${
                  modoCriacao === "ia"
                    ? "bg-slate-900 text-white shadow-2xs"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                <Sparkles className="h-3.5 w-3.5" />
                Orçamentista IA (Chat)
              </button>
              <button
                type="button"
                onClick={() => setModoCriacao("manual")}
                className={`inline-flex items-center gap-1.5 rounded-md px-3.5 py-1.5 text-xs font-semibold transition-all cursor-pointer ${
                  modoCriacao === "manual"
                    ? "bg-slate-900 text-white shadow-2xs"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                <SlidersHorizontal className="h-3.5 w-3.5" />
                Lançamento Manual
              </button>
            </div>
          )}
        </div>

        {!editId && iaHabilitada && modoCriacao === "ia" ? (
          <ChatOrcamentistaFF />
        ) : (
          <>
        {/* Wizard Steps Indicator */}
        <div className="flex items-center gap-4 bg-white border border-slate-200 rounded-xl px-5 py-3.5">
          <div className="flex items-center gap-2">
            <span className={`h-6 w-6 rounded-full flex items-center justify-center text-xs font-bold ${
              step >= 1 ? "bg-teal-700 text-white" : "bg-slate-100 text-slate-500"
            }`}>1</span>
            <span className={`text-xs font-semibold ${step >= 1 ? "text-slate-900" : "text-slate-500"}`}>
              Dados do Cliente
            </span>
          </div>
          <ChevronRight className="h-4 w-4 text-slate-400" />
          <div className="flex items-center gap-2">
            <span className={`h-6 w-6 rounded-full flex items-center justify-center text-xs font-bold ${
              step >= 2 ? "bg-teal-700 text-white" : "bg-slate-100 text-slate-500"
            }`}>2</span>
            <span className={`text-xs font-semibold ${step >= 2 ? "text-slate-900" : "text-slate-500"}`}>
              Peças & Operações
            </span>
          </div>
          <ChevronRight className="h-4 w-4 text-slate-400" />
          <div className="flex items-center gap-2">
            <span className={`h-6 w-6 rounded-full flex items-center justify-center text-xs font-bold ${
              step >= 3 ? "bg-teal-700 text-white" : "bg-slate-100 text-slate-500"
            }`}>3</span>
            <span className={`text-xs font-semibold ${step >= 3 ? "text-slate-900" : "text-slate-500"}`}>
              Revisão & Cálculo
            </span>
          </div>
        </div>

        {/* Step 1: Cliente */}
        {step === 1 && (
          <Card header="1. Identificação do Cliente">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <Input
                label="Nome do Cliente / Razão Social"
                placeholder="Ex: Indústria Metalúrgica Silva LTDA"
                value={cliente.nome}
                onChange={e => setCliente({ ...cliente, nome: e.target.value })}
              />
              <Input
                label="Número do Orçamento (Opcional)"
                placeholder="Ex: 1960 ou N° Personalizado"
                value={numeroOrcamento}
                onChange={e => setNumeroOrcamento(e.target.value)}
              />
              <Input
                label="CNPJ / CPF"
                placeholder="00.000.000/0000-00"
                value={cliente.cnpj}
                onChange={e => setCliente({ ...cliente, cnpj: e.target.value })}
              />
              <Input
                label="E-mail"
                type="email"
                placeholder="compras@cliente.com.br"
                value={cliente.email}
                onChange={e => setCliente({ ...cliente, email: e.target.value })}
              />
              <Input
                label="Telefone"
                placeholder="(11) 98888-7777"
                value={cliente.telefone}
                onChange={e => setCliente({ ...cliente, telefone: e.target.value })}
              />
              <Input
                label="Endereço de Faturamento"
                placeholder="Rua das Indústrias, 450 - Bairro Industrial"
                value={cliente.endereco}
                onChange={e => setCliente({ ...cliente, endereco: e.target.value })}
              />
              <div className="grid grid-cols-2 gap-4">
                <Input
                  label="Cidade"
                  placeholder="Sorocaba"
                  value={cliente.cidade}
                  onChange={e => setCliente({ ...cliente, cidade: e.target.value })}
                />
                <Select
                  label="Estado (Destino)"
                  value={cliente.estado}
                  onChange={e => setCliente({ ...cliente, estado: e.target.value })}
                  options={[
                    { value: "SP", label: "São Paulo (SP)" },
                    { value: "MG", label: "Minas Gerais (MG)" },
                    { value: "RJ", label: "Rio de Janeiro (RJ)" },
                    { value: "PR", label: "Paraná (PR)" },
                    { value: "SC", label: "Santa Catarina (SC)" },
                    { value: "RS", label: "Rio Grande do Sul (RS)" },
                    { value: "GO", label: "Goiás (GO)" },
                    { value: "BA", label: "Bahia (BA)" },
                    { value: "PE", label: "Pernambuco (PE)" },
                    { value: "CE", label: "Ceará (CE)" },
                    { value: "DF", label: "Distrito Federal (DF)" },
                    { value: "AM", label: "Amazonas (AM)" },
                    { value: "ZFM", label: "Zona Franca (ZFM)" },
                  ]}
                />
              </div>
            </div>

            <div className="border-t border-gray-200 pt-6 mt-6 grid grid-cols-1 md:grid-cols-3 gap-4">
              <Select
                label="Tipo de Venda"
                value={tipoVenda}
                onChange={e => setTipoVenda(e.target.value)}
                options={[
                  { value: "pecas", label: "Peças Industriais (18% ICMS base SP)" },
                  { value: "equipamento", label: "Equipamento/Máquina (12% ICMS base SP)" },
                ]}
              />
              <Input
                label="IPI (%)"
                type="number"
                step="0.01"
                value={ipiRate * 100}
                onChange={e => setIpiRate(parseFloat(e.target.value) / 100)}
              />
              <Input
                label="Comissão Operador (%)"
                type="number"
                step="0.1"
                value={taxaComissao * 100}
                onChange={e => setTaxaComissao(parseFloat(e.target.value) / 100)}
              />
            </div>



            <div className="flex justify-end mt-6">
              <Button
                onClick={() => {
                  if (!cliente.nome) {
                    alert("Por favor, informe o nome do cliente.");
                    return;
                  }
                  setStep(2);
                }}
                className="flex items-center gap-2"
              >
                Próximo <ChevronRight className="h-4 w-4" />
              </Button>
            </div>
          </Card>
        )}

        {/* Step 2: Peças */}
        {step === 2 && (
          <div className="flex flex-col gap-6">
            {/* DXF Drag and Drop Zone */}
            <Card header="Importação Automática via DXF/CAD">
              <DxfUploader onSuccess={handleDxfSuccess} />
            </Card>

            {/* Modal de Configuração de Peças DXF Múltiplas */}
            <Modal
              isOpen={dxfItemsToConfigure !== null}
              onClose={() => setDxfItemsToConfigure(null)}
              title="Configurar Peças DXF Importadas"
              size="xl"
            >
              {dxfItemsToConfigure && (
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    setItens((prev) => [...prev, ...dxfItemsToConfigure]);
                    setDxfItemsToConfigure(null);
                  }}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      if (
                        e.target instanceof HTMLInputElement &&
                        e.target.type !== "button" &&
                        e.target.type !== "submit"
                      ) {
                        e.preventDefault();
                        setItens((prev) => [...prev, ...dxfItemsToConfigure]);
                        setDxfItemsToConfigure(null);
                      }
                    }
                  }}
                  className="flex flex-col gap-6 max-h-[70vh]"
                >
                  <div className="overflow-y-auto max-h-[50vh] pr-2">
                    <table className="w-full text-left border-collapse min-w-[1200px]">
                      <thead>
                        <tr className="border-b border-gray-200 text-xs font-semibold text-slate-600">
                          <th className="py-3 px-2">Desenho / Descrição</th>
                          <th className="py-3 px-2">Dimensões (mm)</th>
                          <th className="py-3 px-2">Material</th>
                          <th className="py-3 px-2 w-16">Esp. (mm)</th>
                          <th className="py-3 px-2 w-16">Qtd</th>
                          <th className="py-3 px-2 w-24 text-center">Beneficiamento</th>
                          <th className="py-3 px-2 w-20">Preço Kg</th>
                          <th className="py-3 px-2 w-20">Margem %</th>
                          <th className="py-3 px-2 w-20">Dobra (min)</th>
                          <th className="py-3 px-2 w-20">Solda (min)</th>
                          <th className="py-3 px-2 w-20">Usinagem (min)</th>
                          <th className="py-3 px-2 w-20">Custo Extra (min)</th>
                          <th className="py-3 px-2 w-24">Perímetro (mm)</th>
                          <th className="py-3 px-2 w-16">Entradas</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-white/5 text-xs text-slate-700">
                        {dxfItemsToConfigure.map((item, idx) => (
                          <tr key={item.id}>
                            <td className="py-3 px-2">
                              <div className="flex flex-col gap-1 w-full max-w-[180px]">
                                <span className="font-semibold text-xs text-teal-600 truncate block" title={item.descricao}>
                                  {item.descricao}
                                </span>
                                <input
                                  type="text"
                                  className="bg-gray-50 border border-gray-200 rounded px-2 py-1 text-xs focus:outline-none focus:border-blue-500 w-full text-slate-700"
                                  placeholder="Descrição amigável"
                                  value={item.descricao}
                                  onChange={(e) => {
                                    const updated = [...dxfItemsToConfigure];
                                    updated[idx].descricao = e.target.value;
                                    setDxfItemsToConfigure(updated);
                                  }}
                                />
                              </div>
                            </td>
                            <td className="py-3 px-2 text-xs font-medium text-slate-600">
                              {item.largura} x {item.comprimento}
                            </td>
                            <td className="py-3 px-2">
                              <select
                                className="bg-[#12121e] border border-gray-200 rounded px-2 py-1 text-xs text-slate-700 focus:outline-none focus:border-blue-500 w-full"
                                value={item.material}
                                onChange={(e) => {
                                  const matched = materiais.find(m => m.nome === e.target.value);
                                  const updated = [...dxfItemsToConfigure];
                                  updated[idx].material = e.target.value;
                                  updated[idx].tipo_material = matched ? matched.tipo : "";
                                  updated[idx].preco_kg = matched ? matched.preco_kg : 2.00;
                                  setDxfItemsToConfigure(updated);
                                }}
                              >
                                <option value="AÇO CARBONO">AÇO CARBONO</option>
                                <option value="INOX">INOX</option>
                                <option value="ALUMÍNIO">ALUMÍNIO</option>
                              </select>
                            </td>
                            <td className="py-3 px-2">
                              <input
                                type="number"
                                step="0.01"
                                className="bg-gray-50 border border-gray-200 rounded px-2 py-1 text-xs focus:outline-none focus:border-blue-500 w-full text-slate-700"
                                value={item.espessura}
                                onChange={(e) => {
                                  const updated = [...dxfItemsToConfigure];
                                  updated[idx].espessura = parseFloat(e.target.value) || 0.0;
                                  setDxfItemsToConfigure(updated);
                                }}
                              />
                            </td>
                            <td className="py-3 px-2">
                              <input
                                type="number"
                                className="bg-gray-50 border border-gray-200 rounded px-2 py-1 text-xs focus:outline-none focus:border-blue-500 w-full text-slate-700"
                                value={item.quantidade}
                                onChange={(e) => {
                                  const updated = [...dxfItemsToConfigure];
                                  updated[idx].quantidade = parseInt(e.target.value) || 1;
                                  setDxfItemsToConfigure(updated);
                                }}
                              />
                            </td>
                            <td className="py-3 px-2 text-center">
                              <input
                                type="checkbox"
                                checked={!!item.beneficiamento}
                                onChange={(e) => {
                                  const updated = [...dxfItemsToConfigure];
                                  updated[idx].beneficiamento = e.target.checked;
                                  setDxfItemsToConfigure(updated);
                                }}
                                className="rounded border-gray-300 text-teal-600 focus:ring-teal-500 cursor-pointer h-4 w-4"
                                title="Beneficiamento (Material Fornecido Pelo Cliente)"
                              />
                            </td>
                            <td className="py-3 px-2">
                              <input
                                type="number"
                                step="0.01"
                                className="bg-gray-50 border border-gray-200 rounded px-2 py-1 text-xs focus:outline-none focus:border-blue-500 w-full text-slate-700"
                                value={item.preco_kg}
                                onChange={(e) => {
                                  const updated = [...dxfItemsToConfigure];
                                  updated[idx].preco_kg = parseFloat(e.target.value) || 0.0;
                                  setDxfItemsToConfigure(updated);
                                }}
                              />
                            </td>
                            <td className="py-3 px-2">
                              <input
                                type="number"
                                className="bg-gray-50 border border-gray-200 rounded px-2 py-1 text-xs focus:outline-none focus:border-blue-500 w-full text-slate-700"
                                value={item.margem_lucro * 100}
                                onChange={(e) => {
                                  const updated = [...dxfItemsToConfigure];
                                  updated[idx].margem_lucro = (parseFloat(e.target.value) || 0.0) / 100;
                                  setDxfItemsToConfigure(updated);
                                }}
                              />
                            </td>
                            <td className="py-3 px-2">
                              <input
                                type="number"
                                step="0.1"
                                className="bg-gray-50 border border-gray-200 rounded px-2 py-1 text-xs focus:outline-none focus:border-blue-500 w-full text-slate-700"
                                value={item.tempo_dobra}
                                onChange={(e) => {
                                  const updated = [...dxfItemsToConfigure];
                                  updated[idx].tempo_dobra = parseFloat(e.target.value) || 0.0;
                                  setDxfItemsToConfigure(updated);
                                }}
                              />
                            </td>
                            <td className="py-3 px-2">
                              <input
                                type="number"
                                step="0.1"
                                className="bg-gray-50 border border-gray-200 rounded px-2 py-1 text-xs focus:outline-none focus:border-blue-500 w-full text-slate-700"
                                value={item.tempo_solda}
                                onChange={(e) => {
                                  const updated = [...dxfItemsToConfigure];
                                  updated[idx].tempo_solda = parseFloat(e.target.value) || 0.0;
                                  setDxfItemsToConfigure(updated);
                                }}
                              />
                            </td>
                            <td className="py-3 px-2">
                              <input
                                type="number"
                                step="0.1"
                                className="bg-gray-50 border border-gray-200 rounded px-2 py-1 text-xs focus:outline-none focus:border-blue-500 w-full text-slate-700"
                                value={item.tempo_usinagem}
                                onChange={(e) => {
                                  const updated = [...dxfItemsToConfigure];
                                  updated[idx].tempo_usinagem = parseFloat(e.target.value) || 0.0;
                                  setDxfItemsToConfigure(updated);
                                }}
                              />
                            </td>
                            <td className="py-3 px-2">
                              <input
                                type="number"
                                step="0.1"
                                className="bg-gray-50 border border-gray-200 rounded px-2 py-1 text-xs focus:outline-none focus:border-blue-500 w-full text-slate-700"
                                value={item.tempo_setup}
                                onChange={(e) => {
                                  const updated = [...dxfItemsToConfigure];
                                  updated[idx].tempo_setup = parseFloat(e.target.value) || 0.0;
                                  setDxfItemsToConfigure(updated);
                                }}
                              />
                            </td>
                            <td className="py-3 px-2">
                              <input
                                type="number"
                                className="bg-gray-50 border border-gray-200 rounded px-2 py-1 text-xs focus:outline-none focus:border-blue-500 w-full text-slate-700"
                                value={item.perimetro}
                                onChange={(e) => {
                                  const updated = [...dxfItemsToConfigure];
                                  updated[idx].perimetro = parseFloat(e.target.value) || 0.0;
                                  setDxfItemsToConfigure(updated);
                                }}
                              />
                            </td>
                            <td className="py-3 px-2">
                              <input
                                type="number"
                                className="bg-gray-50 border border-gray-200 rounded px-2 py-1 text-xs focus:outline-none focus:border-blue-500 w-full text-slate-700"
                                value={item.num_entradas}
                                onChange={(e) => {
                                  const updated = [...dxfItemsToConfigure];
                                  updated[idx].num_entradas = parseInt(e.target.value) || 1;
                                  setDxfItemsToConfigure(updated);
                                }}
                              />
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>

                  {/* Botões de Ação */}
                  <div className="flex justify-end gap-3 border-t border-gray-200 pt-4 mt-2">
                    <Button type="button" variant="secondary" onClick={() => setDxfItemsToConfigure(null)}>
                      Cancelar
                    </Button>
                    <Button type="submit">
                      Adicionar Peças ao Orçamento
                    </Button>
                  </div>
                </form>
              )}
            </Modal>

            {/* Manual item form */}
            <Card header={editingPecaId ? "Editar Peça Selecionada" : "Adicionar Peça"} id="peca-form-card">
              <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
                <div className="md:col-span-2">
                  <Input
                    label="Descrição da Peça"
                    placeholder="Ex: Suporte de fixação dobrado"
                    value={novaPeca.descricao}
                    onChange={e => setNovaPeca({ ...novaPeca, descricao: e.target.value })}
                  />
                </div>
                <Input
                  label="Número do Desenho"
                  placeholder="Ex: DES-9821-A"
                  value={novaPeca.num_desenho}
                  onChange={e => setNovaPeca({ ...novaPeca, num_desenho: e.target.value })}
                />
                <Input
                  label="Quantidade"
                  type="number"
                  value={novaPeca.quantidade}
                  onChange={e => setNovaPeca({ ...novaPeca, quantidade: parseInt(e.target.value) || 1 })}
                />
              </div>

              <div className="grid grid-cols-1 md:grid-cols-4 gap-4 mt-4">
                <Select
                  label="Material"
                  value={novaPeca.material}
                  onChange={e => {
                    const matched = materiais.find(m => m.nome === e.target.value);
                    setNovaPeca({
                      ...novaPeca,
                      material: e.target.value,
                      tipo_material: matched ? matched.tipo : "",
                      preco_kg: matched ? matched.preco_kg : 2.00
                    });
                  }}
                  options={[
                    { value: "AÇO CARBONO", label: "AÇO CARBONO" },
                    { value: "INOX", label: "INOX" },
                    { value: "ALUMÍNIO", label: "ALUMÍNIO" },
                  ]}
                />
                <Input
                  label="Espessura (mm)"
                  type="number"
                  step="0.01"
                  value={novaPeca.espessura}
                  onChange={e => setNovaPeca({ ...novaPeca, espessura: parseFloat(e.target.value) || 1.0 })}
                />
                <Input
                  label="Largura Peça (mm)"
                  type="number"
                  value={novaPeca.largura}
                  onChange={e => {
                    const larg = parseFloat(e.target.value) || 0;
                    const comp = novaPeca.comprimento || 0;
                    setNovaPeca({
                      ...novaPeca,
                      largura: larg,
                      perimetro: (larg + comp) * 2
                    });
                  }}
                />
                <Input
                  label="Comprimento Peça (mm)"
                  type="number"
                  value={novaPeca.comprimento}
                  onChange={e => {
                    const comp = parseFloat(e.target.value) || 0;
                    const larg = novaPeca.largura || 0;
                    setNovaPeca({
                      ...novaPeca,
                      comprimento: comp,
                      perimetro: (larg + comp) * 2
                    });
                  }}
                />
              </div>

              <div className="grid grid-cols-1 md:grid-cols-4 gap-4 mt-4">
                <Input
                  label="Perímetro de Corte (mm)"
                  type="number"
                  value={novaPeca.perimetro}
                  onChange={e => setNovaPeca({ ...novaPeca, perimetro: parseFloat(e.target.value) || 0 })}
                />
                <Input
                  label="Nº Entradas"
                  type="number"
                  value={novaPeca.num_entradas}
                  onChange={e => setNovaPeca({ ...novaPeca, num_entradas: parseInt(e.target.value) || 1 })}
                />
                <Input
                  label="Preço Material (R$/Kg)"
                  type="number"
                  step="0.01"
                  value={novaPeca.preco_kg}
                  onChange={e => setNovaPeca({ ...novaPeca, preco_kg: parseFloat(e.target.value) || 0 })}
                />
                <Input
                  label="Custo Extra (R$)"
                  type="number"
                  step="0.01"
                  value={novaPeca.custo_extra}
                  onChange={e => setNovaPeca({ ...novaPeca, custo_extra: parseFloat(e.target.value) || 0 })}
                />
              </div>

              {/* Opção de Beneficiamento */}
              <div className="flex items-center gap-2 mt-4 bg-teal-50/80 border border-teal-200 p-3 rounded-xl">
                <input
                  type="checkbox"
                  id="checkbox-beneficiamento"
                  checked={!!novaPeca.beneficiamento}
                  onChange={e => setNovaPeca({ ...novaPeca, beneficiamento: e.target.checked })}
                  className="rounded border-gray-300 text-teal-600 focus:ring-teal-500 cursor-pointer h-4 w-4"
                />
                <label htmlFor="checkbox-beneficiamento" className="text-xs font-bold text-slate-800 cursor-pointer select-none">
                  Beneficiamento (Material Fornecido Pelo Cliente)
                  <span className="block text-[10px] text-slate-500 font-normal">
                    Ao selecionar essa opção, o custo da matéria-prima será desconsiderado no cálculo (R$ 0,00) e serão cobrados apenas os processos de fabricação.
                  </span>
                </label>
              </div>

              {/* Origem de Chapa e Estoque */}
              <div className="border-t border-gray-200 pt-4 mt-4">
                <h4 className="text-xs font-bold text-slate-600 mb-3 uppercase tracking-wider">
                  Configuração de Material e Origem
                </h4>
                <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                  <div className="grid grid-cols-2 gap-3">
                    <Input
                      label="Largura Chapa (mm)"
                      type="number"
                      value={novaPeca.chapa_l}
                      onChange={e => setNovaPeca({ ...novaPeca, chapa_l: parseFloat(e.target.value) || 1200 })}
                    />
                    <Input
                      label="Comprimento Chapa (mm)"
                      type="number"
                      value={novaPeca.chapa_c}
                      onChange={e => setNovaPeca({ ...novaPeca, chapa_c: parseFloat(e.target.value) || 2400 })}
                    />
                  </div>

                  <div className="md:col-span-2">
                    <Select
                      label="Origem do Material"
                      value={novaPeca.origem_material || "chapa_inteira"}
                      onChange={e => setNovaPeca({ ...novaPeca, origem_material: e.target.value })}
                      options={(() => {
                        const opts = [
                          { value: "chapa_inteira", label: "Chapa Inteira (Do Estoque)" },
                          { value: "cliente", label: "Material do Cliente" },
                        ];
                        if (sugestaoEstoque?.retalhos_disponiveis) {
                          sugestaoEstoque.retalhos_disponiveis.forEach((r: any) => {
                            opts.push({
                              value: `retalho_${r.id}`,
                              label: `Retalho ${r.largura}x${r.comprimento} mm (Disponível no Estoque - Qtd: ${r.quantidade})`,
                            });
                          });
                        }
                        if (novaPeca.origem_material && novaPeca.origem_material.startsWith("retalho_")) {
                          if (!opts.some(o => o.value === novaPeca.origem_material)) {
                            opts.push({
                              value: novaPeca.origem_material,
                              label: "Retalho Atual (Selecionado)",
                            });
                          }
                        }
                        return opts;
                      })()}
                    />

                    {sugestaoEstoque?.sugestao && (
                      <div className="mt-2 text-[11px] text-teal-600 font-semibold flex items-center gap-1.5 bg-blue-500/5 border border-blue-500/10 px-3 py-2 rounded-lg">
                        <Sparkles className="h-3.5 w-3.5 text-teal-600 animate-pulse shrink-0" />
                        <span>{sugestaoEstoque.sugestao}</span>
                        {sugestaoEstoque.opcao_sugerida && novaPeca.origem_material !== sugestaoEstoque.opcao_sugerida && (
                          <button
                            type="button"
                            onClick={() => setNovaPeca({ ...novaPeca, origem_material: sugestaoEstoque.opcao_sugerida })}
                            className="ml-auto text-blue-300 hover:text-blue-200 underline cursor-pointer text-[10px]"
                          >
                            Aplicar Sugestão
                          </button>
                        )}
                      </div>
                    )}
                  </div>
                </div>
              </div>

              {/* Tempos operacionais */}
              <div className="border-t border-gray-200 pt-4 mt-4">
                <h4 className="text-xs font-bold text-slate-600 mb-3 uppercase tracking-wider">
                  Tempos de Operação Adicionais (minutos)
                </h4>
                <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-7 gap-3">
                  <Input
                    label="CORTE (min)"
                    type="number"
                    value={novaPeca.tempo_corte}
                    onChange={e => setNovaPeca({ ...novaPeca, tempo_corte: parseFloat(e.target.value) || 0 })}
                  />
                  <Input
                    label="DOBRA"
                    type="number"
                    value={novaPeca.tempo_dobra}
                    onChange={e => setNovaPeca({ ...novaPeca, tempo_dobra: parseFloat(e.target.value) || 0 })}
                  />
                  <Input
                    label="SOLDA"
                    type="number"
                    value={novaPeca.tempo_solda}
                    onChange={e => setNovaPeca({ ...novaPeca, tempo_solda: parseFloat(e.target.value) || 0 })}
                  />
                  <Input
                    label="GUILHOTINA"
                    type="number"
                    value={novaPeca.tempo_guilhotina}
                    onChange={e => setNovaPeca({ ...novaPeca, tempo_guilhotina: parseFloat(e.target.value) || 0 })}
                  />
                  <Input
                    label="USINAGEM"
                    type="number"
                    value={novaPeca.tempo_usinagem}
                    onChange={e => setNovaPeca({ ...novaPeca, tempo_usinagem: parseFloat(e.target.value) || 0 })}
                  />
                  <Input
                    label="MONTAGEM"
                    type="number"
                    value={novaPeca.tempo_montagem}
                    onChange={e => setNovaPeca({ ...novaPeca, tempo_montagem: parseFloat(e.target.value) || 0 })}
                  />
                  <Input
                    label="PINTURA / TRAT. SUPERF. (R$)"
                    type="number"
                    placeholder="0.00"
                    value={novaPeca.valor_pintura || novaPeca.preco_pintura_kg || 0}
                    onChange={e => {
                      const val = parseFloat(e.target.value) || 0;
                      setNovaPeca({ ...novaPeca, valor_pintura: val, preco_pintura_kg: val });
                    }}
                  />
                  <Input
                    label="VALOR FINAL UNITÁRIO (R$)"
                    type="number"
                    placeholder="0.00"
                    value={novaPeca.valor_final || 0}
                    onChange={e => {
                      const val = parseFloat(e.target.value) || 0;
                      setNovaPeca({ ...novaPeca, valor_final: val });
                    }}
                  />
                </div>
              </div>

              <div className="flex justify-end gap-3 mt-5">
                {editingPecaId && (
                  <Button
                    variant="ghost"
                    onClick={() => {
                      setEditingPecaId(null);
                      setNovaPeca({
                        descricao: "",
                        num_desenho: "",
                        material: "AÇO CARBONO",
                        tipo_material: "S 1020",
                        espessura: 3.18,
                        largura: 0.0,
                        comprimento: 0.0,
                        perimetro: 0.0,
                        num_entradas: 1,
                        quantidade: 1,
                        chapa_l: 1200,
                        chapa_c: 2400,
                        preco_kg: 2.00,
                        margem_lucro: 0.30,
                        origem_material: "chapa_inteira",
                        beneficiamento: false,
                        chapa_arranjada: false,
                        tempo_corte: 0.0,
                        custo_extra: 0.0,
                        valor_pintura: 0.0,
                        preco_pintura_kg: 0.0,
                        valor_final: 0.0,
                        tempo_setup: 0.0,
                        tempo_dobra: 0.0,
                        tempo_caldeiraria: 0.0,
                        tempo_solda: 0.0,
                        tempo_guilhotina: 0.0,
                        tempo_usinagem: 0.0,
                        tempo_montagem: 0.0,
                        observacoes: "",
                      });
                    }}
                    className="text-slate-600 hover:text-slate-700 select-none cursor-pointer"
                  >
                    Cancelar Edição
                  </Button>
                )}
                <Button
                  variant={editingPecaId ? "primary" : "secondary"}
                  onClick={handleAddPeca}
                  className={`flex items-center gap-1 select-none cursor-pointer ${editingPecaId ? "bg-blue-600 hover:bg-blue-700 text-white border-none shadow-sm" : ""}`}
                >
                  {editingPecaId ? <CheckCircle className="h-4 w-4" /> : <Plus className="h-4 w-4" />}
                  {editingPecaId ? "Salvar Alterações" : "Adicionar à Lista"}
                </Button>
              </div>
            </Card>

            {/* List of added pieces */}
            <Card header={`Peças Adicionadas (${itens.length})`}>
              {itens.length > 0 ? (
                <div className="flex flex-col gap-4">
                  {/* Barra de Ações para Edição em Massa */}
                  <div className="flex justify-between items-center bg-gray-50 border border-gray-200 px-4 py-2 rounded-lg text-xs">
                    <span className="text-slate-600 font-semibold">
                      Selecione peças na tabela para habilitar a edição em massa.
                    </span>
                    {selectedItemIds.length > 0 && (
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={handleOpenBulkEdit}
                        className="h-7 text-[10px] cursor-pointer bg-teal-50 border-teal-200 text-teal-600 hover:bg-blue-600/20 px-3 flex items-center gap-1 select-none font-bold"
                      >
                        <Edit className="h-3 w-3" /> Editar em Massa ({selectedItemIds.length})
                      </Button>
                    )}
                  </div>

                  {(() => {
                    const allSelected = itens.length > 0 && itens.every(it => selectedItemIds.includes(it.id));
                    const someSelected = itens.some(it => selectedItemIds.includes(it.id));

                    const tableHeaders = [
                      <input
                        key="select-all-budget-items"
                        type="checkbox"
                        checked={allSelected}
                        ref={(el) => {
                          if (el) {
                            el.indeterminate = someSelected && !allSelected;
                          }
                        }}
                        onChange={(e) => {
                          if (e.target.checked) {
                            setSelectedItemIds(itens.map(it => it.id));
                          } else {
                            setSelectedItemIds([]);
                          }
                        }}
                        className="rounded border-gray-200 bg-white border-gray-300 text-blue-600 focus:ring-blue-500 cursor-pointer"
                      />,
                      "Item",
                      "Descrição",
                      "Material / Esp.",
                      "Qtd",
                      "Origem",
                      "Dimensões",
                      "Valor (Unit. / Total)",
                      "Ações"
                    ];

                    return (
                      <Table headers={tableHeaders}>
                        {itens.map((item, idx) => (
                          <TableRow key={item.id}>
                            <TableCell className="w-10 text-center">
                              <input
                                type="checkbox"
                                checked={selectedItemIds.includes(item.id)}
                                onChange={() => {
                                  setSelectedItemIds(prev =>
                                    prev.includes(item.id) ? prev.filter(id => id !== item.id) : [...prev, item.id]
                                  );
                                }}
                                className="rounded border-gray-200 bg-white border-gray-300 text-teal-700 focus:ring-teal-600 cursor-pointer"
                              />
                            </TableCell>
                            <TableCell className="font-bold">{idx + 1}</TableCell>
                            <TableCell>
                              <div className="flex flex-col">
                                <span className="font-medium text-slate-900">{item.descricao}</span>
                                {item.ia_preservado && (
                                  <span className="text-[10px] font-semibold text-teal-700">
                                    Valor calculado pela IA preservado
                                  </span>
                                )}
                              </div>
                            </TableCell>
                            <TableCell>
                              <div className="flex flex-col gap-0.5">
                                <span>{item.material} {item.espessura}mm</span>
                                {item.beneficiamento && (
                                  <span className="text-[10px] font-bold text-amber-700 bg-amber-50 border border-amber-200 px-1.5 py-0.5 rounded w-max">
                                    Beneficiamento (Mat. Cliente)
                                  </span>
                                )}
                                {item.chapa_arranjada && (
                                  <span className="text-[10px] font-bold text-amber-800 bg-amber-100 border border-amber-300 px-1.5 py-0.5 rounded w-max">
                                    Chapa Arranjada
                                  </span>
                                )}
                              </div>
                            </TableCell>
                            <TableCell className="text-center">{item.quantidade}</TableCell>
                            <TableCell>
                              <span className="text-[10px] uppercase font-semibold px-2 py-0.5 rounded bg-gray-50 border border-gray-200 text-slate-600">
                                {item.origem_material === "cliente"
                                  ? "Cliente"
                                  : item.origem_material?.startsWith("retalho_")
                                  ? "Retalho"
                                  : "Chapa Inteira"}
                              </span>
                            </TableCell>
                            <TableCell>{item.largura} x {item.comprimento} mm</TableCell>
                            <TableCell className="tabular-nums">
                              {item.ia_preservado && item.ia_snapshot ? (
                                <div className="flex flex-col">
                                  <span className="font-semibold text-slate-900">
                                    {formatCurrency(item.valor_final > 0 ? item.valor_final : item.ia_snapshot.preco_unitario_com_imp)}
                                  </span>
                                  <span className="text-[11px] text-slate-500">
                                    Total: {formatCurrency((item.valor_final > 0 ? item.valor_final : item.ia_snapshot.preco_unitario_com_imp) * (item.quantidade || 1))}
                                  </span>
                                </div>
                              ) : item.valor_final > 0 ? (
                                <span className="font-semibold text-slate-900">
                                  {formatCurrency(item.valor_final)}
                                </span>
                              ) : (
                                <span className="text-xs text-slate-400">Calculado na revisão</span>
                              )}
                            </TableCell>
                            <TableCell>
                              <div className="flex gap-2">
                                <Button
                                  size="sm"
                                  variant="ghost"
                                  onClick={() => handleEditPeca(item)}
                                  className="p-1 text-teal-600 hover:bg-blue-950/20 select-none cursor-pointer"
                                  title="Editar Peça"
                                >
                                  <Edit className="h-4 w-4" />
                                </Button>
                                <Button
                                  size="sm"
                                  variant="ghost"
                                  onClick={() => handleRemovePeca(item.id)}
                                  className="p-1 text-red-400 hover:bg-red-950/20 select-none cursor-pointer"
                                  title="Excluir Peça"
                                >
                                  <Trash2 className="h-4 w-4" />
                                </Button>
                              </div>
                            </TableCell>
                          </TableRow>
                        ))}
                      </Table>
                    );
                  })()}

                  <div className="flex flex-col sm:flex-row justify-between items-center gap-4 mt-6 border-t border-gray-200 pt-4">
                    <Button variant="secondary" onClick={() => setStep(1)} className="flex items-center gap-1">
                      <ChevronLeft className="h-4 w-4" /> Voltar
                    </Button>
                    <div className="flex items-center gap-3">
                      <div className="flex items-center gap-2 bg-gray-50 border border-gray-200 px-3 py-1.5 rounded-xl">
                        <span className="text-xs font-bold text-slate-700">Margem de Lucro Geral (%):</span>
                        <input
                          type="number"
                          step="1"
                          className="w-16 bg-white border border-gray-300 rounded px-2 py-1 text-xs font-bold text-slate-800 text-center focus:border-teal-500 focus:outline-none"
                          value={margemGeralPct === 0 ? "" : margemGeralPct}
                          onChange={(e) => handleUpdateMargemGeral(e.target.value)}
                        />
                      </div>
                      <Button onClick={() => {
                        const res = processarCalculoLocal(itens);
                        setCalculado(res);
                        setStep(3);
                      }} className="flex items-center gap-1">
                        Calcular e Revisar <ChevronRight className="h-4 w-4" />
                      </Button>
                    </div>
                  </div>
                </div>
              ) : (
                <div className="py-12 flex flex-col items-center justify-center text-slate-500 gap-2">
                  <Layers className="h-8 w-8 text-slate-700" />
                  <span className="text-sm">Nenhuma peça adicionada ao orçamento.</span>
                </div>
              )}
            </Card>
          </div>
        )}

        {/* Step 3: Revisão */}
        {step === 3 && calculado && (
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            {/* Detailed summary of items */}
            <div className="lg:col-span-2 flex flex-col gap-6">
              <Card header="Revisão das Peças Calculadas">
                <Table headers={["Descrição", "Qtd", "Peso Total", "Custo MP", "Fabricação", "Preço s/ Imp", "Total c/ Imp"]}>
                  {calculado.itens.map((item: any, idx: number) => (
                    <TableRow key={idx}>
                      <TableCell className="font-semibold text-slate-800">{item.descricao}</TableCell>
                      <TableCell className="text-center">{item.quantidade}</TableCell>
                      <TableCell>{item.peso_total.toFixed(2)} kg</TableCell>
                      <TableCell>
                        <div className="flex flex-col">
                          <span>{formatCurrency(item.custo_mp)}</span>
                          {item.beneficiamento && (
                            <span className="text-[10px] text-amber-600 font-semibold">Beneficiamento</span>
                          )}
                        </div>
                      </TableCell>
                      <TableCell>{formatCurrency(item.total_fabricacao)}</TableCell>
                      <TableCell className="tabular-nums">
                        {formatCurrency(item.valor_venda_sem_imp ?? item.preco_unitario_com_imp * (1 - 0.2393) * item.quantidade)}
                      </TableCell>
                      <TableCell className="font-bold text-slate-800 tabular-nums">{formatCurrency(item.preco_total)}</TableCell>
                    </TableRow>
                  ))}
                </Table>
              </Card>

              <Card header="Condições de Fornecimento e Entrega">
                <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
                  <Input
                    label="Condição de Pagamento"
                    value={condicaoPagamento}
                    onChange={e => setCondicaoPagamento(e.target.value)}
                  />
                  <Input
                    label="Prazo de Entrega"
                    value={prazoEntrega}
                    onChange={e => setPrazoEntrega(e.target.value)}
                  />
                  <Select
                    label="Frete"
                    value={frete}
                    onChange={e => setFrete(e.target.value)}
                    options={[
                      { value: "FOB", label: "FOB (Retirada pelo cliente)" },
                      { value: "CIF", label: "CIF (Entrega no destino)" },
                    ]}
                  />
                  <Input
                    label="Validade (dias)"
                    type="number"
                    value={validade}
                    onChange={e => setValidade(parseInt(e.target.value) || 30)}
                  />
                </div>
                <div className="mt-4">
                  <div className="flex items-center justify-between mb-1.5">
                    <label className="block text-xs font-semibold text-slate-600">
                      Condições Gerais de Fornecimento
                    </label>
                    <button
                      type="button"
                      onClick={() => setObservacoes(CONDICOES_GERAIS_PADRAO)}
                      className="text-[11px] font-semibold text-teal-700 hover:underline cursor-pointer"
                    >
                      Restaurar texto padrão
                    </button>
                  </div>
                  <textarea
                    rows={10}
                    placeholder="Condições gerais de fornecimento..."
                    value={observacoes}
                    onChange={e => setObservacoes(e.target.value)}
                    className="w-full bg-white border border-slate-300 rounded-lg px-3 py-2.5 text-xs text-slate-800 focus:border-teal-600 focus:outline-none resize-y leading-relaxed"
                  />
                </div>
              </Card>
            </div>

            {/* Calculations Breakdown Sidebar */}
            <div className="flex flex-col gap-6">


              <Card
                header={
                  <div className="flex items-center gap-1.5 text-teal-600">
                    <Sparkles className="h-4.5 w-4.5" />
                    <span>Resumo Financeiro (NF)</span>
                  </div>
                }
              >
                <div className="space-y-4">
                  <div className="flex justify-between text-sm">
                    <span className="text-slate-600">Total Matéria-Prima:</span>
                    <span className="font-medium text-slate-700">{formatCurrency(calculado.total_custo_mp)}</span>
                  </div>
                  <div className="flex justify-between text-sm">
                    <span className="text-slate-600">Total Fabricação:</span>
                    <span className="font-medium text-slate-700">{formatCurrency(calculado.total_fabricacao)}</span>
                  </div>
                  <div className="flex justify-between text-sm">
                    <span className="text-slate-600">Peso Total Orçado:</span>
                    <span className="font-medium text-slate-700">{calculado.total_peso.toFixed(2)} kg</span>
                  </div>

                  <div className="border-t border-gray-200 my-3" />

                {comparacaoStale && nestingStatus && (
                  <div className="bg-amber-50 border-l-4 border-amber-500 p-4 rounded-r-md mt-4">
                    <p className="text-amber-700 font-bold text-sm">Simulação Desatualizada</p>
                    <p className="text-amber-600 text-xs mt-1">Você alterou os dados do orçamento. Compare o arranjo novamente antes de finalizar.</p>
                  </div>
                )}
                <div className={`mt-4 p-4 rounded-xl border-2 flex items-center justify-between ${usarNesting2d ? 'bg-teal-50 border-teal-500' : 'bg-slate-50 border-slate-300'}`}>
                  <div>
                    <p className="text-xs font-bold uppercase tracking-wider text-slate-500">Cálculo Selecionado</p>
                    <p className={`font-bold text-lg ${usarNesting2d ? 'text-teal-700' : 'text-slate-700'}`}>
                      {reviewMode === "inteligente" ? "Cobrança inteligente" : reviewMode === "chapa_inteira" ? "Chapa inteira" : reviewMode === "retalho_arranjado" ? "Retalho arranjado" : "Peças — cálculo convencional"}
                    </p>
                  </div>
                  <Layers className={`h-8 w-8 ${usarNesting2d ? 'text-teal-500' : 'text-slate-400'}`} />
                </div>
                <Button
                  variant="outline"
                  className="w-full mt-3 justify-center border-teal-300 text-teal-700 hover:bg-teal-50"
                  onClick={() => {
                    setComparacaoStale(false);
                    setReviewOpen(true);
                  }}
                  disabled={simulacaoLoading || itens.length === 0}
                >
                  {reviewResult ? "Editar nesting / relatório" : "Fazer nesting"}
                </Button>
                  <div className="flex justify-between text-sm">
                    <span className="text-slate-600">Total Impostos (Embutidos):</span>
                    <span className="font-medium text-red-400">{formatCurrency(calculado.total_tributos)}</span>
                  </div>
                  <div className="flex justify-between text-sm">
                    <span className="text-slate-600">Comissão Vendedor (3%):</span>
                    <span className="font-medium text-amber-500">{formatCurrency(calculado.total_comissao)}</span>
                  </div>

                  <div className="border-t border-gray-200 my-3" />

                  <div className="flex justify-between items-center bg-gray-50 border border-gray-200 p-2.5 rounded-xl">
                    <span className="text-xs font-bold text-slate-700">Margem de Lucro Geral (%):</span>
                    <input
                      type="number"
                      step="1"
                      className="w-16 bg-white border border-gray-300 rounded px-2 py-1 text-xs font-bold text-slate-800 text-center focus:border-teal-500 focus:outline-none"
                      value={margemGeralPct === 0 ? "" : margemGeralPct}
                      onChange={(e) => handleUpdateMargemGeral(e.target.value)}
                    />
                  </div>

                  <div className="flex justify-between items-baseline">
                    <span className="text-xs font-bold text-slate-600">VALOR PRODUTOS:</span>
                    <span className="text-lg font-bold text-teal-600">{formatCurrency(calculado.total_preco)}</span>
                  </div>

                  {ipiRate > 0 && (
                    <div className="flex justify-between text-sm">
                      <span className="text-slate-600">IPI ({ipiRate * 100}% por fora):</span>
                      <span className="font-medium text-slate-700">{formatCurrency(calculado.total_nf - calculado.total_preco)}</span>
                    </div>
                  )}

                  <div className="bg-teal-50 border border-teal-200 rounded-xl p-4 mt-4 flex flex-col gap-1">
                    <span className="text-[10px] text-slate-600 font-bold uppercase tracking-wider">
                      TOTAL NOTA FISCAL (c/ IPI)
                    </span>
                    <span className="text-2xl font-black text-slate-800">
                      {formatCurrency(calculado.total_nf)}
                    </span>
                  </div>

                  <div className="flex flex-col gap-2 mt-6">
                    <Button
                      variant="primary"
                      className="w-full flex items-center justify-center gap-2 bg-teal-500 hover:bg-teal-600 text-white border-none shadow-sm"
                      loading={loading}
                      onClick={() => handleSave("aprovado")}
                    >
                      <CheckCircle className="h-4.5 w-4.5" /> {producaoHabilitada ? "Salvar e revisar aprovação" : "Aprovar Orçamento"}
                    </Button>

                    <Button
                      variant="danger"
                      className="w-full flex items-center justify-center gap-2"
                      loading={loading}
                      onClick={() => handleSave("reprovado")}
                    >
                      <X className="h-4.5 w-4.5" /> Reprovar / Rejeitar
                    </Button>

                    <Button
                      className="w-full flex items-center justify-center gap-2 bg-blue-600 hover:bg-blue-700 text-white border-none shadow-sm"
                      loading={loading}
                      onClick={() => handleSave("pendente")}
                    >
                      Enviar para Aprovação
                    </Button>

                    <Button
                      variant="secondary"
                      className="w-full"
                      loading={loading}
                      onClick={() => handleSave("rascunho")}
                    >
                      Salvar como Rascunho
                    </Button>

                    <Button
                      variant="ghost"
                      className="w-full text-xs text-slate-500 hover:text-slate-600"
                      onClick={() => setStep(2)}
                    >
                      Voltar e Editar Peças
                    </Button>
                  </div>
                </div>
              </Card>
            </div>
          </div>
        )}

        {/* Modal de Edição em Massa de Peças do Orçamento */}
        {bulkModalOpen && selectedItemIds.length > 0 && (
          <div className="fixed inset-0 bg-black/70 backdrop-blur-sm z-50 flex items-center justify-center p-4">
            <div className="bg-slate-900 border border-gray-200 rounded-xl max-w-xl w-full p-6 flex flex-col gap-5 shadow-2xl animate-in fade-in zoom-in-95 duration-200">
              <div>
                <h3 className="text-base font-bold text-slate-800 flex items-center gap-1.5">
                  <Edit className="h-4.5 w-4.5 text-teal-500" /> Edição em Massa de Peças
                </h3>
                <p className="text-xs text-slate-500 mt-1">
                  Modificando <span className="text-teal-600 font-bold">{selectedItemIds.length}</span> peças selecionadas no orçamento.
                </p>
              </div>

              <div className="flex flex-col gap-4 max-h-[60vh] overflow-y-auto pr-1">
                {/* Configurações básicas */}
                <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                  <Select
                    label="Alterar Material"
                    value={bulkNewMaterial}
                    onChange={(e) => setBulkNewMaterial(e.target.value)}
                    options={[
                      { value: "", label: "Manter original" },
                      { value: "AÇO CARBONO", label: "AÇO CARBONO" },
                      { value: "INOX", label: "INOX" },
                      { value: "ALUMÍNIO", label: "ALUMÍNIO" },
                    ]}
                    className="h-9 text-xs"
                  />
                  <Input
                    label="Alterar Espessura (mm)"
                    type="number"
                    placeholder="Manter original"
                    value={bulkNewEspessura}
                    onChange={(e) => setBulkNewEspessura(e.target.value)}
                    className="h-9 text-xs"
                  />
                  <Input
                    label="Alterar Quantidade"
                    type="number"
                    placeholder="Manter original"
                    value={bulkNewQuantidade}
                    onChange={(e) => setBulkNewQuantidade(e.target.value)}
                    className="h-9 text-xs"
                  />
                </div>

                {/* Tempos de Operação */}
                <div className="border-t border-gray-200 pt-4 mt-2">
                  <h4 className="text-xs font-bold text-slate-600 mb-3 uppercase tracking-wider">
                    Alterar Tempos de Operação (minutos)
                  </h4>
                  <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
                    <Input
                      label="DOBRA"
                      type="number"
                      placeholder="Manter original"
                      value={bulkTempoDobra}
                      onChange={(e) => setBulkTempoDobra(e.target.value)}
                      className="h-9 text-xs"
                    />
                    <Input
                      label="SOLDA"
                      type="number"
                      placeholder="Manter original"
                      value={bulkTempoSolda}
                      onChange={(e) => setBulkTempoSolda(e.target.value)}
                      className="h-9 text-xs"
                    />
                    <Input
                      label="GUILHOTINA"
                      type="number"
                      placeholder="Manter original"
                      value={bulkTempoGuilhotina}
                      onChange={(e) => setBulkTempoGuilhotina(e.target.value)}
                      className="h-9 text-xs"
                    />
                    <Input
                      label="USINAGEM"
                      type="number"
                      placeholder="Manter original"
                      value={bulkTempoUsinagem}
                      onChange={(e) => setBulkTempoUsinagem(e.target.value)}
                      className="h-9 text-xs"
                    />
                    <Input
                      label="MONTAGEM"
                      type="number"
                      placeholder="Manter original"
                      value={bulkTempoMontagem}
                      onChange={(e) => setBulkTempoMontagem(e.target.value)}
                      className="h-9 text-xs"
                    />
                  </div>
                </div>

                <p className="text-[10px] text-slate-500 italic border-t border-gray-200 pt-2 mt-1">
                  * Campos em branco não serão modificados. A alteração de material atualizará o tipo de material e preço por quilo automaticamente.
                </p>
              </div>

              <div className="flex justify-end gap-3 border-t border-gray-200 pt-4 mt-2">
                <Button
                  variant="secondary"
                  onClick={() => {
                    setBulkModalOpen(false);
                  }}
                  className="h-9 text-xs cursor-pointer"
                >
                  Cancelar
                </Button>
                <Button
                  variant="primary"
                  onClick={handleApplyBulkEdit}
                  className="h-9 text-xs cursor-pointer bg-blue-600 hover:bg-blue-700 border-none shadow-sm"
                >
                  Aplicar Alterações
                </Button>
              </div>
            </div>
          </div>
        )}
        {reviewOpen && <NestingReviewEditor payload={reviewPayload()} initial={reviewResult}
          onUseConventional={() => {
            setReviewResult(null); setReviewMode(null); setSimulationFingerprint(null);
            setComparisonValidationRequired(false); setComparacaoStale(false); setUsarNesting2d(false);
            processarCalculoLocal(itens.map(it => ({...it, chapa_arranjada: false})));
            setReviewOpen(false);
          }}
          onClose={() => setReviewOpen(false)} onConfirm={(result, mode) => {
            setReviewResult(result); setReviewMode(mode);
            setSimulationFingerprint(result.fingerprint); setComparisonValidationRequired(true);
            setComparacaoStale(false); setUsarNesting2d(false);
            setCalculado({...result, itens: result.items_calculados.map((it: any, i: number) => ({...itens[i], ...it}))});
            setReviewOpen(false);
          }} />}
        <NestingComparisonModal
          isOpen={comparacaoModalOpen}
          onClose={() => setComparacaoModalOpen(false)}
          loading={simulacaoLoading}
          onCompare={handleSimularComparacao}
          result={simulacaoResult}
          onSelectScenario={handleSelectScenario}
          onPreviewNesting={(nestingJson) => {
            setNestingJsonPreview(nestingJson);
            setPreviewModalOpen(true);
          }}
        />
        <NestingPreviewModal
          isOpen={previewModalOpen}
          onClose={() => setPreviewModalOpen(false)}
          nestingJson={nestingJsonPreview}
        />
          </>
        )}
      </div>
    </AppLayout>
  );
}

export default function NovoOrcamentoWizard() {
  return (
    <Suspense fallback={
      <AppLayout>
        <div className="h-96 flex items-center justify-center">
          <div className="animate-spin rounded-full h-9 w-9 border-2 border-teal-700 border-t-transparent" />
        </div>
      </AppLayout>
    }>
      <NovoOrcamentoWizardContent />
    </Suspense>
  );
}
