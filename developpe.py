"""Encombrement du flan et opérations de la séquence affichée."""
import numpy as np
import json
import re
from pathlib import Path
from PySide6.QtWidgets import QComboBox
from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import QPainter,QPainterPath,QPen,QColor,QIcon,QPixmap,QTransform
from PySide6.QtWidgets import (QDialog,QWidget,QLabel,QHBoxLayout,QVBoxLayout,QTableWidget,
    QTableWidgetItem,QHeaderView,QDoubleSpinBox,QAbstractItemView)

COLORS={"X":"#39ddca","Y":"#c3a0ff"}


def dot(axis):
    pix=QPixmap(24,24)
    pix.fill(Qt.GlobalColor.transparent)
    p=QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor(COLORS.get(axis,"#ffc46b")))
    p.setPen(QPen(QColor("#182a40"),2))
    p.drawEllipse(2,2,20,20)
    p.end()
    return QIcon(pix)


def mm(n):
    return f"{n:,.2f}".replace(","," ").replace(".",",")


def outside_height(part,index):
    if hasattr(part,'seq'):return part.design.edges[index[0]][index[1]][0]
    if hasattr(part,"frames"):
        _,j,_,h,_,b=part.frames[index]
        extent=max(h*(part.points[part.groups[index],j]-b))
        return extent+part.inner_radius+part.thickness
    bend=part.bends[index]
    flange=(part.vertices[:,1]-bend.y)*bend.side>1e-5
    return part.vertices[flange,2].max()-bend.z+bend.inner_radius+bend.thickness


def outside_flat(part,k):
    if hasattr(part,'seq'):return np.ptp(part.points[:,:2],axis=0),part.design.note
    """Chaînes de cotes extérieures jusqu'aux intersections virtuelles à 90°."""
    def deduction(r,e):
        return 2*(r+e)-np.pi/2*(r+k*e)
    if hasattr(part,"frames"):
        x,y,_=np.ptp(part.points,axis=0)
        first,side,other,left,right=[outside_height(part,i) for i in range(5)]
        d=deduction(part.inner_radius,part.thickness)
        dims=(left+x+right-2*d,first+side+y+other-3*d)
        text=(f"Cotes extérieures finies en mm   ·   Déduction D = {d:.4f} mm par pli à 90°\n"
              f"X = {left:g} + {x:g} + {right:g} − 2D          Y = {first:g} + {side:g} + {y:g} + {other:g} − 3D")
    else:
        left,right=[outside_height(part,i) for i in range(2)]
        base=np.ptp(part.vertices[:,1])
        d=sum(deduction(b.inner_radius,b.thickness) for b in part.bends)
        dims=(part.width,left+base+right-d)
        text=f"Cotes extérieures finies en mm     Y = {left:g} + {base:g} + {right:g} − {d:.4f}"
    return dims,text.replace(".",",")


def flat_data(part,order,k=.5):
    if hasattr(part,'seq'):return part.points,part.tri,part.lines
    lines=[]
    if hasattr(part,"frames"):
        pts=part.shape([0]*len(order),flat_k=k)
        tris=part.tri
        for bend in order:
            axis,idx=part.bend_arc(bend)
            limits=pts[idx,:2].min(0),pts[idx,:2].max(0)
            a,b=limits
            a[1-axis]=b[1-axis]=(a[1-axis]+b[1-axis])/2
            lines.append(("XY"[axis],a,b))
    else:
        pts=part.shape_at([0,0],flat_k=k)
        tris=part.triangles
        for idx in order:
            bend=part.bends[idx]
            y=bend.y+bend.side*(bend.inner_radius+k*bend.thickness)*np.pi/4
            lines.append(("X",np.array([pts[:,0].min(),y]),np.array([pts[:,0].max(),y])))
    return pts,tris,lines


def dimensions(points):
    x,y=np.ptp(points[:,:2],axis=0)
    return f"X  {mm(x)} mm     ×     Y  {mm(y)} mm"


