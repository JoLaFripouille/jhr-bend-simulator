"""Aperçu A3 des vues mobiles, coordonnées papier en mm."""
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QPixmap, QColor, QPen, QPainter
from PySide6.QtWidgets import (QDialog,QGraphicsScene,QGraphicsView,QGraphicsRectItem,
    QGraphicsPixmapItem,QVBoxLayout,QHBoxLayout,QLabel,QPushButton)

from sheet_pdf import export_pdf


class Paper(QGraphicsView):
    def mouseMoveEvent(self,event):
        frame=self.scene().moving_title
        if frame:
            frame.move_title(self.mapToScene(event.position().toPoint()))
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mousePressEvent(self,event):
        frame=self.scene().moving_title
        if frame:
            frame.move_title(self.mapToScene(event.position().toPoint()))
            frame.finish_title(event.button()!=Qt.MouseButton.LeftButton)
            event.accept()
            return
        super().mousePressEvent(event)

    def keyPressEvent(self,event):
        frame=self.scene().moving_title
        if frame and event.key() in (Qt.Key.Key_Escape,Qt.Key.Key_Return,Qt.Key.Key_Enter):
            frame.finish_title(event.key()==Qt.Key.Key_Escape)
            event.accept()
            return
        super().keyPressEvent(event)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.fitInView(self.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)


class Frame(QGraphicsRectItem):
    def __init__(self,scene,image,key):
        super().__init__(0,0,image.width()+6,image.height()+6)
        pen=QPen(QColor("#008da8"),1.5,Qt.PenStyle.DashLine)
        pen.setCosmetic(True)
        self.setPen(pen)
        self.setFlag(self.GraphicsItemFlag.ItemIsMovable)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setToolTip(key)
        layer=QGraphicsPixmapItem(image,self)
        layer.setPos(3,3)
        layer.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        layer.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        self.title=None
        self.body=self.rect()
        scene.addItem(self)

    def resize_frame(self):
        rect=self.body
        if self.title:
            rect=rect.united(self.title.mapRectToParent(self.title.boundingRect()).adjusted(-6,-6,6,6))
        self.setRect(rect)

    def mouseDoubleClickEvent(self,event):
        if self.title and self.title.mapRectToParent(self.title.boundingRect()).adjusted(-6,-6,6,6).contains(event.pos()):
            self.scene().moving_title=self
            self.anchor=event.scenePos()
            self.initial=self.title.pos()
            self.setZValue(3)
            self.scene().hint.setText("Déplace le titre · clic pour poser · Échap pour annuler")
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def move_title(self,point):
        self.title.setPos(self.initial+point-self.anchor)
        self.resize_frame()

    def finish_title(self,cancel=False):
        if cancel or not self.scene().allowed(self):
            self.title.setPos(self.initial)
            self.resize_frame()
        self.scene().moving_title=None
        self.setZValue(1)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.scene().hint.setText(HELP)

    def mousePressEvent(self,event):
        self.previous=self.pos()
        self.setZValue(2)
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
        super().mousePressEvent(event)

    def mouseMoveEvent(self,event):
        super().mouseMoveEvent(event)
        scene=self.scene()
        scene.clear_guides()
        scene.hint.setText(HELP)
        if event.modifiers() & Qt.KeyboardModifier.AltModifier:return
        target=scene.swap_target(self)
        if target:
            pen=QPen(QColor("#c3479c"),2)
            pen.setCosmetic(True)
            scene.guide(scene.addRect(target.sceneBoundingRect(),pen))
            scene.hint.setText("Relâche pour échanger avec "+target.toolTip()+" · Alt pour superposer")
            return
        box=self.sceneBoundingRect()
        threshold=6/scene.views()[0].transform().m11()
        pen=QPen(QColor("#c3479c"),1,Qt.PenStyle.DashLine)
        pen.setCosmetic(True)
        for axis in (0,1):
            def anchors(r):
                return (r.top(),r.center().y(),r.bottom()) if axis else (r.left(),r.center().x(),r.right())
            refs=[scene.sceneRect().center().y() if axis else scene.sceneRect().center().x()]
            for other in scene.frames.values():
                if other!=self:refs.extend(anchors(other.sceneBoundingRect()))
            distance,delta,at=min((abs(b-a),b-a,b) for a in anchors(box) for b in refs)
            if distance<=threshold:
                self.moveBy(0,delta) if axis else self.moveBy(delta,0)
                line=(0,at,scene.width(),at) if axis else (at,0,at,scene.height())
                scene.guide(scene.addLine(*line,pen))

    def mouseReleaseEvent(self,event):
        super().mouseReleaseEvent(event)
        if self.scene().moving_title is self:
            if (self.title.pos()-self.initial).manhattanLength()>3:self.finish_title()
            return
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setZValue(1)
        scene=self.scene()
        scene.clear_guides()
        scene.hint.setText(HELP)
        if not event.modifiers() & Qt.KeyboardModifier.AltModifier:
            target=scene.swap_target(self)
            if target:
                old=target.pos()
                a=self.previous+self.rect().center()
                b=old+target.rect().center()
                self.setPos(b-self.rect().center())
                target.setPos(a-target.rect().center())
                if not scene.allowed(target) or not scene.allowed(self):
                    target.setPos(old)
                    self.setPos(self.previous)
                    scene.hint.setText("Échange hors feuille · Alt pour déplacer librement.")
                return
        if not scene.allowed(self):
            self.setPos(self.previous)
            scene.hint.setText("Le cadre sort de la feuille A3.")


