"""Política comercial conservadora para chapas novas e arranjo retangular.

Não declara viabilidade de corte nem registra retalhos no estoque.
Somente faixas livres externas ao envelope das peças recebem crédito.
"""
import math

MIN_RETALHO_MM = 200.0
FOLGA_RETALHO_MM = 5.0
VERSAO = "retalho-externo-v1"


def avaliar_chapa(dimensao, pecas, minimo=MIN_RETALHO_MM, folga=FOLGA_RETALHO_MM):
    w, h = map(float, dimensao)
    if not all(math.isfinite(v) and v > 0 for v in (w, h, minimo)):
        raise ValueError("Dimensões ou mínimo de retalho inválidos.")
    if not math.isfinite(folga) or folga < 0 or not pecas:
        raise ValueError("Arranjo ou folga inválida.")
    for p in pecas:
        x, y, pw, ph = (float(p[k]) for k in ("x", "y", "w", "h"))
        if not all(math.isfinite(v) for v in (x, y, pw, ph)) or min(x,y)<0 or min(pw,ph)<=0 or x+pw>w or y+ph>h:
            raise ValueError("Peça fora da chapa ou dimensões inválidas.")
    # Envelope expandido: perdas de corte e folga não são creditadas.
    x0 = max(0.0, min(p["x"] for p in pecas) - folga)
    y0 = max(0.0, min(p["y"] for p in pecas) - folga)
    x1 = min(w, max(p["x"]+p["w"] for p in pecas) + folga)
    y1 = min(h, max(p["y"]+p["h"] for p in pecas) + folga)
    # Duas partições guilhotináveis, mutuamente exclusivas. Nunca somar as duas.
    vertical = [(0,0,x0,h),(x1,0,w-x1,h),(x0,0,x1-x0,y0),(x0,y1,x1-x0,h-y1)]
    horizontal = [(0,0,w,y0),(0,y1,w,h-y1),(0,y0,x0,y1-y0),(x1,y0,w-x1,y1-y0)]
    def uteis(particao):
        return [dict(x=x,y=y,largura=a,comprimento=b,area_mm2=a*b)
                for x,y,a,b in particao if a>=minimo and b>=minimo]
    possibilidades = [uteis(vertical), uteis(horizontal)]
    retalhos = max(possibilidades, key=lambda r: sum(p["area_mm2"] for p in r))
    area_total = w*h
    credito = sum(r["area_mm2"] for r in retalhos)
    return dict(versao=VERSAO, minimo_retalho_mm=minimo, folga_mm=folga,
                area_chapa_mm2=area_total, area_credito_mm2=credito,
                area_cobrada_mm2=area_total-credito,
                percentual_cobrado=100*(area_total-credito)/area_total,
                decisao="chapa_inteira" if credito==0 else "chapa_menos_retalhos",
                retalhos_candidatos=retalhos,
                motivo="Sem faixa externa reaproveitável segundo a política provisória." if not retalhos else
                       "Desconto apenas das faixas externas geometricamente disponíveis; conferir utilidade comercial.")
