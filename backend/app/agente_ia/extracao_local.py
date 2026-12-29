"""Extração local automática de PDFs (texto + OCR + miniatura) para montagem imediata de orçamento."""

from __future__ import annotations

import base64
import hashlib
import io
import math
import re
from pathlib import PurePath
from typing import Any, Dict, List, Optional, Tuple

import pdfplumber

from app.engenharia.pdf_contorno import _pdf_lock
from app.engenharia.pdf_leitura import conferir_pdfs_locais


_RE_CODIGO_ROTULO = re.compile(
    r"(?:C[ÓO]D(?:IGO)?\.?|DESENHO\s*N[º°o.]?|PART\s*(?:NO|NUMBER)|N[º°o.]\s*DESENHO|PE[ÇC]A\s*N[º°o.]?)"
    r"(?!\w)\s*[:\-]?\s*([A-Z0-9][A-Z0-9._\-\/]{2,35})",
    re.IGNORECASE,
)

_RE_DESCRICAO_ROTULO = re.compile(
    r"(?:DESCRI[ÇC][ÃA]O|DENOMINA[ÇC][ÃA]O|T[ÍI]TULO|NOME\s*DA\s*PE[ÇC]A)"
    r"\s*[:\-]?\s*([^\n\r|]{3,90})",
    re.IGNORECASE,
)

_RE_CLIENTE_ROTULO = re.compile(
    r"(?:CLIENTE|CUSTOMER|EMPRESA)\s*[:\-]?\s*([^\n\r|]{3,80})",
    re.IGNORECASE,
)

_RE_ESPESSURA_EXPLICITA = re.compile(
    r"(?:ESP(?:ESSURA)?\.?|CHAPA|THK|THICKNESS|\bE\s*=|\bT\s*=)"
    r"\s*[:=]?\s*(\d{1,2}(?:[.,]\d{1,2})?)\s*(?:MM\b)?",
    re.IGNORECASE,
)

_FRACOES_POLEGADA_MM: List[Tuple[re.Pattern, float]] = [
    (re.compile(r"\b1\s*/\s*16\s*(?:\"|''|POL)", re.IGNORECASE), 1.59),
    (re.compile(r"\b1\s*/\s*8\s*(?:\"|''|POL)", re.IGNORECASE), 3.18),
    (re.compile(r"\b3\s*/\s*16\s*(?:\"|''|POL)", re.IGNORECASE), 4.75),
    (re.compile(r"\b1\s*/\s*4\s*(?:\"|''|POL)", re.IGNORECASE), 6.35),
    (re.compile(r"\b5\s*/\s*16\s*(?:\"|''|POL)", re.IGNORECASE), 7.94),
    (re.compile(r"\b3\s*/\s*8\s*(?:\"|''|POL)", re.IGNORECASE), 9.53),
    (re.compile(r"\b1\s*/\s*2\s*(?:\"|''|POL)", re.IGNORECASE), 12.70),
    (re.compile(r"(?:#|MSG\s*|BITOLA\s*)20\b", re.IGNORECASE), 1.00),
    (re.compile(r"(?:#|MSG\s*|BITOLA\s*)18\b", re.IGNORECASE), 1.20),
    (re.compile(r"(?:#|MSG\s*|BITOLA\s*)16\b", re.IGNORECASE), 1.50),
    (re.compile(r"(?:#|MSG\s*|BITOLA\s*)14\b", re.IGNORECASE), 2.00),
    (re.compile(r"(?:#|MSG\s*|BITOLA\s*)12\b", re.IGNORECASE), 2.65),
    (re.compile(r"(?:#|MSG\s*|BITOLA\s*)11\b", re.IGNORECASE), 3.00),
]

_RE_CHAPA_TRES_DIM = re.compile(
    r"(?:CHAPA|CH\.?|BLANK|BARRA\s+CHATA)[^\n\r0-9]{0,20}"
    r"(\d{1,2}(?:[.,]\d{1,2})?)\s*(?:MM)?\s*[xX×]\s*(\d{2,4}(?:[.,]\d{1,2})?)\s*[xX×]\s*(\d{2,4}(?:[.,]\d{1,2})?)",
    re.IGNORECASE,
)

