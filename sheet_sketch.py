"""Tracé d'un profil en coordonnées écran, converti en cotes extérieures."""
import math
import numpy as np
from PySide6.QtCore import QPointF,Qt
from PySide6.QtGui import QColor,QPen,QPolygonF
from dimension_math import dimension_value
from cad_dims import dimension,angle_dim,entry_fields
from formed_profile import BlankDesign


def distance(a,b):
    return math.hypot(a.x()-b.x(),a.y()-b.y())


def profile(points,scale,k):
    xy=np.array([(p.x(),-p.y()) for p in points])
    vectors=np.diff(xy,axis=0)
    lengths=np.linalg.norm(vectors,axis=1)
    if min(lengths)<.1:raise ValueError("Points confondus")
    reverse=vectors[k,0]<0
    if reverse:
        vectors=-vectors[::-1]
        lengths=lengths[::-1]
        k=len(lengths)-1-k
    headings=np.degrees(np.arctan2(vectors[:,1],vectors[:,0]))
    turns=(np.diff(headings)+180)%360-180
    lengths=np.round(lengths/scale,2)
    if np.any(np.abs(turns)<.05):raise ValueError("Segment aligné · prolonger le trait")
    edges=[list(zip(lengths[:k][::-1],turns[:k][::-1].round(2))),
           list(zip(lengths[k+1:],turns[k:].round(2)))]
    ordered=points[::-1] if reverse else points
    return lengths[k],edges,(ordered[k]+ordered[k+1])/2,float(headings[k]),reverse


