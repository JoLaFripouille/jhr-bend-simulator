"""Chercher des postes fixes à partir des intervalles libres le long du V."""
from collections import Counter
from dataclasses import dataclass
import numpy as np
from sheet_collision import prism,Manifold,Mesh64,Error


@dataclass
class Layout:
    stations:list
    centers:list
    indices:list
    theoretical:bool
    tools:list|None=None


def windows(opt,capacity,progress,*,frame_limits=None,obstacles=None):
    # Présélection sur des poses critiques ; ToolCheck contrôle ensuite le cycle entier.
    span=(-capacity,capacity)
    punch=prism(opt.profile["section"],span)
    die=prism(opt.die_shape()[0],span)
    if frame_limits is not None:
        from lvd import holder_section,rectangle
        upper=prism(holder_section("10W",159),span)+prism(rectangle(108,214,282),span)
        lower=prism(rectangle(120,-200,-90),span)
    limits=[]
    for i,length in enumerate(opt.bend_lengths):
        if progress:progress(f"Placement sur le V · pli {i+1}/{len(opt.order)}",4+int(4*i/len(opt.order)))
        left,right=-capacity,capacity
        bounds=[-capacity,capacity]
        contacts=[]
        for phase in (20,45,70,84):
            angle,_=opt.bend_phase(i,phase)
            points,tip=opt.pose(i,angle)
            points[:,0]-=opt.station_center(i)
            solid=Manifold(Mesh64(np.ascontiguousarray(points),opt.part.tri))
            if solid.status()!=Error.NoError:raise ValueError("Maillage non contrôlable")
            if frame_limits is not None:
                # Intervalles libres pour le porte-poinçon et les deux tabliers.
                for beam in (lower,upper.translate((0,0,tip))):
                    overlap=solid^beam
                    if overlap.status()!=Error.NoError:raise ValueError("Intersection tablier non calculée")
                    for piece in overlap.decompose():
                        if piece.volume()<1e-6:continue
                        lo,_,_,hi,_,_=piece.bounding_box()
                        if lo>0:bounds[1]=min(bounds[1],lo)
                        elif hi<0:bounds[0]=max(bounds[0],hi)
                        else:bounds=[0.,0.]
            for tool in (die,punch.translate((0,0,tip))):
                overlap=solid^tool
                if overlap.status()!=Error.NoError:raise ValueError("Intersection non calculée")
                for piece in overlap.decompose():
                    if piece.volume()<1e-6:continue
                    lo,_,_,hi,_,_=piece.bounding_box()
                    contacts.append((lo,hi,piece.volume()))
                    if lo>0:right=min(right,lo-.25)
                    elif hi<0:left=max(left,hi+.25)
                    else:left=right=0.
        limits.append((left,right))
        if obstacles is not None:obstacles.append(contacts)
        if frame_limits is not None:frame_limits.append(bounds)
    return limits


def offset(length,window,width):
    # Centrage préféré, puis butée latérale. Retrait théorique limité à 2 mm par bout.
    left,right=window
    for trim in (0.,min(2.,length*.04)):
        lo=max(left,-width+length/2-trim)
        hi=min(right-width,-length/2+trim)
        if lo<=hi:
            if lo<=-width/2<=hi:return width/2
            # Araser le côté exposé en bout de V, sans perdre d'appui si possible.
            return -lo if hi < -width/2 else -hi
    return None


def layout(lengths,limits,capacity,rows,punch,die,obstacles=None):
    from planning import _cover
    from lvd import DATA
    if rows:
        def counts(kind,ref):
            stock=Counter()
            for k,r,n,q,held in rows:
                if k==kind and r==ref:stock[n]+=max(0,q-held)
            return stock
        stock=counts("Matrice",die)&counts("Poinçon",punch)
    else:
        catalog=DATA["lengths"]["TP"]
        stock=Counter(catalog["sets"]["550"])
        stock.update({n:int(capacity//n) for n in catalog["solid"]})
    groups=[]
    placements=[None]*len(lengths)
    # Satisfaire les plis longs, puis réutiliser les postes aux extrémités libres.
    for i in sorted(range(len(lengths)),key=lambda i:-lengths[i]):
        length=lengths[i]
        options=[]
        for k,group in enumerate(groups):
            pos=offset(length,limits[i],sum(group))
            if pos is not None:options.append((0 if pos==sum(group)/2 else 1,k,pos))
        if options:
            _,k,pos=min(options)
            placements[i]=(k,pos)
            continue
        remaining=capacity-sum(map(sum,groups))-100*len(groups)
        if remaining<length-4:continue
        for target in (length,length-min(4.,length*.08)):
            match=_cover(target,remaining,[(punch,stock)],tight=True)
            if not match:continue
            _,width,group,_=match
            pos=offset(length,limits[i],width)
            if pos is None:continue
            placements[i]=(len(groups),pos)
            groups.append(group)
            if rows:stock.subtract(group)
            break
    if not groups or sum(groups[0])<max(lengths)-4:return None
    gap=min(750.,(capacity-sum(map(sum,groups)))/max(1,len(groups)-1))
    start=-(sum(map(sum,groups))+gap*(len(groups)-1))/2
    stations=[]
    for group in groups:
        stations.append((start,group))
        start+=sum(group)+gap
    indices=[]
    centers=[]
    for i,item in enumerate(placements):
        if item is None:
            # Even with no clear interval, compare both ends with the centre.
            # This only ranks candidates. The actual cycle still tests all contacts.
            options=[]
            for k,group in enumerate(groups):
                width=sum(group)
                if width<lengths[i]-4:continue
                half=min(lengths[i],width)/2
                for pos in (width/2,half,width-half):
                    loss=sum(vol for lo,hi,vol in (obstacles[i] if obstacles else ())
                             if hi>-pos and lo<width-pos)
                    options.append((loss,abs(pos-width/2),k,pos))
            if not options:return None
            _,_,k,pos=min(options)
        else:k,pos=item
        indices.append(k)
        centers.append(stations[k][0]+pos)
    return Layout(stations,centers,indices,not rows)


def at_beam_ends(plan,bounds,capacity):
    """Réserver les deux extrémités aux postes dont les ailes dépassent le tablier."""
    if not plan:return set()
    limit=min(capacity/2,1500.)
    groups=[sizes for _,sizes in plan.stations]
    margin=[min(min(-lo,hi) for idx,(lo,hi) in zip(plan.indices,bounds) if idx==k)
            for k in range(len(groups))]
    priority=sorted(range(len(groups)),key=lambda k:margin[k]-sum(groups[k])/2)
    if margin[priority[0]]>=limit:return set()
    if len(groups)>1:
        order=[priority[0],*priority[2:],priority[1]]
    else:order=priority
    gap=(2*limit-sum(map(sum,groups)))/max(1,len(groups)-1)
    if gap<0:return set()
    stations=[]
    start=-limit
    for k in order:
        stations.append((start,groups[k]))
        start+=sum(groups[k])+gap
    reverse=set()
    for i,(k,(lo,hi)) in enumerate(zip(plan.indices,bounds)):
        delta=plan.centers[i]-plan.stations[k][0]
        index=order.index(k)
        start,sizes=stations[index]
        x=start+delta
        other=start+sum(sizes)-delta
        normal=min(-lo-1500-x,hi-1500+x)
        opposite=min(hi-1500-other,-lo-1500+other)
        if normal<0 and opposite>normal:
            reverse.add(i)
            x=other
        plan.indices[i]=index
        plan.centers[i]=x
    plan.stations=stations
    return reverse
