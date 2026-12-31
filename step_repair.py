"""Dégagements locaux proposés pour deux retours voisins du même panneau."""
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepGProp import BRepGProp
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.GProp import GProp_GProps
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
from OCP.TopAbs import TopAbs_SOLID

from step_import import step_faces, subshapes


def _volume(solid):
    props=GProp_GProps()
    BRepGProp.VolumeProperties_s(solid,props)
    return props.Mass()


def _boxes(graph):
    origin,basis=map(np.asarray,graph.raw_frame)
    t=graph.t
    roots=[(j,r-j["r"]) for j,r in zip(graph.joints,graph.radii,strict=True)
           if j["parent"]==0 and abs(j["theta"]-np.pi/2)<1e-6]
    for (a,da),(b,db) in combinations(roots,2):
        x,u,n=np.asarray(a["basis"])
        y,v,m=np.asarray(b["basis"])
        delta=max(da,db)
        if delta<=1e-6 or abs(x@y)>1e-6 or n@m<1-1e-6:continue
        p,q=map(np.asarray,(a["start"],b["start"]))
        corner=p+x*((q-p)@x)
        if abs((p-q)@n)>1e-5:continue
        # Le prolongement des tangences doit se croiser au bout des deux plis.
        if (abs((corner-p)@v-a["length"]/2)>delta+1e-5 or
                abs((corner-q)@u-b["length"]/2)>delta+1e-5):continue
        # Marge d'une épaisseur côté fond, au moins deux accroissements de
        # rayon pour traverser les peaux au-delà des tangences du STEP.
        inset=max(t,2*delta)
        reach=max(a["r"],b["r"])+t+2*delta
        below=reach+t/2
        above=reach-t/2
        if np.cross(u,v)@n<0:u,v=v,u
        low=origin+(corner-inset*(u+v)-below*n)@basis
        axes=gp_Ax2(gp_Pnt(*low),gp_Dir(*(n@basis)),gp_Dir(*(u@basis)))
        yield BRepPrimAPI_MakeBox(axes,inset+reach,inset+reach,below+above).Shape()


def repair(source: Path, graph, output: Path):
    """Écrire exclusivement une nouvelle copie STEP après relecture du solide."""
    try:
        if output.exists():raise ValueError("Le fichier de destination existe déjà.")
        if getattr(graph,"raw_frame",None) is None:
            raise ValueError("Repère du STEP d’origine indisponible.")
        solid,_=step_faces(source)
        count=0
        for box in _boxes(graph):
            cut=BRepAlgoAPI_Cut(solid,box)
            if not cut.IsDone():raise ValueError("Découpe du coin impossible.")
            parts=list(subshapes(cut.Shape(),TopAbs_SOLID))
            if len(parts)!=1 or not BRepCheck_Analyzer(parts[0]).IsValid():
                raise ValueError("Le dégagement ne conserve pas un solide unique valide.")
            if _volume(parts[0])>=_volume(solid)-1e-6:
                raise ValueError("Le dégagement ne rencontre pas le coin prévu.")
            solid=parts[0]
            count+=1
        if not count:raise ValueError("Aucun coin orthogonal à dégager pour ces rayons.")
        with TemporaryDirectory() as folder:
            tmp=Path(folder)/"relief.step"
            writer=STEPControl_Writer()
            if (writer.Transfer(solid,STEPControl_AsIs)!=IFSelect_RetDone or
                    writer.Write(str(tmp))!=IFSelect_RetDone):
                raise ValueError("Écriture STEP impossible.")
            check,_=step_faces(tmp)
            if not np.isclose(_volume(check),_volume(solid),rtol=1e-6):
                raise ValueError("Volume incohérent après relecture du STEP.")
            data=tmp.read_bytes()
        with output.open("xb") as file:file.write(data)
        return count
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(f"Dégagement du STEP impossible · {exc}") from exc
