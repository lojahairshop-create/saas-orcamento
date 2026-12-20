"""Proposta de cotas extraídas; não é um contorno confirmado nem autoriza corte."""
from typing import Literal
import math
from pydantic import BaseModel, ConfigDict


class Estrito(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, allow_inf_nan=False)


class CotaSugerida(Estrito):
    valor: float | None
    evidencia: str


class RecorteSugerido(Estrito):
    tipo: Literal['circulo', 'retangulo', 'oblongo', 'outro', 'indeterminado']
    evidencia: str
    x_mm: CotaSugerida | None
    y_mm: CotaSugerida | None
    # Diâmetro para círculo; largura para retângulo/oblongo.
    largura_mm: CotaSugerida | None
    # Altura para retângulo; comprimento TOTAL para oblongo.
    altura_mm: CotaSugerida | None
    raio_mm: CotaSugerida | None
    angulo_graus: CotaSugerida | None


class SugestaoContorno(Estrito):
    vista: Literal['plana', 'desenvolvimento', 'indeterminada']
    pagina: int | None
    evidencia_vista: str
    formato_externo: Literal['retangular', 'retangular_arredondado', 'outro', 'indeterminado']
    largura_mm: CotaSugerida | None
    comprimento_mm: CotaSugerida | None
    raio_inferior_esquerdo: CotaSugerida | None
    raio_inferior_direito: CotaSugerida | None
    raio_superior_direito: CotaSugerida | None
    raio_superior_esquerdo: CotaSugerida | None
    recortes: list[RecorteSugerido]
    avaliacao_recortes: Literal['indicados', 'nenhum_indicado', 'incertos', 'nao_suportados']
    pendencias: list[str]


def revisar_sugestao(desenho, *, arquivo_sha256=None):
    """Filtra propostas incompatíveis, mantendo valores parciais e evidências.

    Não atesta que a evidência está no PDF: essa é uma sugestão do provedor.
    Valores não documentados ou fora dos limites não preenchem o formulário.
    """
    s = desenho.sugestao_contorno
    if s is None:
        return None
    g = desenho.geometria
    motivos = []
    if (not g or (s.vista, g.tipo) not in [('plana', 'plana'), ('desenvolvimento', 'dobrada')]
            or not s.pagina or s.pagina < 1 or not s.evidencia_vista.strip()):
        motivos.append('Não há identificação inequívoca de vista plana ou desenvolvimento cotado.')
    if g and s.vista == 'desenvolvimento' and (not g.evidencia_blank.strip() or not any(
            v is not None and v>0 for v in (g.largura_blank_mm, g.comprimento_blank_mm))):
        motivos.append('Peça dobrada sem cota explícita do desenvolvimento; use a planificação calibrada.')
    if s.formato_externo not in ('retangular', 'retangular_arredondado'):
        motivos.append('Contorno externo fora das formas atualmente suportadas.')
    if (s.avaliacao_recortes == 'nao_suportados' or len(s.recortes) > 30
            or any(r.tipo not in ('circulo', 'retangulo', 'oblongo') for r in s.recortes)):
        motivos.append('Recortes fora das formas ou limites suportados; revisar em CAD/DXF.')
    if s.recortes and s.avaliacao_recortes == 'nenhum_indicado':
        motivos.append('Informação contraditória sobre a presença de recortes.')
    dados = s.model_dump()
    pendencias = [p.strip()[:500] for p in s.pendencias if p.strip()][:30]
    if s.avaliacao_recortes == 'indicados' and not s.recortes:
        pendencias.append('Há recortes indicados, mas nenhum pôde ser descrito; inspecione e complete a lista.')

    def limpar(cota, nome, minimo, maximo, *, max_inclusivo=True):
        if cota is None or cota.valor is None:
            return None
        v = cota.valor
        if (not cota.evidencia.strip() or not math.isfinite(v) or v < minimo
                or v > maximo or (not max_inclusivo and v == maximo)):
            pendencias.append(f'{nome}: valor sem evidência ou fora dos limites; confirmar manualmente.')
            return None
        return {'valor': v, 'evidencia': cota.evidencia.strip()[:500]}

    for k in ('largura_mm', 'comprimento_mm'):
        dados[k] = limpar(getattr(s, k), k, .01, 20000)
    # Eixos precisam coincidir com o desenvolvimento extraído; divergência não
    # se resolve silenciosamente escolhendo a segunda leitura.
    if g:
        for k, v in [('largura_mm', g.largura_blank_mm), ('comprimento_mm', g.comprimento_blank_mm)]:
            c = dados[k]
            if c and v is not None and not math.isclose(c['valor'], v, rel_tol=0, abs_tol=.001):
                dados[k] = None
                pendencias.append(f'{k}: divergência entre leituras do desenvolvimento; confirme a cota.')
    for k in ('raio_inferior_esquerdo', 'raio_inferior_direito', 'raio_superior_direito', 'raio_superior_esquerdo'):
        dados[k] = limpar(getattr(s, k), k, 0, 20000)
    recortes = []
    for i, r in enumerate(s.recortes[:30], 1):
        rec = {'tipo': r.tipo, 'evidencia': r.evidencia.strip()[:500]}
        for k in ('x_mm', 'y_mm', 'largura_mm', 'altura_mm', 'raio_mm', 'angulo_graus'):
            aplicavel = (k in ('x_mm', 'y_mm', 'largura_mm')
                         or (r.tipo != 'circulo' and k in ('altura_mm', 'angulo_graus'))
                         or (r.tipo == 'retangulo' and k == 'raio_mm'))
            rec[k] = limpar(getattr(r, k), f'Recorte {i} {k}', .01 if k in ('largura_mm', 'altura_mm') else 0,
                            360 if k == 'angulo_graus' else 20000, max_inclusivo=k != 'angulo_graus') if aplicavel else None
        # Sem evidência do próprio recorte, não usar seus parâmetros.
        if not rec['evidencia']:
            pendencias.append(f'Recorte {i}: identificação sem evidência; conferir presença e posição.')
            for k in ('x_mm', 'y_mm', 'largura_mm', 'altura_mm', 'raio_mm', 'angulo_graus'):
                rec[k] = None
        recortes.append(rec)
    dados.update(recortes=recortes, pendencias=pendencias[:80],
                 evidencia_vista=s.evidencia_vista.strip()[:500],
                 elegivel=not motivos, motivos_bloqueio=motivos,
                 arquivo_sha256=arquivo_sha256)
    return dados
