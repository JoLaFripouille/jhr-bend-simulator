"""Coupe YZ des géométries affichées, position X mémorisée par poste."""
import numpy as np
from PySide6.QtCore import QTimer, QEvent, Qt, QPointF, QSignalBlocker
from PySide6.QtGui import QPainter, QPainterPath, QColor, QPen
from PySide6.QtWidgets import (QBoxLayout,QWidget,QHBoxLayout,QVBoxLayout,QComboBox,QDoubleSpinBox,
                               QPushButton,QLabel,QCheckBox)
from vtkmodules.vtkCommonDataModel import vtkPlane
from vtkmodules.util.numpy_support import vtk_to_numpy
from vtkmodules.vtkCommonTransforms import vtkTransform
from vtkmodules.vtkFiltersCore import vtkCutter,vtkStripper,vtkCleanPolyData
from vtkmodules.vtkFiltersGeneral import vtkTransformPolyDataFilter
from vtkmodules.vtkFiltersSources import vtkPlaneSource
from vtkmodules.vtkRenderingCore import vtkActor,vtkPolyDataMapper,vtkTextActor,vtkCellPicker,vtkRenderer
from vtkmodules.vtkRenderingAnnotation import vtkAxesActor


def reference_axes(inside,opening,thickness):
    """Deux demi-droites sur la fibre médiane, en appui sur les lèvres du V."""
    a=np.deg2rad((180-inside)/2)
    origin=QPointF(0,thickness/(2*np.cos(a))-opening/2*np.tan(a))
    return origin,[QPointF(sign*np.cos(a),np.sin(a)) for sign in (-1,1)]


def finger_projection(group):
    """Silhouette YZ locale. Les doigts se déplacent ensuite en translation seule."""
    outline=QPainterPath()
    for actor in group:
        matrix=actor.GetMatrix()
        _,y,z=actor.GetPosition()
        mapper=actor.GetMapper()
        mapper.Update()
        mesh=mapper.GetInput()
        for i in range(mesh.GetNumberOfCells()):
            points=mesh.GetCell(i).GetPoints()
            face=QPainterPath()
            for j in range(points.GetNumberOfPoints()):
                _,u,v,_=matrix.MultiplyPoint((*points.GetPoint(j),1))
                (face.lineTo if j else face.moveTo)(round(u-y,5),round(v-z,5))
            face.closeSubpath()
            box=face.boundingRect()
            if box.width() and box.height():
                outline=outline.united(face)
    return outline.simplified()


