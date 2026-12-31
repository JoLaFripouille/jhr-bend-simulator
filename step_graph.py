"""Dépliage d'une tôle STEP par panneaux plans et charnières cylindriques."""
from types import SimpleNamespace
import numpy as np
from step_import import bend_cylinder,triangulate,TopLoc_Location,BRep_Tool,xyz
from geometry import outer_bend_bottom


def components(n,edges):
    adj=[[] for _ in range(n)]
    for i,j in edges:
        adj[i].append(j)
        adj[j].append(i)
    labels=np.full(n,-1)
    for i,row in enumerate(adj):
        if labels[i]>=0 or not row:continue
        queue=[i]
        labels[i]=i
        while queue:
            for j in adj[queue.pop()]:
                if labels[j]<0:
                    labels[j]=i
                    queue.append(j)
    return labels


def radial_frame(b,h):
    n=b.radial[h]
    v=b.radial[1-h]
    u=v-n*(v@n)
    u/=np.linalg.norm(u)
    return np.array([np.cross(u,-n),u,-n])


def extract(source,solid,faces,pairs):
    from tool_angles import DIES_BY_ANGLE
    t=round(float(pairs[0][2]),6)
    if any(abs(t-ti)>1e-4 for _,_,ti in pairs):
        raise ValueError("Épaisseurs de pli différentes sur le STEP.")
    pts,tri=triangulate(solid,faces,np.eye(3),center_x=False)
    owners={}
    for face in faces:
        c=bend_cylinder(face)
        k=next((i for i,(b,r,_) in enumerate(pairs) if c and c.coaxial(b)
                and min(abs(c.radius-r),abs(c.radius-r-t))<1e-4),None)
        if k is None:continue
        loc=TopLoc_Location()
        mesh=BRep_Tool.Triangulation_s(face,loc)
        for j in range(1,mesh.NbNodes()+1):
            p=xyz(mesh.Node(j).Transformed(loc.Transformation()))
            owners[tuple(p.round(6))]=k
    tags=np.array([owners.get(tuple(a),-1) for a in pts.round(6)])
    edges=np.vstack([tri[:,[i,(i+1)%3]] for i in range(3)])
    stations=[]
    for j,(b,r,_) in enumerate(pairs):
        q=pts-b.center
        x,y,z=radial_frame(b,0)
        theta=np.arccos(np.clip(b.radial[0]@b.radial[1],-1,1))
        a=np.arctan2(q@y,-(q@z))/theta
        stations.append(a)
        # Chants et découpes traversant le rayon entre les deux peaux.
        ax=q@x
        span=ax[tags==j]
        if not len(span):raise ValueError(f"Pli {j+1} sans surface maillée.")
        rho=np.hypot(q@y,q@z)
        extra=((ax>=span.min()-.125*t)&(ax<=span.max()+.125*t)&
               (rho>=r-.01)&(rho<=r+t+.01)&(a>=-1e-5)&(a<=1.00001))
        tags[(tags<0)&extra]=j
    # Couper uniquement les arêtes qui avancent le long d'un arc.
    cut=np.zeros(len(edges),bool)
    for j,a in enumerate(stations):
        cut|=(tags[edges]==j).all(1)&(abs(a[edges[:,0]]-a[edges[:,1]])>1e-5)
    labs=components(len(pts),edges[~cut])
    links={}
    endpoints={}
    for j,a in enumerate(stations):
        for h in (0,1):
            ids=np.unique(labs[(tags==j)&(abs(a-h)<1e-5)])
            if len(ids)!=1 or ids[0]<0:
                raise ValueError(f"Pli {j+1} · raccord à une face plane ambigu.")
            links.setdefault(int(ids[0]),[]).append((j,h))
            endpoints[j,h]=int(ids[0])
    if len(links)!=len(pairs)+1 or np.any((tags<0)&~np.isin(labs,list(links))):
        raise ValueError("Panneaux disjoints ou boucle fermée dans les liaisons de pliage.")
    # Surface nette de chaque peau plane, sans les trous ni les chants.
    aa,bb,cc=pts[tri].transpose(1,0,2)
    areas=np.linalg.norm(np.cross(bb-aa,cc-aa),axis=1)/2
    def area(panel):
        j,h=links[panel][0]
        b,r,_=pairs[j]
        depth=(pts-b.center)@b.radial[h]
        if np.any((labs==panel)&((depth<r-.01)|(depth>r+t+.01))):
            raise ValueError(f"Pli {j+1} · panneau non plan ou pli intermédiaire non reconnu.")
        return max(areas[((labs==panel)&(abs(depth-d)<1e-4))[tri].all(1)].sum() for d in (r,r+t))
    root=max(links,key=area)
    queue=[root]
    nodes={root:0}
    depth=[0]
    joints=[]
    for parent in queue:
        for j,h in links[parent]:
            child=endpoints[j,1-h]
            if child in nodes:continue
            nodes[child]=len(nodes)
            queue.append(child)
            depth.append(depth[nodes[parent]]+1)
            b,r,_=pairs[j]
            basis=radial_frame(b,h)
            axial=(pts[tags==j]-b.center)@basis[0]
            mid=(axial.min()+axial.max())/2
            start=b.center+mid*basis[0]-(r+t/2)*basis[2]
            theta=np.arccos(np.clip(b.radial[0]@b.radial[1],-1,1))
            joints.append(dict(parent=nodes[parent],tag=j,basis=basis.tolist(),start=start.tolist(),
                               r=r,theta=float(theta),length=float(np.ptp(axial))))
    if len(joints)!=len(pairs):raise ValueError("Impossible de relier tous les plis au panneau principal.")
    panels=np.full(len(pts),-1)
    for key,index in nodes.items():panels[labs==key]=index
    ref=max((j for j in joints if not j["parent"]),key=lambda j:j["length"])
    basis=np.array(ref["basis"])
    origin=np.array(ref["start"])
    pts=(pts-origin)@basis.T
    for j in joints:
        j["basis"]=(np.array(j["basis"])@basis.T).tolist()
        j["start"]=((np.array(j["start"])-origin)@basis.T).tolist()
    raw=dict(graph=joints,frame=[origin.tolist(),basis.tolist()],points=pts.tolist(),faces=tri.tolist(),panels=panels.tolist(),
             tags=tags.tolist(),radius=joints[0]["r"],t=t)
    order=sorted(range(len(joints)),key=lambda i:(-depth[i+1],-joints[i]["length"]))
    raw["order"]=order
    graph=Graph(SimpleNamespace(step_mesh=raw,t=t,trial_k=None))
    size=graph.size.tolist()
    edges=[[[j["length"],float(np.degrees(j["theta"]))] for j in joints],[],[],[]]
    v=min(set().union(*DIES_BY_ANGLE.values()),key=lambda v:(abs(v-8*t),-v))
    return dict(base=size,edges=edges,t=t,material="À renseigner",v=v,step_mesh=raw,
                cuts=[],corners=dict(gap=1.,relief="none",size=3.,depth=5.),
                machine="Par défaut · 3 050 mm",tangent=True,rep=source.stem)

