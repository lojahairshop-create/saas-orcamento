"""Fechamento e normalização de contornos vetoriais, compartilhado por DXF/PDF."""
from shapely.geometry import Polygon
from shapely.ops import polygonize_full
from shapely.affinity import translate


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
