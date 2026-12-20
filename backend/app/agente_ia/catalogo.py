"""Consulta e simulação explícita. Não grava orçamentos nem altera cadastros."""
import math
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from .regras import material_norm, RevisaoPlanificacaoComercial
from app.calculo.planificacao import avaliar_recortes_blank
from app.calculo.pesos import estimar_peso_fisico
from fastapi import HTTPException
from .roteiro import OperacaoConferida, preparar_operacoes

UFS = {'AC','AL','AP','AM','BA','CE','DF','ES','GO','MA','MT','MS','MG','PA','PB','PR','PE','PI','RJ','RN','RS','RO','RR','SC','SP','SE','TO'}


def numero(v, *, zero=False):
    try:
        n = float(v)
    except (TypeError, ValueError):
        raise ValueError('Valor de cadastro ausente ou inválido.') from None
    if not math.isfinite(n) or n < 0 or (n == 0 and not zero):
        raise ValueError('Valor de cadastro ausente ou inválido.')
    return n


def candidatos(material, materiais):
    """Correspondência textual estrita, sem trocar liga ou norma."""
    chave = material_norm(material)
    if not chave:
        return []
    return [m for m in materiais if chave in {
        material_norm(m.get('tipo')), material_norm(f"{m.get('nome','')} {m.get('tipo','')}"),
    }]


def unico(rows, mensagem):
    if len(rows) != 1:
        raise ValueError(mensagem)
    return rows[0]


class Estrito(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False, strict=True)


class DadosComerciaisPeca(Estrito):
    codigo: str = Field(min_length=1, max_length=120)
    descricao: str = Field(min_length=1, max_length=250)
    material_desenho: str = Field(min_length=1, max_length=120)
    revisao: str | None = Field(default=None, max_length=80)
    arquivo: str | None = Field(default=None, max_length=180)
    material_id: str = Field(min_length=1, max_length=100)
    chapa_id: str = Field(min_length=1, max_length=100)
    espessura: float = Field(gt=0, le=100)
    quantidade: int = Field(gt=0, le=500)
    setup_lote_min: float = Field(ge=0, le=10000)
    material_cliente: bool = False
    desenho_conferido: Literal[True]
    operacoes: list[OperacaoConferida] = Field(default_factory=list, max_length=30)
    custo_extra_lote: float = Field(default=0.0, ge=0, le=1_000_000)
    custo_extra_descricao: str | None = Field(default=None, max_length=200)
    preco_chapa_conferido: Literal[True]


class ConferenciaDivergencias(Estrito):
    """Registro do aceite humano: desenho vigente define requisitos técnicos."""
    campos: list[Literal['material', 'espessura']] = Field(min_length=1, max_length=2)
    material_lista: str | None = Field(max_length=120)
    espessura_lista_mm: float | None
    material_confirmado: str = Field(min_length=1, max_length=120)
    espessura_confirmada_mm: float = Field(gt=0, le=100)
    evidencia_pedido: str = Field(min_length=1, max_length=1000)
    evidencia_desenho: str = Field(min_length=1, max_length=1000)
    justificativa: str = Field(min_length=1, max_length=500)
    confirmado: Literal[True]

    @model_validator(mode='after')
    def validar(self):
        if len(set(self.campos)) != len(self.campos) or not all(
            v.strip() for v in (self.material_confirmado, self.evidencia_pedido, self.evidencia_desenho, self.justificativa)
        ):
            raise ValueError('Confira a fonte e justifique a resolução das divergências.')
        esperados = set()
        if material_norm(self.material_lista) and material_norm(self.material_lista) != material_norm(self.material_confirmado):
            esperados.add('material')
        if self.espessura_lista_mm is not None and self.espessura_lista_mm != self.espessura_confirmada_mm:
            esperados.add('espessura')
        if set(self.campos) != esperados:
            raise ValueError('O registro deve incluir todas e somente as divergências demonstradas.')
        return self


class PecaConferida(DadosComerciaisPeca):
    largura: float = Field(gt=0, le=20000)
    comprimento: float = Field(gt=0, le=20000)
    perimetro: float = Field(gt=0, le=1000000)
    entradas: int = Field(gt=0, le=10000)
    # Compatibilidade com a prévia anterior; novo cliente confirma o blank.
    chapa_plana_somente_laser: Literal[True] | None = None
    blank_retangular_conferido: Literal[True] | None = None
    planificacao_conferida: RevisaoPlanificacaoComercial | None = None
    conferencia_divergencias: ConferenciaDivergencias | None = None

    @model_validator(mode='after')
    def conferir_divergencias(self):
        r = self.conferencia_divergencias
        if r is not None and (material_norm(r.material_confirmado) != material_norm(self.material_desenho)
                              or r.espessura_confirmada_mm != self.espessura):
            raise ValueError('Material ou espessura mudaram após a conferência das divergências.')
        return self


