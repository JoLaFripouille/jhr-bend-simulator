"""Export de la géométrie des aperçus, en millimètres."""
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from manifold3d import Error, Manifold, Mesh64

from sheet_cut import cut_mesh


def _mesh(design, cuts, corners, progress):
    p, t = cut_mesh(design, cuts, progress=progress, **corners)
    body = Manifold(Mesh64(p, t))
    if body.status() != Error.NoError or body.is_empty() or len(body.decompose()) != 1:
        raise ValueError("L’export nécessite une tôle continue et fermée.")
    return p, t, body


def export_step(path, design, cuts, corners):
    """Solide à faces planes. Les arrondis conservent la discrétisation du maillage."""
    from OCP.BRep import BRep_Builder
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeShapeOnMesh, BRepBuilderAPI_MakeSolid
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.BRepLib import BRepLib
    from OCP.gp import gp_Pnt
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.Poly import Poly_Triangle, Poly_Triangulation
    from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS_Shell

    p, t, _ = _mesh(design, cuts, corners, 1)
    mesh = Poly_Triangulation(len(p), len(t), False)
    for i, xyz in enumerate(p, 1):
        mesh.SetNode(i, gp_Pnt(*xyz))
    for i, abc in enumerate(t+1, 1):
        mesh.SetTriangle(i, Poly_Triangle(*map(int, abc)))
    builder = BRepBuilderAPI_MakeShapeOnMesh(mesh)
    builder.Build()
    shell = TopoDS_Shell()
    brep = BRep_Builder()
    brep.MakeShell(shell)
    faces = TopExp_Explorer(builder.Shape(), TopAbs_FACE)
    while faces.More():
        brep.Add(shell, faces.Current())
        faces.Next()
    solid = BRepBuilderAPI_MakeSolid(shell).Solid()
    if not BRepLib.OrientClosedSolid_s(solid) or not BRepCheck_Analyzer(solid).IsValid():
        raise ValueError("Open Cascade ne valide pas le solide plié.")
    merge = ShapeUpgrade_UnifySameDomain(solid, True, True, False)
    merge.Build()
    if BRepCheck_Analyzer(merge.Shape()).IsValid():
        solid = merge.Shape()
    writer = STEPControl_Writer()
    path = Path(path)
    with TemporaryDirectory(dir=path.parent) as folder:
        temp = Path(folder)/"piece.step"
        if (writer.Transfer(solid, STEPControl_AsIs) != IFSelect_RetDone
                or writer.Write(str(temp)) != IFSelect_RetDone):
            raise OSError("Échec de l’écriture STEP.")
        temp.replace(path)


def _bend_lines(design, polygons, *, indexed=False):
    """Couper chaque axe médian aux rives et aux trous, par parité."""
    for side, profile in enumerate(design.profiles):
        if profile is None:
            continue
        axis, end = divmod(side, 2)
        distance = design.half[axis,end]
        for i, fold in enumerate(profile.bends):
            pos = (2*end-1)*(distance + fold.allowance/2)
            distance += fold.allowance + profile.straights[i+1]
            hits = []
            for poly in polygons:
                a, b = poly[:,axis], poly[:,1-axis]
                u, v = np.roll(a, -1), np.roll(b, -1)
                cross = (a > pos) != (u > pos)
                hits.extend(b[cross]+(pos-a[cross])*(v-b)[cross]/(u-a)[cross])
            hits.sort()
            for start, finish in zip(hits[::2], hits[1::2]):
                if finish-start > 1e-6:
                    if axis == 0:
                        yield ((side,i) if indexed else fold.turn), (pos,start), (pos,finish)
                    else:
                        yield ((side,i) if indexed else fold.turn), (start,pos), (finish,pos)


def export_dxf(path, design, cuts, corners):
    """Contours fermés du développé et lignes distinctes pour les deux sens de pli."""
    import ezdxf

    _, _, body = _mesh(design, cuts, corners, 0)
    polygons = body.slice(0).simplify(1e-6).to_polygons()
    if not polygons:
        raise ValueError("Contour du développé introuvable.")
    doc = ezdxf.new("R2010", units=ezdxf.units.MM)
    for layer, color in (("DECOUPE", 7), ("PLI_HAUT", 5), ("PLI_BAS", 1)):
        doc.layers.add(layer, color=color)
    model = doc.modelspace()
    for poly in polygons:
        model.add_lwpolyline(poly, format="xy", close=True, dxfattribs={"layer":"DECOUPE"})
    for turn, a, b in _bend_lines(design, polygons):
        model.add_line(a, b, dxfattribs={"layer":"PLI_HAUT" if turn > 0 else "PLI_BAS"})
    path = Path(path)
    with TemporaryDirectory(dir=path.parent) as folder:
        temp = Path(folder)/"piece.dxf"
        doc.saveas(temp)
        temp.replace(path)
