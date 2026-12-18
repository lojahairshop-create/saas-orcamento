"""Configuration-space obstacles from verified convex decomposition."""
from shapely import constrained_delaunay_triangles
from shapely.affinity import translate, scale
from shapely.ops import unary_union

class RealNfpProvider:
    @staticmethod
    def _convex_minkowski(p1,p2):
        return unary_union([translate(p2,x,y) for x,y in p1.exterior.coords]).convex_hull

    @staticmethod
    def generate_nfp(fixed_poly,moving_poly):
        inv=scale(moving_poly,xfact=-1,yfact=-1,origin=(0,0))
        def parts(poly):
            ts=list(constrained_delaunay_triangles(poly).geoms)
            if not ts or abs(sum(t.area for t in ts)-poly.area)>max(1e-6,poly.area*1e-9):
                raise ValueError('Decomposition does not preserve material area')
            return ts
        return unary_union([RealNfpProvider._convex_minkowski(a,b) for a in parts(fixed_poly) for b in parts(inv)])
