"""PDFs sintéticos reais (vetores, texto e pixels); nenhum documento enviado a terceiros."""
import io
import shutil

import pytest
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from app.engenharia import pdf_leitura
from app.engenharia.pdf_contorno import previa_pdf, processar_pdf


def gerar_pdf(*tipos):
    buf = io.BytesIO()
    canvas = Canvas(buf, pagesize=(595, 842))
    for tipo in tipos:
        if tipo == "scan":
            imagem = Image.new("RGB", (1190, 1684), "white")
            draw = ImageDraw.Draw(imagem)
            try:
                fonte = ImageFont.truetype("DejaVuSans.ttf", 48)
            except OSError:
                fonte = ImageFont.load_default(size=48)
            draw.text((65, 90), "MATERIAL INOX 304", fill="black", font=fonte)
            draw.text((65, 175), "ESPESSURA 2.0 MM", fill="black", font=fonte)
            draw.text((65, 260), "SUP-L-01", fill="black", font=fonte)
            draw.line([(150,500),(700,500),(700,900)], fill="black", width=6)
            canvas.drawImage(ImageReader(imagem), 0, 0, width=595, height=842)
        elif tipo == "dobrada":
            canvas.drawString(50,750,"SUP-L-01 INOX 304")
            canvas.drawString(50,720,"DOBRA 90 R3 / ESPESSURA 2 mm")
            canvas.lines([(100,500,300,500),(300,500,300,350)])
        elif tipo == "plana":
            canvas.drawString(50,750,"MOLDURA - BLANK 200 x 200 mm")
            canvas.rect(100,450,200,200)
            canvas.rect(150,500,100,100)
        elif tipo == "texto":
            canvas.drawString(50,750,"LISTA COMERCIAL")
        canvas.showPage()
    canvas.save()
    return buf.getvalue()


def leitura(*tipos, **kw):
    return pdf_leitura.conferir_pdfs_locais([("A1","pecas.pdf",gerar_pdf(*tipos))], **kw)


def test_paginas_mistas_texto_e_vetores_nao_inferem_blank():
    r = leitura("dobrada","plana","texto","scan",usar_ocr=False)
    pages = r["arquivos"][0]["paginas"]
    assert [p["tipo"] for p in pages] == ["vetorial","vetorial","texto","raster"]
    assert "DOBRA 90 R3" in pages[0]["texto_pdf"] and "BLANK" in pages[1]["texto_pdf"]
    assert pages[-1]["status_ocr"] == "ocr_desativado"
    assert pages[-1]["texto_pdf"] == ""
    assert not r["liberado_para_orcamento"] and not r["liberado_para_fabricacao"]
    assert all("blank" not in p and "outer" not in p for p in pages)


@pytest.mark.skipif(not shutil.which("tesseract"), reason="OCR opcional não instalado")
def test_ocr_real_em_pdf_raster_sem_vetor_de_corte():
    if not pdf_leitura._idiomas_ocr()[0]:
        pytest.skip("Idioma OCR não instalado")
    try:
        dados = gerar_pdf("scan")
    except OSError:
        pytest.skip("Fonte DejaVu indisponível")
    r = pdf_leitura.conferir_pdfs_locais([("A1","scan.pdf",dados)])
    p = r["arquivos"][0]["paginas"][0]
    assert p["status_ocr"] == "ocr", p
    assert "INOX 304" in p["texto_ocr"].upper()
    assert p["texto_pdf"] == ""
    previa = previa_pdf(dados, 1)
    assert previa["paths"] == []
    with pytest.raises(ValueError):
        processar_pdf(dados,1,[],100,100,previa["sha256"],True)


def test_ocr_ausente_nao_derruba_leitura(monkeypatch):
    monkeypatch.setattr(pdf_leitura,"_idiomas_ocr",lambda:(None,None))
    r = leitura("scan","dobrada")
    assert r["arquivos"][0]["paginas"][0]["status_ocr"] == "ocr_indisponivel"
    assert r["arquivos"][0]["paginas"][1]["texto_pdf"]


