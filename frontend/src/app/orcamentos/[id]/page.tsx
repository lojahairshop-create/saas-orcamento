"use client";

import React, { useEffect, useState } from "react";
import AppLayout from "@/components/layout/AppLayout";
import { Card } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { Table, TableRow, TableCell } from "@/components/ui/Table";
import { Badge } from "@/components/ui/Badge";
import { api } from "@/lib/api";
import { CONDICOES_GERAIS_PADRAO } from "@/lib/condicoesPadrao";
import { producao, producaoHabilitada, type Ordem } from "@/lib/producao";
import { reservaHabilitada } from "@/lib/reservaProducao";
import PrazoOP from "@/components/orcamento/PrazoOP";
import NumeroOrcamento from "@/components/orcamento/NumeroOrcamento";
import { Orcamento, OrcamentoStatus } from "@/types";
import {
  FileDown,
  Check,
  X,
  Calendar,
  User as UserIcon,
  Percent,
  Weight,
  Layers,
  ArrowLeft,
  Edit,
} from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import NestingVisualizer from "@/components/orcamento/NestingVisualizer";
import NestingViewerAdapter from "@/components/nesting/NestingViewerAdapter";

export default function OrcamentoDetailPage() {
  const params = useParams();
  const router = useRouter();
  const orcamentoId = params.id as string;

  const [orcamento, setOrcamento] = useState<Orcamento | null>(null);
  const [loading, setLoading] = useState(true);
  const [statusLoading, setStatusLoading] = useState(false);
  const [ordem, setOrdem] = useState<Ordem | null>(null);
  const [statusErro, setStatusErro] = useState("");
  const statusLock = React.useRef(false);
  const [pedirPrazo,setPedirPrazo] = useState(false);
  const [exibirProcessos, setExibirProcessos] = useState(true);
  const [numeroPendente, setNumeroPendente] = useState(false);
  const [editandoCondicoes, setEditandoCondicoes] = useState(false);
  const [condicoesTexto, setCondicoesTexto] = useState(CONDICOES_GERAIS_PADRAO);
  const [salvandoCondicoes, setSalvandoCondicoes] = useState(false);
  const [activeTab, setActiveTab] = useState<"resumo" | "nesting">("resumo");
  const [nestingResults, setNestingResults] = useState<any[]>([]);
  const [nestingLoading, setNestingLoading] = useState(false);

  async function loadOrcamento() {
    try {
      const data = await api.getOrcamento(orcamentoId);
      setOrcamento(data);
      setCondicoesTexto(
        data.observacoes && data.observacoes.trim() ? data.observacoes : CONDICOES_GERAIS_PADRAO
      );
    } catch (err) {
      console.error("Erro ao carregar orçamento:", err);
      alert("Orçamento não encontrado ou acesso negado.");
      router.push("/orcamentos");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (orcamentoId) {
      loadOrcamento();
    }
  }, [orcamentoId]);

  useEffect(() => {
    if (!producaoHabilitada || orcamento?.status !== OrcamentoStatus.APROVADO) return;
    let active = true;
    producao.porOrcamento(orcamentoId).then(o=>{if(active)setOrdem(o)}).catch(()=>{if(active)setStatusErro("Não foi possível consultar a OP. Atualize a página para conferir.")});
    return ()=>{active=false};
  }, [orcamentoId, orcamento?.status]);

  const handleUpdateStatus = async (
    newStatus: OrcamentoStatus,
    prazo?: string,
    plano?: import("@/lib/reservaProducao").PlanoReserva,
    numeroOrcamento?: string
  ) => {
    if(statusLock.current) return;
    statusLock.current=true;
    setStatusLoading(true);setStatusErro("");
    try {
      const atualizado=await api.updateStatus(orcamentoId,newStatus,prazo,plano,numeroOrcamento);
      setOrcamento(atualizado);
      setPedirPrazo(false);
    } catch (err) {
      setStatusErro(err instanceof Error?err.message:"Não foi possível atualizar o status. Confira antes de repetir.");
    } finally {
      statusLock.current=false;
      setStatusLoading(false);
    }
  };

  const handleDownloadPdf = async () => {
    if (!orcamento) return;
    const ok = await api.abrirDocumentoHtml(`/orcamentos/${orcamento.id}/html?exibir_processos=${exibirProcessos}`);
    if (!ok) setStatusErro("Não foi possível abrir o PDF comercial.");
  };

  const handleDownloadNestingPdf = async () => {
    if (!orcamento) return;
    const ok = await api.abrirDocumentoHtml(`/orcamentos/${orcamento.id}/nesting-html`);
    if (!ok) setStatusErro("Não foi possível abrir o PDF do arranjo.");
  };

  const handleDownloadRelatorio = async () => {
    if (!orcamento) return;
    const ok = await api.abrirDocumentoHtml(`/orcamentos/${orcamento.id}/relatorio-html`);
    if (!ok) setStatusErro("Não foi possível abrir o relatório de custos.");
  };

  // Removida chamada runNestingAnalysis, pois agora os dados vêm de orcamento.nesting_json

  const formatCurrency = (val: number) => {
    return val.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
  };

  if (loading) {
    return (
      <AppLayout>
        <div className="h-96 flex items-center justify-center">
          <div className="animate-spin rounded-full h-9 w-9 border-2 border-teal-700 border-t-transparent" />
        </div>
      </AppLayout>
    );
  }

  if (!orcamento) return null;

  const avisosRevisao = Array.from(new Set(orcamento.itens.flatMap((item) => {
    const avisos = item.source_metadata?.avisos_revisao_tecnica_ff;
    return Array.isArray(avisos)
      ? avisos.filter((aviso): aviso is string => typeof aviso === "string" && aviso.trim().length > 0)
      : [];
  })));

  return (
    <AppLayout>
      <div className="flex flex-col gap-6">
        {/* Header Navigation */}
        <div className="flex justify-between items-center">
          <Link href="/orcamentos" className="flex items-center gap-1.5 text-xs text-slate-600 hover:text-slate-900 font-semibold transition-colors">
            <ArrowLeft className="h-4 w-4" /> Voltar para lista
          </Link>
          
          <div className="flex flex-wrap items-start gap-2">
            <NumeroOrcamento id={orcamento.id} numero={orcamento.numero} status={orcamento.status}
              versao={orcamento.updated_at} disabled={statusLoading}
              onSalvo={setOrcamento} onPendenteChange={setNumeroPendente} />
            {orcamento.status !== OrcamentoStatus.APROVADO && (
              <Button
                variant="outline"
                onClick={() => router.push(`/orcamentos/novo?id=${orcamento.id}`)}
                className="flex items-center gap-1.5"
              >
                <Edit className="h-4 w-4" /> Editar Orçamento
              </Button>
            )}

            <div className="flex flex-col gap-2">
              <Button
                variant="secondary"
                onClick={handleDownloadPdf}
                disabled={numeroPendente}
                className="flex items-center gap-1.5"
              >
                <FileDown className="h-4 w-4" /> Exportar PDF
              </Button>
              <label className="flex items-center gap-2 text-xs text-slate-600 cursor-pointer">
                <input
                  type="checkbox"
                  checked={exibirProcessos}
                  onChange={(event) => setExibirProcessos(event.target.checked)}
                />
                Exibir processos
              </label>
            </div>

            {activeTab === "nesting" && (
              <Button
                variant="primary"
                onClick={handleDownloadNestingPdf}
                className="flex items-center gap-1.5 !bg-emerald-600 hover:!bg-emerald-700 !text-white !border-none shadow-[0_0_15px_rgba(16,185,129,0.15)]"
              >
                <FileDown className="h-4 w-4" /> PDF do Arranjo
              </Button>
            )}

            <Button
              variant="primary"
              onClick={handleDownloadRelatorio}
              className="flex items-center gap-1.5 !bg-slate-700 hover:!bg-slate-800 !text-white !border-none"
            >
              <FileDown className="h-4 w-4" /> Relatório de Custos
            </Button>
            
            {(orcamento.status === OrcamentoStatus.PENDENTE || orcamento.status === OrcamentoStatus.RASCUNHO) && (
              <React.Fragment>
                <Button
                  variant="primary"
                  onClick={() => {
                    if (producaoHabilitada !== reservaHabilitada) {
                      setStatusErro("Produção e reserva precisam estar habilitadas juntas. Solicite a revisão da configuração.");
                      return;
                    }
                    if (producaoHabilitada) {
                      setStatusErro("");
                      setPedirPrazo(true);
                    } else {
                      handleUpdateStatus(OrcamentoStatus.APROVADO);
                    }
                  }}
                  className="flex items-center gap-1.5"
                  loading={statusLoading}
                >
                  <Check className="h-4 w-4" /> {producaoHabilitada ? "Aprovar e gerar OP" : "Aprovar Orçamento"}
                </Button>
                <Button
                  variant="danger"
                  onClick={() => handleUpdateStatus(OrcamentoStatus.REPROVADO)}
                  className="flex items-center gap-1.5"
                  loading={statusLoading}
                >
                  <X className="h-4 w-4" /> Reprovar
                </Button>
              </React.Fragment>
            )}
          </div>
        </div>

        {pedirPrazo && <PrazoOP id={orcamentoId} numero={orcamento.numero} busy={statusLoading} onCancel={()=>setPedirPrazo(false)} onConfirm={(prazo,plano,numeroOrcamento)=>handleUpdateStatus(OrcamentoStatus.APROVADO,prazo,plano,numeroOrcamento)}/>}
        {statusErro && <p role="alert" className="text-sm text-red-700">{statusErro}</p>}
        {producaoHabilitada && orcamento.status===OrcamentoStatus.APROVADO && <div className="rounded-xl bg-white border border-slate-200 p-4 flex flex-wrap justify-between items-center gap-2">
          <div><strong>Orçamento aprovado</strong><p className="text-sm text-slate-600">{ordem?ordem.numero+" · Aguardando conferência técnica":"Consulte a ordem gerada; aprovações anteriores à implantação não possuem OP automática."}</p></div>
          {ordem && <Link href={"/producao/"+ordem.id} className="rounded-lg bg-teal-700 text-white px-4 py-2 text-sm">Abrir ordem de produção</Link>}
        </div>}
        {/* Title Block */}
        <div className="flex flex-col md:flex-row justify-between items-start md:items-center gap-4 bg-white border border-gray-200 rounded-xl p-6 shadow-sm">
          <div className="flex flex-col gap-1.5">
            <div className="flex items-center gap-3">
              <h1 className="text-xl font-bold text-slate-800">{orcamento.numero}</h1>
              <Badge status={orcamento.status} />
            </div>
            <span className="text-xs text-slate-600 font-semibold">
              Orçamento de {orcamento.tipo_venda === "pecas" ? "Peças Industriais" : "Equipamentos"}
            </span>
          </div>

          <div className="flex gap-6 text-xs text-slate-600">
            <div className="flex items-center gap-2">
              <Calendar className="h-4 w-4 text-teal-600" />
              <div className="flex flex-col">
                <span className="text-[10px] text-slate-500">Criação</span>
                <span className="font-semibold text-slate-800">
                  {new Date(orcamento.created_at || "").toLocaleDateString("pt-BR")}
                </span>
              </div>
            </div>

            <div className="flex items-center gap-2">
              <UserIcon className="h-4 w-4 text-teal-600" />
              <div className="flex flex-col">
                <span className="text-[10px] text-slate-500">Vendedor</span>
                <span className="font-semibold text-slate-800">MetalCut Pro Admin</span>
              </div>
            </div>
          </div>
        </div>

        {avisosRevisao.length > 0 && (
          <details className="rounded-xl border border-amber-300 bg-amber-50 p-4 text-sm text-amber-950">
            <summary className="cursor-pointer font-semibold">
              Revisão técnica e de custos — {avisosRevisao.length} ressalva(s)
            </summary>
            <p className="mt-2 text-xs">Os valores são uma estimativa. Confira as ressalvas antes de emitir uma proposta final.</p>
            <ul className="mt-3 list-disc space-y-2 break-words pl-5 text-xs leading-relaxed">
              {avisosRevisao.map((aviso) => <li key={aviso}>{aviso}</li>)}
            </ul>
          </details>
        )}

        {/* Tab Selector */}
        <div className="flex border border-slate-200 gap-1 bg-white rounded-xl p-1 max-w-sm shadow-2xs">
          <button
            onClick={() => setActiveTab("resumo")}
            className={`flex-1 flex items-center justify-center gap-2 py-2 rounded-lg text-xs font-semibold cursor-pointer transition-all duration-150 ${
              activeTab === "resumo"
                ? "bg-slate-900 text-white shadow-2xs"
                : "text-slate-600 hover:text-slate-900 hover:bg-slate-100"
            }`}
          >
            Resumo Comercial
          </button>
          <button
            onClick={() => setActiveTab("nesting")}
            className={`flex-1 flex items-center justify-center gap-2 py-2 rounded-lg text-xs font-semibold cursor-pointer transition-all duration-150 ${
              activeTab === "nesting"
                ? "bg-slate-900 text-white shadow-2xs"
                : "text-slate-600 hover:text-slate-900 hover:bg-slate-100"
            }`}
          >
            Arranjo de Chapas (Nesting)
          </button>
        </div>

        {/* Tab 1: Resumo Comercial */}
        {activeTab === "resumo" && (
          <>
            {/* Client & Conditions */}
            <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
              <Card header="Identificação do Cliente" className="md:col-span-2">
                <div className="grid grid-cols-2 gap-y-4 gap-x-6 text-sm">
                  <div>
                    <span className="text-xs text-slate-500 block font-semibold mb-0.5">Nome/Empresa</span>
                    <span className="font-bold text-slate-800">{orcamento.cliente.nome}</span>
                  </div>
                  <div>
                    <span className="text-xs text-slate-500 block font-semibold mb-0.5">CNPJ / CPF</span>
                    <span className="text-slate-700 font-medium">{orcamento.cliente.cnpj || "Não informado"}</span>
                  </div>
                  <div>
                    <span className="text-xs text-slate-500 block font-semibold mb-0.5">E-mail Comercial</span>
                    <span className="text-slate-700 font-medium">{orcamento.cliente.email || "Não informado"}</span>
                  </div>
                  <div>
                    <span className="text-xs text-slate-500 block font-semibold mb-0.5">Telefone Contato</span>
                    <span className="text-slate-700 font-medium">{orcamento.cliente.telefone || "Não informado"}</span>
                  </div>
                  <div className="col-span-2 border-t border-gray-200 pt-3">
                    <span className="text-xs text-slate-500 block font-semibold mb-0.5">Endereço Completo</span>
                    <span className="text-slate-700 font-medium">
                      {orcamento.cliente.endereco || "Não informado"} - {orcamento.cliente.cidade || ""} ({orcamento.cliente.estado})
                    </span>
                  </div>
                </div>
              </Card>

              <Card header="Condições de Venda">
                <div className="flex flex-col gap-4 text-sm">
                  <div>
                    <span className="text-xs text-slate-500 block font-semibold mb-0.5">Pagamento</span>
                    <span className="font-medium text-slate-800">{orcamento.condicao_pagamento || "A combinar"}</span>
                  </div>
                  <div>
                    <span className="text-xs text-slate-500 block font-semibold mb-0.5">Prazo de Entrega</span>
                    <span className="font-medium text-slate-800">{orcamento.prazo_entrega || "A combinar"}</span>
                  </div>
                  <div>
                    <span className="text-xs text-slate-500 block font-semibold mb-0.5">Frete</span>
                    <span className="font-medium text-slate-800">{orcamento.frete || "FOB"}</span>
                  </div>
                  <div>
                    <span className="text-xs text-slate-500 block font-semibold mb-0.5">Validade da Proposta</span>
                    <span className="font-medium text-slate-800">{orcamento.validade} dias corridos</span>
                  </div>
                </div>
              </Card>
            </div>

            {/* Detailed Items Table */}
            <Card header="Itens e Memória de Cálculo">
              <Table headers={["Item", "Descrição da Peça", "Material", "Espessura", "Qtd", "Peso das peças / cobrança", "Unitário c/ Imp", "Total c/ Imp"]}>
                {orcamento.itens.map((item, idx) => (
                  <TableRow key={idx}>
                    <TableCell className="font-bold text-slate-800">{idx + 1}</TableCell>
                    <TableCell>
                      <div>
                        <span className="font-semibold text-slate-800">{item.descricao}</span>
                        {(item as any).beneficiamento && (
                          <span className="text-[10px] font-bold text-amber-700 bg-amber-50 border border-amber-200 px-1.5 py-0.5 rounded inline-block ml-2">
                            Beneficiamento (Material do Cliente)
                          </span>
                        )}
                        {item.observacoes && (
                          <span className="text-[10px] text-slate-500 block mt-0.5">Obs: {item.observacoes}</span>
                        )}
                        {((item as any).tempo_corte > 0 || (item as any).custo_extra > 0) && (
                          <div className="text-[10px] text-teal-600 flex gap-3 mt-0.5">
                            {(item as any).tempo_corte > 0 && <span>Tempo Corte: {(item as any).tempo_corte} min</span>}
                            {(item as any).custo_extra > 0 && <span>Custo Extra: {formatCurrency((item as any).custo_extra)}</span>}
                          </div>
                        )}
                      </div>
                    </TableCell>
                    <TableCell className="text-slate-700">{item.material}</TableCell>
                    <TableCell className="text-slate-700">{item.espessura} mm</TableCell>
                    <TableCell className="text-center text-slate-700">{item.quantidade}</TableCell>
                    <TableCell className="text-slate-700">{item.source_metadata?.pesos?.versao===1 ? <>
                      <span className="block">{item.source_metadata.pesos.peso_fisico_total_kg.toFixed(3)} kg físico</span>
                      <span className="block text-xs text-slate-500">{item.source_metadata.pesos.peso_cobrado_kg.toFixed(3)} kg cobrança</span>
                    </> : <>{item.peso_total?.toFixed(2)} kg <span className="block text-xs text-slate-500">Legado (não conferido)</span></>}</TableCell>
                    <TableCell className="text-slate-700">{formatCurrency(item.preco_unitario_com_imp || 0)}</TableCell>
                    <TableCell className="font-bold text-slate-800">{formatCurrency(item.preco_total || 0)}</TableCell>
                  </TableRow>
                ))}
              </Table>
              {orcamento.total_peso_fisico_kg!=null&&orcamento.total_peso_cobrado_kg!=null&&<p className="mt-3 text-sm text-slate-600">Total físico estimado: {orcamento.total_peso_fisico_kg.toFixed(3)} kg · total equivalente de cobrança: {orcamento.total_peso_cobrado_kg.toFixed(3)} kg.</p>}
            </Card>

            {/* Financial Summary */}
            <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
              <div className="md:col-span-2 flex flex-col gap-6">
                <Card
                  header={
                    <div className="flex items-center justify-between w-full gap-2">
                      <span>Condições Gerais de Fornecimento</span>
                      {orcamento.status !== OrcamentoStatus.APROVADO && !editandoCondicoes && (
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => {
                            setCondicoesTexto(
                              orcamento.observacoes && orcamento.observacoes.trim()
                                ? orcamento.observacoes
                                : CONDICOES_GERAIS_PADRAO
                            );
                            setEditandoCondicoes(true);
                          }}
                        >
                          <Edit className="h-3.5 w-3.5 mr-1" /> Editar Condições
                        </Button>
                      )}
                    </div>
                  }
                >
                  {editandoCondicoes ? (
                    <div className="space-y-3">
                      <textarea
                        rows={11}
                        value={condicoesTexto}
                        onChange={(e) => setCondicoesTexto(e.target.value)}
                        className="w-full rounded-lg border border-slate-300 bg-white p-3 text-xs text-slate-800 leading-relaxed focus:border-teal-600 focus:outline-none"
                      />
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <button
                          type="button"
                          onClick={() => setCondicoesTexto(CONDICOES_GERAIS_PADRAO)}
                          className="text-xs font-semibold text-teal-700 hover:underline cursor-pointer"
                        >
                          Restaurar texto padrão
                        </button>
                        <div className="flex items-center gap-2">
                          <Button
                            size="sm"
                            variant="outline"
                            disabled={salvandoCondicoes}
                            onClick={() => setEditandoCondicoes(false)}
                          >
                            Cancelar
                          </Button>
                          <Button
                            size="sm"
                            loading={salvandoCondicoes}
                            onClick={async () => {
                              setSalvandoCondicoes(true);
                              try {
                                const atualizado = await api.updateOrcamento(orcamento.id, {
                                  observacoes: condicoesTexto,
                                });
                                setOrcamento(atualizado);
                                setEditandoCondicoes(false);
                              } catch (err) {
                                alert(err instanceof Error ? err.message : "Erro ao salvar condições gerais.");
                              } finally {
                                setSalvandoCondicoes(false);
                              }
                            }}
                          >
                            Salvar Condições
                          </Button>
                        </div>
                      </div>
                    </div>
                  ) : (
                    <p className="text-xs text-slate-600 leading-relaxed whitespace-pre-wrap">
                      {orcamento.observacoes && orcamento.observacoes.trim()
                        ? orcamento.observacoes
                        : CONDICOES_GERAIS_PADRAO}
                    </p>
                  )}
                </Card>
              </div>

              <Card
                header={
                  <div className="flex items-center gap-1.5 text-teal-600">
                    <Layers className="h-4.5 w-4.5" />
                    <span>Resumo Tributário & Custos</span>
                  </div>
                }
              >
                <div className="space-y-4">
                  <div className="flex justify-between text-sm">
                    <span className="text-slate-600 font-semibold">Custo Matéria-Prima:</span>
                    <span className="font-semibold text-slate-800">{formatCurrency(orcamento.total_custo_mp)}</span>
                  </div>
                  <div className="flex justify-between text-sm">
                    <span className="text-slate-600 font-semibold">Custo de Fabricação:</span>
                    <span className="font-semibold text-slate-800">{formatCurrency(orcamento.total_fabricacao)}</span>
                  </div>
                  <div className="flex justify-between text-sm">
                    <span className="text-slate-600 font-semibold">Impostos Embutidos (Médio):</span>
                    <span className="font-semibold text-red-500">{formatCurrency(orcamento.total_tributos)}</span>
                  </div>
                  <div className="flex justify-between text-sm">
                    <span className="text-slate-600 font-semibold">Comissão Operacional:</span>
                    <span className="font-semibold text-amber-600">{formatCurrency(orcamento.total_comissao)}</span>
                  </div>

                  <div className="border-t border-gray-200 my-3" />

                  <div className="flex justify-between items-baseline">
                    <span className="text-xs font-bold text-slate-600 uppercase tracking-wider">VALOR PRODUTOS:</span>
                    <span className="text-lg font-extrabold text-teal-600">{formatCurrency(orcamento.total_preco)}</span>
                  </div>

                  {orcamento.ipi_rate > 0 && (
                    <div className="flex justify-between text-sm">
                      <span className="text-slate-600 font-semibold">IPI ({orcamento.ipi_rate * 100}% por fora):</span>
                      <span className="font-semibold text-slate-800">
                        {formatCurrency(orcamento.total_nf - orcamento.total_preco)}
                      </span>
                    </div>
                  )}

                  <div className="bg-teal-50 border border-teal-200 rounded-xl p-4 mt-4 flex flex-col gap-1.5">
                    <span className="text-[10px] text-slate-600 font-bold uppercase tracking-wider">
                      TOTAL NOTA FISCAL (c/ IPI)
                    </span>
                    <span className="text-2xl font-black text-slate-900">
                      {formatCurrency(orcamento.total_nf)}
                    </span>
                  </div>
                </div>
              </Card>
            </div>
          </>
        )}

        {/* Tab 2: Arranjo de Chapas / Nesting */}
        {activeTab === "nesting" && (
          <NestingViewerAdapter
            nesting={orcamento?.nesting_json || []}
            itens={orcamento?.itens || []}
            readOnly={orcamento.status === OrcamentoStatus.APROVADO}
          />
        )}
      </div>
    </AppLayout>
  );
}
