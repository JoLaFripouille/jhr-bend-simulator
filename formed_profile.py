"""Tôle à plis parallèles cotée sur tangentes extérieures pour les plis fermés."""
from dataclasses import dataclass
from math import sin, cos, tan, radians, pi
import numpy as np
from geometry import outer_bend_bottom


@dataclass(frozen=True)
class Fold:
    turn: float
    inner_radius: float
    thickness: float
    allowance: float

    @property
    def setback(self):
        return outside_setback(self.inner_radius+self.thickness,self.turn)


def outside_setback(radius,turn):
    """En deçà de 90° intérieurs, la limite de la cote est le sommet de l'arc."""
    return radius if abs(turn)>=90 else radius*tan(radians(abs(turn)/2))


class FormedProfile:
    def __init__(self,name,width,thickness,material,radius,lengths,turns,k=.44,loss=None):
        self.name,self.width,self.material=name,width,material
        self.lengths=tuple(lengths)
        self.thickness=thickness
        self.flat_k=k
        if not (width>0 and thickness>0 and radius>0 and len(lengths)==len(turns)+1):
            raise ValueError("Dimensions à vérifier.")
        folds=[]
        self.straights=np.array(lengths,float)
        for i,angle in enumerate(turns):
            if not 0<abs(angle)<180:
                raise ValueError(f"Pli {i+1} · angle nul ou fermé.")
            allowance=(radius+k*thickness)*radians(abs(angle))
            if loss is not None and loss[i] is not None:
                allowance=2*outside_setback(radius+thickness,angle)-loss[i]
            if allowance<=0:
                raise ValueError("Déduction incompatible avec ce rayon.")
            fold=Fold(angle,radius,thickness,allowance)
            self.straights[i:i+2]-=fold.setback
            folds.append(fold)
        self.bends=tuple(folds)
        if min(self.straights)<.001:
            raise ValueError(f"Face {self.straights.argmin()+1} trop courte pour les rayons.")
        self.flat_length=sum(self.straights)+sum(b.allowance for b in folds)
        self.vertices,self.triangles=self.mesh(turns)[:2]

    def _long_section(self, angles):
        """Même discrétisation pour les longues séquences, sans boucle par sommet."""
        turn=np.radians(angles)
        heading=np.r_[0.,np.cumsum(turn)]
        half=self.thickness/2
        arc=np.array([b.allowance*(1-a/b.turn)+a/b.turn*abs(radians(b.turn))*(b.inner_radius+half)
                      for a,b in zip(angles,self.bends)])
        def unit(a):
            return np.stack((np.cos(a),np.sin(a)),axis=-1)
        chord=(arc*np.sinc(turn/(2*pi)))[:,None]*unit(heading[:-1]+turn/2)
        step=self.straights[:,None]*unit(heading)
        step[1:]+=chord
        ends=np.cumsum(step,axis=0)
        f=np.arange(33)/32
        h=turn[:,None]*f
        points=ends[:-1,None,:]+(arc[:,None]*f*np.sinc(h/(2*pi)))[:,:,None]*unit(heading[:-1,None]+h/2)
        directions=heading[:-1,None]+h
        centers=np.vstack(([0.,0.],points.reshape(-1,2),ends[-1]))
        normal=half*unit(np.r_[0.,directions.ravel(),heading[-1]]+pi/2)
        return np.stack((centers+normal,centers-normal),axis=1),list(zip(points[:,16],directions[:,16]))

    def section(self,angles):
        if len(self.bends)>5:
            return self._long_section(angles)
        # Chaque arc garde deux peaux séparées de l'épaisseur nominale.
        p=np.zeros(2)
        heading=0.
        half=self.thickness/2
        samples=[]
        axes=[]
        def direction(a):
            return np.array([cos(a),sin(a)])
        def station(pos,a):
            n=half*direction(a+pi/2)
            samples.append([pos+n,pos-n])
        station(p,heading)
        for i,length in enumerate(self.straights):
            p=p+length*direction(heading)
            station(p,heading)
            if i>=len(self.bends):
                break
            fold=self.bends[i]
            turn=radians(angles[i])
            ratio=angles[i]/fold.turn
            arc=fold.allowance*(1-ratio)+ratio*radians(abs(fold.turn))*(fold.inner_radius+half)
            for n in range(1,33):
                f=n/32
                h=turn*f
                q=p+arc*f*np.sinc(h/(2*pi))*direction(heading+h/2)
                station(q,heading+h)
                if n==16:
                    axes.append((q,heading+h))
            p=q
            heading+=turn
        return np.array(samples),axes

    def mesh(self,angles):
        sec,axes=self.section(angles)
        size=len(sec)
        points=np.array([[x,y,z] for x in (-self.width/2,self.width/2) for pair in sec for y,z in pair])
        triangles=[]
        def quad(a,b,c,d):
            triangles.extend(((a,b,c),(a,c,d)))
        half=2*size
        for a in range(0,half-2,2):
            b=a+half
            quad(a,a+1,a+3,a+2)
            quad(b,b+2,b+3,b+1)
            quad(a,a+2,b+2,b)
            quad(a+1,b+1,b+3,a+3)
        quad(0,half,half+1,1)
        quad(half-2,half-1,2*half-1,2*half-2)
        return points,np.asarray(triangles),axes


