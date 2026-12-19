"""Deterministic contour packing; bounded heuristic, not a global optimum."""
import math
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

from shapely import dwithin
from shapely.affinity import rotate, scale, translate
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

from app.calculo.true_shape.models import Placement
from app.calculo.true_shape.nfp_real import RealNfpProvider
from app.calculo.true_shape.rotation_fit import angular_candidates, envelope_orientation

EPS = 1e-6


def _add_unique_angle(dest: List[float], angle: float, tol_deg: float = 0.25) -> None:
    a = round(float(angle) % 360.0, 7)
    if a >= 360.0 - 1e-7:
        a = 0.0
    for existing in dest:
        diff = abs(a - existing)
        if min(diff, 360.0 - diff) < tol_deg:
            return
    dest.append(a)


def _obb_angles(poly: Polygon) -> List[float]:
    """Return sorted angles aligning the polygon's minimum rotated rectangle to axes."""
    try:
        mrr = poly.minimum_rotated_rectangle
        if mrr.geom_type != 'Polygon':
            return []
        coords = list(mrr.exterior.coords)
        best_len = -1.0
        best_ang = 0.0
        for a, b in zip(coords, coords[1:]):
            dx, dy = b[0] - a[0], b[1] - a[1]
            seg_len = math.hypot(dx, dy)
            if seg_len > best_len:
                best_len = seg_len
                best_ang = math.degrees(math.atan2(dy, dx))
        if best_len <= 1e-9:
            return []
        out: List[float] = []
        for k in (0.0, 90.0, 180.0, 270.0):
            _add_unique_angle(out, k - best_ang, tol_deg=0.25)
        out.sort()
        return out
    except Exception:
        return []


def _significant_edge_angles(poly: Polygon, limit_edges: int = 8) -> List[float]:
    coords = list(poly.exterior.coords)
    edges = []
    perim = 0.0
    for a, b in zip(coords, coords[1:]):
        dx, dy = b[0] - a[0], b[1] - a[1]
        seg_len = math.hypot(dx, dy)
        if seg_len > 1e-9:
            perim += seg_len
            edges.append((seg_len, math.degrees(math.atan2(dy, dx))))
    edges.sort(key=lambda item: -item[0])
    min_len = perim * 0.01 if len(edges) > 12 else 0.0
    out: List[float] = []
    used = 0
    for seg_len, ang in edges:
        if seg_len < min_len:
            break
        added_before = len(out)
        for k in (0.0, 90.0, 180.0, 270.0):
            _add_unique_angle(out, k - ang, tol_deg=0.25)
        if len(out) > added_before:
            used += 1
            if used >= limit_edges:
                break
    return out


def angles_for(poly, rotations):
    if rotations is not None:
        return list(dict.fromkeys(float(a) % 360 for a in rotations))
    # Cardinal first so 0 deg is always canonical, then OBB alignments, 45-deg diagonals,
    # longest edges, and full 15-deg multi-directional grid.
    angles: List[float] = []
    for a in (0.0, 90.0, 180.0, 270.0):
        _add_unique_angle(angles, a, tol_deg=0.25)
    for a in _obb_angles(poly):
        _add_unique_angle(angles, a, tol_deg=0.25)
    for a in (45.0, 135.0, 225.0, 315.0):
        _add_unique_angle(angles, a, tol_deg=0.25)
    for a in _significant_edge_angles(poly, limit_edges=8):
        _add_unique_angle(angles, a, tol_deg=0.25)
    for a in range(0, 360, 15):
        _add_unique_angle(angles, a, tol_deg=0.25)
    return angles[:96]


def vertices(geom):
    if geom.is_empty:
        return []
    if geom.geom_type == 'Polygon':
        return list(geom.exterior.coords) + [xy for r in geom.interiors for xy in r.coords]
    if geom.geom_type in ('Point', 'LineString', 'LinearRing'):
        return list(geom.coords)
    return [xy for g in geom.geoms for xy in vertices(g)]


def _shape_key(poly: Polygon) -> Tuple:
    ext = tuple((round(x, 6), round(y, 6)) for x, y in poly.exterior.coords)
    ints = tuple(
        tuple((round(x, 6), round(y, 6)) for x, y in r.coords)
        for r in poly.interiors
    )
    return (ext, ints)


def _min_max_obb_dims(poly: Polygon) -> Tuple[float, float]:
    try:
        mrr = poly.minimum_rotated_rectangle
        if mrr.geom_type == 'Polygon':
            coords = list(mrr.exterior.coords)
            if len(coords) >= 4:
                d1 = math.hypot(coords[1][0] - coords[0][0], coords[1][1] - coords[0][1])
                d2 = math.hypot(coords[2][0] - coords[1][0], coords[2][1] - coords[1][1])
                return (min(d1, d2), max(d1, d2))
    except Exception:
        pass
    b = poly.bounds
    w, h = b[2] - b[0], b[3] - b[1]
    return (min(w, h), max(w, h))


def _hole_mask_and_poly(poly: Polygon, other: Polygon) -> Tuple[Tuple[int, ...], Polygon]:
    """Keep only interior rings of `poly` that can physically contain `other`."""
    if not poly.interiors:
        return ((), poly)
    ob = other.bounds
    ow = ob[2] - ob[0]
    oh = ob[3] - ob[1]
    oa = other.area
    kept_idx = []
    kept_rings = []
    for idx, ring in enumerate(poly.interiors):
        hp = Polygon(ring)
        hb = hp.bounds
        if hp.area + 1e-6 >= oa and (hb[2] - hb[0]) + 1e-6 >= ow and (hb[3] - hb[1]) + 1e-6 >= oh:
            kept_idx.append(idx)
            kept_rings.append(ring)
    mask = tuple(kept_idx)
    if len(kept_rings) == len(poly.interiors):
        return (mask, poly)
    return (mask, Polygon(poly.exterior, kept_rings))


