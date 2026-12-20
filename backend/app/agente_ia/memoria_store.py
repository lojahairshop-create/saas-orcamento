"""Acesso somente pelo backend autenticado. Nenhuma consulta sem dono."""
from datetime import datetime, timezone
from app.database import get_supabase_service_client
from .memoria import para_registro, chaves_item, referencias_item


class MemoriaStore:
    def __init__(self, user_id, client=None):
        if not user_id:
            raise ValueError('Usuário obrigatório.')
        self.user_id = str(user_id)
        self.client = client if client is not None else get_supabase_service_client()

    def tabela(self):
        return self.client.table('agente_ia_memoria')

    def listar(self, offset=0, limite=50):
        return self.tabela().select('*').eq('user_id', self.user_id).order('created_at', desc=True).range(offset, offset + limite - 1).execute().data or []

    def criar(self, correcao):
        rows = self.tabela().insert(para_registro(correcao, self.user_id)).execute().data or []
        if not rows:
            raise RuntimeError('Registro não confirmado.')
        return rows[0]

    def desativar(self, id):
        rows = self.tabela().update({'ativo': False, 'desativado_em': datetime.now(timezone.utc).isoformat()}).eq('user_id', self.user_id).eq('id', str(id)).eq('ativo', True).execute().data or []
        return bool(rows)

    def listar_orientacoes_ativas(self, limite=20):
        rows = (
            self.tabela()
            .select('codigo,campo,corrigido,motivo,material,espessura_mm')
            .eq('user_id', self.user_id)
            .eq('ativo', True)
            .eq('anterior', 'instrucao_operador')
            .order('created_at', desc=True)
            .limit(limite)
            .execute()
            .data
            or []
        )
        return [
            {
                'titulo': r.get('codigo'),
                'categoria': r.get('campo'),
                'instrucao': r.get('corrigido'),
                'contexto': r.get('motivo'),
                'material': r.get('material'),
                'espessura_mm': r.get('espessura_mm'),
            }
            for r in rows
            if r.get('corrigido')
        ]

    def anexar_referencias(self, resultado):
        chaves = sorted({k for i in resultado['itens'] for k in chaves_item(i)})
        # Uma consulta por chave, com limite explícito; referências antigas da peça
        # não são descartadas por registros recentes de outros materiais.
        registros = []
        for grupo in (chaves[i:i+30] for i in range(0, len(chaves), 30)):
            registros.extend(self.tabela().select('*').eq('user_id', self.user_id).eq('ativo', True).in_('chave_contexto', grupo).order('created_at', desc=True).limit(300).execute().data or [])
        for item in resultado['itens']:
            item['referencias_memoria'] = referencias_item(item, registros, self.user_id)
        return resultado
