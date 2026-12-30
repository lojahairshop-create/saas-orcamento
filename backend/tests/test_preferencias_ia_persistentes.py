from types import SimpleNamespace
from uuid import uuid4
import pytest
from fastapi import HTTPException
from app.agente_ia import chat_orcamentista as chat
from app.agente_ia import preferencias_store as store


class BancoFake:
    def __init__(self): self.rows = {}; self.falhar = False
    def table(self, nome):
        assert nome == 'agente_ia_preferencias'
        banco = self
        class Consulta:
            def __init__(self): self.user = None; self.payload = None
            def select(self, campos): assert campos == 'prompt_mestre'; return self
            def eq(self, campo, valor): assert campo == 'user_id'; self.user = valor; return self
            def limit(self, valor): assert valor == 1; return self
            def upsert(self, payload, on_conflict):
                assert on_conflict == 'user_id'
                self.payload = payload
                return self
            def execute(self):
                if banco.falhar: raise RuntimeError('Indisponibilidade simulada')
                if self.payload is not None:
                    banco.rows[self.payload['user_id']] = self.payload.copy()
                    return SimpleNamespace(data=[self.payload.copy()])
                return SimpleNamespace(data=[banco.rows[self.user].copy()] if self.user in banco.rows else [])
        return Consulta()


@pytest.fixture
def producao(monkeypatch):
    banco = BancoFake()
    monkeypatch.setenv('SUPABASE_URL', 'https://empresa.example.invalid')
    monkeypatch.setattr(store, 'get_supabase_service_client', lambda: banco)
    def arquivo_proibido(*a): raise AssertionError('Produção não deve usar arquivo local')
    monkeypatch.setattr(chat, '_caminho_prompt_local', arquivo_proibido)
    return banco


def test_preferencia_persiste_em_nova_instancia_e_fica_separada_por_conta(producao):
    a,b = str(uuid4()),str(uuid4())
    chat.salvar_prompt_mestre_usuario(a, 'Condição da empresa A')
    chat.salvar_prompt_mestre_usuario(b, 'Condição da empresa B')
    assert store.PreferenciasIAStore(a).obter_prompt() == 'Condição da empresa A'
    assert chat.obter_prompt_mestre_usuario(b)['prompt'] == 'Condição da empresa B'
    chat.salvar_prompt_mestre_usuario(a, 'Nova condição A')
    assert chat.obter_prompt_mestre_usuario(a)['prompt'] == 'Nova condição A'
    assert chat.obter_prompt_mestre_usuario(b)['prompt'] == 'Condição da empresa B'


def test_conta_nova_recebe_padrao_e_reset_nao_afeta_outra_conta(producao):
    a,b = str(uuid4()),str(uuid4())
    assert chat.obter_prompt_mestre_usuario(a)['personalizado'] is False
    chat.salvar_prompt_mestre_usuario(a, 'Customização A')
    chat.salvar_prompt_mestre_usuario(b, 'Customização B')
    assert chat.salvar_prompt_mestre_usuario(a, '')['personalizado'] is False
    assert chat.obter_prompt_mestre_usuario(b)['prompt'] == 'Customização B'


@pytest.mark.parametrize('operacao', ['ler','salvar'])
def test_indisponibilidade_nao_descarta_prompt_silenciosamente(producao, operacao):
    a = str(uuid4())
    chat.salvar_prompt_mestre_usuario(a, 'Preservar orientação')
    producao.falhar = True
    with pytest.raises(HTTPException) as exc:
        if operacao == 'ler': chat.obter_prompt_mestre_usuario(a)
        else: chat.salvar_prompt_mestre_usuario(a, 'Outro texto')
    assert exc.value.status_code == 503
    assert producao.rows[a]['prompt_mestre'] == 'Preservar orientação'


def test_prompt_extenso_e_rejeitado_antes_da_persistencia(producao):
    with pytest.raises(ValueError): chat.salvar_prompt_mestre_usuario(str(uuid4()), 'x'*30001)
    assert not producao.rows


def test_local_preserva_arquivo_existente_sem_acessar_banco(monkeypatch,tmp_path):
    monkeypatch.setenv('SUPABASE_URL','http://127.0.0.1:55321')
    monkeypatch.setattr(chat,'_caminho_prompt_local',lambda uid:tmp_path/(uid+'.json'))
    def banco_proibido(): raise AssertionError('Homologação mantém configuração local')
    monkeypatch.setattr(store,'get_supabase_service_client',banco_proibido)
    uid=str(uuid4())
    chat.salvar_prompt_mestre_usuario(uid,'Prompt local preservado')
    assert chat.obter_prompt_mestre_usuario(uid)['prompt']=='Prompt local preservado'
