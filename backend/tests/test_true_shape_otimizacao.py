import pytest
from shapely.geometry import Polygon
from app.calculo.true_shape.models import CanonicalPartGeometry, Placement
from app.calculo.true_shape.strategy_b import StrategyBNfp
from app.calculo.true_shape.validator import PlacementValidator

def part(id,outer,holes=()):
    p=Polygon(outer,holes)
    return CanonicalPartGeometry(id=id,outer=outer,holes=list(holes),bounds=p.bounds,area=p.area,geometry_tolerance=.01,source_metadata={})

def rect(id,w,h): return part(id,[(0,0),(w,0),(w,h),(0,h)])

def test_rotation_required():
    ps=[rect('a',90,30)]
    r=StrategyBNfp(40,100,2).execute(ps,timeout_budget=5)
    assert len(r)==1 and r[0].rotation%180==90
    assert PlacementValidator(40,100,2).validate(r,ps).complete

def test_diagonal():
    ps=[rect('a',100,10)]
    r=StrategyBNfp(85,85,1).execute(ps,timeout_budget=5)
    assert len(r)==1 and r[0].rotation%90!=0
    assert PlacementValidator(85,85,1).validate(r,ps).complete

def test_hole_required():
    outer=[(0,0),(100,0),(100,100),(0,100)]
    hole=[(20,20),(80,20),(80,80),(20,80)]
    ps=[rect('insert',50,50),part('frame',outer,[hole])]
    r=StrategyBNfp(104,104,2).execute(ps,timeout_budget=5)
    assert PlacementValidator(104,104,2).validate(r,ps).complete
    assert len(r)==2

def test_zero_gap_exact_fit():
    ps=[rect('a',100,100)]
    assert PlacementValidator(100,100).validate(StrategyBNfp(100,100).execute(ps),ps).complete

def test_duplicate_unknown_mirror():
    ps=[rect('a',10,10)]
    v=PlacementValidator(100,100)
    for placements in [[Placement(part_id='x',x=0,y=0,rotation=0)],[Placement(part_id='a',x=0,y=0,rotation=0,mirror_x=True)],[Placement(part_id='a',x=0,y=0,rotation=0)]*2]:
        assert not v.validate(placements,ps).geometry_valid

def test_border_clearance():
    assert not PlacementValidator(100,100,2).validate([Placement(part_id='a',x=0,y=0,rotation=0)],[rect('a',10,10)]).geometry_valid

def test_overlap():
    ps=[rect('a',10,10),rect('b',10,10)]
    r=[Placement(part_id=i,x=0,y=0,rotation=0) for i in ('a','b')]
    assert not PlacementValidator(100,100,0).validate(r,ps).geometry_valid

def test_budget():
    assert StrategyBNfp(100,100).execute([rect('a',10,10)],timeout_budget=0)==[]