class Blank(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(190)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.mark=None
        self.bubble=QLabel(self)
        self.bubble.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.bubble.setStyleSheet("background:#102334;color:white;border:1px solid #65dfd1;border-radius:6px;padding:6px;font:10pt 'Segoe UI'")
        self.bubble.hide()

    def geometry_for(self,pts,tris,lines):
        self.mark=None
        self.bubble.hide()
        self.lines=lines
        self.low=pts[:,:2].min(0)
        self.size=np.ptp(pts[:,:2],axis=0)
        self.outline=QPainterPath()
        # Bord libre de la peau à plat, perçages et encoches compris.
        top=tris[np.all(np.isclose(pts[tris,2],pts[:,2].max(),atol=1e-4),axis=1)]
        edges=np.concatenate([top[:,[0,1]],top[:,[1,2]],top[:,[2,0]]])
        unique,counts=np.unique(np.sort(edges,axis=1),axis=0,return_counts=True)
        self.edges=pts[unique[counts==1],:2]
        adj={}
        for i,j in unique[counts==1]:
            adj.setdefault(i,set()).add(j)
            adj.setdefault(j,set()).add(i)
        for start in adj:
            while adj[start]:
                here=start
                self.outline.moveTo(*pts[start,:2])
                while adj[here]:
                    nxt=adj[here].pop()
                    adj[nxt].remove(here)
                    self.outline.lineTo(*pts[nxt,:2])
                    here=nxt
                    if here==start:
                        break
        self.update()

    def drawing_transform(self):
        scale=min((self.width()-66)/self.size[0],(self.height()-60)/self.size[1])
        tr=QTransform()
        tr.translate(self.width()/2,self.height()/2)
        tr.scale(scale,-scale)
        tr.translate(*(-self.low-self.size/2))
        return tr

    def limits(self,point,dim):
        # Intersections de la droite de mesure avec les contours réels.
        a,b=self.edges[:,0],self.edges[:,1]
        k=1-dim
        delta=b[:,k]-a[:,k]
        u=np.divide(point[k]-a[:,k],delta,out=np.full(len(a),np.inf),where=abs(delta)>1e-9)
        valid=(u>=-1e-9)&(u<=1+1e-9)
        hits=a[valid,dim]+u[valid]*(b[valid,dim]-a[valid,dim])
        along=(abs(delta)<=1e-9)&(abs(point[k]-a[:,k])<1e-8)
        hits=np.r_[hits,self.edges[along,:,dim].ravel()]
        # Seuls les deux bords extrêmes comptent, même à travers une découpe.
        if len(hits):
            return hits.min(),hits.max()

    def mousePressEvent(self,event):
        self.mark=None
        self.bubble.hide()
        self.update()
        if event.button()!=Qt.MouseButton.LeftButton:return
        tr=self.drawing_transform()
        click=tr.inverted()[0].map(event.position())
        point=np.array([click.x(),click.y()])
        spans=[self.limits(point,d) for d in (0,1)]
        if any(span is None or not span[0]<=point[d]<=span[1] for d,span in enumerate(spans)):
            return
        self.mark=point
        self.spans=spans
        rows=[f"{axis}   {mm(hi-lo)} mm" for axis,(lo,hi) in zip("XY",spans)]
        self.bubble.setTextFormat(Qt.TextFormat.PlainText)
        self.bubble.setText("\n".join(rows))
        self.bubble.adjustSize()
        self.place_bubble()
        self.bubble.show()

    def place_bubble(self):
        tr=self.drawing_transform()
        pos=tr.map(QPointF(*self.mark))
        w,h=self.bubble.width(),self.bubble.height()
        x,y=pos.x(),pos.y()
        x=x+14 if x+14+w<=self.width() else x-w-14
        y=y+14 if y+14+h<=self.height() else y-h-14
        self.bubble.move(max(0,min(round(x),self.width()-w)),max(0,min(round(y),self.height()-h)))

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if self.mark is not None:self.place_bubble()

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(),QColor("#0d1926"))
        p.setTransform(self.drawing_transform())
        p.fillPath(self.outline,QColor("#43596e"))
        p.setPen(QPen(QColor("#cddbe7"),0))
        p.drawPath(self.outline)
        for i,(axis,a,b) in enumerate(self.lines,1):
            pen=QPen(QColor(COLORS.get(axis,"#ffc46b")),2,Qt.PenStyle.DashLine)
            pen.setCosmetic(True)
            p.setPen(pen)
            p.drawLine(QPointF(*a),QPointF(*b))
            pos=p.transform().map(QPointF(*((a+b)/2)))
            p.save()
            p.resetTransform()
            if axis=="X":
                pos.setX(16)
            elif axis=="Y":
                pos.setY(14)
            p.drawText(pos+QPointF(-5,5),str(i))
            p.restore()
        if self.mark is not None:
            tr=p.transform()
            p.resetTransform()
            center=tr.map(QPointF(*self.mark))
            p.setPen(QPen(QColor("#ffce78"),1.5))
            font=p.font()
            font.setBold(True)
            font.setPixelSize(15)
            p.setFont(font)
            bounds=tr.mapRect(self.outline.boundingRect())
            for d,span in enumerate(self.spans):
                for v in span:
                    q=self.mark.copy()
                    q[d]=v
                    end=tr.map(QPointF(*q))
                    tick=QPointF(0,5) if d==0 else QPointF(5,0)
                    p.drawLine(center,end)
                    p.drawLine(end-tick,end+tick)
                # Garder le repère hors de la tôle, même au droit d'un biais.
                label=(QPointF(bounds.right()+15,end.y()) if d==0
                       else QPointF(end.x(),bounds.top()-15))
                p.save()
                p.setPen(QPen(QColor("#ffce78"),1,Qt.PenStyle.DotLine))
                p.drawLine(end,label-QPointF(9,0) if d==0 else label+QPointF(0,9))
                p.setPen(QColor("#ffce78"))
                p.drawText(QRectF(label.x()-9,label.y()-10,18,20),Qt.AlignmentFlag.AlignCenter,"XY"[d])
                p.restore()
            p.setBrush(QColor("#ffce78"))
            p.setPen(QPen(QColor("#142231"),1))
            p.drawEllipse(center,4,4)
        p.end()


