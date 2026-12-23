"""Montage fixe pour bacs à quatre côtés et retour rentrant."""
from collections import Counter
from itertools import permutations
import numpy as np
from developpe import outside_height
from temps_piece import MATERIALS,DIES

from dataclasses import dataclass

@dataclass(frozen=True)
class Plan:
    stations: tuple
    opening: int
    punch: str
    order: tuple
    turns: tuple
    note: str


def layouts(lengths, capacity, inventory):
    # Même découpage haut et bas. Pas de partage d'un segment entre les deux postes.
    short, long = min(lengths[3:]), min(lengths[:3])
    # Deux doigts espacés de 115 et 1700 mm sur cette machine modélisée.
    # Recherche indicative, bornée à 6 mm de retrait total par poste et 100 mm entre eux.
    if short+long-2*6+100>capacity or short<114 or long<1699:
        return []
    def combinations(target, available):
        limit = int(target+1.01)
        options = {0:()}
        for size in sorted(available,reverse=True):
            if size<=0:
                continue
            for _ in range(min(limit//size,available[size])):
                for total,seq in sorted(options.items(),reverse=True):
                    n=total+size
                    if n<=limit and (n not in options or len(options[n])>len(seq)+1):
                        options[n]=seq+(size,)
        return [(n,seq) for n,seq in options.items() if n>=target-6]
    # Les petits postes peuvent emprunter des segments différents à somme égale.
    sizes=sorted((n for n in inventory if 0<n<=short+1),reverse=True)
    def ends(i,total,seq):
        if i==len(sizes) and total>=short-6:
            yield total,seq
        if i<len(sizes):
            n=sizes[i]
            for count in range(min(inventory[n],int((short+1-total)/n))+1):
                yield from ends(i+1,total+count*n,seq+(n,)*count)
    candidates=[]
    for a,first in ends(0,0,()):
        for b,second in combinations(long,inventory-Counter(first)):
            gap=min(265,capacity-a-b)
            if gap<100 or max(lengths[:3])-b>12 or a<115 or b<1700:
                continue
            start=-(a+b+gap)/2
            score=(max(0,a-short)+max(0,b-long),len(first)+len(second),abs(a-short)+abs(b-long))
            candidates.append((score,((start,second),(-start-a,first))))
    return sorted(candidates)


def touches(points,tri,span,profile):
    """Intersection des arêtes du maillage avec le prisme, par projection YZ."""
    lo,hi=span
    profile=np.asarray(profile)
    edges=np.roll(profile,-1,axis=0)-profile
    low,high=profile.min(axis=0),profile.max(axis=0)
    # Écarter les triangles hors emprise avant de découper les arêtes en X.
    p=points[tri]
    mask=((p.max(axis=1)>[lo,*low]) & (p.min(axis=1)<[hi,*high])).all(axis=1)
    if not mask.any():
        return False
    p=p[mask]
    a,b=p.reshape(-1,3),np.roll(p,1,axis=1).reshape(-1,3)
    keep=(np.minimum(a[:,0],b[:,0])<hi)&(np.maximum(a[:,0],b[:,0])>lo)
    a,b=a[keep],b[keep]
    dx=b[:,0]-a[:,0]
    d=b[:,1:]-a[:,1:]
    u=a[:,1:]+d*np.divide(np.clip(a[:,0],lo,hi)-a[:,0],dx,out=np.zeros_like(dx),where=dx!=0)[:,None]
    v=b[:,1:]+d*np.divide(np.clip(b[:,0],lo,hi)-b[:,0],dx,out=np.zeros_like(dx),where=dx!=0)[:,None]
    keep=((np.maximum(u,v)>low)&(np.minimum(u,v)<high)).all(axis=1)
    u,v=u[keep],v[keep]
    if not len(u):
        return False
    inside=np.zeros(len(u),bool)
    def cross(a,b):
        return a[...,0]*b[...,1]-a[...,1]*b[...,0]
    for q,e in zip(profile,edges):
        if e[1]:
            inside ^= ((q[1]>u[:,1])!=((q[1]+e[1])>u[:,1])) & (u[:,0]<q[0]+(u[:,1]-q[1])*e[0]/e[1])
        if np.any((cross(u-q,e)*cross(v-q,e)<0)&(cross(q-u,v-u)*cross(q+e-u,v-u)<0)):
            return True
    return inside.any()


def sequences():
    # Deux bouts puis les trois plis longitudinaux, lèvre avant sa paroi porteuse.
    headings=(0,0,180,90,-90)
    for ends in ((3,4),(4,3)):
        for sides in permutations((0,1,2)):
            if sides.index(0)>sides.index(1):
                continue
            order=ends+sides
            turns=tuple((headings[b]-headings[a]+180)%360-180 for a,b in zip(order,order[1:]))
            yield (sum(t!=0 for t in turns),sum(map(abs,turns))),order,turns


def choose(part,data,profiles,material,delta):
    machine=data["machines"][data["active"]]
    rows=data["stocks"][machine["stock"]]
    lengths=[part.bend_length(i) for i in range(5)]
    edge=min(outside_height(part,i) for i in range(5))
    factor=MATERIALS.get(material)
    choices=[]
    cache={}
    for v,minimum,limit,chart in DIES:
        if v==12 or edge<minimum:
            continue
        die={16:"TP00099",20:"TP00107",24:"TP00111"}[v]
        load=chart[3]*factor if factor else 0
        if machine["name"]=="LVD Easy-Form 110/30" and load*max(lengths)/1000>1100:
            continue
        for ref,row in profiles.items():
            if row["angle"]>90-delta or row["radius"]>part.inner_radius or load>min(limit,row["load_kN_m"]):
                continue
            if rows:
                def stock(kind,code):
                    return Counter({n:q-held for k,r,n,q,held in rows if k==kind and r==code})
                available=stock("Poinçon",ref)&stock("Matrice",die)
            else:
                from lvd import DATA
                catalog=DATA["lengths"]["TP"]
                available=Counter(catalog["sets"]["550"])
                available.update({n:3000//n for n in catalog["solid"]})
            key=tuple(sorted(available.items()))
            if key not in cache:
                cache[key]=layouts(lengths,min(3000,machine["length"]),available)
            if cache[key]:
                score,stations=cache[key][0]
                choices.append((score,-v,-row["radius"],ref,stations))
    if not choices:
        raise ValueError("Aucun montage proposé · vérifier stock, longueur, bord et effort")
    from bend_rule import calibrated
    clear={}
    models={}
    for _,order,turns in sorted(sequences()):
        for _,negv,_,ref,stations in sorted(choices):
            v=-negv
            if (v,ref) not in models:
                models[v,ref]=calibrated(part,material,v,profiles[ref]["radius"])[0]
            model=models[v,ref]
            spans=[(x,x+sum(sizes)) for x,sizes in stations]
            half={16:12.5,20:15,24:16}[v]
            die=((-half,-90),(half,-90),(half,0),(v/2,0),(0,-v/2/np.tan(np.deg2rad(39))),(-v/2,0),(-half,0))
            def passes(i,k):
                done=order[:i]
                key=(frozenset(done),k,v,ref,stations)
                if key not in clear:
                    clear[key]=False
                    for a in dict.fromkeys((90+delta,90,60,30,0)):
                        points,tip=model.press(done,k,a,v)
                        points[:,:2]*=-1
                        points[:,0]+=np.mean(spans[int(k>=3)])
                        for span in spans:
                            if touches(points,part.tri,span,np.asarray(profiles[ref]["section"])+[0,tip+.15]) or touches(points,part.tri,span,np.asarray(die)-[0,.15]):
                                return False
                    clear[key]=True
                return clear[key]
            if all(passes(i,k) for i,k in enumerate(order)):
                note="Stock renseigné" if rows else "Stock inconnu · montage théorique"
                if not factor:
                    note+=(" · effort non estimé sans nuance" if material=="Aluminium" else " · matière à renseigner")
                return Plan(stations,v,ref,order,turns,note)
    raise ValueError("Aucun montage retenu après contrôle des contacts échantillonnés")


def shorter_lines(width,rows,punch,die):
    """Montages centrés, avec au plus 1 mm non couvert par extrémité."""
    if rows:
        def available(kind,ref):
            return Counter({n:q-held for k,r,n,q,held in rows if k==kind and r==ref})
        stock=available("Poinçon",punch)&available("Matrice",die)
    else:
        from lvd import DATA
        catalog=DATA["lengths"]["TP"]
        stock=Counter(catalog["sets"]["550"])
        stock.update({n:int(width//n) for n in catalog["solid"]})
    options={0:()}
    for n in sorted(stock,reverse=True):
        if n<=0:continue
        for _ in range(min(int(width//n),int(stock[n]))):
            for size,group in sorted(options.items(),reverse=True):
                total=size+n
                if total>=np.ceil(width):continue
                if total not in options or len(group)+1<len(options[total]):
                    options[total]=group+(n,)
    return [options[n] for n in sorted(options,reverse=True) if n>0 and n>=width-2]


def open_line(width,data):
    """U ouvert, ligne commune aux deux plis, V12 de la vue U."""
    from lvd import DATA
    machine=data["machines"][data["active"]]
    capacity=machine["length"]
    rows=data["stocks"][machine["stock"]]
    if width>capacity:
        return (),"Pli plus long que la presse"
    if rows:
        def stock(kind,ref):
            return Counter({n:q-held for k,r,n,q,held in rows if k==kind and r==ref})
        candidates=[(ref,stock("Poinçon",ref)&stock("Matrice","TP00091"))
                    for ref in ("TP00001","TP00005","TP00009")]
    else:
        catalog=DATA["lengths"]["TP"]
        available=Counter(catalog["sets"]["550"])
        available.update({n:int(capacity//n) for n in catalog["solid"]})
        candidates=[("Théorique",available)]
    match=_cover(width,capacity,candidates)
    if not match:
        return (),"Stock compatible V12 insuffisant"
    _,total,group,ref=match
    return group,f"{ref} · V12 · {total} mm"


def sheet_line(width,capacity,rows,punch,die):
    """Limiter le dépassement avant de réduire le nombre de tronçons."""
    if rows:
        def available(kind,ref):
            return Counter({n:q-held for k,r,n,q,held in rows if k==kind and r==ref})
        stock=available("Poinçon",punch)&available("Matrice",die)
    else:
        from lvd import DATA
        catalog=DATA["lengths"]["TP"]
        stock=Counter(catalog["sets"]["550"])
        stock.update({n:int(capacity//n) for n in catalog["solid"]})
    match=_cover(width,int(capacity),[(punch,stock)],tight=True)
    return match[2] if match else ()


def _cover(width,capacity,candidates,*,tight=False):
    matches=[]
    for ref,stock in candidates:
        if not stock:
            continue
        limit=min(capacity,int(np.ceil(width))+max(stock))
        solutions={0:()}
        for n in sorted(stock,reverse=True):
            if n<=0:
                continue
            for _ in range(min(limit//n,stock[n])):
                for total,group in sorted(solutions.items(),reverse=True):
                    size=total+n
                    if total>=width or size>limit:
                        continue
                    if size not in solutions or len(group)+1<len(solutions[size]):
                        solutions[size]=group+(n,)
        matches.extend((len(group),total,group,ref) for total,group in solutions.items() if total>=width)
    if not matches:return None
    return min(matches,key=lambda item:(item[1],item[0])) if tight else min(matches)
