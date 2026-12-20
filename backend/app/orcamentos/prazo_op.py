"""Validação do prazo operacional escolhido pelo usuário."""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import re


def _fuso_sao_paulo():
    try:
        return ZoneInfo('America/Sao_Paulo')
    except ZoneInfoNotFoundError:
        return timezone(timedelta(hours=-3))


def validar_prazo_op(valor: str | None, hoje: date | None = None) -> date:
    if not isinstance(valor, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', valor):
        raise ValueError('Informe a data de entrega da OP.')
    try:
        prazo = date.fromisoformat(valor)
    except ValueError:
        raise ValueError('Data de entrega inválida.') from None
    referencia = hoje if hoje is not None else datetime.now(_fuso_sao_paulo()).date()
    if prazo < referencia:
        raise ValueError('A data de entrega não pode estar no passado.')
    return prazo
