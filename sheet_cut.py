"""Découpes de la pièce pliée par projection suivant Z, en millimètres."""
import numpy as np
from manifold3d import CrossSection, Error, Manifold, Mesh64


def _oriented(points, triangles):
    """Les peaux du fond et les chants ne sont pas tous orientés pareil."""
    links = [[] for _ in triangles]
    pending = {}
    for face, (a, b, c) in enumerate(triangles):
        for i, j in ((a, b), (b, c), (c, a)):
            edge = (min(i, j), max(i, j))
            if edge in pending:
                neighbor, start = pending.pop(edge)
                links[neighbor].append((face, i == start))
                links[face].append((neighbor, i == start))
            else:
                pending[edge] = face, i
    reverse = {0: False}
    stack = [0]
    while stack:
        face = stack.pop()
        for other, same in links[face]:
            if other not in reverse:
                reverse[other] = reverse[face] ^ same
                stack.append(other)
    if pending or len(reverse) != len(triangles):
        raise ValueError("La tôle doit former un solide fermé et continu.")
    faces = triangles.astype(np.uint64)
    mask = [i for i, flip in reverse.items() if flip]
    faces[mask] = faces[mask, ::-1]
    a, b, c = points[faces].transpose(1, 0, 2)
    if np.sum(a * np.cross(b, c)) < 0:
        faces = faces[:, ::-1].copy()
    return faces


