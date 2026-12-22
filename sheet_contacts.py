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
            ids=np.asarray(self.seq.groups[side]).reshape(-1,4)[33*k:]
            labels=np.zeros(len(self.seq.base),dtype=np.int8)
            labels[ids[:31]]=1
            labels[ids[31:]]=2
            if self.seq.anchors is not None:
                source,weights=self.seq.anchors
                labels=np.where(abs(weights)>1e-8,labels[source],0).max(1)
            if getattr(self.seq,"wings",None):labels=self.seq.wings.labels[side]
            if getattr(self.seq,"paired",False) and side==0:
                labels=np.maximum(labels,self.seq.wings.labels[1])
            tags=labels[self.faces]
            fixed=np.flatnonzero(tags.max(1)==0)
            moving=np.flatnonzero(tags.min(1)==2)
            arc=np.flatnonzero((tags.max(1)>0)&(tags.min(1)<2))
            self.groups[i]=(fixed,moving,arc)
        return self.groups[i]

    def detect(self,i,points):
        fixed,moving,arc=self.partitions(i)
        triangles=points[self.faces]
        lo=triangles.min(1)
        hi=triangles.max(1)
        block=12
        hits=[]
        coplanar=reference(0)
        # Une paire de faces solidaires ne peut pas créer un nouveau contact.
        for left,right in ((moving,fixed),(arc,fixed),(arc,moving)):
            if not len(left) or not len(right):continue
            def boxes(indices):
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
                for off in range(0,len(u),512):
                    batch=slice(off,off+512)
                    a=(block*(u[batch,None]+start)+np.arange(block)).repeat(block,axis=1).ravel()
                    b=np.tile(block*v[batch,None]+np.arange(block),(1,block)).ravel()
                    ok=(a<len(left))&(b<len(right))
                    a,b=left[a[ok]],right[b[ok]]
                    for k in (2,1,0):
                        ok=(lo[a,k]<=hi[b,k])&(hi[a,k]>=lo[b,k])
                        a,b=a[ok],b[ok]
                    ok=~np.any(self.faces[a,:,None]==self.faces[b,None,:],axis=(1,2))
                    for f,g in zip(a[ok],b[ok]):
                        p,q=[0.]*3,[0.]*3
                        if vtkIntersectionPolyDataFilter.TriangleTriangleIntersection(
                                *triangles[f],*triangles[g],coplanar,p,q,[0.,0.],1e-8):
                            if not coplanar.get() and sum((x-y)**2 for x,y in zip(p,q))>1.e-12:
                                hits.append((f,g,p,q))
        return hits
