"""U avec une patte transversale extérieure à l'extrémité de chaque aile."""
import numpy as np
from step_import import radius_pairs,triangulate,EPS


def orders(seq):
    """Les extrémités avant leurs supports, puis comparer les sens de fermeture."""
    from itertools import permutations
    leaves=[key for key in seq.order if key[0]<2]
    parents=[key for key in seq.order if key[0]>=2]
    for first in permutations(leaves):
        for last in permutations(parents):
            order=list(first+last)
            for reverse in (set(),{last[-1]}):
                yield order,reverse


def identify(geometry):
    pairs=radius_pairs(geometry[1])
    if len(pairs)!=4:return
    _,r,t=pairs[0]
    if any(abs(ri-r)>EPS or abs(ti-t)>EPS for _,ri,ti in pairs):return
    outer=r+t
    for c,_,_ in pairs:
        for normal in c.radial:
            roots=[b for b,_,_ in pairs if any(np.linalg.norm(v-normal)<EPS for v in b.radial)]
            if len(roots)!=2 or abs(roots[0].axis@roots[1].axis)<1-EPS:continue
            tabs=[b for b,_,_ in pairs if abs(b.axis@normal)>1-EPS]
            if len(tabs)!=2:continue
            common=[v for v in tabs[0].radial if any(np.linalg.norm(v-u)<EPS for u in tabs[1].radial)]
            if len(common)!=1:continue
            x,z=-common[0],-normal
            if abs(x@c.axis)<1-EPS:continue
            if abs(x@(tabs[0].center-tabs[1].center))>EPS:continue
            basis=np.array([x,np.cross(z,x),z])
            p,faces=triangulate(*geometry,basis)
            center=(roots[0].center+roots[1].center)/2
            half=abs(basis[1]@(roots[1].center-center))
            p[:,1:]-=(basis@center)[1:]
            p[:,2]+=outer-t/2
            web=p[np.abs(p[:,2])<=t/2+EPS,0]
            if not len(web):continue
            p[:,0]-=(web.min()+web.max())/2
            tangent=-p[:,0].min()-outer
            if half<=0 or tangent<=0:continue
            widths=[]; lengths=[]
            for sign in (-1,1):
                wing=p[sign*p[:,1]>=half-EPS]
                widths.append(wing[:,2].max()+t/2)
                lengths.append((wing[:,1]*sign).max()-half-t)
            if any(abs(abs(basis[1]@(b.center-center))-half-t-outer)>EPS for b in tabs):continue
            # Les pattes sont les feuilles de l'arbre. Les deux plis du fond suivent.
            raw=dict(points=p.tolist(),faces=faces.tolist(),radius=r,t=t,wing_tabs=True,
                     tangent=tangent,half=half,span=np.ptp(web))
            raw["aligned"]=all(abs(x@(b.center-center)+tangent)<EPS for b in tabs)
            if min(widths+lengths)<=outer or not np.isfinite(p).all():continue
            return dict(base=[np.ptp(web),2*(half+outer)],t=t,edges=[[[round(float(v),6),-90 if j<2 else 90]]
                        for j,v in enumerate(lengths+widths)],step_mesh=raw,material="À renseigner",
                        machine="Par défaut · 3 050 mm",v=8*t,cuts=[],tangent=True)


def arc(fold,degree,f,h):
    a=np.radians(degree)
    length=fold.allowance+(np.pi/2*(fold.inner_radius+fold.thickness/2)-fold.allowance)*degree/90
    s=a*f
    chord=length*f*np.sinc(s/(2*np.pi))
    return chord*np.cos(s/2)-h*np.sin(s),chord*np.sin(s/2)+h*np.cos(s)


class Wings:
    def __init__(self,d):
        raw=d.step_mesh
        self.d=d
        self.p=np.asarray(raw["points"])
        self.t=d.t
        self.r=raw["radius"]
        self.half=raw["half"]
        self.x0=raw["tangent"]
        self.dx=d.r-self.r
        self.spans=[]
        self.labels=[]
        x,y,z=self.p.T
        for side in range(4):
            sign=2*(side%2)-1
            shoulder=sign*y-self.half
            if side<2:
                mask=(shoulder>=-EPS)&(x<=-self.x0+EPS)
                along=z[mask]+self.t/2
                lo,hi=along.min(),along.max()
                fold=d.profiles[2+side].bends[0]
                offset=self.half-self.dx+fold.allowance
                self.spans.append(sorted([sign*offset,sign*(offset+hi-lo-self.dx)]))
                self.labels.append(np.where(mask&(x<-self.x0-EPS),np.where(shoulder>=self.t+self.r+self.t-EPS,2,1),0))
            else:
                self.spans.append([-raw["span"]/2,raw["span"]/2])
                self.labels.append(np.where(shoulder>EPS,np.where(z>=self.r+self.t/2-EPS,2,1),0))

    def frame(self,amounts):
        out=self.p.copy()
        x,y,z=self.p.T
        h=self.t/2
        m=self.r+h
        for j,sign in enumerate((-1,1)):
            u=sign*y-self.half
            root=self.d.profiles[j+2].bends[0]
            a=90*amounts[j+2][0]
            curved=(u>=-EPS)&(z<m-EPS)
            f=np.arctan2(np.maximum(0,u[curved]),m-z[curved])/(np.pi/2)
            height=m-np.hypot(u[curved],m-z[curved])
            if np.any(abs(height)>h+.001):raise ValueError("Surface du pli de fond non reconnue.")
            du,dz=arc(root,a,f,height)
            out[curved,1]=sign*(self.half-self.dx+du)
            out[curved,2]=dz
            mask=(u>=-EPS)&(z>=m-EPS)
            local=m-u[mask]
            xx=x[mask].copy()
            tab=xx<=-self.x0+EPS
            v=-xx[tab]-self.x0
            w=local[tab]+m
            f=np.arctan2(np.maximum(0,v),np.maximum(0,w))/(np.pi/2)
            th=np.minimum(0,w)
            th[w<-EPS]+=self.dx
            b=90*amounts[j][0]
            dx,dh=arc(self.d.profiles[j].bends[0],b,f,m-np.hypot(v,np.maximum(0,w)))
            xx[tab]=-self.x0+self.dx-dx+th*np.cos(np.radians(b))
            local[tab]=-dh+th*np.sin(np.radians(b))
            du,dz=arc(root,a,1,local)
            length=np.where(z[mask]>m+EPS,z[mask]-m-self.dx,0.)
            out[mask,0]=xx
            out[mask,1]=sign*(self.half-self.dx+du+length*np.cos(np.radians(a)))
            out[mask,2]=dz+length*np.sin(np.radians(a))
        return out
