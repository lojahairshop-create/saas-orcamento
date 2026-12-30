"""Preferências privadas por conta, persistidas no banco em produção."""
from datetime import datetime, timezone
from uuid import UUID
from app.database import get_supabase_service_client


class PreferenciasIAStore:
    def __init__(self, user_id, client=None):
        self.user_id = str(UUID(str(user_id)))
        self.client = client if client is not None else get_supabase_service_client()

    def obter_prompt(self):
        rows = (self.client.table('agente_ia_preferencias').select('prompt_mestre')
                .eq('user_id', self.user_id).limit(1).execute().data or [])
        return rows[0]['prompt_mestre'] if rows else None

    def salvar_prompt(self, texto):
        if not texto.strip() or len(texto) > 30000:
            raise ValueError('Prompt inválido.')
        rows = self.client.table('agente_ia_preferencias').upsert({
            'user_id': self.user_id, 'prompt_mestre': texto,
            'updated_at': datetime.now(timezone.utc).isoformat(),
        }, on_conflict='user_id').execute().data or []
        if not rows or rows[0].get('user_id') != self.user_id or rows[0].get('prompt_mestre') != texto:
            raise RuntimeError('Persistência das preferências não confirmada.')
