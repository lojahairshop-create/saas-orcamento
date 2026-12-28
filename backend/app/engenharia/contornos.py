"""Fechamento e normalização de contornos vetoriais, compartilhado por DXF/PDF."""
import math
from pydantic import BaseModel, ConfigDict, Field
from app.calculo.true_shape.models import CanonicalPartGeometry
from shapely.geometry import Polygon
from shapely.ops import polygonize_full
from shapely.affinity import translate
from app.engenharia.contorno_cotas import ContornoPorCotas, gerar_contorno_cotas, conferir_aneis_cotas, TOLERANCIA_MM


def fechar_contorno(linhas, tolerancia):
    if not linhas:
        raise ValueError("Nenhum segmento vetorial selecionado.")
    polys, cuts, dangles, invalid = polygonize_full(linhas)
    if not cuts.is_empty or not dangles.is_empty or not invalid.is_empty:
        raise ValueError("Contornos abertos, duplicados ou inválidos.")
    faces = list(polys.geoms)
    if not faces:
        raise ValueError("Nenhum contorno fechado.")
    # polygonize devolve também as faces internas; compare cascas sólidas.
    shells = [Polygon(p.exterior) for p in faces]
    roots = [i for i, p in enumerate(shells)
             if not any(j != i and q.contains(p) for j, q in enumerate(shells))]
    if len(roots) != 1:
        raise ValueError("Selecione uma peça com um único contorno externo.")
    geom = faces[roots[0]]
    # Ilhas dentro de miolos, interseções e ambiguidades não são reparadas.
    if len(faces) != 1 + len(geom.interiors) or not geom.is_valid or geom.area <= 0:
        raise ValueError("Topologia interna ambígua.")
    x, y, _, _ = geom.bounds
    geom = translate(geom, -x, -y)
    w, h = geom.bounds[2:]
    return dict(outer=list(geom.exterior.coords), holes=[list(r.coords) for r in geom.interiors],
                largura=w, comprimento=h, area_liquida_mm2=geom.area,
                perimetro=geom.length, num_entradas=1+len(geom.interiors),
                tolerancia_mm=tolerancia, unidades="mm", geometria="contorno_aproximado")


class ContornoInput(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    id: str = Field(min_length=1,max_length=100)
    outer: list[tuple[float,float]] = Field(min_length=3,max_length=3000)
    holes: list[list[tuple[float,float]]] = Field(default_factory=list,max_length=30)
    quantidade: int = Field(default=1,ge=1,le=60)
    cotas_confirmadas: ContornoPorCotas | None = None


def validar_rotacoes(rotacoes):
    if rotacoes is not None and (not rotacoes or any(not math.isfinite(a) or not 0<=a<360 for a in rotacoes)):
        raise ValueError('Informe ângulos permitidos de 0 a menos de 360 graus.')


def construir_partes(itens, tolerancia, *, gap=None):
    """Mesmo contrato geométrico para arranjo e revisão comercial."""
    if not itens or sum(p.quantidade for p in itens)>60 or len({p.id for p in itens})!=len(itens):
        raise ValueError('Limite de 60 peças e códigos únicos.')
    if sum(p.quantidade*(len(p.outer)+sum(map(len,p.holes))) for p in itens)>25000:
        raise ValueError('Contornos excedem o limite de 25.000 vértices expandidos desta prévia.')
    partes=[]
    for p in itens:
        if any(len(h)<3 or len(h)>3000 for h in p.holes):
            raise ValueError('Contorno interno inválido.')
        if any(not math.isfinite(v) or abs(v)>1000000 for ring in [p.outer,*p.holes] for xy in ring for v in xy):
            raise ValueError('Coordenadas inválidas.')
        outer, holes = p.outer, p.holes
        metadados = {}
        tol = tolerancia
        if p.cotas_confirmadas is not None:
            if gap is not None and gap < 2*TOLERANCIA_MM:
                raise ValueError('Contornos por cotas exigem folga geométrica de pelo menos 0,10 mm.')
            esperado = gerar_contorno_cotas(p.cotas_confirmadas)
            conferir_aneis_cotas(outer, holes, esperado)
            outer, holes = esperado['outer'], esperado['holes']
            metadados = {'origem_contorno': esperado['origem'], 'cotas_confirmadas': esperado['cotas_confirmadas']}
            tol = max(tolerancia, TOLERANCIA_MM)
        geom=Polygon(outer,holes)
        if geom.is_empty or not geom.is_valid or geom.area<=0:
            raise ValueError('Geometria inválida: '+p.id)
        for i in range(p.quantidade):
            partes.append(CanonicalPartGeometry(id=f'{p.id}_{i}',outer=outer,holes=holes,
                bounds=geom.bounds,area=geom.area,geometry_tolerance=tol,
                source_metadata={'codigo':p.id,'instancia':i,**metadados}))
    return partes
