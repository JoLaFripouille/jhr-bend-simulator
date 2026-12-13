"""Bac pédagogique à cinq plis, unités en millimètres."""
import numpy as np
from math import pi, sin, cos, radians
from geometry import outer_bend_bottom

ARC = 5.5*pi/2
X, Y, H = 1295., 72.5, 65.


def tray():
    """Relie les peaux intérieure et extérieure par quatre bandes cintrées."""
    points, triangles, groups = [], [], [[] for _ in range(5)]

    def vertex(xyz):
        points.append(xyz)
        return len(points)-1

    def quad(a,b,c,d):
        triangles.extend(((a,b,c),(a,c,d)))

    corners = {(x,y): [vertex((x,y,-r)) for r in (7,4)]
               for x in (-X,X) for y in (-Y,Y)}
    for skin in (0,1):
        quad(*(corners[x,y][skin] for x,y in ((-X,-Y),(X,-Y),(X,Y),(-X,Y))))

    for k,axis,sign in ((1,1,-1),(2,1,1),(3,0,-1),(4,0,1)):
        origin, half = (X,Y) if axis==0 else (Y,X)
        def xyz(edge,u,z):
            a,b=sign*(origin+u),edge*half
            return (a,b,z) if axis==0 else (b,a,z)
        prev=[corners[xyz(edge,0,0)[:2]] for edge in (-1,1)]

        def strip(profile,lip=False):
            nonlocal prev
            row=[[vertex(xyz(edge,*profile(r))) for r in (7,4)] for edge in (-1,1)]
            for j in (0,1):
                groups[k].extend(row[j])
                if lip:
                    groups[0].extend(row[j])
                quad(*prev[j],*reversed(row[j]))
                quad(prev[0][j],prev[1][j],row[1][j],row[0][j])
            prev=row

        for a in np.linspace(0,pi/2,19)[1:]:
            strip(lambda r:(r*sin(a),-r*cos(a)))
        height={1:H,2:8,3:73,4:73}[k]
        strip(lambda r:(r,height))
        if k==1:
            for a in np.linspace(0,pi/2,19)[1:]:
                strip(lambda r:(r*cos(a),H+r*sin(a)),True)
            strip(lambda r:(-8,H+r),True)
        quad(*prev[0],*reversed(prev[1]))
    return np.array(points,float),np.array(triangles),[np.array(ids) for ids in groups]