HELP="Double-clic pour déplacer un titre · Centre les cadres pour échanger · Alt pour déplacer librement"


class Layout(QGraphicsScene):
    def __init__(self,dialog,path):
        import pypdfium2 as pdf
        from PIL import ImageChops
        from PIL.ImageQt import ImageQt
        super().__init__(dialog)
        self.hint=QLabel(HELP)
        self.frames={}
        self.guides=[]
        self.moving_title=None
        with pdf.PdfDocument(str(path)) as doc:
            for i,key in enumerate(('flat','x','y','iso','table','flat','x','y','iso','paper')):
                page=doc[i]
                bitmap=page.render(scale=1.6)
                im=bitmap.to_pil().convert("RGB")
                bitmap.close()
                page.close()
                if key=='paper':
                    self.addPixmap(QPixmap.fromImage(ImageQt(im))).setZValue(-1)
                    self.setSceneRect(0,0,im.width,im.height)
                    self.sx,self.sy=im.width/420,im.height/297
                    break
                box=ImageChops.invert(im).getbbox()
                if not box:continue
                x,y,r,b=box
                tile=im.crop((x-5,y-5,r+5,b+5))
                # Fond blanc transparent, sans effacer les couleurs des arêtes.
                mask=ImageChops.invert(tile)
                red,green,blue=mask.split()
                alpha=ImageChops.lighter(red,ImageChops.lighter(green,blue))
                tile.putalpha(alpha.point(lambda v: min(255,v*10)))
                pix=QPixmap.fromImage(ImageQt(tile))
                if i>=5:
                    frame=self.frames[key]
                    title=frame.title=QGraphicsPixmapItem(pix,frame)
                    title.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
                    title.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
                    title.setPos(x-5-frame.x(),y-5-frame.y())
                    frame.title_origin=title.pos()
                    frame.resize_frame()
                    continue
                frame=Frame(self,pix,("Développé","Coupe A-A","Coupe B-B","Vue 3D","Plis")[i])
                frame.setPos(x-8,y-8)
                frame.origin=frame.pos()
                self.frames[key]=frame

    def guide(self,item):
        item.setZValue(5)
        item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.guides.append(item)

    def clear_guides(self):
        for item in self.guides:self.removeItem(item)
        self.guides.clear()

    def swap_target(self,frame):
        center=frame.sceneBoundingRect().center()
        view=self.views()[0]
        if (frame.pos()-frame.previous).manhattanLength()*view.transform().m11()<5:return None
        options=[((other.sceneBoundingRect().center()-center).manhattanLength(),other)
                 for other in self.frames.values() if other!=frame]
        if not options:return None
        distance,target=min(options,key=lambda pair:pair[0])
        if distance*view.transform().m11()<=20:return target

    def allowed(self,frame):
        return self.sceneRect().contains(frame.sceneBoundingRect())

    def reset(self):
        for f in self.frames.values():
            f.setPos(f.origin)
            if f.title:
                f.title.setPos(f.title_origin)
                f.resize_frame()
        self.hint.setText(HELP)

    def titles(self):
        return {key:((f.title.x()-f.title_origin.x())/self.sx,(f.title_origin.y()-f.title.y())/self.sy)
                for key,f in self.frames.items() if f.title}

    def offsets(self):
        return {key:((f.x()-f.origin.x())/self.sx,(f.origin.y()-f.y())/self.sy)
                for key,f in self.frames.items()}


