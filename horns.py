"""Bigornes de 75 mm, dégagement de 35 mm. Raccords approchés d'après les vues LVD."""
import numpy as np
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
from OCP.gp import gp_Pnt, gp_Vec
from step_import import subshapes, triangulate, TopAbs_FACE, TopoDS
from scene import triangle_mesh


def extrusion(points, direction):
    wire = BRepBuilderAPI_MakePolygon()
    for point in points:
        wire.Add(gp_Pnt(*point))
    wire.Close()
    return BRepPrimAPI_MakePrism(BRepBuilderAPI_MakeFace(wire.Wire()).Face(), gp_Vec(*direction)).Shape()


def arc(a, b, c):
    return [(1-t)**2*np.array(a)+2*t*(1-t)*np.array(b)+t*t*np.array(c)
            for t in np.linspace(0, 1, 13)]


def horn_outline(height, series):
    h = height + (8 if series == "LVD 30" else 4)
    profile = [(-5, 7.113), *arc((25,24.434),(35,30.207),(35,41.75)),
               *arc((35,h-23),(35,h-6.17),(18.47,h-3.257)), (-5,h+0.882)]
    return profile


def horn_mesh(section, span, height, series, left):
    body = extrusion(((0, y, z) for y, z in section), (75, 0, 0))
    profile = horn_outline(height, series)
    cutter = extrusion(((x if left else 75-x,-100,z) for x,z in profile), (0,200,0))
    solid = BRepAlgoAPI_Cut(body, cutter).Shape()
    faces = [TopoDS.Face_s(f) for f in subshapes(solid, TopAbs_FACE)]
    points, triangles = triangulate(solid, faces, np.eye(3))
    points[:,0] += sum(span)/2
    return triangle_mesh(points, triangles)
