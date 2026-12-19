"""Reconstrução explícita de blanks por cotas, nunca por estimativa de pixels."""
import math
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from shapely.affinity import rotate, translate
from shapely.geometry import Polygon

TOLERANCIA_MM = .05
# Margem geométrica para aproximações de ambos os contornos, não regra de fabricação.
SEPARACAO_MM = 2 * TOLERANCIA_MM
Dimensao = Annotated[float, Field(ge=.01, le=20000)]
Raio = Annotated[float, Field(ge=0, le=20000)]
Coordenada = Annotated[float, Field(ge=0, le=20000)]
Angulo = Annotated[float, Field(ge=0, lt=360)]


class Estrito(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False, str_strip_whitespace=True)


class Centro(Estrito):
    x_mm: Coordenada
    y_mm: Coordenada


class Circular(Centro):
    tipo: Literal['circulo']
    diametro_mm: Dimensao


class Retangular(Centro):
    tipo: Literal['retangulo']
    largura_mm: Dimensao
    altura_mm: Dimensao
    raio_mm: Raio
    angulo_graus: Angulo

    @model_validator(mode='after')
    def conferir_raio(self):
        if 2 * self.raio_mm > min(self.largura_mm, self.altura_mm):
            raise ValueError('Raio do recorte excede suas dimensões.')
        return self


class Oblongo(Centro):
    tipo: Literal['oblongo']
    comprimento_total_mm: Dimensao
    largura_mm: Dimensao
    angulo_graus: Angulo

    @model_validator(mode='after')
    def conferir_comprimento(self):
        if self.comprimento_total_mm <= self.largura_mm:
            raise ValueError('O comprimento total do oblongo deve superar a largura.')
        return self


Recorte = Annotated[Circular | Retangular | Oblongo, Field(discriminator='tipo')]


class ContornoPorCotas(Estrito):
    referencia: str = Field(min_length=1, max_length=120)
    evidencia: str = Field(min_length=1, max_length=500)
    confirmar_blank: Literal[True]
    confirmar_recortes: Literal[True]
    largura_mm: Dimensao
    comprimento_mm: Dimensao
    # Ordem cartesiana: inferior esquerdo, inferior direito, superior direito,
    # superior esquerdo. Zero é explícito; não se presume um canto reto.
    raios_cantos_mm: tuple[Raio, Raio, Raio, Raio]
    recortes: list[Recorte] = Field(max_length=30)

    @model_validator(mode='after')
    def conferir_cantos(self):
        a, b, c, d = self.raios_cantos_mm
        w, h = self.largura_mm, self.comprimento_mm
        if a+b > w or c+d > w or a+d > h or b+c > h:
            raise ValueError('Os raios adjacentes excedem os lados do blank.')
        return self


def _arco(cx, cy, r, inicio, fim):
    if r == 0:
        return [(cx, cy)]
    # Arcos inscritos: flecha máxima <= TOLERANCIA_MM.
    passo = 2 * math.acos(max(-1., 1 - TOLERANCIA_MM/r))
    n = max(2, math.ceil(math.radians(fim-inicio)/passo))
    pontos = []
    for i in range(n+1):
        a = math.radians(inicio+(fim-inicio)*i/n)
        pontos.append((cx+r*math.cos(a), cy+r*math.sin(a)))
    return pontos


def _anel(pontos):
    resultado = []
    for x, y in pontos:
        p = (round(x, 9), round(y, 9))
        if not resultado or resultado[-1] != p:
            resultado.append(p)
    if resultado[0] == resultado[-1]:
        resultado.pop()
    return resultado


def _retangulo(w, h, raios):
    a, b, c, d = raios
    return _anel(_arco(a, a, a, 180, 270)
                 + _arco(w-b, b, b, 270, 360)
                 + _arco(w-c, h-c, c, 0, 90)
                 + _arco(d, h-d, d, 90, 180))


def _recorte(r):
    if isinstance(r, Circular):
        raio = r.diametro_mm/2
        return _anel([p for a in range(0, 360, 90)
                      for p in _arco(r.x_mm, r.y_mm, raio, a, a+90)])
    if isinstance(r, Retangular):
        w, h = r.largura_mm, r.altura_mm
        local = _retangulo(w, h, (r.raio_mm,)*4)
    else:
        w, h = r.comprimento_total_mm, r.largura_mm
        local = _retangulo(w, h, (h/2,)*4)
    g = translate(rotate(Polygon(local), r.angulo_graus, origin=(w/2, h/2)),
                  r.x_mm-w/2, r.y_mm-h/2)
    return _anel(g.exterior.coords)


def gerar_contorno_cotas(cotas: ContornoPorCotas) -> dict:
    outer = _retangulo(cotas.largura_mm, cotas.comprimento_mm, cotas.raios_cantos_mm)
    casca = Polygon(outer)
    holes = []
    anteriores = []
    vertices = len(outer)
    for i, r in enumerate(cotas.recortes, 1):
        anel = _recorte(r)
        vertices += len(anel)
        if vertices > 3000:
            raise ValueError('Contorno excede 3.000 vértices.')
        furo = Polygon(anel)
        if not furo.is_valid or not casca.contains(furo) or casca.boundary.distance(furo) <= SEPARACAO_MM:
            raise ValueError(f'Recorte {i}: fora do blank ou a até 0,10 mm da borda.')
        if any(furo.distance(outro) <= SEPARACAO_MM for outro in anteriores):
            raise ValueError(f'Recorte {i}: sobreposto ou a até 0,10 mm de outro recorte.')
        holes.append(anel)
        anteriores.append(furo)
    geom = Polygon(outer, holes)
    if not geom.is_valid or geom.area <= 0:
        raise ValueError('Geometria inválida.')
    return dict(filename=cotas.referencia, outer=outer, holes=holes,
                largura=cotas.largura_mm, comprimento=cotas.comprimento_mm,
                area_liquida_mm2=geom.area, perimetro=geom.length,
                num_entradas=1+len(holes), tolerancia_mm=TOLERANCIA_MM,
                unidades='mm', geometria='contorno_aproximado',
                origem='cotas_confirmadas', cotas_confirmadas=cotas.model_dump(mode='json'),
                liberado_para_fabricacao=False)


def conferir_aneis_cotas(outer, holes, esperado):
    # Não aceitar alterações do navegador nas coordenadas vinculadas às cotas.
    def iguais(a, b):
        return len(a) == len(b) and all(
            len(p) == 2 and all(math.isclose(x, y, rel_tol=0., abs_tol=1e-8)
                                for x, y in zip(p, q)) for p, q in zip(a, b))
    if (not iguais(outer, esperado['outer']) or len(holes) != len(esperado['holes'])
            or not all(iguais(a, b) for a, b in zip(holes, esperado['holes']))):
        raise ValueError('Contorno diverge das cotas confirmadas. Gere a prévia novamente.')
