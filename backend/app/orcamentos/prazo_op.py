"""Validação do prazo operacional escolhido pelo usuário."""
from datetime import date, datetime
from zoneinfo import ZoneInfo
import re


def validar_prazo_op(valor: str | None, hoje: date | None = None) -> date:
    if not isinstance(valor, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', valor):
        raise ValueError('Informe a data de entrega da OP.')
    try:
        prazo = date.fromisoformat(valor)
    except ValueError:
        raise ValueError('Data de entrega inválida.') from None
    referencia = hoje if hoje is not None else datetime.now(ZoneInfo('America/Sao_Paulo')).date()
    if prazo < referencia:
        raise ValueError('A data de entrega não pode estar no passado.')
    return prazo
