"""Simulation d'un STEP plié sans reconstruire ni supprimer ses usinages."""
from pathlib import Path
import numpy as np
from step_import import step_faces, radius_pairs, triangulate, has_oblique, bend_cylinder
from step_profile import profile, single_bend
from step_tray import tray, GAP
from formed_profile import BlankDesign


def batch_design(source,*,geometry=None):
    solid, faces = geometry if geometry is not None else step_faces(Path(source))
    pairs = radius_pairs(faces,all_angles=True)
    if not pairs:
        return None
    sides=None
    if has_oblique(pairs):
        from step_profile import angled_wings
        try:
            data,basis,origin,sides=angled_wings(solid,faces,pairs)
        except ValueError:
            from step_graph import extract
            return extract(source,solid,faces,pairs)
    elif len(pairs) == 1:
        data, basis, origin = single_bend(solid, pairs[0])
    elif len(pairs) in (3, 4):
        try:
            data, basis, origin = (profile if len(pairs)==3 else tray)(solid, faces)
        except ValueError:
            from step_graph import extract
            return extract(source,solid,faces,pairs)
    else:
        from step_graph import extract
        return extract(source,solid,faces,pairs)
    r = pairs[0][1]
    pts, tri = triangulate(solid, faces, basis)
    # Les cylindres du STEP identifient le pli même à la jonction de deux ailes.
    from step_import import TopLoc_Location,BRep_Tool,xyz
    owners={}
    for face in faces:
        cyl=bend_cylinder(face,right_only=sides is None)
        if cyl is None or min(abs(cyl.radius-r),abs(cyl.radius-r-data["t"]))>1e-5:continue
        axis=abs(basis@cyl.axis)
        if axis[:2].max()<.99999:continue
        dim=1-int(np.argmax(axis[:2]))
        center=basis@(cyl.center-origin)
        if sides is not None:
            side=next((k for k,(b,_,_) in zip(sides,pairs) if cyl.coaxial(b)),None)
            if side is None:continue
        else:
            if abs(abs(center[dim])-data["base"][dim]/2+r+data["t"])>.0001:continue
            side=2*dim+int(center[dim]>0)
        level=int(center[2]>r+data["t"]+.001)
        if level>=len(data["edges"][side]):continue
        loc=TopLoc_Location()
        mesh=BRep_Tool.Triangulation_s(face,loc)
        for j in range(1,mesh.NbNodes()+1):
            point=basis@xyz(mesh.Node(j).Transformed(loc.Transformation()))
            owners[tuple(np.round(point,6))]=side*2+level
    keys=pts.copy()
    keys[:,0]+=(basis@origin)[0]
    tags=[owners.get(tuple(a),-1) for a in np.round(keys,6)]
    if sides is not None:pts[:,0]=keys[:,0]-(basis@origin)[0]
    pts[:,1:] -= (basis @ origin)[1:]
    pts[:,2] -= data["t"]/2
    from manifold3d import Manifold, Mesh64, Error
    shape = Manifold(Mesh64(pts,tri))
    if shape.status()!=Error.NoError or shape.volume()<=0:
        raise ValueError("Maillage STEP non fermé.")
    return dict(**data, material="À renseigner", v=8*data["t"] if sides else r/.16, cuts=[],
                step_mesh=dict(tags=tags,points=pts.round(6).tolist(),faces=tri.tolist(),radius=r,
                               base=data["base"],edges=data["edges"],t=data["t"]),
                corners=dict(gap=GAP, relief="none",size=3.,depth=5.),
                machine="Par défaut · 3 050 mm", tangent=True, rep=source.stem)


def export_step_pdf(source, folder, capacity):
    # Aucun pli reconnu. Ne jamais fabriquer de faux développé pour un plat.
    return dict(pdf="",folds=0,alerts=["Aucun pli reconnu · ignorée"])


