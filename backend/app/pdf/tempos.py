"""Consolidação dos tempos de fabricação por item e por processo para o relatório."""

from __future__ import annotations

from typing import Any, Dict, List


_ORDEM_PRIORITARIA = [
    "CORTE LASER",
    "SET-UP",
    "SERRA",
    "DOBRA",
    "CALANDRAGEM",
    "USINAGEM INTERNA",
    "CALDEIRARIA",
    "SOLDA TIG",
    "SOLDA MIG/MAG",
    "SOLDA",
    "MONTAGEM",
    "ACABAMENTO",
    "PREPARAÇÃO E INSPEÇÃO",
    "EMBALAGEM",
    "SERVIÇOS TERCEIRIZADOS",
]


def _normalizar_processo(nome: str) -> str:
    limpo = " ".join(str(nome or "").strip().upper().split())
    if limpo == "USINAGEM":
        return "USINAGEM INTERNA"
    return limpo


def _get(obj: Any, attr: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(attr, default)
    return getattr(obj, attr, default)


def formatar_duracao_hm(minutos: float) -> str:
    """Formata minutos totais em string legível (ex: 125.0 -> '2h 05min')."""
    total = max(0.0, float(minutos or 0.0))
    total_int = int(round(total))
    horas = total_int // 60
    mins = total_int % 60
    if horas > 0:
        return f"{horas}h {mins:02d}min"
    return f"{mins}min"


def montar_resumo_tempos_fabricacao(orcamento: Any) -> Dict[str, Any]:
    """Extrai matriz de tempos unitários e totais (min) por item e por processo.

    Convenção do CalculoEngine:
    - item.tempo_corte_laser já é o tempo total do lote em minutos.
    - cada item.operacoes[i].tempo_min é o tempo unitário (por peça) em minutos;
      no caso de SET-UP vindo do agente IA, tempo_min já foi dividido pela quantidade
      de modo que tempo_min * quantidade == tempo total do lote.
    """
    itens = _get(orcamento, "itens", []) or []
    processos_encontrados: List[str] = []
    linhas: List[Dict[str, Any]] = []

    for idx, item in enumerate(itens, start=1):
        qtd = max(1, int(_get(item, "quantidade", 1) or 1))
        descricao = str(_get(item, "descricao", "") or "")
        meta = _get(item, "source_metadata", None) or {}
        codigo = str(meta.get("codigo") or "").strip() if isinstance(meta, dict) else ""
        if not codigo and " - " in descricao:
            codigo = descricao.split(" - ", 1)[0].strip()

        tempos_item: Dict[str, Dict[str, float]] = {}

        laser_total = float(_get(item, "tempo_corte_laser", 0.0) or 0.0)
        if laser_total > 0:
            tempos_item["CORTE LASER"] = {
                "unitario_min": laser_total / qtd,
                "total_min": laser_total,
            }
            if "CORTE LASER" not in processos_encontrados:
                processos_encontrados.append("CORTE LASER")

        for op in (_get(item, "operacoes", []) or []):
            nome = _normalizar_processo(_get(op, "nome", ""))
            unit_min = float(_get(op, "tempo_min", 0.0) or 0.0)
            if not nome or unit_min <= 0:
                continue
            lote_min = unit_min * qtd
            if nome in tempos_item:
                tempos_item[nome]["unitario_min"] += unit_min
                tempos_item[nome]["total_min"] += lote_min
            else:
                tempos_item[nome] = {
                    "unitario_min": unit_min,
                    "total_min": lote_min,
                }
            if nome not in processos_encontrados:
                processos_encontrados.append(nome)

        unit_item_total = sum(v["unitario_min"] for v in tempos_item.values())
        lote_item_total = sum(v["total_min"] for v in tempos_item.values())

        linhas.append({
            "indice": idx,
            "codigo": codigo or "—",
            "descricao": descricao,
            "quantidade": qtd,
            "tempos": tempos_item,
            "total_unitario_min": unit_item_total,
            "total_lote_min": lote_item_total,
        })

    # Ordena colunas pela sequência industrial natural, mantendo extras em ordem alfabética
    rank = {nome: i for i, nome in enumerate(_ORDEM_PRIORITARIA)}
    colunas = sorted(
        processos_encontrados,
        key=lambda p: (rank.get(p, len(_ORDEM_PRIORITARIA)), p),
    )

    totais_por_processo: Dict[str, Dict[str, Any]] = {}
    for proc in colunas:
        soma = sum(l["tempos"].get(proc, {}).get("total_min", 0.0) for l in linhas)
        totais_por_processo[proc] = {
            "total_min": soma,
            "horas_fmt": formatar_duracao_hm(soma),
        }

    tempo_geral_min = sum(v["total_min"] for v in totais_por_processo.values())
    total_quantidade = sum(l["quantidade"] for l in linhas)

    return {
        "colunas": colunas,
        "linhas": linhas,
        "totais_por_processo": totais_por_processo,
        "total_quantidade": total_quantidade,
        "tempo_geral_min": tempo_geral_min,
        "tempo_geral_fmt": formatar_duracao_hm(tempo_geral_min),
    }
