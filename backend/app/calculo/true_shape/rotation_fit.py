"""Continuous angular candidates for a rigid contour in a rectangular envelope.

Only proposes orientations. Translation, actual polygon containment, gap and
collision remain the responsibility of the existing NFP search and validator.
"""
import math
import time

import numpy as np

_TAU = 2.0 * math.pi
_EPS = 1e-6


def _roots(a, b, limit, lo, hi):
    """Roots of a*cos(t)+b*sin(t)=limit in a support-stable interval."""
    radius = math.hypot(a, b)
    if radius == 0 or limit > radius + _EPS:
        return []
    phase = math.atan2(b, a)
    delta = math.acos(max(-1.0, min(1.0, limit / radius)))
    roots = []
    for t in ((phase - delta) % _TAU, (phase + delta) % _TAU):
        if lo - 1e-12 <= t <= hi + 1e-12:
            roots.append(min(hi, max(lo, t)))
    return roots


def angular_candidates(poly, width, height, deadline):
    """Return angles at/mid feasible intervals of a convex-hull projection.

    The extreme support vertex of each axis changes only when a hull edge
    becomes parallel to an axis. Between those events both spans are sinusoids.
    Their exact boundary intersections replace arbitrary fixed-step refinement.
    Width/height repeat after 180 degrees; keep both orientations for asymmetric
    parts. Returns None on budget exhaustion so callers don't cache misses.
    """
    if width <= 0 or height <= 0 or poly.area > width * height + _EPS:
        return []
    hull = np.asarray(poly.convex_hull.exterior.coords[:-1], dtype=float)
    hull -= hull[0].copy()
    edges = np.roll(hull, -1, axis=0) - hull
    quarter = math.pi / 2
    # Both x and y support switches are multiples of pi/2 from each edge.
    base = np.remainder(-np.arctan2(edges[:, 1], edges[:, 0]), quarter)
    events = sorted({0.0, quarter, math.pi, *map(float, base), *map(float, base + quarter)})
    feasible = []
    for lo, hi in zip(events, events[1:]):
        if time.monotonic() >= deadline:
            return None
        if hi - lo < 1e-12:
            continue
        mid = (lo + hi) / 2
        cos, sin = math.cos(mid), math.sin(mid)
        px = hull[:, 0] * cos - hull[:, 1] * sin
        py = hull[:, 0] * sin + hull[:, 1] * cos
        dx = hull[px.argmax()] - hull[px.argmin()]
        dy = hull[py.argmax()] - hull[py.argmin()]
        wa, wb = float(dx[0]), -float(dx[1])
        ha, hb = float(dy[1]), float(dy[0])

        def fits(t):
            c, s = math.cos(t), math.sin(t)
            return wa * c + wb * s <= width + _EPS and ha * c + hb * s <= height + _EPS

        cuts = sorted({lo, hi, *_roots(wa, wb, width, lo, hi), *_roots(ha, hb, height, lo, hi)})
        feasible.extend((t, t) for t in cuts if fits(t))
        feasible.extend((a, b) for a, b in zip(cuts, cuts[1:]) if fits((a + b) / 2))

    merged = []
    for lo, hi in sorted(feasible):
        if merged and lo <= merged[-1][1] + 1e-11:
            merged[-1] = (merged[-1][0], max(merged[-1][1], hi))
        else:
            merged.append((lo, hi))
    angles = []
    for lo, hi in merged:
        # Interior first: tolerant to floating point and preserves tight fits.
        for t in ((lo + hi) / 2, lo, hi):
            for a in (math.degrees(t) % 360, (math.degrees(t) + 180) % 360):
                if not any(min(abs(a-b), 360-abs(a-b)) < 1e-9 for b in angles):
                    angles.append(a)
    return angles


def envelope_orientation(poly):
    """Return exact axes of a minimum rectangle, without angular rounding."""
    rect = poly.minimum_rotated_rectangle
    coords = list(rect.exterior.coords)
    dx, dy = max(((b[0]-a[0], b[1]-a[1]) for a, b in zip(coords, coords[1:])),
                 key=lambda edge: math.hypot(*edge))
    return -math.degrees(math.atan2(dy, dx)) % 90.0
