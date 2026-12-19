"""Extração vetorial calibrada de um blank em PDF, sem inferir corte a partir de pixels."""
import base64
import hashlib
import io
import math
import threading
from contextlib import contextmanager

import pdfplumber
from shapely.geometry import LineString
from app.engenharia.contornos import fechar_contorno

MAX_PDF = 8 * 1024 * 1024
MAX_PAGINAS = 30
MAX_OBJETOS = 2500
MAX_COMANDOS = 15000
MAX_VERTICES = 3000
TOLERANCIA = 0.05
TOLERANCIA_COTAS = 0.15
# PDFium não permite chamadas simultâneas em threads dentro do mesmo processo.
_pdf_lock = threading.Lock()


@contextmanager
def _pagina(dados, numero):
    if not dados.startswith(b'%PDF-') or len(dados) > MAX_PDF:
        raise ValueError("PDF inválido ou acima de 8 MiB.")
    with _pdf_lock:
        try:
            doc = pdfplumber.open(io.BytesIO(dados))
        except Exception as exc:
            raise ValueError("PDF ilegível ou protegido.") from exc
        with doc:
            if not 1 <= len(doc.pages) <= MAX_PAGINAS or not 1 <= numero <= len(doc.pages):
                raise ValueError("Página inválida ou PDF acima de 30 páginas.")
            p = doc.pages[numero-1]
            if not all(math.isfinite(v) for v in p.bbox) or not 0 < min(p.width,p.height) <= max(p.width,p.height) <= 10000:
                raise ValueError("Dimensões de página inválidas.")
            # Layouts rotacionados/cropbox deslocado exigem reexportação; evita
            # divergência entre a imagem de seleção e as coordenadas de vetores.
            if p.rotation != 0 and p.images and not any(
                o.get("stroke") and o.get("path") for o in p.lines + p.rects + p.curves
            ):
                raise ValueError("PDF em imagem, sem traços vetoriais de corte. Use a conferência de PDF no agente ou solicite DXF/PDF vetorial.")
            if p.rotation != 0 or tuple(p.bbox) != tuple(p.cropbox) or tuple(p.bbox[:2]) != (0,0):
                raise ValueError("Reexporte a página sem rotação, recorte ou origem deslocada.")
            yield p, len(doc.pages)


def _paths(p):
    objetos = p.lines + p.rects + p.curves
    if len(objetos) > MAX_OBJETOS or sum(len(o.get('path') or []) for o in objetos) > MAX_COMANDOS:
        raise ValueError("Página muito complexa. Exporte somente a vista planificada.")
    paths = {}
    for i, obj in enumerate(objetos, 1):
        raw = obj.get('path') or []
        # Traços interrompidos (ex. eixo ou linha oculta) e objetos só preenchidos
        # não são disponibilizados como cortes nesta fase.
        dash = obj.get('dash')
        if not obj.get('stroke') or (dash and dash[0]) or not raw:
            continue
        comandos = []
        for cmd,*pts in raw:
            if cmd not in ('m','l','c','h') or len(pts) != {'m':1,'l':1,'c':3,'h':0}[cmd]:
                comandos=[]
                break
            if any(not all(math.isfinite(v) and abs(v)<=100000 for v in xy) for xy in pts):
                comandos=[]
                break
            comandos.append((cmd,*[(float(x),float(y)) for x,y in pts]))
        if comandos and comandos[0][0]=='m':
            paths[str(i)] = comandos
    return paths


def _svg_path(comandos):
    return ' '.join(cmd.upper().replace('H','Z')+' '+ ' '.join(f'{x:.8f} {y:.8f}' for x,y in pts)
                    for cmd,*pts in comandos).strip()


def previa_pdf(dados, pagina):
    with _pagina(dados,pagina) as (p,total):
        paths = _paths(p)
        resolucao = 72*min(1600/p.width,1600/p.height)
        img = p.to_image(resolution=resolucao, antialias=True).original
        out=io.BytesIO()
        img.save(out,format='PNG')
        vetores=[]
        for id,path in paths.items():
            pts=_limites(path)
            if not pts: continue
            bounds=[min(x for x,y in pts),min(y for x,y in pts),
                    max(x for x,y in pts),max(y for x,y in pts)]
            vetores.append(dict(id=id,d=_svg_path(path),bounds=bounds))
        return dict(pagina=pagina,paginas=total,largura_pt=p.width,altura_pt=p.height,
                    sha256=hashlib.sha256(dados).hexdigest(),
                    imagem_png=base64.b64encode(out.getvalue()).decode('ascii'),
                    paths=vetores)


def _mid(a,b):
    return ((a[0]+b[0])/2,(a[1]+b[1])/2)


def _dist_seg(p,a,b):
    dx,dy=b[0]-a[0],b[1]-a[1]
    norm=dx*dx+dy*dy
    t=max(0.,min(1.,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/norm)) if norm else 0.
    return math.hypot(p[0]-a[0]-t*dx,p[1]-a[1]-t*dy)


def _cubic(a,b,c,d,tol,out,depth=0):
    # Pela propriedade do fecho convexo da Bézier, ambos os pontos de
    # controle próximos da corda limitam seu desvio transversal.
    if max(_dist_seg(b,a,d),_dist_seg(c,a,d))<=tol:
        out.append(d)
        if len(out)>MAX_VERTICES:
            raise ValueError("Curva acima do limite de vértices.")
        return
    if depth>=20:
        raise ValueError("Curva não pôde ser aproximada na tolerância.")
    ab,bc,cd=_mid(a,b),_mid(b,c),_mid(c,d)
    abc,bcd=_mid(ab,bc),_mid(bc,cd)
    meio=_mid(abc,bcd)
    _cubic(a,ab,abc,meio,tol,out,depth+1)
    _cubic(meio,bcd,cd,d,tol,out,depth+1)


