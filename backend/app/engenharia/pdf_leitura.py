"""Conferência local de PDFs: inventário por página e texto auxiliar, nunca geometria de corte."""
import io
import math
import os
import shutil
import subprocess
import threading

import pdfplumber

from .pdf_contorno import _pdf_lock

MAX_PAGINAS = 30
MAX_TEXTO = 4000
MAX_OCR_PAGINAS = 6
MAX_OCR_PIXELS_LADO = 2600
_OCR_TIMEOUT = 8
# Uma conferência por processo: OCR e renderização não disputam CPU sem limite.
_leitura_lock = threading.Lock()


def _idiomas_ocr():
    binario = shutil.which("tesseract")
    if not binario:
        return None, None
    try:
        proc = subprocess.run([binario, "--list-langs"], capture_output=True, check=True, timeout=3)
        langs = proc.stdout.decode("utf-8", errors="replace").splitlines()
        idioma = "por+eng" if "por" in langs and "eng" in langs else "por" if "por" in langs else "eng" if "eng" in langs else None
        return (binario, idioma) if idioma else (None, None)
    except (OSError, subprocess.SubprocessError):
        return None, None


def _ocr(binario, idioma, imagem):
    try:
        proc = subprocess.run(
            [binario, "stdin", "stdout", "-l", idioma, "--psm", "11"],
            input=imagem, capture_output=True, check=True, timeout=_OCR_TIMEOUT,
            env={**os.environ, "OMP_THREAD_LIMIT": "1"},
        )
        texto = proc.stdout.decode("utf-8", errors="replace").strip()
        return ("ocr", texto) if texto else ("ocr_sem_texto", "")
    except (OSError, subprocess.SubprocessError):
        return "ocr_falhou", ""


def _resumir(texto):
    return texto[:MAX_TEXTO], len(texto) > MAX_TEXTO


def conferir_pdfs_locais(documentos, *, usar_ocr=True):
    """Somente evidência visual/textual; nenhum valor comercial ou geométrico inferido.

    Erros por arquivo/página são devolvidos explicitamente. Limites se aplicam ao
    lote inteiro; páginas além do limite não são apresentadas como analisadas.
    """
    if not _leitura_lock.acquire(blocking=False):
        raise ValueError("Outra conferência local está em andamento; tente novamente.")
    try:
        binario, idioma = _idiomas_ocr() if usar_ocr else (None, None)
        restante = MAX_PAGINAS
        ocr_restante = MAX_OCR_PAGINAS
        arquivos = []
        for aid, nome, dados in documentos:
            arquivo = dict(arquivo_id=aid, nome=nome, total_paginas=None, paginas=[], pendencias=[])
            arquivos.append(arquivo)
            try:
                # PDFium não é thread-safe; compartilha o lock da prévia de contornos.
                with _pdf_lock, pdfplumber.open(io.BytesIO(dados)) as doc:
                    total = len(doc.pages)
                    arquivo["total_paginas"] = total
                    if not total:
                        arquivo["pendencias"].append("PDF sem páginas.")
                    if total > restante:
                        arquivo["pendencias"].append(f"Limite de {MAX_PAGINAS} páginas por lote: {total-restante} página(s) não examinada(s).")
                    paginas = doc.pages[:restante]
                    restante -= len(paginas)
                    imagens_ocr = []
                    for p in paginas:
                        info = dict(pagina=p.page_number, tipo="indefinido", texto_pdf="", texto_ocr="",
                                    texto_pdf_limitado=False, texto_ocr_limitado=False, status_ocr="nao_necessario")
                        arquivo["paginas"].append(info)
                        try:
                            if not all(math.isfinite(v) for v in (p.width, p.height)) or not 0 < min(p.width, p.height) <= max(p.width, p.height) <= 10000:
                                raise ValueError("Página fora dos limites.")
                            texto = (p.extract_text() or "").strip()
                            info["texto_pdf"], info["texto_pdf_limitado"] = _resumir(texto)
                            raster = bool(p.images)
                            vetores = bool(p.lines or p.rects or p.curves)
                            info["tipo"] = ("misto" if vetores else "raster") if raster else "vetorial" if vetores else "texto" if texto else "vazio"
                            # Mesmo com texto pesquisável, um carimbo ou vista pode
                            # estar em pixels. OCR separado não substitui texto PDF.
                            precisa_ocr = raster or (vetores and not texto)
                            if precisa_ocr and usar_ocr:
                                if not binario:
                                    info["status_ocr"] = "ocr_indisponivel"
                                elif ocr_restante <= 0:
                                    info["status_ocr"] = "limite_ocr"
                                else:
                                    ocr_restante -= 1
                                    dpi = min(300, 72 * MAX_OCR_PIXELS_LADO / max(p.width, p.height))
                                    img = p.to_image(resolution=dpi, antialias=True).original
                                    buf = io.BytesIO()
                                    img.save(buf, format="PNG")
                                    imagens_ocr.append((info, buf.getvalue()))
                            elif precisa_ocr:
                                info["status_ocr"] = "ocr_desativado"
                        except Exception:
                            info["tipo"] = "ilegivel"
                            info["status_ocr"] = "pagina_ilegivel"
                        finally:
                            p.close()
                # OCR fora do lock do PDF: não atrasa conversões vetoriais.
                for info, imagem in imagens_ocr:
                    info["status_ocr"], texto = _ocr(binario, idioma, imagem)
                    info["texto_ocr"], info["texto_ocr_limitado"] = _resumir(texto)
            except Exception:
                arquivo["pendencias"].append("PDF ilegível, protegido ou malformado; reexporte o documento.")
        return dict(arquivos=arquivos, idioma_ocr=idioma, somente_conferencia=True,
                    liberado_para_orcamento=False, liberado_para_fabricacao=False)
    finally:
        _leitura_lock.release()
