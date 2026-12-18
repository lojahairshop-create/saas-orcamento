"""Advanced regression, geometric equivalence, determinism, and integration tests
for backend/app/calculo/true_shape/.
"""
import math
import random
import time

import pytest
from shapely import constrained_delaunay_triangles
from shapely.affinity import rotate, scale, translate
from shapely.geometry import MultiPoint, Polygon
from shapely.ops import unary_union

from app.calculo.true_shape.models import Placement
from app.calculo.true_shape.nfp_real import RealNfpProvider
from app.calculo.true_shape.orchestrator import TrueShapeOrchestrator
from app.calculo.true_shape.rotation_fit import angular_candidates
from app.calculo.true_shape.strategy_b import StrategyBNfp, otimizar_formatos, otimizar_estoque
from app.calculo.true_shape.validator import PlacementValidator
from benchmark_true_shape import (
    make_disc,
    make_oblique_hole_frame,
    make_frame,
    make_l_shape,
    make_part,
    make_rect,
    make_right_triangle,
    make_ring,
    make_rotated_rect_contour,
    make_u_shape,
)


def _ref_minkowski(p1: Polygon, p2: Polygon) -> Polygon:
    return unary_union([translate(p2, x, y) for x, y in p1.exterior.coords]).convex_hull


def _ref_nfp(fixed: Polygon, moving: Polygon) -> Polygon:
    inv = scale(moving, xfact=-1, yfact=-1, origin=(0, 0))
    return unary_union([
        _ref_minkowski(a, b)
        for a in constrained_delaunay_triangles(fixed).geoms
        for b in constrained_delaunay_triangles(inv).geoms
    ])


def test_convex_minkowski_exact_equivalence():
    rng = random.Random(12345)
    for _ in range(50):
        p1 = MultiPoint([(rng.uniform(-40, 40), rng.uniform(-40, 40)) for _ in range(rng.randint(3, 10))]).convex_hull
        p2 = MultiPoint([(rng.uniform(-40, 40), rng.uniform(-40, 40)) for _ in range(rng.randint(3, 10))]).convex_hull
        if p1.geom_type != 'Polygon' or p2.geom_type != 'Polygon':
            continue
        ref = _ref_minkowski(p1, p2)
        got = RealNfpProvider._convex_minkowski(p1, p2)
        assert ref.symmetric_difference(got).area < 1e-6


def test_nfp_exact_equivalence_concave_and_holes():
    l_poly = Polygon([(0, 0), (100, 0), (100, 30), (30, 30), (30, 100), (0, 100)])
    u_poly = Polygon([(0, 0), (120, 0), (120, 90), (95, 90), (95, 25), (25, 25), (25, 90), (0, 90)])
    frame = Polygon([(0, 0), (120, 0), (120, 120), (0, 120)], [[(20, 20), (100, 20), (100, 100), (20, 100)]])
    small_rect = Polygon([(0, 0), (45, 0), (45, 45), (0, 45)])
    ring = Polygon(
        [(50 * math.cos(2 * math.pi * i / 16), 50 * math.sin(2 * math.pi * i / 16)) for i in range(16)],
        [[(25 * math.cos(-2 * math.pi * i / 16), 25 * math.sin(-2 * math.pi * i / 16)) for i in range(16)]],
    )
    disc = Polygon([(18 * math.cos(2 * math.pi * i / 12), 18 * math.sin(2 * math.pi * i / 12)) for i in range(12)])

    for a, b in [
        (l_poly, rotate(l_poly, 180, origin=(0, 0))),
        (u_poly, small_rect),
        (frame, small_rect),
        (frame, frame),
        (ring, disc),
        (ring, ring),
    ]:
        ref = _ref_nfp(a, b)
        got = RealNfpProvider.generate_nfp(a, b)
        assert ref.symmetric_difference(got).area < 1e-5


def test_oblique_contours_straightened_and_packed():
    parts = [make_rotated_rect_contour(f"ob_{i}", 140, 42, 23.0 if i % 2 == 0 else 37.0) for i in range(6)]
    pls = StrategyBNfp(320, 160, 3.0).execute(parts, timeout_budget=5.0)
    val = PlacementValidator(320, 160, 3.0).validate(pls, parts)
    assert val.complete and val.geometry_valid
    assert len(pls) == 6