def _relieve(design, points, faces, gap, relief, size, depth):
    """Découper le développé puis reporter les sommets sur leurs triangles pliés."""
    if relief not in ("round", "slot"):
        raise ValueError("Dégagement de coin inconnu.")
    corners = [(i,j) for i in range(2) for j in range(2)
               if design.edges[i] and design.edges[j+2]]
    if not corners:
        return points, faces
    if not np.isfinite(size) or size <= 0:
        raise ValueError("Taille de dégagement non valide.")
    if relief == "slot" and (not np.isfinite(depth) or depth <= 0):
        raise ValueError("Profondeur de fente non valide.")
    span = min(design.half.sum(axis=1))
    if size >= span or (relief == "slot" and depth*np.sqrt(2)+size >= span):
        raise ValueError("Dégagement trop grand pour le fond.")
    flat = design.mesh(0, gap=gap)[0]
    # Un identifiant distinct conserve les stations d'arc, coplanaires à plat.
    offset = 1 << 24
    ids = np.arange(len(faces), dtype=np.uint64) + offset
    blank = Manifold(Mesh64(flat, faces, face_id=ids))
    height = design.t + 2
    for i, j in corners:
        sign = np.array([2*i-1, 2*j-1])
        center = sign*design.half[[0,1],[i,j]]
        if relief == "round":
            tool = Manifold.cylinder(height, size/2, quality=96, center=True)
        else:
            inward = -sign/np.sqrt(2)
            across = np.array([-inward[1], inward[0]])*size/2
            tip = depth*inward
            path = [across, -across, tip+across*.1, tip-across*.1, -inward*size/2]
            tool = CrossSection.hull_points(path).extrude(height).translate((0,0,-height/2))
        blank = blank - tool.translate((*center,0))
    if blank.status() != Error.NoError or blank.is_empty():
        raise ValueError("Impossible de dégager les angles de cette pièce.")
    mesh = blank.to_mesh64()
    vertices = mesh.vert_properties[:, :3]
    # Chaque sommet de la rive découpée partage une face avec la tôle d'origine.
    skin = mesh.face_id >= offset
    idx, first = np.unique(mesh.tri_verts[skin], return_index=True)
    if len(idx) != len(vertices):
        raise ValueError("Les dégagements se croisent.")
    original = faces[mesh.face_id[skin][first//3]-offset]
    a,b,c = flat[original].transpose(1,0,2)
    normal = np.cross(b-a,c-a)
    normal /= (normal*normal).sum(axis=1)[:,None]
    u = (np.cross(vertices-a,c-a)*normal).sum(axis=1)[:,None]
    v = (np.cross(b-a,vertices-a)*normal).sum(axis=1)[:,None]
    a,b,c = points[original].transpose(1,0,2)
    return a + u*(b-a) + v*(c-a), mesh.tri_verts.copy()


def _cutter(points, cut):
    kind, *dims = cut
    count = {"circle": 3, "rect": 4}.get(kind)
    if count is None or len(dims) not in (count,count+2) or not np.isfinite(dims).all():
        raise ValueError("Type ou dimensions de découpe non valides.")
    target = tuple(dims[count:]) or None
    z = float(points[:, 2].min()) - 1
    height = float(np.ptp(points[:, 2])) + 2
    if kind == "circle":
        x, y, radius = dims[:count]
        if radius <= 0:
            raise ValueError("Rayon de perçage non valide.")
        cutter = Manifold.cylinder(height, radius, quality=96).translate((x, y, z))
    else:
        x, y, u, v = dims[:count]
        if x == u or y == v:
            raise ValueError("La découpe rectangulaire est de taille nulle.")
        cutter = Manifold.cube((abs(u-x), abs(v-y), height)).translate(
            (min(x, u), min(y, v), z))
    return cutter, target


def _panel_vertices(points, groups):
    """Les deux peaux d'un pan entre tangences, avec les jeux et les onglets."""
    yield (-1, -1), points[:8]
    for side, ids in enumerate(groups):
        # Chaque pli est discrétisé en 32 stations d'arc et une de fin de pan.
        for index, bend in enumerate(np.reshape(ids, (-1, 33, 4))):
            yield (side, index), points[bend[-2:].ravel()]


def cut_targets(design, cut, *, gap=1.0, **options):
    """Pans intersectés suivant Z, y compris les retours hors du fond."""
    points, _, groups = design.mesh(gap=gap)
    tool, _ = _cutter(points, cut)
    if options.get("relief", "none") != "none":
        part = Manifold(Mesh64(*cut_mesh(design, [], gap=gap, **options)))
        tool = tool ^ part
    return [key for key, vertices in _panel_vertices(points, groups)
            if (tool ^ Manifold.hull_points(vertices)).volume() > 1.e-9]


def cut_anchors(points, triangles, vertices, groups):
    """Rattacher aussi les sommets intérieurs d'une découpe arrêtée à la tangence."""
    from sheet_playback import _anchors
    try:
        return _anchors(points, triangles, vertices)
    except ValueError:
        # Ces sections internes ne sont jamais ajoutées au solide de la tôle.
        # Elles servent uniquement à interpoler le déplacement dans l’épaisseur.
        corners = np.arange(8).reshape(2, 2, 2)
        stations = []
        for side, ids in enumerate(groups):
            if not ids:continue
            axis, end = divmod(side, 2)
            stations.append(corners[:,end] if axis else corners[end])
            for bend in np.reshape(ids, (-1, 33, 2, 2)):
                stations.extend(bend[-2:])
        if not stations:raise
        indices = np.reshape(stations, (-1,4))[:,[[0,1,3],[0,3,2]]].reshape(-1,3)
        return _anchors(points, np.vstack((triangles,indices)), vertices)


def cut_mesh(design, cuts, *, gap=1.0, relief="none", size=3., depth=5., progress=1):
    """Découper dans la position pliée, puis transporter les rives avec leur pan."""
    if getattr(design,"step_mesh",None):
        from step_drawing import bind, mapped
        if cuts or relief!="none" or abs(gap-.3)>1e-6:
            raise ValueError("Les découpes et angles sont liés au STEP.")
        binding=bind(design,design.step_mesh)
        return mapped(binding,design.mesh(progress,gap=gap)[0]),binding[1].copy()
    if cuts and progress != 1:
        folded, triangles, groups = design.mesh(gap=gap)
        moved, _, _ = design.mesh(progress, gap=gap)
        vertices, faces = cut_mesh(design, cuts, gap=gap, relief=relief, size=size, depth=depth)
        ids, weights = cut_anchors(folded, triangles, vertices, groups)
        return np.einsum("ij,ijk->ik",weights,moved[ids]), faces

    points, triangles, groups = design.mesh(progress, gap=gap)
    panels = dict(_panel_vertices(points, groups)) if cuts else {}
    faces = _oriented(points, triangles)
    if relief != "none":
        points, faces = _relieve(design, points, faces, gap, relief, size, depth)
    if not cuts:
        return points, faces
    solid = Manifold(Mesh64(points, faces))
    if solid.status() != Error.NoError:
        raise ValueError("Géométrie de départ non valide.")
    for cut in cuts:
        cutter, target = _cutter(points, cut)
        if target is not None:
            if target not in panels:
                raise ValueError("Le pan sélectionné pour la découpe n’existe plus.")
            cutter = cutter ^ Manifold.hull_points(panels[target])
        solid = solid - cutter
        if solid.status() != Error.NoError or solid.is_empty():
            raise ValueError("La découpe ne laisse aucune tôle valide.")
    mesh = solid.to_mesh64()
    return mesh.vert_properties[:, :3].copy(), mesh.tri_verts.copy()