_RE_LARG_COMP_ROTULOS = (
    re.compile(r"LARG(?:URA)?\.?\s*[:=]?\s*(\d{2,4}(?:[.,]\d{1,2})?)", re.IGNORECASE),
    re.compile(r"COMP(?:RIMENTO)?\.?\s*[:=]?\s*(\d{2,4}(?:[.,]\d{1,2})?)", re.IGNORECASE),
)

_RE_DISCO_DIAMETRO = re.compile(
    r"(?:DISCO|FLANGE|BLANK)\s*[Ø⌀]?\s*(\d{2,4}(?:[.,]\d{1,2})?)\s*(?:MM)?",
    re.IGNORECASE,
)

_RE_DIM_PAR_PRIORITARIO = re.compile(
    r"(?:BLANK|DESENV(?:OLVIMENTO)?|CORTE|DIMENS[ÕO]ES|MEDIDA[S]?|CHAPA)"
    r"[^\n\r0-9]{0,25}(\d{2,4}(?:[.,]\d{1,2})?)\s*[xX×]\s*(\d{2,4}(?:[.,]\d{1,2})?)",
    re.IGNORECASE,
)

_RE_DIM_PAR_GERAL = re.compile(
    r"\b(\d{2,4}(?:[.,]\d{1,2})?)\s*[xX×]\s*(\d{2,4}(?:[.,]\d{1,2})?)\b"
)

_FORMATOS_PAPEL = {(210.0, 297.0), (297.0, 420.0), (420.0, 594.0), (594.0, 841.0), (841.0, 1189.0)}

_RE_NUMERO_COTA = re.compile(r"(?<![A-Z0-9./\-])(\d{2,4}(?:[.,]\d{1,2})?)(?![0-9/])")


def _parse_float(txt: str) -> Optional[float]:
    try:
        val = float(txt.strip().replace(",", "."))
        return val if math.isfinite(val) and val > 0 else None
    except (ValueError, AttributeError):
        return None


def _render_miniatura_png(dados: bytes, max_lado: int = 900) -> Optional[str]:
    """Renderiza miniatura leve da página 1 do PDF para conferência visual imediata."""
    try:
        with _pdf_lock, pdfplumber.open(io.BytesIO(dados)) as doc:
            if not doc.pages:
                return None
            p = doc.pages[0]
            try:
                if not (0 < min(p.width, p.height) <= max(p.width, p.height) <= 10000):
                    return None
                dpi = max(72, min(180, int(72 * max_lado / max(p.width, p.height))))
                img = p.to_image(resolution=dpi, antialias=True).original.convert("RGB")
                buf = io.BytesIO()
                img.save(buf, format="PNG", optimize=True)
                return base64.b64encode(buf.getvalue()).decode("ascii")
            finally:
                p.close()
    except Exception:
        return None


def _extrair_codigo_e_descricao(nome_arquivo: str, texto: str) -> Tuple[str, str, Optional[str]]:
    stem = PurePath(nome_arquivo).stem.strip()
    codigo = stem or "ITEM-1"
    for m_cod in _RE_CODIGO_ROTULO.finditer(texto):
        candidato = m_cod.group(1).strip(" .:-_")
        # Um nome numérico do arquivo é evidência mais forte que palavras do
        # carimbo reconhecidas pelo OCR depois de "CÓDIGO" (ex.: GRAVAR).
        if stem.isdecimal() and not any(c.isdigit() for c in candidato):
            continue
        if len(candidato) >= 3 and candidato.upper() not in {"DESENHO", "CODIGO", "PECA", "ITEM", "DATA", "ESCALA", "MATERIAL", "QTD", "REVISAO"}:
            codigo = candidato
            break

    descricao = f"Peça {codigo}"
    for m_desc in _RE_DESCRICAO_ROTULO.finditer(texto):
        cand_desc = " ".join(m_desc.group(1).strip(" .:-_").split())
        if cand_desc.upper() in {"DATA", "DESENHISTA", "DATA DESENHISTA", "APROVADO", "DO MATERIAL", "MATERIAL", "QTD", "REVISÃO", "REVISAO", "REV"}:
            continue
        if len(cand_desc) >= 3:
            descricao = cand_desc[:120]
            break

    cliente = None
    m_cli = _RE_CLIENTE_ROTULO.search(texto)
    if m_cli:
        cand_cli = " ".join(m_cli.group(1).strip(" .:-_").split())
        if len(cand_cli) >= 3:
            cliente = cand_cli[:120]

    return codigo, descricao, cliente


