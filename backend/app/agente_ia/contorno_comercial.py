"""Prévia comercial de arranjo True Shape, com fingerprint determinístico e integração controlada."""
import hashlib
import json
import math
import os
from typing import Literal
from pydantic import Field
from shapely.geometry import Polygon
from shapely.affinity import rotate, translate
from app.agente_ia.catalogo import Estrito, DadosComerciaisPeca, DadosSimulacao, preparar
from app.engenharia.contornos import ContornoInput, construir_partes, validar_rotacoes
from app.calculo.true_shape.models import Placement
from app.calculo.true_shape.validator import PlacementValidator
from app.calculo.engine import CalculoEngine, calcular_custo_mp
from app.calculo.cobranca_inteligente import avaliar_chapa


class PecaContorno(DadosComerciaisPeca):
    outer: list[list[float]] = Field(min_length=3,max_length=3000)
    holes: list[list[list[float]]] = Field(default_factory=list,max_length=30)
    contorno_conferido: Literal[True]


class Posicao(Estrito):
    part_id: str = Field(min_length=1,max_length=130)
    x: float = Field(ge=-1000000,le=1000000)
    y: float = Field(ge=-1000000,le=1000000)
    rotation: float = Field(ge=0,le=360)
    mirror_x: Literal[False] = False
    mirror_y: Literal[False] = False


class ChapaContorno(Estrito):
    placements: list[Posicao] = Field(min_length=1,max_length=60)


class SimulacaoContorno(DadosSimulacao):
    itens: list[PecaContorno] = Field(min_length=1,max_length=20)
    chapas: list[ChapaContorno] = Field(min_length=1,max_length=60)
    gap: float = Field(ge=.1,le=100)
    rotacoes: list[float] | None = Field(default=None,max_length=96)


def _contorno_para_svg(outer, holes) -> str:
    """Converte contorno externo e furos em SVG path M...L...Z compatível com vetor_svg."""
    partes = []
    for ring in [outer, *holes]:
        if len(ring) < 3:
            continue
        cmds = [f"M {ring[0][0]:.3f} {ring[0][1]:.3f}"]
        cmds.extend(f"L {pt[0]:.3f} {pt[1]:.3f}" for pt in ring[1:])
        cmds.append("Z")
        partes.append(" ".join(cmds))
    return " ".join(partes)


def _fingerprint_contorno(pedido, bins, resultado, fontes) -> str:
    payload = {
        'pedido': pedido.model_dump(mode='json'),
        'bins': bins,
        'fontes': fontes,
        'totais': {
            'total_preco': round(float(resultado.get('total_preco', 0.0)), 4),
            'total_nf': round(float(resultado.get('total_nf', 0.0)), 4),
            'total_custo_mp': round(float(resultado.get('total_custo_mp', 0.0)), 4),
            'total_fabricacao': round(float(resultado.get('total_fabricacao', 0.0)), 4),
            'total_peso': round(float(resultado.get('total_peso', 0.0)), 6),
        },
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, allow_nan=False).encode('utf-8')
    return hashlib.sha256(raw).hexdigest()


