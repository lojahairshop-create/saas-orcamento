from datetime import date
import pytest
from app.orcamentos.prazo_op import validar_prazo_op

HOJE=date(2026,12,17)

@pytest.mark.parametrize("valor",[None,"","2026-12-16","2026-02-30","17/12/2026","2026-1-1"," 2026-12-17"])
def test_prazo_invalido(valor):
    with pytest.raises(ValueError): validar_prazo_op(valor, HOJE)

@pytest.mark.parametrize("valor",["2026-12-17","2027-01-10"])
def test_prazo_valido(valor):
    assert validar_prazo_op(valor, HOJE).isoformat()==valor


def test_prazo_fallback_sem_tzdata(monkeypatch):
    from zoneinfo import ZoneInfoNotFoundError
    from app.orcamentos import prazo_op
    monkeypatch.setattr(prazo_op, "ZoneInfo", lambda _key: (_ for _ in ()).throw(ZoneInfoNotFoundError("America/Sao_Paulo")))
    assert validar_prazo_op("2099-01-01").isoformat() == "2099-01-01"