def rotation(a):
    c,s=np.cos(a),np.sin(a)
    return np.array([[1.,0.,0.],[0.,c,s],[0.,-s,c]])


def chord(length,a):
    return length*np.sinc(a/(2*np.pi))*np.array([0.,np.cos(a/2),np.sin(a/2)])


def free_tips(p,panels,tags,joints,t,radii,k,opening):
    """Only taper a free arc beyond an abrupt end of its supporting flange."""
    for i,j in enumerate(joints):
        b=np.asarray(j["basis"])
        start=np.asarray(j["start"])
        theta=j["theta"]
        shoulder=(opening-(radii[i]+k*t)*theta)/2
        if shoulder<=0:continue
        tail=start+chord((j["r"]+t/2)*theta,theta)@b
        x,y,z=((p[tags==j["tag"]]-start)@b.T).T
        angles=np.arctan2(y,j["r"]+t/2-z)
        for side,panel,anchor,direction in ((1,i+1,tail,(rotation(theta)@b)[1]),
                                             (-1,j["parent"],start,-b[1])):
            child=p[(panels==panel)&(tags<0)]
            if not len(child):continue
            reach=(child-anchor)@direction-(radii[i]-j["r"])*np.tan(theta/2)
            if reach.max()<shoulder:continue
            end=x[np.abs(angles-(theta if side>0 else 0))<1e-6]
            axial=(child-start)@b[0]
            for sign in (-1,1):
                limit=max(sign*axial)
                gap=max(sign*x)-limit
                if (1e-4<gap<=opening and np.any(abs(sign*end-limit)<1e-5)
                    and max(sign*axial[reach>=shoulder])>=limit-1e-5):
                    yield i,sign,limit,gap,side