def simular_contorno_com_contexto(pedido, catalogo):
    """Executa a simulação de contornos reais e devolve (resultado, itens_preparados, cfg)."""
    validar_rotacoes(pedido.rotacoes)
    if len({(p.material_id,p.chapa_id,p.espessura,p.material_cliente) for p in pedido.itens})!=1:
        raise ValueError('Arranjo homogêneo exige mesma liga, espessura, formato e origem do material.')
    partes=construir_partes([ContornoInput(id=p.codigo,outer=p.outer,holes=p.holes,quantidade=p.quantidade)
                            for p in pedido.itens],.05)
    geometrias={p.codigo:Polygon(p.outer,p.holes) for p in pedido.itens}
    engine=CalculoEngine()
    items,cfg,fontes=preparar(pedido,catalogo,engine,geometrias=geometrias)
    w,h=items[0]['chapa_l'],items[0]['chapa_c']
    if min(w,h)<=2*pedido.gap or max(w,h)>20000:
        raise ValueError('Formato incompatível com a folga confirmada.')
    # Não aceitar uma ausência de parâmetro causada por alias do cadastro.
    for it in items:
        velocidade,_=engine.get_laser_params(it['material'],it['espessura'],cfg['parametros_laser'])
        if not math.isfinite(velocidade) or velocidade<=0:
            raise ValueError('Parâmetro laser não encontrado pelo motor comercial.')
    mapa={p.id:p for p in partes}
    indices={p.codigo:i for i,p in enumerate(pedido.itens)}
    usados=set()
    rateios=[0.0]*len(items)
    bins=[]
    densidade=items[0]['densidade_contorno']
    for n,chapa in enumerate(pedido.chapas):
        ps=[Placement(**p.model_dump()) for p in chapa.placements]
        ids=[p.part_id for p in ps]
        if len(set(ids))!=len(ids) or any(id not in mapa or id in usados for id in ids):
            raise ValueError('Arranjo possui peça repetida ou desconhecida.')
        if pedido.rotacoes is not None and any(not any(math.isclose(p.rotation%360,a,abs_tol=1e-6) for a in pedido.rotacoes) for p in ps):
            raise ValueError('Arranjo viola a restrição de rotação.')
        val=PlacementValidator(w,h,pedido.gap).validate(ps,[mapa[id] for id in ids])
        if not val.geometry_valid or not val.complete:
            raise ValueError('Arranjo possui sobreposição, folga insuficiente ou peça fora da chapa.')
        usados.update(ids)
        caixas=[]
        for p in ps:
            fonte=mapa[p.part_id]
            g=translate(rotate(geometrias[fonte.source_metadata['codigo']],p.rotation,origin=(0,0)),p.x,p.y)
            x,y,X,Y=g.bounds
            # Tolerância numérica do validador; não recortar polígonos.
            x,y=max(0.,x),max(0.,y)
            X,Y=min(w,X),min(h,Y)
            caixas.append(dict(x=x,y=y,w=X-x,h=Y-y))
        # Usa a mesma regra existente; apenas sobras externas ao envelope
        # recebem crédito. Miolos não usados são material consumido.
        analise=avaliar_chapa((w,h),caixas)
        area_liquida=sum(mapa[id].area for id in ids)
        area_cobrada=analise['area_cobrada_mm2']
        material_cliente=items[0]['beneficiamento']
        if not material_cliente and area_cobrada+1e-5<area_liquida:
            raise ValueError('Área cobrada inferior à matéria-prima líquida.')
        if material_cliente:
            analise={**analise,'decisao':'material_cliente','area_cobrada_mm2':0.,'percentual_cobrado':0.,
                     'area_credito_mm2':0.,'retalhos_candidatos':[],
                     'motivo':'Matéria-prima do cliente; cobrar somente serviços.'}
            area_cobrada=0.
        peso=area_cobrada*items[0]['espessura']*densidade/1_000_000
        custo=calcular_custo_mp(peso,items[0]['preco_kg'],cfg['ipi_rate'])
        analise.update(custo_mp_chapa=custo,peso_cobrado_kg=peso)
        for id in ids:
            fonte=mapa[id]
            rateios[indices[fonte.source_metadata['codigo']]]+=custo*fonte.area/area_liquida
        bins.append(dict(id=f'chapa-{n+1}',dimensao=[w,h],
                         area_liquida_mm2=area_liquida,aproveitamento_percentual=100*area_liquida/(w*h),
                         placements=[p.model_dump() for p in ps],analise_cobranca=analise))
    if usados!=set(mapa):
        raise ValueError('Arranjo incompleto. Posicione todas as peças antes de simular custos.')
    for i,it in enumerate(items):
        p_in=pedido.itens[i]
        it['custo_mp_override']=rateios[i]
        it['vetor_svg']=_contorno_para_svg(p_in.outer,p_in.holes)
        it['source_metadata']={
            **(it.get('source_metadata') or {}),
            'geometria':'contorno_real',
            'outer':p_in.outer,
            'holes':p_in.holes,
            'area_liquida_mm2':it['area_liquida_mm2'],
            'densidade_contorno':it['densidade_contorno'],
            'perimetro_mm':it['perimetro'],
            'entradas':it['num_entradas'],
        }
        fontes[i].update(area_liquida_mm2=it['area_liquida_mm2'],perimetro_mm=it['perimetro'],entradas=it['num_entradas'])
    resultado=engine.calcular_orcamento(items,cfg)
    rascunho_habilitado = os.getenv('AGENTE_IA_RASCUNHO_CONTORNO_HABILITADO', '').lower() == 'true'
    fp = _fingerprint_contorno(pedido, bins, resultado, fontes)
    resultado.update(bins_utilizados=bins,fontes_cadastro=fontes,completo=True,simulacao_apenas=True,
                     liberado_para_fabricacao=False,liberado_para_rascunho=rascunho_habilitado,
                     fingerprint=fp,
                     total_peso_cobrado_kg=sum(b['analise_cobranca']['peso_cobrado_kg'] for b in bins))
    return resultado, items, cfg


