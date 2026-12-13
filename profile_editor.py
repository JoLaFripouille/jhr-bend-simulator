"""Éditeur de profils 2D et de repères de pliage en millimètres."""
import json
import math
import os
from pathlib import Path
import numpy as np
from PySide6.QtCore import Qt, QPointF, QRectF, QSaveFile, QIODevice, Signal
from PySide6.QtGui import QPainter, QPen, QColor, QPainterPath, QPolygonF
from PySide6.QtWidgets import (QWidget,QDialog,QLabel,QLineEdit,QComboBox,QSpinBox,
    QPushButton,QListWidget,QCheckBox,QVBoxLayout,QHBoxLayout,QFileDialog,QMessageBox,
    QFormLayout,QInputDialog,QDoubleSpinBox)

LIBRARY=Path(os.environ.get("LOCALAPPDATA",Path.home()))/"JHR"/"BendSimulator"/"profils.json"


def library(path=LIBRARY):
    return json.loads(path.read_text("utf8")) if path.exists() else {}


def read_profile(filename):
    import ezdxf
    from ezdxf import units
    from ezdxf.path import make_path
    from ezdxf.disassemble import recursive_decompose
    doc=ezdxf.readfile(filename)
    scale=units.conversion_factor(doc.units,units.MM) if doc.units else 1.
    paths,anchors=[],[]
    elevation=None
    def xy(v):
        return [v.x*scale,v.y*scale]
    for e in recursive_decompose(doc.modelspace()):
        kind=e.dxftype()
        if kind not in ("LINE","ARC","CIRCLE","ELLIPSE","LWPOLYLINE","POLYLINE","SPLINE"):
            continue
        path=make_path(e)
        if not len(path):
            continue
        vertices=list(path.flattening(.02/scale,segments=8))
        if elevation is None:
            elevation=vertices[0].z
        if any(abs(v.z-elevation)*scale>.001 for v in vertices):
            raise ValueError("Exporter la coupe dans un seul plan XY.")
        points=[xy(p) for p in vertices]
        paths.append(points)
        if kind in ("CIRCLE","ARC","ELLIPSE"):
            anchors.append([xy(e.ocs().to_wcs(e.dxf.center)) if kind!="ELLIPSE" else xy(e.dxf.center),"Centre"])
        start=path.start
        anchors.append([xy(start),"Sommet"])
        for command in path:
            if command.type.name=="LINE_TO":
                anchors.append([xy((start+command.end)*.5),"Milieu"])
            anchors.append([xy(command.end),"Sommet"])
            start=command.end
    if not paths or not np.isfinite(np.vstack(paths)).all():
        raise ValueError("Aucun tracé 2D exploitable dans l’espace objet.")
    return dict(paths=paths,anchors=anchors,source=Path(filename).name,
                units="Converti en mm" if doc.units else "Sans unité · mm supposés")


def example():
    points=[[-50,40],[-37,40],[-29,30],[-21,40],[5,40],[18,23],[31,40],[50,40],
            [50,16],[31,0],[50,-16],[50,-40],[17,-40],[0,-19],[-17,-40],[-50,-40],
            [-50,-14],[-33,0],[-50,14],[-50,40]]
    anchors=[[p,"Sommet"] for p in points[:-1]]
    anchors.extend([[(x+u)/2,(y+v)/2],"Milieu"] for (x,y),(u,v) in zip(points,points[1:]))
    return dict(paths=[points],anchors=anchors,source="Exemple multi-V · fictif",units="mm")


