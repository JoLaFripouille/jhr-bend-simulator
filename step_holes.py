"""Perçages cylindriques relevés sur le solide STEP en millimètres."""

from math import tau

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from OCP.GeomAbs import GeomAbs_Cylinder
from OCP.TopAbs import TopAbs_REVERSED

from step_import import xyz


def holes(solid, faces):
    """Renvoie (centre à mi-profondeur, axe, diamètre, profondeur) par palier.

    Les faces orientées du solide sont celles de step_faces. Chaque diamètre
    d'un lamage reste distinct. Aucune hypothèse sur le filetage ou la matière.
    """
    rings = {}
    props = GProp_GProps()
    for face in faces:
        surface = BRepAdaptor_Surface(face, True)
        if surface.GetType() != GeomAbs_Cylinder:
            continue
        cylinder = surface.Cylinder()
        if cylinder.Direct() != (face.Orientation() == TopAbs_REVERSED):
            continue  # La normale d'un alésage pointe vers son axe.
        lo, hi = surface.FirstVParameter(), surface.LastVParameter()
        depth = hi - lo
        if depth <= 0:
            continue
        axis = xyz(cylinder.Axis().Direction())
        center = xyz(cylinder.Location()) + axis * ((lo + hi) / 2)
        if axis[np.argmax(abs(axis))] < 0:
            axis = -axis
        radius = cylinder.Radius()
        # Un export peut scinder une paroi en deux demi-cylindres. L'aire
        # réelle exclut plis, lumières et trous ouverts sur un bord.
        key = tuple(np.round([*center, *axis, radius, depth], 6))
        if key not in rings:
            rings[key] = [(tuple(map(float, center)), tuple(map(float, axis)),
                           float(2 * radius), float(depth)), 0.]
        BRepGProp.SurfaceProperties_s(face, props)
        rings[key][1] += props.Mass() / (tau * radius * depth)
    return [hole for hole, fraction in rings.values() if abs(fraction - 1) < 1e-7]
