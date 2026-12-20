"""Conferência local de PDFs: inventário por página e texto auxiliar, nunca geometria de corte."""
import base64
import hashlib
import io
import math
import os
import shutil
import subprocess
import threading

import pdfplumber
from PIL import Image, ImageOps

from .pdf_contorno import _pdf_lock

MAX_PAGINAS = 30
MAX_TEXTO = 4000
MAX_OCR_PAGINAS = 6
MAX_OCR_PIXELS_LADO = 2600
_OCR_TIMEOUT = 8
MAX_PREVIEW_LADO = 1500
MAX_RENDER_REGIAO_LADO = 4200
MAX_RECORTE_LADO = 2600
# Uma conferência por processo: OCR e renderização não disputam CPU sem limite.
_leitura_lock = threading.Lock()


def _localizar_tesseract():
    binario = shutil.which("tesseract")
    if binario:
        return binario
    if os.name == "nt":
        candidatos = [
            os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Tesseract-OCR", "tesseract.exe"),
            os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Tesseract-OCR", "tesseract.exe"),
        ]
        for caminho in candidatos:
            if caminho and os.path.isfile(caminho):
                return caminho
    return None


def _env_tesseract():
    env = {**os.environ, "OMP_THREAD_LIMIT": "1"}
    if os.name == "nt" and not env.get("TESSDATA_PREFIX"):
        tess_local = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Tesseract-OCR", "tessdata")
        if os.path.isdir(tess_local) and os.path.isfile(os.path.join(tess_local, "por.traineddata")):
            env["TESSDATA_PREFIX"] = tess_local
    return env


def _idiomas_ocr():
    binario = _localizar_tesseract()
    if not binario:
        return None, None
    try:
        proc = subprocess.run([binario, "--list-langs"], capture_output=True, check=True, timeout=3, env=_env_tesseract())
        langs = proc.stdout.decode("utf-8", errors="replace").splitlines()
        idioma = "por+eng" if "por" in langs and "eng" in langs else "por" if "por" in langs else "eng" if "eng" in langs else None
        return (binario, idioma) if idioma else (None, None)
    except (OSError, subprocess.SubprocessError):
        return None, None


def _ocr(binario, idioma, imagem, psm=11):
    try:
        proc = subprocess.run(
            [binario, "stdin", "stdout", "-l", idioma, "--psm", str(psm)],
            input=imagem, capture_output=True, check=True, timeout=_OCR_TIMEOUT,
            env=_env_tesseract(),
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
            arquivo = dict(arquivo_id=aid, nome=nome, sha256=hashlib.sha256(dados).hexdigest(), total_paginas=None, paginas=[], pendencias=[])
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
                            objetos = p.lines + p.rects + p.curves
                            # Exportadores de CAD em imagem podem inserir um pequeno
                            # retângulo só preenchido: não significa contorno de corte.
                            tracos = any(o.get("stroke") and o.get("path") for o in objetos)
                            vetores = tracos if raster else bool(objetos)
                            info["tipo"] = ("misto" if tracos else "raster") if raster else "vetorial" if vetores else "texto" if texto else "vazio"
                            info["rotacao_pagina"] = int(p.rotation)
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


def _validar_regiao(regiao):
    if regiao is None:
        return
    if (not isinstance(regiao, (list, tuple)) or len(regiao) != 4
        or any(type(v) not in (float, int) or not math.isfinite(v) or not 0 <= v <= 1 for v in regiao)):
        raise ValueError("Região inválida; selecione uma área dentro da página.")
    x0, y0, x1, y1 = regiao
    if x1 - x0 < .005 or y1 - y0 < .005:
        raise ValueError("Selecione uma região maior e com cantos em ordem.")


def conferir_pdf_regiao(dados, sha256, pagina, regiao=None, *, modo="texto"):
    """Renderiza a página ou uma região normalizada na orientação visual original.

    OCR regional nunca vira contorno nem especificação confirmada. Recebe os
    mesmos bytes do inventário, evitando aplicar coordenadas em PDF trocado.
    """
    if hashlib.sha256(dados).hexdigest() != sha256:
        raise ValueError("O arquivo mudou; faça nova conferência dos PDFs.")
    _validar_regiao(regiao)
    if modo not in ("texto", "linha", "codigo"):
        raise ValueError("Modo de leitura inválido.")
    if not _leitura_lock.acquire(blocking=False):
        raise ValueError("Outra conferência local está em andamento; tente novamente.")
    try:
        try:
            with _pdf_lock, pdfplumber.open(io.BytesIO(dados)) as doc:
                if not 1 <= pagina <= min(MAX_PAGINAS, len(doc.pages)):
                    raise ValueError("Página fora dos limites da conferência.")
                p = doc.pages[pagina - 1]
                if not all(math.isfinite(v) for v in (p.width, p.height)) or not 0 < min(p.width, p.height) <= max(p.width, p.height) <= 10000:
                    raise ValueError("Dimensões de página inválidas.")
                lado = MAX_RENDER_REGIAO_LADO if regiao is not None else MAX_PREVIEW_LADO
                dpi = min(360, 72 * lado / max(p.width, p.height))
                img = p.to_image(resolution=dpi, antialias=True).original.convert("RGB")
                p.close()
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError("Não foi possível renderizar a página deste PDF.") from exc
        if regiao is not None:
            x0, y0, x1, y1 = regiao
            w, h = img.size
            box = (math.floor(x0*w), math.floor(y0*h), math.ceil(x1*w), math.ceil(y1*h))
            if min(box[2]-box[0], box[3]-box[1]) < 12:
                raise ValueError("Região muito pequena para leitura nesta resolução.")
            img = img.crop(box)
            # Ampliação é exclusivamente visual: não acrescenta detalhe ao original.
            fator = min(3., MAX_RECORTE_LADO / max(img.size))
            if fator != 1.:
                img = img.resize(tuple(max(1, round(v*fator)) for v in img.size), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        ret = dict(pagina=pagina, sha256=sha256, regiao=regiao, largura_px=img.width, altura_px=img.height,
                   imagem_png=base64.b64encode(buf.getvalue()).decode("ascii"), somente_conferencia=True,
                   liberado_para_orcamento=False, liberado_para_fabricacao=False)
        if regiao is not None:
            binario, idioma = _idiomas_ocr()
            if binario:
                ocr_img = ImageOps.expand(ImageOps.autocontrast(img.convert("L")), border=16, fill=255)
                ocr_buf = io.BytesIO()
                ocr_img.save(ocr_buf, format="PNG")
                status, texto = _ocr(binario, idioma, ocr_buf.getvalue(), psm={"texto": 11, "linha": 7, "codigo": 8}[modo])
            else:
                status, texto = "ocr_indisponivel", ""
            ret.update(idioma_ocr=idioma, status_ocr=status, texto_ocr=_resumir(texto)[0],
                       texto_ocr_limitado=_resumir(texto)[1])
        return ret
    finally:
        _leitura_lock.release()
