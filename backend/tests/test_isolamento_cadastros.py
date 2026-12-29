from types import SimpleNamespace
from unittest.mock import MagicMock
import pytest
from fastapi import HTTPException
from app.configuracoes.isolamento import cadastros_da_conta, inicializar_cadastros


def test_leitura_edicao_e_exclusao_sempre_filtram_dono():
    for metodo,args in [('select',('*',)),('update',({'preco_kg':12},)),('delete',())]:
        db=MagicMock()
        tabela=db.table.return_value
        builder=getattr(tabela,metodo).return_value
        getattr(cadastros_da_conta(db,'conta-A').table('materiais'),metodo)(*args)
        builder.eq.assert_called_once_with('user_id','conta-A')


def test_novo_registro_e_vinculado_ao_usuario_e_rejeita_transferencia():
    db=MagicMock()
    tabela=cadastros_da_conta(db,'conta-A').table('custos_operacao')
    tabela.insert({'operacao':'SERRA','custo_hora':120})
    assert db.table.return_value.insert.call_args.args[0]['user_id']=='conta-A'
    with pytest.raises(HTTPException) as erro:tabela.insert({'user_id':'conta-B'})
    assert erro.value.status_code==403
    with pytest.raises(HTTPException):tabela.update({'user_id':'conta-B'})


def test_sem_identidade_ou_inicializacao_nao_confirmada_falha_fechado():
    with pytest.raises(HTTPException):cadastros_da_conta(MagicMock(),None)
    db=MagicMock();db.rpc.return_value.execute.return_value.data=False
    with pytest.raises(HTTPException) as erro:inicializar_cadastros(db,'A')
    assert erro.value.status_code==503
    db.table.assert_not_called()


def test_documentos_sem_configuracao_nao_usam_identidade_legada():
    from jinja2 import Environment,FileSystemLoader
    from pathlib import Path
    from app.orcamentos.schemas import OrcamentoResponse,ClienteInfo
    from app.pdf.generator import fmt_br,fmt_dim
    from datetime import datetime
    env=Environment(loader=FileSystemLoader(Path(__file__).parents[1]/'app/pdf/templates'))
    orc=OrcamentoResponse(id='sintetico',cliente=ClienteInfo(nome='Cliente',estado='SP'))
    html=env.get_template('orcamento.html').render(orcamento=orc,configs_globais={},logo_default_b64='imagem-legada',fmt=fmt_br,fmt_dim=fmt_dim,datetime=datetime)
    assert 'FF CALDEIRARIA' not in html and '29.391.618' not in html and 'imagem-legada' not in html


def test_bootstrap_usa_identidade_verificada_e_nao_metadados(monkeypatch):
    import asyncio
    from fastapi.security import HTTPAuthorizationCredentials
    from app.auth import dependencies as auth
    import app.database as database
    db=MagicMock();db.rpc.return_value.execute.return_value.data=True
    usuario=SimpleNamespace(id='conta-A',email='sintetico@example.invalid',user_metadata={'user_id':'conta-B'})
    publico=SimpleNamespace(auth=SimpleNamespace(get_user=lambda token:SimpleNamespace(user=usuario)))
    monkeypatch.setattr(auth,'get_supabase_client',lambda:publico)
    monkeypatch.setattr(database,'get_supabase_service_client',lambda:db)
    token=HTTPAuthorizationCredentials(scheme='Bearer',credentials='token-sintetico')
    assert asyncio.run(auth.get_current_user(credentials=token,token=None))['id']=='conta-A'
    assert db.rpc.call_args.args[1]['p_user']=='conta-A'
    db.rpc.return_value.execute.return_value.data=False
    with pytest.raises(HTTPException) as erro:asyncio.run(auth.get_current_user(credentials=token,token=None))
    assert erro.value.status_code==503