class M01:
    flat_k=.5
    def __init__(self):
        self.thickness=3.
        self.inner_radius=4.
        self.points,self.tri,self.groups=tray()
        self.frames=[(2,1,1,1,H,-Y),(1,2,-1,1,-Y,0),(1,2,1,1,Y,0),
                     (0,2,-1,1,-X,0),(0,2,1,1,X,0)]

    @classmethod
    def from_step(cls, solid, faces):
        """Bac à quatre bords relevés et un retour rentrant, cinq quarts de tour."""
        from step_import import BRepAdaptor_Surface, radius_pairs, triangulate
        def span(face):
            surface = BRepAdaptor_Surface(face, True)
            return surface.LastVParameter()-surface.FirstVParameter()
        pairs = radius_pairs([f for f in faces if span(f)>10])
        if len(pairs)!=5 or not all(np.allclose((r,t),(4,3)) for _,r,t in pairs):
            raise ValueError("Montage cinq plis prévu pour 3 mm et R4.")
        # Quatre normales extérieures communes au fond. Le retour fournit le sens transversal.
        bends = [c for c,_,_ in pairs]
        normals = np.array([n for c in bends for n in c.radial])
        shared = [n for n in normals if np.count_nonzero(normals@n > .999999)==4]
        if len(shared)!=4:
            raise ValueError("Fond non reconnu")
        up = -shared[0]
        lips = [c for c in bends if max(c.radial@up)>.999999]
        if len(lips)!=1:
            raise ValueError("Retour non reconnu")
        lip = lips[0]
        side = -min(lip.radial,key=lambda n:n@up)
        basis = np.array([np.cross(up,side),side,up])
        def wall(direction):
            matches = [c for c in bends if c is not lip and max(c.radial@direction)>.999999]
            if len(matches)!=1:
                raise ValueError("Bord non reconnu")
            return basis@matches[0].center
        left,right,front,back = map(wall,(-basis[0],basis[0],-side,side))
        x,y = (right[0]-left[0])/2,(back[1]-front[1])/2
        h = lip.center@up-front[2]
        if min(x,y,h)<=0 or not np.allclose([left[2],right[2],back[2]],front[2],atol=1e-4,rtol=0) or abs(lip.center@side-front[1])>1e-4:
            raise ValueError("Axes incompatibles")
        self = cls.__new__(cls)
        self.thickness,self.inner_radius = pairs[0][2],pairs[0][1]
        points,self.tri = triangulate(solid,faces,basis)
        points[:,1:] -= [(front[1]+back[1])/2,front[2]]
        self.points = points
        self.frames = [(2,1,1,1,h,-y),(1,2,-1,1,-y,0),(1,2,1,1,y,0),
                       (0,2,-1,1,-x,0),(0,2,1,1,x,0)]
        edges = [set() for _ in points]
        for face in self.tri:
            for i in face:
                edges[i].update(face)
        self.groups = []
        for k,(i,j,s,d,o,b) in enumerate(self.frames):
            u,v = s*(points[:,i]-o),d*(points[:,j]-b)
            mask = u>1e-4
            seeds = np.flatnonzero(mask & (v<0) & np.isclose(np.hypot(u,v),self.inner_radius+self.thickness))
            if not seeds.size:
                raise ValueError("Surface de pli absente")
            seen = set()
            todo = {seeds[0]}
            while todo:
                a = todo.pop()
                seen.add(a)
                todo.update(n for n in edges[a] if mask[n] and n not in seen)
            self.groups.append(np.array(sorted(seen)))
        self.groups[1] = np.union1d(self.groups[1],self.groups[0])
        if np.ptp(self.shape([0]*5)[:,2])>3.001:
            raise ValueError("Développé non plan")
        return self

    def bend_arc(self,k):
        """Longueur axiale de la surface extérieure cintrée, hors faces planes."""
        i,j,s,h,o,b=self.frames[k]
        u=s*(self.points[:,i]-o)
        v=h*(self.points[:,j]-b)
        arc=(u>1e-4)&(v<-1e-4)&np.isclose(np.hypot(u,v),self.inner_radius+self.thickness)
        return 3-i-j,arc

    def bend_length(self,k):
        axis,arc=self.bend_arc(k)
        return float(np.ptp(self.points[arc,axis]))

    def shape(self, angles, flat_k=.5):
        p = self.points.copy()
        mid=self.inner_radius+self.thickness/2
        neutral=self.inner_radius+self.thickness*flat_k
        for ids, (i,j,s,h,o,b), angle in zip(self.groups,self.frames,angles):
            if angle==90:
                continue
            u,v = s*(p[ids,i]-o), h*(p[ids,j]-b)
            phi = np.where(v<0,np.arctan2(u,-v),pi/2)
            ext = np.maximum(0,v)
            offset = np.where(v<0,np.hypot(u,v),u)-mid
            a = radians(angle)
            theta = phi*angle/90
            radius=neutral+(mid-neutral)*angle/90
            travel = radius*phi*np.sinc(theta/pi)
            rise = radius*phi*theta/2*np.sinc(theta/(2*pi))**2
            p[ids,i] = o+s*(travel+offset*np.sin(theta)+ext*cos(a))
            p[ids,j] = b+h*(rise-mid-offset*np.cos(theta)+ext*sin(a))
        return p

    def press(self, done, k, angle, opening=16):
        angles = [90 if n in done else 0 for n in range(5)]
        angles[k] = angle
        p = self.shape(angles,self.flat_k)
        mid=self.inner_radius+self.thickness/2
        neutral=self.inner_radius+self.thickness*self.flat_k
        arc=neutral*pi/2
        i,j,s,h,o,b = self.frames[k]
        if k==0 and 1 not in done:
            i,j,s,h,o,b = 1,2,-1,1,self.frames[1][4]-arc-(self.frames[0][4]-self.frames[1][5]),self.frames[1][5]
        a = radians(angle/2)
        r = neutral*(90/angle-1)+mid if angle else 0
        u = s*(p[:,i]-o)-(r*sin(a) if angle else arc/2)
        v = h*(p[:,j]-b)+mid-r*2*sin(a/2)**2
        bottom = outer_bend_bottom(r+1.5,a,opening/2)
        along = p[:,3-i-j]*(-1 if k in (0,1,4) else 1)
        return np.column_stack((along,u*cos(a)+v*sin(a),v*cos(a)-u*sin(a)+bottom+1.5)),bottom+3
