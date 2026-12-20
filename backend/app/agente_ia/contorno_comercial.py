"""Prévia comercial de arranjo True Shape (chapas novas, estoque próprio e retalhos), com fingerprint determinístico."""
from collections import Counter
import hashlib
import json
import math
import os
from typing import Literal
from pydantic import Field
from shapely.geometry import Polygon
from shapely.affinity import rotate, translate
from app.agente_ia.catalogo import Estrito, DadosComerciaisPeca, DadosSimulacao, numero, preparar, unico
from app.agente_ia.regras import material_norm
from app.engenharia.contornos import ContornoInput, construir_partes, validar_rotacoes
from app.engenharia.contorno_cotas import ContornoPorCotas
from app.calculo.true_shape.models import Placement
from app.calculo.true_shape.validator import PlacementValidator
from app.calculo.engine import CalculoEngine, calcular_custo_mp
from app.calculo.cobranca_inteligente import avaliar_chapa
from app.calculo.pesos import registrar_pesos


class PecaContorno(DadosComerciaisPeca):
    chapa_id: str | None = Field(default=None, min_length=1, max_length=100)
    outer: list[list[float]] = Field(min_length=3, max_length=3000)
    holes: list[list[list[float]]] = Field(default_factory=list, max_length=30)
    contorno_conferido: Literal[True]
    cotas_confirmadas: ContornoPorCotas | None = None


class Posicao(Estrito):
    part_id: str = Field(min_length=1, max_length=130)
    x: float = Field(ge=-1000000, le=1000000)
    y: float = Field(ge=-1000000, le=1000000)
    rotation: float = Field(ge=0, le=360)
    mirror_x: Literal[False] = False
    mirror_y: Literal[False] = False


class ChapaContorno(Estrito):
    placements: list[Posicao] = Field(min_length=1, max_length=60)
    origem: Literal['compra', 'estoque'] = 'compra'
    estoque_id: str | None = Field(default=None, min_length=1, max_length=100)
    chapa_id: str | None = Field(default=None, min_length=1, max_length=100)


class SimulacaoContorno(DadosSimulacao):
    itens: list[PecaContorno] = Field(min_length=1, max_length=20)
    chapas: list[ChapaContorno] = Field(min_length=1, max_length=60)
    gap: float = Field(ge=.1, le=100)
    rotacoes: list[float] | None = Field(default=None, max_length=96)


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


