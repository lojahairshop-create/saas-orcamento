import os
import json
def test_credencial_persiste_no_servidor_e_migra_legado(monkeypatch,tmp_path):
    from app.agente_ia import provedor_local_cfg as cfg
    p=tmp_path/'provedor.json';chave='sk-chave-sintetica-para-teste-sem-acesso'
    monkeypatch.setattr(cfg,'_caminho_config_local',lambda:p)
    monkeypatch.setenv('SUPABASE_URL','http://127.0.0.1:55321');monkeypatch.setenv('OPENAI_API_KEY','')
    p.write_text(json.dumps({'api_key':chave,'modelo':'gpt-4o'}))
    assert cfg.obter_credencial_openai()[:2]==(chave,'gpt-4o')
    if os.name=='nt':
        assert chave not in p.read_text() and 'api_key_dpapi' in p.read_text()
    for _ in range(3):assert cfg.obter_credencial_openai()[0]==chave
    cfg.salvar_credencial_local(chave,'gpt-4o-mini')
    assert cfg.obter_credencial_openai()[:2]==(chave,'gpt-4o-mini')


def test_trocar_somente_modelo_preserva_chave_protegida(monkeypatch,tmp_path):
    from app.agente_ia import provedor_local_cfg as cfg
    monkeypatch.setattr(cfg,'_caminho_config_local',lambda:tmp_path/'provider.json')
    monkeypatch.setenv('SUPABASE_URL','http://127.0.0.1:55321')
    monkeypatch.setenv('OPENAI_API_KEY','')
    chave='sk-chave-sintetica-para-teste-sem-acesso'
    cfg.salvar_credencial_local(chave,'gpt-6.2-sol')
    cfg.salvar_credencial_local(modelo='gpt-5.4')
    assert cfg.obter_credencial_openai()[:2]==(chave,'gpt-5.4')
    assert cfg.mascarar_chave(chave)=='protegida'
