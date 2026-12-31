"""Extraction du profil nominal en U avec un retour, hors découpes."""
from itertools import permutations

import numpy as np
from OCP.BRep import BRep_Tool
from OCP.TopAbs import TopAbs_VERTEX
from OCP.TopoDS import TopoDS

from step_import import EPS, radius_pairs, subshapes, xyz


def _frame(bends):
    # Le coude commun aux deux branches a pour normales -Y et -Z.
    # Les centres des plis voisins peuvent être décalés le long de X.
    frames = []
    for corner, lip, top in permutations(bends):
        for y0, z0 in permutations(corner.radial):
            y, z = -y0, -z0
            basis = np.array([np.cross(y, z), y, z])
            if abs(basis[0] @ corner.axis) < 1 - EPS:
                continue
            if not all(any(np.linalg.norm(d - n) < EPS for d in c.radial)
                       for c, normals in ((lip, (y, -z)), (top, (-y, z)))
                       for n in normals):
                continue
            _, w, err1 = basis @ (lip.center - corner.center)
            _, err2, h = basis @ (top.center - corner.center)
            if min(w, h) > EPS and max(abs(err1), abs(err2)) < EPS:
                frames.append((basis, corner.center, w, h))
    if not frames:
        raise ValueError("Les trois plis ne forment pas un U avec retour intérieur.")
    # Deux fonds équivalents, privilégier la face horizontale dans l'assemblage.
    return max(frames, key=lambda frame: abs(frame[0][2, 2]))


def angled_wings(solid, faces, pairs):
    """Un pli par bord du fond. Mesurer chaque aile dans son plan tangent."""
    from step_tray import _vertices
    from formed_profile import outside_setback
    from step_import import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Plane
    first,r,t=pairs[0]
    if any(abs(ri-r)>EPS or abs(ti-t)>EPS for _,ri,ti in pairs):
        raise ValueError("Rayons ou épaisseurs différents entre les plis du fond.")
    planes=[_vertices(f) for f in faces if BRepAdaptor_Surface(f,True).GetType()==GeomAbs_Plane]
    def skin(center,normal):
        return [v-center for v in planes if np.max(abs((v-center)@normal-(r+t)))<EPS]
    choices=[]
    for down in first.radial:
        bottom=skin(first.center,down)
        if not bottom:continue
        z=-down
        y=sum(first.radial)
        y=y-z*(z@y)
        y/=np.linalg.norm(y)
        basis=np.array([np.cross(y,z),y,z])
        points=np.vstack(bottom)@basis.T
        limits=np.array([points.min(0)[:2],points.max(0)[:2]]).T.copy()
        if len(pairs)==1:
            axial=(_vertices(solid)-first.center)@basis[0]
            limits[0]=[axial.min(),axial.max()]
        edges=[[],[],[],[]]
        sides=[]
        for bend,_,_ in pairs:
            if abs((bend.center-first.center)@z)>EPS:break
            match=[v for v in bend.radial if np.linalg.norm(v-down)>EPS]
            if len(match)!=1:break
            normal=match[0]
            turn=np.arccos(np.clip(normal@down,-1,1))
            direction=(normal-down*np.cos(turn))/np.sin(turn)
            local=basis@direction
            dim=int(np.argmax(abs(local[:2])))
            if abs(local[1-dim])>EPS:break
            end=int(local[dim]>0)
            side=2*dim+end
            wing=skin(bend.center,normal)
            if not wing or edges[side]:break
            wing=np.vstack(wing)
            straight=max(wing@(np.cos(turn)*direction+np.sin(turn)*z))
            if straight<=EPS:break
            angle=round(float(np.degrees(turn)),8)
            setback=outside_setback(r+t,angle)
            edges[side]=[[round(float(straight+setback),6),angle]]
            limits[dim,end]=(bend.center-first.center)@basis[dim]+(2*end-1)*setback
            sides.append(side)
        else:
            size=limits[:,1]-limits[:,0]
            if min(size)<=EPS:continue
            origin=first.center+basis.T@np.r_[limits.mean(1),-r-t]
            data=dict(base=size.round(6).tolist(),t=round(float(t),6),edges=edges)
            choices.append((np.ptp(wing@basis[0]),data,basis,origin,sides))
    if not choices:
        raise ValueError("Les plis inclinés doivent partir de bords distincts d’un même fond rectangulaire.")
    return min(choices,key=lambda c:c[0])[1:]


