"""Diagnostic du développé de deux ailes orthogonales à fond commun."""
import numpy as np
from manifold3d import CrossSection, triangulate
from step_import import EPS, radius_pairs, triangulate as mesh_step


def _highlight(section,t):
    rings=section.to_polygons()
    xy=np.vstack(rings)
    faces=triangulate(rings)
    return (np.vstack([np.column_stack((xy,np.full(len(xy),z))) for z in (.03,-t-.03)]),
            np.vstack([faces,faces[:,::-1]+len(xy)]))


class Development:
    """Conserver les deux peaux et faire varier la courbure à longueur neutre fixe."""
    def __init__(self,xy,depth,tri,pairs,k,orientation):
        self.points=np.column_stack((xy,-depth))
        self.faces=tri if orientation>0 else tri[:,::-1]
        self.t=pairs[0][2]
        self.k=k
        self.wings=[]
        for i,(_,r,t) in enumerate(pairs):
            distance=np.hypot(xy[:,i],np.maximum(0,r+t-depth))
            skin=(abs(distance-r)<EPS)|(abs(distance-r-t)<EPS)
            wall=(depth>=r+t-EPS)&(distance>=r-EPS)&(distance<=r+t+EPS)
            ids=np.flatnonzero((xy[:,i]>EPS)&(skin|wall))
            x=xy[ids,i]
            v=np.maximum(0,r+t-depth[ids])
            fraction=np.arctan2(x,v)*2/np.pi
            offset=np.hypot(x,v)-r-k*t
            tail=np.maximum(0,depth[ids]-r-t)
            self.wings.append((ids,fraction,offset,tail,(r+k*t)*np.pi/2))

    def frame(self,progress):
        points=self.points.copy()
        for i,(ids,f,offset,tail,length) in enumerate(self.wings):
            a=(1-progress)*np.pi/2*f
            chord=length*f*np.sinc(a/(2*np.pi))
            points[ids,i]=chord*np.cos(a/2)+offset*np.sin(a)+tail*np.cos(a)
            points[ids,2]=-(1-self.k)*self.t-chord*np.sin(a/2)+offset*np.cos(a)-tail*np.sin(a)
        return points


def preview(geometry,k=.44):
    pairs=radius_pairs(geometry[1])
    if len(pairs)!=2:return
    (a,r,t),(b,s,u)=pairs
    if abs(a.axis@b.axis)>EPS or abs(t-u)>EPS:return
    common=[n for n in a.radial if any(np.linalg.norm(n-v)<EPS for v in b.radial)]
    if len(common)!=1:return
    n=common[0]
    if abs((a.center-b.center)@n+r-s)>EPS:return
    axes=np.array([next(v for v in c.radial if abs(v@n)<EPS) for c in (a,b)])
    if abs(axes[0]@axes[1])>EPS:return
    # Les deux tangences extérieures servent d'origine dans le plan du fond.
    p,tri=mesh_step(*geometry,np.eye(3))
    # mesh_step recentre X. Retrouver la translation à partir des nœuds OCCT.
    from step_import import BRep_Tool,TopLoc_Location,xyz
    loc=TopLoc_Location()
    mesh=BRep_Tool.Triangulation_s(geometry[1][0],loc)
    p+=xyz(mesh.Node(1).Transformed(loc.Transformation()))-p[0]
    xy=np.column_stack([(p-c.center)@v for (c,_,_),v in zip(pairs,axes)])
    depth=r+t-(p-a.center)@n

    def region(points,mask):
        triangles=points[tri[mask[tri].all(1)]]
        if not len(triangles):return CrossSection()
        reverse=np.linalg.det(triangles[:,1:]-triangles[:,:1])<0
        triangles[reverse]=triangles[reverse,::-1]
        return CrossSection(list(np.round(triangles,6)))

    base=region(xy,abs(depth)<EPS)
    if base.is_empty():return
    wings=[]
    for i,(_,ri,_) in enumerate(pairs):
        x=xy[:,i]
        outer=ri+t
        arc=(ri+k*t)*np.pi/2
        flat=xy.copy()
        flat[:,i]=arc+depth-outer
        wall=region(flat,(abs(x-outer)<EPS)&(depth>=outer-EPS))
        if wall.is_empty():return
        flat[:,i]=arc*np.arctan2(x,outer-depth)*2/np.pi
        curve=region(flat,(x>=-EPS)&(depth<=outer+EPS)&(abs(np.hypot(x,outer-depth)-outer)<EPS))
        if curve.is_empty():return
        wings.append(wall+curve)
    overlap=(wings[0]^wings[1])+(base^(wings[0]+wings[1]))
    body=Development(xy,depth,tri,pairs,k,np.cross(*axes)@n)
    if np.intersect1d(body.wings[0][0],body.wings[1][0]).size:return
    if np.max(abs(body.frame(0)-body.points))>EPS or np.ptp(body.frame(1)[:,2])>t+EPS:return
    if overlap.area()>.001:
        return body,_highlight(overlap,t),overlap.area()
    return body,None,0.
