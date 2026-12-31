"""Lecture OCCT des STEP représentant un U à deux plis de 90°."""

from dataclasses import dataclass
from math import pi
from pathlib import Path

import numpy as np
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.GeomAbs import GeomAbs_Cylinder
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_Reader
from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED, TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS

from imported import ImportedSheet, ParallelBend


EPS = 1e-4


def xyz(value):
    return np.array((value.X(), value.Y(), value.Z()))


def subshapes(shape, kind):
    explorer = TopExp_Explorer(shape, kind)
    while explorer.More():
        yield explorer.Current()
        explorer.Next()


@dataclass
class Cylinder:
    center: np.ndarray
    axis: np.ndarray
    radial: tuple[np.ndarray, np.ndarray]
    radius: float

    def coaxial(self, other):
        return (np.linalg.norm(np.cross(self.axis, other.axis)) < EPS
                and np.linalg.norm(np.cross(self.axis, self.center - other.center)) < EPS)


def bend_cylinder(face, *, right_only=False):
    surface = BRepAdaptor_Surface(face, True)
    if surface.GetType() != GeomAbs_Cylinder:
        return None
    first, last = surface.FirstUParameter(), surface.LastUParameter()
    if not EPS < last-first < pi-EPS or (right_only and abs(last-first-pi/2)>EPS):
        return None
    cylinder = surface.Cylinder()
    axis = xyz(cylinder.Axis().Direction())
    center = xyz(cylinder.Location())
    midpoint = (surface.FirstVParameter() + surface.LastVParameter()) / 2
    radial = []
    for angle in (first, last):
        delta = xyz(surface.Value(angle, midpoint)) - center
        normal = delta - np.dot(delta, axis) * axis
        radial.append(normal / np.linalg.norm(normal))
    return Cylinder(center, axis, tuple(radial), cylinder.Radius())


def quarter_cylinder(face):
    return bend_cylinder(face, right_only=True)


def has_oblique(pairs):
    return any(abs(c.radial[0] @ c.radial[1]) > 1e-8 for c, _, _ in pairs)


def radius_pairs(faces, *, all_angles=False):
    groups = []
    for face in faces:
        cylinder = bend_cylinder(face, right_only=not all_angles)
        if cylinder is None:
            continue
        for group in groups:
            if cylinder.coaxial(group[0]):
                group.append(cylinder)
                break
        else:
            groups.append([cylinder])

    pairs = []
    for group in groups:
        radii = sorted({round(cylinder.radius, 6) for cylinder in group})
        if len(radii) != 2:
            continue
        reference = group[0].radial
        if not all(any(np.linalg.norm(d - r) < EPS for r in reference)
                   for cylinder in group for d in cylinder.radial):
            continue
        pairs.append((group[0], radii[0], radii[1] - radii[0]))

    return pairs


def identify_bends(faces):
    pairs=radius_pairs(faces)
    if len(pairs) != 2:
        raise ValueError("Il faut deux axes de pli à 90° avec leurs rayons intérieur et extérieur.")
    pairs.sort(key=lambda pair: tuple(pair[0].center - np.dot(pair[0].center, pair[0].axis) * pair[0].axis))
    (left, r_left, t_left), (right, r_right, t_right) = pairs
    if np.linalg.norm(np.cross(left.axis, right.axis)) > EPS or abs(t_left - t_right) > EPS:
        raise ValueError("Les deux plis doivent être parallèles et présenter la même épaisseur.")
    across = right.center - left.center
    across -= np.dot(across, left.axis) * left.axis
    matches = [d for d in left.radial if any(np.linalg.norm(d - r) < EPS for r in right.radial)]
    if len(matches) != 1:
        raise ValueError("Les deux plis doivent former un U autour d'une face centrale commune.")
    up = -matches[0]
    across -= np.dot(across, up) * up
    separation = np.linalg.norm(across)
    if separation < EPS:
        raise ValueError("Les deux axes ne délimitent pas une face centrale.")
    across /= separation
    if not (any(np.linalg.norm(d + across) < EPS for d in left.radial)
            and any(np.linalg.norm(d - across) < EPS for d in right.radial)):
        raise ValueError("Les deux retours doivent se trouver de part et d'autre du fond.")
    along = np.cross(across, up)
    basis = np.array((along, across, up))
    origins = basis @ np.array((left.center, right.center)).T
    if abs((origins[2, 0] - r_left - t_left) - (origins[2, 1] - r_right - t_right)) > EPS:
        raise ValueError("Les faces extérieures des deux plis doivent rejoindre le même fond.")
    bends = tuple(
        ParallelBend(origins[1, i], origins[2, i], side, radius, thickness)
        for i, side, radius, thickness in ((0, -1, r_left, t_left), (1, 1, r_right, t_right))
    )
    return basis, bends


def triangulate(solid, faces, basis, *, center_x=True):
    mesh = BRepMesh_IncrementalMesh(solid, 0.02, False, 0.10)
    if not mesh.IsDone():
        raise ValueError("OCCT n'a pas terminé le maillage de la pièce.")
    vertices = []
    indices = {}
    triangles = []
    for face in faces:
        location = TopLoc_Location()
        surface = BRep_Tool.Triangulation_s(face, location)
        if surface is None:
            raise ValueError("Une face du STEP n'a pas pu être maillée.")
        mapping = {}
        for i in range(1, surface.NbNodes() + 1):
            point = basis @ xyz(surface.Node(i).Transformed(location.Transformation()))
            key = tuple(np.round(point, 6))
            if key not in indices:
                indices[key] = len(vertices)
                vertices.append(point)
            mapping[i] = indices[key]
        reverse = face.Orientation() == TopAbs_REVERSED
        for i in range(1, surface.NbTriangles() + 1):
            tri = tuple(mapping[node] for node in surface.Triangle(i).Get())
            triangles.append(tri[::-1] if reverse else tri)
    points = np.array(vertices)
    if center_x:
        points[:, 0] -= (points[:, 0].max() + points[:, 0].min()) / 2
    return points, np.array(triangles)


def step_faces(path: Path):
    reader = STEPControl_Reader()
    if reader.ReadFile(str(path)) != IFSelect_RetDone:
        raise ValueError("OCCT n'a pas pu lire ce fichier STEP.")
    reader.SetSystemLengthUnit(1.0)
    if not reader.TransferRoots():
        raise ValueError("Le STEP ne contient aucune forme transférable.")
    solids = list(subshapes(reader.OneShape(), TopAbs_SOLID))
    if len(solids) != 1 or not BRepCheck_Analyzer(solids[0]).IsValid():
        raise ValueError("Le STEP doit contenir un seul solide valide.")
    solid = solids[0]
    faces = [TopoDS.Face_s(face) for face in subshapes(solid, TopAbs_FACE)]
    return solid,faces


def read_step(path: Path, geometry=None) -> ImportedSheet:
    solid,faces=geometry if geometry is not None else step_faces(path)
    basis, bends = identify_bends(faces)
    vertices, triangles = triangulate(solid, faces, basis)
    return ImportedSheet(path.stem, vertices, triangles, bends)