class DadosSimulacao(Estrito):
    estado: str
    margem: float = Field(ge=0, le=2)
    ipi: float = Field(ge=0, le=.5)
    comissao: float = Field(ge=0, le=.5)
    reserva_tecnica_pct: float = Field(default=0.0, ge=0, le=0.5)


class Simulacao(DadosSimulacao):
    itens: list[PecaConferida] = Field(min_length=1, max_length=50)


def conferir_planificacao_comercial(peca, resolver):
    revisao = peca.planificacao_conferida
    pedido = revisao.pedido
    if not peca.blank_retangular_conferido or (
        material_norm(pedido.material) != material_norm(peca.material_desenho)
        or pedido.espessura_mm != peca.espessura
    ):
        raise ValueError(f'{peca.codigo}: material, espessura ou blank divergem da planificação confirmada.')
    if resolver is None:
        raise ValueError('Revisão de planificação indisponível.')
    calculado = resolver(pedido)
    if calculado.get('status') != 'conferir':
        raise HTTPException(409, f'{peca.codigo}: planificação pendente; recalcule antes de continuar. {calculado.get("motivo", "")}')
    if calculado.get('fingerprint_planificacao') != revisao.fingerprint_planificacao:
        raise HTTPException(409, f'{peca.codigo}: parâmetros ou dados da planificação mudaram. Recalcule e confira.')
    for campo in ('largura', 'comprimento'):
        if not math.isclose(getattr(peca, campo), calculado[campo+'_mm'], rel_tol=0., abs_tol=1e-6):
            raise HTTPException(409, f'{peca.codigo}: dimensões da planificação mudaram. Recalcule e confira.')
    if revisao.recortes_completos:
        # A lista vazia só significa peça sem furos quando confirmada explicitamente.
        metricas, erro = avaliar_recortes_blank(
            calculado['largura_mm'], calculado['comprimento_mm'], pedido.espessura_mm,
            calculado.get('dobras_resolvidas', []), pedido.recortes_furos)
        if erro:
            raise ValueError(f'{peca.codigo}: {erro}')
        if not math.isclose(peca.perimetro, metricas['perimetro_blank_mm'], rel_tol=0., abs_tol=0.0001) or peca.entradas != metricas['entradas_laser']:
            raise HTTPException(409, f'{peca.codigo}: perímetro ou entradas divergentes. Recalcule a revisão.')
        if not (0 < metricas['area_liquida_blank_mm2'] and 0 < metricas['perimetro_blank_mm'] <= 1_000_000 and 1 <= metricas['entradas_laser'] <= 10_000):
            raise ValueError(f'{peca.codigo}: métricas do blank fora dos limites comerciais.')
        calculado = {**calculado, **metricas}
    return calculado