class _GeometryCache:
    """Per-run (and cross-sheet/cross-format) cache for angles, decompositions, and NFPs."""

    def __init__(self, clearance: float):
        self.clearance = clearance
        self._angles_cache: Dict[
            Tuple[Tuple, Optional[Tuple[float, ...]]],
            Tuple[List[float], List[float], List[float]],
        ] = {}
        self._rotated_cache: Dict[
            Tuple[Tuple, float],
            Tuple[Polygon, Tuple[float, float, float, float], Tuple[float, float]],
        ] = {}
        self._forbidden_cache: Dict[
            Tuple[Tuple, float],
            Tuple[Polygon, List[Tuple[Polygon, Tuple[float, float, float, float], Tuple[float, float], float]]],
        ] = {}
        self._decomp_cache: Dict[Tuple[Tuple, float, bool, Tuple[int, ...]], List[Polygon]] = {}
        self._nfp_cache: Dict[
            Tuple[Tuple, float, Tuple, float],
            Optional[Tuple[Any, Tuple[float, float, float, float]]],
        ] = {}
        self._obb_dims_cache: Dict[Tuple, Tuple[float, float]] = {}
        self._fit_cache: Dict[Tuple, List[float]] = {}

    def obb_dims(self, skey: Tuple, poly: Polygon) -> Tuple[float, float]:
        dims = self._obb_dims_cache.get(skey)
        if dims is None:
            dims = _min_max_obb_dims(poly)
            self._obb_dims_cache[skey] = dims
        return dims

    def get_angles(
        self, skey: Tuple, poly: Polygon, rotations: Optional[Sequence[float]]
    ) -> Tuple[List[float], List[float], List[float]]:
        """Return (ortho_angles, diag_angles, fine_angles) after exact rotational symmetry pruning."""
        rot_key = tuple(float(a) % 360.0 for a in rotations) if rotations is not None else None
        ckey = (skey, rot_key)
        cached = self._angles_cache.get(ckey)
        if cached is not None:
            return cached

        raw_angles = angles_for(poly, rotations)
        area = poly.area
        sym_tol = max(1e-4, area * 1e-5)
        kept_angles: List[float] = []
        kept_norms: List[Tuple[Polygon, float, float]] = []

        for ang in raw_angles:
            rot_p = rotate(poly, ang, origin=(0, 0)) if ang != 0.0 else poly
            b = rot_p.bounds
            rw, rh = b[2] - b[0], b[3] - b[1]
            norm_p = translate(rot_p, -b[0], -b[1])
            is_dup = False
            for prev_p, pw, ph in kept_norms:
                if abs(rw - pw) <= 1e-3 and abs(rh - ph) <= 1e-3:
                    if norm_p.symmetric_difference(prev_p).area <= sym_tol:
                        is_dup = True
                        break
            if not is_dup:
                kept_angles.append(ang)
                kept_norms.append((norm_p, rw, rh))

        if rotations is not None:
            res = (kept_angles, [], [])
            self._angles_cache[ckey] = res
            return res

        # Tier 0: cardinal + OBB alignments (straightens oblique DXF contours cleanly)
        ortho_raw: List[float] = []
        for a in (0.0, 90.0, 180.0, 270.0):
            _add_unique_angle(ortho_raw, a, tol_deg=0.25)
        for a in _obb_angles(poly):
            _add_unique_angle(ortho_raw, a, tol_deg=0.25)

        # Tier 1: 45-deg diagonals + top 2 longest edge alignments
        diag_raw: List[float] = []
        for a in (45.0, 135.0, 225.0, 315.0):
            _add_unique_angle(diag_raw, a, tol_deg=0.25)
        for a in _significant_edge_angles(poly, limit_edges=2):
            _add_unique_angle(diag_raw, a, tol_deg=0.25)

        def match_kept(raw_list: List[float]) -> set:
            matched = set()
            for ra in raw_list:
                for ka in kept_angles:
                    diff = abs(ra - ka)
                    if min(diff, 360.0 - diff) < 0.25:
                        matched.add(ka)
                        break
            return matched

        ortho_set = match_kept(ortho_raw)
        diag_set = match_kept(diag_raw) - ortho_set

        ortho_angles = [a for a in kept_angles if a in ortho_set]
        diag_angles = [a for a in kept_angles if a in diag_set]
        fine_angles = [a for a in kept_angles if a not in ortho_set and a not in diag_set]

        if not ortho_angles:
            ortho_angles = kept_angles
            diag_angles = []
            fine_angles = []

        res = (ortho_angles, diag_angles, fine_angles)
        self._angles_cache[ckey] = res
        return res

    def fits_envelope(self, skey, poly, angle, width, height):
        _, b, _ = self.get_rotated(skey, poly, angle)
        return b[2] - b[0] <= width + EPS and b[3] - b[1] <= height + EPS

    def fit_angles(self, skey, poly, width, height, orthos, deadline):
        key = (skey, width, height)
        if key in self._fit_cache:
            return self._fit_cache[key]
        angles = [a for a in orthos if self.fits_envelope(skey, poly, a, width, height)]
        if not angles:
            angles = angular_candidates(poly, width, height, deadline)
            if angles is None:
                return []
        self._fit_cache[key] = angles
        return angles

    def get_rotated(
        self, skey: Tuple, poly: Polygon, angle: float
    ) -> Tuple[Polygon, Tuple[float, float, float, float], Tuple[float, float]]:
        ckey = (skey, angle)
        cached = self._rotated_cache.get(ckey)
        if cached is not None:
            return cached
        moving = rotate(poly, angle, origin=(0, 0)) if angle != 0.0 else poly
        c = moving.centroid
        res = (moving, moving.bounds, (c.x, c.y))
        self._rotated_cache[ckey] = res
        return res

    def get_forbidden(self, skey: Tuple, poly: Polygon, angle: float):
        ckey = (skey, angle)
        cached = self._forbidden_cache.get(ckey)
        if cached is not None:
            return cached
        moving, _, _ = self.get_rotated(skey, poly, angle)
        gap = self.clearance
        if gap > 0.0:
            # mitre_limit=1.5 keeps 90-deg rectangles at 4 vertices while bounding acute spikes
            # and preserving exact >= gap Euclidean clearance along all edges and corners.
            forb = moving.buffer(gap, join_style=2, mitre_limit=1.5)
            if forb.geom_type != 'Polygon' or not forb.is_valid:
                forb = moving.buffer(gap, join_style=2)
        else:
            forb = moving

        shrunk_holes = []
        for ring in moving.interiors:
            raw_hole = Polygon(ring)
            sh = raw_hole.buffer(-gap, join_style=2, mitre_limit=1.5) if gap > 0.0 else raw_hole
            if not sh.is_empty and sh.area > EPS:
                if sh.geom_type == 'MultiPolygon':
                    for sub in sh.geoms:
                        if sub.area > EPS:
                            sc = sub.centroid
                            shrunk_holes.append((sub, sub.bounds, (sc.x, sc.y), sub.area))
                elif sh.geom_type == 'Polygon':
                    sc = sh.centroid
                    shrunk_holes.append((sh, sh.bounds, (sc.x, sc.y), sh.area))

        res = (forb, shrunk_holes)
        self._forbidden_cache[ckey] = res
        return res

    def _get_decomp(self, skey: Tuple, angle: float, is_fixed_forb: bool, mask: Tuple[int, ...], eff_poly: Polygon) -> List[Polygon]:
        dkey = (skey, angle, is_fixed_forb, mask)
        cached = self._decomp_cache.get(dkey)
        if cached is not None:
            return cached
        poly_to_decomp = eff_poly if is_fixed_forb else scale(eff_poly, xfact=-1, yfact=-1, origin=(0, 0))
        parts = RealNfpProvider.decompose_convex(poly_to_decomp)
        self._decomp_cache[dkey] = parts
        return parts

    def get_nfp(
        self,
        fixed_key: Tuple,
        fixed_poly: Polygon,
        fixed_angle: float,
        moving_key: Tuple,
        moving_poly: Polygon,
        moving_angle: float,
    ):
        ckey = (fixed_key, fixed_angle, moving_key, moving_angle)
        if ckey in self._nfp_cache:
            return self._nfp_cache[ckey]
        forb, _ = self.get_forbidden(fixed_key, fixed_poly, fixed_angle)
        moving, _, _ = self.get_rotated(moving_key, moving_poly, moving_angle)
        try:
            f_mask, eff_fixed = _hole_mask_and_poly(forb, moving)
            m_mask, eff_moving = _hole_mask_and_poly(moving, forb)
            fixed_parts = self._get_decomp(fixed_key, fixed_angle, True, f_mask, eff_fixed)
            inv_parts = self._get_decomp(moving_key, moving_angle, False, m_mask, eff_moving)
            nfp = RealNfpProvider.generate_nfp_from_parts(fixed_parts, inv_parts)
            val = (nfp, nfp.bounds) if not nfp.is_empty else None
        except (ValueError, ArithmeticError):
            val = None
        self._nfp_cache[ckey] = val
        return val