def simular_contorno(pedido, catalogo):
    resultado, _, _ = simular_contorno_com_contexto(pedido, catalogo)
    return resultado


class CenarioFormatoContorno(Estrito):
    chapa_id: str = Field(min_length=1, max_length=100)
    chapas: list[ChapaContorno] = Field(min_length=1, max_length=60)


class ComparacaoFormatosContorno(DadosSimulacao):
    itens: list[PecaContorno] = Field(min_length=1, max_length=20)
    cenarios: list[CenarioFormatoContorno] = Field(min_length=1, max_length=4)
    gap: float = Field(ge=.1, le=100)
    rotacoes: list[float] | None = Field(default=None, max_length=96)


def _resumir_cenario_economico(chapa_id, sim):
    bins = sim.get('bins_utilizados') or []
    formato = list(bins[0]['dimensao']) if bins else [0.0, 0.0]
    area_comprada = sum(float(b['dimensao'][0]) * float(b['dimensao'][1]) for b in bins)
    area_liquida = sum(float(b.get('area_liquida_mm2', 0.0)) for b in bins)
    area_credito = sum(float((b.get('analise_cobranca') or {}).get('area_credito_mm2', 0.0)) for b in bins)
    area_cobrada = sum(float((b.get('analise_cobranca') or {}).get('area_cobrada_mm2', 0.0)) for b in bins)
    retalhos = [
        {**r, 'chapa_indice': idx + 1}
        for idx, b in enumerate(bins)
        for r in ((b.get('analise_cobranca') or {}).get('retalhos_candidatos') or [])
    ]
    aprov_liq = (100.0 * area_liquida / area_comprada) if area_comprada > 0 else 0.0
    aprov_cob = (100.0 * area_liquida / area_cobrada) if area_cobrada > 0 else 0.0
    return {
        'chapa_id': str(chapa_id),
        'formato': formato,
        'completo': bool(sim.get('completo')),
        'quantidade_chapas': len(bins),
        'area_comprada_mm2': round(area_comprada, 2),
        'area_liquida_mm2': round(area_liquida, 2),
        'area_credito_retalho_mm2': round(area_credito, 2),
        'area_cobrada_mm2': round(area_cobrada, 2),
        'aproveitamento_liquido_percentual': round(aprov_liq, 2),
        'aproveitamento_cobrado_percentual': round(aprov_cob, 2),
        'retalhos_aproveitaveis_count': len(retalhos),
        'retalhos_candidatos': retalhos,
        'peso_liquido_kg': round(float(sim.get('total_peso', 0.0)), 4),
        'peso_cobrado_kg': round(float(sim.get('total_peso_cobrado_kg', 0.0)), 4),
        'custo_aquisicao_mp': round(float(sim.get('total_custo_mp', 0.0)), 2),
        'custo_fabricacao': round(float(sim.get('total_fabricacao', 0.0)), 2),
        'preco_venda': round(float(sim.get('total_preco', 0.0)), 2),
        'total_tributos': round(float(sim.get('total_tributos', 0.0)), 2),
        'total_comissao': round(float(sim.get('total_comissao', 0.0)), 2),
        'total_nf': round(float(sim.get('total_nf', 0.0)), 2),
        'simulacao': sim,
    }