def preparar(pedido, catalogo, engine, *, geometrias=None, resolver_planificacao=None, chapa_referencia=None):
    # geometrias só pode vir do serviço de contornos já validado, não do
    # payload da prévia retangular nem do fluxo de salvamento existente.
    contorno = geometrias is not None
    if pedido.estado not in UFS:
        raise ValueError('UF inválida.')
    if sum(p.quantidade for p in pedido.itens)>500:
        raise ValueError('Prévia limitada a 500 peças por solicitação.')
    if len({p.codigo.strip().upper() for p in pedido.itens}) != len(pedido.itens):
        raise ValueError('Códigos duplicados; confira as quantidades.')
    items, params, custos, fontes = [], {}, {}, []
    laser = unico([r for r in catalogo['custos'] if r['operacao']=='CORTE LASER'], 'Cadastre um único custo/hora de corte laser.')
    custos['CORTE LASER'] = numero(laser['custo_hora'])
    for p in pedido.itens:
        planificacao = None
        if contorno:
            g=geometrias[p.codigo]
            x,y,X,Y=g.bounds
            largura,comprimento=X-x,Y-y
            perimetro,entradas=g.length,1+len(g.interiors)
            if not (0<largura<=20000 and 0<comprimento<=20000 and 0<perimetro<=1000000):
                raise ValueError(f'{p.codigo}: geometria fora dos limites da prévia.')
        else:
            if not (p.blank_retangular_conferido or p.chapa_plana_somente_laser):
                raise ValueError(f'{p.codigo}: confirme a geometria retangular planificada.')
            if p.operacoes and not p.blank_retangular_conferido:
                raise ValueError(f'{p.codigo}: confirme o blank antes de acrescentar processos.')
            largura,comprimento,perimetro,entradas=p.largura,p.comprimento,p.perimetro,p.entradas
            if p.planificacao_conferida is not None:
                planificacao = conferir_planificacao_comercial(p, resolver_planificacao)
                if p.planificacao_conferida.recortes_completos:
                    perimetro, entradas = planificacao['perimetro_blank_mm'], planificacao['entradas_laser']
        m = unico([r for r in catalogo['materiais'] if str(r['id'])==p.material_id], 'Material não encontrado.')
        if m not in candidatos(p.material_desenho, catalogo['materiais']):
            raise ValueError(f'{p.codigo}: material do cadastro não corresponde à especificação escrita no desenho.')
        if contorno and p.chapa_id is None:
            if chapa_referencia is None:
                raise ValueError('Formato de chapa não encontrado.')
            w, h = numero(chapa_referencia[0]), numero(chapa_referencia[1])
        else:
            chapa = unico([r for r in catalogo['chapas'] if str(r['id'])==p.chapa_id], 'Formato de chapa não encontrado.')
            w,h = numero(chapa['largura']),numero(chapa['comprimento'])
        preco = 0.0 if p.material_cliente else numero(m['preco_kg'])
        densidade = numero(m['densidade'])
        # Densidade física vem da liga confirmada; coeficiente de cobrança
        # permanece o legado da categoria, por decisão comercial explícita.
        densidade_motor = engine.get_densidade(m['nome'])
        if not contorno and not (planificacao and p.planificacao_conferida.recortes_completos) and perimetro < 2*(largura+comprimento):
            raise ValueError(f'{p.codigo}: perímetro incompatível com a peça retangular confirmada.')
        laser_p = unico([r for r in catalogo['laser'] if r['material']==m['nome'] and float(r['espessura'])==p.espessura],
                        f'{p.codigo}: parâmetro laser exato por material e espessura ausente ou duplicado.')
        params.setdefault(m['nome'],{})[p.espessura] = (numero(laser_p['avanco']),numero(laser_p['peck'],zero=True))
        ops=[]
        if p.setup_lote_min>0:
            setup = unico([r for r in catalogo['custos'] if r['operacao']=='SET-UP'], 'Cadastre um único custo/hora de SET-UP.')
            custos['SET-UP']=numero(setup['custo_hora'])
            # O engine multiplica tempo unitário pela quantidade: dividir o setup do lote uma vez.
            ops.append(dict(nome='SET-UP',tempo_min=p.setup_lote_min/p.quantidade,custo_hora=custos['SET-UP']))
        adicionais, fontes_ops = preparar_operacoes(p.operacoes,p.quantidade,catalogo['custos'])
        ops.extend(adicionais)
        items.append(dict(descricao=f'{p.codigo} - {p.descricao}',material=m['nome'],tipo_material=m['tipo'],
            espessura=p.espessura,largura=largura,comprimento=comprimento,perimetro=perimetro,num_entradas=entradas,
            quantidade=p.quantidade,chapa_l=w,chapa_c=h,preco_kg=preco,margem_lucro=pedido.margem,taxa_comissao=pedido.comissao,
            beneficiamento=p.material_cliente,origem_material='cliente' if p.material_cliente else 'chapa_inteira',operacoes=ops,
            **({'custo_extra': p.custo_extra_lote / p.quantidade} if p.custo_extra_lote > 0 else {}),
            source_metadata=dict(codigo=p.codigo,revisao=p.revisao,arquivo=p.arquivo,origem='agente_ia',conferencia='operador',
                                 **({'custo_extra_lote': p.custo_extra_lote} if p.custo_extra_lote > 0 else {}),
                                 **({'custo_extra_descricao': p.custo_extra_descricao.strip()} if p.custo_extra_lote > 0 and p.custo_extra_descricao and p.custo_extra_descricao.strip() else {}),
                                 **({'reserva_tecnica_pct': pedido.reserva_tecnica_pct} if pedido.reserva_tecnica_pct > 0 else {}))))
        if not contorno and p.conferencia_divergencias is not None:
            items[-1]['source_metadata']['conferencia_divergencias'] = p.conferencia_divergencias.model_dump()
        if contorno:
            items[-1].update(area_liquida_mm2=g.area,densidade_contorno=densidade)
        if planificacao:
            completa = p.planificacao_conferida.recortes_completos
            items[-1]['source_metadata'].update(
                geometria='blank_planificado_analitico', posicionamento_recortes_validado=False,
                planificacao=p.planificacao_conferida.model_dump(mode='json'),
                resultado_planificacao=planificacao)
            if completa:
                # O nesting continua retangular. O motor calcula peso líquido
                # analítico usando o MESMO custo de MP rateado por chapa.
                items[-1].update(area_liquida_mm2=min(largura*comprimento, planificacao['area_liquida_blank_mm2']),densidade_contorno=densidade)
        area_fisica = items[-1].get('area_liquida_mm2', largura*comprimento)
        metodo_area = ('contorno_real' if contorno else
                       'blank_recortes_confirmados' if planificacao and p.planificacao_conferida.recortes_completos
                       else 'blank_retangular')
        items[-1]['source_metadata']['pesos'] = estimar_peso_fisico(
            area_fisica, p.espessura, p.quantidade, densidade, densidade_motor, metodo_area)
        fontes.append(dict(codigo=p.codigo,material_id=p.material_id,chapa_id=p.chapa_id,preco_kg=preco,densidade=densidade,
                           densidade_fisica_kg_dm3=densidade,coeficiente_comercial_kg_dm3=densidade_motor,
                           parametro_laser_id=laser_p['id'],custo_hora_laser=custos['CORTE LASER'],setup_lote_min=p.setup_lote_min,operacoes=fontes_ops,
                           **({'custo_extra_lote': p.custo_extra_lote} if p.custo_extra_lote > 0 else {})))
    cfg=dict(estado=pedido.estado,tipo_venda='pecas',ipi_rate=pedido.ipi,usar_nesting_2d=False,parametros_laser=params,custos_operacao=custos,pesos_separados=True,
             **({'reserva_tecnica_pct': pedido.reserva_tecnica_pct} if pedido.reserva_tecnica_pct > 0 else {}))
    return items,cfg,fontes