def _casar_material(texto: str, materiais: List[Dict[str, Any]]) -> Tuple[Optional[Dict[str, Any]], bool]:
    """Tenta localizar o material do desenho no catálogo cadastrado. Retorna (row, confirmado_no_texto)."""
    up = texto.upper()
    regras = [
        (["316L", "316", "AISI 316", "INOX 316"], "INOX", "316"),
        (["304L", "304", "AISI 304", "INOX 304"], "INOX", "304"),
        (["430", "AISI 430", "INOX 430"], "INOX", "430"),
        (["INOX", "INOXIDAVEL", "INOXIDÁVEL"], "INOX", ""),
        (["5052", "6061", "6063", "1100", "ALUMINIO", "ALUMÍNIO"], "ALUM", ""),
        (["1045", "SAE 1045"], "CARBONO", "1045"),
        (["A36", "ASTM A36", "A-36"], "CARBONO", "36"),
        (["1020", "SAE 1020", "1010", "SAE 1010", "AÇO CARBONO", "ACO CARBONO", "CHAPA PRETA", "CHAPA FINA"], "CARBONO", ""),
        (["GALVANIZAD"], "CARBONO", "GALV"),
    ]
    for termos, cat_alvo, sub_alvo in regras:
        if any(t in up for t in termos):
            if sub_alvo:
                exatos = [
                    m for m in materiais
                    if cat_alvo in str(m.get("nome", "")).upper()
                    and sub_alvo in f"{m.get('nome', '')} {m.get('tipo', '')}".upper()
                ]
                if exatos:
                    return exatos[0], True
            por_cat = [m for m in materiais if cat_alvo in str(m.get("nome", "")).upper()]
            if por_cat:
                return por_cat[0], True

    # Fallback: primeiro AÇO CARBONO ou primeiro material do catálogo
    padrao_carb = [m for m in materiais if "CARBONO" in str(m.get("nome", "")).upper()]
    if padrao_carb:
        return padrao_carb[0], False
    return (materiais[0], False) if materiais else (None, False)


def _extrair_espessura(texto: str, nome_material: str, laser_rows: List[Dict[str, Any]]) -> Tuple[float, bool]:
    esp_detectada: Optional[float] = None
    m_tripla = _RE_CHAPA_TRES_DIM.search(texto)
    if m_tripla:
        v_esp = _parse_float(m_tripla.group(1))
        if v_esp is not None and 0.3 <= v_esp <= 38.0:
            esp_detectada = v_esp

    if esp_detectada is None:
        for m in _RE_ESPESSURA_EXPLICITA.finditer(texto):
            val = _parse_float(m.group(1))
            if val is not None and 0.3 <= val <= 50.0:
                esp_detectada = val
                break

    if esp_detectada is None:
        for regex, mm in _FRACOES_POLEGADA_MM:
            if regex.search(texto):
                esp_detectada = mm
                break

    esp_catalogo = sorted({
        float(r["espessura"])
        for r in laser_rows
        if str(r.get("material", "")).strip().upper() == str(nome_material or "").strip().upper()
        and float(r.get("avanco", 0) or 0) > 0
    })

    if esp_detectada is not None:
        if esp_catalogo:
            mais_proxima = min(esp_catalogo, key=lambda e: abs(e - esp_detectada))
            if abs(mais_proxima - esp_detectada) <= 0.08:
                return mais_proxima, True
        return round(esp_detectada, 2), True

    if 2.0 in esp_catalogo:
        return 2.0, False
    return (esp_catalogo[0] if esp_catalogo else 2.0), False