def comparar_formatos_economico(pedido: ComparacaoFormatosContorno, catalogo):
    """Compara economicamente múltiplos formatos comerciais com arranjos True Shape validados.

    Reutiliza integralmente simular_contorno, PlacementValidator, avaliar_chapa e CalculoEngine.
    A menor área bruta comprada nem sempre é o menor custo efetivo após crédito de retalhos externos.
    """
    chapa_ids = [c.chapa_id for c in pedido.cenarios]
    if len(set(chapa_ids)) != len(chapa_ids):
        raise ValueError('Formatos de chapa repetidos na comparação econômica.')

    avaliados = []
    for cen in pedido.cenarios:
        itens_fmt = [it.model_copy(update={'chapa_id': cen.chapa_id}) for it in pedido.itens]
        sim_req = SimulacaoContorno(
            estado=pedido.estado,
            margem=pedido.margem,
            ipi=pedido.ipi,
            comissao=pedido.comissao,
            itens=itens_fmt,
            chapas=cen.chapas,
            gap=pedido.gap,
            rotacoes=pedido.rotacoes,
        )
        sim = simular_contorno(sim_req, catalogo)
        avaliados.append(_resumir_cenario_economico(cen.chapa_id, sim))

    melhor_eco = min(
        range(len(avaliados)),
        key=lambda i: (
            not avaliados[i]['completo'],
            avaliados[i]['total_nf'],
            avaliados[i]['custo_aquisicao_mp'],
            avaliados[i]['area_cobrada_mm2'],
            avaliados[i]['quantidade_chapas'],
            avaliados[i]['area_comprada_mm2'],
        ),
    )
    melhor_bruta = min(
        range(len(avaliados)),
        key=lambda i: (
            not avaliados[i]['completo'],
            avaliados[i]['area_comprada_mm2'],
            avaliados[i]['quantidade_chapas'],
        ),
    )
    pior_nf = max(a['total_nf'] for a in avaliados)
    nf_bruta = avaliados[melhor_bruta]['total_nf']
    mp_bruta = avaliados[melhor_bruta]['custo_aquisicao_mp']
    nf_eco = avaliados[melhor_eco]['total_nf']
    mp_eco = avaliados[melhor_eco]['custo_aquisicao_mp']

    for idx, item in enumerate(avaliados):
        item['melhor_economico'] = idx == melhor_eco
        item['melhor_area_bruta'] = idx == melhor_bruta
        item['economia_vs_pior_nf'] = round(pior_nf - item['total_nf'], 2)
        item['diferenca_vs_melhor_nf'] = round(item['total_nf'] - nf_eco, 2)

    divergente = melhor_eco != melhor_bruta
    return {
        'melhor_indice_economico': melhor_eco,
        'melhor_indice_area_bruta': melhor_bruta,
        'divergencia_menor_area_bruta': divergente,
        'economia_vs_menor_area_bruta_nf': round(nf_bruta - nf_eco, 2),
        'economia_vs_menor_area_bruta_mp': round(mp_bruta - mp_eco, 2),
        'cenarios': avaliados,
        'criterio': (
            'Menor custo comercial final (Total NF), considerando custo efetivo de aquisição, '
            'área cobrada após crédito conservador de retalhos externos, quantidade de chapas e aproveitamento líquido.'
        ),
        'simulacao_apenas': True,
        'liberado_para_fabricacao': False,
        'liberado_para_rascunho': False,
    }