def _extract_pocket_points(geom) -> List[Tuple[float, float]]:
    """Extract boundary vertices plus interior representative points for small feasible pockets."""
    pts = vertices(geom)
    if geom.is_empty:
        return pts
    if geom.geom_type == 'Polygon':
        rp = geom.representative_point()
        pts.append((rp.x, rp.y))
    elif geom.geom_type in ('MultiPolygon', 'GeometryCollection'):
        for sub in geom.geoms:
            if sub.geom_type == 'Polygon' and not sub.is_empty:
                rp = sub.representative_point()
                pts.append((rp.x, rp.y))
    return pts


def _make_rank(
    objective: str,
    nested: bool,
    p_min_x: float,
    p_min_y: float,
    p_max_x: float,
    p_max_y: float,
    cx0: float,
    cy0: float,
    cx1: float,
    cy1: float,
    ccx: float,
    ccy: float,
    sw: float,
    sh: float,
    gap: float,
    angle: float,
):
    # Inside a hole, the enclosing frame fixes overall ex/ey; pack tightly bottom-left with
    # minimal top-right profile (cy1, cx1) so multiple inserts fit cleanly inside the same hole.
    if nested:
        return (False, round(cy1, 6), round(cx1, 6), round(cy0, 6), round(cx0, 6), angle)

    if p_min_x <= p_max_x:
        ex = max(p_max_x, cx1) - min(p_min_x, cx0)
        ey = max(p_max_y, cy1) - min(p_min_y, cy0)
    else:
        ex = cx1 - cx0
        ey = cy1 - cy0

    if objective == 'min_area':
        return (True, round(ex * ey, 4), round(ey, 6), round(ex, 6), round(cy1, 6), round(cx1, 6), round(cy0, 6), round(cx0, 6), angle)
    if objective == 'min_x':
        return (True, round(ex, 6), round(ey, 6), round(cx1, 6), round(cy1, 6), round(cx0, 6), round(cy0, 6), angle)
    if objective == 'wall_hug':
        # Push solid material toward the sheet walls/corners (via centroid wall distance),
        # turning concave bays inward to preserve a large open center.
        bbox_wall = min(abs(cx0 - gap), abs((sw - gap) - cx1)) + min(abs(cy0 - gap), abs((sh - gap) - cy1))
        cent_wall = min(abs(ccx - gap), abs((sw - gap) - ccx)) + min(abs(ccy - gap), abs((sh - gap) - ccy))
        return (True, round(bbox_wall, 4), round(cent_wall, 4), round(ex * ey, 4), round(cy0, 6), round(cx0, 6), angle)
    # Default: 'min_y' (bottom-left strip)
    return (True, round(ey, 6), round(ex, 6), round(cy1, 6), round(cx1, 6), round(cy0, 6), round(cx0, 6), angle)


