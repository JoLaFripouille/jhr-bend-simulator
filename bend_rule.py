"""Rayons indicatifs en pliage en l'air et déductions atelier à 90°."""
import os
from pathlib import Path
from copy import copy
from dataclasses import replace
import numpy as np

TABLE=Path(os.environ.get("LOCALAPPDATA",Path.home()))/"JHR"/"BendSimulator"/"FlattenPlate.json"
# https://calcoi.com/en/calculator/press-brake-tonnage-calculator/
RATIO={"Acier S235JRG2":.16,"Acier S355J2G3":.19,"Inox 304":.21,
       "Aluminium":.14,"Aluminium 5083 H111":.14,"Aluminium 5754 H111":.13}

# Stainless Design, SDL Folding Data v8 p.1, ligne 1,5 / V12, inox 304 & 316.
# https://www.stainlessdesign.co.nz/assets/Uploads/SDL-Customer-folding-Info-v8.0a.pdf
def sdl316(material,opening,nose,t,turn=90):
    return (material.strip().casefold() in ("inox 316","inox 316l") and t is not None
            and abs(t-1.5)<1e-5 and opening==12 and nose<=2.3 and abs(abs(turn)-90)<1e-5)


def simulation_delta(material,opening,nose,t,turn):
    if not sdl316(material,opening,nose,t,turn):return 0.
    return 2.3-development_radius(material,opening,nose,t)


def estimated_radius(material,opening,nose,t=None,turn=90):
    if sdl316(material,opening,nose,t,turn):return 2.3
    return development_radius(material,opening,nose,t)


def development_radius(material,opening,nose,t=None):
    """Estimation en l'air uniquement pour les nuances documentées."""
    ratio=RATIO.get(material)
    # AMADA New AFH Standard 2021 p.72 : inox générique, pas de mesure 316.
    if uncalibrated_inox(material) and t is not None and abs(t-1.5)<1e-5:
        ri={12:2.,16:2.6}.get(opening)
        if ri is not None:return max(float(nose),ri)
    return None if ratio is None else max(float(nose),round(ratio*opening,4))


def uncalibrated_inox(material):
    return material.casefold().startswith("inox") and material not in RATIO


def reform(points,tri,frames,groups,radii,t,r):
    result=points.copy()
    new=[]
    for (i,j,s,h,o,b),group,old in zip(frames,groups,radii,strict=True):
        dr=r-old
        u=s*(points[:,i]-o)
        v=h*(points[:,j]-b)
        d=np.hypot(u,v)
        arc=np.zeros(len(points),bool)
        arc[group]=True
        arc &= (v<=1e-5)&(u>1e-5)&(d>=old-1e-5)&(d<=old+t+1e-5)
        if not arc.any():
            raise ValueError("Surface cintrée non isolée")
        # Seuls les points tangents directement reliés au cylindre lui appartiennent.
        near=tri[arc[tri].any(axis=1)].ravel()
        tangent=(abs(u[near])<1e-5)&(v[near]<0)&(d[near]>=old-1e-5)&(d[near]<=old+t+1e-5)
        arc[near[tangent]]=True
        if not tangent.any():
            raise ValueError("Tangence non identifiée")
        result[arc,i]+=s*dr*(u[arc]/d[arc]-1)
        result[arc,j]+=h*dr*(v[arc]/d[arc]+1)
        new.append((i,j,s,h,o-s*dr,b+h*dr))
    if not np.allclose(points.min(0),result.min(0),atol=.001,rtol=0) or not np.allclose(points.max(0),result.max(0),atol=.001,rtol=0):
        raise ValueError("Encombrement extérieur modifié")
    return result,new


def calibrated(source,material,opening,nose=1):
    from developpe import table90
    tray=hasattr(source,"frames")
    t=source.thickness if tray else source.bends[0].thickness
    predicted=development_radius(material,opening,nose,t)
    estimated=predicted is not None
    nominal=source.inner_radius if tray else source.bends[0].inner_radius
    if not estimated and (material.split()[0].lower() not in ("aluminium","acier","inox") or
                          (not tray and source.bends[1].inner_radius!=nominal)):
        return source,"Rayon STEP · nuance sans abaque · K 0,50"
    r=predicted if estimated else nominal
    k=.44
    note="K 0,44 estimé"
    for family,punch,die,loss in (() if uncalibrated_inox(material) else table90(t,material)):
        if die.upper().strip()==f"V{opening:g}":
            k=((2*(r+t)-loss)*2/np.pi-r)/t
            if 0<=k<=1:
                note=f"perte {loss:g} mm · FlattenPlate {punch} à confirmer"
            else:
                k=.44
                note="Perte incompatible · K 0,44 estimé"
            break
    try:
        if tray:
            part=copy(source)
            part.inner_radius=r
            part.flat_k=k
            part.points,part.frames=reform(source.points,source.tri,source.frames,source.groups,
                                           [source.inner_radius]*5,t,r)
            flat=part.shape([0]*5,flat_k=k)
        else:
            frames=[(1,2,b.side,1,b.y,b.z) for b in source.bends]
            groups=[np.flatnonzero(b.side*(source.vertices[:,1]-b.y)>1e-5) for b in source.bends]
            points,new=reform(source.vertices,source.triangles,frames,groups,
                              [b.inner_radius for b in source.bends],t,r)
            bends=tuple(replace(b,y=f[4],z=f[5],inner_radius=r) for b,f in zip(source.bends,new))
            part=replace(source,vertices=points,bends=bends,flat_k=k)
            flat=part.shape_at([0,0],flat_k=k)
        if abs(np.ptp(flat[:,2])-t)>.005:
            raise ValueError("Développé non plan")
    except ValueError as exc:
        return source,f"{exc} · rayon STEP conservé · K 0,50"
    label="Ri estimé" if estimated else "Sans abaque de nuance · Ri STEP"
    return part,f"{label} {r:g} mm · Re {r+t:g} mm · {note}".replace(".",",")