def test_explicit_rotations_strictly_respected():
    parts = [make_rect("r0", 80, 30), make_rect("r1", 80, 30)]
    allowed = [0.0, 180.0]
    pls = StrategyBNfp(200, 100, 2.0).execute(parts, rotations=allowed, timeout_budget=5.0)
    val = PlacementValidator(200, 100, 2.0).validate(pls, parts)
    assert val.complete and val.geometry_valid
    assert all(p.rotation in allowed for p in pls)


def test_concave_l_shapes_interlock_all_six():
    parts = [make_l_shape(f"L_{i}", 110, 110, 38, 38) for i in range(6)]
    pls = StrategyBNfp(260, 260, 3.0).execute(parts, timeout_budget=5.0)
    val = PlacementValidator(260, 260, 3.0).validate(pls, parts)
    assert val.complete and val.geometry_valid
    assert len(pls) == 6


def test_concave_u_channel_bay_nesting():
    parts = [
        make_u_shape("U_0", 180, 140, 25, 25),
        make_rect("bay_0", 115, 95),
        make_rect("side_0", 55, 130),
        make_rect("top_0", 180, 50),
    ]
    pls = StrategyBNfp(260, 220, 3.0).execute(parts, timeout_budget=5.0)
    val = PlacementValidator(260, 220, 3.0).validate(pls, parts)
    assert val.complete and val.geometry_valid


def test_right_triangles_hypotenuse_interlock():
    parts = [make_right_triangle(f"tri_{i}", 140, 95) for i in range(8)]
    pls = StrategyBNfp(320, 220, 3.0).execute(parts, timeout_budget=5.0)
    val = PlacementValidator(320, 220, 3.0).validate(pls, parts)
    assert val.complete and val.geometry_valid
    assert len(pls) == 8


def test_multiple_inserts_inside_single_hole():
    parts = [
        make_rect("ins_0", 70, 70),
        make_rect("ins_1", 70, 70),
        make_frame("frame_0", 200, 200, 20),
        make_rect("ins_2", 70, 70),
        make_rect("ins_3", 70, 70),
    ]
    pls = StrategyBNfp(220, 220, 3.0).execute(parts, timeout_budget=5.0)
    val = PlacementValidator(220, 220, 3.0).validate(pls, parts)
    assert val.complete and val.geometry_valid
    assert len(pls) == 5


def test_flange_with_bolt_holes_and_center_insert():
    # Outer circle R=120, center bore R=75, plus 4 small bolt holes R=8 (unreachable for insert)
    outer = [(120 * math.cos(2 * math.pi * i / 24), 120 * math.sin(2 * math.pi * i / 24)) for i in range(24)]
    bore = [(75 * math.cos(-2 * math.pi * i / 24), 75 * math.sin(-2 * math.pi * i / 24)) for i in range(24)]
    bolts = []
    for k in range(4):
        ang = k * math.pi / 2.0
        bx, by = 98.0 * math.cos(ang), 98.0 * math.sin(ang)
        bolts.append([(bx + 8 * math.cos(-2 * math.pi * i / 12), by + 8 * math.sin(-2 * math.pi * i / 12)) for i in range(12)])
    flange = make_part("flange_bolts", outer, [bore] + bolts)
    insert = make_disc("center_disc", 60.0, segments=20)
    parts = [flange, insert]

    pls = StrategyBNfp(260, 260, 3.0).execute(parts, timeout_budget=5.0)
    val = PlacementValidator(260, 260, 3.0).validate(pls, parts)
    assert val.complete and val.geometry_valid


def test_rotated_insert_inside_hole():
    parts = [make_frame("frame", 150, 150, 20), make_rect("bar", 120, 16)]
    pls = StrategyBNfp(160, 160, 2.0).execute(parts, timeout_budget=5.0)
    val = PlacementValidator(160, 160, 2.0).validate(pls, parts)
    assert val.complete and val.geometry_valid
    bar_pl = next(p for p in pls if p.part_id == "bar")
    assert bar_pl.rotation % 90 != 0


