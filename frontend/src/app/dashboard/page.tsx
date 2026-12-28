"use client";

import React, { useEffect, useState, useRef, useCallback } from "react";
import AppLayout from "@/components/layout/AppLayout";
import KPICard from "@/components/dashboard/KPICard";
import FaturamentoChart from "@/components/dashboard/FaturamentoChart";
import AprovacaoChart from "@/components/dashboard/AprovacaoChart";
import { Card } from "@/components/ui/Card";
import { Table, TableRow, TableCell } from "@/components/ui/Table";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { api } from "@/lib/api";
import { producao, producaoHabilitada } from "@/lib/producao";
import type { PlanoReserva } from "@/lib/reservaProducao";
import PrazoOP from "@/components/orcamento/PrazoOP";
import { DashboardResumo } from "@/types";
import {
  TrendingUp,
  Percent,
  Clock,
  AlertOctagon,
  ArrowRight,
  ClipboardList,
  Check,
  X,
} from "lucide-react";
import Link from "next/link";

export default function DashboardPage() {
  const [data, setData] = useState<DashboardResumo | null>(null);
  const [recentOrcamentos, setRecentOrcamentos] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [decidindoId, setDecidindoId] = useState<string | null>(null);
  const decisaoLock = useRef(false);
  const [prazoAlvo, setPrazoAlvo] = useState<{ id: string; numero: string } | null>(null);
  const [decisaoMsg, setDecisaoMsg] = useState("");
  const [decisaoErro, setDecisaoErro] = useState(false);
  const [opGerada, setOpGerada] = useState<{ id: string; numero: string } | null>(null);

  const loadDashboardData = useCallback(async () => {
    try {
      const [resumo, list] = await Promise.all([
        api.getDashboardResumo(),
        api.getOrcamentos(undefined, 1, 5),
      ]);
      setData(resumo);
      setRecentOrcamentos(list.items || []);
    } catch (err) {
      console.error("Erro ao carregar dados do dashboard:", err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadDashboardData();
  }, [loadDashboardData]);

  const decidir = async (
    id: string,
    status: "aprovado" | "reprovado",
    prazo?: string,
    plano?: PlanoReserva,
    numeroOrcamento?: string
  ) => {
    if (decisaoLock.current) return;
    decisaoLock.current = true;
    setDecidindoId(id);
    setDecisaoMsg("");
    setDecisaoErro(false);
    setOpGerada(null);
    try {
      const atual = await api.updateStatus(id, status, prazo, plano, numeroOrcamento);
      setPrazoAlvo(null);
      if (status === "aprovado" && producaoHabilitada) {
        try {
          const ordem = await producao.porOrcamento(atual.id);
          if (ordem) {
            setOpGerada({ id: ordem.id, numero: ordem.numero });
            setDecisaoMsg(`Orçamento ${atual.numero} aprovado e ordem ${ordem.numero} gerada automaticamente.`);
          } else {
            setDecisaoMsg(`Orçamento ${atual.numero} aprovado. Consulte a ordem na área Produção.`);
          }
        } catch {
          setDecisaoMsg(`Orçamento ${atual.numero} aprovado. Consulte a ordem na área Produção.`);
        }
      } else {
        setDecisaoMsg(
          status === "aprovado"
            ? `Orçamento ${atual.numero} aprovado.`
            : `Orçamento ${atual.numero} reprovado.`
        );
      }
    } catch (e) {
      setDecisaoErro(true);
      setDecisaoMsg(e instanceof Error ? e.message : "Não foi possível atualizar o status do orçamento.");
    } finally {
      await loadDashboardData();
      decisaoLock.current = false;
      setDecidindoId(null);
    }
  };

  const formatCurrency = (val: number) => {
    return val.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
  };

  if (loading) {
    return (
      <AppLayout>
        <div className="h-96 flex items-center justify-center">
          <div className="animate-spin rounded-full h-10 w-10 border-2 border-teal-500 border-t-transparent" />
        </div>
      </AppLayout>
    );
  }

  return (
    <AppLayout>
      <div className="flex flex-col gap-5">
        {/* Title */}
        <div className="flex flex-wrap justify-between items-center gap-3">
          <div>
            <h1 className="text-xl font-bold text-slate-900 tracking-tight">Visão Geral</h1>
            <p className="text-xs text-slate-500 mt-0.5">Acompanhe propostas, faturamento cotado e conversão comercial</p>
          </div>
          <Link href="/orcamentos/novo">
            <Button size="sm">Novo Orçamento</Button>
          </Link>
        </div>

        {/* KPIs Grid */}
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
          <KPICard
            label="Faturamento Cotado"
            value={formatCurrency(data?.faturamento_cotado || 0)}
            icon={TrendingUp}
            color="blue"
            trend="Total orçado no sistema"
            trendDirection="up"
          />
          <KPICard
            label="Taxa de Aprovação"
            value={`${data?.taxa_aprovacao || 0}%`}
            icon={Percent}
            color="emerald"
            trend="Orçamentos fechados / totais"
            trendDirection="up"
          />
          <KPICard
            label="Orçamentos Pendentes"
            value={data?.total_pendentes || 0}
            icon={Clock}
            color="amber"
            trend="Aguardando aprovação do cliente"
            trendDirection="up"
          />
          <KPICard
            label="Orçamentos Reprovados"
            value={data?.total_reprovados || 0}
            icon={AlertOctagon}
            color="red"
            trend="Não convertidos comercialmente"
            trendDirection="down"
          />
        </div>

        {/* Charts Section */}
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <Card className="lg:col-span-2" header="Faturamento Mensal (Cotado vs Aprovado)">
            {data?.faturamento_por_mes && data.faturamento_por_mes.length > 0 ? (
              <FaturamentoChart data={data.faturamento_por_mes} />
            ) : (
              <div className="h-64 flex items-center justify-center text-slate-500 text-sm">
                Sem histórico de faturamento
              </div>
            )}
          </Card>

          <Card header="Status dos Orçamentos">
            <AprovacaoChart
              aprovados={data?.total_aprovados || 0}
              pendentes={data?.total_pendentes || 0}
              reprovados={data?.total_reprovados || 0}
            />
          </Card>
        </div>

        {prazoAlvo && (
          <PrazoOP
            id={prazoAlvo.id}
            key={prazoAlvo.id}
            numero={prazoAlvo.numero}
            busy={!!decidindoId}
            onCancel={() => setPrazoAlvo(null)}
            onConfirm={(prazo, plano, numeroOrcamento) =>
              decidir(prazoAlvo.id, "aprovado", prazo, plano, numeroOrcamento)
            }
          />
        )}

        {/* Recent Quotations Table */}
        <Card
          header={
            <div className="flex justify-between items-center w-full">
              <span>Orçamentos Recentes</span>
              <Link href="/orcamentos" className="text-xs text-teal-500 hover:underline flex items-center gap-1 font-semibold">
                Ver todos <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </div>
          }
        >
          {decisaoMsg && (
            <div
              role="status"
              className={`mb-4 flex flex-wrap items-center justify-between gap-2 rounded-lg border px-3.5 py-2.5 text-xs font-medium ${
                decisaoErro
                  ? "border-red-200 bg-red-50 text-red-700"
                  : "border-emerald-200 bg-emerald-50 text-emerald-800"
              }`}
            >
              <span>{decisaoMsg}</span>
              {opGerada && (
                <Link
                  href={`/producao/${opGerada.id}`}
                  className="inline-flex items-center gap-1 font-semibold text-teal-700 underline hover:text-teal-900"
                >
                  Abrir {opGerada.numero} <ArrowRight className="h-3.5 w-3.5" />
                </Link>
              )}
            </div>
          )}

          {recentOrcamentos.length > 0 ? (
            <Table headers={["Nº Orçamento", "Cliente", "Data de Criação", "Valor Total", "Status", "Ações"]}>
              {recentOrcamentos.map((orc) => (
                <TableRow key={orc.id}>
                  <TableCell className="font-semibold text-slate-900 font-mono">{orc.numero}</TableCell>
                  <TableCell className="font-medium text-slate-800">{orc.cliente_nome}</TableCell>
                  <TableCell className="text-slate-500 tabular-nums">{new Date(orc.created_at).toLocaleDateString("pt-BR")}</TableCell>
                  <TableCell className="font-semibold text-slate-900 tabular-nums">{formatCurrency(orc.total_preco)}</TableCell>
                  <TableCell>
                    <Badge status={orc.status} />
                  </TableCell>
                  <TableCell>
                    <div className="flex items-center gap-1.5">
                      {["rascunho", "pendente"].includes(orc.status) && (
                        <>
                          <Button
                            size="sm"
                            variant="ghost"
                            disabled={!!decidindoId}
                            loading={decidindoId === orc.id && !prazoAlvo}
                            title={
                              producaoHabilitada
                                ? "Aprovar orçamento e gerar OP automaticamente"
                                : "Aprovar orçamento"
                            }
                            onClick={() =>
                              producaoHabilitada
                                ? setPrazoAlvo({ id: orc.id, numero: orc.numero })
                                : decidir(orc.id, "aprovado")
                            }
                            className="text-xs !text-emerald-700 hover:!bg-emerald-50 px-2"
                          >
                            <Check className="h-3.5 w-3.5 mr-1" />
                            Aprovar
                          </Button>
                          <Button
                            size="sm"
                            variant="ghost"
                            disabled={!!decidindoId}
                            title="Reprovar orçamento sem gerar OP"
                            onClick={() => decidir(orc.id, "reprovado")}
                            className="text-xs !text-red-600 hover:!bg-red-50 px-2"
                          >
                            <X className="h-3.5 w-3.5 mr-1" />
                            Reprovar
                          </Button>
                        </>
                      )}
                      <Link href={`/orcamentos/${orc.id}`}>
                        <Button size="sm" variant="ghost" className="text-xs px-2">
                          Detalhes
                        </Button>
                      </Link>
                    </div>
                  </TableCell>
                </TableRow>
              ))}
            </Table>
          ) : (
            <div className="flex flex-col items-center justify-center py-12 text-slate-500 gap-3">
              <ClipboardList className="h-10 w-10 text-slate-600" />
              <span className="text-sm">Nenhum orçamento cadastrado ainda.</span>
              <Link href="/orcamentos/novo">
                <Button size="sm" variant="secondary" className="mt-1">
                  Criar Primeiro Orçamento
                </Button>
              </Link>
            </div>
          )}
        </Card>
      </div>
    </AppLayout>
  );
}