class StrategyBNfp:
    def __init__(self, sheet_width, sheet_height, clearance=0.0, _cache: Optional[_GeometryCache] = None):
        if not all(math.isfinite(v) for v in (sheet_width, sheet_height, clearance)) or min(sheet_width, sheet_height) <= 0 or clearance < 0:
            raise ValueError('Invalid sheet or clearance')
        self.sheet_width = sheet_width
        self.sheet_height = sheet_height
        self.clearance = clearance
        self._shared_cache = _cache if (_cache is not None and abs(_cache.clearance - clearance) <= 1e-12) else None

    def _can_fit_sheet(self, skey: Tuple, poly: Polygon, cache: _GeometryCache) -> bool:
        eff_w = self.sheet_width - 2.0 * self.clearance
        eff_h = self.sheet_height - 2.0 * self.clearance
        if eff_w <= 0 or eff_h <= 0:
            return False
        _, max_d = cache.obb_dims(skey, poly)
        # The short side of a minimum-area OBB is not necessarily the minimum
        # projection width. Never prune a valid off-grid orientation on that basis.
        if poly.area > eff_w * eff_h + EPS:
            return False
        if max_d > math.hypot(eff_w, eff_h) + EPS:
            return False
        return True

    def _pack_order(
        self,
        order,
        geometries: Dict[str, Polygon],
        shape_keys: Dict[str, Tuple],
        has_holes: Dict[str, bool],
        max_hole_area: Dict[str, float],
        cache: _GeometryCache,
        rotations,
        objective: str,
        angle_tier: int,
        deadline: float,
    ) -> Tuple[List[Placement], List[Polygon]]:
        """Pack `order` on one sheet.
        angle_tier: 0 = ortho (+ automatic per-part fallback to tier 1 & 2 if unplaced),
                    1 = ortho + diag (+ fallback to tier 2),
                    2 = all angles (ortho + diag + fine).
        """
        gap = self.clearance
        sw = self.sheet_width
        sh = self.sheet_height
        placed_polys: List[Polygon] = []
        # Each placed entry: (poly, bounds, skey, angle, tx, ty, orig_poly)
        placed_meta: List[Tuple[Polygon, Tuple[float, float, float, float], Tuple, float, float, float, Polygon]] = []
        # Active holes of placed parts: (raw_hole_poly, raw_hole_bounds, shrunk_hole_poly, shrunk_bounds, shrunk_centroid, shrunk_area)
        active_holes: List[Tuple[Polygon, Tuple[float, float, float, float], Polygon, Tuple[float, float, float, float], Tuple[float, float], float]] = []
        hole_envelopes = []

        # Incremental feasible region cache per (skey, angle): (applied_placed_count, free_geom, lo_x, lo_y, hi_x, hi_y)
        free_region_state: Dict[Tuple[Tuple, float], Tuple[int, Any, float, float, float, float]] = {}

        p_min_x = float('inf')
        p_min_y = float('inf')
        p_max_x = float('-inf')
        p_max_y = float('-inf')

        output: List[Placement] = []
        failed_shapes = set()

        n = len(order)
        suffix_max_hole = [0.0] * (n + 1)
        for idx in range(n - 1, -1, -1):
            suffix_max_hole[idx] = max(suffix_max_hole[idx + 1], max_hole_area[order[idx].id])

        for idx, part in enumerate(order):
            if time.monotonic() >= deadline:
                break
            pid = part.id
            poly = geometries[pid]
            skey = shape_keys[pid]

            if skey in failed_shapes and suffix_max_hole[idx + 1] < poly.area - EPS:
                continue
            if not self._can_fit_sheet(skey, poly, cache):
                failed_shapes.add(skey)
                continue

            ortho_angles, diag_angles, fine_angles = cache.get_angles(skey, poly, rotations)
            if angle_tier == 0:
                angle_passes = [ortho_angles]
                if diag_angles:
                    angle_passes.append(diag_angles)
                if fine_angles:
                    angle_passes.append(fine_angles)
            elif angle_tier == 1:
                angle_passes = [ortho_angles + diag_angles]
                if fine_angles:
                    angle_passes.append(fine_angles)
            else:
                angle_passes = [ortho_angles + diag_angles + fine_angles]

            if rotations is None:
                known = ortho_angles + diag_angles + fine_angles
                # If every sampled orientation misses the sheet, solve the
                # continuous width/height constraints for this contour.
                if not any(cache.fits_envelope(skey, poly, a, sw-2*gap, sh-2*gap) for a in known):
                    extra = cache.fit_angles(skey, poly, sw-2*gap, sh-2*gap, ortho_angles, deadline)
                    angle_passes[0] = angle_passes[0] + extra

                # Align against the axes of already placed holes, not only the
                # sheet axes. Try feasible local angles on the first pass even
                # when the part also fits somewhere outside the hole.
                extras = []
                angular_holes_seen = set()
                for sh_area, align, hw, hh in hole_envelopes:
                    if time.monotonic() >= deadline:
                        break
                    if sh_area + EPS < poly.area:
                        continue
                    key = (align, hw, hh)
                    if key in angular_holes_seen:
                        continue
                    angular_holes_seen.add(key)
                    for a in cache.fit_angles(skey, poly, hw, hh, ortho_angles, deadline):
                        world = (a - align) % 360.0
                        # Do not round or collapse distinct narrow feasible angles.
                        if not any(min(abs(world - old), 360 - abs(world - old)) < 1e-8
                                   for old in angle_passes[0] + extras):
                            extras.append(world)
                angle_passes[0] = angle_passes[0] + extras

            choice = None
            score = None
            part_area = poly.area
            num_placed = len(placed_meta)

            for pass_idx, angle_list in enumerate(angle_passes):
                if pass_idx > 0 and choice is not None:
                    break
                for angle in angle_list:
                    if time.monotonic() >= deadline:
                        break
                    moving, mb, (mcx, mcy) = cache.get_rotated(skey, poly, angle)
                    x0, y0, x1, y1 = mb
                    mw = x1 - x0
                    mh = y1 - y0
                    lo_x, lo_y = gap - x0, gap - y0
                    hi_x, hi_y = sw - gap - x1, sh - gap - y1
                    if hi_x < lo_x - EPS or hi_y < lo_y - EPS:
                        continue
                    hi_x = max(lo_x, hi_x)
                    hi_y = max(lo_y, hi_y)

                    # Explicit hole anchors for exact-fit, circular, and rotated hole inserts
                    raw_candidates: List[Tuple[float, float]] = []
                    relevant_holes = []
                    for h_entry in active_holes:
                        _, _, sh_poly, shb, (shcx, shcy), sh_area = h_entry
                        if sh_area + EPS >= part_area and (shb[2] - shb[0]) + EPS >= mw and (shb[3] - shb[1]) + EPS >= mh:
                            relevant_holes.append(h_entry)
                            hx, hy, Hx, Hy = shb
                            raw_candidates.extend([
                                (hx - x0, hy - y0),
                                (Hx - x1, Hy - y1),
                                (hx - x0, Hy - y1),
                                (Hx - x1, hy - y0),
                                (shcx - mcx, shcy - mcy),
                                ((hx + Hx - x0 - x1) * 0.5, (hy + Hy - y0 - y1) * 0.5),
                            ])

                    # Incremental feasible region update for (skey, angle)
                    fkey = (skey, angle)
                    state = free_region_state.get(fkey)
                    if state is None:
                        if hi_x - lo_x < EPS and hi_y - lo_y < EPS:
                            free_reg = Point(lo_x, lo_y)
                        elif hi_x - lo_x < EPS or hi_y - lo_y < EPS:
                            free_reg = LineString([(lo_x, lo_y), (hi_x, hi_y)])
                        else:
                            free_reg = box(lo_x, lo_y, hi_x, hi_y)
                        applied = 0
                    else:
                        applied, free_reg, lo_x, lo_y, hi_x, hi_y = state

                    if applied < num_placed and not free_reg.is_empty:
                        fb_cur = free_reg.bounds
                        new_nfps = []
                        for p_i in range(applied, num_placed):
                            if time.monotonic() >= deadline:
                                break
                            _, _, f_key, f_ang, fx, fy, f_orig = placed_meta[p_i]
                            nfp_entry = cache.get_nfp(f_key, f_orig, f_ang, skey, poly, angle)
                            if nfp_entry is None:
                                continue
                            nfp0, nb = nfp_entry
                            if nb[2] + fx < fb_cur[0] - EPS or nb[0] + fx > fb_cur[2] + EPS or nb[3] + fy < fb_cur[1] - EPS or nb[1] + fy > fb_cur[3] + EPS:
                                continue
                            new_nfps.append(translate(nfp0, fx, fy))
                        if time.monotonic() < deadline:
                            if len(new_nfps) == 1:
                                free_reg = free_reg.difference(new_nfps[0])
                            elif len(new_nfps) > 1:
                                free_reg = free_reg.difference(unary_union(new_nfps))
                            applied = num_placed
                            free_region_state[fkey] = (applied, free_reg, lo_x, lo_y, hi_x, hi_y)
                    elif state is None:
                        free_region_state[fkey] = (applied, free_reg, lo_x, lo_y, hi_x, hi_y)

                    if not free_reg.is_empty:
                        raw_candidates.extend(_extract_pocket_points(free_reg))
                    # GEOS difference of closed regions can erase a legal
                    # zero-width corridor or point of exact contact. Add only
                    # bounding-edge contact anchors in such degenerate cases;
                    # the same precise gap/collision checks still decide.
                    if free_reg.is_empty or hi_x - lo_x < EPS or hi_y - lo_y < EPS:
                        raw_candidates.extend(((lo_x, lo_y), (hi_x, lo_y),
                                               (lo_x, hi_y), (hi_x, hi_y)))
                        for _, fb, *_ in placed_meta:
                            if time.monotonic() >= deadline:
                                break
                            left, right = fb[0] - gap - x1, fb[2] + gap - x0
                            below, above = fb[1] - gap - y1, fb[3] + gap - y0
                            raw_candidates.extend((x, y) for x in (left, right)
                                for y in (lo_y, hi_y, fb[1] - y0, fb[3] - y1))
                            raw_candidates.extend((x, y) for y in (below, above)
                                for x in (lo_x, hi_x, fb[0] - x0, fb[2] - x1))

                    if not raw_candidates:
                        continue

                    # Deduplicate & compute optimistic rank for branch-and-bound pruning
                    seen_xy = set()
                    scored_cands = []
                    for x, y in raw_candidates:
                        if not (lo_x - EPS <= x <= hi_x + EPS and lo_y - EPS <= y <= hi_y + EPS):
                            continue
                        qkey = (round(x, 4), round(y, 4))
                        if qkey in seen_xy:
                            continue
                        seen_xy.add(qkey)

                        cx0, cy0, cx1, cy1 = x0 + x, y0 + y, x1 + x, y1 + y
                        if cx0 < gap - EPS or cy0 < gap - EPS or cx1 > sw - gap + EPS or cy1 > sh - gap + EPS:
                            continue

                        maybe_nested = False
                        for h_entry in relevant_holes:
                            hb = h_entry[1]
                            if hb[0] - EPS <= cx0 and hb[1] - EPS <= cy0 and cx1 <= hb[2] + EPS and cy1 <= hb[3] + EPS:
                                maybe_nested = True
                                break

                        opt_rank = _make_rank(
                            objective, maybe_nested, p_min_x, p_min_y, p_max_x, p_max_y,
                            cx0, cy0, cx1, cy1, mcx + x, mcy + y, sw, sh, gap, angle,
                        )
                        if score is not None and opt_rank >= score:
                            continue
                        scored_cands.append((opt_rank, maybe_nested, x, y, cx0, cy0, cx1, cy1))

                    if not scored_cands:
                        continue
                    scored_cands.sort(key=lambda item: item[0])

                    for opt_rank, maybe_nested, x, y, cx0, cy0, cx1, cy1 in scored_cands:
                        if score is not None and opt_rank >= score:
                            break
                        if time.monotonic() >= deadline:
                            break

                        candidate = translate(moving, x, y)

                        # Collision & clearance validation with bbox pre-filter
                        collides = False
                        for f_poly, fb, _, _, _, _, _ in placed_meta:
                            if cx1 + gap - EPS < fb[0] or fb[2] + gap - EPS < cx0 or cy1 + gap - EPS < fb[1] or fb[3] + gap - EPS < cy0:
                                continue
                            if gap > 0.0:
                                if dwithin(candidate, f_poly, gap - EPS):
                                    if candidate.distance(f_poly) < gap - EPS or candidate.intersection(f_poly).area > EPS:
                                        collides = True
                                        break
                            else:
                                if candidate.intersects(f_poly) and candidate.intersection(f_poly).area > EPS:
                                    collides = True
                                    break
                        if collides:
                            continue

                        nested = False
                        if maybe_nested:
                            for h_poly, hb, _, _, _, _ in relevant_holes:
                                if hb[0] - EPS <= cx0 and hb[1] - EPS <= cy0 and cx1 <= hb[2] + EPS and cy1 <= hb[3] + EPS:
                                    if h_poly.covers(candidate):
                                        nested = True
                                        break

                        exact_rank = opt_rank if nested == maybe_nested else _make_rank(
                            objective, nested, p_min_x, p_min_y, p_max_x, p_max_y,
                            cx0, cy0, cx1, cy1, mcx + x, mcy + y, sw, sh, gap, angle,
                        )
                        if score is None or exact_rank < score:
                            score = exact_rank
                            choice = (Placement(part_id=pid, x=x, y=y, rotation=angle), candidate, (cx0, cy0, cx1, cy1), angle, x, y)

            if choice is not None:
                pl_obj, cand_poly, cb, pl_ang, pl_x, pl_y = choice
                output.append(pl_obj)
                placed_polys.append(cand_poly)
                placed_meta.append((cand_poly, cb, skey, pl_ang, pl_x, pl_y, poly))
                p_min_x = min(p_min_x, cb[0])
                p_min_y = min(p_min_y, cb[1])
                p_max_x = max(p_max_x, cb[2])
                p_max_y = max(p_max_y, cb[3])

                if has_holes[pid]:
                    _, shrunk_list = cache.get_forbidden(skey, poly, pl_ang)
                    raw_holes = [Polygon(r) for r in cand_poly.interiors]
                    for sh_poly, shb, (shcx, shcy), sh_area in shrunk_list:
                        sh_t = translate(sh_poly, pl_x, pl_y)
                        shb_t = (shb[0] + pl_x, shb[1] + pl_y, shb[2] + pl_x, shb[3] + pl_y)
                        matched_raw = None
                        for rh in raw_holes:
                            if rh.contains(sh_t.representative_point()):
                                matched_raw = rh
                                break
                        if matched_raw is None:
                            matched_raw = sh_t
                        active_holes.append((matched_raw, matched_raw.bounds, sh_t, shb_t, (shcx + pl_x, shcy + pl_y), sh_area))
                        if rotations is None:
                            align = envelope_orientation(sh_poly)
                            bounds = rotate(sh_poly, align, origin=(0, 0)).bounds
                            hole_envelopes.append((sh_area, align, bounds[2]-bounds[0], bounds[3]-bounds[1]))
            else:
                if suffix_max_hole[idx + 1] < part_area - EPS:
                    failed_shapes.add(skey)

        return output, placed_polys

    def execute(self, parts, rotations=None, timeout_budget=None):
        deadline = time.monotonic() + timeout_budget if timeout_budget is not None else float('inf')
        geometries = {p.id: Polygon(p.outer, p.holes) for p in parts}
        if len(geometries) != len(parts) or any(not p.is_valid or p.is_empty or p.area <= 0 for p in geometries.values()):
            raise ValueError('Invalid or duplicate part geometry')
        gap = self.clearance
        sheet = box(gap, gap, self.sheet_width - gap, self.sheet_height - gap) if min(self.sheet_width, self.sheet_height) > 2 * gap else Polygon()
        if sheet.is_empty or not parts or time.monotonic() >= deadline:
            return []

        cache = self._shared_cache if self._shared_cache is not None else _GeometryCache(gap)

        outer_areas = {p.id: Polygon(p.outer).area for p in parts}
        shape_keys = {p.id: _shape_key(geometries[p.id]) for p in parts}
        has_holes = {p.id: bool(geometries[p.id].interiors) for p in parts}
        max_hole_area = {
            p.id: max((Polygon(r).area for r in geometries[p.id].interiors), default=0.0)
            for p in parts
        }
        max_dims = {
            p.id: max(geometries[p.id].bounds[2] - geometries[p.id].bounds[0],
                      geometries[p.id].bounds[3] - geometries[p.id].bounds[1])
            for p in parts
        }

        order_outer = sorted(parts, key=lambda p: (-outer_areas[p.id], p.id))
        order_grouped = sorted(parts, key=lambda p: (not has_holes[p.id], -outer_areas[p.id], shape_keys[p.id], p.id))
        order_max_dim = sorted(parts, key=lambda p: (-max_dims[p.id], -outer_areas[p.id], p.id))
        order_net = sorted(parts, key=lambda p: (-geometries[p.id].area, p.id))

        # Fast Tier-0 trials (cardinal + OBB, with automatic per-part fallback to diagonal/fine)
        tier0_trials = [
            (order_outer, 'min_y', 0),
            (order_grouped, 'min_area', 0),
            (order_max_dim, 'min_x', 0),
            (order_grouped, 'wall_hug', 0),
            (order_outer, 'min_area', 0),
            (order_net, 'min_y', 0),
        ]

        best: List[Placement] = []
        best_rank = None
        seen = set()

        def evaluate_trial(order, objective, angle_tier):
            nonlocal best, best_rank
            key = (tuple(p.id for p in order), objective, angle_tier)
            if key in seen or time.monotonic() >= deadline:
                return
            seen.add(key)
            output, placed = self._pack_order(
                order, geometries, shape_keys, has_holes, max_hole_area,
                cache, rotations, objective, angle_tier, deadline,
            )
            if not output:
                return
            all_placed = len(output) == len(parts)
            placed_area = sum(geometries[p.part_id].area for p in output)
            min_x = min(g.bounds[0] for g in placed)
            min_y = min(g.bounds[1] for g in placed)
            max_x = max(g.bounds[2] for g in placed)
            max_y = max(g.bounds[3] for g in placed)
            occupied = (max_x - min_x) * (max_y - min_y)
            # Complete single-sheet solution always wins; among partials (multi-sheet),
            # maximize placed material area first to minimize sheet count.
            rank = (not all_placed, -round(placed_area, 6), -len(output), round(occupied, 6))
            if best_rank is None or rank < best_rank:
                best_rank = rank
                best = output

        for t_idx, (order, objective, angle_tier) in enumerate(tier0_trials):
            if time.monotonic() >= deadline:
                break
            evaluate_trial(order, objective, angle_tier)
            # In multi-sheet/format comparison, once all remaining parts fit on 1 sheet
            # after trying at least 2 distinct objectives, stop early to save budget.
            if self._shared_cache is not None and len(best) == len(parts) and t_idx >= 1:
                break

        # If incomplete and budget remains, expand to multi-directional angles.
        # In multi-sheet batches where total part area exceeds a single sheet, avoid
        # exhaustive 15-deg Tier-2 sweeps (per-part fallback already covers diagonal fits).
        if rotations is None and len(best) < len(parts) and time.monotonic() < deadline:
            total_part_area = sum(g.area for g in geometries.values())
            eff_sheet_area = max(1.0, (self.sheet_width - 2.0 * gap) * (self.sheet_height - 2.0 * gap))
            multi_sheet_overflow = self._shared_cache is not None and total_part_area > 0.85 * eff_sheet_area
            tiers_to_try = (1,) if multi_sheet_overflow else (1, 2)
            for angle_tier in tiers_to_try:
                for order, objective in (
                    (order_grouped, 'min_area'),
                    (order_outer, 'min_y'),
                    (order_grouped, 'wall_hug'),
                    (order_max_dim, 'min_x'),
                ):
                    if time.monotonic() >= deadline:
                        break
                    evaluate_trial(order, objective, angle_tier)
                    if len(best) == len(parts):
                        break
                if len(best) == len(parts):
                    break

        return best


