"""Validate actual material contours, not bounding rectangles."""
import math
from shapely.geometry import Polygon, box
from shapely.affinity import rotate, translate
from app.calculo.true_shape.models import ValidationResult

class PlacementValidator:
    def __init__(self,sheet_width,sheet_height,clearance=0.0):
        self.sheet_width=sheet_width
        self.sheet_height=sheet_height
        self.clearance=clearance

    def validate(self,placements,parts):
        warnings=[]; overlaps=outside=clearance_errors=invalid=0; finite=True
        requested={p.id:p for p in parts}; seen=set(); polys=[]
        if len(requested)!=len(parts): invalid+=1;warnings.append('Duplicate requested IDs')
        gap=self.clearance
        sheet_valid=all(math.isfinite(v) for v in (self.sheet_width,self.sheet_height,gap)) and gap>=0 and min(self.sheet_width,self.sheet_height)>2*gap
        sheet=box(gap,gap,self.sheet_width-gap,self.sheet_height-gap) if sheet_valid else Polygon()
        for pl in placements:
            if pl.part_id in seen or pl.part_id not in requested or pl.mirror_x or pl.mirror_y:
                invalid+=1;warnings.append('Unknown, duplicate or mirrored placement: '+pl.part_id);continue
            seen.add(pl.part_id)
            if not all(math.isfinite(v) for v in (pl.x,pl.y,pl.rotation)):
                finite=False;continue
            p=requested[pl.part_id];g=Polygon(p.outer,p.holes)
            if not g.is_valid or g.is_empty or g.area<=0: invalid+=1;continue
            g=translate(rotate(g,pl.rotation,origin=(0,0)),pl.x,pl.y)
            if not sheet_valid or not sheet.buffer(1e-6).covers(g): outside+=1
            polys.append(g)
        for i,a in enumerate(polys):
            for b in polys[i+1:]:
                if a.intersection(b).area>1e-6: overlaps+=1
                if a.distance(b)<gap-1e-6: clearance_errors+=1
        missing=len(parts)-len(seen)
        valid=sheet_valid and finite and not (invalid or outside or overlaps or clearance_errors)
        return ValidationResult(geometry_valid=valid,complete=valid and missing==0,requested_parts=len(parts),placed_parts=len(polys),missing_parts=missing,overlap_count=overlaps,out_of_bounds_count=outside,clearance_violations=clearance_errors,invalid_geometry_count=invalid,finite_coordinates=finite,warnings=warnings)
