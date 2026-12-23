"""Conversion prudente des profils en U pour les lots de tôles éditables."""
from math import sqrt
from pathlib import Path

import numpy as np
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut
from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace,
                                 BRepBuilderAPI_MakeWire, BRepBuilderAPI_Transform)
from OCP.BRepGProp import BRepGProp
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakePrism
from OCP.GC import GC_MakeArcOfCircle
from OCP.GeomAbs import GeomAbs_Circle, GeomAbs_Line, GeomAbs_Plane
from OCP.GProp import GProp_GProps
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec
from OCP.TopAbs import TopAbs_EDGE, TopAbs_VERTEX
from OCP.TopoDS import TopoDS

from formed_profile import BlankDesign
from step_import import EPS, identify_bends, step_faces, subshapes, xyz


def _bottom_cuts(faces, basis, origin, length, half):
    """Décomposer les vides orthogonaux du fond extérieur et ses trous circulaires."""
    horizontal = []
    circles = set()
    for face in faces:
        surface = BRepAdaptor_Surface(face, True)
        if surface.GetType() != GeomAbs_Plane:
            continue
        plane = surface.Plane()
        if (abs(basis[2] @ xyz(plane.Location()) - origin[2]) > EPS or
                abs(basis[2] @ xyz(plane.Axis().Direction())) < 1 - EPS):
            continue
        for edge in subshapes(face, TopAbs_EDGE):
            curve = BRepAdaptor_Curve(TopoDS.Edge_s(edge))
            if curve.GetType() == GeomAbs_Circle:
                circle = curve.Circle()
                x, y, _ = basis @ xyz(circle.Location()) - origin
                circles.add(tuple(round(float(v), 6) for v in (x, y, circle.Radius())))
                continue
            if curve.GetType() != GeomAbs_Line:
                raise ValueError("Découpe courbe du fond non représentable dans l’éditeur.")
            a, b = [basis @ xyz(curve.Value(t)) - origin
                    for t in (curve.FirstParameter(), curve.LastParameter())]
            if abs(a[1]-b[1]) < EPS:
                horizontal.append(tuple(round(float(v), 6) for v in
                                        (min(a[0], b[0]), max(a[0], b[0]), a[1])))
            elif abs(a[0]-b[0]) > EPS:
                raise ValueError("Entaille oblique du fond non représentable dans l’éditeur.")
    cuts = [["circle", *circle, -1, -1] for circle in sorted(circles)]
    positions = sorted({-length/2, length/2} | {x for line in horizontal for x in line[:2]})
    for left, right in zip(positions, positions[1:]):
        if right-left <= EPS:
            continue
        levels = sorted(y for a,b,y in horizontal if a < (left+right)/2 < b)
        if not levels or len(levels) % 2:
            raise ValueError("Fond interrompu ou perçage ouvert sur le bord.")
        levels = [-half, *levels, half]
        for lo, hi in zip(levels[::2], levels[1::2]):
            if hi-lo > EPS:
                cuts.append(["rect",left,lo,right,hi,-1,-1])
    return cuts


def _reference(length, half, heights, t, radius, cuts):
    """Reconstruire le solide analytique pour contrôler les omissions par intersection."""
    wire = BRepBuilderAPI_MakeWire()
    outer = radius+t
    point = gp_Pnt(-length/2, -half-outer, heights[0])
    def line(y, z, mid=None):
        nonlocal point
        end = gp_Pnt(-length/2, y, z)
        if mid:
            arc = GC_MakeArcOfCircle(point, gp_Pnt(-length/2,*mid), end)
            edge = BRepBuilderAPI_MakeEdge(arc.Value())
        else:
            edge = BRepBuilderAPI_MakeEdge(point, end)
        wire.Add(edge.Edge())
        point = end
    a, b = outer/sqrt(2), radius/sqrt(2)
    line(-half-outer, outer)
    line(-half, 0, (-half-a, outer-a))
    line(half, 0)
    line(half+outer, outer, (half+a, outer-a))
    line(half+outer, heights[1])
    line(half+radius, heights[1])
    line(half+radius, outer)
    line(half, t, (half+b, outer-b))
    line(-half, t)
    line(-half-radius, outer, (-half-b, outer-b))
    line(-half-radius, heights[0])
    line(-half-outer, heights[0])
    shape = BRepPrimAPI_MakePrism(BRepBuilderAPI_MakeFace(wire.Wire()).Face(), gp_Vec(length,0,0)).Shape()
    for kind,x,y,*args in cuts:
        if kind == "circle":
            tool = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(x,y,-1), gp_Dir(0,0,1)),args[0],t+2)
        else:
            tool = BRepPrimAPI_MakeBox(gp_Pnt(x,y,-1),gp_Pnt(args[0],args[1],t+1))
        shape = BRepAlgoAPI_Cut(shape, tool.Shape()).Shape()
    return shape


