from math import radians, tan

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from vtkmodules.qt.QVTKRenderWindowInteractor import QVTKRenderWindowInteractor
from vtkmodules.vtkRenderingCore import vtkCellPicker, vtkRenderer, vtkLight
from vtkmodules.vtkRenderingAnnotation import vtkAnnotatedCubeActor


def studio(renderer):
    renderer.AutomaticLightCreationOff()
    for position,color,intensity in (
        ((-0.65,0.9,1), (1,.96,.89), .63),
        ((1,.25,.65), (.76,.87,1), .43),
        ((.25,.95,-.8), (.85,.93,1), .44),
    ):
        light=vtkLight()
        light.SetLightTypeToCameraLight()
        light.SetPosition(*position)
        light.SetColor(*color)
        light.SetIntensity(intensity)
        renderer.AddLight(light)
    renderer.SetUseSSAO(True)
    renderer.SetSSAORadius(24)
    renderer.SetSSAOBias(.45)
    renderer.SetSSAOKernelSize(32)
    renderer.SSAOBlurOn()


def cube_icon():
    pixmap = QPixmap(48, 48)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor("#ffce7b"), 3))
    for path in (((3,23),(24,4),(45,23)),
                 ((9,18),(9,42),(19,42),(19,27),(29,27),(29,42),(39,42),(39,18))):
        for a,b in zip(path, path[1:]):
            painter.drawLine(*a, *b)
    painter.end()
    return QIcon(pixmap)


def projection(camera, parallel):
    if parallel == bool(camera.GetParallelProjection()):
        return
    slope = tan(radians(camera.GetViewAngle()/2))
    if parallel:
        camera.SetParallelScale(camera.GetDistance() * slope)
    else:
        direction = np.array(camera.GetDirectionOfProjection())
        camera.SetPosition(*(camera.GetFocalPoint() - direction * camera.GetParallelScale()/slope))
    camera.SetParallelProjection(parallel)