class Slice(QWidget):
    def __init__(self,trial,follow):
        super().__init__()
        self.trial=trial
        self.follow=follow
        self.setMinimumHeight(140)
        self.setToolTip("Molette pour zoomer · Glisser pour déplacer · Double clic pour recadrer")
        self.reference=None
        self.alert=None
        self.zoom=1.
        self.pan=QPointF()
        self.plane=vtkPlane()
        self.plane.SetNormal(1,0,0)
        self.items=[]
        self.paths={}
        self.gauges=[(group[0],finger_projection(group)) for group in trial.fingers]
        for actor in trial.renderer.GetActors():
            if actor.GetTexture():
                continue
            transform=vtkTransform()
            transform.SetMatrix(actor.GetMatrix())
            world=vtkTransformPolyDataFilter()
            world.SetTransform(transform)
            world.SetInputConnection(actor.GetMapper().GetInputConnection(0,0))
            cut=vtkCutter()
            if actor in trial.upper:
                # Déplacement du coulisseau en Z seulement. Couper en local et
                # translater le contour 2D évite de recouper les bigornes à chaque image.
                cut.SetInputConnection(actor.GetMapper().GetInputConnection(0,0))
            else:
                cut.SetInputConnection(world.GetOutputPort())
            cut.SetCutFunction(self.plane)
            clean=vtkCleanPolyData()
            clean.SetInputConnection(cut.GetOutputPort())
            clean.ToleranceIsAbsoluteOn()
            clean.SetAbsoluteTolerance(0.)
            strip=vtkStripper()
            if actor is trial.sheet:
                # Le maillage STEP partage déjà ses sommets et est en coordonnées monde.
                cut.SetInputData(trial.mesh)
                strip.SetInputConnection(cut.GetOutputPort())
            else:
                strip.SetInputConnection(clean.GetOutputPort())
            strip.JoinContiguousSegmentsOn()
            if actor is trial.sheet:
                self.sheet_cut=strip
            self.items.append((actor,transform,strip))
        self.items.sort(key=lambda item:item[0] is getattr(trial,"contact",None))
        self.x=0

    def station_tools(self):
        """Le plan de coupe peut traverser un autre poste que le pli actif."""
        layout=getattr(self.trial.part,"layout",None)
        tools=getattr(layout,"tools",None)
        if tools:
            for (start,sizes),pair in zip(layout.stations,tools):
                if start<=self.x<start+sum(sizes):
                    return pair

    def opening(self):
        tools=self.station_tools()
        return tools[3] if tools else self.trial.opening

    def nearest_gauge(self):
        i=min(range(len(self.gauges)),key=lambda n:abs(self.gauges[n][0].GetPosition()[0]-self.x))
        nose,outline=self.gauges[i]
        _,y,z=nose.GetPosition()
        left,right=nose.GetBounds()[:2]
        return i+1,not left<=self.x<=right,outline.translated(y,z)

    def paint_gauge(self,p):
        _,projected,path=self.nearest_gauge()
        if projected:
            p.save()
            p.setPen(QPen(QColor("#78ddff"),0,Qt.PenStyle.DashLine))
            p.fillPath(path,QColor(70,174,208,92))
            p.drawPath(path)
            p.restore()

    def auto_frame(self):
        contact=getattr(self.trial,"contact",None)
        if contact and contact.GetVisibility():
            lo,hi,y0,y1,z0,z1=contact.GetBounds()
            if lo<=self.x<=hi:
                scale=min(self.width()/max(60,y1-y0+40),self.height()/max(65,z1-z0+30))
                self.zoom=scale*650/max(1,min(self.height(),self.width()*1.23))
                self.pan=QPointF(-(y0+y1)*scale/2,(z0+z1)*scale/2)
                return
        if self.alert:
            self.zoom=14.
            self.pan=QPointF()
            return
        trial=self.trial
        if trial.part is None or not hasattr(trial,"stops"):
            self.zoom=1.
            self.pan=QPointF()
            return
        # Réserver dès l'approche la place du retrait pour garder une vue stable.
        left=trial.stops[:,1].min()-65-86
        right=max(90,self.opening()*3)
        scale=min(.93*self.width()/(right-left),self.height()/240)
        self.zoom=scale*650/min(self.height(),self.width()*1.23)
        self.pan=QPointF(-.5*(left+right)*scale,0)

    def wheelEvent(self,event):
        if not event.angleDelta().y():
            return
        self.follow.setChecked(False)
        z=max(.02,min(45,self.zoom*1.2**(event.angleDelta().y()/120)))
        q=event.position()-QPointF(self.width()/2,self.height()*.59)
        self.pan=q+(self.pan-q)*(z/self.zoom)
        self.zoom=z
        self.update()

    def mousePressEvent(self,event):
        self.last=event.position()

    def mouseMoveEvent(self,event):
        if not event.buttons() or event.position()==self.last:
            return
        self.follow.setChecked(False)
        self.pan+=event.position()-self.last
        self.last=event.position()
        self.update()

    def mouseDoubleClickEvent(self,event):
        self.follow.setChecked(True)
        self.update()

    def edge_warning(self,trial,output):
        i,t,_=getattr(trial,"phase",(-1,0,0))
        self.reference=None
        if i>=0 and t<=90 and trial.inside_angle<=trial.target_inside+1e-6:
            lo,hi=trial.sections.active_span(i)
            if lo<=self.x<=hi and output.GetNumberOfPoints():
                self.reference=(trial.target_inside,trial.inside_angle,self.opening(),trial.part.thickness)
        warning=None
        if i>=0 and trial.order[i] in (0,2) and 20<t<=90 and trial.sections.spans[1][0]<=self.x<=trial.sections.spans[1][1] and output.GetNumberOfPoints():
            # Sur les deux retours de M01, le bord libre est côté Y négatif.
            yz=vtk_to_numpy(output.GetPoints().GetData())[:,1:]
            y,z=yz[yz[:,0].argmin()]
            if -self.opening()/2<y<0 and z<-.001:
                warning=(i+1,y,z)
        self.alert=warning

    def contour(self,strip):
        strip.Update()
        out=strip.GetOutput()
        stamp=out.GetMTime()
        cached=self.paths.get(strip)
        if cached is not None and cached[0]==stamp:
            return cached[1]
        path=QPainterPath()
        for n in range(out.GetNumberOfCells()):
            pts=out.GetCell(n).GetPoints()
            path.moveTo(*pts.GetPoint(0)[1:])
            for j in range(1,pts.GetNumberOfPoints()):
                path.lineTo(*pts.GetPoint(j)[1:])
        self.paths[strip]=(stamp,path)
        return path

    def paintEvent(self,event):
        if self.follow.isChecked():
            self.auto_frame()
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(),QColor("#0c1721"))
        p.translate(self.width()/2+self.pan.x(),self.height()*.59+self.pan.y())
        scale=self.zoom*min(self.height(),self.width()*1.23)/650
        p.scale(scale,-scale)
        p.setPen(QPen(QColor("#5c778a"),0,Qt.PenStyle.DashLine))
        p.drawLine(0,-4000,0,4000)
        p.drawLine(-4000,0,4000,0)
        if not self.alert:
            self.paint_gauge(p)
        for actor,tr,strip in self.items:
            if not actor.GetVisibility():continue
            bounds=actor.GetBounds()
            if not bounds[0]<=self.x<=bounds[1]:
                continue
            if actor.GetMatrix().GetMTime()>tr.GetMTime():
                tr.SetMatrix(actor.GetMatrix())
            path=self.contour(strip)
            if actor in self.trial.upper:
                if actor.GetScale()[1]<0:
                    from PySide6.QtGui import QTransform
                    path=QTransform.fromScale(-1.,1.).map(path)
                path=path.translated(0,actor.GetPosition()[2])
            # La matière et les alertes changent indépendamment de la coupe.
            color=QColor.fromRgbF(*actor.GetProperty().GetColor())
            p.fillPath(path,color)
            p.setPen(QPen(color.lighter(140),0))
            p.drawPath(path)
        if self.reference:
            target,current,v,e=self.reference
            pivot,rays=reference_axes(target,v,e)
            p.save()
            for color,width in (("#102337",3.0),("#37e6e1",1.5)):
                pen=QPen(QColor(color),width)
                pen.setCosmetic(True)
                pen.setDashPattern([x/width for x in (14,4,3,4)])
                p.setPen(pen)
                for ray in rays:
                    p.drawLine(pivot,pivot+ray*4000)
            p.resetTransform()
            p.fillRect(0,self.height()-24,self.width(),24,QColor("#102337"))
            p.setPen(QColor("#37e6e1"))
            p.drawText(6,self.height()-6,f"Cible {target:g}° · Int. {current:.1f}° · Δ {current-target:+.1f}°".replace(".",","))
            p.restore()
        if self.alert:
            number,y,z=self.alert
            pos=p.transform().map(QPointF(y,z))
            axis=p.transform().map(QPointF(0,0))
            p.resetTransform()
            red=QColor("#ff695b")
            p.setPen(QPen(red,1,Qt.PenStyle.DashLine))
            p.drawLine(QPointF(0,axis.y()),QPointF(self.width(),axis.y()))
            p.setPen(QPen(red,2))
            p.drawEllipse(pos,6,6)
            p.save()
            p.translate(pos)
            triangle=QPainterPath(QPointF(0,-32))
            triangle.lineTo(12,-11)
            triangle.lineTo(-12,-11)
            triangle.closeSubpath()
            ink=QColor("#301b12")
            p.setPen(QPen(ink,1.5))
            p.setBrush(QColor("#ffcb53"))
            p.drawPath(triangle)
            p.setPen(QPen(ink,3,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
            p.drawLine(0,-24,0,-19)
            p.drawPoint(0,-15)
            p.restore()
            p.fillRect(0,0,self.width(),26,QColor("#912f29"))
            p.setPen(QColor("white"))
            p.drawText(7,18,f"Pli {number} · Sous appui de {-z:.2f} mm".replace(".",","))
        p.end()


class Sections(QWidget):
    spans=((1355,1500),(-1500,1090))
    def __init__(self,trial):
        super().__init__()
        self.trial=trial
        self.canvas=trial.canvas
        self.r=trial.renderer
        self.saved=[1427.5,-205.]
        self.names=["A","B"]
        self.serial=3
        self.group=0
        self.drag=False
        self.panes=QVBoxLayout(self)
        self.panes.setContentsMargins(0,0,0,0)
        box=self.controls=QVBoxLayout()
        from PySide6.QtWidgets import QSizePolicy
        toolbar=QWidget()
        toolbar.setLayout(box)
        toolbar.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Fixed)
        self.panes.addWidget(toolbar)
        box.setContentsMargins(0,0,0,0)
        self.mode=QComboBox()
        self.mode.addItems(["Suivre le pli","A   ·   145 mm","B   ·   2 590 mm"])
        self.mode.setStyleSheet("QComboBox{background:#30475a;padding:4px}")
        self.title=QLabel()
        row=QHBoxLayout()
        row.addWidget(self.title)
        row.addWidget(self.mode,1)
        box.addLayout(row)
        self.follow=QCheckBox("Suivi 2D")
        self.follow.setChecked(True)
        self.follow.setToolTip("Cadrer le pli et la butée · Double clic dans la coupe pour réactiver")
        self.slice=Slice(trial,self.follow)
        self.follow.toggled.connect(lambda _: self.slice.update())
        self.panes.addWidget(self.slice,1)
        row=QHBoxLayout()
        self.place=QPushButton("Placer")
        self.place.setCheckable(True)
        self.place.setToolTip("Cliquer sur un outil ou faire glisser le repère de coupe")
        row.addWidget(self.place)
        self.x=QDoubleSpinBox()
        self.x.setPrefix("X  ")
        self.x.setSuffix(" mm")
        self.x.setDecimals(1)
        self.x.setSingleStep(1)
        self.x.setKeyboardTracking(False)
        row.addWidget(self.x,1)
        box.addLayout(row)
        row=QHBoxLayout()
        self.add=QPushButton("+ Coupe")
        self.add.clicked.connect(self.add_cut)
        row.addWidget(self.add)
        self.remove=QPushButton("Retirer")
        self.remove.clicked.connect(self.remove_cut)
        row.addWidget(self.remove)
        row.addWidget(self.follow)
        box.addLayout(row)
        self.mode.currentIndexChanged.connect(self.select)
        self.x.valueChanged.connect(self.move_plane)
        source=vtkPlaneSource()
        source.SetOrigin(0,-190,-190)
        source.SetPoint1(0,190,-190)
        source.SetPoint2(0,-190,445)
        mapper=vtkPolyDataMapper()
        mapper.SetInputConnection(source.GetOutputPort())
        self.plane=vtkActor()
        self.plane.SetMapper(mapper)
        self.plane.GetProperty().SetColor(.2,.87,1)
        self.plane.GetProperty().SetOpacity(.27)
        self.plane.GetProperty().EdgeVisibilityOn()
        self.plane.PickableOff()
        self.plane.VisibilityOff()
        self.r.AddActor(self.plane)
        self.positions={}
        self.markers=[self.new_marker(name) for name in self.names]
        self.pending=QTimer(self)
        self.pending.setSingleShot(True)
        self.pending.timeout.connect(self.canvas.GetRenderWindow().Render)
        self.picker=vtkCellPicker()
        self.picker.PickFromListOn()
        for actor in self.r.GetActors():
            if actor.GetPickable():
                self.picker.AddPickList(actor)
        self.place.toggled.connect(self.preview)
        self.canvas.installEventFilter(self)
        self.canvas.setMouseTracking(True)
        self.axes=vtkRenderer()
        self.axes.SetLayer(1)
        self.axes.InteractiveOff()
        self.axes.AddActor(vtkAxesActor())
        self.axes.GetActiveCamera().ParallelProjectionOn()
        self.axes.GetActiveCamera().SetParallelScale(1.38)
        win=self.canvas.GetRenderWindow()
        win.AddRenderer(self.axes)
        win.AddObserver("StartEvent",self.sync)
        self.select()

    def new_marker(self,name):
        marker=vtkTextActor()
        font=marker.GetTextProperty()
        font.SetFontSize(16)
        font.SetBold(True)
        font.SetColor(.35,.91,1)
        font.SetBackgroundColor(.03,.11,.17)
        font.SetBackgroundOpacity(.9)
        font.SetJustificationToCentered()
        marker.PickableOff()
        self.r.AddViewProp(marker)
        marker.SetInput(f" {name} | {name} ")
        return marker

    def add_cut(self):
        self.trial.stop()
        name=chr(64+self.serial) if self.serial<=26 else str(self.serial)
        self.serial+=1
        self.names.append(name)
        self.markers.append(self.new_marker(name))
        self.saved.append(self.x.value() if self.saved else (self.trial.station_center(self.trial.index)))
        self.mode.addItem(name)
        self.mode.setCurrentIndex(len(self.saved))
        self.place.setChecked(True)

    def remove_cut(self):
        if self.group<0:
            return
        self.place.setChecked(False)
        index=self.group
        self.r.RemoveViewProp(self.markers.pop(index))
        self.saved.pop(index)
        self.names.pop(index)
        with QSignalBlocker(self.mode):
            self.mode.removeItem(index+1)
            self.mode.setCurrentIndex(0)
        self.select()

    def sync(self,win,event):
        w,h=win.GetSize()
        if not w or not h:
            return
        cam=self.r.GetActiveCamera()
        axis=self.axes.GetActiveCamera()
        axis.SetPosition(*(-5*np.array(cam.GetDirectionOfProjection())))
        axis.SetViewUp(*cam.GetViewUp())
        size=105*self.canvas.devicePixelRatioF()
        self.axes.SetViewport(0,0,size/w,size/h)
        self.handle_z=self.trial.upper[0].GetPosition()[2]+292
        self.positions.clear()
        ratio=self.canvas.devicePixelRatioF()
        for i,(marker,value) in enumerate(zip(self.markers,self.saved)):
            self.r.SetWorldPoint(value,0,self.handle_z,1)
            self.r.WorldToDisplay()
            x,y,z=self.r.GetDisplayPoint()
            visible=0<=z<=1 and 0<=x<w and y>=0
            marker.SetVisibility(visible)
            if not visible:
                continue
            y=min(y,h-26*ratio)
            while any(abs(x-px)<55*ratio and abs(y+8-py)<24*ratio for px,py in self.positions.values()):
                y-=26*ratio
            marker.SetDisplayPosition(round(x),round(y))
            self.positions[i]=np.array([x,y+8])

    def resizeEvent(self,event):
        super().resizeEvent(event)
        direction=QBoxLayout.Direction
        # Les trois groupes restent au-dessus de la coupe, même en mode large.
        needed=sum(self.controls.itemAt(i).minimumSize().width() for i in range(3))
        self.controls.setDirection(direction.LeftToRight if self.width()>=needed+2*self.controls.spacing()+20 else direction.TopToBottom)

    def active_span(self,i):
        if getattr(self.trial.part,"layout",None) is not None:
            return self.spans[self.trial.station_index(max(i,0))]
        return self.spans[int(i>=2)]

    def remount(self):
        layout=getattr(self.trial.part,"layout",None)
        stations=self.trial.stations if layout is not None else reversed(self.trial.stations)
        self.spans=[(x,x+sum(group)) for x,group in stations]
        if len(self.spans)==1:self.spans*=2
        # Garder les coupes personnelles en place et ajuster uniquement les
        # repères automatiques des postes supplémentaires.
        extra=[f"P{i+1}" for i in range(2,len(self.spans))]
        with QSignalBlocker(self.mode):
            for idx in reversed(range(len(self.names))):
                name=self.names[idx]
                if name.startswith("P") and name[1:].isdigit() and name not in extra:
                    self.r.RemoveViewProp(self.markers.pop(idx))
                    self.saved.pop(idx)
                    self.names.pop(idx)
                    self.mode.removeItem(idx+1)
            for name in extra:
                if name not in self.names:
                    self.names.append(name)
                    self.markers.append(self.new_marker(name))
                    self.saved.append(0.)
                    self.mode.addItem(name)
        self.limits=dict(zip(["A","B",*extra],self.spans))
        for idx,name in enumerate(self.names):
            if name in self.limits:
                lo,hi=self.limits[name]
                self.saved[idx]=(lo+hi)/2
                self.mode.setItemText(idx+1,f"{name}   ·   {hi-lo:g} mm")
        old=self.slice
        self.slice=Slice(self.trial,self.follow)
        self.slice.zoom,self.slice.pan=old.zoom,old.pan
        self.panes.replaceWidget(old,self.slice)
        old.hide()
        old.deleteLater()
        self.picker.InitializePickList()
        for actor in self.r.GetActors():
            if actor.GetPickable():
                self.picker.AddPickList(actor)

    def select(self,*_):
        self.group=self.mode.currentIndex()-1
        if self.group<0 and self.saved:
            lo,hi=self.active_span(self.trial.index)
            self.group=next((i for i,x in enumerate(self.saved) if lo<=x<=hi),0)
            if getattr(self.trial.part,"layout",None) is not None:
                # Suivre le centre effectif du pli, parfois décalé dans le poste.
                idx=next((k for k,name in enumerate(self.names) if self.limits.get(name)==(lo,hi)),None)
                if idx is not None:
                    self.group=idx
                    self.saved[idx]=self.trial.station_center(max(self.trial.index,0))
        for widget in (self.remove,self.place,self.x,self.mode):
            widget.setEnabled(bool(self.saved))
        if not self.saved:
            self.slice.hide()
            self.title.setText("Aucune coupe")
            self.canvas.GetRenderWindow().Render()
            return
        for i,marker in enumerate(self.markers):
            marker.GetTextProperty().SetColor(*((.35,.91,1) if i==self.group else (.85,.86,.89)))
        label=self.names[self.group]
        limits=getattr(self,"limits",{"A":self.spans[0],"B":self.spans[1]})
        with QSignalBlocker(self.x):
            self.x.setRange(*limits.get(label,(-1500,1500)))
            self.x.setValue(self.saved[self.group])
        self.move_plane(self.x.value())

    def move_plane(self,x):
        self.saved[self.group]=x
        if self.names[self.group] not in getattr(self,"limits",("A","B")) and not self.place.isChecked():
            self.mode.setItemText(self.group+1,f"{self.names[self.group]}   ·   {x:g} mm")
        self.plane.SetPosition(x,0,0)
        # Éviter la double section sur les jonctions entre deux segments.
        self.slice.x=x+(-.0001 if x==self.x.maximum() else .0001)
        self.slice.plane.SetOrigin(self.slice.x,0,0)
        pair=self.slice.station_tools()
        label="Coupe "+self.names[self.group]
        if pair:
            punch,angle,die,v=pair
            label+=f" · V{v:g}"
            self.title.setToolTip(f"{punch} · {die} · V{v:g} {angle:g}°")
        else:
            self.title.setToolTip("")
        self.title.setText(label)
        if self.place.isChecked():
            if not self.pending.isActive():
                self.pending.start(16)
            return
        self.refresh()
        self.canvas.GetRenderWindow().Render()

    def refresh(self):
        if not self.saved:
            return
        if self.trial.part is None:
            self.slice.show()
            self.slice.update()
            return
        cut=self.slice.sheet_cut
        cut.Update()
        self.slice.edge_warning(self.trial,cut.GetOutput())
        present=cut.GetOutput().GetNumberOfLines()>0
        visible=present or self.slice.station_tools() is not None
        self.slice.setVisible(visible)
        if visible:
            self.slice.update()

    def preview(self,on):
        self.pending.stop()
        self.plane.SetVisibility(on)
        if not on and self.saved:
            self.move_plane(self.x.value())
        self.canvas.setCursor(Qt.CursorShape.CrossCursor if on else Qt.CursorShape.ArrowCursor)
        if on:
            self.canvas.GetRenderWindow().Render()

    def eventFilter(self,obj,event):
        kind=event.type()
        if kind not in (QEvent.Type.MouseButtonPress,QEvent.Type.MouseMove,QEvent.Type.MouseButtonRelease):
            return False
        if not self.saved:
            return False
        ratio=self.canvas.devicePixelRatioF()
        x,y=event.position().x()*ratio,(self.canvas.height()-1-event.position().y())*ratio
        if kind==QEvent.Type.MouseButtonPress and event.button()==Qt.MouseButton.LeftButton:
            if not self.place.isChecked():
                distance,index=min(((np.linalg.norm(pos-[x,y]),i) for i,pos in self.positions.items()),default=(float("inf"),-1))
                if distance>24*ratio:
                    return False
                self.mode.setCurrentIndex(index+1)
            self.from_marker=not self.place.isChecked()
            self.drag=True
            self.start=np.array([x,y])
            self.start_x=self.x.value()
            self.place.setChecked(True)
        elif kind==QEvent.Type.MouseButtonRelease and self.drag:
            self.drag=False
            self.place.setChecked(False)
            return True
        elif kind!=QEvent.Type.MouseMove or not self.place.isChecked():
            return False
        if self.drag and self.from_marker:
            self.r.SetWorldPoint(self.start_x,0,self.handle_z,1)
            self.r.WorldToDisplay()
            origin=np.array(self.r.GetDisplayPoint()[:2])
            self.r.SetWorldPoint(self.start_x+100,0,self.handle_z,1)
            self.r.WorldToDisplay()
            vec=np.array(self.r.GetDisplayPoint()[:2])-origin
            if vec@vec>1:
                self.x.setValue(self.start_x+100*((np.array([x,y])-self.start)@vec)/(vec@vec))
            return True
        picker=self.picker
        if picker.Pick(x,y,0,self.r):
            value=picker.GetPickPosition()[0]
        else:
            self.r.SetWorldPoint(self.x.value(),0,self.handle_z,1)
            self.r.WorldToDisplay()
            self.r.SetDisplayPoint(x,y,self.r.GetDisplayPoint()[2])
            self.r.DisplayToWorld()
            q=self.r.GetWorldPoint()
            value=q[0]/q[3]
        self.x.setValue(value)
        return True