def preview(parent,*args,saved=None):
    saved=saved or {}
    orientation=saved.get("orientation","Automatique")
    scales=dict(saved.get("scales",{}))
    dialog=QDialog(parent)
    dialog.setWindowTitle("Mise en page · PDF A3 paysage")
    dialog.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint)
    size=parent.screen().availableGeometry()
    dialog.resize(min(1200,int(size.width()*.92)),min(900,int(size.height()*.9)))
    try:
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"vues.pdf"
            export_pdf(path,*args,layers=True,offsets=saved)
            layout=Layout(dialog,path)
            for key,frame in layout.frames.items():
                if frame.title:
                    tx,ty=saved.get("titles",{}).get(key,(0,0))
                    frame.title.moveBy(tx*layout.sx,-ty*layout.sy)
                    frame.resize_frame()
                dx,dy=saved.get(key,(0,0))
                frame.setPos(frame.origin.x()+dx*layout.sx,frame.origin.y()-dy*layout.sy)
            if saved and not all(layout.allowed(f) for f in layout.frames.values()):
                layout.reset()
                layout.hint.setText("Les vues ont changé de taille. Placement initial rétabli pour rester sur la feuille.")
    except Exception:
        dialog.deleteLater()
        raise
    box=QVBoxLayout(dialog)
    paper=Paper(layout)
    paper.setMouseTracking(True)
    paper.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    paper.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    paper.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    box.addWidget(paper,1)
    box.addWidget(layout.hint)
    row=QHBoxLayout()
    box.addLayout(row)
    from sheet_iso import VIEWS
    from PySide6.QtWidgets import QComboBox
    choice=QComboBox()
    choice.addItems(list(VIEWS))
    row.addWidget(QLabel("Vue 3D"))
    row.addWidget(choice)
    choice.setCurrentText(orientation)

    controls={}
    def change(key,value):
        nonlocal orientation,scales
        next_scales=dict(scales)
        if key=="iso":
            if value==orientation:return
            name=value
        else:
            if value==scales.get(key):return
            name=orientation
            if value:next_scales[key]=value
            else:next_scales.pop(key,None)
        try:
            with TemporaryDirectory() as tmp:
                path=Path(tmp)/"rotation.pdf"
                export_pdf(path,*args,layers=True,offsets={"orientation":name,"scales":next_scales})
                other=Layout(dialog,path)
            old=layout.frames[key]
            new=other.frames[key]
            other.removeItem(new)
            other.deleteLater()
            layout.addItem(new)
            layout.frames[key]=new
            if old.title:
                new.title.setPos(new.title_origin+old.title.pos()-old.title_origin)
                new.resize_frame()
            new.setPos(new.origin+old.pos()-old.origin)
            bounds=new.sceneBoundingRect()
            sheet=layout.sceneRect().adjusted(1,1,-1,-1)
            new.moveBy(max(sheet.left()-bounds.left(),min(0,sheet.right()-bounds.right())),
                       max(sheet.top()-bounds.top(),min(0,sheet.bottom()-bounds.bottom())))
            if not layout.allowed(new):
                layout.removeItem(new)
                layout.frames[key]=old
                raise ValueError("Pas assez de place. Déplace la vue ou réduis son échelle.")
            layout.removeItem(old)
            orientation,scales=name,next_scales
            layout.hint.setText(HELP)
        except Exception as exc:
            if key=="iso":choice.setCurrentText(orientation)
            else:controls[key].setCurrentIndex(controls[key].findData(scales.get(key)) if key in scales else 0)
            layout.hint.setText(str(exc))
    choice.currentTextChanged.connect(lambda name:change("iso",name))
    scale_row=QHBoxLayout()
    box.insertLayout(2,scale_row)
    for key,title in (("flat","Développé"),("x","Coupe A-A"),("y","Coupe B-B")):
        field=controls[key]=QComboBox()
        field.addItem("Échelle auto")
        for den in (1,2,3,4,5,6,8,10,12,15,20,25,30,40,50,75,100):
            field.addItem(f"Échelle 1:{den}",1/den)
        if key in scales:field.setCurrentIndex(field.findData(scales[key]))
        field.currentIndexChanged.connect(lambda _,k=key:change(k,controls[k].currentData()))
        scale_row.addWidget(QLabel(title))
        scale_row.addWidget(field,1)
    def reset():
        for field in controls.values():field.setCurrentIndex(0)
        choice.setCurrentIndex(0)
        layout.reset()
    for name,action in (("Réinitialiser",reset),("Annuler",dialog.reject),("Exporter et ouvrir",dialog.accept)):
        button=QPushButton(name)
        button.clicked.connect(action)
        row.addWidget(button)
        if action==reset:row.addStretch()
    button.setDefault(True)
    accepted=dialog.exec()
    result=dict(layout.offsets(),orientation=orientation,scales=scales,titles=layout.titles()) if accepted else None
    dialog.deleteLater()
    return result
