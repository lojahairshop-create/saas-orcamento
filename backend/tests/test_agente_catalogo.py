import pytest
from app.agente_ia.catalogo import candidatos, preparar, Simulacao


class Engine:
    def get_densidade(self, material):
        return 7.86


def entrada(**kw):
    p=dict(codigo='P1',descricao='Chapa',material_desenho='INOX A 304',material_id='m1',chapa_id='c1',
           espessura=3.,largura=100.,comprimento=200.,quantidade=10,perimetro=600.,entradas=1,setup_lote_min=20.,
           desenho_conferido=True,chapa_plana_somente_laser=True,preco_chapa_conferido=True)
    return Simulacao(itens=[p|kw],estado='SP',margem=.35,ipi=.05,comissao=.03)


def cat():
    return dict(materiais=[dict(id='m1',nome='INOX',tipo='A 304',preco_kg=30,densidade=7.86)],
                chapas=[dict(id='c1',largura=1000,comprimento=2000)],
                laser=[dict(id='l1',material='INOX',espessura=3,avanco=3000,peck=.2)],
                custos=[dict(operacao='CORTE LASER',custo_hora=350),dict(operacao='SET-UP',custo_hora=100)])


def test_cadastro_e_setup():
    items,cfg,src=preparar(entrada(),cat(),Engine())
    assert items[0]['preco_kg']==30 and items[0]['operacoes'][0]['tempo_min']==2
    assert cfg['parametros_laser']['INOX'][3]==(3000,.2)
    assert src[0]['setup_lote_min']==20


def test_material_cliente():
    items,_,_=preparar(entrada(material_cliente=True),cat(),Engine())
    assert items[0]['preco_kg']==0 and items[0]['beneficiamento']


@pytest.mark.parametrize('campo,valor',[('material_desenho','INOX 316'),('espessura',4.),('perimetro',599.),('material_id','inexistente')])
def test_nao_inventa(campo,valor):
    with pytest.raises(ValueError): preparar(entrada(**{campo:valor}),cat(),Engine())


def test_sem_custo_laser():
    c=cat(); c['custos']=[]
    with pytest.raises(ValueError): preparar(entrada(),c,Engine())


@pytest.mark.parametrize("material,liga,densidade,coef", [
    ("INOX", "A 304", 7.86, 8.2), ("ALUMÍNIO", "5052", 2.71, 3.2),
])
def test_densidade_fisica_e_coeficiente_comercial_independentes(material, liga, densidade, coef):
    from app.agente_ia.catalogo import simular
    c=cat()
    c['materiais'][0].update(nome=material,tipo=liga,densidade=densidade)
    c['laser'][0]['material']=material
    p=entrada(material_desenho=f"{material} {liga}")
    r=simular(p,c)
    assert r['completo']
    pesos=r['items_calculados'][0]['pesos']
    assert pesos['densidade_fisica_kg_dm3']==densidade
    assert pesos['coeficiente_comercial_kg_dm3']==coef
    assert r['total_peso_fisico_kg']==pytest.approx(100*200*3*10*densidade/1e6)
    assert r['total_peso_cobrado_kg']==pytest.approx(sum(b['analise_cobranca']['peso_cobrado_kg'] for b in r['bins_utilizados']))
    assert r['total_peso_cobrado_kg']==pytest.approx(pesos['peso_cobrado_kg'])
    c['materiais'][0]['densidade']=densidade+.01
    outro=simular(p,c)
    assert outro['total_peso_fisico_kg'] > r['total_peso_fisico_kg']
    assert outro['total_nf']==r['total_nf']
    assert outro['total_custo_mp']==r['total_custo_mp']
    assert outro['fingerprint']!=r['fingerprint']
    cliente=simular(entrada(material_desenho=f"{material} {liga}",material_cliente=True),c)
    assert cliente['total_peso_cobrado_kg']==cliente['total_custo_mp']==0
    assert cliente['total_peso_fisico_kg']>0


