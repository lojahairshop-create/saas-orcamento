"use client";

import React, { useMemo, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Layers,
  Plus,
  RotateCcw,
  Ruler,
  Trash2,
  Wrench,
} from "lucide-react";
import { api } from "@/lib/api";
import {
  DirecaoDobra,
  MetodoDobra,
  ParametroDobra,
  PlanificacaoResultado,
  PlanificacaoRequestPayload,
  TipoRecorteBlank,
} from "@/types";
import { formatarNumeroCalibrado } from "@/utils/parametrosDobra";
import {
  criarEstadoPlanificacaoInicial,
  detectarDobrasOpostas,
  diagnosticarCondicoesCadastradas,
  dobraVazia,
  ItemAgentePlanificavel,
  ModoPlanificacaoUI,
  montarPayloadPlanificacao,
  PlanificacaoFormState,
  recorteVazio,
  RevisaoPlanificacaoConfirmada,
  rotuloOrigemK,
  rotuloOrigemPlanificacao,
  sincronizarSegmentosComDobras,
} from "@/utils/planificacaoAgente";

const METODO_LABELS: Record<MetodoDobra, string> = {
  air_bending: "Air Bending",
  bottoming: "Bottoming",
  coining: "Coining",
};

interface PlanificacaoAvancadaProps {
  titulo: string;
  desenho?: ItemAgentePlanificavel["desenho"] | null;
  blankAtual?: PlanificacaoResultado | null;
  parametrosDobra: ParametroDobra[];
  erroParametrosDobra?: string | null;
  padraoAberto?: boolean;
  modoIntegracao?: "item" | "avulso";
  possuiRevisaoAplicada?: boolean;
  onConfirmar?: (revisao: RevisaoPlanificacaoConfirmada) => void;
  onRestaurarOriginal?: () => void;
  onEditarNaoConfirmado?: (emEdicao: boolean) => void;
}

const inputCls =
  "block w-full mt-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-800 focus:border-teal-600 focus:outline-none";