def cubic(x,y,values):
    """Spline cubique not-a-knot, comme CubicSpline par défaut dans Dev FlattenPlate."""
    sort=np.argsort(x)
    x,y=np.asarray(x,float)[sort],np.asarray(y,float)[sort]
    h=np.diff(x)
    n=len(x)
    if n<4 or np.any(h<=0):
        raise ValueError("Abaque à vérifier")
    A=np.zeros((n,n))
    b=np.zeros(n)
    A[0,:3]=[-h[1],h[0]+h[1],-h[0]]
    A[-1,-3:]=[-h[-1],h[-1]+h[-2],-h[-2]]
    for i in range(1,n-1):
        hl,hr=h[i-1:i+1]
        A[i,i-1:i+2]=[hl,2*(hl+hr),hr]
        b[i]=6*((y[i+1]-y[i])/hr-(y[i]-y[i-1])/hl)
    m=np.linalg.solve(A,b)
    v=np.asarray(values,float)
    if np.any((v<x[0])|(v>x[-1])):
        raise ValueError(f"Angle hors table ({x[0]:g}° à {x[-1]:g}°)")
    i=np.clip(np.searchsorted(x,v)-1,0,n-2)
    a=(x[i+1]-v)/h[i]
    c=1-a
    return a*y[i]+c*y[i+1]+((a**3-a)*m[i]+(c**3-c)*m[i+1])*h[i]**2/6


def machine_row(material,t,v):
    import json,re
    from bend_rule import TABLE
    if not TABLE.exists():
        return None
    for name,row in json.loads(TABLE.read_text("utf-8-sig")).items():
        match=re.match(r"(acier|inox|aluminium)\s+([\d.]+)mm",name.lower())
        if match and match[1]==material.split()[0].lower() and abs(t-float(match[2]))<.001 and row["matrice_V"][0].upper()==f"V{v:g}":
            return row


