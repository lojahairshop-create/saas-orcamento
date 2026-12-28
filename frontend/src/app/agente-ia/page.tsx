"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import AppLayout from "@/components/layout/AppLayout";
import ChatOrcamentistaFF from "@/components/orcamento/ChatOrcamentistaFF";
import PlanificacaoAvancada from "@/components/orcamento/PlanificacaoAvancada";
import ImportarContornos from "@/components/nesting/ImportarContornos";
import { api } from "@/lib/api";
import { ParametroDobra } from "@/types";
import { Sparkles, SlidersHorizontal, Wrench } from "lucide-react";

export default function AgenteIA() {
  const [parametrosDobra, setParametrosDobra] = useState<ParametroDobra[]>([]);
  const [erroParametrosDobra, setErroParametrosDobra] = useState<string | null>(null);

  useEffect(() => {
    let ativo = true;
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
            "Não foi possível consultar os parâmetros de dobra cadastrados; o backend validará durante o cálculo."
          );
        }
      });
    return () => {
      ativo = false;
    };
  }, []);

  return (
    <AppLayout>
      <div className="flex flex-col gap-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-xl font-bold text-slate-900 tracking-tight">Novo Orçamento</h1>
            <p className="text-xs text-slate-500 mt-0.5">
              Orçamentista IA unificado com alternância rápida para lançamento manual
            </p>
          </div>

          <div className="inline-flex items-center rounded-lg border border-slate-200 bg-slate-100/90 p-1">
            <span className="inline-flex items-center gap-1.5 rounded-md bg-slate-900 px-3.5 py-1.5 text-xs font-semibold text-white shadow-2xs">
              <Sparkles className="h-3.5 w-3.5" />
              Orçamentista IA (Chat)
            </span>
            <Link
              href="/orcamentos/novo?modo=manual"
              className="inline-flex items-center gap-1.5 rounded-md px-3.5 py-1.5 text-xs font-semibold text-slate-600 hover:text-slate-900 transition-colors"
            >
              <SlidersHorizontal className="h-3.5 w-3.5" />
              Lançamento Manual
            </Link>
          </div>
        </div>

        <ChatOrcamentistaFF />

        {/* Ferramentas técnicas avançadas (recolhidas por padrão para manter o fluxo enxuto) */}
        <details className="rounded-xl border border-slate-200 bg-white p-4">
          <summary className="flex items-center gap-2 cursor-pointer text-xs font-semibold text-slate-600 select-none hover:text-slate-900">
            <Wrench className="h-3.5 w-3.5 text-teal-700" />
            Ferramentas Técnicas Avançadas (Planificação Calibrada & Contornos True Shape)
          </summary>
          <div className="mt-4 pt-4 border-t border-slate-200 space-y-6">
            <PlanificacaoAvancada
              titulo="Planificação avançada direta (consulta tabela calibrada de dobras)"
              parametrosDobra={parametrosDobra}
              erroParametrosDobra={erroParametrosDobra}
              padraoAberto={false}
              modoIntegracao="avulso"
            />
            <div className="border-t border-slate-200 pt-4">
              <ImportarContornos />
            </div>
          </div>
        </details>
      </div>
    </AppLayout>
  );
}
