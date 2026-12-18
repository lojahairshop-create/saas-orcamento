"""Configuration-space obstacles from verified convex decomposition."""
import math
from typing import Dict, List, Tuple
from shapely import constrained_delaunay_triangles
from shapely.affinity import translate, scale
from shapely.geometry import MultiPoint, Polygon
from shapely.ops import unary_union


def _polar_angle(dx: float, dy: float) -> float:
    if abs(dy) <= 1e-14 and dx > 0.0:
        return 0.0
    ang = math.atan2(dy, dx)
    if ang < 0.0:
        ang += 2.0 * math.pi
    return ang


def _ccw_vertices(poly: Polygon) -> List[Tuple[float, float]]:
    """Return deduplicated CCW exterior vertices starting at bottom-most, left-most."""
    ring = poly.exterior
    coords = list(ring.coords)[:-1]
    if not ring.is_ccw:
        coords.reverse()
    # Filter consecutive duplicate/near-zero edges
    cleaned: List[Tuple[float, float]] = []
    for pt in coords:
        if not cleaned or (abs(pt[0] - cleaned[-1][0]) > 1e-12 or abs(pt[1] - cleaned[-1][1]) > 1e-12):
            cleaned.append((float(pt[0]), float(pt[1])))
    if len(cleaned) > 1 and abs(cleaned[0][0] - cleaned[-1][0]) <= 1e-12 and abs(cleaned[0][1] - cleaned[-1][1]) <= 1e-12:
        cleaned.pop()
    if len(cleaned) < 3:
        return cleaned
    start = min(range(len(cleaned)), key=lambda i: (cleaned[i][1], cleaned[i][0]))
    return cleaned[start:] + cleaned[:start]


def _is_convex(poly: Polygon) -> bool:
    if poly.is_empty or poly.geom_type != 'Polygon' or poly.interiors:
        return False
    area = poly.area
    if area <= 0:
        return False
    return abs(poly.convex_hull.area - area) <= max(1e-6, area * 1e-7)


def _merge_convex_pieces(triangles: List[Polygon], target_area: float) -> List[Polygon]:
    """Hertel-Mehlhorn style greedy merging of adjacent triangles into convex polygons."""
    if len(triangles) <= 1:
        return triangles

    def edge_key(a: Tuple[float, float], b: Tuple[float, float]):
        p = (round(a[0], 6), round(a[1], 6))
        q = (round(b[0], 6), round(b[1], 6))
        return (p, q) if p <= q else (q, p)

    pieces: Dict[int, Polygon] = {i: t for i, t in enumerate(triangles)}
    edge_owners: Dict[Tuple[Tuple[float, float], Tuple[float, float]], List[int]] = {}
    piece_edges: Dict[int, List[Tuple[Tuple[float, float], Tuple[float, float]]]] = {}

    for idx, poly in pieces.items():
        coords = list(poly.exterior.coords)
        ekeys = []
        for a, b in zip(coords, coords[1:]):
            if abs(a[0] - b[0]) > 1e-9 or abs(a[1] - b[1]) > 1e-9:
                ek = edge_key(a, b)
                ekeys.append(ek)
                edge_owners.setdefault(ek, []).append(idx)
        piece_edges[idx] = ekeys

    # Try merging across shared edges
    for ek, owners in list(edge_owners.items()):
        if len(owners) != 2:
            continue
        a_id, b_id = owners
        # Follow merged ids
        if a_id not in pieces or b_id not in pieces or a_id == b_id:
            continue
        merged = unary_union([pieces[a_id], pieces[b_id]])
        if merged.geom_type != 'Polygon' or merged.interiors or not merged.is_valid:
            continue
        if _is_convex(merged):
            # Replace a_id with merged, remove b_id and remap edge references
            pieces[a_id] = merged
            del pieces[b_id]
            for other_ek in piece_edges.get(b_id, ()):
                o_list = edge_owners.get(other_ek)
                if o_list:
                    for k in range(len(o_list)):
                        if o_list[k] == b_id:
                            o_list[k] = a_id
            piece_edges[a_id].extend(piece_edges.get(b_id, ()))

    result = list(pieces.values())
    if abs(sum(c.area for c in result) - target_area) > max(1e-6, target_area * 1e-7):
        return triangles
    return result