def table90(thickness,material):
    family=material.split()[0].lower()
    from bend_rule import TABLE as path
    if not path.exists():
        return
    rows=json.loads(path.read_text(encoding="utf-8-sig"))
    for key,row in rows.items():
        match=re.match(r"(acier|inox|aluminium)\s+([\d.]+)mm",key.lower())
        if not match or abs(float(match[2])-thickness)>.001 or 90 not in row["angles"]:
            continue
        if family in ("acier","inox","aluminium") and match[1]!=family:
            continue
        loss=round(100-row["developes"][row["angles"].index(90)],6)
        yield match[1].capitalize(),row["poincon"][0],row["matrice_V"][0],loss


class Analysis(QDialog):
    def __init__(self,parent,part,order,moves=None,stations=None):
        super().__init__(parent)
        self.resize(990,760)
        self.setWindowTitle("Développé et manutention")
        self.setStyleSheet("QWidget{background:#142231;color:#e3eff7;font:11pt 'Segoe UI'} QHeaderView::section,QDoubleSpinBox{background:#30475a;padding:5px} QTableWidget{gridline-color:#30475a}")
        root=QVBoxLayout(self)
        head=QHBoxLayout()
        root.addLayout(head)
        self.dims=QLabel()
        self.dims.setStyleSheet("font:bold 14pt 'Segoe UI'")
        head.addWidget(self.dims,1)
        caption=QLabel("Facteur K estimé")
        head.addWidget(caption)
        self.k=QDoubleSpinBox()
        self.k.setRange(0,1)
        self.k.setSingleStep(.01)
        self.k.setValue(.50)
        head.addWidget(self.k)
        self.rule=QComboBox()
        self.rule.addItem("Facteur K manuel")
        m01=hasattr(part,"frames")
        if m01:
            self.rule.addItem("Exemple théorique · K 0,44",(.44,""))
            for family,punch,die,loss in table90(part.thickness,parent.quote.material.currentText()):
                # Reproduire la déduction mesurée sur le tracé au rayon nominal.
                r,e=part.inner_radius,part.thickness
                k=((2*(r+e)-loss)*2/np.pi-r)/e
                self.rule.addItem(f"FlattenPlate · {family} {e:g} mm · {punch} / {die} · perte {mm(loss)} mm à 90°",(k,die))
            self.rule.setCurrentIndex(1)
        self.rule.addItem(getattr(parent,"radius_note","") or "Rayons STEP · K 0,50",(part.flat_k,""))
        self.rule.setCurrentIndex(self.rule.count()-1)
        self.rule.setVisible(not hasattr(part,'seq'))
        root.addWidget(self.rule)
        warning=QLabel()
        warning.setStyleSheet("color:#ffcb78")
        root.addWidget(warning)
        self.blank=Blank()
        root.addWidget(self.blank,1)
        self.outside=QLabel()
        root.addWidget(self.outside)
        def recalc():
            rule=self.rule.currentData()
            k,die=rule or (self.k.value(),"")
            self.k.setVisible(not rule)
            caption.setText(f"K équivalent au R nominal ≈ {k:.3f}".replace(".",",") if die else "" if rule else "Facteur K estimé")
            warning.setVisible(bool(die))
            warning.setText(f"Comparaison sur les 5 plis · montage 3D {parent.punch_ref} / V{parent.opening} inchangé. "+
                ("V24 · bord mini LVD 19 mm > retours de 15 mm." if die=="V24" else "Rayon obtenu à vérifier."))
            data=flat_data(part,order,k)
            (x,y),text=outside_flat(part,k)
            if not np.allclose((x,y),np.ptp(data[0][:,:2],axis=0),atol=.01,rtol=0):
                text+="\nÉcart avec l’enveloppe du maillage à contrôler."
            self.dims.setText(f"X  {mm(x)} mm     ×     Y  {mm(y)} mm")
            self.blank.geometry_for(*data)
            self.outside.setText(text)
        self.k.valueChanged.connect(recalc)
        self.rule.currentIndexChanged.connect(recalc)
        recalc()
        root.addWidget(QLabel("Axes du flan   ·   <font color='#39ddca'>● X</font>   ·   <font color='#c3a0ff'>● Y</font>      Clic sur la tôle pour mesurer · Clic droit pour effacer"))
        grid=QTableWidget(len(order),6 if moves else 4)
        graph=getattr(getattr(part,"seq",None),"graph",None)
        grid.setHorizontalHeaderLabels(["Pli","Axe","Longueur du pli","Angle intérieur" if graph else "Hauteur ext.","Poste","Après le pli"][:grid.columnCount()])
        grid.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        grid.verticalHeader().hide()
        grid.setMinimumHeight(36+30*min(8,len(order)))
        grid.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        for i,(axis,a,b) in enumerate(self.blank.lines):
            detail=mm(part.targets[i])+"°" if graph else mm(outside_height(part,order[i]))+" mm"
            fields=[str(i+1),axis,mm(np.linalg.norm(b-a))+" mm",detail]
            if moves:
                fields.append(str(stations[i])+" mm")
                fields.append(f"Rotation {np.degrees(moves[i].angle):+.0f}°" if i<len(moves) and moves[i].angle else ("Translation" if i<len(moves) else "Fin du cycle"))
            for j,text in enumerate(fields):
                cell=QTableWidgetItem(text)
                if j==1:
                    cell.setIcon(dot(axis))
                grid.setItem(i,j,cell)
        root.addWidget(grid)
        if moves:
            changes=sum(a!=b for a,b in zip(stations,stations[1:]))
            for i,(_,a,b) in enumerate(self.blank.lines):
                over=np.linalg.norm(b-a)-stations[i]
                if over>.01:
                    note=QLabel(f"Pli {i+1} · Dépassement à vérifier   {mm(over/2)} mm par extrémité si centré.")
                    note.setStyleSheet("color:#ffcb78")
                    root.addWidget(note)
            root.addWidget(QLabel(f"{len(order)} plis   ·   {len(moves)} reprises dont {sum(m.angle!=0 for m in moves)} rotations, dont {changes} changement de poste   ·   Montage fixe"))
        root.addWidget(QLabel("Encombrement théorique. Les comparaisons manuelles de K ne modifient pas la simulation 3D."))
        root.addWidget(QLabel("Reprises entre plis uniquement. Chargement, déchargement et temps opérateur exclus."))