class OrbitCanvas(QVTKRenderWindowInteractor):
    anchor = None
    pressed = None

    cube_drag = None

    fit_bend=None

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if self.fit_bend:
            self.fit_bend()
            self.renderer.ResetCameraClippingRange()

    def install_cube(self):
        studio(self.renderer)
        window = self.GetRenderWindow()
        window.SetNumberOfLayers(2)
        overlay = self.overlay = vtkRenderer()
        overlay.SetLayer(1)
        overlay.InteractiveOff()
        window.AddRenderer(overlay)
        cube = self.cube = vtkAnnotatedCubeActor()
        cube.SetXMinusFaceText("DROITE")
        cube.SetXPlusFaceText("GAUCHE")
        cube.SetYPlusFaceText("AVANT")
        cube.SetYMinusFaceText("ARRIERE")
        cube.SetZPlusFaceText("HAUT")
        cube.SetZMinusFaceText("BAS")
        cube.SetFaceTextScale(0.12)
        cube.GetCubeProperty().SetColor(0.65,0.81,0.95)
        cube.GetCubeProperty().SetAmbient(0.45)
        cube.GetCubeProperty().EdgeVisibilityOn()
        cube.GetCubeProperty().SetEdgeColor(0.10,0.19,0.28)
        cube.SetTextEdgesVisibility(False)
        for axis in "XYZ":
            for side in ("Plus","Minus"):
                prop = getattr(cube, "Get"+axis+side+"FaceProperty")()
                prop.SetColor(0.04,0.11,0.18)
                prop.LightingOff()
        overlay.AddActor(cube)
        cam = overlay.GetActiveCamera()
        cam.ParallelProjectionOn()
        cam.SetParallelScale(0.93)
        window.AddObserver("StartEvent", self.sync_cube)
        self.sync_cube(window, None)

    def sync_cube(self, window, event):
        w,h = window.GetSize()
        if min(w,h) <= 0:
            return
        size = min(getattr(self,"cube_size",142)*self.devicePixelRatioF(),w,h)
        self.overlay.SetViewport(1-size/w,1-size/h,1,1)
        main = self.renderer.GetActiveCamera()
        cam = self.overlay.GetActiveCamera()
        cam.SetPosition(*(-4*np.array(main.GetDirectionOfProjection())))
        cam.SetViewUp(*main.GetViewUp())

    def cube_hit(self, pos):
        ratio = self.devicePixelRatioF()
        x,y = pos.x()*ratio,(self.height()-pos.y()-1)*ratio
        if not self.overlay.IsInViewport(round(x), round(y)):
            return None
        # Intersection du rayon orthographique avec le cube unité.
        self.overlay.SetDisplayPoint(x,y,0)
        self.overlay.DisplayToWorld()
        origin = np.array(self.overlay.GetWorldPoint()[:3])
        ray = np.array(self.overlay.GetActiveCamera().GetDirectionOfProjection())
        moving = np.abs(ray)>1e-9
        if np.any(np.abs(origin[~moving])>0.5):
            return None
        bounds = (np.array([[-0.5],[0.5]])-origin[moving])/ray[moving]
        entry = bounds.min(axis=0).max()
        if entry>bounds.max(axis=0).min():
            return None
        point = origin + entry*ray
        return np.sign(point)*(np.abs(point)>0.34)

    def orient(self, direction):
        camera = self.renderer.GetActiveCamera()
        distance = camera.GetDistance()
        unit = direction/np.linalg.norm(direction)
        camera.SetPosition(*(camera.GetFocalPoint()+distance*unit))
        camera.SetViewUp(*((0,-unit[2],0) if abs(unit[2])==1 else (0,0,1)))
        camera.OrthogonalizeViewUp()
        if self.fit_bend:
            self.fit_bend()
        self.renderer.ResetCameraClippingRange()
        self.GetRenderWindow().Render()

    def mouseMoveEvent(self, event):
        if getattr(self,"stretch_tool",None) and self.stretch_tool.move_drag(event):return
        if self.pressed is not None:
            if (event.position()-self.pressed).manhattanLength()>=4 or self.previous!=self.pressed:
                self.rotate_view(event.position()-self.previous,0.35)
                self.previous=event.position()
            return
        if self.cube_drag is None:
            return super().mouseMoveEvent(event)
        last, direction = self.cube_drag
        delta = event.position()-last
        if direction is not None and delta.manhattanLength()<4:
            return
        self.cube_drag = (event.position(), None)
        self.rotate_view(delta,0.85)

    def rotate_view(self,delta,speed):
        camera = self.renderer.GetActiveCamera()
        axis=-np.array(camera.GetDirectionOfProjection())
        yaw=np.arctan2(axis[1],axis[0]) if np.linalg.norm(axis[:2])>1e-6 else np.pi/2
        yaw-=radians(delta.x()*speed)
        pitch=np.clip(np.arcsin(np.clip(axis[2],-1,1))+radians(delta.y()*speed),-1.569,1.569)
        direction=np.array([np.cos(yaw)*np.cos(pitch),np.sin(yaw)*np.cos(pitch),np.sin(pitch)])
        camera.SetPosition(*(camera.GetFocalPoint()+camera.GetDistance()*direction))
        camera.SetViewUp(0,0,1)
        camera.OrthogonalizeViewUp()
        if self.fit_bend:
            self.fit_bend()
        self.renderer.ResetCameraClippingRange()
        self.GetRenderWindow().Render()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            direction = self.cube_hit(event.position())
            if direction is not None:
                self.cube_drag = (event.position(), direction)
                return
        if event.button() == Qt.MouseButton.LeftButton:
            if getattr(self,"stretch_tool",None) and not event.modifiers() & Qt.KeyboardModifier.ControlModifier and self.stretch_tool.begin_drag(event):return
            self.pressed = event.position()
            self.previous = self.pressed
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button()==Qt.MouseButton.LeftButton and getattr(self,"stretch_tool",None) and self.stretch_tool.move_drag(event,True):return
        if self.cube_drag is not None and event.button() == Qt.MouseButton.LeftButton:
            _, direction = self.cube_drag
            self.cube_drag = None
            if direction is not None:
                self.orient(direction)
            return
        if event.button() == Qt.MouseButton.LeftButton and self.pressed is not None:
            if (event.position() - self.pressed).manhattanLength() < 4:
                ratio = self.devicePixelRatioF()
                pos=(event.position().x()*ratio,(self.height()-event.position().y()-1)*ratio)
                if getattr(self,"stretch_tool",None):
                    self.stretch_tool.pick(*pos,add=bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier))
                else:self.pick(*pos)
            self.pressed = None
            return
        super().mouseReleaseEvent(event)

    def pick(self, x, y):
        picker = vtkCellPicker()
        picker.SetTolerance(0.0001)
        if not picker.Pick(x, y, 0, self.renderer):
            return
        actor = picker.GetActor()
        point = np.array(picker.GetPickPosition())
        local = point - actor.GetPosition()
        if actor is self.plate:
            # Coordonnée matière sur la fibre médiane, pour suivre le flanc pendant le pli.
            side = np.sign(local[1])
            u = abs(local[1])
            half_arc = self.arc / 2
            if self.angle:
                a = radians(self.angle / 2)
                radius = half_arc / a
                center = self.bottom + radius + self.thickness / 2
                theta = min(a, np.arctan2(u, center - local[2]))
                extension = max(0, u*np.cos(a) + (local[2]-center)*np.sin(a))
                distance = radius*theta + extension
                offset = u*np.sin(theta) + (center-local[2])*np.cos(theta) - radius
            else:
                distance, offset = u, self.thickness/2 - local[2]
            local = (local[0], side*distance, offset)
        self.anchor = (actor, local)
        camera = self.renderer.GetActiveCamera()
        delta = point - camera.GetFocalPoint()
        camera.SetPosition(*(camera.GetPosition()+delta))
        camera.SetFocalPoint(*point)
        self.last = point
        self.renderer.ResetCameraClippingRange()
        self.GetRenderWindow().Render()

    def follow(self, frame, angle, sheet):
        self.angle = angle
        self.bottom = min(p[1] for p in frame.outer)
        self.thickness = sheet.thickness
        self.arc = (sheet.inner_radius + self.thickness/2) * np.pi/2
        if self.anchor is None:
            return
        actor, local = self.anchor
        if actor is self.plate:
            x, distance, offset = local
            if angle:
                radius = self.arc / radians(angle)
                theta = min(abs(distance), self.arc/2) / radius
                extension = max(0, abs(distance)-self.arc/2)
                u = (radius+offset)*np.sin(theta) + extension*np.cos(theta)
                z = self.bottom + self.thickness/2 + radius - (radius+offset)*np.cos(theta)
                local = (x, np.sign(distance)*u, z + extension*np.sin(theta))
            else:
                local = (x, distance, self.thickness/2-offset)
        point = np.add(local, actor.GetPosition())
        delta = point-self.last
        camera = self.renderer.GetActiveCamera()
        camera.SetPosition(*(camera.GetPosition()+delta))
        camera.SetFocalPoint(*(camera.GetFocalPoint()+delta))
        self.last = point
