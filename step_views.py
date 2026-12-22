"""Projections orthogonales vectorielles de solides STEP, sans moteur graphique."""
import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.GCPnts import GCPnts_QuasiUniformDeflection
from OCP.GeomAbs import GeomAbs_Line
from OCP.HLRAlgo import HLRAlgo_Projector
from OCP.HLRBRep import HLRBRep_Algo, HLRBRep_HLRToShape
from OCP.TopAbs import TopAbs_EDGE
from OCP.TopoDS import TopoDS
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt

from step_import import subshapes


def _lines(*compounds):
    lines = []
    for shape in compounds:
        if shape.IsNull():
            continue
        for edge in subshapes(shape, TopAbs_EDGE):
            curve = BRepAdaptor_Curve(TopoDS.Edge_s(edge))
            if curve.GetType() == GeomAbs_Line:
                points = (curve.Value(curve.FirstParameter()), curve.Value(curve.LastParameter()))
            else:
                # Flèche au modèle, en mm. Les lignes droites restent exactes.
                samples = GCPnts_QuasiUniformDeflection(curve, 0.01)
                if not samples.IsDone():
                    raise ValueError("Échec du tracé d'une courbe projetée.")
                points = (samples.Value(i) for i in range(1, samples.NbPoints() + 1))
            line = [(p.X(), p.Y()) for p in points]
            if len(line) > 1 and any(p != line[0] for p in line[1:]):
                lines.append(line)
    return lines


def project(solid, xaxis, yaxis):
    """Traits visibles puis cachés, en mm, observés depuis X × Y.

    L'origine est celle du modèle, même pour une vue isométrique. Les arêtes
    tangentes entre plans et rayons de pli sont omises, les silhouettes conservées.
    """
    axes = np.array([xaxis, yaxis], dtype=float)
    if axes.shape != (2, 3) or not np.allclose(axes @ axes.T, np.eye(2), atol=1e-7):
        raise ValueError("Les axes de projection doivent être orthonormés.")
    x, y = axes
    frame = gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(*np.cross(x, y)), gp_Dir(*x))
    algo = HLRBRep_Algo()
    algo.Add(solid)
    algo.Projector(HLRAlgo_Projector(frame))
    algo.Update()
    algo.Hide()
    edges = HLRBRep_HLRToShape(algo)
    visible = _lines(edges.VCompound(), edges.OutLineVCompound())
    if not visible:
        raise ValueError("La projection du solide STEP est vide.")
    return visible, _lines(edges.HCompound(), edges.OutLineHCompound())
