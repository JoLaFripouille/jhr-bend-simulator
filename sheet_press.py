"""Adaptateur entre le profil coté de l'éditeur et la presse."""
import numpy as np
from sheet_playback import Sequence
from geometry import outer_bend_bottom
from handling import ease,center


class SheetPress:
    def __init__(self,design,cuts,corners):
        from copy import deepcopy
        self.cuts,self.corners=deepcopy((cuts,corners))
        self.seq=Sequence(design,cuts,corners)
        self.design=d=self.seq.design
        self.order=self.seq.order
        self.tri=self.seq.faces
        self.points=self.seq.frame(0)
        self.thickness=d.t
        self.inner_radius=d.r
        self.flat_k=.44
        self.lines=[]
        self.origins={}
        self.targets=[]
        for side,i in self.order:
            dim,end=divmod(side,2)
            profile=d.profiles[side]
            fold=profile.bends[i]
            self.targets.append(180-abs(fold.turn))
            start=d.half[dim,end]+sum(profile.straights[1:i+1])+sum(b.allowance for b in profile.bends[:i])
            ids=np.asarray(self.seq.groups[side]).reshape(-1,2,2)[33*i+15]
            lo,hi=np.sort(self.seq.base[ids][:,:,1-dim].mean(axis=1))
            self.origins[side,i]=start,(lo+hi)/2
            line=np.zeros((2,2))
            line[:,dim]=(2*end-1)*(start+fold.allowance/2)
            line[:,1-dim]=lo,hi
            self.lines.append(("YX"[dim],*line))

    def press(self,done,key,angle,opening):
        side,i=key
        d=self.design
        dim,end=divmod(side,2)
        start,mid=self.origins[key]
        fold=d.profiles[side].bends[i]
        points=self.seq.frame(len(done),active=key,angle=angle)
        sign=2*end-1
        up=np.sign(fold.turn)
        a=np.radians(angle/2)
        arc=fold.allowance*(1-angle/abs(fold.turn))+2*a*(d.r+d.t/2)
        r=arc/(2*a) if a else 0
        u=sign*points[:,dim]-start-arc/2*np.sinc(a/np.pi)
        v=up*points[:,2]-r*2*np.sin(a/2)**2
        x=(points[:,1-dim]-mid)*sign*up*(2*dim-1)
        bottom=outer_bend_bottom(r+d.t/2,a,opening/2)
        return np.column_stack((x,u*np.cos(a)+v*np.sin(a),
                                v*np.cos(a)-u*np.sin(a)+bottom+d.t/2)),bottom+d.t


class Reposition:
    """Rotation rigide entre deux poses du même maillage, retournements compris."""
    def __init__(self,start,end):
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
        self.lift=max(20.,5.-start[:,2].min())
        self.clearance=max(180,np.linalg.norm(self.local,axis=1).max()+100)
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