def _fill_unreachable_holes(poly: Polygon, other: Polygon) -> Polygon:
    """Fill interior holes of `poly` that `other` cannot possibly fit inside.

    By connectedness and the Jordan Curve Theorem, if `other` cannot fit inside
    hole H at the current fixed orientations (area or bounding-box mismatch),
    no disjoint placement can enter H, so NFP(poly, other) is identical with H filled.
    """
    if not poly.interiors:
        return poly
    ob = other.bounds
    ow = ob[2] - ob[0]
    oh = ob[3] - ob[1]
    oa = other.area
    kept = []
    for ring in poly.interiors:
        hp = Polygon(ring)
        hb = hp.bounds
        if hp.area + 1e-6 >= oa and (hb[2] - hb[0]) + 1e-6 >= ow and (hb[3] - hb[1]) + 1e-6 >= oh:
            kept.append(ring)
    if len(kept) == len(poly.interiors):
        return poly
    return Polygon(poly.exterior, kept)


class RealNfpProvider:
    @staticmethod
    def _convex_minkowski(p1: Polygon, p2: Polygon) -> Polygon:
        """Exact O(n+m) Minkowski sum of two convex CCW polygons."""
        v1 = _ccw_vertices(p1)
        v2 = _ccw_vertices(p2)
        n1, n2 = len(v1), len(v2)
        if n1 < 3 or n2 < 3:
            return unary_union([translate(p2, x, y) for x, y in p1.exterior.coords]).convex_hull

        e1 = [(v1[(i + 1) % n1][0] - v1[i][0], v1[(i + 1) % n1][1] - v1[i][1]) for i in range(n1)]
        e2 = [(v2[(j + 1) % n2][0] - v2[j][0], v2[(j + 1) % n2][1] - v2[j][1]) for j in range(n2)]
        a1 = [_polar_angle(dx, dy) for dx, dy in e1]
        a2 = [_polar_angle(dx, dy) for dx, dy in e2]

        i = j = 0
        cx = v1[0][0] + v2[0][0]
        cy = v1[0][1] + v2[0][1]
        out: List[Tuple[float, float]] = [(cx, cy)]

        while i < n1 or j < n2:
            if i == n1:
                dx, dy = e2[j]
                j += 1
            elif j == n2:
                dx, dy = e1[i]
                i += 1
            else:
                diff = a1[i] - a2[j]
                if diff < -1e-11:
                    dx, dy = e1[i]
                    i += 1
                elif diff > 1e-11:
                    dx, dy = e2[j]
                    j += 1
                else:
                    dx, dy = e1[i][0] + e2[j][0], e1[i][1] + e2[j][1]
                    i += 1
                    j += 1
            cx += dx
            cy += dy
            out.append((cx, cy))

        poly = Polygon(out)
        if not poly.is_valid or poly.is_empty:
            # Safe fallback using convex hull of vertex sums
            pts = [(x1 + x2, y1 + y2) for x1, y1 in v1 for x2, y2 in v2]
            return MultiPoint(pts).convex_hull
        return poly

    @staticmethod
    def decompose_convex(poly: Polygon) -> List[Polygon]:
        """Verified convex decomposition preserving exact material area."""
        if _is_convex(poly):
            return [poly]
        ts = list(constrained_delaunay_triangles(poly).geoms)
        if not ts or abs(sum(t.area for t in ts) - poly.area) > max(1e-6, poly.area * 1e-9):
            raise ValueError('Decomposition does not preserve material area')
        return _merge_convex_pieces(ts, poly.area)

    @staticmethod
    def generate_nfp_from_parts(fixed_parts: List[Polygon], inv_moving_parts: List[Polygon]) -> Polygon:
        """Generate NFP directly from pre-decomposed convex parts."""
        sums = [RealNfpProvider._convex_minkowski(a, b) for a in fixed_parts for b in inv_moving_parts]
        if len(sums) == 1:
            return sums[0]
        return unary_union(sums)

    @staticmethod
    def generate_nfp(fixed_poly: Polygon, moving_poly: Polygon) -> Polygon:
        eff_fixed = _fill_unreachable_holes(fixed_poly, moving_poly)
        eff_moving = _fill_unreachable_holes(moving_poly, fixed_poly)
        inv = scale(eff_moving, xfact=-1, yfact=-1, origin=(0, 0))
        fixed_parts = RealNfpProvider.decompose_convex(eff_fixed)
        inv_parts = RealNfpProvider.decompose_convex(inv)
        return RealNfpProvider.generate_nfp_from_parts(fixed_parts, inv_parts)