def single_bend(solid, pair):
    """Orienter l’aile la moins large sur +Y, même si le fond dépasse le pli."""
    from step_tray import _vertices
    bend, radius, thickness = pair
    outer = radius + thickness
    vertices = _vertices(solid) - bend.center
    choices = []
    for y, down in permutations(bend.radial):
        z = -down
        basis = np.array([np.cross(y, z), y, z])
        local = vertices @ basis.T
        low, high = local.min(axis=0), local.max(axis=0)
        if abs(low[2]+outer) > EPS or low[1] >= -EPS or high[2] <= EPS:
            continue
        # Le fond peut dépasser la tangence sur les côtés du retour.
        # Seule la partie au-delà du rayon doit appartenir à l’aile.
        wing = local[local[:, 2] > EPS]
        if (wing[:, 1].min() < radius-EPS or wing[:, 1].max() > outer+EPS
                or not np.isclose(wing[:, 1].max(), outer, rtol=0, atol=EPS)):
            continue
        length, width, height = high[0]-low[0], outer-low[1], high[2]+outer
        shift = np.array([(high[0]+low[0])/2, outer-width/2, -outer])
        data = dict(base=[round(float(length),6), round(float(width),6)],
                    t=round(float(thickness),6), edges=[[],[],[],[[round(float(height),6),90.]]])
        choices.append((np.ptp(wing[:,0]), data, basis, bend.center+basis.T@shift))
    if not choices:
        raise ValueError("Faces incompatibles avec une tôle à un pli à 90°.")
    return min(choices, key=lambda c: c[0])[1:]


def cross_profile(solid, pairs):
    """Un U dont une aile porte une patte perpendiculaire."""
    from step_tray import _vertices
    _,r,t=pairs[0]
    outer=r+t
    for (a,_,_),(b,_,_),(c,_,_) in permutations(pairs):
        if abs(a.axis@b.axis)<1-EPS or abs(a.axis@c.axis)>EPS:continue
        y=next((v for v in a.radial if any(np.linalg.norm(v-w)<EPS for w in b.radial)),None)
        normal=next((v for v in a.radial if any(np.linalg.norm(v-w)<EPS for w in c.radial)),None)
        if y is None or normal is None or abs(y@normal)>EPS:continue
        z=-normal
        basis=np.array([np.cross(y,z),y,z])
        points=_vertices(solid)@basis.T
        low=points.min(0)
        length,width,height=np.ptp(points,axis=0)
        depth=(b.center-a.center)@z+2*outer
        end=int((basis@c.center)[0]>low[0]+length/2)
        if not np.allclose([basis@a.center-low,basis@b.center-low,basis@c.center-low],
            [[(basis@a.center-low)[0],width-outer,outer],
             [(basis@b.center-low)[0],width-outer,depth-outer],
             [length-outer if end else outer,(basis@c.center-low)[1],outer]],atol=EPS,rtol=0):continue
        if depth<=2*outer or height<depth-EPS:continue
        edges=[[],[],[],[[float(depth),90.],[float(width),90.]]]
        edges[end]=[[float(height),90.]]
        return dict(base=[float(length),float(width)],t=round(float(t),6),edges=edges),basis,basis.T@(low+[length/2,width/2,0])
    raise ValueError("Disposition des trois plis non reconnue.")


def profile(solid, faces):
    """Renvoie (paramètres BlankDesign, base orthonormée, origine monde).

    local = basis @ (point - origin). Le fond extérieur est à Z=0, centré en XY.
    Le bord 2 (-Y) porte le retour et le 3 (+Y) le relevé simple.
    Les trous et encoches doivent être récupérés séparément avant export.
    """
    pairs = radius_pairs(faces)
    if len(pairs) != 3:
        raise ValueError("Trois plis à 90° sont nécessaires.")
    first, radius, thickness = pairs[0]
    if any(abs(r-radius)>EPS or abs(t-thickness)>EPS for c,r,t in pairs):
        raise ValueError("Rayons ou épaisseurs hétérogènes.")
    if any(np.linalg.norm(np.cross(first.axis,c.axis))>EPS for c,_,_ in pairs):
        return cross_profile(solid,pairs)
    basis, center, span, rise = _frame([c for c, _, _ in pairs])
    outer = radius + thickness
    width, height = span + 2*outer, rise + 2*outer
    points = np.array([xyz(BRep_Tool.Pnt_s(TopoDS.Vertex_s(v)))
                       for v in subshapes(solid, TopAbs_VERTEX)])
    coords = (points - center) @ basis.T
    xmin, xmax = coords[:, 0].min(), coords[:, 0].max()
    shift = np.array([(xmin+xmax)/2, span/2, -outer])
    origin = center + basis.T @ shift
    coords -= shift
    y, z = coords[:, 1], coords[:, 2]
    if not np.allclose([y.min(), y.max(), z.min(), z.max()],
                       [-width/2, width/2, 0, height], atol=EPS, rtol=0):
        raise ValueError("Encombrement incompatible avec les trois plis.")
    lip = z[abs(y-width/2) < EPS].max()
    flange = y[abs(z-height) < EPS].max() + width/2
    if not (outer < lip < height-thickness and outer < flange < width-thickness):
        raise ValueError("Dimensions des retours non reconnues.")
    length, width, height, flange, lip = (
        round(float(v), 6) for v in (xmax-xmin, width, height, flange, lip))
    data = dict(base=[length, width], t=round(float(thickness), 6),
                edges=[[], [], [[height, 90.], [flange, 90.]], [[lip, 90.]]])
    return data, basis, origin