def _avaliar_chapa_posicionada(ps, restante, part_polys, w, h, gap):
    """Uma única avaliação geométrica e conservadora de sobras para todos os fluxos."""
    from app.calculo.cobranca_inteligente import avaliar_chapa
    from app.calculo.true_shape.validator import PlacementValidator

    validation = PlacementValidator(w, h, gap).validate(ps, restante)
    if not validation.geometry_valid or not ps:
        raise ValueError('Validador rejeitou arranjo')
    ids = {p.part_id for p in ps}
    area = sum(p.area for p in restante if p.id in ids)
    caixas = []
    for p in ps:
        g = translate(rotate(part_polys[p.part_id], p.rotation, origin=(0, 0)), p.x, p.y)
        gx0, gy0, gx1, gy1 = g.bounds
        gx0, gy0 = max(0.0, gx0), max(0.0, gy0)
        gx1, gy1 = min(float(w), gx1), min(float(h), gy1)
        caixas.append(dict(x=gx0, y=gy0, w=gx1-gx0, h=gy1-gy0))
    analise = avaliar_chapa((w, h), caixas)
    cobrada = float(analise['area_cobrada_mm2'])
    return dict(
        dimensao=[w,h], placements=[p.model_dump() for p in ps], area_liquida_mm2=area,
        area_credito_retalho_mm2=float(analise['area_credito_mm2']), area_cobrada_mm2=cobrada,
        retalhos_candidatos=analise['retalhos_candidatos'],
        aproveitamento_percentual=100*area/(w*h),
        aproveitamento_efetivo_percentual=100*area/cobrada if cobrada>0 else 0.0,
    ), ids


