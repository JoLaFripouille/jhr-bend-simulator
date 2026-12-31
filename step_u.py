"""Import des U à deux plis parallèles avec le maillage réel de la pièce."""
import numpy as np
from manifold3d import Error, Manifold, Mesh64
from step_import import read_step, EPS


def u_design(path, geometry=None):
    sheet = read_step(path, geometry)
    left, right = sheet.bends
    t, r = float(left.thickness), float(left.inner_radius)
    if r < 1 or abs(r-right.inner_radius) > EPS:
        raise ValueError("Le profil exige un rayon intérieur commun d’au moins 1 mm.")
    points, faces = sheet.vertices.copy(), sheet.triangles
    points[:, 1] -= (left.y + right.y)/2
    points[:, 2] -= left.z - r - t/2
    half = (right.y-left.y)/2
    base = [round(float(np.ptp(points[:, 0])), 6), round(float(2*(half+r+t)), 6)]
    edges = [[], []]
    tags = np.full(len(points), -1)
    for side, sign in ((2, -1), (3, 1)):
        mask = sign*points[:, 1] >= half-EPS
        height = float(points[mask, 2].max()+t/2)
        edges.append([[round(height, 6), 90.]])
        tags[mask & (points[:, 2] <= r+t/2+EPS)] = side*2
    shape = Manifold(Mesh64(points, faces))
    if shape.status() != Error.NoError or shape.volume() <= 0:
        raise ValueError("Maillage STEP non fermé.")
    # A shorter flange at either end needs local support evaluation on both sides.
    for tag in (4,6):
        axial=points[tags==tag,0]
        if len(axial) and np.any((axial>axial.min()+EPS)&(axial<axial.max()-EPS)):
            from step_import import step_faces,radius_pairs
            from step_graph import extract
            solid,surfaces=geometry or step_faces(path)
            try:
                return extract(path,solid,surfaces,radius_pairs(surfaces,all_angles=True))
            except ValueError:
                break
    return dict(base=base, edges=edges, t=t, material="À renseigner", v=8*t, cuts=[],
                step_mesh=dict(tags=tags.tolist(), points=points.round(6).tolist(),
                               faces=faces.tolist(), radius=r, base=base, edges=edges, t=t),
                corners=dict(gap=.3, relief="none", size=3., depth=5.), machine="Par défaut · 3 050 mm", tangent=True, rep=sheet.name)