def refine_tip(p,faces,panels,tags,j,sign,limit,gap):
    # Split shared edges once, including the adjoining flat faces.
    pts=list(p)
    labels=list(tags)
    tri=faces.tolist()
    b=np.asarray(j["basis"])
    m=j["r"]+j["_t"]/2
    start=np.asarray(j["start"])
    for fraction in (0,.5,.25,.75):
        delta=sign*((np.asarray(pts)-start)@b[0])-limit-gap*fraction
        pool={}
        result=[]
        for face in tri:
            parts=[face]
            for a,c in zip(face,face[1:]+face[:1]):
                if labels[a]!=j["tag"] or labels[c]!=j["tag"]:continue
                if not min(delta[a],delta[c]) < -1e-7 < 1e-7 < max(delta[a],delta[c]):continue
                key=tuple(sorted((a,c)))
                if key not in pool:
                    u=delta[a]/(delta[a]-delta[c])
                    X,Y,Z=((np.array([pts[a],pts[c]])-start)@b.T).T
                    weights=np.array([1-u,u])
                    ang=weights@np.arctan2(Y,m-Z)
                    radius=weights@np.hypot(Y,m-Z)
                    pool[key]=len(pts)
                    pts.append(start+np.array([weights@X,radius*np.sin(ang),m-radius*np.cos(ang)])@b)
                    labels.append(j["tag"])
                mid=pool[key]
                old=next(f for f in parts if a in f and c in f)
                third=next(v for v in old if v!=a and v!=c)
                parts.remove(old)
                parts.extend(([a,mid,third],[mid,c,third]))
            result.extend(parts)
        tri=result
    return np.array(pts),np.array(tri),np.pad(panels,(0,len(pts)-len(p)),constant_values=-1),np.array(labels)