class BlankDesign:
    """Fond et quatre successions de plis partant des bords vers l’extérieur."""

    def bend_order(self):
        if self.step_mesh and self.step_mesh.get("graph"):
            return [(0,i) for i in self.step_mesh["order"]]
        from croquage import groups
        # Pour un U, former les retours avant les deux demi-arcs, puis fermer au centre.
        arcs = [g for g in groups(self) if abs(g.turn) >= 179.999]
        passes = {(g.side, i) for g in arcs for i in range(g.start, g.end+1)}
        order = [(side, i) for side, edge in enumerate(self.edges)
                 for i in reversed(range(len(edge))) if (side, i) not in passes]
        for g in arcs:
            mid = g.end - g.count//2
            order.extend((g.side, i) for i in range(g.end, mid, -1))
            order.extend((g.side, i) for i in range(g.start, mid+1))
        return order

    def __init__(self,base,edges,t,material,v,nose=1.,trims=None,step_mesh=None,preferred_punch=None,trial_k=None):
        if trial_k is not None and (type(trial_k) not in (int,float) or not 0<=trial_k<=1):
            raise ValueError("Facteur K d’essai invalide")
        self.trial_k=trial_k
        self.step_mesh=step_mesh
        self.preferred_punch=preferred_punch
        self.trims=dict(trims or {})
        if not all(np.isfinite(v) for v in self.trims.values()):raise ValueError('Décalage invalide')
        from bend_rule import RATIO,development_radius as estimated_radius,uncalibrated_inox,simulation_delta
        self.base=np.array(base,float)
        self.t,self.v,self.material=t,v,material
        self.edges=edges
        if step_mesh and step_mesh.get("graph"):
            from types import SimpleNamespace
            joints=step_mesh["graph"]
            self.r=estimated_radius(material,v,nose,t)
            if self.r is None:self.r=max(nose,t)
            self.n=len(joints)
            self.half=np.repeat((self.base/2)[:,None],2,axis=1)
            self.flat=self.base.copy()
            k=.44 if trial_k is None else trial_k
            bends=[Fold(float(np.degrees(j["theta"])),self.r,t,(self.r+k*t)*j["theta"]) for j in joints]
            self.profiles=[SimpleNamespace(bends=bends),None,None,None]
            self.sim_offsets=[simulation_delta(material,v,nose,t,b.turn) for b in bends]
            self.note=f"Rayons estimés · développé estimé K {k:g} · hors étalonnage outil"
            if any(self.sim_offsets):self.note+=" · forme SDL 304/316 à 90° · développé conservé"
            if estimated_radius(material,v,nose,t) is None:self.note="Aperçu seul · hypothèse Ri = max(épaisseur, nez) · "+self.note
            return
        unknown=uncalibrated_inox(material)
        self.r=estimated_radius(material,v,nose,t)
        if unknown:
            source=(step_mesh or {}).get("radius")
            if self.r is None:self.r=max(nose,t)
        elif self.r is None:
            self.r=max(nose,round(v*.16,4))
        row=machine_row(material,t,v) if trial_k is None and not unknown else None
        self.note=("Dev Flatten · "+row["poincon"][0]+" · pertes interpolées" if row else "Sans table · K 0,44 estimé")
        if trial_k is not None:
            self.note=f"Essai · K {trial_k} · hors table atelier".replace(".",",")
        if unknown:
            origin="inox générique AMADA" if estimated_radius(material,v,nose,t) is not None else "supposé · aperçu uniquement"
            self.note+=f" · rayon {origin} {self.r:g} mm · sans abaque {material}"
        elif material not in RATIO:
            self.note+=" · rayon indicatif 16 % du V"
        self.profiles=[]
        self.half=np.repeat((self.base/2)[:,None],2,axis=1)
        self.flat=self.base.copy()
        for side,items in enumerate(edges):
            if not items:
                self.profiles.append(None)
                continue
            lengths,turns=zip(*items)
            losses=None
            if row:
                angles=row["angles"]
                openings=180-np.abs(turns)
                inside=(openings>=min(angles))&(openings<=max(angles))
                losses=[None]*len(turns)
                if inside.any():
                    values=cubic(angles,100-np.array(row["developes"]),openings[inside])
                    for j,value in zip(np.flatnonzero(inside),values):
                        losses[j]=value
                if not inside.all():
                    self.note="Dev Flatten si angle couvert · hors plage K 0,44 estimé"
            p=FormedProfile("",1.,t,material,self.r,[self.base[side//2],*lengths],turns,loss=losses,
                            **({"k":trial_k} if trial_k is not None else {}))
            self.profiles.append(p)
            self.half[side//2,side%2]-=p.bends[0].setback
            self.flat[side//2]+=p.flat_length-self.base[side//2]
        if self.half.sum(axis=1).min()<=.001:
            raise ValueError("Fond trop court pour les deux rayons.")
        self.n=sum(map(len,edges))

    def dimension_segments(self,side):
        """Points d'attache des cotes dans le plan de coupe, depuis la tangence du fond."""
        profile=self.profiles[side]
        if profile is None:return
        section=self.branch(side)
        heading=0.
        for i,fold in enumerate(profile.bends):
            heading+=radians(fold.turn)
            direction=np.array([cos(heading),sin(heading)])
            normal=np.array([-direction[1],direction[0]])
            start=section[33*i+32].mean(axis=0)
            end=section[33*i+33].mean(axis=0)
            if abs(fold.turn)>90:
                start+=np.sign(fold.turn)*(self.r+self.t/2)*normal
            start-=fold.setback*direction
            if i+1<len(profile.bends):
                following=profile.bends[i+1]
                if abs(following.turn)>90:
                    end+=np.sign(following.turn)*(self.r+self.t/2)*normal
                end+=following.setback*direction
            yield start,end

    def branch(self,side,progress=1):
        p=self.profiles[side]
        if p is None:
            return np.array([[[0,self.t/2],[0,-self.t/2]]])
        sec=p.section([b.turn*progress for b in p.bends])[0][1:]
        sec[:,:,0]-=p.straights[0]
        return sec

    def _corner_offsets(self,side,neighbor,gap):
        """Même tracé des rives à plat et au pliage. Jeu diagonal entre peaux intérieures."""
        section=self.branch(side)
        edge=section[1:,:,0].min(axis=1)
        if not len(edge):
            return edge
        fold=self.profiles[side].bends[0]
        # Laisser le développé des deux ailes disjoint, même sur une ouverture faible.
        extension=min(edge[31],fold.allowance*.999)-gap/np.sqrt(2)
        offsets=np.minimum(edge-gap/np.sqrt(2),extension)
        offsets[:32]=np.linspace(0,extension,33)[1:]
        # Une aile opposée laisse le chant libre si les retours ne se rejoignent pas.
        if fold.turn*self.edges[neighbor][0][1]<0 and len(offsets)>33:
            sign=np.sign(fold.turn)
            opposite=sign*self.branch(neighbor)[:,:,1]
            lip=sign*section[33:,:,1]
            if lip.min()>opposite.max()+gap:
                offsets[32:]=extension
        # Retour intérieur contre un flanc droit ou un retour extérieur.
        # Le jeu se mesure ici perpendiculairement à la paroi voisine.
        other=self.edges[neighbor]
        if (len(self.edges[side])==2 and abs(fold.turn)==90
                and self.edges[side][1][1]==fold.turn and other[0][1]==fold.turn
                and (len(other)==1 or (len(other)==2 and other[1][1]==-fold.turn))):
            sign=np.sign(fold.turn)
            adjacent=self.branch(neighbor)
            clearance=extension
            if (sign*section[33:,:,1]).min()<=(sign*adjacent[:,:,1]).max()+gap:
                clearance=min(extension,adjacent[32,:,0].min()-gap)
            offsets[33:]=clearance
            offsets[32:36]=np.linspace(extension,clearance,4)
        return offsets

    def shift_center(self):
        return np.array([(self.trims.get(f"root/{i+1}",0)-self.trims.get(f"root/{i}",0))/2 for i in (0,2)]+[0.])

    def end_shift(self,side,i,j):
        return self.trims.get(f"{side}/{i}/{j}",0)-self.trims.get(f"root/{2*(1-side//2)+j}",0)

    def mesh(self,progress=1,*,gap=None):
        if not 0<=progress<=1 or (gap is not None and (not np.isfinite(gap) or gap<0)):
            raise ValueError("Jeu ou avancement de pliage non valide.")
        points,tri=[],[]
        def vertex(xyz):
            points.append(xyz)
            return len(points)-1
        def quad(a,b,c,d):
            tri.extend(((a,b,c),(a,c,d)))
        corners={(x,y):[vertex(((2*x-1)*self.half[0,x],(2*y-1)*self.half[1,y],z)) for z in (self.t/2,-self.t/2)]
                 for x in range(2) for y in range(2)}
        for skin in (0,1):
            quad(*(corners[c][skin] for c in ((0,0),(1,0),(1,1),(0,1))))
        groups=[[] for _ in range(4)]
        for side in range(4):
            dim,end=divmod(side,2)
            prev=[corners[(j,end) if dim else (end,j)] for j in (0,1)]
            section=self.branch(side,progress)[1:]
            offsets=np.zeros((len(section),2))
            if gap is not None and len(section):
                for j in (0,1):
                    if self.edges[2*(1-dim)+j]:
                        offsets[:,j]=self._corner_offsets(side,2*(1-dim)+j,gap)
            if len(section):
                for i in range(len(self.edges[side])):
                    for j in (0,1):
                        offsets[33*i:33*i+33,j]+=self.end_shift(side,i,j)
                if np.any(self.half[1-dim].sum()+offsets.sum(axis=1)<.001):
                    raise ValueError("Jeu ou retour trop grand pour la largeur de l’aile.")
            for sample,extra in zip(section,offsets):
                pair=[]
                for j in (0,1):
                    along=(2*j-1)*(self.half[1-dim,j]+extra[j])
                    ids=[]
                    for u,z in sample:
                        pos=(2*end-1)*(self.half[dim,end]+u)
                        ids.append(vertex((along,pos,z) if dim else (pos,along,z)))
                    pair.append(ids)
                    quad(*prev[j],*reversed(ids))
                for k in (0,1):
                    quad(prev[0][k],prev[1][k],pair[1][k],pair[0][k])
                prev=pair
                groups[side].extend(pair[0]+pair[1])
            quad(*prev[0],*reversed(prev[1]))
        return np.array(points,float),np.array(tri),groups
