"""Fonds rectangulaires à quatre ailes relevées et éventuel retour rentrant."""

import numpy as np
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAbs import GeomAbs_Plane
from OCP.TopAbs import TopAbs_VERTEX
from OCP.TopoDS import TopoDS

from step_import import EPS, radius_pairs, subshapes, xyz

GAP = .3


def _vertices(shape):
    return np.array([xyz(BRep_Tool.Pnt_s(TopoDS.Vertex_s(v)))
                     for v in subshapes(shape, TopAbs_VERTEX)])


def _basis(pairs):
    # Le rayon extérieur de chaque pli du fond partage la même direction.
    directions = [r for c, _, _ in pairs for r in c.radial]
    shared = [r for r in directions if sum(np.linalg.norm(d-r) < EPS for d in directions) == 4]
    if len(shared) != 4:
        raise ValueError("Fond commun à quatre plis non identifié.")
    z = -shared[0]
    c = pairs[0][0]
    x = c.axis * np.sign(c.axis[np.argmax(abs(c.axis))])
    return np.array([x, np.cross(z, x), z])


def _plane(planes, axis, coordinate):
    found = [p for p in planes if np.max(abs(p[:,axis]-coordinate)) < EPS]
    if not found:
        raise ValueError("Aile du bac introuvable.")
    return np.vstack(found)


def tray(solid, faces):
    """Profil hors découpes. Les trims sont prévus pour corners.gap = 0,3.

    Coordonnées locales = basis @ (point - origin), fond extérieur à Z=0.
    Les côtés sont ordonnés -X, +X, -Y, +Y. X porte la grande longueur.
    """
    pairs = radius_pairs(faces)
    if len(pairs) != 4:
        raise ValueError("Quatre plis du fond attendus.")
    _, r, t = pairs[0]
    if any(abs(ri-r) > EPS or abs(ti-t) > EPS for _,ri,ti in pairs):
        raise ValueError("Rayons ou épaisseurs hétérogènes.")
    t = round(float(t), 6)
    outer = r + t
    basis = _basis(pairs)
    points = _vertices(solid)
    if np.ptp(points @ basis[0]) < np.ptp(points @ basis[1]):
        basis[:2] = [basis[1], -basis[0]]
        basis[:2] *= np.sign(basis[0,np.argmax(abs(basis[0]))])
    local = points @ basis.T
    size = np.ptp(local, axis=0)
    center = local.min(axis=0) + size * [.5,.5,0]
    origin = basis.T @ center
    planes = [_vertices(f) @ basis.T - center for f in faces
              if BRepAdaptor_Surface(f, True).GetType() == GeomAbs_Plane]
    _plane(planes, 2, 0)
    _plane(planes, 2, t)
    # Le bord du retour peut comporter un congé coaxial au pli. Retrouver
    # sa peau plane directement, sans assimiler ce rayon de chant à un pli.
    top = [p for p in planes if np.max(abs(p[:,2]-size[2])) < EPS
           and min(np.ptp(p[:,:2], axis=0)) > t + EPS]
    edges, trims = [], {}
    for side in range(4):
        axis, end = divmod(side, 2)
        sign = 2*end - 1
        half = size[axis]/2
        span = size[1-axis]/2
        wall = _plane([p for p in planes if np.ptp(p[:,1-axis]) > t+EPS], axis, sign*half)
        if not any(abs((basis[2] @ (c.center-origin))-outer)<EPS
                   and abs(sign*(basis[axis] @ (c.center-origin))-half+outer)<EPS
                   and abs(c.axis @ basis[1-axis])>1-EPS for c,_,_ in pairs):
            raise ValueError("Les plis ne bordent pas un même rectangle.")
        height = wall[:,2].max()
        returns = [p for p in top if abs((p[:,axis]*sign).max()-half+outer)<EPS
                   and (p[:,axis]*sign).min()>0]
        if returns:
            lip = np.vstack(returns)
            if abs(height+outer-size[2]) > EPS:
                raise ValueError("Retour de rive incompatible.")
            lengths = [size[2], half-(lip[:,axis]*sign).min()]
        else:
            lengths = [height]
        edges.append([[round(float(length),6),90.] for length in lengths])
        # BlankDesign retire l'épaisseur et un demi-jeu diagonal à chaque
        # extrémité. Compenser vers les rives STEP mesurées, retour compris.
        for i in range(len(lengths)):
            along = (lip if i else wall)[:,1-axis]
            for j,limit in enumerate((-along.min(),along.max())):
                shift = limit - span + t + (GAP if i else GAP/np.sqrt(2))
                if abs(shift) > EPS:
                    trims[f"{side}/{i}/{j}"] = round(float(shift),8)
    if sum(map(len, edges)) != 4 + bool(top):
        raise ValueError("Retour de rive ambigu.")
    return dict(base=np.round(size[:2],6).tolist(), edges=edges, t=t, trims=trims), basis, origin
