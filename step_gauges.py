"""Mise en butée indicative sur la silhouette arrière du STEP, en position presse."""
import json
from functools import lru_cache
from pathlib import Path

import numpy as np


@lru_cache(maxsize=1)
def nose():
    # Même contour et même origine que Trial.finger, avant symétrie gauche/droite.
    vertices=np.array(json.loads(Path(__file__).with_name("Doigt-LVD.json").read_text())["nose"])
    vertices[:,0]=49-vertices[:,0]
    return vertices


def silhouette(points,faces):
    """Les minima de Y à X fixé appartiennent au contour projeté en XY."""
    a,b,c=points[faces,:2].transpose(1,0,2)
    u,v=b-a,c-a
    front=faces[u[:,0]*v[:,1]>u[:,1]*v[:,0]]
    edges=np.column_stack((front.ravel(),np.roll(front,1,axis=1).ravel()))
    edges.sort(axis=1)
    keys,counts=np.unique(edges[:,0]*np.int64(len(points))+edges[:,1],return_counts=True)
    lo,hi=np.divmod(keys[counts==1],len(points))
    return points[lo],points[hi]


def cuts(a,b,x):
    """Interpoler les segments passant par les abscisses demandées."""
    xlo,xhi=np.minimum(a[:,0],b[:,0]),np.maximum(a[:,0],b[:,0])
    start=np.searchsorted(x,xlo)
    counts=np.searchsorted(x,xhi,side="right")-start
    counts[xhi-xlo<1e-8]=0
    idx=np.repeat(np.arange(len(a)),counts)
    cols=np.repeat(start-np.cumsum(counts)+counts,counts)+np.arange(len(idx))
    d=b[idx]-a[idx]
    return cols,a[idx]+d*((x[cols]-a[idx,0])/d[:,0])[:,None]


def candidates(a,b,xs,sign,clearance):
    # Premier contact à l'avance du doigt : sommet de nez sur arête de tôle
    # ou sommet de tôle sur arête du nez, y compris les arrondis latéraux.
    profile=nose().copy()
    profile[:,0]*=sign
    x=(xs[:,None]+profile[:,0]).ravel()
    order=x.argsort()
    j,q=cuts(a,b,x[order])
    centers,vertex=np.divmod(order[j],len(profile))
    depth=profile[vertex,1]
    p=np.vstack((a,b))
    p=p[p[:,1]<-clearance]
    x=(p[None,:,0]-xs[:,None]).ravel()
    order=x.argsort()
    j,r=cuts(profile,np.roll(profile,1,axis=0),x[order])
    if len(j):
        extra,vertex=np.divmod(order[j],len(p))
        q=np.vstack((q,p[vertex]))
        centers=np.r_[centers,extra]
        depth=np.r_[depth,r[:,1]]
    y=q[:,1]+depth
    result=[]
    for k,x in enumerate(xs):
        ids=np.flatnonzero(centers==k)
        if not len(ids):continue
        stop=y[ids].min()
        if stop>=-clearance:continue
        hit=ids[y[ids]<=stop+1e-6]
        # Le chant doit toucher le nez, et non le flanc arrière du doigt.
        hit=hit[depth[hit]<=15.]
        if not len(hit):continue
        h=hit[np.argmin(abs(q[hit,2]))]
        # Le nez s'étend de -1 à +8 mm en hauteur.
        result.append((x,stop,q[h,2]-3.5,q[h,0],depth[h]))
    return np.asarray(result).reshape(-1,5)


def supports(points,faces,center,length,die_half):
    """Deux appuis distincts sur les 3 000 mm de traverse représentés."""
    a,b=silhouette(points,faces)
    low=max(-1451.,points[:,0].min()-49.)
    high=min(1451.,points[:,0].max()+49.)
    if high-low<98:return None
    spread=max(50.,length*.32)
    xs=np.unique(np.clip(np.r_[np.linspace(low,high,39),center-spread,center+spread],low,high))
    left,right=(candidates(a,b,xs,sign,die_half) for sign in (-1,1))
    if not len(left) or not len(right):return None
    # Traverse commune, 9 mm de hauteur de nez et 305 mm de course relative.
    i,j=np.where((right[None,:,0]-left[:,None,0]>=98.)&
                 (abs(right[None,:,1]-left[:,None,1])<=305.)&
                 (abs(right[None,:,2]-left[:,None,2])<8.9)&
                 (right[None,:,3]-left[:,None,3]>1e-5))
    if not len(i):return None
    u,v=left[i],right[j]
    # Favoriser la face plane du nez, des profondeurs et des hauteurs proches.
    score=(abs(u[:,0]-center+spread)+abs(v[:,0]-center-spread)
           +2*abs(u[:,1]-v[:,1])+2*abs(u[:,2]-v[:,2])
           +abs(u[:,2])+abs(v[:,2])+5*(u[:,4]+v[:,4]))
    k=np.argmin(score)
    positions=np.array([u[k,:3],v[k,:3]])
    positions[:,2]=positions[:,2].mean()
    return positions
