"use client";

import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import type { Orcamento } from "@/types";

type Props = {
  id: string;
  numero: string;
  status: string;
  versao?: string;
  disabled?: boolean;
  onSalvo: (orcamento: Orcamento) => void;
  onPendenteChange: (pendente: boolean) => void;
};

export default function NumeroOrcamento({ id, numero, status, versao, disabled = false, onSalvo, onPendenteChange }: Props) {
  const [texto, setTexto] = useState(numero);
  const [base, setBase] = useState({ numero, status, versao });
  const [carregando, setCarregando] = useState(!versao && status === "rascunho");
  const [salvando, setSalvando] = useState(false);
  const [erro, setErro] = useState("");
  const [aviso, setAviso] = useState("");
  const lock = useRef(false);
  const callback = useRef(onPendenteChange);
  callback.current = onPendenteChange;

  useEffect(() => {
    let ativo = true;
    setTexto(numero);
    setBase({ numero, status, versao });
    setErro("");
    if (versao || status !== "rascunho") { setCarregando(false); return; }
    setCarregando(true);
    api.getOrcamento(id).then((atual) => {
      if (!ativo) return;
      setBase({ numero: atual.numero, status: atual.status, versao: atual.updated_at });
      setTexto(atual.numero);
    }).catch(() => { if (ativo) setErro("Não foi possível carregar a versão. Atualize a página antes de alterar o número."); })
      .finally(() => { if (ativo) setCarregando(false); });
    return () => { ativo = false; };
  }, [id, numero, status, versao]);

  const alterado = texto.trim() !== base.numero;
  const editavel = base.status === "rascunho";
  useEffect(() => {
    callback.current(editavel && (alterado || carregando || salvando));
  }, [editavel, alterado, carregando, salvando]);
  useEffect(() => () => callback.current(false), []);

  async function salvar() {
    if (lock.current || !editavel || !alterado) return;
    const novoNumero = texto.trim();
    if (!novoNumero || novoNumero.length > 80 || /[\u0000-\u001f\u007f]/.test(novoNumero)) {
      setErro("Informe um número de orçamento válido, com até 80 caracteres.");
      return;
    }
    if (!base.versao) { setErro("Atualize a página antes de salvar o número."); return; }
    lock.current = true;
    setSalvando(true); setErro(""); setAviso("");
    try {
      const salvo = await api.updateOrcamento(id, { numero: novoNumero, versao: base.versao });
      setTexto(salvo.numero);
      setBase({ numero: salvo.numero, status: salvo.status, versao: salvo.updated_at });
      onSalvo(salvo);
      setAviso("Número salvo.");
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível salvar o número.");
    } finally { lock.current = false; setSalvando(false); }
  }

  return (
    <div className="space-y-1.5">
      <div className="flex flex-wrap items-end gap-2">
        <label className="block text-xs font-semibold text-slate-700">
          Número do orçamento
          <input
            type="text" value={texto} maxLength={80}
            onChange={(e) => { setTexto(e.target.value); setErro(""); setAviso(""); }}
            placeholder="Ex.: 1234/26"
            readOnly={!editavel}
            disabled={disabled || carregando || salvando}
            className="mt-1 block w-44 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm font-medium text-slate-900 disabled:opacity-60"
          />
        </label>
        {editavel && <button type="button" onClick={salvar}
          disabled={disabled || carregando || salvando || !alterado}
          className="rounded-lg border border-teal-700 bg-teal-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-teal-800 disabled:opacity-40 disabled:cursor-default">
          {salvando ? "Salvando..." : "Salvar número"}
        </button>}
      </div>
      <div aria-live="polite" className="text-xs">
        {erro ? <p role="alert" className="text-red-700">{erro}</p>
          : aviso ? <p className="text-teal-700">{aviso}</p>
          : editavel && alterado ? <p className="text-amber-800">Salve o número para abrir o PDF.</p>
          : !editavel ? <p className="text-slate-500">Número definido antes da aprovação.</p> : null}
      </div>
    </div>
  );
}