class ProfileCanvas(QWidget):
    placed=Signal(object,object)
    info=Signal(str)

    def __init__(self):
        super().__init__()
        self.setMinimumSize(320,270)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.axes=[]
        self.active=-1
        self.start=self.cursor_xy=self.drag=None
        self.drawing=True
        self.snap=True
        self.zoom=1.
        self.pan=np.zeros(2)
        self.profile=None

    def load(self,profile):
        self.profile=profile
        paths=[np.array(p,float) for p in profile["paths"]]
        points=np.vstack(paths)
        lo,hi=points.min(axis=0),points.max(axis=0)
        self.mid=(lo+hi)/2
        self.extent=np.maximum(hi-lo,.01)
        self.nodes=np.array([p for p,_ in profile["anchors"]])
        self.a=np.vstack([p[:-1] for p in paths])
        self.ab=np.vstack([np.diff(p,axis=0) for p in paths])
        self.norm=np.maximum(1e-16,(self.ab*self.ab).sum(axis=1))
        self.shape=QPainterPath()
        for path in paths:
            self.shape.moveTo(*path[0])
            for point in path[1:]:
                self.shape.lineTo(*point)
        self.reset()

    def reset(self):
        self.zoom=1.
        self.pan=np.zeros(2)
        self.start=self.cursor_xy=None
        self.update()

    def scale(self):
        return self.zoom*min((self.width()-152)/self.extent[0],(self.height()-152)/self.extent[1])

    def screen(self,point):
        p=(np.asarray(point)-self.mid)*self.scale()*[1,-1]+self.pan+[self.width()/2,self.height()/2]
        return QPointF(*p)

    def model(self,pos):
        return self.mid+([pos.x()-self.width()/2,pos.y()-self.height()/2]-self.pan)*[1,-1]/self.scale()

    def pick(self,pos,free=False):
        q=self.model(pos)
        tol=11/self.scale()
        if self.snap and not free:
            dist=np.linalg.norm(self.nodes-q,axis=1)
            i=int(dist.argmin())
            if dist[i]<=tol:
                return self.nodes[i].copy(),self.profile["anchors"][i][1]
            t=np.clip(((q-self.a)*self.ab).sum(axis=1)/self.norm,0,1)
            points=self.a+t[:,None]*self.ab
            dist=np.linalg.norm(points-q,axis=1)
            i=int(dist.argmin())
            if dist[i]<=tol*.65:
                return points[i],"Sur contour"
            if self.start is not None:
                for i,label in enumerate(("Vertical","Horizontal")):
                    if abs(q[i]-self.start[i])<tol:
                        q[i]=self.start[i]
                        return q,label
        return q,"Libre"

    def wheelEvent(self,event):
        if self.profile:
            pos=event.position()
            point=self.model(pos)
            self.zoom=min(100,max(.15,self.zoom*1.2**(event.angleDelta().y()/120)))
            d=pos-self.screen(point)
            self.pan+=[d.x(),d.y()]
            self.update()

    def mouseMoveEvent(self,event):
        if not self.profile:
            return
        pos=event.position()
        if self.drag is not None:
            d=pos-self.drag
            self.pan+=[d.x(),d.y()]
            self.drag=pos
        else:
            q,label=self.pick(pos,event.modifiers() & Qt.KeyboardModifier.AltModifier)
            self.cursor_xy=q
            self.info.emit(f"{label}    X {q[0]:.3f}    Y {q[1]:.3f} mm".replace(".",","))
        self.update()

    def point(self,q):
        if not self.profile or not self.drawing:
            return
        if self.start is None:
            self.start=np.asarray(q)
            self.info.emit("Point accroché · placer le second point côté couteau")
        elif np.linalg.norm(self.start-q)>1e-6:
            self.placed.emit(self.start.tolist(),np.asarray(q).tolist())
            self.start=None
        self.update()

    def mousePressEvent(self,event):
        if not self.profile:
            return
        if event.button()==Qt.MouseButton.MiddleButton:
            self.drag=event.position()
        elif event.button()==Qt.MouseButton.RightButton:
            self.start=None
            self.update()
        elif event.button()==Qt.MouseButton.LeftButton:
            q,_=self.pick(event.position(),event.modifiers() & Qt.KeyboardModifier.AltModifier)
            self.point(q)

    def mouseReleaseEvent(self,event):
        self.drag=None

    def paintEvent(self,event):
        p=QPainter(self)
        p.fillRect(self.rect(),QColor("#0c1721"))
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.profile:
            p.setPen(QColor("#b7cfe0"))
            p.drawText(self.rect(),Qt.AlignmentFlag.AlignCenter,"Importer un DXF ou ouvrir l’exemple multi-V")
            p.end()
            return
        scale=self.scale()
        step=10**math.ceil(math.log10(20/scale))
        if step*scale>95:
            step/=2
        zero=self.screen([0,0])
        p.setPen(QPen(QColor("#193044"),1))
        for x in np.arange(zero.x()%(scale*step),self.width(),scale*step):
            p.drawLine(QPointF(x,0),QPointF(x,self.height()))
        for y in np.arange(zero.y()%(scale*step),self.height(),scale*step):
            p.drawLine(QPointF(0,y),QPointF(self.width(),y))
        p.save()
        p.translate(zero)
        p.scale(scale,-scale)
        p.setPen(QPen(QColor("#b8e4ed"),1.8/scale))
        p.drawPath(self.shape)
        p.restore()
        p.setPen(QColor("#8bacbf"))
        p.drawText(12,21,f"Grille {step:g} mm   ·   {self.extent[0]:g} × {self.extent[1]:g} mm")
        for i,axis in enumerate(self.axes):
            a,b=self.screen(axis["a"]),self.screen(axis["b"])
            vec=b-a
            unit=vec/math.hypot(vec.x(),vec.y())
            normal=QPointF(-unit.y(),unit.x())
            color=QColor("#ffc266" if i==self.active else "#57d9d4")
            p.setPen(QPen(color,2,Qt.PenStyle.DashDotLine))
            p.drawLine(a-unit*28,b+unit*42)
            p.setPen(QPen(color,1.5))
            p.setBrush(color)
            p.drawPolygon(QPolygonF([a,a+unit*12+normal*5,a+unit*12-normal*5]))
            p.drawEllipse(b,3,3)
            pos=b+normal*19+unit*6
            label=axis["name"]
            pos.setX(max(8,min(pos.x(),self.width()-p.fontMetrics().horizontalAdvance(label)-8)))
            pos.setY(max(18,min(pos.y(),self.height()-9)))
            p.drawText(pos,label)
        if self.drawing and self.cursor_xy is not None:
            end=self.screen(self.cursor_xy)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor("#83f8af"),2))
            p.drawRect(QRectF(end.x()-5,end.y()-5,10,10))
            if self.start is not None:
                a=self.screen(self.start)
                p.drawEllipse(a,4,4)
                p.drawLine(a,end)
        p.end()

