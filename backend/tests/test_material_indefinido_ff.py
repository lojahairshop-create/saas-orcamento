"""Material em branco não vira aço carbono durante a conversão do orçamento."""
import pytest
from test_politica_orcamentista import item,resposta,componente
from app.agente_ia.chat_orcamentista import _normalizar_categoria_material,consolidar_calculo_ff
from app.agente_ia.qualidade_orcamentista import material_indefinido
from app.orcamentos.schemas import OrcamentoCreate
from app.orcamentos.service import _item_create_to_dict
from app.calculo.engine import CalculoEngine


@pytest.mark.parametrize('valor',['',None,'NÃO ESPECIFICADO','Material não informado','A definir','N/A','Aço carbono (hipótese)'])
def test_ausencia_nao_e_categoria_confirmada(valor):
    assert material_indefinido(valor)
    assert _normalizar_categoria_material(valor)=='NÃO ESPECIFICADO'


@pytest.mark.parametrize('entrada,esperado',[
    ('INOX AISI 304','INOX'),('ALUMÍNIO 5052','ALUMÍNIO'),('AÇO CARBONO','AÇO CARBONO'),
    ('SAE 1045','AÇO CARBONO'),('SAE 1020','AÇO CARBONO'),('BRONZE SAE 660','BRONZE SAE 660'),
    ('INOX AISI 304 - acabamento não especificado','INOX'),
    ('INOX AISI 304 - sem especificação de acabamento','INOX'),
])
def test_materiais_declarados_preservam_categoria_ou_texto_sem_fallback(entrada,esperado):
    assert not material_indefinido(entrada)
    assert _normalizar_categoria_material(entrada)==esperado


def test_rascunho_sem_material_mantem_pendencia_sem_inventar_compra():
    it=item(material_principal='Não especificado',espessura_mm=0,largura_blank_mm=0,comprimento_blank_mm=0,
        componentes_mp=[componente(origem='pendente',preco_unitario_reais=0,compatibilidade='nao_verificada')])
    payload,memoria=consolidar_calculo_ff(resposta(it))
    assert payload['itens'][0]['material']=='NÃO ESPECIFICADO'
    assert payload['itens'][0]['tipo_material']=='Não especificado'
    assert memoria['totais']['custo_mp']==0
    assert any('material não especificado' in a for a in payload['itens'][0]['source_metadata']['avisos_revisao_tecnica_ff'])
    entrada=OrcamentoCreate(**payload)
    calculavel=_item_create_to_dict(entrada.itens[0],0)
    resultado=CalculoEngine().calcular_item(calculavel,dict(estado='SP',tipo_venda='pecas',ipi_rate=0,custos_operacao={}))
    assert resultado['custo_mp']==0