def otimizar_formatos(parts, formatos, gap=5.0, rotations=None, timeout_budget=10.0):
    """Compara lotes homogêneos em formatos alternativos; não reserva estoque.
    Cada cenário usa exclusivamente um formato. Considera área efetivamente cobrada
    após crédito conservador de retalhos externos aproveitáveis (avaliar_chapa),
    supondo preço/kg e espessura iguais, mantendo transparência da área bruta comprada.
    """
    if not parts or not formatos or not math.isfinite(timeout_budget) or timeout_budget <= 0:
        raise ValueError('Lote ou orçamento de tempo inválido')
    deadline = time.monotonic() + timeout_budget
    shared_cache = _GeometryCache(gap)
    part_polys = {p.id: Polygon(p.outer, p.holes) for p in parts}
    cenarios = []

    for i, (w, h) in enumerate(formatos):
        restante = list(parts)
        chapas = []
        # Reserva uma parcela do tempo para cada formato concorrente.
        fim = time.monotonic() + max(0.0, deadline - time.monotonic()) / (len(formatos) - i)
        strategy = StrategyBNfp(w, h, gap, _cache=shared_cache)

        while restante and time.monotonic() < fim:
            tempo = fim - time.monotonic()
            # Estimativa conservadora de chapas restantes considerando folga/encaixe
            area_restante = sum(p.area for p in restante)
            estimativa = max(1, math.ceil(area_restante / max(1.0, 0.65 * w * h)))
            janela = max(0.001, tempo / estimativa)
            ps = strategy.execute(restante, rotations=rotations, timeout_budget=janela)
            if not ps:
                break
            chapa, ids = _avaliar_chapa_posicionada(ps, restante, part_polys, w, h, gap)
            chapas.append(dict(id=f'chapa-{len(chapas) + 1}', **chapa))
            restante = [p for p in restante if p.id not in ids]

        comprada = len(chapas) * w * h
        area = sum(c['area_liquida_mm2'] for c in chapas)
        area_credito = sum(c['area_credito_retalho_mm2'] for c in chapas)
        area_cobrada = sum(c['area_cobrada_mm2'] for c in chapas)
        retalhos_cnt = sum(len(c['retalhos_candidatos']) for c in chapas)
        cenarios.append(dict(
            formato=[w, h],
            chapas=chapas,
            completo=not restante,
            faltantes=[p.id for p in restante],
            quantidade_chapas=len(chapas),
            area_comprada_mm2=comprada,
            area_liquida_mm2=area,
            area_credito_retalho_mm2=area_credito,
            area_cobrada_mm2=area_cobrada,
            retalhos_aproveitaveis_count=retalhos_cnt,
            aproveitamento_percentual=100 * area / comprada if comprada else 0.0,
            aproveitamento_efetivo_percentual=100 * area / area_cobrada if area_cobrada else 0.0,
        ))

    # Soluções parciais nunca ganham de completas; entre completas, menor área efetivamente cobrada.
    melhor = min(
        range(len(cenarios)),
        key=lambda i: (
            not cenarios[i]['completo'],
            len(cenarios[i]['faltantes']),
            round(cenarios[i]['area_cobrada_mm2'], 2),
            round(cenarios[i]['area_comprada_mm2'], 2),
            cenarios[i]['quantidade_chapas'],
        ),
    )
    melhor_bruta = min(
        range(len(cenarios)),
        key=lambda i: (
            not cenarios[i]['completo'],
            len(cenarios[i]['faltantes']),
            round(cenarios[i]['area_comprada_mm2'], 2),
            cenarios[i]['quantidade_chapas'],
        ),
    )
    return dict(
        melhor_indice=melhor,
        melhor_indice_area_bruta=melhor_bruta,
        cenarios=cenarios,
        completo=cenarios[melhor]['completo'],
        criterio=(
            'Menor área efetivamente cobrada após crédito conservador de retalhos externos '
            'entre soluções completas; preço/kg e espessura iguais.'
        ),
        otimo_global_garantido=False,
    )