export default function PlanificacaoAvancada({
  titulo,
  desenho,
  blankAtual,
  parametrosDobra,
  erroParametrosDobra,
  padraoAberto = false,
  modoIntegracao = "item",
  possuiRevisaoAplicada = false,
  onConfirmar,
  onRestaurarOriginal,
  onEditarNaoConfirmado,
}: PlanificacaoAvancadaProps) {
  const [aberto, setAberto] = useState(padraoAberto);
  const [form, setForm] = useState<PlanificacaoFormState>(() =>
    criarEstadoPlanificacaoInicial(desenho)
  );
  const [busy, setBusy] = useState(false);
  const [erroLocal, setErroLocal] = useState<string | null>(null);
  const [calculado, setCalculado] = useState<PlanificacaoResultado | null>(null);
  const [pedidoCalculado, setPedidoCalculado] = useState<PlanificacaoRequestPayload | null>(null);
  const [recortesCompletos, setRecortesCompletos] = useState(false);
  const [confirmadoHumano, setConfirmadoHumano] = useState(false);
  const [mostrarRecortes, setMostrarRecortes] = useState(false);

  const temDobrasOpostas = useMemo(() => detectarDobrasOpostas(form.dobras), [form.dobras]);

  const diagTabela = useMemo(
    () =>
      diagnosticarCondicoesCadastradas(
        parametrosDobra,
        form.material,
        form.espessura_mm,
        form.dobras.map((d) => d.raio_interno_mm),
        form.ferramentaGlobal
      ),
    [parametrosDobra, form.material, form.espessura_mm, form.dobras, form.ferramentaGlobal]
  );

  const diagSemFerramenta = useMemo(
    () =>
      diagnosticarCondicoesCadastradas(
        parametrosDobra,
        form.material,
        form.espessura_mm,
        form.dobras.map((d) => d.raio_interno_mm)
      ),
    [parametrosDobra, form.material, form.espessura_mm, form.dobras]
  );

  function atualizarForm(
    updater: (prev: PlanificacaoFormState) => PlanificacaoFormState
  ) {
    setForm((prev) => updater(prev));
    setCalculado(null);
    setPedidoCalculado(null);
    setRecortesCompletos(false);
    setConfirmadoHumano(false);
    setErroLocal(null);
    onEditarNaoConfirmado?.(true);
  }

  function alterarModo(novoModo: ModoPlanificacaoUI) {
    atualizarForm((prev) => {
      const dobras = prev.dobras.length > 0 ? prev.dobras : [dobraVazia()];
      return {
        ...prev,
        modo: novoModo,
        dobras,
        segmentos_mm: sincronizarSegmentosComDobras(prev.segmentos_mm, dobras.length),
      };
    });
  }

  function adicionarDobra() {
    atualizarForm((prev) => {
      if (prev.dobras.length >= 20) return prev;
      const novasDobras = [...prev.dobras, dobraVazia()];
      return {
        ...prev,
        dobras: novasDobras,
        segmentos_mm: sincronizarSegmentosComDobras(prev.segmentos_mm, novasDobras.length),
      };
    });
  }

  function removerDobra(idx: number) {
    atualizarForm((prev) => {
      if (prev.dobras.length <= 1) return prev;
      const novasDobras = prev.dobras.filter((_, i) => i !== idx);
      return {
        ...prev,
        dobras: novasDobras,
        segmentos_mm: sincronizarSegmentosComDobras(prev.segmentos_mm, novasDobras.length),
      };
    });
  }

  function atualizarDobra(idx: number, patch: Partial<PlanificacaoFormState["dobras"][number]>) {
    atualizarForm((prev) => ({
      ...prev,
      dobras: prev.dobras.map((d, i) => (i === idx ? { ...d, ...patch } : d)),
    }));
  }

  function atualizarSegmento(idx: number, valor: string) {
    atualizarForm((prev) => ({
      ...prev,
      segmentos_mm: prev.segmentos_mm.map((s, i) => (i === idx ? valor : s)),
    }));
  }

  function adicionarRecorte() {
    setMostrarRecortes(true);
    atualizarForm((prev) => ({
      ...prev,
      recortes: [...prev.recortes, recorteVazio()],
    }));
  }

  function removerRecorte(idx: number) {
    atualizarForm((prev) => ({
      ...prev,
      recortes: prev.recortes.filter((_, i) => i !== idx),
    }));
  }

  function atualizarRecorte(
    idx: number,
    patch: Partial<PlanificacaoFormState["recortes"][number]>
  ) {
    atualizarForm((prev) => ({
      ...prev,
      recortes: prev.recortes.map((r, i) => (i === idx ? { ...r, ...patch } : r)),
    }));
  }

  async function calcularPlanificacao() {
    setErroLocal(null);
    setCalculado(null);
    setPedidoCalculado(null);
    setRecortesCompletos(false);
    setConfirmadoHumano(false);

    const montado = montarPayloadPlanificacao(form);
    if ("error" in montado) {
      setErroLocal(montado.error);
      return;
    }

    onEditarNaoConfirmado?.(true);
    setBusy(true);
    try {
      const res = await api.planificarPeca(montado.payload);
      setCalculado(res);
      setPedidoCalculado(montado.payload);
    } catch (err: any) {
      setErroLocal(err?.message || "Não foi possível calcular a planificação.");
    } finally {
      setBusy(false);
    }
  }

  function confirmarNoOrcamento() {
    if (!onConfirmar || !calculado || !pedidoCalculado?.material?.trim() || !calculado.fingerprint_planificacao || calculado.status !== "conferir" || !confirmadoHumano || (pedidoCalculado.recortes_furos.length > 0 && !recortesCompletos)) {
      return;
    }
    const espNum = Number(form.espessura_mm.trim().replace(",", "."));
    onConfirmar({
      resultado: calculado,
      material: form.material.trim(),
      espessura_mm: espNum,
      confirmadoPorHumano: true,
      comercial: { pedido: pedidoCalculado, recortes_completos: recortesCompletos, fingerprint_planificacao: calculado.fingerprint_planificacao, confirmado: true },
    });
    onEditarNaoConfirmado?.(false);
    setAberto(false);
  }

  function restaurar() {
    setForm(criarEstadoPlanificacaoInicial(desenho));
    setCalculado(null);
    setPedidoCalculado(null);
    setRecortesCompletos(false);
    setConfirmadoHumano(false);
    setErroLocal(null);
    onEditarNaoConfirmado?.(false);
    onRestaurarOriginal?.();
  }

  const resultadoVisivel = calculado || blankAtual || null;

  return (
    <div className="rounded-xl border border-slate-200 bg-slate-50/70">
      <div className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5">
        <button
          type="button"
          onClick={() => setAberto((v) => !v)}
          className="flex items-center gap-2 text-left text-xs font-semibold text-teal-800 hover:text-teal-900 cursor-pointer"
        >
          <Ruler className="h-4 w-4 text-teal-700 shrink-0" />
          <span>{titulo}</span>
          {possuiRevisaoAplicada && (
            <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-[10px] font-semibold text-emerald-800">
              Confirmada
            </span>
          )}
          {aberto ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
        </button>

        {possuiRevisaoAplicada && onRestaurarOriginal && (
          <button
            type="button"
            onClick={restaurar}
            className="flex items-center gap-1 text-[11px] text-slate-600 hover:text-red-700 cursor-pointer"
          >
            <RotateCcw className="h-3.5 w-3.5" /> Restaurar extração original
          </button>
        )}
      </div>

      {aberto && (
        <div className="border-t border-slate-200 bg-white p-4 space-y-4 rounded-b-xl">
          {/* Aviso de engenharia */}
          <div className="rounded-lg border border-amber-200 bg-amber-50/80 px-3 py-2 text-[11px] text-amber-900 flex items-start gap-2">
            <AlertTriangle className="h-4 w-4 text-amber-600 shrink-0 mt-0.5" />
            <div>
              <p className="font-semibold">
                Conferência técnica obrigatória — peça dobrada ≠ blank planificado
              </p>
              <p className="mt-0.5 text-amber-800">
                O motor calcula o desenvolvimento apenas com cotas, raios, ângulos e fator K
                calibrados ou documentados. Nunca presume fator K, não interpola tabela de dobra
                e não inventa posições de furos ou recortes.
              </p>
              {desenho && (desenho.largura_mm != null || desenho.comprimento_mm != null) && (
                <p className="mt-1 text-slate-700">
                  Dimensões gerais extraídas do desenho (peça pronta/envelope,{" "}
                  <strong>não usadas como blank</strong>):{" "}
                  <span className="font-mono">
                    {desenho.largura_mm ?? "?"} × {desenho.comprimento_mm ?? "?"} mm
                  </span>
                </p>
              )}
            </div>
          </div>

          {/* Classificação da geometria + Material/Espessura */}
          <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
            <label className="text-xs font-medium text-slate-700 md:col-span-2">
              Tipo de geometria / método de cotagem
              <select
                className={inputCls}
                value={form.modo}
                disabled={busy}
                onChange={(e) => alterarModo(e.target.value as ModoPlanificacaoUI)}
              >
                <option value="dobrada_abas">
                  Peça dobrada prismática — Abas externas (vértices virtuais)
                </option>
                <option value="dobrada_tangentes">
                  Peça dobrada prismática — Trechos retos entre tangências
                </option>
                <option value="cota_explicita">
                  Peça plana ou blank já cotado explicitamente no desenho
                </option>
                <option value="bloqueada">
                  Geometria complexa / não retangular / conjunto (bloquear)
                </option>
              </select>
            </label>

            <label className="text-xs font-medium text-slate-700">
              Material
              <input
                className={inputCls}
                value={form.material}
                disabled={busy}
                placeholder="Ex: AÇO CARBONO SAE 1020"
                onChange={(e) => atualizarForm((p) => ({ ...p, material: e.target.value }))}
              />
            </label>

            <label className="text-xs font-medium text-slate-700">
              Espessura (mm)
              <input
                className={inputCls}
                type="number"
                step="0.0001"
                min="0.0001"
                max="100"
                value={form.espessura_mm}
                disabled={busy}
                placeholder="Ex: 2.0"
                onChange={(e) => atualizarForm((p) => ({ ...p, espessura_mm: e.target.value }))}
              />
            </label>
          </div>

          {/* Modo bloqueado */}
          {form.modo === "bloqueada" && (
            <div className="rounded-lg border border-red-200 bg-red-50/70 p-3 space-y-2 text-xs text-red-900">
              <p className="font-semibold">
                Geometria marcada como não desenvolvível automaticamente
              </p>
              <label className="block text-xs text-slate-700 max-w-sm">
                Classificação técnica
                <select
                  className={inputCls}
                  value={form.tipoBloqueado}
                  disabled={busy}
                  onChange={(e) =>
                    atualizarForm((p) => ({
                      ...p,
                      tipoBloqueado: e.target.value as PlanificacaoFormState["tipoBloqueado"],
                    }))
                  }
                >
                  <option value="dobrada_complexa">
                    Peça dobrada fora de perfil prismático simples (abas não paralelas / repuxo)
                  </option>
                  <option value="outra">Contorno não retangular / irregular</option>
                  <option value="conjunto">Conjunto soldado / múltiplos componentes</option>
                  <option value="desconhecida">Geometria desconhecida / desenho insuficiente</option>
                </select>
              </label>
              <p className="text-[11px] text-red-800">
                Ao consultar o motor, esta peça permanecerá bloqueada com pendência clara até análise
                de engenharia ou importação do contorno planificado (DXF/PDF vetorial).
              </p>
            </div>
          )}

          {/* Modo cota explícita */}
          {form.modo === "cota_explicita" && (
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              <label className="text-xs font-medium text-slate-700">
                Largura do blank (mm)
                <input
                  className={inputCls}
                  type="number"
                  step="0.01"
                  min="0.01"
                  value={form.largura_blank_mm}
                  disabled={busy}
                  placeholder="Cota explícita do blank"
                  onChange={(e) =>
                    atualizarForm((p) => ({ ...p, largura_blank_mm: e.target.value }))
                  }
                />
              </label>
              <label className="text-xs font-medium text-slate-700">
                Comprimento do blank (mm)
                <input
                  className={inputCls}
                  type="number"
                  step="0.01"
                  min="0.01"
                  value={form.comprimento_blank_mm}
                  disabled={busy}
                  placeholder="Cota explícita do blank"
                  onChange={(e) =>
                    atualizarForm((p) => ({ ...p, comprimento_blank_mm: e.target.value }))
                  }
                />
              </label>
              <label className="text-xs font-medium text-slate-700">
                Evidência da cota no desenho (obrigatório)
                <input
                  className={inputCls}
                  value={form.evidencia_blank}
                  disabled={busy}
                  placeholder="Ex: Vista planificada 120x340 mm"
                  onChange={(e) =>
                    atualizarForm((p) => ({ ...p, evidencia_blank: e.target.value }))
                  }
                />
              </label>
            </div>
          )}

          {/* Modos dobrados (abas externas ou trechos entre tangências) */}
          {(form.modo === "dobrada_abas" || form.modo === "dobrada_tangentes") && (
            <div className="space-y-4">
              <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                <label className="text-xs font-medium text-slate-700">
                  Largura constante da seção (mm)
                  <input
                    className={inputCls}
                    type="number"
                    step="0.01"
                    min="0.01"
                    value={form.largura_constante_mm}
                    disabled={busy}
                    placeholder="Ex: 200"
                    onChange={(e) =>
                      atualizarForm((p) => ({ ...p, largura_constante_mm: e.target.value }))
                    }
                  />
                </label>
                <label className="text-xs font-medium text-slate-700 md:col-span-2">
                  Evidência da seção dobrada no desenho (obrigatório)
                  <input
                    className={inputCls}
                    value={form.evidencia_blank}
                    disabled={busy}
                    placeholder="Ex: Perfil U seção A-A largura constante 200 mm"
                    onChange={(e) =>
                      atualizarForm((p) => ({ ...p, evidencia_blank: e.target.value }))
                    }
                  />
                </label>
              </div>

              {/* Fonte do Fator K e consulta ao cadastro calibrado */}
              <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-3 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-800">
                    <Wrench className="h-3.5 w-3.5 text-teal-700" />
                    <span>Parâmetros de dobra / Fator K</span>
                  </div>
                  <Link
                    href="/configuracoes"
                    className="text-[11px] font-medium text-teal-700 hover:underline"
                  >
                    Gerenciar tabela calibrada em Configurações
                  </Link>
                </div>

                <div className="flex flex-wrap gap-4 text-xs">
                  <label className="flex items-center gap-1.5 cursor-pointer">
                    <input
                      type="radio"
                      checked={form.fonteK === "tabela_cadastrada"}
                      disabled={busy}
                      onChange={() =>
                        atualizarForm((p) => ({ ...p, fonteK: "tabela_cadastrada" }))
                      }
                    />
                    <span>Consultar tabela calibrada cadastrada</span>
                  </label>
                  <label className="flex items-center gap-1.5 cursor-pointer">
                    <input
                      type="radio"
                      checked={form.fonteK === "explicito"}
                      disabled={busy}
                      onChange={() => atualizarForm((p) => ({ ...p, fonteK: "explicito" }))}
                    />
                    <span>Informar Fator K explícito documentado no desenho</span>
                  </label>
                </div>

                {form.fonteK === "tabela_cadastrada" ? (
                  <div className="space-y-2">
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                      <label className="text-xs font-medium text-slate-700">
                        Ferramenta (punção / matriz)
                        <input
                          className={inputCls}
                          list={`ferramentas-${titulo.replace(/\s+/g, "-")}`}
                          value={form.ferramentaGlobal}
                          disabled={busy}
                          placeholder={
                            diagSemFerramenta.ferramentas.length > 0
                              ? `Disponíveis: ${diagSemFerramenta.ferramentas.join(", ")}`
                              : "Ex: V16-P3 (opcional se única no cadastro)"
                          }
                          onChange={(e) =>
                            atualizarForm((p) => ({ ...p, ferramentaGlobal: e.target.value }))
                          }
                        />
                        <datalist id={`ferramentas-${titulo.replace(/\s+/g, "-")}`}>
                          {diagSemFerramenta.ferramentas.map((f) => (
                            <option key={f} value={f} />
                          ))}
                        </datalist>
                      </label>

                      <div className="text-[11px] flex flex-col justify-end">
                        {erroParametrosDobra ? (
                          <p className="text-amber-800">{erroParametrosDobra}</p>
                        ) : diagSemFerramenta.compativeis.length === 0 ? (
                          <p className="text-amber-800">
                            Nenhuma calibração exata encontrada no cadastro para este material,
                            espessura e raio. O motor bloqueará sem interpolar nem presumir K.
                          </p>
                        ) : diagTabela.ambiguo ? (
                          <p className="text-amber-800 font-medium">
                            Correspondência ambígua ({diagTabela.ferramentas.join(", ")}). Selecione
                            a ferramenta exata abaixo ou o cálculo será bloqueado.
                          </p>
                        ) : (
                          <p className="text-emerald-800">
                            {diagTabela.compativeis.length} condição(ões) calibrada(s) compatível(is)
                            no cadastro.
                          </p>
                        )}
                      </div>
                    </div>

                    {diagSemFerramenta.compativeis.length > 0 && (
                      <div className="flex flex-wrap gap-1.5 pt-1">
                        {diagSemFerramenta.compativeis.map((c) => {
                          const selecionada =
                            form.ferramentaGlobal.trim().toUpperCase() ===
                            c.ferramenta.trim().toUpperCase();
                          return (
                            <button
                              key={c.id}
                              type="button"
                              disabled={busy}
                              onClick={() =>
                                atualizarForm((p) => ({ ...p, ferramentaGlobal: c.ferramenta }))
                              }
                              className={`rounded-lg border px-2.5 py-1 text-[11px] text-left cursor-pointer transition-colors ${
                                selecionada
                                  ? "border-teal-600 bg-teal-50 text-teal-900 font-semibold"
                                  : "border-slate-200 bg-white text-slate-700 hover:border-teal-400"
                              }`}
                            >
                              <span className="font-semibold">{c.ferramenta}</span> · R=
                              {formatarNumeroCalibrado(c.raio_interno_mm)} · K=
                              {formatarNumeroCalibrado(c.fator_k, 4)} · {METODO_LABELS[c.metodo]}
                              {c.deducao_dobra_90_mm != null
                                ? ` · BD90=${formatarNumeroCalibrado(c.deducao_dobra_90_mm)}`
                                : ""}
                            </button>
                          );
                        })}
                      </div>
                    )}
                  </div>
                ) : (
                  <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                    <label className="text-xs font-medium text-slate-700">
                      Fator K documentado (0 a 0,5)
                      <input
                        className={inputCls}
                        type="number"
                        step="0.0001"
                        min="0"
                        max="0.5"
                        value={form.fatorKGlobal}
                        disabled={busy}
                        placeholder="Sem valor padrão"
                        onChange={(e) =>
                          atualizarForm((p) => ({ ...p, fatorKGlobal: e.target.value }))
                        }
                      />
                    </label>
                    <label className="text-xs font-medium text-slate-700 md:col-span-2">
                      Evidência / origem documental do Fator K (obrigatório)
                      <input
                        className={inputCls}
                        value={form.evidenciaFatorKGlobal}
                        disabled={busy}
                        placeholder="Ex: Tabela dobradeira V16 nota técnica rev. 2"
                        onChange={(e) =>
                          atualizarForm((p) => ({ ...p, evidenciaFatorKGlobal: e.target.value }))
                        }
                      />
                    </label>
                  </div>
                )}
              </div>

              {/* Editor de Dobras */}
              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <h4 className="text-xs font-semibold text-slate-800">
                    Dobras ({form.dobras.length})
                  </h4>
                  <button
                    type="button"
                    disabled={busy || form.dobras.length >= 20}
                    onClick={adicionarDobra}
                    className="flex items-center gap-1 text-xs font-medium text-teal-700 hover:text-teal-900 disabled:opacity-40 cursor-pointer"
                  >
                    <Plus className="h-3.5 w-3.5" /> Adicionar dobra
                  </button>
                </div>

                <div className="space-y-2">
                  {form.dobras.map((dobra, idx) => (
                    <div
                      key={idx}
                      className="rounded-lg border border-slate-200 bg-slate-50/40 p-3 space-y-2"
                    >
                      <div className="flex items-center justify-between">
                        <span className="text-xs font-semibold text-slate-700">
                          Dobra #{idx + 1}
                        </span>
                        {form.dobras.length > 1 && (
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => removerDobra(idx)}
                            className="text-[11px] text-red-700 hover:underline flex items-center gap-1 cursor-pointer"
                          >
                            <Trash2 className="h-3 w-3" /> Remover
                          </button>
                        )}
                      </div>
                      <div className="grid grid-cols-2 md:grid-cols-4 gap-2.5">
                        <label className="text-[11px] font-medium text-slate-700">
                          Ângulo (°)
                          <input
                            className={inputCls}
                            type="number"
                            step="0.1"
                            min="0.1"
                            max="179.9"
                            value={dobra.angulo_dobra_graus}
                            disabled={busy}
                            placeholder="Ex: 90"
                            onChange={(e) =>
                              atualizarDobra(idx, { angulo_dobra_graus: e.target.value })
                            }
                          />
                        </label>
                        <label className="text-[11px] font-medium text-slate-700">
                          Raio interno (mm)
                          <input
                            className={inputCls}
                            type="number"
                            step="0.0001"
                            min="0"
                            max="500"
                            value={dobra.raio_interno_mm}
                            disabled={busy}
                            placeholder="Ex: 3.0"
                            onChange={(e) =>
                              atualizarDobra(idx, { raio_interno_mm: e.target.value })
                            }
                          />
                        </label>
                        <label className="text-[11px] font-medium text-slate-700">
                          Sentido da dobra
                          <select
                            className={inputCls}
                            value={dobra.direcao}
                            disabled={busy}
                            onChange={(e) =>
                              atualizarDobra(idx, {
                                direcao: e.target.value as DirecaoDobra | "",
                              })
                            }
                          >
                            <option value="">Não informado</option>
                            <option value="cima">Para cima</option>
                            <option value="baixo">Para baixo</option>
                          </select>
                        </label>
                        <label className="text-[11px] font-medium text-slate-700">
                          Evidência da dobra (obrigatório)
                          <input
                            className={inputCls}
                            value={dobra.evidencia}
                            disabled={busy}
                            placeholder={`Ex: Dobra ${idx + 1} 90° R3`}
                            onChange={(e) => atualizarDobra(idx, { evidencia: e.target.value })}
                          />
                        </label>
                      </div>

                      <details className="text-[11px] text-slate-600">
                        <summary className="cursor-pointer font-medium">
                          Ajuste específico desta dobra (ferramenta ou K próprio — opcional)
                        </summary>
                        <div className="mt-2 grid grid-cols-1 md:grid-cols-3 gap-2.5">
                          <label className="text-[11px]">
                            Ferramenta específica da dobra
                            <input
                              className={inputCls}
                              value={dobra.ferramenta}
                              disabled={busy}
                              placeholder="Opcional (usa global se vazio)"
                              onChange={(e) =>
                                atualizarDobra(idx, { ferramenta: e.target.value })
                              }
                            />
                          </label>
                          <label className="text-[11px]">
                            Fator K específico (0 a 0,5)
                            <input
                              className={inputCls}
                              type="number"
                              step="0.0001"
                              min="0"
                              max="0.5"
                              value={dobra.fator_k}
                              disabled={busy}
                              placeholder="Opcional"
                              onChange={(e) => atualizarDobra(idx, { fator_k: e.target.value })}
                            />
                          </label>
                          <label className="text-[11px]">
                            Evidência do K específico
                            <input
                              className={inputCls}
                              value={dobra.evidencia_fator_k}
                              disabled={busy}
                              placeholder="Obrigatório se informar K específico"
                              onChange={(e) =>
                                atualizarDobra(idx, { evidencia_fator_k: e.target.value })
                              }
                            />
                          </label>
                        </div>
                      </details>
                    </div>
                  ))}
                </div>
              </div>

              {/* Editor de Segmentos (Abas externas ou Trechos entre tangências) */}
              <div className="space-y-2">
                <h4 className="text-xs font-semibold text-slate-800">
                  {form.modo === "dobrada_abas"
                    ? `Abas externas até vértices virtuais (${form.segmentos_mm.length} segmentos)`
                    : `Trechos retos entre tangências (${form.segmentos_mm.length} trechos)`}
                </h4>

                <div className="grid grid-cols-2 md:grid-cols-4 gap-2.5">
                  {form.segmentos_mm.map((seg, idx) => {
                    const rotulo =
                      form.modo === "dobrada_abas"
                        ? idx === 0
                          ? "Aba 1 (mm)"
                          : idx === form.segmentos_mm.length - 1
                          ? `Aba ${idx + 1} (mm)`
                          : `Alma ${idx + 1} (mm)`
                        : `Trecho ${idx + 1} (mm)`;
                    return (
                      <label key={idx} className="text-[11px] font-medium text-slate-700">
                        {rotulo}
                        <input
                          className={inputCls}
                          type="number"
                          step="0.01"
                          min={form.modo === "dobrada_tangentes" ? "0" : "0.01"}
                          value={seg}
                          disabled={busy}
                          placeholder="mm"
                          onChange={(e) => atualizarSegmento(idx, e.target.value)}
                        />
                      </label>
                    );
                  })}
                </div>

                {form.modo === "dobrada_abas" && (
                  <label className="block text-xs font-medium text-slate-700">
                    Evidência das cotas externas até vértices virtuais (obrigatório)
                    <input
                      className={inputCls}
                      value={form.evidencia_abas_externas}
                      disabled={busy}
                      placeholder="Ex: Cotas externas 40 / 100 / 40 mm medidas até interseção externa"
                      onChange={(e) =>
                        atualizarForm((p) => ({
                          ...p,
                          evidencia_abas_externas: e.target.value,
                        }))
                      }
                    />
                  </label>
                )}

                {form.modo === "dobrada_abas" && temDobrasOpostas && (
                  <label className="flex items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 p-2.5 text-xs text-amber-950 cursor-pointer">
                    <input
                      type="checkbox"
                      className="mt-0.5"
                      checked={form.cotagemDobrasOpostasConfirmada}
                      disabled={busy}
                      onChange={(e) =>
                        atualizarForm((p) => ({
                          ...p,
                          cotagemDobrasOpostasConfirmada: e.target.checked,
                        }))
                      }
                    />
                    <span>
                      <strong>Dobras com sentidos opostos detectadas (ex.: perfil Z).</strong>{" "}
                      Confirmo que as cotas intermediárias informadas acima são medidas exatamente
                      entre vértices virtuais externos (caso contrário, informe trechos entre
                      tangências).
                    </span>
                  </label>
                )}
              </div>
            </div>
          )}

          {/* Recortes e furos confirmados no blank (opcional — nunca inventados) */}
          {form.modo !== "bloqueada" && (
            <div className="rounded-lg border border-slate-200 p-3 space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <button
                  type="button"
                  onClick={() => setMostrarRecortes((v) => !v)}
                  className="flex items-center gap-1.5 text-xs font-semibold text-slate-700 cursor-pointer"
                >
                  <Layers className="h-3.5 w-3.5 text-slate-600" />
                  <span>
                    Recortes e furos confirmados no blank ({form.recortes.length}) — opcional
                  </span>
                </button>
                <button
                  type="button"
                  disabled={busy || form.recortes.length >= 50}
                  onClick={adicionarRecorte}
                  className="flex items-center gap-1 text-xs font-medium text-teal-700 hover:underline cursor-pointer"
                >
                  <Plus className="h-3.5 w-3.5" /> Adicionar furo/recorte confirmado
                </button>
              </div>
              <p className="text-[11px] text-slate-500">
                Informe somente furos ou recortes confirmados no desenho. Nenhuma posição X/Y ou
                geometria é inventada automaticamente.
              </p>

              {mostrarRecortes && form.recortes.length > 0 && (
                <div className="space-y-2 pt-1">
                  {form.recortes.map((rec, idx) => (
                    <div
                      key={idx}
                      className="rounded-lg border border-slate-200 bg-slate-50/50 p-2.5 space-y-2"
                    >
                      <div className="flex justify-between items-center">
                        <span className="text-[11px] font-semibold text-slate-700">
                          Recorte/Furo #{idx + 1}
                        </span>
                        <button
                          type="button"
                          onClick={() => removerRecorte(idx)}
                          className="text-[11px] text-red-700 hover:underline cursor-pointer"
                        >
                          Remover
                        </button>
                      </div>
                      <div className="grid grid-cols-2 md:grid-cols-5 gap-2">
                        <label className="text-[11px]">
                          Tipo
                          <select
                            className={inputCls}
                            value={rec.tipo}
                            disabled={busy}
                            onChange={(e) =>
                              atualizarRecorte(idx, {
                                tipo: e.target.value as TipoRecorteBlank,
                              })
                            }
                          >
                            <option value="furo_circular">Furo circular</option>
                            <option value="recorte_retangular">Recorte retangular</option>
                            <option value="oblongo">Oblongo (slot)</option>
                          </select>
                        </label>
                        <label className="text-[11px]">
                          Qtd.
                          <input
                            className={inputCls}
                            type="number"
                            min="1"
                            max="500"
                            step="1"
                            value={rec.quantidade}
                            disabled={busy}
                            onChange={(e) =>
                              atualizarRecorte(idx, { quantidade: e.target.value })
                            }
                          />
                        </label>
                        {rec.tipo === "furo_circular" ? (
                          <label className="text-[11px]">
                            Diâmetro (mm)
                            <input
                              className={inputCls}
                              type="number"
                              step="0.01"
                              min="0.01"
                              value={rec.diametro_mm}
                              disabled={busy}
                              onChange={(e) =>
                                atualizarRecorte(idx, { diametro_mm: e.target.value })
                              }
                            />
                          </label>
                        ) : (
                          <>
                            <label className="text-[11px]">
                              Largura (mm)
                              <input
                                className={inputCls}
                                type="number"
                                step="0.01"
                                min="0.01"
                                value={rec.largura_mm}
                                disabled={busy}
                                onChange={(e) =>
                                  atualizarRecorte(idx, { largura_mm: e.target.value })
                                }
                              />
                            </label>
                            <label className="text-[11px]">
                              Comprimento (mm)
                              <input
                                className={inputCls}
                                type="number"
                                step="0.01"
                                min="0.01"
                                value={rec.comprimento_mm}
                                disabled={busy}
                                onChange={(e) =>
                                  atualizarRecorte(idx, { comprimento_mm: e.target.value })
                                }
                              />
                            </label>
                          </>
                        )}
                        <label className="text-[11px]">
                          Dist. linha dobra (mm, opc.)
                          <input
                            className={inputCls}
                            type="number"
                            step="0.01"
                            min="0"
                            value={rec.distancia_linha_dobra_mm}
                            disabled={busy}
                            placeholder="Para alerta 2t+R"
                            onChange={(e) =>
                              atualizarRecorte(idx, {
                                distancia_linha_dobra_mm: e.target.value,
                              })
                            }
                          />
                        </label>
                      </div>
                      <label className="block text-[11px]">
                        Evidência no desenho (obrigatório)
                        <input
                          className={inputCls}
                          value={rec.evidencia}
                          disabled={busy}
                          placeholder="Ex: 4x Ø10 mm conforme vista frontal"
                          onChange={(e) =>
                            atualizarRecorte(idx, { evidencia: e.target.value })
                          }
                        />
                      </label>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* Botão calcular */}
          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              disabled={busy}
              onClick={calcularPlanificacao}
              className="rounded-lg bg-teal-700 text-white px-4 py-2 text-xs font-semibold hover:bg-teal-800 disabled:opacity-40 cursor-pointer"
            >
              {busy ? "Calculando planificação..." : "Calcular planificação"}
            </button>
            {erroLocal && (
              <p role="alert" className="text-xs font-medium text-red-700">
                {erroLocal}
              </p>
            )}
          </div>

          {/* Resultado do cálculo */}
          {resultadoVisivel && (
            <div className="border-t border-slate-200 pt-4 space-y-3">
              {resultadoVisivel.status !== "conferir" ? (
                <div
                  role="alert"
                  className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs text-amber-950 flex items-start gap-2"
                >
                  <AlertTriangle className="h-4 w-4 text-amber-600 shrink-0 mt-0.5" />
                  <div>
                    <p className="font-semibold">Planificação bloqueada — pendência técnica</p>
                    <p className="mt-0.5">{resultadoVisivel.motivo}</p>
                  </div>
                </div>
              ) : (
                <div className="rounded-lg border border-emerald-200 bg-emerald-50/40 p-3.5 space-y-3 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5 text-emerald-900 font-semibold">
                      <CheckCircle2 className="h-4 w-4 text-emerald-700" />
                      <span>
                        Blank desenvolvido:{" "}
                        <span className="font-mono text-sm">
                          {resultadoVisivel.largura_mm != null
                            ? formatarNumeroCalibrado(resultadoVisivel.largura_mm)
                            : "?"}{" "}
                          ×{" "}
                          {resultadoVisivel.comprimento_mm != null
                            ? formatarNumeroCalibrado(resultadoVisivel.comprimento_mm)
                            : "?"}{" "}
                          mm
                        </span>
                      </span>
                    </div>
                    <span className="rounded bg-white border border-emerald-200 px-2 py-0.5 text-[11px] font-medium text-emerald-800">
                      {rotuloOrigemPlanificacao(resultadoVisivel.origem)}
                    </span>
                  </div>

                  {/* Linhas de dobra acumuladas */}
                  {resultadoVisivel.linhas_dobra_mm && resultadoVisivel.linhas_dobra_mm.length > 0 && (
                    <div className="rounded-lg bg-white border border-slate-200 p-2.5 space-y-2">
                      <p className="font-semibold text-slate-800">
                        Posições das linhas de dobra no blank (a partir da borda 0,00 mm)
                      </p>
                      <div className="flex flex-wrap gap-2">
                        {resultadoVisivel.linhas_dobra_mm.map((pos, idx) => (
                          <span
                            key={idx}
                            className="rounded-md bg-teal-50 border border-teal-200 px-2 py-0.5 font-mono text-[11px] text-teal-900"
                          >
                            LD{idx + 1}: {formatarNumeroCalibrado(pos)} mm
                          </span>
                        ))}
                      </div>
                      {resultadoVisivel.comprimento_mm && resultadoVisivel.comprimento_mm > 0 && (
                        <div className="relative h-6 w-full rounded border border-slate-300 bg-slate-100 overflow-hidden">
                          {resultadoVisivel.linhas_dobra_mm.map((pos, idx) => {
                            const pct = Math.min(
                              98,
                              Math.max(2, (pos / resultadoVisivel.comprimento_mm!) * 100)
                            );
                            return (
                              <div
                                key={idx}
                                title={`Linha de dobra ${idx + 1}: ${formatarNumeroCalibrado(pos)} mm`}
                                style={{ left: `${pct}%` }}
                                className="absolute top-0 bottom-0 w-0.5 bg-teal-700"
                              />
                            );
                          })}
                        </div>
                      )}
                    </div>
                  )}

                  {/* Tabela detalhada de dobras resolvidas */}
                  {resultadoVisivel.dobras_resolvidas &&
                    resultadoVisivel.dobras_resolvidas.length > 0 && (
                      <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
                        <table className="w-full text-left text-[11px]">
                          <thead className="bg-slate-50 text-slate-600 border-b border-slate-200">
                            <tr>
                              <th className="py-1.5 px-2">#</th>
                              <th className="py-1.5 px-2">Ângulo</th>
                              <th className="py-1.5 px-2">Raio</th>
                              <th className="py-1.5 px-2">Sentido</th>
                              <th className="py-1.5 px-2">Fator K</th>
                              <th className="py-1.5 px-2">Origem / Ferramenta</th>
                              <th className="py-1.5 px-2">OSSB</th>
                              <th className="py-1.5 px-2">Arco (BA)</th>
                              <th className="py-1.5 px-2">Dedução (BD)</th>
                            </tr>
                          </thead>
                          <tbody>
                            {resultadoVisivel.dobras_resolvidas.map((dr) => (
                              <tr key={dr.indice} className="border-t border-slate-100">
                                <td className="py-1.5 px-2 font-semibold">{dr.indice}</td>
                                <td className="py-1.5 px-2">{dr.angulo_dobra_graus}°</td>
                                <td className="py-1.5 px-2">
                                  {formatarNumeroCalibrado(dr.raio_interno_mm)} mm
                                </td>
                                <td className="py-1.5 px-2">
                                  {dr.direcao === "cima"
                                    ? "Cima"
                                    : dr.direcao === "baixo"
                                    ? "Baixo"
                                    : "—"}
                                </td>
                                <td className="py-1.5 px-2 font-mono">
                                  {formatarNumeroCalibrado(dr.fator_k, 4)}
                                </td>
                                <td className="py-1.5 px-2">
                                  <span className="font-medium">{rotuloOrigemK(dr.origem_k)}</span>
                                  {dr.ferramenta && (
                                    <span className="block text-[10px] text-slate-500">
                                      {dr.ferramenta}
                                      {dr.metodo ? ` · ${METODO_LABELS[dr.metodo] || dr.metodo}` : ""}
                                      {dr.matriz_v_mm != null ? ` · V=${dr.matriz_v_mm}mm` : ""}
                                    </span>
                                  )}
                                  <span className="block text-[10px] text-slate-500">
                                    {dr.evidencia_fator_k}
                                  </span>
                                </td>
                                <td className="py-1.5 px-2 font-mono">
                                  {dr.recuo_externo_mm.toFixed(2)}
                                </td>
                                <td className="py-1.5 px-2 font-mono">
                                  {dr.arco_neutro_mm.toFixed(2)}
                                </td>
                                <td className="py-1.5 px-2 font-mono">
                                  {dr.deducao_dobra_mm.toFixed(2)}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}

                  {/* Resumo de recortes/furos confirmados e alertas */}
                  {resultadoVisivel.area_liquida_blank_mm2 != null && (
                    <div className="rounded-lg bg-white border border-slate-200 p-2.5 space-y-1 text-[11px] text-slate-700">
                      <p className="font-semibold text-slate-800">
                        Recortes e furos confirmados no blank
                      </p>
                      <p>
                        Área bruta: {resultadoVisivel.area_bruta_blank_mm2?.toFixed(2)} mm² ·
                        Recortes: {resultadoVisivel.area_recortes_mm2?.toFixed(2)} mm² · Área
                        líquida: <strong>{resultadoVisivel.area_liquida_blank_mm2.toFixed(2)} mm²</strong>
                      </p>
                      <p>
                        Perímetro total de corte:{" "}
                        <strong>{resultadoVisivel.perimetro_blank_mm?.toFixed(2)} mm</strong> ·
                        Entradas laser: <strong>{resultadoVisivel.entradas_laser}</strong>
                      </p>
                    </div>
                  )}

                  {resultadoVisivel.alertas_fabricacao &&
                    resultadoVisivel.alertas_fabricacao.length > 0 && (
                      <div className="rounded-lg border border-amber-300 bg-amber-50 p-2.5 space-y-1 text-[11px] text-amber-900">
                        <p className="font-semibold">Alertas de fabricação</p>
                        {resultadoVisivel.alertas_fabricacao.map((alerta, i) => (
                          <p key={i}>• {alerta}</p>
                        ))}
                      </div>
                    )}

                  {/* Evidências */}
                  <div className="text-[11px] text-slate-600 space-y-0.5">
                    {resultadoVisivel.evidencia && (
                      <p>
                        <strong>Evidência da seção/blank:</strong> {resultadoVisivel.evidencia}
                      </p>
                    )}
                    {resultadoVisivel.evidencia_abas_externas && (
                      <p>
                        <strong>Evidência das abas externas:</strong>{" "}
                        {resultadoVisivel.evidencia_abas_externas}
                      </p>
                    )}
                    {resultadoVisivel.evidencia_fator_k && (
                      <p>
                        <strong>Evidência do Fator K:</strong> {resultadoVisivel.evidencia_fator_k}
                      </p>
                    )}
                  </div>

                  {/* Confirmação humana e integração ao orçamento */}
                  {modoIntegracao === "item" && onConfirmar && calculado?.status === "conferir" && (
                    <div className="border-t border-emerald-200 pt-3 space-y-2.5">
                      <label className="flex items-start gap-2 text-xs text-slate-800 cursor-pointer">
                        <input
                          type="checkbox"
                          className="mt-0.5"
                          checked={confirmadoHumano}
                          onChange={(e) => setConfirmadoHumano(e.target.checked)}
                        />
                        <span>
                          Confirmo humanamente que conferi no desenho as cotas, material,
                          espessura, raios, ângulos, sentido das dobras, ferramenta/fator K e o
                          blank desenvolvido acima. Entendo que aplicar esta revisão invalida
                          qualquer prévia comercial anterior.
                        </span>
                      </label>
                      <label className="flex items-start gap-2 text-xs text-slate-800 cursor-pointer">
                        <input type="checkbox" checked={recortesCompletos} onChange={e => setRecortesCompletos(e.target.checked)} />
                        <span>{form.recortes.length > 0 ? "Conferi todos os furos e recortes internos no desenho; não há outros. Usar área líquida, perímetro e entradas calculados." : "Confirmei no desenho que não há furos ou recortes internos. Preencher automaticamente perímetro e uma entrada laser."}</span>
                      </label>
                      {!recortesCompletos && form.recortes.length === 0 && <p className="text-xs text-slate-600">Sem esta confirmação, o perímetro e as entradas continuam sujeitos à conferência manual na prévia comercial.</p>}
                      {!pedidoCalculado?.material?.trim()&&<p className="text-xs text-amber-800">Informe e confira o material antes de aplicar ao orçamento.</p>}
                      {!calculado.fingerprint_planificacao&&<p className="text-xs text-amber-800">Atualize a API de planificação e recalcule a revisão antes de aplicar.</p>}
                      <button
                        type="button"
                        disabled={!confirmadoHumano || !pedidoCalculado?.material?.trim() || !calculado.fingerprint_planificacao || (form.recortes.length > 0 && !recortesCompletos)}
                        onClick={confirmarNoOrcamento}
                        className="rounded-lg bg-emerald-700 text-white px-4 py-2 text-xs font-semibold hover:bg-emerald-800 disabled:opacity-40 cursor-pointer"
                      >
                        Aplicar planificação confirmada ao orçamento
                      </button>
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