def _extrair_dimensoes_e_cotas(texto: str, codigo: str) -> Tuple[Optional[float], Optional[float], List[float]]:
    # 1) Padrão industrial brasileiro "CHAPA 3,0 x 150 x 350" (espessura x largura x comprimento)
    m_tripla = _RE_CHAPA_TRES_DIM.search(texto)
    if m_tripla:
        e_val = _parse_float(m_tripla.group(1))
        a, b = _parse_float(m_tripla.group(2)), _parse_float(m_tripla.group(3))
        if e_val and a and b and e_val <= 38.0 and 15.0 <= a <= 12000.0 and 15.0 <= b <= 12000.0:
            return round(a, 2), round(b, 2), []

    # 2) Rótulos separados LARGURA: ... COMPRIMENTO: ...
    m_l = _RE_LARG_COMP_ROTULOS[0].search(texto)
    m_c = _RE_LARG_COMP_ROTULOS[1].search(texto)
    if m_l and m_c:
        a, b = _parse_float(m_l.group(1)), _parse_float(m_c.group(1))
        if a and b and 10.0 <= a <= 12000.0 and 10.0 <= b <= 12000.0:
            return round(a, 2), round(b, 2), []

    # 3) Pares explícitos "200 x 350" (ignorando formatos de folha A4/A3/A2/A1/A0)
    for rx in (_RE_DIM_PAR_PRIORITARIO, _RE_DIM_PAR_GERAL):
        for m in rx.finditer(texto):
            a, b = _parse_float(m.group(1)), _parse_float(m.group(2))
            if a and b and 15.0 <= a <= 12000.0 and 15.0 <= b <= 12000.0:
                par = (round(min(a, b), 2), round(max(a, b), 2))
                if par in _FORMATOS_PAPEL:
                    continue
                return round(a, 2), round(b, 2), []

    # 4) Disco / Flange circular explícito ("DISCO Ø 250")
    m_disco = _RE_DISCO_DIAMETRO.search(texto)
    if m_disco:
        d = _parse_float(m_disco.group(1))
        if d and 15.0 <= d <= 6000.0:
            return round(d, 2), round(d, 2), []

    # Coleta cotas numéricas candidatas do texto para seleção em 1 clique
    candidatas: List[float] = []
    anos_e_normas = {1010.0, 1020.0, 1045.0, 2024.0, 2025.0, 2026.0, 2027.0, 304.0, 316.0, 430.0, 5052.0, 6061.0}
    for m in _RE_NUMERO_COTA.finditer(texto):
        raw = m.group(1)
        if raw in codigo:
            continue
        val = _parse_float(raw)
        if val is None or not (15.0 <= val <= 6000.0):
            continue
        if val in anos_e_normas:
            continue
        val_r = round(val, 2)
        if val_r not in candidatas:
            candidatas.append(val_r)
        if len(candidatas) >= 10:
            break
    return None, None, candidatas


