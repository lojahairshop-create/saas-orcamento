import io
import ezdxf
import pytest
from app.engenharia.dxf_processor import DXFProcessor

def arquivo(units=4, aberto=False, extra=False):
    d=ezdxf.new();d.units=units;m=d.modelspace()
    m.add_lwpolyline([(0,0),(100,0),(100,100),(0,100)],close=not aberto)
    m.add_lwpolyline([(20,20),(80,20),(80,80),(20,80)],close=True)
    if extra:m.add_text('extra')
    s=io.StringIO();d.write(s);return s.getvalue().encode()

def test_miolo():
    r=DXFProcessor.processar_contorno(arquivo())
    assert r['area_liquida_mm2']==6400 and len(r['holes'])==1

def test_aberto():
    with pytest.raises(ValueError):DXFProcessor.processar_contorno(arquivo(aberto=True))

def test_unidades():
    with pytest.raises(ValueError):DXFProcessor.processar_contorno(arquivo(units=1))
    with pytest.raises(ValueError):DXFProcessor.processar_contorno(arquivo(units=0))
    assert DXFProcessor.processar_contorno(arquivo(units=0),True)['area_liquida_mm2']==6400

def test_entidade_nao_suportada():
    with pytest.raises(ValueError):DXFProcessor.processar_contorno(arquivo(extra=True))
