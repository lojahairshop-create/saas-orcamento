"""Cadastros por conta empresarial, sem fallback para dados globais."""
from fastapi import HTTPException

TABELAS = frozenset({'configuracoes','materiais','impostos_estados','parametros_laser','custos_operacao','medidas_chapas'})


class TabelaDaConta:
    def __init__(self, tabela, user_id):
        self.tabela, self.user_id = tabela, user_id

    def select(self, *args, **kwargs):
        return self.tabela.select(*args, **kwargs).eq('user_id', self.user_id)

    def insert(self, dados, *args, **kwargs):
        def vincular(row):
            if row.get('user_id', self.user_id) != self.user_id:
                raise HTTPException(403, 'Não é permitido gravar cadastros de outra conta.')
            return {**row, 'user_id': self.user_id}
        dados = [vincular(r) for r in dados] if isinstance(dados,list) else vincular(dados)
        return self.tabela.insert(dados, *args, **kwargs)

    def update(self, dados, *args, **kwargs):
        if 'user_id' in dados:
            raise HTTPException(403, 'Não é permitido transferir cadastros entre contas.')
        return self.tabela.update(dados, *args, **kwargs).eq('user_id', self.user_id)

    def delete(self, *args, **kwargs):
        return self.tabela.delete(*args, **kwargs).eq('user_id', self.user_id)


class CadastrosDaConta:
    def __init__(self, db, user_id):
        if not user_id or not str(user_id).strip():
            raise HTTPException(401, 'Identifique a conta para acessar seus cadastros.')
        self.db, self.user_id = db, str(user_id)

    def table(self, nome):
        if nome not in TABELAS:
            raise ValueError('Use o serviço próprio para esta tabela.')
        return TabelaDaConta(self.db.table(nome), self.user_id)


def cadastros_da_conta(db, user_id):
    return CadastrosDaConta(db, user_id)


def inicializar_cadastros(db, user_id):
    try:
        r = db.rpc('preparar_cadastros_da_conta', {'p_user':user_id}).execute().data
        if r is not True:
            raise HTTPException(503, 'Não foi possível preparar os cadastros desta conta.')
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(503, 'Cadastros da empresa indisponíveis. Tente novamente.') from None