def _sugerir_operacoes_locais(texto: str, custos_rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    up = texto.upper()
    cadastradas = {str(r.get("operacao", "")).strip().upper(): float(r.get("custo_hora", 0) or 0) for r in custos_rows}
    sugeridas: List[Dict[str, Any]] = []

    def _add_se_existe(candidatas_nomes: List[str], tempo_padrao: float, motivo: str):
        for nome in candidatas_nomes:
            if nome in cadastradas and all(s["nome"] != nome for s in sugeridas):
                sugeridas.append({
                    "nome": nome,
                    "tempo_min": tempo_padrao,
                    "custo_hora": cadastradas[nome],
                    "motivo": motivo,
                })
                return

    if any(k in up for k in ("DOBRA", "DOBRAR", "DOBRAD", "LINHA DE DOBRA")):
        _add_se_existe(["DOBRA"], 3.0, "Termo de dobra identificado no desenho")
    if "TIG" in up:
        _add_se_existe(["SOLDA TIG", "SOLDA"], 10.0, "Indicação de solda TIG no desenho")
    elif any(k in up for k in ("SOLDA", "SOLDAR", "SOLDAD", "MIG", "MAG", "CORDÃO")):
        _add_se_existe(["SOLDA MIG/MAG", "SOLDA", "SOLDA TIG"], 10.0, "Indicação de soldagem no desenho")
    if any(k in up for k in ("ROSCA", "ROSCAD", "USINAR", "USINAGEM", "ESCAREAR", "TORNEAR", "FRESAR")):
        _add_se_existe(["USINAGEM INTERNA"], 5.0, "Indicação de rosca/usinagem no desenho")
    if any(k in up for k in ("CALANDR",)):
        _add_se_existe(["CALANDRAGEM", "CALDEIRARIA"], 8.0, "Indicação de calandragem no desenho")
    if any(k in up for k in ("SERRA", "TUBO", "BARRA", "CANTONEIRA", "PERFIL")):
        _add_se_existe(["SERRA"], 4.0, "Indicação de corte em serra / perfil no desenho")
    if any(k in up for k in ("ESCOVAD", "POLID", "REBARB", "ACABAMENTO", "PASSIVA", "DECAPA")):
        _add_se_existe(["ACABAMENTO"], 5.0, "Indicação de acabamento superficial no desenho")
    if any(k in up for k in ("MONTAGEM", "MONTAR", "CONJUNTO")):
        _add_se_existe(["MONTAGEM"], 10.0, "Indicação de montagem/conjunto no desenho")
    if "EMBALA" in up:
        _add_se_existe(["EMBALAGEM"], 3.0, "Indicação de embalagem no desenho")

    return sugeridas


def _extrair_quantidade_solicitacao(solicitacao: str, codigo: str, nome_arquivo: str) -> Tuple[int, str]:
    if not solicitacao or not solicitacao.strip():
        return 1, "padrao"
    stem = PurePath(nome_arquivo).stem
    for linha in solicitacao.splitlines():
        up_l = linha.upper()
        if (codigo and codigo.upper() in up_l) or (stem and stem.upper() in up_l):
            # Procura padrões como "10 pçs", "qtd: 10", "10x", "- 10 un"
            m = re.search(
                r"(?:QTD\.?\s*[:=]?\s*(\d{1,4})|\b(\d{1,4})\s*(?:X|UN(?:ID)?\.?|P[ÇC]S?\.?|PE[ÇC]AS?)\b|[:\-;]\s*(\d{1,4})\s*$)",
                up_l,
            )
            if m:
                val = next((g for g in m.groups() if g), None)
                if val and 1 <= int(val) <= 5000:
                    return int(val), "solicitacao"
    return 1, "padrao"


def extrair_orcamento_local(
    documentos: List[Tuple[str, str, bytes]],
    catalogo: Dict[str, List[Dict[str, Any]]],
    solicitacao: str = "",
) -> Dict[str, Any]:
    """Lê todos os PDFs localmente (pdfplumber + OCR + miniatura) e monta rascunho editável."""
    leitura = conferir_pdfs_locais(documentos, usar_ocr=True)
    mapa_bytes = {aid: dados for aid, _, dados in documentos}

    materiais = catalogo.get("materiais") or []
    chapas = catalogo.get("chapas") or []
    laser_rows = catalogo.get("laser") or []
    custos_rows = catalogo.get("custos") or []

    # Escolhe chapa padrão preferencial (1200x3000 ou 1200x2400 ou primeira)
    chapa_padrao = None
    for pref in ((1200.0, 3000.0), (1200.0, 2400.0)):
        encontrada = next(
            (c for c in chapas if float(c.get("largura", 0)) == pref[0] and float(c.get("comprimento", 0)) == pref[1]),
            None,
        )
        if encontrada:
            chapa_padrao = encontrada
            break
    if chapa_padrao is None and chapas:
        chapa_padrao = chapas[0]

    itens_extraidos: List[Dict[str, Any]] = []
    cliente_sugerido: Optional[str] = None

    for arq in leitura.get("arquivos", []):
        aid = arq["arquivo_id"]
        nome = arq["nome"]
        paginas = arq.get("paginas") or []
        textos = []
        tipos_pag = []
        for p in paginas:
            tipos_pag.append(p.get("tipo", "indefinido"))
            if p.get("texto_pdf"):
                textos.append(p["texto_pdf"])
            if p.get("texto_ocr"):
                textos.append(p["texto_ocr"])
        texto_completo = "\n".join(textos).strip()

        codigo, descricao, cli = _extrair_codigo_e_descricao(nome, texto_completo)
        if cli and not cliente_sugerido:
            cliente_sugerido = cli

        qtd, origem_qtd = _extrair_quantidade_solicitacao(solicitacao, codigo, nome)
        mat_row, mat_confirmado = _casar_material(texto_completo, materiais)
        nome_mat = str(mat_row.get("nome", "AÇO CARBONO")) if mat_row else "AÇO CARBONO"
        esp_mm, esp_confirmada = _extrair_espessura(texto_completo, nome_mat, laser_rows)
        larg_mm, comp_mm, cotas_candidatas = _extrair_dimensoes_e_cotas(texto_completo, codigo)
        ops_sugeridas = _sugerir_operacoes_locais(texto_completo, custos_rows)
        miniatura = _render_miniatura_png(mapa_bytes[aid]) if aid in mapa_bytes else None

        avisos: List[str] = list(arq.get("pendencias") or [])
        if not mat_confirmado:
            avisos.append("Material pré-selecionado automaticamente — confira no desenho.")
        if not esp_confirmada:
            avisos.append("Espessura padrão sugerida — confira a espessura em mm no desenho.")
        if larg_mm is None or comp_mm is None:
            avisos.append("Informe ou clique nas cotas lidas para preencher Largura × Comprimento (mm).")

        itens_extraidos.append({
            "arquivo_id": aid,
            "arquivo": nome,
            "sha256": arq.get("sha256") or hashlib.sha256(mapa_bytes[aid]).hexdigest(),
            "total_paginas": arq.get("total_paginas"),
            "tipo_pagina": tipos_pag[0] if tipos_pag else "indefinido",
            "codigo": codigo,
            "descricao": descricao,
            "quantidade": qtd,
            "origem_quantidade": origem_qtd,
            "material_id": str(mat_row["id"]) if mat_row else "",
            "material_nome": nome_mat,
            "material_tipo": str(mat_row.get("tipo", "")) if mat_row else "",
            "material_confirmado_texto": mat_confirmado,
            "espessura_mm": esp_mm,
            "espessura_confirmada_texto": esp_confirmada,
            "largura_mm": larg_mm,
            "comprimento_mm": comp_mm,
            "cotas_candidatas_mm": cotas_candidatas,
            "chapa_id": str(chapa_padrao["id"]) if chapa_padrao else "",
            "setup_min": 15.0,
            "operacoes": ops_sugeridas,
            "texto_resumo": texto_completo[:1200],
            "miniatura_png": miniatura,
            "avisos": avisos,
        })

    return {
        "modo": "local_automatico",
        "idioma_ocr": leitura.get("idioma_ocr"),
        "cliente_sugerido": cliente_sugerido,
        "itens": itens_extraidos,
        "catalogo": catalogo,
    }


def enriquecer_extracao_com_ia(
    base_local: Dict[str, Any],
    extracao_ia: Any,
    catalogo: Dict[str, List[Dict[str, Any]]],
    tabela_dobra: Any = None,
) -> Dict[str, Any]:
    """Combina miniaturas locais com a leitura visual completa da IA (OpenAI Vision)."""
    from .regras import avaliar_blank, norm

    materiais = catalogo.get("materiais") or []
    laser_rows = catalogo.get("laser") or []
    custos_rows = catalogo.get("custos") or []
    cadastradas = {
        str(r.get("operacao", "")).strip().upper(): float(r.get("custo_hora", 0) or 0)
        for r in custos_rows
    }

    pedidos_por_cod = {
        norm(p.codigo): p
        for p in (getattr(extracao_ia, "pedidos", None) or [])
        if norm(getattr(p, "codigo", ""))
    }
    desenhos_por_aid = {}
    for d in (getattr(extracao_ia, "desenhos", None) or []):
        desenhos_por_aid.setdefault(d.arquivo_id, []).append(d)

    novos_itens: List[Dict[str, Any]] = []
    for item_loc in base_local.get("itens", []):
        aid = item_loc["arquivo_id"]
        lista_d = desenhos_por_aid.get(aid) or [None]
        for idx_d, d in enumerate(lista_d):
            if d is None:
                novos_itens.append(item_loc)
                continue

            cod = (d.codigo or "").strip() or (
                f"{item_loc['codigo']}-{idx_d + 1}" if len(lista_d) > 1 else item_loc["codigo"]
            )
            desc = (d.descricao or "").strip() or item_loc["descricao"]
            ped = pedidos_por_cod.get(norm(cod))
            qtd = (
                int(ped.quantidade)
                if (ped and getattr(ped, "quantidade", None) and ped.quantidade > 0)
                else item_loc["quantidade"]
            )

            # Material
            if d.material and d.material.strip():
                mat_row, mat_conf = _casar_material(d.material, materiais)
            else:
                mat_row = next(
                    (m for m in materiais if str(m["id"]) == item_loc["material_id"]),
                    materiais[0] if materiais else None,
                )
                mat_conf = item_loc["material_confirmado_texto"]
            nome_mat = str(mat_row.get("nome", "AÇO CARBONO")) if mat_row else "AÇO CARBONO"

            # Espessura
            if d.espessura_mm and d.espessura_mm > 0:
                esp_catalogo = sorted({
                    float(r["espessura"])
                    for r in laser_rows
                    if str(r.get("material", "")).strip().upper() == nome_mat.upper()
                    and float(r.get("avanco", 0) or 0) > 0
                })
                esp_mm = float(d.espessura_mm)
                if esp_catalogo:
                    prox = min(esp_catalogo, key=lambda e: abs(e - esp_mm))
                    if abs(prox - esp_mm) <= 0.08:
                        esp_mm = prox
                esp_conf = True
            else:
                esp_mm = item_loc["espessura_mm"]
                esp_conf = item_loc["espessura_confirmada_texto"]

            # Dimensões (prioriza blank planificado -> blank explícito -> dimensões gerais do desenho -> local)
            larg_mm: Optional[float] = None
            comp_mm: Optional[float] = None
            avisos = []

            if d.geometria is not None:
                blank_res = avaliar_blank(
                    d.geometria,
                    esp_mm,
                    tabela_dobra=tabela_dobra,
                    material=d.material,
                )
                if (
                    blank_res.get("status") == "conferir"
                    and blank_res.get("largura_mm")
                    and blank_res.get("comprimento_mm")
                ):
                    larg_mm = round(float(blank_res["largura_mm"]), 2)
                    comp_mm = round(float(blank_res["comprimento_mm"]), 2)

            if (larg_mm is None or comp_mm is None) and d.largura_mm and d.comprimento_mm:
                if d.largura_mm > 0 and d.comprimento_mm > 0:
                    larg_mm = round(float(d.largura_mm), 2)
                    comp_mm = round(float(d.comprimento_mm), 2)
                    if getattr(d.geometria, "tipo", None) == "dobrada":
                        avisos.append(
                            "Peça dobrada: dimensões gerais extraídas pela IA — confira o desenvolvimento do blank."
                        )

            if larg_mm is None or comp_mm is None:
                larg_mm = item_loc["largura_mm"]
                comp_mm = item_loc["comprimento_mm"]

            # Roteiro sugerido pela IA mapeado para o cadastro custos_operacao
            ops_ia: List[Dict[str, Any]] = []
            for rop in (d.roteiro or []):
                raw_op = " ".join(str(rop.nome or "").strip().upper().split())
                if not raw_op or raw_op in {"CORTE LASER", "SET-UP", "SETUP"}:
                    continue
                if raw_op == "USINAGEM":
                    raw_op = "USINAGEM INTERNA"
                alvo_op = raw_op if raw_op in cadastradas else None
                if alvo_op is None:
                    if "TIG" in raw_op:
                        alvo_op = next((x for x in ("SOLDA TIG", "SOLDA") if x in cadastradas), None)
                    elif "SOLDA" in raw_op or "MIG" in raw_op or "MAG" in raw_op:
                        alvo_op = next((x for x in ("SOLDA MIG/MAG", "SOLDA", "SOLDA TIG") if x in cadastradas), None)
                    elif "DOBRA" in raw_op:
                        alvo_op = "DOBRA" if "DOBRA" in cadastradas else None
                    elif "SERRA" in raw_op:
                        alvo_op = "SERRA" if "SERRA" in cadastradas else None
                    elif "USINA" in raw_op or "ROSCA" in raw_op or "FUR" in raw_op:
                        alvo_op = "USINAGEM INTERNA" if "USINAGEM INTERNA" in cadastradas else None
                    elif "ACABA" in raw_op or "ESCOV" in raw_op or "POLI" in raw_op or "REBARB" in raw_op:
                        alvo_op = "ACABAMENTO" if "ACABAMENTO" in cadastradas else None
                    elif "INSPE" in raw_op or "PREP" in raw_op:
                        alvo_op = "PREPARAÇÃO E INSPEÇÃO" if "PREPARAÇÃO E INSPEÇÃO" in cadastradas else None
                    elif "EMBAL" in raw_op:
                        alvo_op = "EMBALAGEM" if "EMBALAGEM" in cadastradas else None
                    elif "MONTA" in raw_op:
                        alvo_op = "MONTAGEM" if "MONTAGEM" in cadastradas else None
                    elif "CALAND" in raw_op:
                        alvo_op = next((x for x in ("CALANDRAGEM", "CALDEIRARIA") if x in cadastradas), None)
                if alvo_op and all(x["nome"] != alvo_op for x in ops_ia):
                    t_min = float(rop.tempo_min) if (rop.tempo_min and rop.tempo_min > 0) else 5.0
                    if rop.base == "lote" and qtd > 1:
                        t_min = round(t_min / qtd, 2)
                    ops_ia.append({
                        "nome": alvo_op,
                        "tempo_min": t_min,
                        "custo_hora": cadastradas[alvo_op],
                        "motivo": rop.justificativa or rop.evidencia,
                    })

            if not ops_ia:
                ops_ia = item_loc["operacoes"]

            avisos.extend(d.observacoes or [])

            novos_itens.append({
                **item_loc,
                "codigo": cod,
                "descricao": desc[:150],
                "quantidade": qtd,
                "material_id": str(mat_row["id"]) if mat_row else item_loc["material_id"],
                "material_nome": nome_mat,
                "material_tipo": str(mat_row.get("tipo", "")) if mat_row else "",
                "material_confirmado_texto": mat_conf,
                "espessura_mm": esp_mm,
                "espessura_confirmada_texto": esp_conf,
                "largura_mm": larg_mm,
                "comprimento_mm": comp_mm,
                "operacoes": ops_ia,
                "texto_resumo": (d.evidencia or item_loc["texto_resumo"])[:1200],
                "avisos": avisos,
            })

    return {
        **base_local,
        "modo": "openai_vision",
        "itens": novos_itens,
    }