def _volume(shape):
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, props)
    return props.Mass()


def read_design(path,geometry=None):
    """Retourner les données de l’éditeur ou refuser une reconstruction avec perte."""
    try:
        return _read_u(Path(path),geometry)
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Échec de lecture ou de vérification du solide STEP.") from exc


def _read_u(path,geometry=None):
    solid, faces = geometry or step_faces(path)
    try:
        basis, (left,right) = identify_bends(faces)
    except ValueError as exc:
        raise ValueError("Conversion par lot réservée aux profils en U à deux plis de 90°. "+str(exc)) from exc
    t, radius = left.thickness, left.inner_radius
    if radius < 1 or abs(radius-right.inner_radius)>EPS:
        raise ValueError("L’éditeur exige un rayon intérieur commun d’au moins 1 mm.")
    coords = np.array([basis @ xyz(BRep_Tool.Pnt_s(TopoDS.Vertex_s(v)))
                       for v in subshapes(solid, TopAbs_VERTEX)])
    origin = np.array([(coords[:,0].min()+coords[:,0].max())/2,
                       (left.y+right.y)/2, left.z-radius-t])
    coords -= origin
    length = round(float(np.ptp(coords[:,0])),6)
    half = round(float((right.y-left.y)/2),6)
    width = round(2*(half+radius+t),6)
    heights = [round(float(coords[coords[:,1]*sign>half,2].max()),6) for sign in (-1,1)]
    if not (.1<=t<=100 and all(.1<=v<=100000 and abs(v-round(v,2))<EPS for v in (length,width,t))):
        raise ValueError("Cotes extérieures ou épaisseur hors précision de l’éditeur.")
    cuts = _bottom_cuts(faces,basis,origin,length,half)
    for cut in cuts:
        if cut[0]=="circle" and abs(cut[2])+cut[3]>half+EPS:
            raise ValueError("Perçage traversant le rayon de pliage non représentable.")
    try:
        transform = gp_Trsf()
        transform.SetValues(*np.column_stack((basis, -origin)).ravel())
        source = BRepBuilderAPI_Transform(solid,transform,True).Shape()
        expected = _reference(length,half,heights,t,radius,cuts)
        common = BRepAlgoAPI_Common(source,expected).Shape()
        volumes = [_volume(s) for s in (source,expected,common)]
    except Exception as exc:
        raise ValueError("Impossible de vérifier la reconstruction du U.") from exc
    if not all(np.isfinite(volumes)) or min(volumes)<=0 or np.ptp(volumes)>max(.0001,volumes[0]*1.e-9):
        raise ValueError("Découpe, perçage latéral ou profil non restitué. Conversion refusée.")
    # Matière non identifiée. V géométrique équivalent pour restituer R.
    data = dict(base=[length,width], edges=[[],[],*[[[h,90.]] for h in heights]],
                t=t, material="À renseigner", v=radius/.16)
    design = BlankDesign(**data)
    if abs(design.r-radius)>EPS or design.v>10000:
        raise ValueError("Rayon du STEP non restituable.")
    return dict(**data,cuts=cuts,rep=path.stem,machine="Par défaut · 3 050 mm",tangent=True)