def simular(pedido, catalogo, *, resolver_planificacao=None):
    from app.calculo.engine import CalculoEngine
    from app.orcamentos.nesting_review import calculate_review
    items,cfg,fontes=preparar(pedido,catalogo,CalculoEngine(),resolver_planificacao=resolver_planificacao)
    # Preview only. Engine tax and sale formula remain the legacy commercial method.
    r=calculate_review(items,cfg,'inteligente')
    r['fontes_cadastro']=fontes
    r['simulacao_apenas']=True
    return r


class ComparacaoFormatosRetangular(DadosSimulacao):
    itens: list[PecaConferida] = Field(min_length=1, max_length=50)
    chapa_ids: list[str] = Field(min_length=1, max_length=4)


def comparar_formatos_retangulares(pedido: ComparacaoFormatosRetangular, catalogo, *, resolver_planificacao=None):
    """Compara economicamente formatos comerciais para lotes retangulares conferidos.

    Reutiliza integralmente simular() e a política conservadora de retalhos externos.
    """
    if len(set(pedido.chapa_ids)) != len(pedido.chapa_ids):
        raise ValueError('Formatos de chapa repetidos na comparação econômica.')
    if len({(p.material_id, p.espessura, p.material_cliente) for p in pedido.itens}) != 1:
        raise ValueError('Comparação de formatos exige lote homogêneo (mesmo material, espessura e origem).')

    cenarios = []
    for cid in pedido.chapa_ids:
        itens_fmt = [it.model_copy(update={'chapa_id': cid}) for it in pedido.itens]
        sim_req = Simulacao(
            estado=pedido.estado,
            margem=pedido.margem,
            ipi=pedido.ipi,
            comissao=pedido.comissao,
            reserva_tecnica_pct=pedido.reserva_tecnica_pct,
            itens=itens_fmt,
        )
        r = simular(sim_req, catalogo, resolver_planificacao=resolver_planificacao)
        chapa_row = unico([c for c in catalogo['chapas'] if str(c['id']) == cid], 'Formato de chapa não encontrado.')
        w, h = numero(chapa_row['largura']), numero(chapa_row['comprimento'])
        bins = r.get('bins_utilizados') or []
        completo = bool(r.get('completo'))
        area_comprada = len(bins) * w * h
        area_liquida = sum(
            (float(calc['area']) * 1_000_000 if it.planificacao_conferida and it.planificacao_conferida.recortes_completos else float(it.largura) * float(it.comprimento)) * int(it.quantidade)
            for it, calc in zip(pedido.itens, r['items_calculados'])
        ) if completo else sum(
            sum(float(p['w']) * float(p['h']) for p in (b.get('nesting_result') or {}).get('pecas_posicionadas', []))
            for b in bins
        )
        area_credito = sum(float((b.get('analise_cobranca') or {}).get('area_credito_mm2', 0.0)) for b in bins)
        area_cobrada = sum(float((b.get('analise_cobranca') or {}).get('area_cobrada_mm2', 0.0)) for b in bins)
        retalhos = [
            {**ret, 'chapa_indice': idx + 1}
            for idx, b in enumerate(bins)
            for ret in ((b.get('analise_cobranca') or {}).get('retalhos_candidatos') or [])
        ]
        cenarios.append({
            'chapa_id': str(cid),
            'formato': [w, h],
            'completo': completo,
            'quantidade_chapas': len(bins),
            'area_comprada_mm2': round(area_comprada, 2),
            'area_liquida_mm2': round(area_liquida, 2),
            'area_credito_retalho_mm2': round(area_credito, 2),
            'area_cobrada_mm2': round(area_cobrada, 2),
            'aproveitamento_liquido_percentual': round((100.0 * area_liquida / area_comprada) if area_comprada > 0 else 0.0, 2),
            'aproveitamento_cobrado_percentual': round((100.0 * area_liquida / area_cobrada) if area_cobrada > 0 else 0.0, 2),
            'retalhos_aproveitaveis_count': len(retalhos),
            'retalhos_candidatos': retalhos,
            'custo_aquisicao_mp': round(float(r.get('total_custo_mp', 0.0)), 2) if completo else None,
            'custo_fabricacao': round(float(r.get('total_fabricacao', 0.0)), 2) if completo else None,
            'preco_venda': round(float(r.get('total_preco', 0.0)), 2) if completo else None,
            'total_nf': round(float(r.get('total_nf', 0.0)), 2) if completo else None,
            'simulacao': r,
        })

    melhor_eco = min(
        range(len(cenarios)),
        key=lambda i: (
            not cenarios[i]['completo'],
            cenarios[i]['total_nf'] if cenarios[i]['total_nf'] is not None else float('inf'),
            cenarios[i]['custo_aquisicao_mp'] if cenarios[i]['custo_aquisicao_mp'] is not None else float('inf'),
            cenarios[i]['area_cobrada_mm2'],
            cenarios[i]['quantidade_chapas'],
            cenarios[i]['area_comprada_mm2'],
        ),
    )
    melhor_bruta = min(
        range(len(cenarios)),
        key=lambda i: (
            not cenarios[i]['completo'],
            cenarios[i]['area_comprada_mm2'],
            cenarios[i]['quantidade_chapas'],
        ),
    )
    completos = [c for c in cenarios if c['completo']]
    nf_eco = cenarios[melhor_eco]['total_nf'] if cenarios[melhor_eco]['completo'] else None
    nf_bruta = cenarios[melhor_bruta]['total_nf'] if cenarios[melhor_bruta]['completo'] else None
    mp_eco = cenarios[melhor_eco]['custo_aquisicao_mp'] if cenarios[melhor_eco]['completo'] else None
    mp_bruta = cenarios[melhor_bruta]['custo_aquisicao_mp'] if cenarios[melhor_bruta]['completo'] else None

    for idx, c in enumerate(cenarios):
        c['melhor_economico'] = idx == melhor_eco and c['completo']
        c['melhor_area_bruta'] = idx == melhor_bruta and c['completo']

    return {
        'melhor_indice_economico': melhor_eco,
        'melhor_indice_area_bruta': melhor_bruta,
        'completo': bool(completos),
        'divergencia_menor_area_bruta': bool(completos) and melhor_eco != melhor_bruta,
        'economia_vs_menor_area_bruta_nf': round(nf_bruta - nf_eco, 2) if (nf_bruta is not None and nf_eco is not None) else 0.0,
        'economia_vs_menor_area_bruta_mp': round(mp_bruta - mp_eco, 2) if (mp_bruta is not None and mp_eco is not None) else 0.0,
        'cenarios': cenarios,
        'criterio': 'Menor custo comercial final (Total NF) entre soluções completas, considerando crédito conservador de retalhos externos.',
        'simulacao_apenas': True,
    }