def _fingerprint_contorno(pedido, bins, resultado, fontes, consumo_estoque) -> str:
    dados = pedido.model_dump(mode='json')
    for item in dados['itens']:
        if item.get('cotas_confirmadas') is None:
            item.pop('cotas_confirmadas', None)
    payload = {
        'pedido': dados,
        'bins': bins,
        'consumo_estoque_previsto': consumo_estoque,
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


def extrair_estoque_ids_chapas(chapas) -> list[str]:
    return sorted({str(ch.estoque_id) for ch in chapas if ch.origem == 'estoque' and ch.estoque_id})


def _resolver_chapas_e_revalidar_estoque(pedido, catalogo, material_row, *, estoque_rows=None, user_id=None):
    """Revalida no backend todas as chapas (novas de compra, inteiras de estoque e retalhos).

    Nunca confia em dimensões, preços ou saldos vindos do navegador e nunca reserva/baixa estoque.
    """
    espessura = float(pedido.itens[0].espessura)
    material_cliente = bool(pedido.itens[0].material_cliente)
    chapa_padrao_id = pedido.itens[0].chapa_id
    usa_estoque = any(ch.origem == 'estoque' for ch in pedido.chapas)

    if material_cliente and usa_estoque:
        raise ValueError(
            'Material fornecido pelo cliente não pode consumir estoque próprio; '
            'utilize o modo somente serviços sem estoque próprio.'
        )

    mapa_estoque = {}
    if usa_estoque:
        if not user_id or not str(user_id).strip():
            raise ValueError('Usuário obrigatório para validar registros de estoque.')
        if estoque_rows is None:
            raise ValueError('Consulta de estoque obrigatória para validar chapas e retalhos.')
        for row in estoque_rows:
            rid = str(row.get('id', ''))
            if not rid or rid in mapa_estoque:
                raise ValueError('Registro de estoque indisponível ou duplicado.')
            mapa_estoque[rid] = row

    chapas_resolvidas = []
    uso_estoque = Counter()

    for ch in pedido.chapas:
        if ch.origem == 'estoque':
            if not ch.estoque_id or ch.chapa_id is not None:
                raise ValueError('Chapa de estoque exige estoque_id válido sem chapa_id comercial.')
            row = mapa_estoque.get(str(ch.estoque_id))
            if row is None:
                raise ValueError('Registro de estoque indisponível ou incompatível.')
            if str(row.get('created_by')) != str(user_id):
                raise ValueError('Registro de estoque indisponível ou incompatível.')
            if (
                material_norm(row.get('material')) != material_norm(material_row.get('nome'))
                or material_norm(row.get('tipo_material')) != material_norm(material_row.get('tipo'))
                or not math.isclose(float(row['espessura']), espessura, rel_tol=0.0, abs_tol=1e-6)
            ):
                raise ValueError('Registro de estoque diverge do material, liga ou espessura confirmados.')
            tipo_reg = row.get('tipo_registro')
            qtd_disp = row.get('quantidade')
            if (tipo_reg not in ('inteira', 'retalho') or type(qtd_disp) is not int or qtd_disp <= 0
                    or row.get('status') != 'disponivel' or row.get('orcamento_id') is not None):
                raise ValueError('Quantidade ou tipo de registro de estoque inválido.')
            w, h = numero(row.get('largura')), numero(row.get('comprimento'))
            if min(w, h) <= 2 * pedido.gap or max(w, h) > 20000:
                raise ValueError('Dimensões do registro de estoque incompatíveis com a folga confirmada.')
            uso_estoque[str(ch.estoque_id)] += 1
            if uso_estoque[str(ch.estoque_id)] > qtd_disp:
                raise ValueError('Consumo previsto excede o saldo disponível no estoque.')
            chapas_resolvidas.append(dict(
                w=w,
                h=h,
                origem='estoque',
                tipo_registro=tipo_reg,
                estoque_id=str(ch.estoque_id),
                chapa_id=None,
                disponivel_na_consulta=qtd_disp,
                # Identidade exata da linha, preservada no fingerprint e no rascunho.
                # A equivalência com o catálogo já foi validada acima.
                identidade_estoque=dict(material=row['material'], tipo_material=row.get('tipo_material')),
            ))
        else:
            if ch.estoque_id is not None:
                raise ValueError('Chapa de compra nova não pode informar estoque_id.')
            cid = ch.chapa_id or chapa_padrao_id
            if not cid:
                raise ValueError('Formato de chapa comercial obrigatório para chapa de compra nova.')
            chapa_row = unico(
                [r for r in catalogo['chapas'] if str(r['id']) == str(cid)],
                'Formato de chapa não encontrado.',
            )
            w, h = numero(chapa_row['largura']), numero(chapa_row['comprimento'])
            if min(w, h) <= 2 * pedido.gap or max(w, h) > 20000:
                raise ValueError('Formato incompatível com a folga confirmada.')
            chapas_resolvidas.append(dict(
                w=w,
                h=h,
                origem='cliente' if material_cliente else 'compra',
                tipo_registro='inteira',
                estoque_id=None,
                chapa_id=str(cid),
                disponivel_na_consulta=None,
            ))

    consumo_previsto = []
    for eid in sorted(uso_estoque):
        row = mapa_estoque[eid]
        consumo_previsto.append(dict(
            estoque_id=eid,
            tipo_registro=row['tipo_registro'],
            dimensao=[float(row['largura']), float(row['comprimento'])],
            quantidade=uso_estoque[eid],
            disponivel_na_consulta=int(row['quantidade']),
        ))

    return chapas_resolvidas, consumo_previsto, usa_estoque


def simular_contorno_com_contexto(pedido, catalogo, *, estoque_rows=None, user_id=None):
    """Executa a simulação comercial de contornos reais (chapas novas, estoque e retalhos).

    Reutiliza PlacementValidator, avaliar_chapa, calcular_custo_mp e CalculoEngine.
    Valoriza chapas novas, chapas de estoque e retalhos próprios pelo preço atual de reposição/kg;
    para material do cliente, cobra somente serviços. Nunca reserva ou baixa estoque.
    """
    validar_rotacoes(pedido.rotacoes)
    if len({(p.material_id, p.chapa_id, p.espessura, p.material_cliente) for p in pedido.itens}) != 1:
        raise ValueError('Arranjo homogêneo exige mesma liga, espessura, formato e origem do material.')

    material_row = unico(
        [r for r in catalogo['materiais'] if str(r['id']) == str(pedido.itens[0].material_id)],
        'Material não encontrado.',
    )
    chapas_resolvidas, consumo_estoque, usa_estoque = _resolver_chapas_e_revalidar_estoque(
        pedido,
        catalogo,
        material_row,
        estoque_rows=estoque_rows,
        user_id=user_id,
    )

    partes = construir_partes(
        [ContornoInput(id=p.codigo, outer=p.outer, holes=p.holes, quantidade=p.quantidade,
                      cotas_confirmadas=p.cotas_confirmadas) for p in pedido.itens],
        .05, gap=pedido.gap,
    )
    canonicas = {p.source_metadata["codigo"]: p for p in partes}
    geometrias = {codigo: Polygon(p.outer, p.holes) for codigo, p in canonicas.items()}
    engine = CalculoEngine()
    chapa_ref = (chapas_resolvidas[0]['w'], chapas_resolvidas[0]['h'])
    items, cfg, fontes = preparar(pedido, catalogo, engine, geometrias=geometrias, chapa_referencia=chapa_ref)

    # Não aceitar uma ausência de parâmetro causada por alias do cadastro.
    for it in items:
        velocidade, _ = engine.get_laser_params(it['material'], it['espessura'], cfg['parametros_laser'])
        if not math.isfinite(velocidade) or velocidade <= 0:
            raise ValueError('Parâmetro laser não encontrado pelo motor comercial.')

    mapa = {p.id: p for p in partes}
    indices = {p.codigo: i for i, p in enumerate(pedido.itens)}
    usados = set()
    rateios = [0.0] * len(items)
    pesos_rateados = [0.0] * len(items)
    bins = []
    densidade_fisica = items[0]['densidade_contorno']
    coeficiente_comercial = engine.get_densidade(items[0]['material'])
    espessura = items[0]['espessura']
    preco_kg = items[0]['preco_kg']
    material_cliente = bool(items[0]['beneficiamento'])

    custo_mp_estoque = 0.0
    custo_mp_chapa_estoque = 0.0
    custo_mp_retalho = 0.0
    custo_mp_compra = 0.0
    area_compra_bruta = 0.0
    area_estoque_bruta = 0.0
    area_cliente_bruta = 0.0

    for n, (chapa, meta) in enumerate(zip(pedido.chapas, chapas_resolvidas)):
        w, h = meta['w'], meta['h']
        ps = [Placement(**p.model_dump()) for p in chapa.placements]
        ids = [p.part_id for p in ps]
        if len(set(ids)) != len(ids) or any(id not in mapa or id in usados for id in ids):
            raise ValueError('Arranjo possui peça repetida ou desconhecida.')
        if pedido.rotacoes is not None and any(
            not any(math.isclose(p.rotation % 360, a, abs_tol=1e-6) for a in pedido.rotacoes)
            for p in ps
        ):
            raise ValueError('Arranjo viola a restrição de rotação.')
        val = PlacementValidator(w, h, pedido.gap).validate(ps, [mapa[id] for id in ids])
        if not val.geometry_valid or not val.complete:
            raise ValueError('Arranjo possui sobreposição, folga insuficiente ou peça fora da chapa.')
        usados.update(ids)

        caixas = []
        for p in ps:
            fonte = mapa[p.part_id]
            g = translate(rotate(geometrias[fonte.source_metadata['codigo']], p.rotation, origin=(0, 0)), p.x, p.y)
            x, y, X, Y = g.bounds
            # Tolerância numérica do validador; não recortar polígonos.
            x, y = max(0., x), max(0., y)
            X, Y = min(w, X), min(h, Y)
            caixas.append(dict(x=x, y=y, w=X - x, h=Y - y))

        # Usa a mesma regra existente; apenas sobras externas ao envelope
        # recebem crédito. Miolos não usados são material consumido.
        analise = avaliar_chapa((w, h), caixas)
        area_liquida = sum(mapa[id].area for id in ids)
        area_cobrada = analise['area_cobrada_mm2']
        if not material_cliente and area_cobrada + 1e-5 < area_liquida:
            raise ValueError('Área cobrada inferior à matéria-prima líquida.')
        if material_cliente:
            analise = {
                **analise,
                'decisao': 'material_cliente',
                'area_cobrada_mm2': 0.,
                'percentual_cobrado': 0.,
                'area_credito_mm2': 0.,
                'retalhos_candidatos': [],
                'motivo': 'Matéria-prima do cliente; cobrar somente serviços.',
            }
            area_cobrada = 0.
        peso = area_cobrada * espessura * coeficiente_comercial / 1_000_000
        custo = calcular_custo_mp(peso, preco_kg, cfg['ipi_rate'])
        analise.update(
            custo_mp_chapa=custo,
            peso_cobrado_kg=peso,
            coeficiente_comercial_kg_dm3=coeficiente_comercial,
            densidade_fisica_kg_dm3=densidade_fisica,
            criterio_valorizacao='material_cliente' if material_cliente else 'reposicao_kg_atual',
        )

        if meta['origem'] == 'estoque':
            area_estoque_bruta += w * h
            custo_mp_estoque += custo
            if meta['tipo_registro'] == 'retalho':
                custo_mp_retalho += custo
            else:
                custo_mp_chapa_estoque += custo
        elif meta['origem'] == 'compra':
            area_compra_bruta += w * h
            custo_mp_compra += custo
        else:
            area_cliente_bruta += w * h

        for id in ids:
            fonte = mapa[id]
            idx = indices[fonte.source_metadata['codigo']]
            rateios[idx] += custo * fonte.area / area_liquida
            pesos_rateados[idx] += peso * fonte.area / area_liquida

        bins.append(dict(
            id=f'chapa-{n + 1}',
            dimensao=[w, h],
            origem=meta['origem'],
            tipo_registro=meta['tipo_registro'],
            estoque_id=meta['estoque_id'],
            chapa_id=meta['chapa_id'],
            **({'identidade_estoque': meta['identidade_estoque']} if meta['origem'] == 'estoque' else {}),
            area_liquida_mm2=area_liquida,
            aproveitamento_percentual=100 * area_liquida / (w * h),
            placements=[p.model_dump() for p in ps],
            analise_cobranca=analise,
        ))

    if usados != set(mapa):
        raise ValueError('Arranjo incompleto. Posicione todas as peças antes de simular custos.')

    for i, it in enumerate(items):
        p_in = pedido.itens[i]
        it['custo_mp_override'] = rateios[i]
        canonica = canonicas[p_in.codigo]
        outer, holes = canonica.outer, canonica.holes
        it['vetor_svg'] = _contorno_para_svg(outer, holes)
        it['source_metadata'] = {
            **(it.get('source_metadata') or {}),
            'geometria': 'contorno_real',
            'outer': [list(pt) for pt in outer],
            'holes': [[list(pt) for pt in ring] for ring in holes],
            **({'origem_contorno': 'cotas_confirmadas',
                'cotas_confirmadas': p_in.cotas_confirmadas.model_dump(mode='json'),
                'tolerancia_contorno_mm': .05} if p_in.cotas_confirmadas else {}),
            'area_liquida_mm2': it['area_liquida_mm2'],
            'densidade_contorno': it['densidade_contorno'],
            'perimetro_mm': it['perimetro'],
            'entradas': it['num_entradas'],
            'usa_estoque_misto': usa_estoque,
        }
        fontes[i].update(
            area_liquida_mm2=it['area_liquida_mm2'],
            perimetro_mm=it['perimetro'],
            entradas=it['num_entradas'],
            criterio_valorizacao='material_cliente' if material_cliente else 'reposicao_kg_atual',
        )

    resultado = engine.calcular_orcamento(items, cfg)
    registrar_pesos(resultado, items, pesos_rateados)
    rascunho_habilitado = os.getenv('AGENTE_IA_RASCUNHO_CONTORNO_HABILITADO', '').lower() == 'true'
    peso_compra_bruto = 0.0 if material_cliente else area_compra_bruta * espessura * densidade_fisica / 1_000_000
    desembolso_compra_bruto = (
        0.0 if material_cliente else calcular_custo_mp(peso_compra_bruto, preco_kg, cfg['ipi_rate'])
    )
    fp = _fingerprint_contorno(pedido, bins, resultado, fontes, consumo_estoque)
    resultado.update(
        bins_utilizados=bins,
        fontes_cadastro=fontes,
        completo=True,
        simulacao_apenas=True,
        reserva_realizada=False,
        estoque_revalidado=usa_estoque,
        otimo_global_garantido=False,
        liberado_para_fabricacao=False,
        liberado_para_rascunho=rascunho_habilitado,
        fingerprint=fp,
        total_peso_cobrado_kg=sum(b['analise_cobranca']['peso_cobrado_kg'] for b in bins),
        custo_mp_estoque_reposicao=round(custo_mp_estoque, 2),
        custo_mp_chapa_estoque_reposicao=round(custo_mp_chapa_estoque, 2),
        custo_mp_retalho_reposicao=round(custo_mp_retalho, 2),
        custo_mp_compra_nova=round(custo_mp_compra, 2),
        desembolso_compra_bruto=round(desembolso_compra_bruto, 2),
        area_estoque_mm2=round(area_estoque_bruta, 2),
        area_compra_nova_mm2=round(area_compra_bruta, 2),
        area_cliente_mm2=round(area_cliente_bruta, 2),
        consumo_estoque_previsto=consumo_estoque,
    )
    return resultado, items, cfg


def simular_contorno(pedido, catalogo, *, estoque_rows=None, user_id=None):
    resultado, _, _ = simular_contorno_com_contexto(
        pedido, catalogo, estoque_rows=estoque_rows, user_id=user_id
    )
    return resultado


class CenarioFormatoContorno(Estrito):
    chapa_id: str | None = Field(default=None, min_length=1, max_length=100)
    cenario_id: str | None = Field(default=None, min_length=1, max_length=100)
    nome: str | None = Field(default=None, min_length=1, max_length=120)
    politica: str | None = Field(default=None, min_length=1, max_length=60)
    chapas: list[ChapaContorno] = Field(min_length=1, max_length=60)


class ComparacaoFormatosContorno(DadosSimulacao):
    itens: list[PecaContorno] = Field(min_length=1, max_length=20)
    cenarios: list[CenarioFormatoContorno] = Field(min_length=1, max_length=8)
    gap: float = Field(ge=.1, le=100)
    rotacoes: list[float] | None = Field(default=None, max_length=96)


def extrair_estoque_ids_comparacao(pedido: ComparacaoFormatosContorno) -> list[str]:
    return sorted({
        str(ch.estoque_id)
        for cen in pedido.cenarios
        for ch in cen.chapas
        if ch.origem == 'estoque' and ch.estoque_id
    })


def _resumir_cenario_economico(cen: CenarioFormatoContorno, sim: dict, chave_cenario: str):
    bins = sim.get('bins_utilizados') or []
    formato = list(bins[0]['dimensao']) if bins else [0.0, 0.0]
    formatos_unicos = []
    for b in bins:
        dim = list(b['dimensao'])
        if dim not in formatos_unicos:
            formatos_unicos.append(dim)

    area_bruta_total = sum(float(b['dimensao'][0]) * float(b['dimensao'][1]) for b in bins)
    area_estoque = sum(float(b['dimensao'][0]) * float(b['dimensao'][1]) for b in bins if b.get('origem') == 'estoque')
    area_compra = sum(float(b['dimensao'][0]) * float(b['dimensao'][1]) for b in bins if b.get('origem') == 'compra')
    area_liquida = sum(float(b.get('area_liquida_mm2', 0.0)) for b in bins)
    area_credito = sum(float((b.get('analise_cobranca') or {}).get('area_credito_mm2', 0.0)) for b in bins)
    area_cobrada = sum(float((b.get('analise_cobranca') or {}).get('area_cobrada_mm2', 0.0)) for b in bins)
    retalhos = [
        {**r, 'chapa_indice': idx + 1}
        for idx, b in enumerate(bins)
        for r in ((b.get('analise_cobranca') or {}).get('retalhos_candidatos') or [])
    ]
    chapas_est_int = sum(1 for b in bins if b.get('origem') == 'estoque' and b.get('tipo_registro') == 'inteira')
    chapas_est_ret = sum(1 for b in bins if b.get('origem') == 'estoque' and b.get('tipo_registro') == 'retalho')
    chapas_novas = sum(1 for b in bins if b.get('origem') == 'compra')
    area_cliente = sum(float(b['dimensao'][0]) * float(b['dimensao'][1]) for b in bins if b.get('origem') == 'cliente')
    chapas_cliente = sum(1 for b in bins if b.get('origem') == 'cliente')
    aprov_liq = (100.0 * area_liquida / area_bruta_total) if area_bruta_total > 0 else 0.0
    aprov_cob = (100.0 * area_liquida / area_cobrada) if area_cobrada > 0 else 0.0

    return {
        'cenario_id': chave_cenario,
        'chapa_id': str(cen.chapa_id) if cen.chapa_id is not None else chave_cenario,
        'nome': cen.nome,
        'politica': cen.politica,
        'formato': formato,
        'formatos_utilizados': formatos_unicos,
        'completo': bool(sim.get('completo')),
        'quantidade_chapas': len(bins),
        'chapas_estoque_inteiras': chapas_est_int,
        'chapas_estoque_retalhos': chapas_est_ret,
        'chapas_compra_nova': chapas_novas,
        'chapas_cliente': chapas_cliente,
        'area_comprada_mm2': round(area_bruta_total, 2),
        'area_bruta_total_mm2': round(area_bruta_total, 2),
        'area_estoque_mm2': round(area_estoque, 2),
        'area_compra_nova_mm2': round(area_compra, 2),
        'area_cliente_mm2': round(area_cliente, 2),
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
        'custo_mp_estoque_reposicao': round(float(sim.get('custo_mp_estoque_reposicao', 0.0)), 2),
        'custo_mp_chapa_estoque_reposicao': round(float(sim.get('custo_mp_chapa_estoque_reposicao', 0.0)), 2),
        'custo_mp_retalho_reposicao': round(float(sim.get('custo_mp_retalho_reposicao', 0.0)), 2),
        'custo_mp_compra_nova': round(float(sim.get('custo_mp_compra_nova', 0.0)), 2),
        'desembolso_compra_bruto': round(float(sim.get('desembolso_compra_bruto', 0.0)), 2),
        'custo_fabricacao': round(float(sim.get('total_fabricacao', 0.0)), 2),
        'preco_venda': round(float(sim.get('total_preco', 0.0)), 2),
        'total_tributos': round(float(sim.get('total_tributos', 0.0)), 2),
        'total_comissao': round(float(sim.get('total_comissao', 0.0)), 2),
        'total_nf': round(float(sim.get('total_nf', 0.0)), 2),
        'consumo_estoque_previsto': sim.get('consumo_estoque_previsto') or [],
        'simulacao': sim,
    }


def comparar_formatos_economico(pedido: ComparacaoFormatosContorno, catalogo, *, estoque_rows=None, user_id=None):
    """Compara economicamente múltiplos formatos comerciais e/ou cenários mistos de estoque + compra.

    Reutiliza integralmente simular_contorno, PlacementValidator, avaliar_chapa e CalculoEngine.
    Compara pelo menor custo comercial final (Total NF), destacando explicitamente divergências
    em relação à menor área bruta e ao maior aproveitamento geométrico.
    """
    chaves = []
    for idx, cen in enumerate(pedido.cenarios):
        chave = cen.cenario_id or cen.politica or cen.chapa_id or f'cenario-{idx + 1}'
        chaves.append(str(chave))
    if len(set(chaves)) != len(chaves):
        raise ValueError('Formatos ou cenários repetidos na comparação econômica.')

    avaliados = []
    for cen, chave in zip(pedido.cenarios, chaves):
        if cen.chapa_id is not None:
            itens_fmt = [it.model_copy(update={'chapa_id': cen.chapa_id}) for it in pedido.itens]
        else:
            usa_compra_sem_id = any(ch.origem == 'compra' and not ch.chapa_id for ch in cen.chapas)
            itens_fmt = (
                list(pedido.itens)
                if usa_compra_sem_id
                else [it.model_copy(update={'chapa_id': None}) for it in pedido.itens]
            )
        sim_req = SimulacaoContorno(
            estado=pedido.estado,
            margem=pedido.margem,
            ipi=pedido.ipi,
            comissao=pedido.comissao,
            reserva_tecnica_pct=pedido.reserva_tecnica_pct,
            itens=itens_fmt,
            chapas=cen.chapas,
            gap=pedido.gap,
            rotacoes=pedido.rotacoes,
        )
        sim = simular_contorno(sim_req, catalogo, estoque_rows=estoque_rows, user_id=user_id)
        avaliados.append(_resumir_cenario_economico(cen, sim, chave))

    melhor_eco = min(
        range(len(avaliados)),
        key=lambda i: (
            not avaliados[i]['completo'],
            avaliados[i]['total_nf'],
            avaliados[i]['custo_aquisicao_mp'],
            avaliados[i]['area_cobrada_mm2'],
            avaliados[i]['desembolso_compra_bruto'],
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
    melhor_aprov = min(
        range(len(avaliados)),
        key=lambda i: (
            not avaliados[i]['completo'],
            -avaliados[i]['aproveitamento_liquido_percentual'],
            avaliados[i]['quantidade_chapas'],
        ),
    )
    pior_nf = max(a['total_nf'] for a in avaliados)
    nf_bruta = avaliados[melhor_bruta]['total_nf']
    mp_bruta = avaliados[melhor_bruta]['custo_aquisicao_mp']
    nf_aprov = avaliados[melhor_aprov]['total_nf']
    mp_aprov = avaliados[melhor_aprov]['custo_aquisicao_mp']
    nf_eco = avaliados[melhor_eco]['total_nf']
    mp_eco = avaliados[melhor_eco]['custo_aquisicao_mp']

    for idx, item in enumerate(avaliados):
        item['melhor_economico'] = idx == melhor_eco
        item['melhor_area_bruta'] = idx == melhor_bruta
        item['melhor_aproveitamento'] = idx == melhor_aprov
        item['economia_vs_pior_nf'] = round(pior_nf - item['total_nf'], 2)
        item['diferenca_vs_melhor_nf'] = round(item['total_nf'] - nf_eco, 2)

    divergente_bruta = melhor_eco != melhor_bruta
    divergente_aprov = melhor_eco != melhor_aprov
    return {
        'melhor_indice_economico': melhor_eco,
        'melhor_indice_area_bruta': melhor_bruta,
        'melhor_indice_aproveitamento': melhor_aprov,
        'divergencia_menor_area_bruta': divergente_bruta,
        'divergencia_maior_aproveitamento': divergente_aprov,
        'economia_vs_menor_area_bruta_nf': round(nf_bruta - nf_eco, 2),
        'economia_vs_menor_area_bruta_mp': round(mp_bruta - mp_eco, 2),
        'economia_vs_maior_aproveitamento_nf': round(nf_aprov - nf_eco, 2),
        'economia_vs_maior_aproveitamento_mp': round(mp_aprov - mp_eco, 2),
        'cenarios': avaliados,
        'criterio': (
            'Menor custo comercial final (Total NF) entre soluções completas validadas, '
            'valorizando chapas novas, chapas de estoque e retalhos próprios pelo preço atual de reposição/kg '
            'com crédito conservador de retalhos externos. Heurístico; não garante ótimo global.'
        ),
        'simulacao_apenas': True,
        'reserva_realizada': False,
        'otimo_global_garantido': False,
        'liberado_para_fabricacao': False,
        'liberado_para_rascunho': False,
    }
