"""Reproducible benchmark suite for backend/app/calculo/true_shape/.

Measures utilization, completeness, sheet count, and wall-clock execution time
across single-sheet, multi-directional rotation, concave interlocking, hole
nesting, curved/high-vertex parts, and multi-sheet / multi-format scenarios.

Every single placement result is strictly checked by PlacementValidator.
Run from backend/:
    python tests/benchmark_true_shape.py [--json out.json] [--compare baseline.json]
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

from shapely.affinity import rotate, translate
from shapely.geometry import Point, Polygon, box

# Allow running directly as `python tests/benchmark_true_shape.py` from backend/
BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.calculo.true_shape.models import CanonicalPartGeometry, Placement
from app.calculo.true_shape.strategy_b import StrategyBNfp, otimizar_formatos
from app.calculo.true_shape.validator import PlacementValidator


# ---------------------------------------------------------------------------
# Deterministic Geometry Builders
# ---------------------------------------------------------------------------

def make_part(part_id: str, outer: List[Tuple[float, float]], holes: Optional[List[List[Tuple[float, float]]]] = None) -> CanonicalPartGeometry:
    holes_list = list(holes or [])
    poly = Polygon(outer, holes_list)
    if not poly.is_valid or poly.is_empty or poly.area <= 0:
        raise ValueError(f"Invalid benchmark geometry for {part_id}")
    # Normalize to origin (0, 0)
    min_x, min_y, _, _ = poly.bounds
    norm_outer = [(round(x - min_x, 6), round(y - min_y, 6)) for x, y in outer]
    norm_holes = [[(round(x - min_x, 6), round(y - min_y, 6)) for x, y in h] for h in holes_list]
    norm_poly = Polygon(norm_outer, norm_holes)
    return CanonicalPartGeometry(
        id=part_id,
        outer=norm_outer,
        holes=norm_holes,
        bounds=norm_poly.bounds,
        area=norm_poly.area,
        geometry_tolerance=0.01,
        source_metadata={},
    )


def make_rect(part_id: str, w: float, h: float) -> CanonicalPartGeometry:
    return make_part(part_id, [(0, 0), (w, 0), (w, h), (0, h)])


def make_l_shape(part_id: str, w: float, h: float, leg_w: float, leg_h: float) -> CanonicalPartGeometry:
    outer = [(0, 0), (w, 0), (w, leg_h), (leg_w, leg_h), (leg_w, h), (0, h)]
    return make_part(part_id, outer)


def make_u_shape(part_id: str, w: float, h: float, wall: float, base: float) -> CanonicalPartGeometry:
    outer = [
        (0, 0), (w, 0), (w, h), (w - wall, h),
        (w - wall, base), (wall, base), (wall, h), (0, h),
    ]
    return make_part(part_id, outer)


def make_right_triangle(part_id: str, w: float, h: float) -> CanonicalPartGeometry:
    return make_part(part_id, [(0, 0), (w, 0), (0, h)])


def make_trapezoid(part_id: str, bottom_w: float, top_w: float, h: float) -> CanonicalPartGeometry:
    inset = (bottom_w - top_w) / 2.0
    return make_part(part_id, [(0, 0), (bottom_w, 0), (bottom_w - inset, h), (inset, h)])


def make_frame(part_id: str, outer_w: float, outer_h: float, border: float) -> CanonicalPartGeometry:
    outer = [(0, 0), (outer_w, 0), (outer_w, outer_h), (0, outer_h)]
    hole = [
        (border, border),
        (outer_w - border, border),
        (outer_w - border, outer_h - border),
        (border, outer_h - border),
    ]
    return make_part(part_id, outer, [hole])


def make_oblique_hole_frame(part_id: str, size: float, hole_w: float, hole_h: float, angle: float) -> CanonicalPartGeometry:
    hole = translate(rotate(box(-hole_w/2, -hole_h/2, hole_w/2, hole_h/2),
                            angle, origin=(0, 0)), size/2, size/2)
    return make_part(part_id, [(0, 0), (size, 0), (size, size), (0, size)],
                     [list(hole.exterior.coords)[:-1]])


def make_ring(part_id: str, r_outer: float, r_inner: float, segments: int = 24) -> CanonicalPartGeometry:
    outer = [
        (r_outer * math.cos(2 * math.pi * i / segments), r_outer * math.sin(2 * math.pi * i / segments))
        for i in range(segments)
    ]
    hole = [
        (r_inner * math.cos(-2 * math.pi * i / segments), r_inner * math.sin(-2 * math.pi * i / segments))
        for i in range(segments)
    ]
    return make_part(part_id, outer, [hole])


def make_disc(part_id: str, radius: float, segments: int = 20) -> CanonicalPartGeometry:
    outer = [
        (radius * math.cos(2 * math.pi * i / segments), radius * math.sin(2 * math.pi * i / segments))
        for i in range(segments)
    ]
    return make_part(part_id, outer)


def make_rotated_rect_contour(part_id: str, w: float, h: float, angle_deg: float) -> CanonicalPartGeometry:
    rad = math.radians(angle_deg)
    c, s = math.cos(rad), math.sin(rad)
    pts = [(0, 0), (w, 0), (w, h), (0, h)]
    rot = [(x * c - y * s, x * s + y * c) for x, y in pts]
    return make_part(part_id, rot)


# ---------------------------------------------------------------------------
# Benchmark Scenarios
# ---------------------------------------------------------------------------

def build_scenarios() -> List[Dict[str, Any]]:
    scenarios: List[Dict[str, Any]] = []

    # 1. Multi-directional rotation: diagonal strips + arbitrarily rotated DXF contours
    scenarios.append({
        "name": "01_rotacao_diagonal_barra",
        "kind": "single",
        "sheet": (120.0, 120.0),
        "gap": 2.0,
        "rotations": None,
        "budget": 5.0,
        "parts": [
            make_rect("bar_0", 140, 18),
            make_rect("bar_1", 100, 18),
            make_rect("bar_2", 70, 18),
        ],
    })

    # 2. Arbitrarily rotated DXF parts (23 deg & 37 deg) that need alignment
    scenarios.append({
        "name": "02_rotacao_contorno_obliquo",
        "kind": "single",
        "sheet": (320.0, 160.0),
        "gap": 3.0,
        "rotations": None,
        "budget": 5.0,
        "parts": [
            make_rotated_rect_contour(f"oblique_{i}", 140, 42, 23.0 if i % 2 == 0 else 37.0)
            for i in range(6)
        ],
    })

    # 3. Concave L-shape interlocking (4 L-shapes should interlock into compact pairs)
    scenarios.append({
        "name": "03_concavo_L_interlocking",
        "kind": "single",
        "sheet": (260.0, 260.0),
        "gap": 3.0,
        "rotations": None,
        "budget": 5.0,
        "parts": [make_l_shape(f"L_{i}", 110, 110, 38, 38) for i in range(6)],
    })

    # 4. Concave U-channel with inserts fitting inside the U bay
    scenarios.append({
        "name": "04_concavo_U_com_encaixe",
        "kind": "single",
        "sheet": (260.0, 220.0),
        "gap": 3.0,
        "rotations": None,
        "budget": 5.0,
        "parts": [
            make_u_shape("U_0", 180, 140, 25, 25),
            make_rect("bay_0", 115, 95),
            make_rect("side_0", 55, 130),
            make_rect("top_0", 180, 50),
        ],
    })

    # 5. Right triangles interlocking along hypotenuse (needs 180 deg / angled pairing)
    scenarios.append({
        "name": "05_triangulos_hipotenusa",
        "kind": "single",
        "sheet": (320.0, 220.0),
        "gap": 3.0,
        "rotations": None,
        "budget": 5.0,
        "parts": [make_right_triangle(f"tri_{i}", 140, 95) for i in range(8)],
    })

    # 6. Hole nesting: single frame with MULTIPLE inserts inside one hole
    scenarios.append({
        "name": "06_miolo_multiplos_inserts",
        "kind": "single",
        "sheet": (220.0, 220.0),
        "gap": 3.0,
        "rotations": None,
        "budget": 5.0,
        "parts": [
            make_frame("frame_0", 200, 200, 20),
            make_rect("ins_0", 70, 70),
            make_rect("ins_1", 70, 70),
            make_rect("ins_2", 70, 70),
            make_rect("ins_3", 70, 70),
        ],
    })

    # 7. Circular ring (flange) with inner disc + rotated bar inside hole
    scenarios.append({
        "name": "07_miolo_anel_circular",
        "kind": "single",
        "sheet": (260.0, 260.0),
        "gap": 3.0,
        "rotations": None,
        "budget": 5.0,
        "parts": [
            make_ring("ring_0", 120.0, 78.0, segments=24),
            make_disc("disc_0", 65.0, segments=20),
        ],
    })

    # 8. Hole nesting requiring diagonal rotation of insert inside square hole
    scenarios.append({
        "name": "08_miolo_insert_rotacionado",
        "kind": "single",
        "sheet": (160.0, 160.0),
        "gap": 2.0,
        "rotations": None,
        "budget": 5.0,
        "parts": [
            make_frame("frame_diag", 150, 150, 20),
            make_rect("bar_in_hole", 120, 16),
        ],
    })

    # 9. Batch of 12 mixed concave + trapezoid + rectangles (utilization & speed stress)
    scenarios.append({
        "name": "09_lote_misto_12_pecas",
        "kind": "single",
        "sheet": (600.0, 400.0),
        "gap": 4.0,
        "rotations": None,
        "budget": 6.0,
        "parts": [
            make_frame("frame_m0", 220, 180, 25),
            make_l_shape("L_m0", 150, 140, 45, 45),
            make_l_shape("L_m1", 150, 140, 45, 45),
            make_u_shape("U_m0", 160, 110, 25, 25),
            make_trapezoid("trap_0", 130, 70, 75),
            make_trapezoid("trap_1", 130, 70, 75),
            make_rect("in_0", 150, 110),
            make_rect("in_1", 95, 70),
            make_rect("small_0", 80, 50),
            make_rect("small_1", 80, 50),
            make_rect("small_2", 60, 40),
            make_rect("small_3", 60, 40),
        ],
    })

    # 10. Curved / high-vertex identical parts batch (tests triangulation + symmetry + NFP cache)
    scenarios.append({
        "name": "10_flanges_circulares_10x",
        "kind": "single",
        "sheet": (600.0, 450.0),
        "gap": 4.0,
        "rotations": None,
        "budget": 6.0,
        "parts": [make_ring(f"flange_{i}", 60.0, 28.0, segments=24) for i in range(10)],
    })

    # 11. Multi-sheet mixed big + small parts (tests area-vs-count trap in multi-sheet!)
    scenarios.append({
        "name": "11_multi_chapas_misto_grandes_pequenas",
        "kind": "multi",
        "formatos": [(400.0, 300.0)],
        "gap": 4.0,
        "rotations": [0.0, 90.0],
        "budget": 6.0,
        "parts": (
            [make_rect(f"big_{i}", 190, 280) for i in range(4)]
            + [make_rect(f"small_{i}", 85, 65) for i in range(10)]
        ),
    })

    # 12. Multi-sheet & multi-format comparison with concave L-shapes (20 parts, 3 formats)
    scenarios.append({
        "name": "12_multi_formatos_20_L_shapes",
        "kind": "multi",
        "formatos": [(500.0, 400.0), (600.0, 400.0), (800.0, 400.0)],
        "gap": 4.0,
        "rotations": None,
        "budget": 8.0,
        "parts": [make_l_shape(f"L20_{i}", 140, 120, 45, 45) for i in range(20)],
    })

    # 13. Multi-sheet frames + inserts (holes must be filled across sheets!)
    scenarios.append({
        "name": "13_multi_chapas_frames_e_inserts",
        "kind": "multi",
        "formatos": [(450.0, 300.0), (600.0, 300.0)],
        "gap": 4.0,
        "rotations": None,
        "budget": 8.0,
        "parts": (
            [make_frame(f"F_{i}", 210, 210, 25) for i in range(4)]
            + [make_rect(f"I_{i}", 145, 145) for i in range(4)]
            + [make_rect(f"S_{i}", 70, 50) for i in range(6)]
        ),
    })

    # Tight rotation intervals outside the original 15-degree grid, including
    # a rotated rectangular hole and a non-axis-aligned fit within its envelope.
    for name, sheet, gap, parts in (
        ("14_barra_intervalo_angular_estreito", (1000.0, 500.0), 2.0,
         [make_rect("bar", 1080, 10)]),
        ("15_miolo_inclinado_23_graus", (318.0, 318.0), 2.0,
         [make_oblique_hole_frame("frame", 300, 220, 28, 23), make_rect("insert", 210, 20)]),
        ("16_miolo_diagonal_fora_da_grade", (318.0, 318.0), 2.0,
         [make_oblique_hole_frame("frame", 300, 220, 110, 17), make_rect("insert", 225, 18)]),
        ("17_contato_exato_com_folga", (204.0, 104.0), 2.0,
         [make_rect("a", 99, 100), make_rect("b", 99, 100)]),
        ("18_contato_exato_sem_folga", (200.0, 100.0), 0.0,
         [make_rect("a", 100, 100), make_rect("b", 100, 100)]),
    ):
        scenarios.append(dict(name=name, kind="single", sheet=sheet, gap=gap,
                              rotations=None, budget=5.0, parts=parts))

    return scenarios


# ---------------------------------------------------------------------------
# Runner & Strict Validation
# ---------------------------------------------------------------------------

def run_single(sc: Dict[str, Any]) -> Dict[str, Any]:
    w, h = sc["sheet"]
    gap = sc["gap"]
    parts = sc["parts"]
    t0 = time.perf_counter()
    placements = StrategyBNfp(w, h, clearance=gap).execute(
        parts, rotations=sc["rotations"], timeout_budget=sc["budget"]
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    val = PlacementValidator(w, h, gap).validate(placements, parts)
    part_map = {p.id: p for p in parts}
    placed_area = sum(part_map[pl.part_id].area for pl in placements if pl.part_id in part_map)
    total_area = sum(p.area for p in parts)
    sheet_util = (placed_area / (w * h)) * 100.0

    # Envelope utilization (how compactly the placed parts sit)
    envelope_area = 0.0
    if placements:
        from shapely.affinity import rotate as sh_rotate, translate as sh_translate
        polys = [
            sh_translate(
                sh_rotate(Polygon(part_map[pl.part_id].outer, part_map[pl.part_id].holes), pl.rotation, origin=(0, 0)),
                pl.x,
                pl.y,
            )
            for pl in placements
        ]
        min_x = min(g.bounds[0] for g in polys)
        min_y = min(g.bounds[1] for g in polys)
        max_x = max(g.bounds[2] for g in polys)
        max_y = max(g.bounds[3] for g in polys)
        envelope_area = (max_x - min_x) * (max_y - min_y)
    envelope_util = (placed_area / envelope_area * 100.0) if envelope_area > 0 else 0.0

    return {
        "name": sc["name"],
        "kind": "single",
        "requested": len(parts),
        "placed": val.placed_parts,
        "missing": val.missing_parts,
        "complete": val.complete,
        "geometry_valid": val.geometry_valid,
        "overlaps": val.overlap_count,
        "out_of_bounds": val.out_of_bounds_count,
        "clearance_violations": val.clearance_violations,
        "sheet_util_pct": round(sheet_util, 2),
        "envelope_util_pct": round(envelope_util, 2),
        "placed_area_pct": round((placed_area / total_area * 100.0) if total_area else 0.0, 2),
        "sheets": 1,
        "duration_ms": round(elapsed_ms, 1),
    }


def run_multi(sc: Dict[str, Any]) -> Dict[str, Any]:
    parts = sc["parts"]
    formatos = sc["formatos"]
    gap = sc["gap"]
    t0 = time.perf_counter()
    res = otimizar_formatos(
        parts, formatos, gap=gap, rotations=sc["rotations"], timeout_budget=sc["budget"]
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    best_idx = res["melhor_indice"]
    best = res["cenarios"][best_idx]

    # Independent strict validation of every sheet in every scenario
    all_valid = True
    overlaps = 0
    oob = 0
    clearance_err = 0
    part_map = {p.id: p for p in parts}

    for cen in res["cenarios"]:
        seen_ids = set()
        fw, fh = cen["formato"]
        validator = PlacementValidator(fw, fh, gap)
        for ch in cen["chapas"]:
            pls = [Placement(**p) for p in ch["placements"]]
            ch_parts = [part_map[p.part_id] for p in pls if p.part_id in part_map]
            val = validator.validate(pls, ch_parts)
            if not val.geometry_valid or not val.complete:
                all_valid = False
            overlaps += val.overlap_count
            oob += val.out_of_bounds_count
            clearance_err += val.clearance_violations
            for p in pls:
                if p.part_id in seen_ids:
                    all_valid = False
                seen_ids.add(p.part_id)
        if cen["completo"] and len(seen_ids) != len(parts):
            all_valid = False

    placed_best = sum(len(ch["placements"]) for ch in best["chapas"])
    return {
        "name": sc["name"],
        "kind": "multi",
        "requested": len(parts),
        "placed": placed_best,
        "missing": len(best["faltantes"]),
        "complete": best["completo"],
        "geometry_valid": all_valid,
        "overlaps": overlaps,
        "out_of_bounds": oob,
        "clearance_violations": clearance_err,
        "sheet_util_pct": round(best["aproveitamento_percentual"], 2),
        "envelope_util_pct": 0.0,
        "best_format": best["formato"],
        "sheets": best["quantidade_chapas"],
        "purchased_area": round(best["area_comprada_mm2"], 1),
        "duration_ms": round(elapsed_ms, 1),
    }


def run_all() -> List[Dict[str, Any]]:
    results = []
    for sc in build_scenarios():
        if sc["kind"] == "single":
            results.append(run_single(sc))
        else:
            results.append(run_multi(sc))
    return results


def print_table(results: List[Dict[str, Any]], baseline: Optional[List[Dict[str, Any]]] = None) -> None:
    base_map = {r["name"]: r for r in baseline} if baseline else {}
    header = (
        f"{'Scenario':<40} | {'Placed':>7} | {'Valid':>5} | {'Sheets':>6} | "
        f"{'Util%':>6} | {'Env%':>6} | {'Time(ms)':>9}"
    )
    if baseline:
        header += f" | {'dPlaced':>7} | {'dSheets':>7} | {'dUtil%':>7} | {'Speedup':>8}"
    print(header)
    print("-" * len(header))

    total_ms = 0.0
    base_total_ms = 0.0
    for r in results:
        total_ms += r["duration_ms"]
        placed_str = f"{r['placed']}/{r['requested']}"
        valid_str = "OK" if r["geometry_valid"] else "FAIL"
        line = (
            f"{r['name']:<40} | {placed_str:>7} | {valid_str:>5} | {r['sheets']:>6} | "
            f"{r['sheet_util_pct']:>6.2f} | {r['envelope_util_pct']:>6.2f} | {r['duration_ms']:>9.1f}"
        )
        if r["name"] in base_map:
            b = base_map[r["name"]]
            base_total_ms += b["duration_ms"]
            dp = r["placed"] - b["placed"]
            ds = r["sheets"] - b["sheets"]
            du = r["sheet_util_pct"] - b["sheet_util_pct"]
            sp = b["duration_ms"] / max(r["duration_ms"], 0.1)
            line += f" | {dp:>+7d} | {ds:>+7d} | {du:>+7.2f} | {sp:>7.2f}x"
        print(line)

    print("-" * len(header))
    complete_cnt = sum(1 for r in results if r["complete"])
    valid_cnt = sum(1 for r in results if r["geometry_valid"])
    summary = f"TOTAL: {complete_cnt}/{len(results)} complete | {valid_cnt}/{len(results)} valid | {total_ms:.1f} ms"
    if baseline and base_total_ms > 0:
        base_complete = sum(1 for r in baseline if r["complete"])
        summary += f" (baseline: {base_complete}/{len(baseline)} complete, {base_total_ms:.1f} ms, overall speedup: {base_total_ms / max(total_ms, 0.1):.2f}x)"
    print(summary)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", dest="json_out", help="Write JSON results to file")
    parser.add_argument("--compare", dest="compare_in", help="Compare against baseline JSON file")
    args = parser.parse_args()

    results = run_all()
    baseline = None
    if args.compare_in:
        with open(args.compare_in, "r", encoding="utf-8") as f:
            baseline = json.load(f)

    print_table(results, baseline)

    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump(results, f, indent=2)

    if any(not r["geometry_valid"] for r in results):
        sys.exit(1)


if __name__ == "__main__":
    main()