def test_multi_sheet_area_optimization_reduces_sheets():
    parts = (
        [make_rect(f"big_{i}", 190, 280) for i in range(4)]
        + [make_rect(f"small_{i}", 85, 65) for i in range(10)]
    )
    res = otimizar_formatos(parts, [(400.0, 300.0)], gap=4.0, rotations=[0.0, 90.0], timeout_budget=6.0)
    cen = res["cenarios"][0]
    assert cen["completo"]
    assert cen["quantidade_chapas"] <= 3
    assert cen["aproveitamento_percentual"] >= 74.0

    part_map = {p.id: p for p in parts}
    seen = set()
    for ch in cen["chapas"]:
        pls = [Placement(**p) for p in ch["placements"]]
        val = PlacementValidator(400.0, 300.0, 4.0).validate(pls, [part_map[p.part_id] for p in pls])
        assert val.complete and val.geometry_valid
        for p in pls:
            assert p.part_id not in seen
            seen.add(p.part_id)
    assert seen == set(part_map.keys())


def test_multi_sheet_oversized_part_reported_cleanly():
    parts = [make_rect("ok_0", 80, 80), make_rect("too_big", 500, 500)]
    res = otimizar_formatos(parts, [(200.0, 200.0)], gap=3.0, rotations=None, timeout_budget=3.0)
    cen = res["cenarios"][0]
    assert not cen["completo"]
    assert cen["faltantes"] == ["too_big"]
    assert cen["quantidade_chapas"] == 1


def test_determinism_single_and_multi():
    parts = [make_l_shape(f"L_{i}", 110, 110, 38, 38) for i in range(4)]
    r1 = StrategyBNfp(260, 260, 3.0).execute(parts, timeout_budget=5.0)
    r2 = StrategyBNfp(260, 260, 3.0).execute(parts, timeout_budget=5.0)
    assert [p.model_dump() for p in r1] == [p.model_dump() for p in r2]

    m1 = otimizar_formatos(parts, [(260.0, 260.0), (300.0, 200.0)], gap=3.0, timeout_budget=5.0)
    m2 = otimizar_formatos(parts, [(260.0, 260.0), (300.0, 200.0)], gap=3.0, timeout_budget=5.0)
    assert m1 == m2


def test_orchestrator_end_to_end_single_and_multi():
    parts = [
        make_frame("frame_0", 200, 200, 20),
        make_rect("ins_0", 70, 70),
        make_rect("ins_1", 70, 70),
    ]
    res_single = TrueShapeOrchestrator.execute([], (220.0, 220.0), margem_corte=3.0, canonical_parts=parts)
    assert res_single.status == "SUCCESS"
    assert len(res_single.placements) == 3

    res_multi = TrueShapeOrchestrator.execute(
        [], (220.0, 220.0), margem_corte=3.0, canonical_parts=parts, formatos=[(220.0, 220.0), (300.0, 220.0)]
    )
    assert res_multi["completo"]
    assert res_multi["melhor_indice"] == 0


def test_otimizar_formatos_prefere_menor_area_cobrada_com_retalho():
    """Formato maior (1200x1200) com retalhos externos >= 200mm gera menor área efetivamente
    cobrada do que formato menor (700x700) que deixa faixas < 200mm sem crédito.
    """
    parts = [make_rect("p0", 520, 520)]
    res = otimizar_formatos(parts, [(700.0, 700.0), (1200.0, 1200.0)], gap=5.0, rotations=[0.0], timeout_budget=5.0)
    assert res["completo"] is True
    assert res["melhor_indice_area_bruta"] == 0
    assert res["melhor_indice"] == 1
    assert res["cenarios"][0]["area_credito_retalho_mm2"] == 0.0
    assert res["cenarios"][1]["area_credito_retalho_mm2"] > 0.0
    assert res["cenarios"][1]["area_cobrada_mm2"] < res["cenarios"][0]["area_cobrada_mm2"]

# Regressions for continuous orientation and exact-contact placements.

def test_continuous_rotation_finds_narrow_feasible_sheet_interval():
    parts = [make_rect("bar", 1080, 10)]
    w, h, gap = 1000, 500, 2
    engine = StrategyBNfp(w, h, gap)
    placements = engine.execute(parts, timeout_budget=5)
    assert PlacementValidator(w, h, gap).validate(placements, parts).complete
    angle = placements[0].rotation
    assert abs(angle / 15 - round(angle / 15)) > 1e-3
    assert engine.execute(parts, rotations=list(range(0, 360, 15)), timeout_budget=5) == []
    assert engine.execute(parts, rotations=[0, 90], timeout_budget=5) == []