@pytest.mark.parametrize("densidade", [0, None, float("nan")])
def test_densidade_invalida(densidade):
    c=cat(); c['materiais'][0]['densidade']=densidade
    with pytest.raises(ValueError): preparar(entrada(),c,Engine())


def test_tipo_generico_nao_seleciona_liga():
    assert candidatos('INOX',cat()['materiais'])==[]


def test_operacoes_adicionais():
    pedido=entrada(blank_retangular_conferido=True,operacoes=[dict(nome='DOBRA',tempo_min=2.,base='unitario'),
        dict(nome='SOLDA',tempo_min=30.,base='lote')])
    c=cat(); c['custos'] += [dict(operacao='DOBRA',custo_hora=100),dict(operacao='SOLDA',custo_hora=180)]
    items,_,fontes=preparar(pedido,c,Engine())
    assert [o['nome'] for o in items[0]['operacoes']]==['SET-UP','DOBRA','SOLDA']
    assert items[0]['operacoes'][2]['tempo_min']==3.
    assert fontes[0]['operacoes'][1]['custo_lote']==90


def test_operacao_sem_blank_confirmado():
    with pytest.raises(ValueError):
        preparar(entrada(operacoes=[dict(nome='DOBRA',tempo_min=2.,base='unitario')]),cat(),Engine())


def test_peso_do_formulario_manual_nao_e_snapshot_conferido():
    from app.orcamentos.service import _build_item_response
    from app.calculo.engine import CalculoEngine
    itens, config, _ = preparar(entrada(), cat(), CalculoEngine())
    item = itens[0]
    item["source_metadata"]["pesos"]["peso_cobrado_kg"] = 1
    calc = CalculoEngine().calcular_item(item, config)
    res = _build_item_response(item, calc, item["operacoes"])
    assert "pesos" not in res.source_metadata
    assert res.source_metadata["codigo"] == "P1"


def _divergencias(**kw):
    return dict(campos=['material','espessura'],material_lista='INOX A 316',espessura_lista_mm=2.,
                material_confirmado='INOX A 304',espessura_confirmada_mm=3.,evidencia_pedido='P1 2 mm / 316',
                evidencia_desenho='P1 Rev B, 3 mm / 304',justificativa='Cliente confirmou Rev B.',confirmado=True) | kw


def test_registro_divergencias_faz_parte_da_previa_e_rascunho():
    from app.agente_ia.catalogo import simular
    from app.agente_ia.rascunho import montar
    from test_agente_rascunho import pedido
    p=entrada(conferencia_divergencias=_divergencias())
    outro=entrada(conferencia_divergencias=_divergencias(justificativa="Confirmação por e-mail."))
    r=simular(p,cat())
    assert r['total_nf']==simular(outro,cat())['total_nf']
    assert r['fingerprint']!=simular(outro,cat())['fingerprint']
    _,ctx=montar(pedido().model_copy(update={'simulacao':p,'fingerprint':r['fingerprint']}),cat(),Engine())
    metadados=ctx['itens'][0]['source_metadata']['conferencia_divergencias']
    assert metadados==_divergencias() and ctx['itens'][0]['quantidade']==10


@pytest.mark.parametrize('patch',[{'confirmado':False},{'justificativa':' '},{'campos':['material','material']},
                                   {'material_confirmado':'INOX A 316'},{'espessura_confirmada_mm':2.},
                                   {'evidencia_desenho':' '}, {'espessura_confirmada_mm':4.}])
def test_rejeita_aceite_divergencia_incoerente(patch):
    with pytest.raises(ValueError):
        entrada(conferencia_divergencias=_divergencias(**patch))


def test_hash_legado_sem_novo_campo_preservado():
    import hashlib,json
    from app.agente_ia.rascunho import hash_pedido
    from test_agente_rascunho import pedido
    p=pedido()
    dados=p.model_dump(mode='json')
    dados['simulacao']['itens'][0].pop('conferencia_divergencias')
    esperado=hashlib.sha256(json.dumps(dados,sort_keys=True,ensure_ascii=False,allow_nan=False).encode()).hexdigest()
    assert hash_pedido(p)==esperado