class Graph:
    """Chaque panneau reste rigide. Seules les zones cylindriques changent de courbure."""
    def __init__(self,d):
        raw=d.step_mesh
        self.raw_frame=tuple(map(np.asarray,raw["frame"])) if "frame" in raw else None
        self.t=d.t
        self.k=.44 if d.trial_k is None else d.trial_k
        self.joints=raw["graph"]
        self.flat_radii=([b.inner_radius for b in d.profiles[0].bends] if hasattr(d,"profiles")
                    else [j["r"] for j in self.joints])
        offsets=getattr(d,"sim_offsets",[0.]*len(self.joints))
        self.radii=[r+delta for r,delta in zip(self.flat_radii,offsets,strict=True)]
        self.faces=np.asarray(raw["faces"],int)
        self.p=np.asarray(raw["points"],float)
        panels=np.asarray(raw["panels"])
        tags=np.asarray(raw["tags"])
        self.taper_enabled=True
        self.tapers=list(free_tips(self.p,panels,tags,self.joints,self.t,self.flat_radii,self.k,getattr(d,"v",0)))
        for i,sign,limit,gap,_ in self.tapers:
            self.p,self.faces,panels,tags=refine_tip(self.p,self.faces,panels,tags,
                dict(self.joints[i],_t=self.t),sign,limit,gap)
        self.weights={}
        self.blocks=[np.flatnonzero((panels==i)&(tags<0)) for i in range(len(self.joints)+1)]
        self.arcs=[]
        self.labels=[]
        for i,j in enumerate(self.joints):
            ids=np.flatnonzero(tags==j["tag"])
            basis=np.asarray(j["basis"])
            start=np.asarray(j["start"])
            x,y,z=((self.p[ids]-start)@basis.T).T
            m=j["r"]+self.t/2
            f=np.arctan2(y,m-z)/j["theta"]
            for index,sign,limit,gap,side in self.tapers:
                if i==index:
                    u=np.clip((sign*x-limit)/gap,0,1)
                    # Illustrative residual rotation, not a measured springback law.
                    mask=(f-.5)*side>0
                    self.weights[i]=self.weights.get(i,1.)*(1-.9*u*u*(3-2*u)*mask)
            self.arcs.append((ids,x,f,m-np.hypot(y,m-z),basis,start))
            subtree={i+1}
            for k,other in enumerate(self.joints):
                if other["parent"] in subtree:subtree.add(k+1)
            label=np.isin(panels,list(subtree)).astype(np.int8)*2
            for k in subtree:label[tags==self.joints[k-1]["tag"]]=2
            label[ids]=1
            self.labels.append(label)
        self.shift=np.zeros(3)
        flat,poses=self._pose(np.zeros(len(self.joints)))
        if not np.isfinite(flat).all() or abs(flat[:,2]).max()>self.t/2+.03:
            raise ValueError("Dépliage incohérent · vérifier les raccords et l'épaisseur des panneaux.")
        self.shift[:2]=-(flat.min(0)[:2]+flat.max(0)[:2])/2
        self.size=np.ptp(flat[:,:2],axis=0)
        self.lines=[]
        for j,(start,basis,length,_) in zip(self.joints,poses):
            axis=basis[0,:2]
            mid=(start+self.shift+length*basis[1]/2)[:2]
            half=axis*j["length"]/2
            label="X" if abs(axis[1])<1e-6 else "Y" if abs(axis[0])<1e-6 else "Oblique"
            self.lines.append((label,mid-half,mid+half))

    def _pose(self,amounts):
        out=np.empty_like(self.p)
        transforms=[(np.eye(3),self.shift)]
        poses=[]
        for j,arc,progress,flat_r,formed_r in zip(self.joints,self.arcs,amounts,self.flat_radii,self.radii,strict=True):
            # Keep the original blank and bend axes exactly at zero stroke.
            r=flat_r+(formed_r-flat_r)*np.clip(progress,0.,1.)
            ids,x,f,h,basis,start=arc
            mat,delta=transforms[j["parent"]]
            origin=start@mat+delta
            axes=basis@mat
            theta=j["theta"]
            a=theta*progress
            # Conserver le sommet théorique et reculer les deux tangences.
            shift=(r-j["r"])*np.tan(theta/2)
            origin=origin-shift*axes[1]
            m=r+self.t/2
            length=theta*(m+(self.k-.5)*self.t*(1-progress))
            poses.append((origin,axes,length,a))
            weight=self.weights.get(len(poses)-1) if self.taper_enabled else None
            angle=f*a
            span=f*length*np.sinc(angle/(2*np.pi))
            local=np.column_stack((x,span*np.cos(angle/2)-h*np.sin(angle),
                                   span*np.sin(angle/2)+h*np.cos(angle)))
            if weight is not None and a:
                # Maintain contact through the punch centre. Only the free half opens.
                mask=weight<1
                u=f[mask]-.5
                turn=u*a*weight[mask]
                span=u*length*np.sinc(turn/(2*np.pi))
                local[mask,1:]=chord(length/2,a/2)[1:]+np.column_stack((
                    span*np.cos((a+turn)/2)-h[mask]*np.sin(a/2+turn),
                    span*np.sin((a+turn)/2)+h[mask]*np.cos(a/2+turn)))
            out[ids]=local@axes+origin
            child=(rotation(theta)@basis).T@rotation(a)@axes
            tail=start-shift*basis[1]+chord(m*theta,theta)@basis
            transforms.append((child,origin+chord(length,a)@axes-tail@child))
        for ids,(mat,delta) in zip(self.blocks,transforms):
            out[ids]=self.p[ids]@mat+delta
        return out,poses

    def frame(self,amounts):
        return self._pose(amounts)[0]

    def press(self,done,key,angle,opening,reverse):
        i=key[1]
        amounts=np.zeros(len(self.joints))
        for _,k in done:amounts[k]=1
        amounts[i]=np.radians(angle)/self.joints[i]["theta"]
        pts,poses=self._pose(amounts)
        start,basis,length,a=poses[i]
        mid=start+chord(length/2,a/2)@basis
        local=(pts-mid)@(rotation(a/2)@basis).T
        if reverse:local[:,:2]*=-1
        bottom=outer_bend_bottom((length/a if a else 0)+self.t/2,a/2,opening/2)
        local[:,2]+=bottom+self.t/2
        return local,bottom+self.t