STYLE="""QDialog,QWidget{background:#142231;color:#e5f0f8;font:10pt 'Segoe UI'}
QLineEdit,QComboBox,QSpinBox,QDoubleSpinBox,QListWidget{background:#0c1721;border:1px solid #345266;border-radius:4px;padding:6px}
QPushButton{background:#30475a;padding:8px;border-radius:4px}
QPushButton:hover{background:#436880} QPushButton:disabled{color:#7a94a5}
QPushButton:checked,QPushButton#primary{background:#ffbf65;color:#112333;font-weight:bold}
QListWidget::item{padding:7px} QListWidget::item:selected{background:#35556b;color:#ffca76}"""


class Editor(QDialog):
    def __init__(self,parent=None,path=LIBRARY,ref=None):
        super().__init__(parent)
        self.path=path
        self.original=library(path)
        self.edit_ref=ref
        self.setWindowTitle("JHR Bend · Profils d’outils")
        self.setStyleSheet(STYLE)
        self.resize(1060,690)
        layout=QVBoxLayout(self)
        def row(parent,*items):
            bar=QHBoxLayout()
            for item in items:
                bar.addWidget(item)
            parent.addLayout(bar)
        def button(label,action):
            b=QPushButton(label)
            b.setAutoDefault(False)
            b.clicked.connect(action)
            return b
        self.canvas=ProfileCanvas()
        self.source=QLabel("Profil en coupe · espace objet XY")
        self.source.setWordWrap(True)
        self.snaps=QCheckBox("Accrochage")
        self.snaps.setChecked(True)
        self.snaps.toggled.connect(lambda on:setattr(self.canvas,"snap",on))
        row(layout,button("Importer DXF…",self.read),button("Exemple multi-V",lambda:self.load(example())),
            self.source,self.snaps,button("Recentrer",self.canvas.reset))
        body=QHBoxLayout()
        layout.addLayout(body,1)
        body.addWidget(self.canvas,1)
        panel=QWidget()
        panel.setFixedWidth(302)
        body.addWidget(panel)
        side=QVBoxLayout(panel)
        side.setContentsMargins(8,0,0,0)
        form=QFormLayout()
        self.kind=QComboBox()
        self.kind.addItems(["Matrice","Poinçon"])
        self.brand=QLineEdit()
        self.brand.setPlaceholderText("Marque de la plieuse")
        self.ref=QLineEdit()
        self.length=QSpinBox()
        self.length.setRange(1,100000)
        self.length.setValue(510)
        self.length.setSuffix(" mm")
        for name,ctrl in (("Type",self.kind),("Plieuse",self.brand),("Référence",self.ref),("Longueur",self.length)):
            form.addRow(name,ctrl)
        side.addLayout(form)
        self.draw=button("+ Tracer un axe",self.trace)
        self.draw.setCheckable(True)
        self.draw.setChecked(True)
        side.addWidget(self.draw)
        hint=QLabel("1   Cliquer sur la cible du couteau.\n2   Cliquer du côté où vient le couteau.\nLa flèche indique le sens de descente.")
        hint.setWordWrap(True)
        side.addWidget(hint)
        self.coords=[]
        for _ in range(2):
            spin=QDoubleSpinBox()
            spin.setDecimals(3)
            spin.setRange(-1e7,1e7)
            self.coords.append(spin)
        row(side,QLabel("X"),self.coords[0],QLabel("Y"),self.coords[1])
        row(side,button("Placer ce point",self.place),button("Annuler le point",self.cancel))
        side.addWidget(QLabel("Axes · sélectionner l’axe actif"))
        self.axes=QListWidget()
        self.axes.currentRowChanged.connect(self.select)
        side.addWidget(self.axes,1)
        row(side,button("Renommer",self.rename),button("Inverser",self.reverse),button("Retirer",self.remove))
        self.info=QLabel("Molette · zoom     Clic molette · déplacer     Alt · point libre")
        self.info.setMinimumWidth(140)
        self.info.setWordWrap(True)
        self.info.setStyleSheet("color:#89e3d3")
        self.canvas.info.connect(self.info.setText)
        self.canvas.placed.connect(self.add)
        save=button("Enregistrer l’outil",self.save)
        save.setObjectName("primary")
        row(layout,self.info,button("Fermer",self.reject),save)
        if ref:
            obj=self.original[ref]
            self.load(obj["profile"])
            self.kind.setCurrentText(obj["kind"])
            self.kind.setEnabled(False)
            self.brand.setText(obj["brand"])
            self.ref.setText(ref)
            self.ref.setReadOnly(True)
            self.length.setValue(obj["length"])
            self.canvas.axes=[dict(a) for a in obj["axes"]]
            self.refresh(obj["active"])
            self.draw.setChecked(False)
            self.trace(False)

    def read(self):
        filename,_=QFileDialog.getOpenFileName(self,"Profil en coupe",str(Path.home()),"DXF (*.dxf *.DXF)")
        if filename:
            try:
                self.load(read_profile(filename))
                if not self.ref.text():
                    self.ref.setText(Path(filename).stem.upper())
            except Exception as exc:
                QMessageBox.warning(self,"DXF illisible",str(exc))

    def load(self,profile):
        if self.canvas.axes and QMessageBox.question(self,"Changer de profil","Remplacer le profil et ses axes ?")!=QMessageBox.StandardButton.Yes:
            return
        self.canvas.load(profile)
        self.source.setText(profile["source"]+" · "+profile["units"])
        self.canvas.axes=[]
        self.axes.clear()
        self.draw.setChecked(True)
        self.trace(True)

    def trace(self,on):
        self.canvas.drawing=on
        self.cancel()

    def cancel(self):
        self.canvas.start=None
        self.canvas.update()
        self.info.setText("Choisir la cible du couteau" if self.canvas.drawing else "Sélectionner un axe ou en tracer un nouveau")

    def place(self):
        if not self.draw.isChecked():
            self.draw.setChecked(True)
            self.trace(True)
        self.canvas.point(np.array([c.value() for c in self.coords]))

    def select(self,i):
        self.canvas.active=i
        self.canvas.update()
        if i>=0:
            a=self.canvas.axes[i]
            self.info.setText(f"Cible  X {a['a'][0]:g}   Y {a['a'][1]:g} mm   ·   Côté couteau  X {a['b'][0]:g}   Y {a['b'][1]:g} mm")

    def refresh(self,i):
        self.axes.clear()
        for a in self.canvas.axes:
            self.axes.addItem(f"{a['name']}    ·    {a['a'][0]:g} / {a['a'][1]:g} mm")
        self.axes.setCurrentRow(i)
        self.canvas.update()

    def add(self,a,b):
        n=1
        while any(axis["name"]==f"Axe {n}" for axis in self.canvas.axes):
            n+=1
        self.canvas.axes.append(dict(name=f"Axe {n}",a=a,b=b))
        self.refresh(len(self.canvas.axes)-1)

    def rename(self):
        i=self.axes.currentRow()
        if i>=0:
            axis=self.canvas.axes[i]
            text,ok=QInputDialog.getText(self,"Axe","Nom",text=axis["name"])
            if ok and text.strip():
                axis["name"]=text.strip()
                self.refresh(i)

    def reverse(self):
        i=self.axes.currentRow()
        if i>=0:
            axis=self.canvas.axes[i]
            axis["b"]=(2*np.array(axis["a"])-axis["b"]).tolist()
            self.refresh(i)

    def remove(self):
        i=self.axes.currentRow()
        if i>=0:
            self.canvas.axes.pop(i)
            self.refresh(min(i,len(self.canvas.axes)-1))

    def save(self):
        ref=self.ref.text().strip().upper()
        if not ref or not self.canvas.profile or self.canvas.active<0 or self.canvas.start is not None:
            self.info.setText("Vérifier la référence, le profil et terminer le tracé de l’axe.")
            return
        if ref!=self.edit_ref and (ref in self.original or ref.startswith(("TC","TP")) and ref[2:].isdigit()):
            self.info.setText("Référence déjà utilisée ou réservée au catalogue.")
            return
        entry=dict(kind=self.kind.currentText(),brand=self.brand.text().strip(),length=self.length.value(),
                   profile=self.canvas.profile,axes=self.canvas.axes,active=self.canvas.active)
        if entry!=self.original.get(ref):
            self.path.parent.mkdir(parents=True,exist_ok=True)
            if library(self.path)!=self.original:
                self.info.setText("Bibliothèque modifiée dans une autre fenêtre. Rouvrir la fiche.")
                return
            raw=json.dumps({**self.original,ref:entry},ensure_ascii=False).encode()
            f=QSaveFile(str(self.path))
            if not f.open(QIODevice.OpenModeFlag.WriteOnly) or f.write(raw)!=len(raw) or not f.commit():
                self.info.setText("Échec de l’enregistrement · "+f.errorString())
                return
        self.accept()
