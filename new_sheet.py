"""Création de tôles par coupes X et Y, depuis les cotes extérieures."""
import json
from pathlib import Path
import math
import numpy as np
from PySide6.QtCore import QTimer,QEvent,Qt,QPointF,QRectF,QSignalBlocker,QSaveFile,QIODevice
from PySide6.QtGui import QKeyEvent,QPainter,QPainterPath,QPen,QColor,QPolygonF
from PySide6.QtWidgets import (QApplication,QDialog,QWidget,QLabel,QMenu,QHBoxLayout,QVBoxLayout,QFormLayout,
    QPushButton,QComboBox,QSpinBox,QDoubleSpinBox,QTableWidget,QHeaderView,QSlider,
    QFileDialog,QMessageBox,QLineEdit,QSplitter,QDockWidget,QMainWindow)
from formed_profile import BlankDesign
from croquage import apply_croquage, groups, group_at, pass_count, remap_features
from sheet_sketch import Sketch,dimension,angle_dim
from temps_piece import MATERIALS
from profile_editor import STYLE

LABELS=["X− · Gauche","X+ · Droite","Y− · Avant","Y+ · Arrière"]
INK=["#46d8cb","#bba4ff"]


def number(x):
    return f"{x:.2f}".rstrip("0").rstrip(".").replace(".",",")


from dimension_math import dimension_value,CHARS
from PySide6.QtGui import QValidator


class DecimalField(QDoubleSpinBox):
    def textFromValue(self,value):
        if self.decimals()==6:
            return f"{value:.6f}".rstrip("0").rstrip(".").replace(".",self.locale().decimalPoint())
        return super().textFromValue(value)

    def validate(self,text,pos):
        raw=text.removesuffix(self.suffix()).strip()
        if len(raw)>64 or any(c not in CHARS+" " for c in raw):
            return QValidator.State.Invalid,text,pos
        try:value=dimension_value(raw)
        except ValueError:return QValidator.State.Intermediate,text,pos
        state=QValidator.State.Acceptable if self.minimum()<=value<=self.maximum() else QValidator.State.Intermediate
        return state,text,pos

    def valueFromText(self,text):
        try:return dimension_value(text.removesuffix(self.suffix()))
        except ValueError:return self.value()

    def keyPressEvent(self,event):
        if event.text() in (".",","):
            sep=self.locale().decimalPoint()
            event=QKeyEvent(event.type(),Qt.Key.Key_Comma if sep=="," else Qt.Key.Key_Period,event.modifiers(),sep)
        super().keyPressEvent(event)


def spin(value,low=.1,high=100000,suffix=" mm"):
    field=DecimalField()
    field.setRange(low,high)
    field.setSuffix(suffix)
    field.setValue(value)
    field.setKeyboardTracking(False)
    return field


def button(text,callback):
    b=QPushButton(text)
    b.setAutoDefault(False)
    b.clicked.connect(callback)
    return b


def ask_dimension(parent,title,label,current,low,high,decimals):
    dialog=QDialog(parent)
    dialog.setWindowTitle(title)
    layout=QFormLayout(dialog)
    field=spin(current,low,high,"")
    field.setDecimals(decimals)
    layout.addRow(label,field)
    field.setToolTip("Calcul possible · (50 + 30) / 2")
    ok=button("Valider",dialog.accept)
    field.lineEdit().textChanged.connect(lambda:ok.setEnabled(field.hasAcceptableInput()))
    ok.setDefault(True)
    layout.addRow(button("Annuler",dialog.reject),ok)
    field.setFocus()
    field.selectAll()
    accepted=dialog.exec()
    result=field.value()
    dialog.deleteLater()
    return result,accepted