def bind(d, raw):
    """Associer les sommets aux pans et aux arcs du profil nominal.

    Conserver les positions sur les droites, les angles sur les rayons et
    la coordonnée parallèle au pli (y compris les grugeages d'extrémité).
    """
    if not (np.allclose(d.base,raw["base"]) and d.edges==raw["edges"] and d.t==raw["t"]):
        raise ValueError("STEP lié · géométrie du profil modifiée.")
    ref=BlankDesign(d.base, d.edges, d.t, "À renseigner", raw["radius"]/.16,
                    nose=raw["radius"],trims=d.trims)
    p=np.asarray(raw["points"],float)
    tri=np.asarray(raw["faces"],int)
    if (p.ndim!=2 or p.shape[1]!=3 or tri.ndim!=2 or tri.shape[1]!=3 or
            not np.isfinite(p).all() or tri.min()<0 or tri.max()>=len(p)):
        raise ValueError("Maillage STEP invalide.")
    base,_,groups=d.mesh(gap=GAP)
    # Fond immobile, sauf les tangences des plis qui suivent le nouveau rayon.
    cost=np.full(len(p),np.inf)
    root=(abs(p[:,2])<=d.t/2+1e-5)&(np.asarray(raw["tags"])==-1)
    cost[root]=p[root,2]**2
    tags=np.asarray(raw["tags"])
    hit=np.full(len(p),-1)
    index=np.zeros(len(p),int)
    fraction=np.zeros(len(p))
    skin=np.zeros(len(p))
    extension=np.zeros(len(p),bool)
    for side,ids in enumerate(groups):
        if not ids:continue
        dim,end=divmod(side,2)
        sign=2*end-1
        q=np.column_stack([sign*p[:,dim]-ref.half[dim,end],p[:,2]])
        # Le fond peut dépasser le bout du pli au droit d'une entaille.
        eligible=np.ones(len(p),dtype=bool)
        axial=p[tags==2*side,1-dim]
        if len(axial):
            eligible=~root|((p[:,1-dim]>axial.min()+1e-5)&
                            (p[:,1-dim]<axial.max()-1e-5))
        sec=ref.branch(side)
        m=sec.mean(axis=1)
        # Le premier arc occupe 32 intervalles, même pour un pli partiel.
        turn=ref.edges[side][0][1]
        first_span=np.radians(turn) if turn>0 else np.pi/2
        for i,(a,b) in enumerate(zip(m,m[1:])):
            overhang=np.zeros(len(p),bool)
            u=b-a
            f=np.clip(((q-a)@u)/(u@u),0,1)
            rem=q-a-f[:,None]*u
            dist=np.sum(rem**2,axis=1)
            if i%33!=32:
                pivot=np.array([0.,ref.r+d.t/2]) if i<32 else np.array([0.,ref.edges[side][0][0]-ref.r-d.t*1.5])
                a0,b0=(q-pivot).T
                angle=np.arctan2(a0,-b0) if i<32 else np.arctan2(b0,a0)
                station=angle*32/(first_span if i<32 else np.pi/2)-i%33
                f=np.clip(station,0,1)
                radius=np.hypot(a0,b0)
                dist=(radius-ref.r-d.t/2)**2
                dist[(station<-.0001)|(station>1.0001)]=np.inf
            else:
                along=((q-a)@u)/(u@u)
                dist[(along<-.00001)|(along>1.00001)]=np.inf
                # Une languette plane peut dépasser la tangence à l'extrémité
                # d'un pli partiel. Vérifier la peau plane sur le maillage STEP.
                axial=p[tags==2*side+i//33,1-dim]
                if len(axial):
                    coord=p[:,1-dim]
                    outside=(coord<=axial.min()+1e-5)|(coord>=axial.max()-1e-5)
                    candidate=outside&(tags==-1)&(along<0)&(along*np.linalg.norm(u)>=-ref.r-d.t)
                    if candidate.any():
                        plane=(q-a)@((sec[i,0]-sec[i,1])/d.t)
                        for offset in (-d.t/2,d.t/2):
                            flat=abs(plane-offset)<1e-5
                            if not (flat&candidate).any():continue
                            ids_flat=tri[flat[tri].all(axis=1)].ravel()
                            overhang[ids_flat]=candidate[ids_flat]
                        f[overhang]=along[overhang]
                        rem[overhang]=q[overhang]-a-f[overhang,None]*u
                        dist[overhang]=0
            # Un pan voisin peut partager une arête, mais pas ses points intérieurs.
            mask=eligible&(dist<cost+1e-12)&((tags==-1)|(tags==2*side+i//33))&((q[:,0]>=-1e-5) | (i>=33) | ((turn>90)&(i==32)))

            if any(groups[2*(1-dim):2*(1-dim)+2]):
                j=(p[:,1-dim]>0).astype(int)
                spans=np.array([ref.base[1-dim]/2-d.t-(GAP if i>=33 else GAP/np.sqrt(2))+ref.end_shift(side,i//33,k) for k in (0,1)])
                for k in (0,1):
                    if not groups[2*(1-dim)+k]:spans[k]=ref.base[1-dim]/2
                mask &= (abs(p[:,1-dim])<=spans[j]+1e-5)|(tags>=0)
            if i>=33:
                mask &= (q[:,1]>=ref.edges[side][0][0]-ref.r-d.t*1.5-1e-5)
            if not mask.any():continue
            hit[mask]=side
            extension[mask]=overhang[mask]
            index[mask]=i
            fraction[mask]=f[mask]
            cost[mask]=dist[mask]
            norm=sec[i,0]-sec[i,1]
            normal=norm+f[mask,None]*(sec[i+1,0]-sec[i+1,1]-norm)
            skin[mask]=np.sum(rem[mask]*normal,axis=1)/d.t**2 if i%33==32 else (ref.r+d.t/2-radius[mask])/d.t
    if cost.max()>(d.t/2+.03)**2:
        raise ValueError(f"Sommet STEP hors du profil de pliage. {p[cost.argmax()]} {np.sqrt(cost.max())}")
    maps=[]
    p=p.copy()
    for dim in (0,1):
        for end in (0,1):
            if not d.edges[2*dim+end]:continue
            edge=np.isclose(p[:,dim]*(2*end-1),ref.half[dim,end],atol=1e-5,rtol=0)
            p[edge & (p[:,2]<=ref.r+d.t/2+1e-5),dim]=(2*end-1)*d.half[dim,end]
    for side,ids in enumerate(groups):
        mask=np.flatnonzero(hit==side)
        if not len(mask):continue
        dim,end=divmod(side,2)
        i=index[mask]
        f=fraction[mask]
        # Les cotes d'usinage d'un pan rectiligne restent référencées
        # aux faces extérieures, indépendamment de la correction du rayon.
        sec=d.branch(side).mean(axis=1)
        straight=i%33==32
        a=sec[i]; u=sec[i+1]-a
        q=np.column_stack([(2*end-1)*p[mask,dim]-d.half[dim,end],p[mask,2]])
        local=np.sum((q-a)*u,axis=1)/np.sum(u*u,axis=1)
        if len(ids) and len(d.edges[side])==1 and 90<d.edges[side][0][1]<180:
            # Un retour fermé est coté depuis le sommet de l'arc.
            # Conserver la distance au bout libre quand le rayon d'outil change.
            old=ref.profiles[side].straights[-1]
            new=d.profiles[side].straights[-1]
            local[straight]=1-(1-f[straight])*old/new
        f[straight]=np.clip(local[straight],0,1)
        extended=extension[mask]
        f[extended]=local[extended]
        z=np.clip(skin[mask]+.5,0,1)
        # Ne pas fusionner les micro-faces des découpes avec la peau de la tôle.
        # Les sommets STEP sont arrondis au millionième de millimètre.
        tol=1e-5/d.t
        z[z<tol]=0
        z[z>1-tol]=1
        w=np.column_stack([(1-f)*z,(1-f)*(1-z),f*z,f*(1-z)])
        corners=np.arange(8).reshape(2,2,2)
        start=corners[:,end] if dim else corners[end]
        steps=np.vstack([start[0],np.asarray(ids).reshape(-1,2,2)[:,0,:]])
        maps.append((mask,dim,np.column_stack([steps[i],steps[i+1]]),w))
    return p,tri,maps


def mapped(binding, coords):
    vertices,_,maps=binding
    out=vertices.copy()
    for mask,dim,ids,w in maps:
        xy=np.einsum("ij,ijk->ik",w,coords[ids])
        out[mask,dim]=xy[:,dim]
        out[mask,2]=xy[:,2]
    return out