def _subpaths(cmds,tol):
    """Subpaths não são unidos artificialmente; só 'h' fecha uma linha."""
    result=[]
    atual=[]
    for cmd,*pts in cmds:
        if cmd=='m':
            if atual: result.append(atual)
            atual=[pts[0]]
        elif not atual:
            raise ValueError("Caminho vetorial inválido.")
        elif cmd=='l':
            atual.append(pts[0])
        elif cmd=='c':
            _cubic(atual[-1],*pts,tol,atual)
        elif cmd=='h':
            if atual[-1]!=atual[0]: atual.append(atual[0])
    if atual: result.append(atual)
    return result


def _limites(cmds):
    # Extremos exatos de cada Bézier cúbica (raízes da derivada por eixo).
    points=[]
    cur=None
    first=None
    for cmd,*pts in cmds:
        if cmd=='m':
            cur=first=pts[0]
            points.append(cur)
        elif cur is None:
            raise ValueError("Caminho vetorial inválido.")
        elif cmd=='l':
            cur=pts[0]
            points.append(cur)
        elif cmd=='h':
            cur=first
        elif cmd=='c':
            a,b,c,d=cur,*pts
            points.append(d)
            for axis in (0,1):
                v0,v1,v2,v3=(p[axis] for p in (a,b,c,d))
                qa=-v0+3*v1-3*v2+v3
                qb=2*(v0-2*v1+v2)
                qc=v1-v0
                roots=[]
                if abs(qa)<1e-10:
                    if abs(qb)>1e-10: roots=[-qc/qb]
                else:
                    disc=qb*qb-4*qa*qc
                    if disc>=0:
                        roots=[(-qb+math.sqrt(disc))/(2*qa),(-qb-math.sqrt(disc))/(2*qa)]
                for t in roots:
                    if 0<t<1:
                        points.append(tuple((1-t)**3*a[j]+3*(1-t)**2*t*b[j]+3*(1-t)*t*t*c[j]+t**3*d[j] for j in (0,1)))
            cur=d
    return points


def processar_pdf(dados,pagina,selecionados,largura_mm,comprimento_mm,sha256,confirmar_blank):
    if not confirmar_blank:
        raise ValueError("Confirme que selecionou somente a vista planificada de corte.")
    if hashlib.sha256(dados).hexdigest()!=sha256:
        raise ValueError("O PDF mudou. Reabra a prévia antes de confirmar.")
    if not selecionados or len(selecionados)>MAX_OBJETOS or len(set(selecionados))!=len(selecionados):
        raise ValueError("Selecione os traços de corte, sem repetir seleção.")
    if not all(math.isfinite(v) and 0<v<=20000 for v in (largura_mm,comprimento_mm)):
        raise ValueError("Informe as duas cotas externas reais em milímetros.")
    with _pagina(dados,pagina) as (p,_):
        paths=_paths(p)
        if any(id not in paths for id in selecionados):
            raise ValueError("Seleção não corresponde à página.")
        escolhidos=[paths[id] for id in selecionados]
        ext=[xy for cmds in escolhidos for xy in _limites(cmds)]
        xmin,ymin=min(x for x,y in ext),min(y for x,y in ext)
        xmax,ymax=max(x for x,y in ext),max(y for x,y in ext)
        if min(xmax-xmin,ymax-ymin)<=1e-8:
            raise ValueError("Seleção sem área.")
        escala=largura_mm/(xmax-xmin)
        divergencia=abs((ymax-ymin)*escala-comprimento_mm)
        if divergencia>TOLERANCIA_COTAS:
            raise ValueError(f"Cotas incompatíveis com escala uniforme (diferença de {divergencia:.3f} mm). Confira a vista e as duas dimensões externas.")
        linhas=[]
        n=0
        for cmds in escolhidos:
            for pts in _subpaths(cmds,TOLERANCIA/escala):
                # PDF tem Y descendente; CAD cartesiano tem Y ascendente.
                coords=[(round((x-xmin)*escala,6),round((ymax-y)*escala,6)) for x,y in pts]
                n+=len(coords)
                if n>MAX_VERTICES:
                    raise ValueError("Contorno excede 3.000 vértices.")
                if len(coords)<2:
                    raise ValueError("Segmento degenerado.")
                ln=LineString(coords)
                if ln.is_empty or ln.length<=0 or not ln.is_simple:
                    raise ValueError("Segmento inválido ou auto-intersectante.")
                linhas.append(ln)
        geom=fechar_contorno(linhas,TOLERANCIA)
        if abs(geom['largura']-largura_mm)>TOLERANCIA_COTAS+TOLERANCIA or abs(geom['comprimento']-comprimento_mm)>TOLERANCIA_COTAS+TOLERANCIA:
            raise ValueError("Dimensões finais não correspondem às cotas confirmadas.")
        return {**geom, 'origem':'pdf_vetorial_calibrado','pagina':pagina,
                'escala_mm_por_pt':escala,'divergencia_cotas_mm':divergencia,
                'cotas_confirmadas_mm':[largura_mm,comprimento_mm],
                'arquivo_sha256':sha256}
