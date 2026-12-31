"""Lignes de contact entre triangles non adjacents du modèle édité."""
import numpy as np
from vtkmodules.vtkCommonCore import reference
from vtkmodules.vtkFiltersGeneral import vtkIntersectionPolyDataFilter


def contact_lines(points,faces):
    if not len(faces):return np.empty((0,2,3))
    triangles=points[faces]
    lo=triangles.min(axis=1)
    hi=triangles.max(axis=1)
    # Regrouper les triangles voisins du maillage avant le test exact.
    block=8
    starts=np.arange(0,len(faces),block)
    low=np.minimum.reduceat(lo,starts)
    high=np.maximum.reduceat(hi,starts)
    hits=[]
    coplanar=reference(0)
    # Borner les tableaux temporaires, même en présence de nombreux perçages.
    batch=max(1,262144//max(1,len(starts)))
    for first in range(0,len(starts),batch):
        part=slice(first,first+batch)
        left,right=np.where(np.triu(np.logical_and.reduce([
            (low[part,k,None]<=high[:,k]) & (high[part,k,None]>=low[:,k])
            for k in range(3)]),k=first))
        for index in range(0,len(left),2048):
            i=left[index:index+2048]+first
            j=right[index:index+2048]
            offsets=np.arange(block)
            a=(starts[i,None]+offsets).repeat(block,axis=1).ravel()
            b=np.tile(starts[j,None]+offsets,(1,block)).ravel()
            keep=(a<b)&(b<len(faces))
            a,b=a[keep],b[keep]
            for k in range(3):
                keep=(lo[a,k]<=hi[b,k]) & (hi[a,k]>=lo[b,k])
                a,b=a[keep],b[keep]
            separate=~np.any(faces[a,:,None]==faces[b,None,:],axis=(1,2))
            for i,j in zip(a[separate],b[separate]):
                p,q=[0.]*3,[0.]*3
                if vtkIntersectionPolyDataFilter.TriangleTriangleIntersection(
                        *triangles[i],*triangles[j],coplanar,p,q,[0.,0.],1e-8):
                    if not coplanar.get() and sum((x-y)**2 for x,y in zip(p,q))>1.e-12:
                        hits.append((p,q))
    return np.asarray(hits).reshape(-1,2,3)

class ContactOverlay:
    """Surimpression non sélectionnable dans l'éditeur de tôle."""
    def __init__(self,view):
        from vtkmodules.vtkRenderingCore import vtkActor,vtkPolyDataMapper
        self.view=view
        self.press=vtkActor()
        mapper=vtkPolyDataMapper()
        mapper.SetResolveCoincidentTopologyToPolygonOffset()
        mapper.SetRelativeCoincidentTopologyPolygonOffsetParameters(-4,-4)
        self.press.SetMapper(mapper)
        self.press.GetProperty().SetColor(1,.01,.01)
        self.press.GetProperty().LightingOff()
        self.press.PickableOff()
        self.press.VisibilityOff()
        self.reference=None
        view.canvas.renderer.AddActor(self.press)
        self.actor=vtkActor()
        mapper=vtkPolyDataMapper()
        mapper.SetResolveCoincidentTopologyToPolygonOffset()
        mapper.SetRelativeCoincidentTopologyLineOffsetParameters(-5,-5)
        self.actor.SetMapper(mapper)
        self.actor.PickableOff()
        prop=self.actor.GetProperty()
        prop.LightingOff()
        prop.SetColor(1,.03,.02)
        prop.SetLineWidth(5)
        self.actor.VisibilityOff()
        view.canvas.renderer.AddActor(self.actor)

    def set_press(self,mesh,patches):
        from scene import triangle_mesh
        self.reference=None
        self.press.VisibilityOff()
        if patches:
            pts=np.asarray(patches).reshape(-1,3)
            self.press.GetMapper().SetInputData(triangle_mesh(pts,np.arange(len(pts)).reshape(-1,3)))
            self.reference=mesh
            self.refresh(mesh)
        self.view.canvas.GetRenderWindow().Render()

    def refresh(self,mesh):
        from vtkmodules.vtkCommonCore import vtkPoints
        from vtkmodules.vtkCommonDataModel import vtkCellArray,vtkPolyData
        self.actor.VisibilityOff()
        self.press.VisibilityOff()
        unfold=getattr(self.view,"unfold",None)
        if unfold and (unfold.flat or unfold.timer.isActive()):return
        if self.reference is not None and all(np.array_equal(a,b) for a,b in zip(mesh,self.reference)):
            self.press.SetPosition(*self.view.actor.GetPosition())
            self.press.VisibilityOn()
        segments=contact_lines(*mesh)
        if not len(segments):return
        points=vtkPoints()
        lines=vtkCellArray()
        for p,q in segments:
            lines.InsertNextCell(2)
            lines.InsertCellPoint(points.InsertNextPoint(*p))
            lines.InsertCellPoint(points.InsertNextPoint(*q))
        data=vtkPolyData()
        data.SetPoints(points)
        data.SetLines(lines)
        self.actor.GetMapper().SetInputData(data)
        self.actor.SetPosition(*self.view.actor.GetPosition())
        self.actor.VisibilityOn()

def _narrow_groups(lo,hi,left,right):
    """Écarter les triangles hors de la boîte du groupe opposé, dans les deux sens."""
    for _ in range(4):
        if not len(left):break
        low=lo[left].min(0)
        high=hi[left].max(0)
        keep=(lo[right,0]<=high[0])&(hi[right,0]>=low[0])
        for k in (1,2):
            keep&=(lo[right,k]<=high[k])&(hi[right,k]>=low[k])
        left,right=right[keep],left
    return left,right


def _overlap_xy(triangles,a,b):
    """Axe séparateur en projection XY pour les triangles longs autour des trous."""
    keep=np.ones(len(a),bool)
    for f,g in ((a,b),(b,a)):
        v0,v1,v2=triangles[f[keep]].transpose(1,0,2)
        other=triangles[g[keep]]
        dx,dy,_=(v1-v0).T
        tol=1.e-6*(abs(dx)+abs(dy))
        side=dx[:,None]*(other[:,:,1]-v0[:,1,None])-dy[:,None]*(other[:,:,0]-v0[:,0,None])
        end=dx*(v2[:,1]-v0[:,1])-dy*(v2[:,0]-v0[:,0])
        above=(side>(np.maximum(end,0)+tol)[:,None]).all(1)
        below=(side<(np.minimum(end,0)-tol)[:,None]).all(1)
        keep[keep]=~(above|below)
    return keep


class FoldContacts:
    """Comparer la partie mobile du pli aux faces fixes et aux autres retours."""
    def __init__(self,seq):
        self.seq=seq
        self.faces=seq.faces
        self.groups={}
        self.events={}

    def scan(self,trial,i):
        # Vérifier aussi la cote nominale, même si elle tombe entre deux images.
        target=180-trial.targets[i]
        for t in (*range(25,70,5),84,70,78,81,83):
            a,_=trial.bend_phase(i,t)
            hits=self.detect(i,trial.pose(i,a)[0])
            if hits:
                self.record(i,200*i+t,hits,a>target+1.e-6)
                break

    def record(self,i,pos,hits,overbend):
        if i in self.events and (overbend or not self.events[i][1]):return False
        ids=np.unique([(a,b) for a,b,_,_ in hits])
        self.events[i]=(pos,overbend,ids)
        return True

    def partitions(self,i):
        if i not in self.groups:
            side,k=self.seq.order[i]
            if getattr(self.seq,"graph",None):
                labels=np.asarray(self.seq.graph.labels[k],dtype=np.int8)
            elif getattr(self.seq,"wings",None):
                labels=self.seq.wings.labels[side]
                if getattr(self.seq,"paired",False) and side==0:
                    labels=np.maximum(labels,self.seq.wings.labels[1])
            else:
                ids=np.asarray(self.seq.groups[side]).reshape(-1,4)[33*k:]
                labels=np.zeros(len(self.seq.base),dtype=np.int8)
                labels[ids[:31]]=1
                labels[ids[31:]]=2
                if self.seq.anchors is not None:
                    source,weights=self.seq.anchors
                    labels=np.where(abs(weights)>1e-8,labels[source],0).max(1)
            tags=labels[self.faces]
            fixed=np.flatnonzero(tags.max(1)==0)
            moving=np.flatnonzero(tags.min(1)==2)
            arc=np.flatnonzero((tags.max(1)>0)&(tags.min(1)<2))
            self.groups[i]=(fixed,moving,arc)
        return self.groups[i]

    def detect(self,i,points):
        fixed,moving,arc=self.partitions(i)
        triangles=points[self.faces]
        a,b,c=triangles.transpose(1,0,2)
        lo=np.minimum(np.minimum(a,b),c)
        hi=np.maximum(np.maximum(a,b),c)
        hits=[]
        coplanar=reference(0)
        # Une paire de faces solidaires ne peut pas créer un nouveau contact.
        for left,right in ((moving,fixed),(arc,fixed),(arc,moving)):
            if len(self.faces)>3000:
                left,right=_narrow_groups(lo,hi,left,right)
            if not len(left) or not len(right):continue
            block=1 if len(left)*len(right)<=4_000_000 else 12
            def boxes(indices):
                if block==1:return lo[indices],hi[indices]
                starts=np.arange(0,len(indices),block)
                return np.minimum.reduceat(lo[indices],starts),np.maximum.reduceat(hi[indices],starts)
            low,high=boxes(left)
            low2,high2=boxes(right)
            for start in range(0,len(low),128):
                sl=slice(start,start+128)
                mask=(low[sl,2,None]<=high2[:,2])&(high[sl,2,None]>=low2[:,2])
                for k in (0,1):
                    mask&=(low[sl,k,None]<=high2[:,k])&(high[sl,k,None]>=low2[:,k])
                u,v=np.where(mask)
                count=8192 if block==1 else 512
                for off in range(0,len(u),count):
                    batch=slice(off,off+count)
                    if block==1:
                        a=left[u[batch]+start]
                        b=right[v[batch]]
                    else:
                        a=(block*(u[batch,None]+start)+np.arange(block)).repeat(block,axis=1).ravel()
                        b=np.tile(block*v[batch,None]+np.arange(block),(1,block)).ravel()
                        ok=(a<len(left))&(b<len(right))
                        a,b=left[a[ok]],right[b[ok]]
                        for k in (2,1,0):
                            ok=(lo[a,k]<=hi[b,k])&(hi[a,k]>=lo[b,k])
                            a,b=a[ok],b[ok]
                    if len(a)>32:
                        keep=_overlap_xy(triangles,a,b)
                        a,b=a[keep],b[keep]
                    ok=~np.any(self.faces[a,:,None]==self.faces[b,None,:],axis=(1,2))
                    for f,g in zip(a[ok],b[ok]):
                        p,q=[0.]*3,[0.]*3
                        if vtkIntersectionPolyDataFilter.TriangleTriangleIntersection(
                                *triangles[f],*triangles[g],coplanar,p,q,[0.,0.],1e-8):
                            if not coplanar.get() and sum((x-y)**2 for x,y in zip(p,q))>1.e-12:
                                hits.append((f,g,p,q))
        return hits