def folded_plan(mesh):
    """Projeter les arêtes vives et les silhouettes suivant Z, en coordonnées pièce."""
    vertices,faces=mesh
    triangles=vertices[faces]
    normals=np.cross(triangles[:,1]-triangles[:,0],triangles[:,2]-triangles[:,0])
    normals/=np.maximum(np.linalg.norm(normals,axis=1,keepdims=True),1.e-14)
    # Chaque arête du solide fermé est portée par deux triangles.
    edges=np.sort(faces[:,[[0,1],[1,2],[2,0]]].reshape(-1,2),axis=1)
    pairs=np.lexsort((edges[:,1],edges[:,0])).reshape(-1,2)
    a,b=normals[pairs//3].transpose(1,0,2)
    sharp=(a*b).sum(1)<.99
    silhouette=(a[:,2]>1.e-8)!=(b[:,2]>1.e-8)
    lines=vertices[edges[pairs[sharp|silhouette,0]]]
    lines=lines[np.linalg.norm(lines[:,1,:2]-lines[:,0,:2],axis=1)>1.e-6]
    upper=triangles[normals[:,2]>1.e-8]
    fill=QPainterPath()
    fill.setFillRule(Qt.FillRule.WindingFill)
    for tri in upper:
        fill.moveTo(*tri[0,:2])
        fill.lineTo(*tri[1,:2])
        fill.lineTo(*tri[2,:2])
        fill.closeSubpath()
    visible,hidden=QPainterPath(),QPainterPath()
    # Pour chaque arête, découper les intervalles cachés par un triangle plus haut.
    low=upper[:,:,:2].min(1)
    high=upper[:,:,:2].max(1)
    for start in range(0,len(lines),96):
        batch=lines[start:start+96]
        left=batch[:,:,:2].min(1)
        right=batch[:,:,:2].max(1)
        i,j=np.where((left[:,0,None]<=high[:,0])&(right[:,0,None]>=low[:,0])
                    &(left[:,1,None]<=high[:,1])&(right[:,1,None]>=low[:,1]))
        tri=upper[j]
        ab=np.roll(tri,-1,axis=1)-tri
        area=ab[:,0,0]*ab[:,1,1]-ab[:,0,1]*ab[:,1,0]
        def limits(points):
            ac=points[:,None,:]-tri
            bary=(ab[:,:,0]*ac[:,:,1]-ab[:,:,1]*ac[:,:,0])/area[:,None]
            depth=(bary*tri[:,[2,0,1],2]).sum(1)-points[:,2]
            return np.column_stack((bary+1.e-9,depth-1.e-6))
        v=limits(batch[i,0])
        delta=limits(batch[i,1])-v
        cross=np.divide(-v,delta,out=np.zeros_like(v),where=delta!=0)
        lo=np.where(delta>0,cross,0.).max(1).clip(0,1)
        hi=np.where(delta<0,cross,1.).min(1).clip(0,1)
        valid=(hi>lo)&~((delta==0)&(v<0)).any(1)
        spans=[[] for _ in batch]
        for k,t,u in zip(i[valid],lo[valid],hi[valid]):
            spans[k].append((t,u))
        for (p,q),intervals in zip(batch,spans):
            def stroke(path,t,u):
                if u-t>1.e-7:
                    path.moveTo(*(p+(q-p)*t)[:2])
                    path.lineTo(*(p+(q-p)*u)[:2])
            last=0.
            begin=None
            for t,u in sorted(intervals):
                if begin is None or t>last+1.e-7:
                    if begin is not None:stroke(hidden,begin,last)
                    stroke(visible,last,t)
                    begin=t
                last=max(last,u)
            if begin is not None:stroke(hidden,begin,last)
            stroke(visible,last,1.)
    return vertices[:,:2].min(0),vertices[:,:2].max(0),fill,visible,hidden


class Drawing(QWidget):
    def __init__(self,owner,top):
        super().__init__()
        self.owner,self.top=owner,top
        self.setMouseTracking(True)
        self.setMinimumSize(320,200)
        self.setCursor(Qt.CursorShape.PointingHandCursor if top else Qt.CursorShape.CrossCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.eye=None
        self.line_hit=QRectF()
        self.picking=False
        self.arms=[]
        self.folds=[]
        self.targets=[]
        self.start=None
        self.inputs=['','']
        self.axis=0
        self.hover=None
        self.plan_signature=None
        self.preview_design=None
        self.preview_mesh=None
        self.zoom=1.
        self.pan=QPointF()
        self.drag=None

    def paintEvent(self,event):
        self.targets.clear()
        self.folds.clear()
        self.arms.clear()
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(),QColor("#0c1721"))
        d=self.owner.design
        if not self.top and self.owner.sketch and d is not None:
            self.owner.sketch.paint(p,self.hover)
            p.end()
            return
        side=self.owner.side.currentIndex()
        dim=side//2
        p.setPen(QColor("#c1d9e8"))
        hint={4:"Sélectionner le pli à retirer",5:"Cliquer sur le pli ou son aile",6:"Cliquer sur un pan incliné"}.get(self.owner.mode.currentIndex(),"Double-clic sur une cote pour la modifier")
        p.drawText(14,22,"DESSUS   ·   "+self.owner.mode.currentText() if self.top else f"COUPE {'XY'[dim]}   ·   {LABELS[side]}   ·   {hint}")
        if d is not None:
            if self.top:
                self.plan(p,self.preview_design or d,side)
            else:
                self.section(p,d,side)
        p.end()

    def preview_profile(self,design,mesh=None):
        if design is not self.preview_design or mesh is not self.preview_mesh:
            self.preview_design,self.preview_mesh=design,mesh
            self.update()

    def plan(self,p,d,side):
        from sheet_cut import cut_mesh
        from PySide6.QtGui import QTransform
        options=self.owner.corners
        signature=(tuple(d.base),repr(d.edges),repr(d.trims),d.r,d.t,d.material,d.v,
                   repr(self.owner.cuts),tuple(sorted(options.items())))
        if signature!=self.plan_signature:
            try:
                self.projection=folded_plan(self.preview_mesh or cut_mesh(d,self.owner.cuts,**options))
                self.trim_spans=[[] for _ in range(4)]
                if d.trims:
                    vertices,_,groups=d.mesh(gap=options["gap"])
                    for i,group in enumerate(groups):
                        used=set()
                        for idx in range(len(d.edges[i])):
                            if not any(d.trims.get(f"{i}/{idx}/{j}") for j in (0,1)):continue
                            row=np.reshape(group,(-1,2,2))[33*idx+32]
                            ends=vertices[row,:2].mean(1)
                            span=tuple(ends[:,1-i//2].round(4))
                            if span not in used:self.trim_spans[i].append(ends)
                            used.add(span)
            except (ValueError,RuntimeError,ArithmeticError) as error:
                p.drawText(14,48,"Projection indisponible · "+str(error))
                return
            self.plan_signature=signature
        low,high,fill,visible,hidden=self.projection
        low=np.minimum(low,-d.base/2)
        high=np.maximum(high,d.base/2)
        x,y=d.base
        self.broken=0
        ratio=np.ones(2)
        if not d.trims and not self.owner.cuts and not self.owner.mode.currentIndex():
            if x>6*y:ratio[0],self.broken=5*y/x,1
            if y>4*x:ratio[1],self.broken=3*x/y,2
        a,b=(high-low)*ratio
        s=min((self.width()-135)/a,(self.height()-112)/b)*self.zoom
        sx,sy=s*ratio
        center=QPointF(self.width()/2,self.height()/2+7)+self.pan
        origin=center-QPointF(sx*(low[0]+high[0])/2,-sy*(low[1]+high[1])/2)
        transform=QTransform(sx,0.,0.,-sy,origin.x(),origin.y())
        r=self.bounds=transform.mapRect(QRectF(-x/2,-y/2,x,y))
        self.extent=transform.mapRect(QRectF(*low,*(high-low)))
        blank=transform.map(fill)
        p.fillPath(blank,QColor("#34556b"))
        p.setPen(QPen(QColor("#829fb4"),1,Qt.PenStyle.DashLine))
        p.drawPath(transform.map(hidden))
        p.setPen(QPen(QColor("#c1d9e8"),1.4))
        p.drawPath(transform.map(visible))
        p.save()
        for i in range(4):
            dim=i//2
            color=QColor("#ffbc60" if i==side else INK[dim])
            a,b=[(r.topLeft(),r.bottomLeft()),(r.topRight(),r.bottomRight()),(r.bottomLeft(),r.bottomRight()),(r.topLeft(),r.topRight())][i]
            c=(a+b)/2
            pos=c+[QPointF(24,22),QPointF(-26,22),QPointF(0,-16),QPointF(-64,-14)][i]
            if d.trims and self.trim_spans[i]:
                margin=44+24*(len(self.trim_spans[i])-1)
                pos+=[QPointF(margin,0),QPointF(-margin,0),QPointF(0,-margin),QPointF(0,margin)][i]
            p.setPen(QPen(color,1))
            p.drawText(QRectF(pos.x()-33,pos.y()-12,66,24),Qt.AlignmentFlag.AlignCenter,LABELS[i][:2]+f" ({len(d.edges[i])})")
            if i==side:
                # Repère court pour ne pas recouvrir une arête cachée.
                along=(b-a)/max(1.,math.hypot((b-a).x(),(b-a).y()))
                p.setPen(QPen(color,3))
                p.drawLine(c-along*12,c+along*12)
        p.restore()
        if d.trims:
            for i,spans in enumerate(self.trim_spans):
                for idx,(left,right) in enumerate(spans):
                    pts=[self.map_point(*pt) for pt in (left,right)]
                    reach=abs((right-left)[1-i//2])
                    dimension(p,*pts,number(reach),(1 if i in (0,2) else -1)*(28+idx*24))
        self.marks(p,d,side)
        self.targets.append((dimension(p,r.topLeft(),r.topRight(),number(x),-32-(r.top()-self.extent.top())),0,-1,0))
        self.targets.append((dimension(p,r.topRight(),r.bottomRight(),number(y),-32-(self.extent.right()-r.right())),1,-1,0))
        p.setPen(QColor("#f1f8ff"))
        p.drawText(QRectF(0,self.height()-26,self.width(),22),Qt.AlignmentFlag.AlignCenter,
                   "" if self.owner.cuts else f"Fond extérieur     X  {number(x)} mm     ×     Y  {number(y)} mm")

    def section(self,p,d,side):
        dim=side//2
        paths=[]
        short=0 if self.owner.cuts else max(0,min(d.half[dim])-max(100,d.base[1-dim]*1.3))
        p.drawText(14,44,f"{'YX'[dim]} = {number(self.owner.sections[dim])} mm   ·   Z ↑")
        for end in (0,1):
            points=d.branch(2*dim+end).copy()
            points[:,:,0]=(2*end-1)*(points[:,:,0]+d.half[dim,end]-short)
            paths.append(points)
        sec=np.vstack([paths[0][::-1],paths[1]])
        low,high=sec.min((0,1)),sec.max((0,1))
        extra=32 if any(i//2==dim for i,_,_ in self.owner.projections) else 0
        self.scale=min((self.width()-156)/max(1,high[0]-low[0]),max(1,self.height()-135-extra)/max(1,high[1]-low[1]),4)*self.zoom
        self.offset=QPointF(self.width()/2,(self.height()+extra)/2)+self.pan
        self.mid=(high+low)/2
        direction=self.owner.direction[dim]
        def screen(q):
            a,b=(q-self.mid)*self.scale
            return self.offset+QPointF(direction*a,-b)
        p.setPen(QPen(QColor("#233d50"),1,Qt.PenStyle.DashLine))
        p.drawLine(screen(np.array([-1e6,0])),screen(np.array([1e6,0])))
        p.setBrush(QColor("#7894ac"))
        p.setPen(QPen(QColor("#dbeaf3"),1.5))
        path=QPainterPath()
        path.addPolygon(QPolygonF([screen(q) for q in np.vstack((sec[:,0],sec[::-1,1]))]))
        path.closeSubpath()
        for a,b,target in self.gaps(dim):
            clip=QPainterPath()
            clip.addRect(QRectF(screen([a,high[1]+1]),screen([b,low[1]-1])).normalized())
            if target:
                side_id,index=target
                if side_id<0:
                    clip_face=np.array([paths[0][0],paths[1][0]])
                elif side_id//2==dim and index<len(d.edges[side_id]):
                    clip_face=paths[side_id%2][33*index+32:33*index+34]
                else:continue
                region=QPainterPath()
                region.addPolygon(QPolygonF([screen(q) for q in np.vstack((clip_face[:,0],clip_face[::-1,1]))]))
                region.closeSubpath()
                clip=clip.intersected(region)
            path=path.subtracted(clip)
        p.drawPath(path)
        if short:self.breaks(p,screen([0,0]),d.t*self.scale)
        arcs={ (g.side,j):g for g in groups(d) if g.side//2==dim for j in range(g.start,g.end+1) }
        if not any((dim*2+e,0) in arcs for e in (0,1)):
            self.targets.append((dimension(p,screen([-d.base[dim]/2+short,0]),screen([d.base[dim]/2-short,0]),number(d.base[dim]),32*direction),dim,-1,0))
        for end in (0,1):
            i=dim*2+end
            sign=2*end-1
            q=np.array([sign*(d.base[dim]/2-short),0.])
            prev=screen([0,0])
            angle=0
            p.setPen(QColor(INK[dim]))
            segments=list(d.dimension_segments(i))
            def project(pt):
                return screen([sign*(pt[0]+d.half[dim,end]-short),pt[1]])
            for index,(length,turn) in enumerate(d.edges[i]):
                angle+=math.radians(turn)
                next_q=q+length*np.array([sign*math.cos(angle),math.sin(angle)])
                a,b=screen(q),screen(next_q)
                if (i,index) in arcs or (i,index+1) in arcs:
                    if (i,index) not in arcs:
                        self.targets.append((angle_dim(p,prev,a,b),i,index,1))
                    prev,q=a,next_q
                    continue
                run=abs(math.cos(angle))
                rise=abs(math.sin(angle))
                axes={axis for side,j,axis in self.owner.projections if (side,j)==(i,index)}
                linked=axes if min(run,rise)>1e-6 else set()
                label=number(length)+(" ƒx" if linked else "")
                self.targets.append((dimension(p,*map(project,segments[index]),label,direction*sign*32*(1 if turn>0 else -1),along=b-a),i,index,0))
                if "x" in linked:
                    left,right=sorted((a,b),key=lambda pt:pt.x())
                    box=dimension(p,left,right,number(length*run)+" ƒx",-43,"#91e3b8",along=QPointF(1,0))
                    self.targets.append((box,i,index,"horizontal"))
                if "y" in linked:
                    bottom,top=sorted((a,b),key=lambda pt:-pt.y())
                    box=dimension(p,bottom,top,number(length*rise)+" ƒx",43*direction*sign,"#91e3b8",along=QPointF(0,-1))
                    self.targets.append((box,i,index,"vertical"))
                if ((a-prev).manhattanLength()>1):
                    self.targets.append((angle_dim(p,prev,a,b),i,index,1))
                prev=a
                q=next_q
            if self.owner.mode.currentIndex() in (4,5,6):
                for index in range(len(d.edges[i])):
                    arc=arcs.get((i,index))
                    if arc and index!=arc.start:continue
                    mid=(arc.start+arc.end)//2 if arc else index
                    pt=screen(paths[end][33*mid+16].mean(axis=0))
                    self.folds.append((pt,i,index))
                    if self.owner.mode.currentIndex() in (5,6):
                        a,b=[screen(q.mean(axis=0)) for q in paths[end][33*index+32:33*index+34]]
                        self.arms.append((a,b,i,index))
                        p.setPen(QPen(QColor("#54e0cf"),2))
                        if self.owner.mode.currentIndex()==6:
                            if min(abs(a.x()-b.x()),abs(a.y()-b.y()))>.001:p.drawLine(a,b)
                            continue
                        p.setBrush(QColor("#123847"))
                        p.drawEllipse(pt,9,9)
                        p.drawText(QRectF(pt.x()-9,pt.y()-9,18,18),Qt.AlignmentFlag.AlignCenter,"↕")
                        continue
                    p.setPen(QPen(QColor("#ff9480"),2))
                    p.setBrush(QColor("#552933"))
                    p.drawEllipse(pt,8,8)
                    p.drawLine(pt-QPointF(4,0),pt+QPointF(4,0))
        p.setPen(QColor("#eaf4fb"))
        if arcs:
            from croquage_dims import draw_arcs
            draw_arcs(self,p,d,dim,paths,screen,short,direction)
        p.drawText(QRectF(0,self.height()-30,self.width(),24),Qt.AlignmentFlag.AlignCenter,
                   f"Fond  {number(d.base[dim])} mm    ·    Ép. {number(d.t)} mm    ·    Ri ≈ {number(d.r)} mm")
    def event(self,e):
        if e.type()==QEvent.Type.KeyPress and e.isAutoRepeat() and e.key() in (Qt.Key.Key_Return,Qt.Key.Key_Enter,Qt.Key.Key_Space):return True
        if e.type()==QEvent.Type.KeyPress and self.top and self.start is not None:
            key=e.key()
            if key in (Qt.Key.Key_Tab,Qt.Key.Key_Backtab):
                if self.owner.mode.currentIndex()==2:self.axis=1-self.axis
            elif key in (Qt.Key.Key_Return,Qt.Key.Key_Enter):
                self.commit_cut()
            elif key==Qt.Key.Key_Backspace:
                self.inputs[self.axis]=self.inputs[self.axis][:-1]
            elif e.text() and e.text() in CHARS:
                text=self.inputs[self.axis]+e.text().replace(",",".")
                if len(text)<=64:self.inputs[self.axis]=text
            else:return super().event(e)
            self.update()
            return True
        if not self.top and self.owner.sketch and e.type()==QEvent.Type.KeyPress:
            sk=self.owner.sketch
            key=e.key()
            if key in (Qt.Key.Key_Space,Qt.Key.Key_Escape):
                self.owner.finish()
            elif key in (Qt.Key.Key_Return,Qt.Key.Key_Enter):
                if not any(sk.fields):self.owner.finish()
                elif sk.points:
                    sk.click(self.hover or sk.default_point())
                    self.hover=None
            elif key in (Qt.Key.Key_Tab,Qt.Key.Key_Backtab):
                sk.active=1-sk.active
            elif key==Qt.Key.Key_Backspace:
                sk.fields[sk.active]=sk.fields[sk.active][:-1]
            elif sk.points and not sk.waiting and e.text() and e.text() in CHARS:
                value=sk.fields[sk.active]+e.text().replace(",",".")
                if len(value)<=64:
                    sk.fields[sk.active]=value
            else:return super().event(e)
            self.update()
            return True
        return super().event(e)

    def change_dimension(self,side,index,angular):
        if angular=="arc":
            self.owner.croquer(side,index)
            return
        o=self.owner
        if index<0:
            field=o.base[side]
            current=field.value()
        else:
            length,turn=o.edges[side][index]
            if angular in ("horizontal","vertical"):
                heading=sum(t for _,t in o.edges[side][:index+1])
                horizontal=angular=="horizontal"
                axis="X · horizontale" if horizontal else "Y · verticale"
                ratio=abs((math.cos if horizontal else math.sin)(math.radians(heading)))
                if ratio<1e-6:return
                current=round(length*ratio,2)
                value,ok=ask_dimension(self,"Projection "+axis,"Distance "+axis+" (mm)",current,.01,100000*ratio,2)
                if not ok or value==current:return
                trial=[list(edge) for edge in o.edges]
                trial[side][index]=(value/ratio,turn)
                d=o.design
                try:BlankDesign(d.base,trial,d.t,d.material,d.v,trims=d.trims)
                except ValueError as exc:
                    o.info.setText(str(exc)+" · Cote conservée.")
                    return
                o.edges=trial
                with QSignalBlocker(o.side):o.side.setCurrentIndex(side)
                o.rows()
                return
            current=180-abs(turn) if angular else length
        value,ok=ask_dimension(self,"Modifier la cote","Angle intérieur (°)" if angular else "Cote extérieure (mm)",float(current),.1,179.9 if angular else 100000,2)
        if not ok or value==current:return
        if index<0:field.setValue(value)
        else:
            o.edges[side][index]=(length,math.copysign(180-value,turn)) if angular else (value,turn)
            o.side.setCurrentIndex(side)
            o.rows()

    def mouseDoubleClickEvent(self,event):
        if self.top and event.button()==Qt.MouseButton.MiddleButton:
            self.drag=None
            self.reset()
            return
        if event.button()!=Qt.MouseButton.LeftButton or self.owner.sketch:return
        for area,*args in self.targets:
            if area and area.contains(event.position()):
                if args[0]=="cut":
                    self.change_cut(*args[1:])
                else:self.change_dimension(*args)
                return

    def anchor(self,cut):
        if cut[0]=="circle":return np.array(cut[1:3])
        return np.minimum(cut[1:3],cut[3:5])

    def change_cut(self,index,axis):
        cut=self.owner.cuts[index]
        circle=cut[0]=="circle"
        if axis>=2:
            axis-=2
            current=self.anchor(cut)[axis]+self.owner.design.base[axis]/2
            title=["X depuis le bord gauche","Y depuis le bord inférieur"][axis]
            value,ok=ask_dimension(self,"Position de la découpe",title+" (mm)",float(current),-100000,100000,2)
            if ok and value!=current:
                cut[1+axis]+=value-current
                if not circle:cut[3+axis]+=value-current
                self.owner.refresh()
            return
        if circle:
            current=2*cut[3]
        else:
            start,end=cut[1+axis],cut[3+axis]
            limit=self.owner.design.base[axis]/2
            start0,end0=np.clip([start,end],-limit,limit)
            current=abs(end0-start0)
        title="Diamètre" if circle else ["Largeur","Hauteur"][axis]
        value,ok=ask_dimension(self,"Modifier la découpe",title+" (mm)",float(current),.01,100000,2)
        if not ok or value==current:return
        if circle:cut[3]=value/2
        else:
            sign=1 if end>start else -1
            if value>2*limit:
                self.owner.info.setText("La cote dépasse le fond.")
                return
            if abs(abs(start)-limit)<.0001 and abs(start0+sign*value)<=limit:
                cut[3+axis]=start0+sign*value
            elif abs(end)>=limit:
                cut[1+axis]=end0-sign*value
            elif abs(start0+sign*value)<=limit:
                cut[3+axis]=start0+sign*value
            else:
                self.owner.info.setText("La cote dépasse le bord opposé.")
                return
        self.owner.refresh()

    def mousePressEvent(self,event):
        if self.owner.design is None:
            return
        pos=event.position()
        self.setFocus()
        if event.button()==Qt.MouseButton.MiddleButton:
            self.drag=pos
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            return
        if self.owner.mode.currentIndex() in (4,5,6):
            if event.button()==Qt.MouseButton.RightButton:self.owner.finish()
            elif event.button()==Qt.MouseButton.LeftButton and self.folds:
                pt,i,j=min(self.folds,key=lambda item:(item[0]-pos).manhattanLength())
                if self.owner.mode.currentIndex()==4:
                    if (pt-pos).manhattanLength()<=16:self.owner.remove(i,j)
                else:
                    if (pt-pos).manhattanLength()>13:
                        def distance(item):
                            a,b,_,_=item
                            v=b-a
                            t=QPointF.dotProduct(pos-a,v)/max(1e-10,QPointF.dotProduct(v,v))
                            q=a+v*min(1,max(0,t))-pos
                            return math.hypot(q.x(),q.y())
                        best=min(self.arms,key=distance)
                        if distance(best)>max(8,self.scale*self.owner.design.t/2+3):return
                        _,_,i,j=best
                    if self.owner.mode.currentIndex()==6:self.owner.projection_menu(i,j,event.globalPosition().toPoint())
                    else:self.owner.reverse_fold(i,j)
            return
        if event.button()==Qt.MouseButton.LeftButton and not self.owner.sketch and self.start is None:
            if any(area and area.contains(pos) for area,*_ in self.targets):return
        if self.top and event.button()==Qt.MouseButton.LeftButton and self.owner.mode.currentIndex() in (0,1) and not self.owner.sketch:
            if self.eye is not None and (pos-self.eye).manhattanLength()<17:
                self.owner.direction[self.owner.side.currentIndex()//2]*=-1
                self.owner.section.reset()
                self.update()
                return
            if self.line_hit.contains(pos):
                self.picking=True
                return
        if not self.top and self.owner.sketch:
            if event.button()==Qt.MouseButton.LeftButton:
                self.owner.sketch.click(pos)
                self.hover=None
            elif event.button()==Qt.MouseButton.RightButton:
                self.owner.finish()
            self.update()
            return
        if event.button()==Qt.MouseButton.LeftButton:
            if self.top:
                if self.owner.mode.currentIndex():
                    self.picking=self.owner.mode.currentIndex()==1
                    self.plan_click(pos)
                    return
                for i in reversed(range(len(self.owner.cuts))):
                    kind,x,y,*args=self.owner.cuts[i]
                    if kind=="rect":
                        inside=QRectF(self.map_point(x,y),self.map_point(*args[:2])).normalized().contains(pos)
                    else:
                        v=pos-self.map_point(x,y)
                        inside=math.hypot(v.x(),v.y())<=args[0]*self.bounds.width()/self.owner.design.base[0]
                    if inside:
                        self.owner.cutpick.setCurrentIndex(i)
                        return
                r=self.bounds
                distances=[abs(pos.x()-r.left()),abs(pos.x()-r.right()),abs(pos.y()-r.bottom()),abs(pos.y()-r.top())]
                self.owner.select_side(int(np.argmin(distances)))
        elif event.button()==Qt.MouseButton.RightButton and self.top and self.owner.mode.currentIndex():
            self.owner.finish()

    def mouseReleaseEvent(self,event):
        if self.drag is not None:
            self.setCursor(Qt.CursorShape.CrossCursor if self.owner.sketch else Qt.CursorShape.ArrowCursor)
        self.drag=None
        self.picking=False

    def mouseMoveEvent(self,event):
        if self.picking and self.top:
            self.plan_click(event.position())
        elif self.drag is not None:
            delta=event.position()-self.drag
            if self.owner.sketch and not self.top:
                sk=self.owner.sketch
                sk.points=[q+delta for q in sk.points]
                sk.history=[([q+delta for q in points],first) for points,first in sk.history]
                if self.hover is not None:self.hover+=delta
            else:
                self.pan+=delta
                if self.top and self.hover is not None:self.hover+=delta
            self.drag=event.position()
        else:
            self.hover=event.position() if self.top or self.owner.sketch else None
            if not self.owner.sketch:
                hand=self.top or any(area and area.contains(event.position()) for area,*_ in self.targets)
                self.setCursor(Qt.CursorShape.PointingHandCursor if hand else Qt.CursorShape.ArrowCursor)
                if self.top and self.owner.mode.currentIndex() in (0,1):
                    if self.eye is not None and (event.position()-self.eye).manhattanLength()<17:
                        self.setToolTip("Inverser le sens de vue")
                    elif self.line_hit.contains(event.position()):
                        self.setToolTip("Glisser pour déplacer la coupe")
                        self.setCursor(Qt.CursorShape.SizeHorCursor if self.owner.side.currentIndex()//2 else Qt.CursorShape.SizeVerCursor)
                    else:self.setToolTip("")
        self.update()

    def leaveEvent(self,event):
        self.hover=None
        self.update()

    def wheelEvent(self,event):
        if not self.top and self.owner.sketch:
            sketch=self.owner.sketch
            factor=1.2**(event.angleDelta().y()/120)
            if .02<=sketch.scale*factor<=40:
                center=event.position()
                sketch.points=[center+(q-center)*factor for q in sketch.points]
                sketch.history=[([center+(q-center)*factor for q in points],first) for points,first in sketch.history]
                sketch.scale*=factor
                self.update()
            return
        previous=self.zoom
        self.zoom=max(.25,min(60,self.zoom*1.25**(event.angleDelta().y()/120)))
        if self.top:
            origin=QPointF(self.width()/2,self.height()/2+7)
            self.pan+=(origin+self.pan-event.position())*(self.zoom/previous-1)
            event.accept()
        self.update()

    def reset(self):
        self.zoom=1.
        self.pan=QPointF()
        self.hover=None
        self.update()


    def locate(self,pos):
        r=self.bounds
        x,y=(self.preview_design or self.owner.design).base
        pts=[r.topLeft(),r.topRight(),r.bottomRight(),r.bottomLeft()]
        targets=[(a,"Extrémité") for a in pts]+[((a+b)/2,"Milieu") for a,b in zip(pts,pts[1:]+pts[:1])]+[(r.center(),"Centre")]
        for kind,a,b,*rest in self.owner.cuts:
            targets.append((self.map_point(a,b),"Centre" if kind=="circle" else "Extrémité"))
            if kind=="rect":
                c,e=rest[:2]
                poly=[self.map_point(i,j) for i,j in [(a,b),(a,e),(c,e),(c,b)]]
                targets.extend((q,"Extrémité") for q in poly)
                targets.extend(((q+w)/2,"Milieu") for q,w in zip(poly,poly[1:]+poly[:1]))
        q,label=min(targets,key=lambda t:(t[0]-pos).manhattanLength())
        if (q-pos).manhattanLength()>12:
            q,label=pos,""
        return q,label,[round((q.x()-r.center().x())*x/r.width(),4),round((r.center().y()-q.y())*y/r.height(),4)]

    def map_point(self,x,y):
        r=self.bounds
        a,b=(self.preview_design or self.owner.design).base
        return r.center()+QPointF(x*r.width()/a,-y*r.height()/b)

    def plan_click(self,pos):
        o=self.owner
        if o.cut_request:return
        mode=o.mode.currentIndex()
        _,_,xy=self.locate(pos)
        if mode==1 or self.picking:
            dim=o.side.currentIndex()//2
            k=float(np.clip(xy[1-dim],-o.design.half[1-dim,0],o.design.half[1-dim,1]))
            if k!=o.sections[dim]:
                o.sections[dim]=k
                o.section.update()
                self.update()
            return
        elif self.start is None:
            self.start=xy
            self.inputs=["",""]
            self.axis=0
            self.hover=pos
            self.update()
        else:
            self.hover=pos
            self.commit_cut()

    def proposed_cut(self):
        xy=self.locate(self.hover)[2] if self.hover is not None else self.start
        try:values=[dimension_value(t) if t else None for t in self.inputs]
        except ValueError:values=[None,None]
        if self.owner.mode.currentIndex()==3:
            radius=math.dist(self.start,xy) if values[0] is None else values[0]/2
            return ["circle",*self.start,radius]
        end=[pos if val is None else start+math.copysign(val,pos-start)
             for start,pos,val in zip(self.start,xy,values)]
        return ["rect",*self.start,*end]

    def commit_cut(self):
        try:
            if any(dimension_value(t)<=0 for t in self.inputs if t):raise ValueError("Cote positive requise")
        except ValueError as exc:
            self.owner.info.setText(str(exc))
            return
        cut=self.proposed_cut()
        if cut[0]=="rect":
            if cut[1]==cut[3] or cut[2]==cut[4]:return
        elif cut[3]<=0:return
        self.start=None
        self.inputs=["",""]
        self.axis=0
        self.owner.place_cut(cut)

    def marks(self,p,d,side):
        dim=side//2
        k=self.owner.sections[dim]
        p.save()
        ink=QColor("#5ee1ca")
        angle=QPointF(-1,0) if dim else QPointF(0,-1)
        angle*=self.owner.direction[dim]
        across=QPointF(0,1) if dim else QPointF(1,0)
        a=d.base[dim]/2
        ends=[self.map_point(i,k) if dim==0 else self.map_point(k,i) for i in [-a,a]]
        p.setPen(QPen(ink,1,Qt.PenStyle.DashDotLine))
        self.line_hit=QRectF(*ends).normalized().adjusted(-6,-6,6,6)
        p.drawLine(*ends)
        p.setPen(QPen(ink,1.6))
        p.setBrush(ink)
        for end in ends:
            p.drawLine(end-angle*22,end)
            p.drawPolygon(QPolygonF([end,end-angle*8+across*3,end-angle*8-across*3]))
        eye=self.eye=ends[0]-angle*35
        p.setBrush(QColor("#102636"))
        lid=QPainterPath(eye-QPointF(10,0))
        lid.quadTo(eye-QPointF(0,12),eye+QPointF(10,0))
        lid.quadTo(eye+QPointF(0,12),eye-QPointF(10,0))
        p.drawPath(lid)
        p.setBrush(ink)
        p.drawEllipse(eye,2.7,2.7)
        p.restore()
        p.setBrush(QColor("#0c1721"))
        p.setPen(QPen(QColor("#ffac69"),1.4))
        shapes=self.owner.cuts.copy()
        if self.start is not None:
            shape=self.proposed_cut()
            shapes.append(shape)
            valid=shape[3]>0 if shape[0]=="circle" else shape[1]!=shape[3] and shape[2]!=shape[4]
            self.owner.queue_views(cuts=shapes if valid else None)
            labels=["Largeur","Hauteur"] if shape[0]=="rect" else ["Diamètre"]
            from cad_dims import entry_fields
            def field(i):
                value=self.inputs[i].replace(".",",") or "…"
                return labels[i]+" "+value+" mm"
            entry_fields(p,245,22,[field(i) for i in range(len(labels))],self.axis)
        elif self.hover is not None and self.owner.mode.currentIndex() in (1,2,3):
            q,label,xy=self.locate(self.hover)
            p.drawText(260,22,f"{label}    X {number(xy[0])}    Y {number(xy[1])}")
            p.drawRect(QRectF(q.x()-4,q.y()-4,8,8))
        for idx,(kind,x,y,*extra) in enumerate(shapes):
            pending=idx==len(self.owner.cuts)
            factor=d.base[0]/self.bounds.width()
            def measure(a,b,text,offset,axis):
                box=dimension(p,a,b,text,offset,"#ffbf65",active=pending and axis==self.axis)
                if not pending:self.targets.append((box,"cut",idx,axis))
            if kind=="rect":
                rect=QRectF(self.map_point(x,y),self.map_point(*extra[:2])).normalized()
                if pending:p.drawRect(rect)
                else:rect=rect.intersected(self.extent)
                if rect.isEmpty():continue
                measure(rect.bottomLeft(),rect.bottomRight(),number(rect.width()*factor),24,0)
                left=rect.center().x()<self.bounds.center().x()
                first=rect.topRight() if left else rect.topLeft()
                second=rect.bottomRight() if left else rect.bottomLeft()
                measure(first,second,number(rect.height()*factor),-24 if left else 24,1)
            else:
                radius=extra[0]
                if pending:p.drawEllipse(self.map_point(x,y),radius/factor,radius/factor)
                measure(self.map_point(x-radius,y),self.map_point(x+radius,y),"Ø "+number(2*radius),-radius/factor-15,0)
        selected=self.owner.cutpick.currentIndex()
        if 0<=selected<len(self.owner.cuts) and self.start is None:
            cut=self.owner.cuts[selected]
            x,y=self.anchor(cut)
            pos=self.map_point(x,y)
            p.setPen(QPen(QColor("#83e7c7"),1))
            p.drawLine(pos-QPointF(5,0),pos+QPointF(5,0))
            p.drawLine(pos-QPointF(0,5),pos+QPointF(0,5))
            for axis,edge in enumerate([QPointF(self.bounds.left(),pos.y()),QPointF(pos.x(),self.bounds.bottom())]):
                label="XY"[axis]+" "+number((x,y)[axis]+d.base[axis]/2)
                offset=(self.bounds.bottom()+27-pos.y()) if axis==0 else (self.bounds.left()-29-pos.x())
                if (pos-edge).manhattanLength()<1:
                    box=QRectF(pos.x()+8,pos.y()+axis*19-19,50,18)
                    p.fillRect(box,QColor("#0c1721"))
                    p.drawText(box,Qt.AlignmentFlag.AlignCenter,label)
                else:
                    if (axis==0 and pos.x()<edge.x()) or (axis==1 and pos.y()>edge.y()):offset=-offset
                    box=dimension(p,edge,pos,label,offset,"#83e7c7")
                self.targets.insert(0,(box,"cut",selected,2+axis))
        if self.broken:
            self.breaks(p,self.bounds.center(),self.bounds.height() if self.broken==1 else self.bounds.width(),self.broken==2)

    def breaks(self,p,c,span,vertical=False):
        p.save()
        p.translate(c)
        if vertical:p.rotate(90)
        p.fillRect(QRectF(-9,-span/2-4,18,span+8),QColor("#0c1721"))
        p.setPen(QPen(QColor("#ecf3fa"),1.3))
        for x in [-7,7]:
            p.drawPolyline(QPolygonF([QPointF(x+i,j) for i,j in [(0,-span/2-5),(0,-5),(-4,-2),(4,2),(0,5),(0,span/2+5)]]))
        p.restore()

    def gaps(self,dim):
        z=self.owner.sections[dim]
        for kind,*args in self.owner.cuts:
            u,v=args[dim],args[1-dim]
            if kind=="circle":
                rem=args[2]**2-(v-z)**2
                if rem>0:
                    yield u-math.sqrt(rem),u+math.sqrt(rem),args[3:]
            elif min(v,args[3-dim])<=z<=max(v,args[3-dim]):
                yield (*sorted((u,args[2+dim])),args[4:])


def cut_label(target):
    if target is None:return "Toutes les épaisseurs"
    side,index=target
    return "Fond" if side<0 else f"{LABELS[side]} · pan {index+1}"


def valid_cut(c,d):
    n={"circle":4,"rect":5}.get(c[0])
    if not n or len(c) not in (n,n+2) or not all(math.isfinite(x) for x in c[1:]):return False
    if len(c)==n:return True
    s,i=c[-2:]
    return (type(s) is int and type(i) is int and
            ((s,i)==(-1,-1) or (0<=s<4 and 0<=i<len(d.edges[s]))))


class PreviewDock(QDockWidget):
    def __init__(self,parent):
        super().__init__("Aperçu 3D",parent)
        from PySide6.QtGui import QShortcut
        self.full_key=QShortcut("F11",self,activated=self.toggle_full)
        self.exit_key=QShortcut("Escape",self,activated=self.leave_full)
        self.exit_key.setEnabled(False)
        self.full_key.setEnabled(False)
        self.restore_max=False

    def toggle_full(self):
        if not self.isFloating():return
        if self.isFullScreen():
            self.leave_full()
            return
        self.restore_max=self.isMaximized()
        self.showFullScreen()
        self.exit_key.setEnabled(True)
        self.widget().fullscreen.setText("Quitter le plein écran")

    def leave_full(self):
        self.exit_key.setEnabled(False)
        if self.isFullScreen():
            if self.restore_max:self.showMaximized()
            else:self.showNormal()
        if self.widget():self.widget().fullscreen.setText("Plein écran")

    def attach(self):
        self.leave_full()
        if self.isMaximized():self.showNormal()
        self.setFloating(False)

    def closeEvent(self,event):
        if self.isFloating():
            event.ignore()
            self.attach()
        else:super().closeEvent(event)


class NewSheet(QDialog):
    def __init__(self,parent=None):
        super().__init__(parent)
        self.design_path=None
        self.exports={}
        self.print_layout={}
        self.setWindowTitle("Créer tôle · JHR Bend Simulator")
        self.setStyleSheet(STYLE+"QHeaderView::section{background:#253e51;color:white;padding:5px} QTableWidget{gridline-color:#30475a}")
        self.resize(1170,790)
        self.sketch=None
        self.edges=[[] for _ in LABELS]
        self.trims={}
        self.projections=set()
        self.cut_request=None
        self.cuts=[]
        self.last_command=None
        self.views={}
        self.live_timer=QTimer(self)
        self.live_timer.setSingleShot(True)
        self.live_timer.timeout.connect(self.render_views)
        self.corners=dict(gap=1.,relief='none',size=3.,depth=5.)
        self.step_mesh=None
        self.preferred_punch=None
        self.trial_k=None
        self.design=None
        root=QVBoxLayout(self)
        def row(layout,*items):
            h=QHBoxLayout()
            layout.addLayout(h)
            for w in items:
                h.addWidget(QLabel(w) if isinstance(w,str) else w)
        self.mat=QComboBox()
        self.mat.addItems(list(MATERIALS))
        self.mat.setCurrentIndex(2)
        self.t=spin(3,.1,100)
        self.v=QComboBox()
        self.v.setEditable(True)
        self.v.addItems([str(i) for i in [2,3,4,5,6,7,8,9,10,12,14,16,18,20,22,24,25,28,30,32,35,40,45,50,60,70,80,90,100,120,140,160,180,200,240,300]])
        self.v.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.v.setToolTip("V du catalogue le plus proche de 8 × épaisseur à chaque changement d’épaisseur. Saisie libre ensuite.")
        self.choose_v()
        self.inventory=[[]]
        self.machine=QComboBox()
        self.machine.addItem("Par défaut · 3 050 mm",3050)
        if getattr(parent,'saved_machines',False):
            for m in parent.atelier['machines']:
                self.machine.addItem(m['name'],m['length'])
                self.inventory.append(parent.atelier['stocks'][m['stock']])
            self.machine.setCurrentIndex(1+parent.atelier['active'])
        head=QHBoxLayout()
        root.addLayout(head)
        for label,field,weight in [("Matière",self.mat,3),("Épaisseur",self.t,2),("Ouverture V (mm)",self.v,2),("Presse",self.machine,3)]:
            group=QHBoxLayout()
            group.setSpacing(5)
            group.addWidget(QLabel(label))
            group.addWidget(field,1)
            field.setMinimumWidth(103 if field==self.t else 75)
            head.addLayout(group,weight)
            head.addSpacing(10)
        body=QSplitter()
        root.addWidget(body,1)
        views=QSplitter(Qt.Orientation.Vertical)
        self.plan=Drawing(self,True)
        self.section=Drawing(self,False)
        views.addWidget(self.plan)
        views.addWidget(self.section)
        body.addWidget(views)
        panel=QWidget()
        panel.setMinimumWidth(360)
        tools=QVBoxLayout(panel)
        body.addWidget(panel)
        body.setSizes([775,375])
        self.base=[spin(400),spin(160)]
        self.last_base=[400.,160.]
        for field in self.base:field.setDecimals(6)
        for i,field in enumerate(self.base):
            field.valueChanged.connect(lambda value,index=i:self.resize_base(index,value))
        self.rep=QLineEdit()
        self.rep.setPlaceholderText("Repère de la tôle")
        self.rep.setMaxLength(100)
        row(tools,"Repère",self.rep)
        row(tools,"X",self.base[0],"Y",self.base[1])
        self.mode=QComboBox()
        self.mode.addItems(["Choisir un bord","Déplacer la coupe","Découpe rectangulaire","Perçage circulaire","Retirer un pli","Inverser pli","Cote X / Y"])
        from sheet_ribbon import ribbon
        root.insertWidget(0,ribbon(self))
        self.cutpick=QComboBox()
        self.cutpick.currentIndexChanged.connect(self.plan.update)
        self.cotecut=button("Coter la découpe",self.size_cut)
        row(tools,self.cutpick,self.cotecut)
        self.info=QLabel()
        self.info.setWordWrap(True)
        tools.addWidget(self.info)
        self.side=QComboBox()
        self.side.addItems(LABELS)
        self.side.setCurrentIndex(2)
        self.sides=[]
        for i,label in enumerate(LABELS):
            pick=button(label,lambda checked=False,index=i:self.select_side(index))
            pick.setCheckable(True)
            pick.clicked.connect(lambda checked=False,b=pick:b.setChecked(True))
            self.sides.append(pick)
        row(tools,*self.sides[:2])
        row(tools,*self.sides[2:])
        self.table=QTableWidget(0,4)
        self.table.setHorizontalHeaderLabels(["Ext. (mm)","Angle int.","Sens","Convertir"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setDefaultSectionSize(42)
        self.table.setMaximumHeight(150)
        self.table.hide()
        self.folds_button=button("▸ Plis",self.toggle_table)
        self.folds_button.setCheckable(True)
        row(tools,self.folds_button,button("Ajouter un croquage",lambda:self.croquer(self.side.currentIndex())))
        tools.addWidget(self.table)
        self.dock_host=QMainWindow(panel,Qt.WindowType.Widget)
        self.dock_host.setWindowFlags(Qt.WindowType.Widget)
        self.dock_host.setMinimumHeight(190)
        self.dock=PreviewDock(self.dock_host)
        self.dock.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetMovable|QDockWidget.DockWidgetFeature.DockWidgetFloatable)
        self.dock_host.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea,self.dock)
        self.dock.topLevelChanged.connect(self.floating_changed)
        tools.setContentsMargins(3,0,3,0)
        tools.setSpacing(4)
        self.result=QLabel()
        self.result.setWordWrap(True)
        self.result.setStyleSheet("color:#55dfce;font: bold 12pt 'Segoe UI'")
        tools.addWidget(self.result)
        self.recommendation=QLabel()
        self.recommendation.setWordWrap(True)
        self.recommendation.setToolTip("LVD H90 et série 10W · filtre sur les angles et le rayon. Retour estimé à 90° extrapolé. Vérifier appuis, effort, segmentation, dégagements et collisions.")
        tools.addWidget(self.recommendation)
        self.note=QLabel()
        self.note.setWordWrap(True)
        tools.addWidget(self.note)
        tools.addWidget(self.dock_host,1)
        self.direction=[1,1]
        self.sections=[0.,0.]
        from sheet_history import SheetHistory
        self.history=SheetHistory(self)
        self.side.currentIndexChanged.connect(self.rows)
        self.mode.currentIndexChanged.connect(self.tool)
        for f in self.base:
            f.valueChanged.connect(self.finish)
        self.t.valueChanged.connect(self.choose_v)
        for f in [*self.base,self.t]:
            f.valueChanged.connect(self.refresh)
        for f in [self.mat,self.v,self.machine]:
            f.currentTextChanged.connect(self.refresh)
        self.tool()
        self.rows()
        self.section.setCursor(Qt.CursorShape.ArrowCursor)

    def showEvent(self,event):
        super().showEvent(event)
        if self.dock.widget() is None and self.design is not None:
            self.show_preview(embedded=True)

    def toggle_table(self):
        self.table.setVisible(self.folds_button.isChecked())
        self.folds_button.setText(("▾" if self.folds_button.isChecked() else "▸")+" Plis")

    def floating_changed(self,floating):
        self.dock.setWindowTitle("Aperçu 3D · "+(self.rep.text() or "Tôle") if floating else "Aperçu 3D")
        self.dock.full_key.setEnabled(floating)
        if floating:
            self.dock.setWindowFlags(Qt.WindowType.Window|Qt.WindowType.WindowTitleHint|
                                     Qt.WindowType.WindowSystemMenuHint|Qt.WindowType.WindowMaximizeButtonHint|
                                     Qt.WindowType.WindowCloseButtonHint)
            self.dock.resize(930,640)
            self.dock.show()
        else:
            self.dock.exit_key.setEnabled(False)
        self.dock_host.setMinimumHeight(0 if floating else 190)
        self.preview_button.setText("Rattacher" if floating else "Détacher 3D")
        view=self.dock.widget()
        if view:
            view.fullscreen.setVisible(floating)
            view.fullscreen.setText("Plein écran")
            view.canvas.cube_size=128 if floating else 72
            view.canvas.update()

    def done(self,result):
        if getattr(self.parentWidget(),"editor",None) is self:
            self.hide()
            return
        self.dispose_views()
        super().done(result)

    def dispose_views(self):
        if self.dock.isFloating():self.dock.attach()
        self.live_timer.stop()
        if getattr(self,"sheet_playback",None):self.sheet_playback.close()
        for view in list(self.views.values()):
            if hasattr(view,"unfold"):view.unfold.timer.stop()
            view.close()

    def simulate(self):
        from PySide6.QtWidgets import QProgressBar
        from PySide6.QtCore import QEventLoop
        press=self.parentWidget()
        if getattr(press,"load_progress",None):return
        dialog=QDialog(self,Qt.WindowType.Dialog|Qt.WindowType.CustomizeWindowHint|Qt.WindowType.WindowTitleHint)
        dialog.setWindowTitle("Simulation")
        dialog.setWindowModality(Qt.WindowModality.WindowModal)
        dialog.setMinimumWidth(365)
        layout=QVBoxLayout(dialog)
        title=QLabel()
        bar=QProgressBar()
        layout.addWidget(title)
        layout.addWidget(bar)
        def progress(message,value):
            title.setText(message)
            bar.setValue(value)
            QApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
        try:
            self.finish()
            if self.dock.isFloating():self.dock.attach()
            press.load_progress=progress
            title.setText("Préparation de la tôle")
            dialog.show()
            try:
                progress("Préparation de la tôle",1)
                press.install_sheet(self)
                progress("Ouverture de la simulation",100)
            finally:
                press.load_progress=None
                dialog.hide()
                dialog.deleteLater()
            self.hide()
            press.raise_()
            press.activateWindow()
        except Exception as exc:
            QMessageBox.warning(self,"Simulation",str(exc))

    def export(self,fmt):
        from sheet_export import export_step,export_dxf
        import re
        current=self.exports.get(fmt,{})
        revision=self.print_layout.get("revision","A")
        previous=current.get("path")
        initial=Path(previous or ((self.rep.text().strip() or "Tole")+"."+fmt))
        if previous:
            box=QMessageBox(self)
            box.setWindowTitle("Export "+fmt.upper())
            box.setText("Dernier export · "+previous)
            same=box.addButton("Même indice "+current["revision"],QMessageBox.ButtonRole.AcceptRole)
            following=revision if current["revision"]!=revision else chr(ord(revision)+1)
            advance=box.addButton("Indice "+following,QMessageBox.ButtonRole.ActionRole) if following<="Z" else None
            box.addButton(QMessageBox.StandardButton.Cancel)
            box.exec()
            if box.clickedButton()==same:
                revision=current["revision"]
            elif advance and box.clickedButton()==advance:
                revision=following
                initial=initial.with_name(re.sub(r" - Indice [A-Z]$","",initial.stem)+" - Indice "+revision+"."+fmt)
            else:return
        elif revision!="A":
            initial=initial.with_name(initial.stem+" - Indice "+revision+"."+fmt)
        offsets=dict(self.print_layout,revision=revision)
        if fmt=="pdf":
            from sheet_layout import preview
            from sheet_pdf import plan_sequence
            try:
                sequence=plan_sequence(self)
                offsets=preview(self,self.design,self.cuts,self.corners,self.rep.text().strip() or "Tole",self.sections,self.inventory[self.machine.currentIndex()],sequence,saved=offsets)
            except Exception as exc:
                QMessageBox.warning(self,"Aperçu PDF",str(exc))
                return
            if offsets is None:return
            offsets["revision"]=revision
        path,_=QFileDialog.getSaveFileName(self,"Exporter · Indice "+revision,str(initial),fmt.upper()+" (*."+fmt+")")
        if not path:return
        try:
            if fmt=="pdf":
                from sheet_pdf import export_pdf
                export_pdf(path,self.design,self.cuts,self.corners,self.rep.text().strip() or Path(path).stem,self.sections,self.inventory[self.machine.currentIndex()],sequence,offsets=offsets)
            else:
                (export_step if fmt=="step" else export_dxf)(path,self.design,self.cuts,self.corners)
            self.exports[fmt]=dict(path=str(Path(path).resolve()),revision=revision)
            offsets["revision"]=max(revision,self.print_layout.get("revision","A"))
            self.print_layout=offsets
            if fmt=="pdf":
                from PySide6.QtGui import QDesktopServices
                from PySide6.QtCore import QUrl
                if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).resolve()))):
                    self.info.setText("PDF enregistré · ouverture impossible · "+str(path))
                    return
            self.info.setText("Exporté · "+Path(path).name)
        except Exception as exc:
            QMessageBox.warning(self,"Export",str(exc))

    def choose_v(self):
        from tool_angles import DIES_BY_ANGLE
        target=8*self.t.value()
        tightest=min((180-abs(turn) for edge in self.edges for _,turn in edge),default=90)
        openings={v for angle,table in DIES_BY_ANGLE.items() if angle<=max(30,tightest) for v in table}
        def gap(i):
            v=float(self.v.itemText(i))
            return v not in openings,abs(v-target),-v
        with QSignalBlocker(self.v):
            self.v.setCurrentIndex(min(range(self.v.count()),key=gap))

    def resize_base(self,axis,value):
        before=self.last_base[axis]/2
        self.last_base[axis]=value
        for cut in self.cuts:
            if cut[0]!="rect":continue
            for i in [1+axis,3+axis]:
                if abs(abs(cut[i])-before)<.0001:
                    delta=math.copysign(1,cut[i])*(value/2-before)
                    cut[1+axis]+=delta
                    cut[3+axis]+=delta
                    break

    def keyPressEvent(self,event):
        if self.cut_request and event.key()==Qt.Key.Key_Escape:
            self.cancel_target()
            return
        if event.key()==Qt.Key.Key_Z and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.history.undo()
            return
        repeat=event.key() in (Qt.Key.Key_Return,Qt.Key.Key_Enter,Qt.Key.Key_Space)
        if repeat and self.focusWidget() in (self.plan,self.section,None,self):
            if event.isAutoRepeat() or event.modifiers() & (Qt.KeyboardModifier.ControlModifier|Qt.KeyboardModifier.AltModifier):return
            if self.sketch or self.mode.currentIndex():self.finish()
            elif self.last_command=='trace':self.toggle()
            elif self.last_command:self.activate_cut(self.last_command)
            return
        if (self.sketch or self.mode.currentIndex()) and event.key()==Qt.Key.Key_Escape:
            self.finish()
            return
        super().keyPressEvent(event)

    def select_side(self,index):
        self.finish()
        self.side.setCurrentIndex(index)

    def activate_cut(self,index):
        if index:self.last_command=index
        self.finish()
        self.mode.setCurrentIndex(index)
        if index in (4,5,6):self.section.setFocus()
        elif index:self.plan.setFocus()

    def toggle(self):
        if self.sketch:
            self.finish()
            return
        self.mode.setCurrentIndex(0)
        if self.design is None:
            self.draw_button.setChecked(False)
            return
        self.last_command='trace'
        self.sketch=Sketch(self)
        self.section.setFocus()
        self.section.setCursor(Qt.CursorShape.CrossCursor)
        self.draw_button.setChecked(True)
        self.section.hover=None
        self.info.setText("Longueur → Tab → angle. Entrée valide la saisie. Espace termine le tracé.")
        self.section.update()

    def finish(self):
        self.sketch=None
        self.draw_button.setChecked(False)
        self.queue_views()
        self.mode.setCurrentIndex(0)
        self.section.reset()
        self.section.setCursor(Qt.CursorShape.ArrowCursor)
        self.tool()

    def apply_profile(self,d,right):
        dim=self.side.currentIndex()//2
        self.resize_base(dim,float(d.base[dim]))
        self.edges=d.edges
        with QSignalBlocker(self.base[dim]), QSignalBlocker(self.side):
            self.base[dim].setValue(float(d.base[dim]))
            self.side.setCurrentIndex(dim*2+int(right))
        self.rows()

    def tool(self):
        self.cancel_target()
        self.queue_views()
        for i,b in self.cut_buttons.items():b.setChecked(self.mode.currentIndex()==i)
        self.plan.start=None
        self.plan.picking=False
        self.section.update()
        self.plan.hover=None
        self.info.setText(["Glisser la ligne de coupe · Cliquer sur l’œil pour inverser la vue.",
            "Cliquer ou glisser sur le fond pour déplacer la coupe du bas. Les flèches indiquent le sens de vue.",
            "Premier coin → largeur → Tab → hauteur → Entrée. Double-clic sur une cote pour la modifier.",
            "Cliquer au centre → diamètre → Entrée. Double-clic sur Ø pour modifier.",
            "Cliquer sur le rond du pli à retirer dans la coupe. Échap pour annuler.",
            "Cliquer sur ↕ ou sur l’aile à inverser. Échap pour annuler.",
            "Cliquer sur un pan incliné pour choisir une cote X ou Y."][self.mode.currentIndex()])
        self.plan.update()

    def place_cut(self,cut):
        from sheet_cut import cut_targets
        self.queue_views()
        self.plan.update()
        try:
            targets=cut_targets(self.design,cut,**self.corners)
        except (ValueError,ArithmeticError,RuntimeError) as exc:
            self.info.setText(str(exc))
            return
        if not targets:
            self.info.setText("La découpe ne rencontre aucun pan plat.")
            return
        if len(targets)==1:
            self.commit_target(cut,targets[0])
            return
        view=self.dock.widget()
        if not view:
            self.info.setText("Ouvrir la vue 3D pour choisir la face.")
            return
        view.stretch.toggle.setChecked(False)
        view.unfold.flat=False
        view.unfold.timer.stop()
        view.signature=None
        self.live_timer.stop()
        self.render_views()
        self.cut_request=(cut,targets)
        view.stretch.start_cut_pick(targets)
        self.info.setText("Clique sur la face à découper dans la vue 3D · Échap pour annuler")
        if self.dock.isFloating():
            self.dock.raise_()
            self.dock.activateWindow()
        view.canvas.setFocus()

    def cancel_target(self):
        if self.cut_request is None:return
        self.cut_request=None
        view=self.dock.widget()
        if view:view.stretch.stop_cut_pick()
        self.info.setText("Choix de la face annulé")
        self.plan.update()

    def commit_target(self,cut,target):
        from sheet_cut import cut_mesh
        item=list(cut)
        if target is not None:item.extend(target)
        try:
            cut_mesh(self.design,self.cuts+[item],**self.corners)
        except (ValueError,ArithmeticError,RuntimeError) as exc:
            self.info.setText(str(exc))
            return
        self.cancel_target()
        self.cuts.append(item)
        self.refresh()
        self.info.setText("Découpe · "+cut_label(target))
        self.plan.setFocus()

    def size_cut(self):
        i=self.cutpick.currentIndex()
        if i<0:return
        c=self.cuts[i]
        circle=c[0]=="circle"
        dialog=QDialog(self)
        if self.design is None:return
        dialog.setWindowTitle("Position depuis le coin inférieur gauche du fond")
        form=QFormLayout(dialog)
        origin=self.design.base/2
        xy=self.plan.anchor(c)+origin
        sizes=[2*c[3]] if circle else np.abs(np.subtract(c[1:3],c[3:5]))
        labels=["X centre","Y centre","Diamètre"] if circle else ["X gauche","Y bas","Largeur","Hauteur"]
        fields=[]
        for j,(label,val) in enumerate(zip(labels,[*xy,*sizes])):
            field=spin(val,-100000 if j<2 else .01)
            fields.append(field)
            form.addRow(label,field)
        form.addRow(button("Appliquer",dialog.accept))
        if dialog.exec():
            values=[f.value() for f in fields]
            x,y=values[:2]-origin
            if circle:c[1:4]=[x,y,values[2]/2]
            else:
                for axis,lower in enumerate((x,y)):
                    if abs(values[axis]-xy[axis])<.005 and abs(max(c[1+axis],c[3+axis])-origin[axis])<.0001:
                        lower=origin[axis]-values[2+axis]
                    c[1+axis],c[3+axis]=lower,lower+values[2+axis]
            self.refresh()

    def undo_cut(self):
        if self.plan.start is None and self.cuts:
            self.cuts.pop()
        self.tool()
        self.refresh()

    def croquer(self,side,index=None):
        d=self.design
        if d is None:
            self.info.setText("Corrigez la géométrie avant le croquage.")
            return
        edge=d.edges[side]
        if index is None:index=len(edge)
        g=group_at(d,side,index)
        if g:index=g.start
        incoming=edge[index-1][0] if index else d.base[side//2]
        outgoing,turn=edge[index] if index<len(edge) else (40.,90.)
        if g:
            incoming,outgoing,turn=g.before,g.after,g.turn
        elif index<len(edge):
            back=d.profiles[side].bends[index].setback
            incoming-=back
            outgoing-=back
        dialog=QDialog(self)
        dialog.setWindowTitle("Croquage · "+LABELS[side])
        form=QFormLayout(dialog)
        def field(name,value,unit=" mm",maximum=100000):
            w=spin(value,.001,maximum,unit)
            w.setDecimals(3)
            w.setMinimum(.001)
            w.setValue(value)
            form.addRow(name,w)
            return w
        diameter=field("Ø extérieur",2*g.outer_radius if g else max(44,4*(d.t+d.r)))
        angle=field("Angle total",abs(turn),"°",180)
        presets=QHBoxLayout()
        for n,title in [(90,"90°"),(180,"U · 180°")]:
            presets.addWidget(button(title,lambda checked=False,n=n:angle.setValue(n)))
        form.addRow("",presets)
        sense=QComboBox()
        sense.addItems(["Montant","Descendant"])
        sense.setCurrentIndex(int(turn<0))
        form.addRow("Sens",sense)
        before=field("Droit avant tangence",incoming)
        after=field("Droit après tangence",outgoing)
        count=QSpinBox()
        count.setRange(0,256)
        count.setSpecialValueText("Auto · selon épaisseur")
        form.addRow("Passes",count)
        if g and g.count!=pass_count(d,g.outer_radius,g.turn):count.setValue(g.count)
        summary=QLabel()
        form.addRow(summary)
        buttons=QHBoxLayout()
        ok=button("Appliquer",dialog.accept)
        buttons.addWidget(button("Annuler",dialog.reject))
        buttons.addWidget(ok)
        form.addRow(buttons)
        initial=tuple(w.value() for w in (diameter,angle,before,after,count))+(sense.currentIndex(),)
        result=None
        def update():
            nonlocal result
            result=None
            try:
                radius=diameter.value()/2
                sweep=angle.value()*(1-2*sense.currentIndex())
                n=count.value() or pass_count(d,radius,sweep)
                if n>256:raise ValueError("Plus de 256 passes. Choisissez un nombre de passes.")
                base,edges=apply_croquage(d,side,index,radius,sweep,before.value(),after.value(),count=n)
                cuts,projections,trims=remap_features(d,side,index,base,edges,self.cuts,self.projections)
                trial=BlankDesign(base,edges,d.t,d.material,d.v,trims=trims)
                arc=group_at(trial,side,index)
                if arc is None:raise ValueError("Séquence non reconnue.")
                summary.setText(f"{arc.count} passes  ·  Pas moyen {arc.pitch:.3f} mm".replace(".",","))
                result=trial,cuts,projections
            except (ArithmeticError,ValueError) as exc:
                summary.setText(str(exc))
            ok.setEnabled(result is not None)
        for w in (diameter,angle,before,after,count):w.valueChanged.connect(update)
        sense.currentIndexChanged.connect(update)
        update()
        if not dialog.exec() or result is None:return
        if g and initial==tuple(w.value() for w in (diameter,angle,before,after,count))+(sense.currentIndex(),):return
        trial,cuts,projections=result
        if cuts:
            from sheet_cut import cut_mesh
            try:cut_mesh(trial,cuts,**self.corners)
            except (ArithmeticError,ValueError) as exc:
                self.info.setText(str(exc)+" · Croquage non appliqué.")
                return
        self.finish()
        self.edges,self.trims,self.cuts,self.projections=trial.edges,trial.trims,cuts,projections
        axis=side//2
        with QSignalBlocker(self.base[axis]),QSignalBlocker(self.side):
            self.base[axis].setValue(trial.base[axis])
            self.last_base[axis]=self.base[axis].value()
            self.side.setCurrentIndex(side)
        self.rows()
        self.info.setText(summary.text()+" · Double-clic sur l’arc pour modifier.")

    def rows(self):
        for i,b in enumerate(self.sides):
            b.setChecked(i==self.side.currentIndex())
        self.section.reset()
        self.table.setRowCount(0)
        self.table.clearSpans()
        side=self.side.currentIndex()
        self.refresh()
        arcs={i:g for g in groups(self.design) if g.side==side for i in range(g.start,g.end+1)} if self.design else {}
        for i,(l,a) in enumerate(self.edges[side]):
            g=arcs.get(i)
            if g and g.start!=i:continue
            r=self.table.rowCount()
            self.table.insertRow(r)
            if g:
                self.table.setSpan(r,0,1,3)
                label=f"Ø {number(2*g.outer_radius)} · {number(abs(g.turn))}° · {g.count} passes"
                self.table.setCellWidget(r,0,button(label,lambda checked=False,j=i:self.croquer(side,j)))
                continue
            sense=QComboBox()
            sense.addItems(["+","−"])
            sense.setCurrentIndex(int(a<0))
            for col,w in enumerate([spin(l,suffix=""),spin(180-abs(a),.1,179.9,"°"),sense]):
                self.table.setCellWidget(r,col,w)
                if col==0 and i+1 in arcs:
                    w.setValue(arcs[i+1].before)
                    w.setReadOnly(True)
                    w.setToolTip("Droit avant tangence · modifier dans Croquage")
                (w.currentIndexChanged if col==2 else w.valueChanged).connect(
                    lambda value,j=i,c=col:self.edit(j,c,value))
            self.table.setCellWidget(r,3,button("Arc",lambda checked=False,j=i:self.croquer(side,j)))

    def edit(self,index,col,value):
        self.finish()
        edge=self.edges[self.side.currentIndex()]
        length,turn=edge[index]
        if col==0:length=value
        elif col==1:turn=math.copysign(180-value,turn)
        else:turn=abs(turn)*(1-2*value)
        edge[index]=(length,turn)
        self.refresh()

    def projection_menu(self,side,index,pos):
        angle=math.radians(sum(t for _,t in self.edges[side][:index+1]))
        if min(abs(math.cos(angle)),abs(math.sin(angle)))<1e-6:
            self.info.setText("Sélectionner un pan incliné dans la coupe.")
            return
        menu=QMenu(self.section)
        menu.setStyleSheet("QMenu{background:#142231;color:white} QMenu::item{padding:7px 24px} QMenu::item:selected{background:#30526b}")
        for axis,title in (("x","X · Horizontale"),("y","Y · Verticale")):
            present=(side,index,axis) in self.projections
            action=menu.addAction(("Retirer " if present else "Ajouter ")+title)
            action.triggered.connect(lambda checked=False,a=axis:self.toggle_projection(side,index,a))
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(pos)

    def toggle_projection(self,side,index,axis="x"):
        self.projections.symmetric_difference_update({(side,index,axis)})
        self.finish()
        self.refresh()

    def reverse_fold(self,side,index):
        trial=[list(edge) for edge in self.edges]
        # Miroir de la branche autour du segment précédent.
        for j in range(index,len(trial[side])):
            length,turn=trial[side][j]
            trial[side][j]=(length,-turn)
        d=self.design
        try:
            from sheet_cut import cut_mesh
            new=BlankDesign(d.base,trial,d.t,d.material,d.v,trims=self.trims)
            cut_mesh(new,self.cuts,**self.corners)
        except (ValueError,ArithmeticError) as exc:
            self.info.setText(str(exc)+" · Sens conservé.")
            return
        self.finish()
        self.edges=trial
        with QSignalBlocker(self.side):
            self.side.setCurrentIndex(side)
        self.rows()
        self.section.setFocus()

    def remove(self,side,index):
        arc=group_at(self.design,side,index)
        first,last=(arc.start,arc.end) if arc else (index,index)
        count=last-first+1
        if any(len(c)>5 and c[-2]==side and first<=c[-1]<=last for c in self.cuts):
            self.info.setText("Retire d’abord les découpes attachées à ce pan.")
            return
        trial=[list(edge) for edge in self.edges]
        del trial[side][first:last+1]
        d=self.design
        try:
            BlankDesign(d.base,trial,d.t,d.material,d.v)
        except ValueError as exc:
            self.info.setText(str(exc)+" · Pli conservé.")
            return
        self.finish()
        updated={}
        for k,value in self.trims.items():
            parts=k.split("/")
            if parts[0]==str(side):
                if first<=int(parts[1])<=last:continue
                if int(parts[1])>last:parts[1]=str(int(parts[1])-count)
            updated["/".join(parts)]=value
        self.projections={(s,j-count*int(s==side and j>last),axis) for s,j,axis in self.projections if not (s==side and first<=j<=last)}
        self.cuts=[[*c[:-1],c[-1]-count] if len(c)>5 and c[-2]==side and c[-1]>last else c for c in self.cuts]
        self.trims=updated
        self.edges=trial
        with QSignalBlocker(self.side):
            self.side.setCurrentIndex(side)
        self.rows()

    def refresh(self):
        self.cancel_target()
        try:
            v=float(self.v.currentText().upper().replace("V","").replace(",","."))
            if not 0<v<=10000:
                raise ValueError("Ouverture V à vérifier")
            d=BlankDesign([f.value() for f in self.base],self.edges,self.t.value(),self.mat.currentText(),v,trims=self.trims,trial_k=self.trial_k)
            d.step_mesh=self.step_mesh
            d.preferred_punch=self.preferred_punch
            self.design=d
            self.history.record()
            from tool_angles import common_tools,SPRING_HIGH,SPRING_DEFAULT
            delta=SPRING_HIGH.get(d.material,SPRING_DEFAULT)[0]
            text,issue=common_tools(d,self.inventory[self.machine.currentIndex()],delta)
            self.recommendation.setText(text)
            self.recommendation.setStyleSheet("color:"+("#ffbc60" if issue else "#b1d6fa"))
            for i in range(2):
                if abs(self.sections[i])>d.base[1-i]/2:
                    self.sections[i]=0
            self.result.setText(f"Développé  {number(d.flat[0])} × {number(d.flat[1])} mm\n{d.n} pli(s)   ·   {len(self.cuts)} découpe(s)")
            warning=" · Capacité dépassée" if any(e and sum(d.half[1-i//2])>float(self.machine.currentData()) for i,e in enumerate(self.edges)) else ""
            corner=""
            if any(d.edges[:2]) and any(d.edges[2:]):
                relief={"none":"sans découpe","round":"rond","slot":"fente"}[self.corners["relief"]]
                corner=f"\nJeu {number(self.corners['gap'])} mm · {relief}"
            self.note.setText(d.note+warning+corner+"\nRayon estimé · effort et collisions non validés")
        except (ValueError,ArithmeticError) as exc:
            self.design=None
            self.recommendation.clear()
            self.result.setText("V à compléter" if "float" in str(exc) else str(exc))
            self.note.setText("")
        if self.cutpick.count()!=len(self.cuts) or any(self.cutpick.itemData(i)!=c[0] for i,c in enumerate(self.cuts)):
            self.cutpick.clear()
            for i,c in enumerate(self.cuts):
                target=c[-2:] if len(c)>5 else None
                self.cutpick.addItem(("Trou " if c[0]=="circle" else "Rectangle ")+str(i+1)+" · "+cut_label(target),c[0])
            self.cutpick.setCurrentIndex(len(self.cuts)-1)
        for field in (self.cutpick,self.cotecut):field.setVisible(bool(self.cuts))
        for b in self.output_buttons:b.setEnabled(self.design is not None)
        self.queue_views()
        self.plan.update()
        self.section.update()

    def save(self,*,save_as=False):
        d=self.design
        if not d:return
        path=self.design_path
        if not path or save_as:
            initial=path or (self.rep.text().strip() or "Tole")+".json"
            path,_=QFileDialog.getSaveFileName(self,"Enregistrer sous",initial,"Tôle (*.json)")
        if not path:return
        payload=dict(print_layout=self.print_layout,exports=self.exports,sections=self.sections,projections=sorted(self.projections),rep=self.rep.text(),trims=self.trims,corners=self.corners,tangent=True,base=d.base.tolist(),edges=self.edges,t=d.t,v=d.v,material=d.material,cuts=self.cuts,machine=self.machine.currentText())
        if self.step_mesh:payload["step_mesh"]=self.step_mesh
        if self.preferred_punch:payload["preferred_punch"]=self.preferred_punch
        if d.trial_k is not None:payload["trial_k"]=d.trial_k
        f=QSaveFile(path)
        data=json.dumps(payload,ensure_ascii=False).encode()
        if not f.open(QIODevice.OpenModeFlag.WriteOnly) or f.write(data)!=len(data) or not f.commit():
            QMessageBox.warning(self,"Enregistrement",f.errorString())
            return
        self.set_design_path(path)
        self.info.setText("Enregistré · "+self.design_path)

    def set_design_path(self,path):
        self.design_path=str(Path(path).absolute())
        self.setWindowTitle(f"Créer tôle · {Path(path).name} · JHR Bend Simulator")

    def load(self):
        path,_=QFileDialog.getOpenFileName(self,"Ouvrir","","Tôle (*.json)")
        if path:self.load_design(path)

    def load_design(self,path,*,strict=False,import_data=None):
        try:
            data=json.loads(Path(path).read_bytes()) if import_data is None else dict(import_data)
            layout=data.pop("print_layout",{})
            exports=data.pop("exports",{})
            sections=list(map(float,data.pop("sections",[0.,0.])))
            if len(sections)!=2 or not all(map(math.isfinite,sections)):raise ValueError("Coupes invalides")
            if not isinstance(layout,dict) or not isinstance(exports,dict):raise ValueError("Mise en page invalide")
            projections={(i,j,axis) for i,j,*args in data.pop("projections",[])
                         for axis in (args or ["x"]) if axis in ("x","y") and 0<=i<4 and 0<=j<len(data["edges"][i])}
            rep=str(data.pop("rep","") or Path(path).stem)
            name=data.pop("machine")
            cuts=data.pop("cuts")
            corners=data.pop("corners",dict(gap=1.,relief="none",size=3.,depth=5.))
            if set(corners)!={"gap","size","depth","relief"} or corners["relief"] not in ("none","round","slot") or any(not 0<corners[k]<=1000 for k in ("gap","size","depth")):
                raise ValueError("Paramètres de coin invalides.")
            tangent=data.pop("tangent",False)
            d=BlankDesign(**data)
            if not tangent and any(abs(a)>90 for edge in d.edges for _,a in edge):
                # Conserver la forme des anciens profils cotés à l'intersection fictive.
                for side,edge in enumerate(d.edges):
                    for i,(_,a) in enumerate(edge):
                        if abs(a)<=90:continue
                        correction=(d.r+d.t)*(math.tan(math.radians(abs(a)/2))-1)
                        if i==0:data["base"][side//2]-=correction
                        else:edge[i-1][0]-=correction
                        edge[i][0]-=correction
                d=BlankDesign(**data)
            if len(d.edges)!=4 or len(d.base)!=2 or d.material not in MATERIALS or not all(valid_cut(c,d) for c in cuts):
                raise ValueError("Tôle invalide")
        except Exception as exc:
            if strict:raise
            QMessageBox.warning(self,"Ouverture",str(exc))
            return
        self.finish()
        self.plan.reset()
        self.history.busy=True
        self.step_mesh=d.step_mesh
        self.preferred_punch=d.preferred_punch
        self.trial_k=d.trial_k
        self.edges=d.edges
        self.projections=projections
        self.rep.setText(rep)
        self.trims=d.trims
        self.corners=corners
        self.cuts=[]
        self.direction=[1,1]
        self.sections=sections
        self.print_layout=layout
        self.exports=exports
        self.tool()
        for w,val in zip([*self.base,self.t],[*d.base,d.t]):
            w.setValue(val)
        self.cuts=cuts
        self.mat.setCurrentText(d.material)
        self.v.setCurrentText(str(d.v))
        self.machine.setCurrentIndex(max(0,self.machine.findText(name)))
        self.history.past.clear()
        self.history.future.clear()
        self.history.current=None
        self.history.busy=False
        self.rows()
        if import_data is None:self.set_design_path(path)
        else:
            self.design_path=None
            self.choose_v()
            self.refresh()

    def corner_dialog(self):
        dialog=QDialog(self)
        dialog.setWindowTitle("Coins du bac")
        dialog.setMinimumWidth(410)
        form=QFormLayout(dialog)
        note=QLabel("Réglage commun aux coins où deux ailes se rejoignent. Le jeu est mesuré entre les arêtes intérieures des ailes à 90°.")
        note.setWordWrap(True)
        form.addRow(note)
        gap=spin(self.corners["gap"],.01,1000)
        form.addRow("Jeu entre ailes",gap)
        relief=QComboBox()
        for name,value in [("Aucun","none"),("Rond","round"),("Fente progressive","slot")]:
            relief.addItem(name,value)
        relief.setCurrentIndex(relief.findData(self.corners["relief"]))
        form.addRow("Dégagement",relief)
        label=QLabel()
        size=spin(self.corners["size"],.01,1000)
        depth=spin(self.corners["depth"],.01,1000)
        form.addRow(label,size)
        form.addRow("Profondeur",depth)
        def fields():
            label.setText("Diamètre" if relief.currentData()=="round" else "Largeur")
            form.setRowVisible(size,relief.currentData()!="none")
            form.setRowVisible(depth,relief.currentData()=="slot")
        fields()
        relief.currentIndexChanged.connect(fields)
        def options():
            return dict(gap=gap.value(),relief=relief.currentData(),size=size.value(),depth=depth.value())
        def changed():
            self.queue_views(options=options())
        for control in (gap,size,depth):
            control.valueChanged.connect(changed)
        relief.currentIndexChanged.connect(changed)
        preview=QHBoxLayout()
        preview.addWidget(button("Voir à plat",lambda:self.show_preview(True,options(),dialog)))
        preview.addWidget(button("Voir plié",lambda:self.show_preview(False,options(),dialog)))
        form.addRow(preview)
        warning=QLabel("Valeurs d’essai. Vérifier le dégagement sur le développé avant fabrication.")
        warning.setWordWrap(True)
        form.addRow(warning)
        actions=QHBoxLayout()
        actions.addWidget(button("Annuler",dialog.reject))
        save=button("Appliquer",dialog.accept)
        save.setObjectName("primary")
        actions.addWidget(save)
        form.addRow(actions)
        if dialog.exec() and self.corners!=options():
            self.corners=options()
            self.refresh()
        for view in list(self.views.values()):
            if view.parentWidget() is dialog:view.close()
        self.queue_views()
        dialog.deleteLater()

    def queue_views(self,design=None,cuts=None,options=None):
        self.plan.preview_profile(design)
        if not self.views:return
        self.pending=(design if design is not None else self.design,
                      self.cuts if cuts is None else cuts,options or self.corners)
        if not self.live_timer.isActive():self.live_timer.start(45)

    def render_views(self):
        from sheet_cut import cut_mesh
        d,cuts,options=self.pending
        for key,view in list(self.views.items()):
            if not view.isVisible():continue
            label=view.layout().itemAt(0).widget()
            if d is None:
                label.setText("Dernier aperçu valide · "+self.result.text())
                view.signature=None
                continue
            signature=(repr(d.trims),tuple(d.base),repr(d.edges),d.r,d.t,d.v,d.material,repr(cuts),tuple(sorted(options.items())))
            try:
                if signature!=view.signature:
                    mesh=cut_mesh(d,cuts,progress=0 if key[1] else 1,**options)
                    if hasattr(view,"stretch"):
                        view.stretch.reset(d,mesh)
                    if hasattr(view,"unfold"):view.unfold.refresh(d,cuts,options)
                    else:view.update_mesh(mesh)
                elif hasattr(view,"stretch"):
                    view.stretch.d=d
                text="À plat" if key[1] else "Plié"
                if d is not self.design or cuts is not self.cuts:text+=" · en cours de tracé"
                label.setText(f"{text} · Développé {number(d.flat[0])} × {number(d.flat[1])} mm · {d.n} pli(s) · {len(cuts)} découpe(s)")
                view.signature=signature
            except Exception as exc:
                view.signature=None
                label.setText("Dernier aperçu valide · "+str(exc))

    def show_preview(self,flat=False,options=None,parent=None,embedded=False):
        from vue_piece import PartView
        try:
            from sheet_cut import cut_mesh
            key=(id(parent or self),bool(flat))
            if key in self.views and self.views[key].isVisible():
                self.preview=self.views[key]
                self.preview.raise_()
                self.queue_views(options=options)
                return
            settings=options or self.corners
            mesh=cut_mesh(self.design,self.cuts,progress=0 if flat else 1,**settings)
            view=PartView(Path("Créer tôle"),mesh,self.dock if embedded else (parent or self),embedded)
            if embedded:
                self.dock.setWidget(view)
                view.layout().setContentsMargins(0,0,0,0)
                view.layout().setSpacing(2)
                view.layout().itemAt(0).widget().hide()
                view.canvas.cube_size=72
                view.canvas.setMinimumSize(140,90)
                view.setStyleSheet("QPushButton{padding:4px} QDoubleSpinBox{padding:3px}")
            view.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            view.layout().itemAt(0).widget().setText(("À plat · " if flat else "Plié · ")+self.result.text().replace("\n"," · "))
            if flat and self.cuts:
                view.layout().insertWidget(1,QLabel("Découpes reportées sur le développé · à contrôler avant fabrication."))
            if flat:
                camera=view.canvas.renderer.GetActiveCamera()
                camera.SetPosition(0,0,1)
                camera.SetFocalPoint(0,0,0)
                camera.SetViewUp(0,1,0)
                camera.ParallelProjectionOn()
                view.canvas.renderer.ResetCamera()
            if not flat and parent is None:
                from stretch import Stretch
                view.stretch=Stretch(self,view,mesh,spin)
                def project_stretch(*_):
                    st=view.stretch
                    if st.pending and st.toggle.isChecked():
                        self.plan.preview_profile(*st.live)
                    elif not self.sketch:
                        self.plan.preview_profile(None)
                view.stretch.amount.valueChanged.connect(project_stretch)
                view.stretch.toggle.toggled.connect(project_stretch)
                if embedded:
                    st=view.stretch
                    home=view.layout().itemAt(1).widget()
                    actions=view.layout().itemAt(2).layout()
                    actions.addWidget(home)
                    st.feedback=self.info
                    from sheet_unfold import Unfold
                    from sheet_ribbon import preview_ribbon
                    view.unfold=Unfold(self,view,actions)
                    preview_ribbon(view,actions,home)
            if not flat:
                from sheet_contacts import ContactOverlay
                view.contacts=ContactOverlay(view)
                view.contacts.refresh(mesh)
            self.preview=view
            view.signature=None
            self.views[key]=view
            def forget():
                if self.views.get(key) is view:self.views.pop(key,None)
            view.destroyed.connect(forget)
            view.show()
        except Exception as exc:
            QMessageBox.warning(self,"Géométrie",str(exc))
