"use client";
import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import AppLayout from "@/components/layout/AppLayout";
import { producao, producaoHabilitada, type ItemOP, type Ordem } from "@/lib/producao";
import MateriaisOP from "@/components/orcamento/MateriaisOP";
import { reservaHabilitada } from "@/lib/reservaProducao";

const fmt = (n: number | null | undefined) =>
  n == null ? "—" : n.toLocaleString("pt-BR", { maximumFractionDigits: 2 });

function formatarMaterial(item: ItemOP): string {
  const mat = (item.material || "").trim();
  const tipo = (item.tipo_material || "").trim();
  const base =
    tipo && (!mat || tipo.toUpperCase().includes(mat.toUpperCase()))
      ? tipo
      : [mat, tipo].filter(Boolean).join(" ");
  if (item.espessura_mm && item.espessura_mm > 0) {
    return base ? `${base} · ${fmt(item.espessura_mm)} mm` : `${fmt(item.espessura_mm)} mm`;
  }
  return base || "—";
}

function formatarDimensoes(item: ItemOP): string {
  if (item.dimensao_exibicao && item.dimensao_exibicao.trim() && item.dimensao_exibicao.trim() !== "—") {
    return item.dimensao_exibicao.trim();
  }
  if (item.largura_mm > 0 && item.comprimento_mm > 0) {
    return `${fmt(item.largura_mm)} × ${fmt(item.comprimento_mm)} mm`;
  }
  return "Conforme desenho";
}

function formatarProcessos(item: ItemOP): string {
  const nomes: string[] = [];
  if (item.tempo_corte_laser_min_registrado && item.tempo_corte_laser_min_registrado > 0) {
    nomes.push("CORTE LASER");
  }
  for (const op of item.operacoes || []) {
    const n = (op.nome || "").trim();
    if (n && !nomes.includes(n.toUpperCase())) {
      nomes.push(n);
    }
  }
  return nomes.length > 0 ? nomes.join(", ") : "—";
}

