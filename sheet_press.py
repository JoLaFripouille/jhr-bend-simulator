"""Adaptateur entre le profil coté de l'éditeur et la presse."""
import numpy as np
from copy import copy, deepcopy
from math import cos, radians, sin
from croquage import groups
from sheet_playback import Sequence
from geometry import outer_bend_bottom
from handling import ease,center


class SheetPress:
    def __init__(self,design,cuts,corners,*,order=None,reversed_passes=None):
        self.cuts,self.corners=deepcopy((cuts,corners))
        self.seq=Sequence(design,cuts,corners,order=order)
        self.design=d=self.seq.design
        self.tri=self.seq.faces
        self.points=self.seq.frame(0)
        self.thickness=d.t
        self.inner_radius=d.r
        self.flat_k=.44
        self._prepare_order(reversed_passes)

    def pair_tabs(self,capacity,rows,punch,die):
        if not self.seq.wings or not self.design.step_mesh.get("aligned"):return False
        if self.order[:2]!=[(0,0),(1,0)] or self.targets[0]!=self.targets[1]:return False
        _,a,b=self.lines[0]
        _,c,d=self.lines[1]
        if abs(a[0]-c[0])>1e-5 or b[1]>=c[1]:return False
        span=int(np.ceil(max(d[1]-a[1],max(np.linalg.norm(q-p) for _,p,q in self.lines))))
        if span>capacity:return False
        for kind,ref in (("Poinçon",punch),("Matrice",die)):
            if rows and sum(n*max(q-held,0) for k,r,n,q,held in rows if (k,r)==(kind,ref))<span:return False
        self.seq.paired=True
        self.seq.order=self.order[:1]+self.order[2:]
        self._prepare_order(set())
        return True

    def reordered(self,order,reversed_passes):
        """Variante de présentation sans reconstruire ni redécouper la tôle."""
        part=copy(self)
        part.seq=self.seq.reordered(order)
        part._prepare_order(reversed_passes)
        return part

    def _prepare_order(self,reversed_passes):
        d=self.design
        self.order=self.seq.order
        self.lines=[]
        self.origins={}
        self.targets=[]
        # La pose de la fenêtre inverse X et Y. La première série (indices
        # décroissants) présente donc le bout libre à l'opérateur en la retournant.
        arcs=groups(d)
        if reversed_passes is None:
            reversed_passes={(g.side,i) for g in arcs
                             for i in range(g.end,g.end-g.count//2 if abs(g.turn)>=179.999 else g.start-1,-1)}
        self.reversed_passes=set(reversed_passes)
        if self.reversed_passes.difference(self.order):
            raise ValueError("Pli inversé inconnu dans cette séquence.")
        self.feeds=set()
        if self.seq.graph:
            for side,i in self.order:
                label,a,b=self.seq.graph.lines[i]
                self.lines.append((label,np.asarray(a,float),np.asarray(b,float)))
                self.targets.append(180-abs(d.profiles[side].bends[i].turn))
            return
        for g in arcs:
            for n,(first,second) in enumerate(zip(self.order,self.order[1:])):
                if (first[0]==second[0]==g.side and g.start<=first[1]<=g.end
                        and g.start<=second[1]<=g.end and abs(first[1]-second[1])==1
                        and (first in self.reversed_passes)==(second in self.reversed_passes)):
                    self.feeds.add(n)
        formed=set()
        stations=[np.asarray(ids).reshape(-1,2,2) for ids in self.seq.groups]
        for side,i in self.order:
            dim,end=divmod(side,2)
            profile=d.profiles[side]
            fold=profile.bends[i]
            self.targets.append(180-abs(fold.turn))
            start=d.half[dim,end]+sum(profile.straights[1:i+1])+sum(b.allowance for b in profile.bends[:i])
            ids=stations[side][33*i+15]
            lo,hi=np.sort(self.seq.base[ids][:,:,1-dim].mean(axis=1))
            if d.step_mesh and (d.n==1 or (d.n==3 and any(d.edges[:2]) and any(d.edges[2:]))):
                # Un retour partiel n’occupe pas toute la largeur du fond.
                mask=np.asarray(d.step_mesh["tags"])==2*side+i
                axial=np.asarray(d.step_mesh["points"])[mask,1-dim]
                if len(axial) and np.ptp(axial)>0:
                    lo,hi=axial.min(),axial.max()
                elif d.n==1:
                    raise ValueError("Longueur du pli unique non déterminée.")
            # Le développé reste la référence des lignes. En presse, le début
            # de l'arc actif suit les plis précédents, y compris après reprise.
            y,z,heading=d.half[dim,end],0.,0.
            for k,previous in enumerate(profile.bends[:i]):
                if (side,k) in formed:
                    turn=radians(previous.turn)
                    chord=2*(previous.inner_radius+d.t/2)*sin(abs(turn)/2)
                else:
                    turn,chord=0.,previous.allowance
                y+=chord*cos(heading+turn/2)
                z+=chord*sin(heading+turn/2)
                heading+=turn
                y+=profile.straights[k+1]*cos(heading)
                z+=profile.straights[k+1]*sin(heading)
            if self.seq.wings:
                lo,hi=self.seq.wings.spans[side]
                if self.seq.paired and side==0:hi=self.seq.wings.spans[1][1]
                if side<2:
                    y=start=self.seq.wings.x0-self.seq.wings.dx
                    end=0
            self.origins[side,i]=y,z,heading,(lo+hi)/2
            formed.add((side,i))
            line=np.zeros((2,2))
            line[:,dim]=(2*end-1)*(start+fold.allowance/2)
            line[:,1-dim]=lo,hi
            self.lines.append(("YX"[dim],*line))

    def press(self,done,key,angle,opening):
        if self.seq.graph:
            return self.seq.graph.press(done,key,angle,opening,key in self.reversed_passes)
        side,i=key
        d=self.design
        dim,end=divmod(side,2)
        start,height,heading,mid=self.origins[key]
        fold=d.profiles[side].bends[i]
        points=self.seq.frame(len(done),active=key,angle=angle)
        if self.seq.wings and side<2:end=0
        sign=2*end-1
        up=np.sign(fold.turn)
        a=np.radians(angle/2)
        arc=fold.allowance*(1-angle/abs(fold.turn))+2*a*(d.r+d.t/2)
        r=arc/(2*a) if a else 0
        y=sign*points[:,dim]-start
        z=points[:,2]-height
        u=y*cos(heading)+z*sin(heading)-arc/2*np.sinc(a/np.pi)
        v=up*(z*cos(heading)-y*sin(heading))-r*2*np.sin(a/2)**2
        x=(points[:,1-dim]-mid)*sign*up*(2*dim-1)
        bottom=outer_bend_bottom(r+d.t/2,a,opening/2)
        face=-1 if key in self.reversed_passes else 1
        return np.column_stack((face*x,face*(u*np.cos(a)+v*np.sin(a)),
                                v*np.cos(a)-u*np.sin(a)+bottom+d.t/2)),bottom+d.t


class Reposition:
    """Rotation rigide entre deux poses du même maillage, retournements compris."""
    def __init__(self,start,end,*,feed=False):
        self.origin=center(start)
        self.target=center(end)
        self.local=start-self.origin
        a=start-start.mean(0)
        b=end-end.mean(0)
        u,_,vt=np.linalg.svd(a.T@b)
        rot=u@vt
        if np.linalg.det(rot)<0:
            u[:,-1]*=-1
            rot=u@vt
        self.axis=np.linalg.eigh(rot+rot.T)[1][:,-1]
        x,y,z=self.axis
        self.cross=np.array([[0,z,-y],[-z,0,x],[y,-x,0]])
        self.angle=np.arctan2(np.sum(rot*self.cross)/2,(np.trace(rot)-1)/2)
        self.target=end.mean(0)-self.local.mean(0)@rot
        self.lift=0. if feed else max(20.,5.-start[:,2].min())
        self.clearance=0. if feed else max(180,np.linalg.norm(self.local,axis=1).max()+100)
        if not np.allclose(self.at(1),end,atol=.001):
            raise ValueError("Transfert non rigide entre deux plis.")

    def at(self,u):
        t=ease((u-.23)/.54)
        angle=self.angle*t
        rot=np.eye(3)+np.sin(angle)*self.cross+(1-np.cos(angle))*(self.cross@self.cross)
        offset=self.origin*(1-t)+self.target*t
        offset[1]+=(ease((u-.06)/.17)-ease((u-.77)/.17))*self.clearance
        offset[2]+=self.lift*(ease(u/.06)-ease((u-.94)/.06))
        return self.local@rot+offset