@pytest.mark.parametrize("hole_w,hole_h,angle,insert_w,insert_h", [
    (220, 28, 23, 210, 20),
    (220, 110, 17, 225, 18),
])
def test_continuous_rotation_nests_inside_oblique_hole(hole_w, hole_h, angle, insert_w, insert_h):
    parts = [make_oblique_hole_frame("frame", 300, hole_w, hole_h, angle),
             make_rect("insert", insert_w, insert_h)]
    engine = StrategyBNfp(318, 318, 2)
    placements = engine.execute(parts, timeout_budget=5)
    assert PlacementValidator(318, 318, 2).validate(placements, parts).complete
    by_id = {p.id: Polygon(p.outer, p.holes) for p in parts}
    positioned = {p.part_id: translate(rotate(by_id[p.part_id], p.rotation, origin=(0, 0)), p.x, p.y)
                  for p in placements}
    assert Polygon(positioned["frame"].interiors[0]).covers(positioned["insert"])
    restricted = engine.execute(parts, rotations=list(range(0, 360, 15)), timeout_budget=5)
    assert not PlacementValidator(318, 318, 2).validate(restricted, parts).complete
    assert all(p.rotation % 15 == 0 for p in restricted)


@pytest.mark.parametrize("sheet_w,sheet_h,gap,part_w,part_h", [
    (204, 104, 2, 99, 100),
    (200, 100, 0, 100, 100),
])
def test_exact_contact_does_not_discard_legal_placements(sheet_w, sheet_h, gap, part_w, part_h):
    parts = [make_rect("a", part_w, part_h), make_rect("b", part_w, part_h)]
    pls = StrategyBNfp(sheet_w, sheet_h, gap).execute(parts, rotations=[0], timeout_budget=5)
    assert PlacementValidator(sheet_w, sheet_h, gap).validate(pls, parts).complete
    # Slightly reducing the sheet width must not introduce overlaps or violate gap.
    impossible = StrategyBNfp(sheet_w-0.1, sheet_h, gap).execute(parts, rotations=[0], timeout_budget=5)
    val = PlacementValidator(sheet_w-0.1, sheet_h, gap).validate(impossible, parts)
    assert not val.complete and val.geometry_valid


def test_angular_candidates_cover_random_known_feasible_windows():
    rng = random.Random(53721)
    for _ in range(50):
        poly = MultiPoint([(rng.uniform(-60, 60), rng.uniform(-8, 8))
                           for _ in range(12)]).convex_hull
        known = rotate(poly, rng.uniform(0, 360), origin=(0, 0))
        x0, y0, x1, y1 = known.bounds
        w, h = x1-x0+1e-5, y1-y0+1e-5
        angles = angular_candidates(poly, w, h, time.monotonic()+1)
        assert angles
        for angle in angles:
            a, b, c, d = rotate(poly, angle, origin=(0, 0)).bounds
            assert c-a <= w+2e-6 and d-b <= h+2e-6


def test_angular_candidates_respect_deadline_and_impossible_geometry():
    poly = Polygon(make_rect("bar", 1080, 10).outer)
    assert angular_candidates(poly, 1000, 500, time.monotonic()-1) is None
    assert angular_candidates(poly, 100, 100, time.monotonic()+1) == []


def test_adaptive_rotation_reused_by_format_and_stock_optimization():
    parts = [make_rect("bar", 1080, 10)]
    formats = otimizar_formatos(parts, [(1000, 500), (1200, 500)], gap=2, timeout_budget=5)
    assert all(c["completo"] for c in formats["cenarios"])
    for c in formats["cenarios"]:
        placements = [Placement(**p) for p in c["chapas"][0]["placements"]]
        assert PlacementValidator(*c["formato"], 2).validate(placements, parts).complete
    stock = [dict(id="stock", origem="estoque", tipo_registro="retalho", quantidade=1,
                  largura=1000, comprimento=500)]
    res = otimizar_estoque(parts, stock, gap=2, timeout_budget=5)
    best = res["cenarios"][res["melhor_indice"]]
    assert best["completo"] and best["area_compra_mm2"] == 0
    chapa = best["chapas"][0]
    assert chapa["estoque_id"] == "stock"
    assert PlacementValidator(*chapa["dimensao"], 2).validate(
        [Placement(**p) for p in chapa["placements"]], parts).complete
