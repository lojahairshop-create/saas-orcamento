"use client";
import { useEffect, useState } from "react";
import {
  reservas,
  reservaHabilitada,
  type PreviaReserva,
  type PlanoReserva,
  type Escolha,
} from "@/lib/reservaProducao";

function hojeSP() {
  const partes = new Intl.DateTimeFormat("en-CA", {
    timeZone: "America/Sao_Paulo",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(new Date());
  const get = (t: string) => partes.find((p) => p.type === t)?.value;
  return [get("year"), get("month"), get("day")].join("-");
}

export default function PrazoOP({
  id,
  numero,
  busy,
  onCancel,
  onConfirm,
}: {
  id: string;
  numero: string;
  busy: boolean;
  onCancel: () => void;
  onConfirm: (prazo: string, plano?: PlanoReserva, numeroOrcamento?: string) => void;
}) {
  const [numeroEditado, setNumeroEditado] = useState(numero);
  const [prazo, setPrazo] = useState("");
  const [previa, setPrevia] = useState<PreviaReserva | null>(null);
  const [escolhas, setEscolhas] = useState<Record<number, string>>({});
  const [erro, setErro] = useState("");
  const [versao, setVersao] = useState(0);

  useEffect(() => {
    setNumeroEditado(numero);
  }, [numero]);

  useEffect(() => {
    if (!reservaHabilitada) return;
    let active = true;
    setPrevia(null);
    setErro("");
    setEscolhas({});
    reservas
      .plano(id)
      .then((p) => {
        if (active) {
          setPrevia(p);
          setEscolhas(
            Object.fromEntries(
              p.chapas.map((c) => [c.indice, c.estoque_id_fixo || c.origem_fixa || ""])
            )
          );
        }
      })
      .catch((e) => {
        if (active) setErro(e.message);
      });
    return () => {
      active = false;
    };
  }, [id, versao]);

  const chapas: Escolha[] =
    previa?.chapas.map((c) => {
      const v = escolhas[c.indice];
      return {
        indice: c.indice,
        origem: v === "cliente" ? "cliente" : v === "compra" ? "compra" : "estoque",
        estoque_id: v === "cliente" || v === "compra" ? null : v || null,
      };
    }) || [];

  const exigencias: Record<string, number> = {};
  chapas.forEach((c) => {
    if (c.estoque_id) exigencias[c.estoque_id] = (exigencias[c.estoque_id] || 0) + 1;
  });

  const semArranjo = !!previa && (previa.sem_arranjo === true || previa.chapas.length === 0);
  const planoValido =
    semArranjo ||
    (!!previa &&
      previa.chapas.length > 0 &&
      previa.chapas.every((c) => {
        const v = escolhas[c.indice];
        return (
          v === "cliente" ||
          v === "compra" ||
          c.opcoes.some((o) => o.id === v && o.quantidade >= exigencias[v])
        );
      }));

  const numeroLimpo = numeroEditado.trim();
  const min = hojeSP();
  const valido =
    numeroLimpo.length > 0 &&
    /^\d{4}-\d{2}-\d{2}$/.test(prazo) &&
    prazo >= min &&
    (!reservaHabilitada || planoValido);

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/40 flex items-center justify-center p-4">
      <section
        role="dialog"
        aria-modal="true"
        aria-labelledby="prazo-op-titulo"
        className="w-full max-w-xl max-h-[90vh] overflow-y-auto rounded-2xl bg-white p-6 shadow-xl"
      >
        <h2 id="prazo-op-titulo" className="text-lg font-semibold text-slate-900">
          Gerar Ordem de Produção
        </h2>
        <p className="mt-1 text-sm text-slate-500">
          Confira ou ajuste o número do orçamento e informe a data de entrega da OP.
        </p>

        <form
          className="mt-5 space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (valido && !busy) {
              const planoEnviar =
                previa && !semArranjo && chapas.length > 0
                  ? { fingerprint: previa.fingerprint, chapas }
                  : undefined;
              const numeroEnviar =
                numeroLimpo !== numero.trim() ? numeroLimpo : undefined;
              onConfirm(prazo, planoEnviar, numeroEnviar);
            }
          }}
        >
          <label className="block text-sm font-medium text-slate-800">
            Número do orçamento
            <input
              type="text"
              required
              maxLength={80}
              value={numeroEditado}
              disabled={busy}
              onChange={(e) => setNumeroEditado(e.target.value)}
              placeholder="Ex.: ORC-2026-0011"
              className="block w-full mt-2 rounded-lg border border-slate-300 px-3 py-2.5 text-sm font-mono text-slate-900 focus:border-teal-600 focus:outline-none"
            />
            <span className="mt-1 block text-xs font-normal text-slate-500">
              A ordem será gerada como <strong className="font-mono text-slate-700">OP-{numeroLimpo || "..."}</strong> (atualiza o número do orçamento).
            </span>
          </label>

          <label className="block text-sm font-medium text-slate-800">
            Data de entrega
            <input
              type="date"
              required
              autoFocus
              min={min}
              value={prazo}
              disabled={busy}
              onChange={(e) => setPrazo(e.target.value)}
              className="block w-full mt-2 rounded-lg border border-slate-300 px-3 py-2.5 text-sm text-slate-900 focus:border-teal-600 focus:outline-none"
            />
          </label>
          <p className="text-xs text-slate-500">
            O prazo comercial do orçamento não será alterado.
          </p>

          {reservaHabilitada && (
            <section className="border-t border-slate-200 pt-3 space-y-3">
              <h3 className="font-semibold text-sm text-slate-900">Materiais da OP</h3>
              {erro ? (
                <div className="space-y-2">
                  <p role="alert" className="text-red-700 text-sm">
                    {erro}
                  </p>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => setVersao((v) => v + 1)}
                    className="text-sm underline text-slate-700"
                  >
                    Atualizar disponibilidade
                  </button>
                </div>
              ) : !previa ? (
                <p className="text-sm text-slate-500">Consultando arranjo e estoque…</p>
              ) : semArranjo ? (
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs text-slate-700 leading-relaxed">
                  {previa.mensagem ||
                    "Orçamento sem arranjo de chapas vinculado. A OP será gerada diretamente com a lista de itens do orçamento (sem valores)."}
                </div>
              ) : (
                <>
                  {previa.chapas.map((c) => (
                    <label key={c.indice} className="block text-sm border rounded-lg p-3">
                      <span className="font-medium">
                        Chapa {c.indice + 1} · {c.material} {c.tipo_material} · {c.espessura} mm
                      </span>
                      <span className="block text-slate-600">
                        {c.largura} × {c.comprimento} mm
                      </span>
                      <select
                        aria-label={`Origem chapa ${c.indice + 1}`}
                        className="w-full border rounded p-2 mt-2"
                        value={escolhas[c.indice] || ""}
                        disabled={busy || !!c.origem_fixa}
                        onChange={(e) =>
                          setEscolhas((x) => ({ ...x, [c.indice]: e.target.value }))
                        }
                      >
                        <option value="">Selecione a origem</option>
                        {c.origem_fixa === "cliente" ? (
                          <option value="cliente">Material do cliente</option>
                        ) : (
                          <>
                            {!c.estoque_id_fixo && (
                              <option value="compra">Compra necessária</option>
                            )}
                            {c.opcoes.map((o) => (
                              <option key={o.id} value={o.id}>
                                {o.tipo_registro === "retalho" ? "Retalho" : "Chapa inteira"} ·{" "}
                                {o.quantidade} disponíveis · {o.id.slice(0, 8)}
                              </option>
                            ))}
                            {c.estoque_id_fixo && !c.opcoes.length && (
                              <option value={c.estoque_id_fixo}>Estoque indisponível</option>
                            )}
                          </>
                        )}
                      </select>
                    </label>
                  ))}
                  {!planoValido && (
                    <p className="text-sm text-amber-800">
                      Defina todas as origens e confira o saldo disponível.
                    </p>
                  )}
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => setVersao((v) => v + 1)}
                    className="text-sm underline text-slate-700"
                  >
                    Atualizar disponibilidade
                  </button>
                  <p className="text-xs text-slate-500">
                    A reserva não é baixa definitiva. As sobras só entrarão no estoque após conferência física.
                  </p>
                </>
              )}
            </section>
          )}

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              disabled={busy}
              onClick={onCancel}
              className="rounded-lg border border-slate-300 px-4 py-2 text-sm text-slate-700 hover:bg-slate-50"
            >
              Cancelar
            </button>
            <button
              type="submit"
              disabled={busy || !valido}
              className="rounded-lg bg-teal-700 hover:bg-teal-800 text-white px-4 py-2 text-sm font-medium disabled:opacity-40 cursor-pointer"
            >
              {busy ? "Gerando..." : "Aprovar e gerar OP"}
            </button>
          </div>
        </form>
      </section>
    </div>
  );
}
