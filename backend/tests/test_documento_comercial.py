from copy import deepcopy
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException
from jinja2 import Environment, FileSystemLoader
from pydantic import ValidationError
from app.orcamentos.schemas import OrcamentoResponse, ItemCalculadoResponse, OrcamentoUpdate
from app.orcamentos.edicao import salvar_edicao
from app.pdf.generator import fmt_br, fmt_dim


def documento():
    return OrcamentoResponse(id='sintetico', numero='1234/26-A', cliente=dict(nome='Cliente de ensaio', estado='SP'),
        itens=[ItemCalculadoResponse(descricao='SUPORTE DE ENSAIO', material='AÇO CARBONO', tipo_material='SAE 1020',
            quantidade=10, espessura=4, largura=80, comprimento=160, preco_unitario_com_imp=120, preco_total=1200,
            operacoes=[dict(nome='DOBRA',tempo_min=2,custo_hora=60)],
            source_metadata=dict(avisos_revisao_tecnica_ff=['Cotação interna pendente.']))],
        total_preco=1200, total_nf=1239, ipi_rate=.0325)


def html(orc, template='orcamento.html', **kw):
    env=Environment(loader=FileSystemLoader(Path(__file__).parents[1]/'app/pdf/templates'))
    return env.get_template(template).render(orcamento=orc, configs_globais={}, logo_default_b64='',
        fmt=fmt_br, fmt_dim=fmt_dim, datetime=datetime, **kw)


@pytest.mark.parametrize('mostrar', [True,False])
def test_documento_cliente_sem_aviso_com_total_sem_ipi_e_processos_controlados(mostrar):
    orc=documento(); antes=deepcopy(orc.model_dump())
    resultado=html(orc, exibir_processos=mostrar)
    assert 'ESTIMATIVA EM REVISÃO' not in resultado
    assert 'Valores sujeitos à complementação' not in resultado
    assert 'Cotação interna pendente.' not in resultado
    assert 'TOTAL SEM IPI' in resultado and 'R$ 1.200,00' in resultado
    assert 'IPI de 3,25% a incluir no valor' in resultado
    assert 'R$ 1.239,00' not in resultado
    assert 'Venda IPI' not in resultado
    assert ('Processos:' in resultado)==mostrar
    assert orc.model_dump()==antes


def test_documento_interno_mantem_ressalvas():
    resultado=html(documento(),'relatorio_custos.html')
    assert 'ESTIMATIVA EM REVISÃO' in resultado
    assert 'Cotação interna pendente.' in resultado


def test_numero_manual_e_escapado_no_documento():
    orc=documento();orc.numero='<script>alert(1)</script>'
    for nome in ('orcamento.html','relatorio_custos.html'):
        resultado=html(orc,nome)
        assert '<script>alert(1)</script>' not in resultado
        assert '&lt;script&gt;alert(1)&lt;/script&gt;' in resultado


@pytest.mark.parametrize('numero',['','   ','A\nB','A\x00B','A'*81])
def test_numero_invalido_e_rejeitado(numero):
    with pytest.raises(ValidationError):OrcamentoUpdate(numero=numero)


def test_numero_manual_nao_envia_itens_nem_parametros_de_calculo():
    valor=OrcamentoUpdate(numero=' 1234/26-A ', versao='2026-12-30T00:00:00Z')
    dados=valor.model_dump(exclude_unset=True)
    assert dados['numero']=='1234/26-A'
    assert set(dados)=={'numero','versao'}


def test_numero_duplicado_retorna_conflito_sem_erro_interno():
    class Conflito(Exception): code='23505'
    db=MagicMock();db.rpc.return_value.execute.side_effect=Conflito('Conflito simulado')
    with pytest.raises(HTTPException) as erro:
        salvar_edicao(db,'orc','dono','2026-12-30T00:00:00Z',[],{'numero':'1234'},None)
    assert erro.value.status_code==409
    assert 'outro número' in erro.value.detail