export default function OrdemPage() {
  const id = useParams().id as string;
  const [ordem, setOrdem] = useState<Ordem | null>(null);
  const [erro, setErro] = useState("");

  useEffect(() => {
    if (!producaoHabilitada) return;
    let active = true;
    setOrdem(null);
    setErro("");
    producao
      .obter(id)
      .then((o) => {
        if (active) setOrdem(o);
      })
      .catch((e) => {
        if (active) setErro(e.message);
      });
    return () => {
      active = false;
    };
  }, [id]);

  const totalPecas = (ordem?.itens || []).reduce((acc, it) => acc + (Number(it.quantidade) || 0), 0);

  return (
    <AppLayout>
      <div className="max-w-5xl mx-auto space-y-4">
        {!producaoHabilitada ? (
          <p>Produção indisponível neste ambiente.</p>
        ) : erro ? (
          <p role="alert" className="text-red-700 text-sm">
            {erro}
          </p>
        ) : !ordem ? (
          <p className="text-sm text-slate-500">Carregando ordem de produção…</p>
        ) : (
          <>
            <div className="flex flex-wrap items-center justify-between gap-2 print:hidden">
              <Link
                href="/producao"
                className="text-xs font-semibold text-slate-600 hover:text-slate-900"
              >
                ← Voltar às ordens
              </Link>
              <button
                onClick={() => window.print()}
                className="rounded-lg bg-teal-700 hover:bg-teal-800 text-white px-4 py-2 text-sm font-medium cursor-pointer"
              >
                Imprimir / Salvar PDF
              </button>
            </div>

            <article
              id="ordem-impressao"
              className="bg-white p-6 rounded-xl border border-slate-200 space-y-5 shadow-xs"
            >
              <header className="border-b border-slate-200 pb-4 flex flex-wrap justify-between gap-4">
                <div className="space-y-1">
                  <h1 className="text-xl font-bold text-slate-900">
                    Ordem de Produção {ordem.numero}
                  </h1>
                  <p className="text-sm text-slate-700">
                    <strong>Cliente:</strong> {ordem.cliente_nome} ·{" "}
                    <strong>Orçamento:</strong>{" "}
                    <span className="font-mono">{ordem.orcamento_numero}</span>
                  </p>
                </div>
                <div className="text-sm text-slate-700 space-y-1 sm:text-right">
                  <p>
                    <strong>Data de entrega:</strong> {ordem.prazo_entrega || "A definir"}
                  </p>
                  <p className="text-xs text-slate-500">
                    Emissão: {new Date(ordem.created_at).toLocaleDateString("pt-BR")} ·{" "}
                    {ordem.itens.length} {ordem.itens.length === 1 ? "item" : "itens"} ({totalPecas}{" "}
                    {totalPecas === 1 ? "peça" : "peças"})
                  </p>
                </div>
              </header>

              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse text-sm">
                  <thead>
                    <tr className="border-b-2 border-slate-300 text-xs uppercase tracking-wider text-slate-600">
                      <th className="py-2 pr-3 font-semibold w-10">Item</th>
                      <th className="py-2 pr-3 font-semibold">Código</th>
                      <th className="py-2 pr-3 font-semibold">Descrição</th>
                      <th className="py-2 pr-3 font-semibold">Material</th>
                      <th className="py-2 pr-3 font-semibold">Dimensões</th>
                      <th className="py-2 pr-3 font-semibold text-center w-16">Qtd</th>
                      <th className="py-2 font-semibold">Processos</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200">
                    {ordem.itens.map((i, idx) => {
                      const descLimpa =
                        i.codigo && i.descricao.startsWith(`${i.codigo} - `)
                          ? i.descricao.slice(i.codigo.length + 3)
                          : i.descricao;
                      return (
                        <tr key={i.item_id} className="align-top break-inside-avoid">
                          <td className="py-3 pr-3 font-semibold text-slate-700 tabular-nums">
                            {idx + 1}
                          </td>
                          <td className="py-3 pr-3 font-mono text-xs text-slate-800 whitespace-nowrap">
                            {i.codigo || "—"}
                            {i.revisao ? (
                              <span className="block text-[11px] text-slate-500">
                                Rev. {i.revisao}
                              </span>
                            ) : null}
                          </td>
                          <td className="py-3 pr-3">
                            <span className="font-medium text-slate-900">{descLimpa}</span>
                            {i.origem_material === "cliente" && (
                              <span className="block text-[11px] font-semibold text-amber-800 mt-0.5">
                                Material fornecido pelo cliente
                              </span>
                            )}
                            {i.arquivo && (
                              <span className="block text-[11px] text-slate-500 mt-0.5">
                                Arquivo: {i.arquivo}
                              </span>
                            )}
                            {i.observacoes && (
                              <span className="block text-xs text-slate-600 mt-0.5">
                                Obs.: {i.observacoes}
                              </span>
                            )}
                          </td>
                          <td className="py-3 pr-3 text-slate-700">{formatarMaterial(i)}</td>
                          <td className="py-3 pr-3 text-slate-700 whitespace-nowrap">
                            {formatarDimensoes(i)}
                          </td>
                          <td className="py-3 pr-3 text-center font-semibold text-slate-900 tabular-nums">
                            {i.quantidade}
                          </td>
                          <td className="py-3 text-xs text-slate-700">
                            {formatarProcessos(i)}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              <footer className="border-t border-slate-200 pt-3 text-xs text-slate-500 flex flex-wrap justify-between gap-2">
                <span>
                  Documento técnico de fabricação (sem valores comerciais). Conferir desenhos vigentes e tolerâncias antes da execução.
                </span>
              </footer>
            </article>

            {reservaHabilitada && <MateriaisOP id={id} />}
          </>
        )}
        <style jsx global>{`
          @media print {
            body * {
              visibility: hidden;
            }
            #ordem-impressao,
            #ordem-impressao * {
              visibility: visible;
            }
            #ordem-impressao {
              position: absolute;
              inset: 0;
              width: 100%;
              padding: 0;
              border: 0;
              box-shadow: none;
              color: #000;
              background: #fff;
            }
            @page {
              size: A4;
              margin: 12mm;
            }
          }
        `}</style>
      </div>
    </AppLayout>
  );
}