def otimizar_estoque(parts, candidatos, gap=5.0, rotations=None, timeout_budget=10.0):
    """True Shape de formatos mistos com quantidades finitas. Somente prévia.
    
    Compara políticas dentro do orçamento de tempo; não pressupõe custo zero
    de retalhos e não declara otimalidade global.
    """
    if not parts or not math.isfinite(timeout_budget) or timeout_budget <= 0 or not math.isfinite(gap) or gap<0:
        raise ValueError('Lote, folga ou orçamento de tempo inválido')
    if len(candidatos) > 16 or len({c['id'] for c in candidatos}) != len(candidatos):
        raise ValueError('Candidatos de estoque inválidos')
    for c in candidatos:
        if (c['origem'] not in ('estoque','compra') or not 1 <= c['quantidade'] <= 60
                or not all(math.isfinite(c[k]) and 2*gap < c[k] <= 20000 for k in ('largura','comprimento'))):
            raise ValueError('Formato ou disponibilidade inválido')
    cache = _GeometryCache(gap)
    part_polys = {p.id: Polygon(p.outer,p.holes) for p in parts}
    if len(part_polys) != len(parts):
        raise ValueError('Identificadores repetidos')
    deadline = time.monotonic()+timeout_budget
    politicas = ['reaproveitamento','compacto']
    if any(c['origem']=='compra' for c in candidatos):
        politicas.append('compra')
    planos=[]
    area_por_id={p.id:p.area for p in parts}

    for n, politica in enumerate(politicas):
        fim=time.monotonic()+max(0.,deadline-time.monotonic())/(len(politicas)-n)
        disponivel={c['id']:c['quantidade'] for c in candidatos}
        restante=list(parts)
        chapas=[]
        # Em cada etapa reavalia a demanda restante para dimensões distintas,
        # evitando aplicar um layout calculado para outro conjunto de peças.
        while restante and time.monotonic()<fim:
            elegiveis=[c for c in candidatos if disponivel[c['id']]>0
                       and (politica!='compra' or c['origem']=='compra')
                       and (c['largura']-2*gap)*(c['comprimento']-2*gap)>=min(p.area for p in restante)-1e-6]
            if not elegiveis:
                break
            # Ordenação determinística; a primeira política tenta retalhos primeiro.
            elegiveis.sort(key=lambda c:(c['origem']!='estoque',c['tipo_registro']!='retalho',
                                        c['largura']*c['comprimento'],c['id']))
            formatos=list(dict.fromkeys((c['largura'],c['comprimento']) for c in elegiveis))
            melhores={}
            for j,(w,h) in enumerate(formatos):
                sobra=fim-time.monotonic()
                if sobra<=0:
                    break
                estimativa=max(1,math.ceil(sum(p.area for p in restante)/max(1.,0.65*w*h)))
                janela=max(.001,sobra/max(1,(len(formatos)-j)*estimativa))
                ps=StrategyBNfp(w,h,gap,_cache=cache).execute(restante,rotations=rotations,timeout_budget=janela)
                if not ps:
                    continue
                if rotations is not None and any(not any(math.isclose(p.rotation%360,a,abs_tol=1e-6) for a in rotations) for p in ps):
                    raise ValueError('Arranjo viola rotação permitida')
                melhores[(w,h)]=_avaliar_chapa_posicionada(ps,restante,part_polys,w,h,gap)
            opcoes=[]
            for c in elegiveis:
                sol=melhores.get((c['largura'],c['comprimento']))
                if sol is None:
                    continue
                chapa,ids=sol
                area=chapa['area_liquida_mm2']
                eficiencia=chapa['area_cobrada_mm2']/area
                if politica=='compacto':
                    key=(eficiencia,c['origem']=='compra',-len(ids),-area)
                else:
                    key=(c['origem']=='compra',-len(ids),-area,eficiencia)
                key+= (c['tipo_registro']!='retalho',c['largura']*c['comprimento'],c['id'])
                opcoes.append((key,c,chapa,ids))
            if not opcoes:
                break
            _,c,chapa,ids=min(opcoes,key=lambda o:o[0])
            disponivel[c['id']]-=1
            chapas.append(dict(id=f'chapa-{len(chapas)+1}',**chapa,
                               origem=c['origem'],tipo_registro=c['tipo_registro'],
                               estoque_id=c['id'] if c['origem']=='estoque' else None,
                               chapa_id=c.get('chapa_id') if c['origem']=='compra' else None))
            restante=[p for p in restante if p.id not in ids]
        compra=sum(ch['dimensao'][0]*ch['dimensao'][1] for ch in chapas if ch['origem']=='compra')
        estoque=sum(ch['dimensao'][0]*ch['dimensao'][1] for ch in chapas if ch['origem']=='estoque')
        liquida=sum(ch['area_liquida_mm2'] for ch in chapas)
        consumo=[dict(estoque_id=c['id'],quantidade=c['quantidade']-disponivel[c['id']],
                      disponivel_na_consulta=c.get('disponibilidade_original',c['quantidade']),tipo_registro=c['tipo_registro'],
                      dimensao=[c['largura'],c['comprimento']])
                 for c in candidatos if c['origem']=='estoque' and c['quantidade']>disponivel[c['id']]]
        planos.append(dict(politica=politica,chapas=chapas,completo=not restante,
                           faltantes=[p.id for p in restante],quantidade_chapas=len(chapas),
                           area_compra_mm2=compra,area_estoque_mm2=estoque,area_bruta_total_mm2=compra+estoque,
                           area_liquida_mm2=liquida,
                           area_credito_retalho_mm2=sum(ch['area_credito_retalho_mm2'] for ch in chapas),
                           area_cobrada_mm2=sum(ch['area_cobrada_mm2'] for ch in chapas),
                           aproveitamento_percentual=100*liquida/(compra+estoque) if compra+estoque else 0.,
                           consumo_previsto=consumo))
    def ranking(p):
        return (not p['completo'],len(p['faltantes']),sum(area_por_id[i] for i in p['faltantes']),
                p['area_compra_mm2'],p['area_cobrada_mm2'],p['area_bruta_total_mm2'],p['quantidade_chapas'])
    melhor=min(range(len(planos)),key=lambda i:ranking(planos[i]))
    return dict(cenarios=planos,melhor_indice=melhor,completo=planos[melhor]['completo'],
                criterio='Soluções completas primeiro; menor área de compra nova, depois menor área cobrável estimada. Não é avaliação monetária nem garantia de ótimo global.')
