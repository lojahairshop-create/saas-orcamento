"""Deterministic contour packing; bounded heuristic, not a global optimum."""
import math
import time
from shapely.geometry import Polygon, box, Point, LineString
from shapely.affinity import rotate, translate
from shapely.ops import unary_union
from app.calculo.true_shape.models import Placement
from app.calculo.true_shape.nfp_real import RealNfpProvider

EPS = 1e-6


def angles_for(poly, rotations):
    if rotations is not None:
        return list(dict.fromkeys(float(a) % 360 for a in rotations))
    # Coarse first; edge alignment adds non-grid angles.
    angles = [0, 90, 180, 270, 45, 135, 225, 315]
    for a, b in zip(poly.exterior.coords, list(poly.exterior.coords)[1:]):
        edge = math.degrees(math.atan2(b[1]-a[1], b[0]-a[0]))
        angles.extend((k-edge) % 360 for k in (0,90,180,270))
    angles.extend(range(0,360,15))
    return list(dict.fromkeys(round(a % 360, 7) for a in angles))[:96]


def vertices(geom):
    if geom.is_empty:
        return []
    if geom.geom_type == 'Polygon':
        return list(geom.exterior.coords) + [xy for r in geom.interiors for xy in r.coords]
    if geom.geom_type in ('Point','LineString','LinearRing'):
        return list(geom.coords)
    return [xy for g in geom.geoms for xy in vertices(g)]


class StrategyBNfp:
    def __init__(self, sheet_width, sheet_height, clearance=0.0):
        if not all(math.isfinite(v) for v in (sheet_width,sheet_height,clearance)) or min(sheet_width,sheet_height)<=0 or clearance<0:
            raise ValueError('Invalid sheet or clearance')
        self.sheet_width=sheet_width
        self.sheet_height=sheet_height
        self.clearance=clearance

    def execute(self, parts, rotations=None, timeout_budget=None):
        deadline=time.monotonic()+timeout_budget if timeout_budget is not None else float('inf')
        geometries={p.id:Polygon(p.outer,p.holes) for p in parts}
        if len(geometries)!=len(parts) or any(not p.is_valid or p.is_empty or p.area<=0 for p in geometries.values()):
            raise ValueError('Invalid or duplicate part geometry')
        gap=self.clearance
        sheet=box(gap,gap,self.sheet_width-gap,self.sheet_height-gap) if min(self.sheet_width,self.sheet_height)>2*gap else Polygon()
        if sheet.is_empty:
            return []
        # Favor enclosing parts before inserts; try alternative orders with remaining budget.
        orders=[sorted(parts,key=lambda p:(-Polygon(p.outer).area,p.id)),
                sorted(parts,key=lambda p:(-max(geometries[p.id].bounds[2]-geometries[p.id].bounds[0],geometries[p.id].bounds[3]-geometries[p.id].bounds[1]),p.id)),
                sorted(parts,key=lambda p:(-geometries[p.id].area,p.id))]
        best=[]; best_rank=None; seen=set()
        for order in orders:
            ids=tuple(p.id for p in order)
            if ids in seen or time.monotonic()>=deadline: continue
            seen.add(ids)
            placed=[]; output=[]
            for part in order:
                if time.monotonic()>=deadline: break
                poly=geometries[part.id]
                choice=None; score=None
                for angle in angles_for(poly,rotations):
                    if time.monotonic()>=deadline: break
                    moving=rotate(poly,angle,origin=(0,0))
                    x0,y0,x1,y1=moving.bounds
                    lo_x,lo_y=gap-x0,gap-y0
                    hi_x,hi_y=self.sheet_width-gap-x1,self.sheet_height-gap-y1
                    if hi_x<lo_x-EPS or hi_y<lo_y-EPS: continue
                    hi_x=max(lo_x,hi_x);hi_y=max(lo_y,hi_y)
                    if hi_x-lo_x<EPS and hi_y-lo_y<EPS: region=Point(lo_x,lo_y)
                    elif hi_x-lo_x<EPS or hi_y-lo_y<EPS: region=LineString([(lo_x,lo_y),(hi_x,hi_y)])
                    else: region=box(lo_x,lo_y,hi_x,hi_y)
                    # Explicit hole anchors supplement NFP boundary candidates, including exact-fit holes.
                    candidates=vertices(region)
                    for fixed in placed:
                        for ring in fixed.interiors:
                            hole=Polygon(ring).buffer(-gap)
                            if hole.is_empty: continue
                            hx,hy,Hx,Hy=hole.bounds
                            candidates.extend([(hx-x0,hy-y0),(Hx-x1,Hy-y1),((hx+Hx-x0-x1)/2,(hy+Hy-y0-y1)/2)])
                    if placed:
                        nfps=[]
                        for fixed in placed:
                            if time.monotonic()>=deadline: break
                            forbidden=fixed.buffer(gap,join_style=2) if gap else fixed
                            try: nfps.append(RealNfpProvider.generate_nfp(forbidden,moving))
                            except (ValueError,ArithmeticError): continue
                        if nfps: candidates.extend(vertices(region.difference(unary_union(nfps))))
                    for x,y in candidates:
                        if time.monotonic()>=deadline: break
                        if not (lo_x-EPS<=x<=hi_x+EPS and lo_y-EPS<=y<=hi_y+EPS): continue
                        candidate=translate(moving,x,y)
                        if not sheet.buffer(EPS).covers(candidate): continue
                        if any(candidate.intersection(f).area>EPS or candidate.distance(f)<gap-EPS for f in placed): continue
                        # Prefer holes, then minimize occupied envelope height and width.
                        nested=any(Polygon(r).covers(candidate) for f in placed for r in f.interiors)
                        bounds=[f.bounds for f in placed]+[candidate.bounds]
                        extent_y=max(b[3] for b in bounds)-min(b[1] for b in bounds)
                        extent_x=max(b[2] for b in bounds)-min(b[0] for b in bounds)
                        rank=(not nested,round(extent_y,6),round(extent_x,6),round(candidate.bounds[1],6),round(candidate.bounds[0],6),angle)
                        if score is None or rank<score:
                            score=rank;choice=(Placement(part_id=part.id,x=x,y=y,rotation=angle),candidate)
                if choice:
                    output.append(choice[0]);placed.append(choice[1])
            occupied=unary_union(placed).envelope.area if placed else float('inf')
            rank=(-len(output),-sum(geometries[p.part_id].area for p in output),occupied)
            if best_rank is None or rank<best_rank: best_rank=rank;best=output
        return best