def test_limites_e_arquivo_corrompido_explicitos(monkeypatch):
    monkeypatch.setattr(pdf_leitura,"MAX_PAGINAS",2)
    monkeypatch.setattr(pdf_leitura,"MAX_OCR_PAGINAS",1)
    monkeypatch.setattr(pdf_leitura,"_idiomas_ocr",lambda:("teste","eng"))
    monkeypatch.setattr(pdf_leitura,"_ocr",lambda *args:("ocr_falhou",""))
    r=pdf_leitura.conferir_pdfs_locais([("A1","ruim.pdf",b"%PDF-malformado"),("A2","lote.pdf",gerar_pdf("scan","scan","plana"))])
    ruim, lote = r["arquivos"]
    assert ruim["pendencias"] and lote["pendencias"]
    assert lote["total_paginas"]==3 and len(lote["paginas"])==2
    assert [p["status_ocr"] for p in lote["paginas"]]==["ocr_falhou","limite_ocr"]


def test_leitura_sem_chave_sem_consentimento_e_autenticada(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.agente_ia import router as modulo
    monkeypatch.setenv("AGENTE_IA_HABILITADO","true")
    monkeypatch.delenv("OPENAI_API_KEY",raising=False)
    def proibido(*args,**kwargs):
        raise AssertionError("Provedor externo não deve ser chamado.")
    monkeypatch.setattr(modulo,"extrair",proibido)
    app=FastAPI()
    app.include_router(modulo.router)
    data={"usar_ocr":"false"}
    files={"arquivos":("plana.pdf",gerar_pdf("plana"),"application/pdf")}
    with TestClient(app) as client:
        assert client.post("/conferir-pdfs",data=data,files=files).status_code in (401,403)
        app.dependency_overrides[modulo.get_current_user]=lambda:{"id":"teste"}
        r=client.post("/conferir-pdfs",data=data,files=files)
        assert r.status_code==200, r.text
        assert r.json()["arquivos"][0]["paginas"][0]["tipo"]=="vetorial"
        r=client.post("/conferir-pdfs",files={"arquivos":("plana.pdf",b"not pdf","application/pdf")})
        assert r.status_code==400
        monkeypatch.setenv("AGENTE_IA_HABILITADO","false")
        assert client.post("/conferir-pdfs",data=data,files=files).status_code==503


def _scan_rotacionado(com_tracos=False):
    """Imagem com marcador visual e ponto vetorial só preenchido, como exportações CAD."""
    imagem=Image.new("RGB",(840,595),"white")
    desenho=ImageDraw.Draw(imagem)
    desenho.rectangle((0,0,419,297),fill=(220,30,20))
    desenho.rectangle((420,298,839,594),fill=(20,60,220))
    buf=io.BytesIO()
    c=Canvas(buf,pagesize=(595,840))
    c.setPageRotation(90)
    c.drawImage(ImageReader(imagem),0,0,840,595)
    c.setFillColorRGB(0,0,0)
    c.rect(5,5,.12,.12,stroke=0,fill=1)
    if com_tracos:
        c.line(10,10,100,100)
    c.showPage();c.save()
    return buf.getvalue()


def test_scan_rotacionado_com_marca_preenchida_nao_e_misto():
    dados=_scan_rotacionado()
    r=pdf_leitura.conferir_pdfs_locais([("A1","scan.pdf",dados)],usar_ocr=False)
    p=r["arquivos"][0]["paginas"][0]
    assert p["tipo"]=="raster" and p["rotacao_pagina"]==90
    with pytest.raises(ValueError,match="sem traços vetoriais"):
        previa_pdf(dados,1)
    misto=pdf_leitura.conferir_pdfs_locais([("A1","misto.pdf",_scan_rotacionado(True))],usar_ocr=False)
    assert misto["arquivos"][0]["paginas"][0]["tipo"]=="misto"


def test_regiao_rotacionada_corresponde_a_previa(monkeypatch):
    import base64,hashlib
    dados=_scan_rotacionado()
    sha=hashlib.sha256(dados).hexdigest()
    monkeypatch.setattr(pdf_leitura,"_idiomas_ocr",lambda:(None,None))
    previa=pdf_leitura.conferir_pdf_regiao(dados,sha,1)
    a=Image.open(io.BytesIO(base64.b64decode(previa["imagem_png"]))).convert("RGB")
    assert previa["regiao"] is None and "texto_ocr" not in previa
    for x,y in [(0.2,0.2),(.8,.8),(.2,.8),(.8,.2)]:
        reg=[x-.05,y-.05,x+.05,y+.05]
        rec=pdf_leitura.conferir_pdf_regiao(dados,sha,1,reg)
        b=Image.open(io.BytesIO(base64.b64decode(rec["imagem_png"]))).convert("RGB")
        cor_a=a.getpixel((int(x*a.width),int(y*a.height)))
        cor_b=b.getpixel((b.width//2,b.height//2))
        assert max(abs(c-d) for c,d in zip(cor_a,cor_b))<12
        assert rec["status_ocr"]=="ocr_indisponivel" and rec["regiao"]==reg
        assert rec["somente_conferencia"] and not rec["liberado_para_fabricacao"]


@pytest.mark.parametrize("regiao", [[.9,.1,.1,.9],[0,0,.001,1],[0,True,1,1],[0,0,1.1,1],[0,0,float("nan"),1],{"x":1},[0,1,2]])
def test_regiao_invalida_rejeitada(regiao):
    import hashlib
    dados=gerar_pdf("plana")
    with pytest.raises(ValueError,match="região|Região"):
        pdf_leitura.conferir_pdf_regiao(dados,hashlib.sha256(dados).hexdigest(),1,regiao)


def test_regiao_ocr_sem_provedor_valida_arquivo_e_modo(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.agente_ia import router as modulo
    import hashlib,json
    dados=gerar_pdf("scan")
    sha=hashlib.sha256(dados).hexdigest()
    monkeypatch.setenv("AGENTE_IA_HABILITADO","true")
    monkeypatch.delenv("OPENAI_API_KEY",raising=False)
    monkeypatch.setattr(pdf_leitura,"_idiomas_ocr",lambda:("teste","eng"))
    chamadas=[]
    def ocr(binario,idioma,img,psm):
        chamadas.append(psm)
        return "ocr","CODIGO TESTE"
    monkeypatch.setattr(pdf_leitura,"_ocr",ocr)
    app=FastAPI();app.include_router(modulo.router)
    files={"arquivo":("scan.pdf",dados,"application/pdf")}
    form=dict(sha256=sha,pagina="1",regiao=json.dumps([.01,.01,.9,.4]),modo="codigo")
    with TestClient(app) as client:
        assert client.post("/conferir-pdf-regiao",data=form,files=files).status_code in (401,403)
        app.dependency_overrides[modulo.get_current_user]=lambda:{"id":"teste"}
        r=client.post("/conferir-pdf-regiao",data=form,files=files)
        assert r.status_code==200,r.text
        assert chamadas==[8] and r.json()["texto_ocr"]=="CODIGO TESTE"
        assert r.json()["sha256"]==sha and not r.json()["liberado_para_orcamento"]
        assert client.post("/conferir-pdf-regiao",data={**form,"sha256":"0"*64},files=files).status_code==422
        assert client.post("/conferir-pdf-regiao",data={**form,"pagina":"2"},files=files).status_code==422
        assert client.post("/conferir-pdf-regiao",data={**form,"regiao":"[]"},files=files).status_code==422
        monkeypatch.setenv("AGENTE_IA_HABILITADO","false")
        assert client.post("/conferir-pdf-regiao",data=form,files=files).status_code==503


@pytest.mark.skipif(not shutil.which("tesseract"), reason="OCR opcional não instalado")
def test_ocr_real_regiao_de_scan():
    import hashlib
    if not pdf_leitura._idiomas_ocr()[0]:
        pytest.skip("Idioma OCR indisponível")
    dados=gerar_pdf("scan")
    r=pdf_leitura.conferir_pdf_regiao(dados,hashlib.sha256(dados).hexdigest(),1,[.02,.03,.90,.10],modo="linha")
    assert r["status_ocr"]=="ocr" and "INOX 304" in r["texto_ocr"].upper(),r.get("texto_ocr")


def test_localizar_tesseract_fallback_windows(monkeypatch, tmp_path):
    tess_dir = tmp_path / "Tesseract-OCR"
    tess_dir.mkdir()
    exe = tess_dir / "tesseract.exe"
    exe.write_bytes(b"")
    monkeypatch.setattr(pdf_leitura.shutil, "which", lambda _name: None)
    monkeypatch.setattr(pdf_leitura.os, "name", "nt")
    monkeypatch.setenv("ProgramFiles", str(tmp_path))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    assert pdf_leitura._localizar_tesseract() == str(exe)