class Sketch:
    def __init__(self,owner):
        self.owner=owner
        self.points=[]
        self.first=False
        self.scale=2.
        self.error=""
        self.history=[]
        self.original=owner.design
        self.original_side=owner.side.currentIndex()
        dim=self.original_side//2
        self.fields=["",""]
        self.active=0
        self.flip=int(owner.direction[dim]<0)
        self.waiting=True
        self.base_index=len(self.original.edges[dim*2+self.flip])
        chains=[]
        for end in (0,1):
            sign=2*end-1
            chain=[QPointF(sign*self.original.base[dim]/2,0)]
            angle=0
            for length,turn in self.original.edges[dim*2+(end^self.flip)]:
                angle+=math.radians(turn)
                chain.append(chain[-1]+QPointF(sign*length*math.cos(angle),-length*math.sin(angle)))
            chains.append(chain)
        points=chains[0][::-1]+chains[1]
        rect=QPolygonF(points).boundingRect()
        self.scale=min((owner.section.width()-145)/max(1,rect.width()),(owner.section.height()-130)/max(1,rect.height()),4)
        self.points=[QPointF(owner.section.rect().center())+(q-rect.center())*self.scale for q in points]
        self.first=self.original_side%2==self.flip
    def undo(self):
        if not self.history:return
        previous,self.first=self.history.pop()
        if self.first:self.base_index-=len(self.points)-len(previous)
        self.points=previous
        if len(self.points)>1:
            d,_,_,rev=self.calculate(self.points)
            self.owner.apply_profile(d,int(self.first==rev)^self.flip)
        else:
            self.owner.apply_profile(self.original,self.original_side%2)
        self.owner.section.update()

    def hit(self,pos):
        if self.points and pos is not None:
            for i in [0,-1]:
                if distance(pos,self.points[i])<=10:return i
        return None

    def default_point(self):
        return self.points[0 if self.first else -1]+(QPointF(70,0) if len(self.points)==1 else QPointF(0,-70))

    def constrain(self,pos):
        pts=self.points[::-1] if self.first else self.points
        start=pts[-1]
        delta=pos-start
        angle=math.atan2(-delta.y(),delta.x())
        if abs(delta.x())<7 and abs(delta.y())>=7:angle=math.copysign(math.pi/2,-delta.y())
        elif abs(delta.y())<7:angle=math.pi if delta.x()<0 else 0
        if self.fields[1]:
            value=dimension_value(self.fields[1])
            if len(pts)==1:
                angle=math.radians(value)
            else:
                if not 0<value<180:raise ValueError("Angle intérieur entre 0 et 180°")
                u=pts[-2]-start
                base=math.atan2(-u.y(),u.x())
                angle=base+math.copysign(math.radians(value),math.sin(angle-base))
        length=dimension_value(self.fields[0])*self.scale if self.fields[0] else distance(start,pos)
        if not 0<length<=100000*self.scale:raise ValueError("Longueur à vérifier")
        return start+QPointF(math.cos(angle),-math.sin(angle))*length

    def candidate(self,pos):
        pts=self.points[::-1] if self.first else self.points[:]
        if pts:
            v=pos-pts[-1]
            if any(self.fields):pos=self.constrain(pos)
            elif abs(v.x())<7:pos.setX(pts[-1].x())
            elif abs(v.y())<7:pos.setY(pts[-1].y())
            if len(pts)>=2:
                u=pts[-1]-pts[-2]
                v=pos-pts[-1]
                if abs(u.x()*v.y()-u.y()*v.x())<.01 and QPointF.dotProduct(u,v)>0:
                    pts.pop()
        pts.append(pos)
        return pts[::-1] if self.first else pts

    def calculate(self,pts):
        o=self.owner
        dim=o.side.currentIndex()//2
        index=self.base_index+(len(pts)-len(self.points) if self.first else 0)
        length,edges,mid,angle,reverse=profile(pts,self.scale,index)
        d=o.design
        base=d.base.copy()
        base[dim]=length
        sides=d.edges[:]
        sides[2*dim:2*dim+2]=edges[::-1] if self.flip else edges
        return BlankDesign(base,sides,d.t,d.material,d.v,trims=d.trims),mid,angle,reverse

    def click(self,pos):
        if self.waiting:
            self.first=distance(pos,self.points[0])<distance(pos,self.points[-1])
            self.waiting=False
            return
        hit=self.hit(pos)
        if hit is not None and not any(self.fields):
            self.first=hit==0
            self.error=""
            return
        try:trial=self.candidate(QPointF(pos))
        except ValueError as exc:
            self.error=str(exc)
            return
        self.error=""
        if len(trial)>1:
            try:
                d,_,_,rev=self.calculate(trial)
            except ValueError as exc:
                self.error=str(exc)
                return
            self.owner.apply_profile(d,int(self.first==rev)^self.flip)
        self.history.append((self.points,self.first))
        if self.first:self.base_index+=len(trial)-len(self.points)
        self.points=trial
        self.fields=["",""]
        self.active=0

    def paint(self,p,pos):
        p.setPen(QColor("#c1d9e8"))
        p.drawText(14,22,"POLYLIGNE   ·   "+("Premier point" if not self.points else "Point suivant ou extrémité   ·   Clic droit pour terminer"))
        if self.waiting:
            if pos is not None:self.first=distance(pos,self.points[0])<distance(pos,self.points[-1])
            pos=None
        hit=self.hit(pos)
        preview=pos is not None and hit is None and bool(self.points)
        if any(self.fields) and self.points:
            pos=pos or self.default_point()
            preview=True
        try:pts=self.candidate(QPointF(pos)) if preview else self.points
        except ValueError:pts=self.points
        warning=self.error
        attachments={}
        offsets={}
        if len(pts)>1:
            try:
                d,mid,angle,reverse=self.calculate(pts)
                self.owner.queue_views(design=d if preview else None)
                dim=self.owner.side.currentIndex()//2
                segments=[]
                for end in (0,1):
                    q=d.branch(dim*2+(end^self.flip)).copy()
                    q[:,:,0]=(2*end-1)*(q[:,:,0]+d.half[dim,end^self.flip])
                    segments.append(q)
                sec=np.vstack([segments[0][::-1],segments[1]])
                p.save()
                p.translate(mid)
                p.rotate(-angle)
                k=len(d.edges[dim*2+self.flip])
                transform=p.worldTransform()
                for end in (0,1):
                    sign=2*end-1
                    def project(q):
                        return transform.map(QPointF(sign*(q[0]+d.half[dim,end^self.flip])*self.scale,-q[1]*self.scale))
                    for j,(a,b) in enumerate(d.dimension_segments(dim*2+(end^self.flip))):
                        idx=k+sign*(j+1)
                        if reverse:idx=len(pts)-2-idx
                        pair=(project(a),project(b))
                        backwards=bool(reverse)==bool(end)
                        attachments[idx]=pair[::-1] if backwards else pair
                        turn=d.edges[dim*2+(end^self.flip)][j][1]
                        offsets[idx]=sign*32*(1 if turn>0 else -1)*(-1 if backwards else 1)
                p.setPen(QPen(QColor("#c3e6f4"),1))
                p.setBrush(QColor("#54798d"))
                p.drawPolygon(QPolygonF([QPointF(x*self.scale,-z*self.scale) for x,z in np.vstack((sec[:,0],sec[::-1,1]))]))
                p.restore()
            except ValueError as exc:
                warning=str(exc)
                self.owner.queue_views()
            p.setPen(QPen(QColor("#ffc266" if preview else "#e2f6ff"),1.4,Qt.PenStyle.DashLine if preview else Qt.PenStyle.SolidLine))
            p.drawPolyline(QPolygonF(pts))
            for i,(a,b) in enumerate(zip(pts,pts[1:])):
                v=b-a
                offset=32 if abs(v.x())>=abs(v.y()) and v.x()>0 else -32
                if abs(v.x())<abs(v.y()):
                    offset=32 if (a.x()<self.owner.section.width()/2)==(v.y()>0) else -32
                dimension(p,*attachments.get(i,(a,b)),f"{round(distance(a,b)/self.scale,2):g}".replace(".",","),offsets.get(i,offset),along=b-a,active=preview and self.active==0 and i==(0 if self.first else len(pts)-2))
            for i,(a,b,c) in enumerate(zip(pts,pts[1:],pts[2:])):
                angle_dim(p,a,b,c,active=preview and self.active==1 and i==(0 if self.first else len(pts)-3))
        if self.points:
            for i in [0,-1]:
                color=QColor("#ffc266" if (i==0)==self.first else "#53dcca")
                p.setPen(QPen(color,2))
                p.setBrush(QColor("#0c1721"))
                p.drawEllipse(self.points[i],8 if hit==i else 5,8 if hit==i else 5)
        if self.waiting:
            p.drawText(14,44,"Cliquer près du bout à prolonger")
        elif self.points:
            a,b=[value.replace(".",",") or "…" for value in self.fields]
            label="Angle int." if len(self.points)>1 else "Direction"
            p.setPen(QColor("#ffce78"))
            entry_fields(p,14,self.owner.section.height()-10,[f"Longueur  {a} mm",f"{label}  {b}°"],self.active)
        if warning:
            p.setPen(QColor("#ffac69"))
            p.drawText(14,44,warning)