def otimizar_formatos(parts, formatos, gap=5.0, rotations=None, timeout_budget=10.0):
    """Compara lotes homogêneos em formatos alternativos; não reserva estoque.
    Cada cenário usa exclusivamente um formato. Área comprada é o critério
    de custo relativo, supondo preço/kg e espessura iguais.
    """
    if not parts or not formatos or not math.isfinite(timeout_budget) or timeout_budget<=0:
        raise ValueError('Lote ou orçamento de tempo inválido')
    from app.calculo.true_shape.validator import PlacementValidator
    deadline=time.monotonic()+timeout_budget
    cenarios=[]
    for i,(w,h) in enumerate(formatos):
        restante=list(parts)
        chapas=[]
        # Reserva uma parcela do tempo para cada formato concorrente.
        fim=time.monotonic()+max(0,deadline-time.monotonic())/(len(formatos)-i)
        while restante and time.monotonic()<fim:
            tempo=fim-time.monotonic()
            # Evita consumir todo o orçamento na primeira chapa de um lote grande.
            area_restante=sum(p.area for p in restante)
            estimativa=max(1,math.ceil(area_restante/max(1,w*h)))
            janela=max(0.001,tempo/estimativa)
            ps=StrategyBNfp(w,h,gap).execute(restante,rotations=rotations,timeout_budget=janela)
            if not ps: break
            validation=PlacementValidator(w,h,gap).validate(ps,restante)
            if not validation.geometry_valid: raise ValueError('Validador rejeitou arranjo')
            ids={p.part_id for p in ps}
            area=sum(p.area for p in restante if p.id in ids)
            chapas.append(dict(id=f'chapa-{len(chapas)+1}',dimensao=[w,h],
                placements=[p.model_dump() for p in ps],area_liquida_mm2=area,
                aproveitamento_percentual=100*area/(w*h)))
            restante=[p for p in restante if p.id not in ids]
        comprada=len(chapas)*w*h
        area=sum(c['area_liquida_mm2'] for c in chapas)
        cenarios.append(dict(formato=[w,h],chapas=chapas,completo=not restante,
             faltantes=[p.id for p in restante],quantidade_chapas=len(chapas),
             area_comprada_mm2=comprada,area_liquida_mm2=area,
             aproveitamento_percentual=100*area/comprada if comprada else 0.0))
    # Soluções parciais nunca ganham de completas.
    melhor=min(range(len(cenarios)),key=lambda i:(not cenarios[i]['completo'],
        len(cenarios[i]['faltantes']),cenarios[i]['area_comprada_mm2'],cenarios[i]['quantidade_chapas']))
    return dict(melhor_indice=melhor,cenarios=cenarios,completo=cenarios[melhor]['completo'],
                criterio='Menor área comprada entre soluções completas; preço/kg e espessura iguais.',
                otimo_global_garantido=False)
