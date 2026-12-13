"""Consultation des solides STEP sans cinématique identifiée."""
from updates import window_title
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget,QVBoxLayout,QLabel,QPushButton,QToolButton
from vtkmodules.vtkRenderingCore import vtkRenderer
from vtkmodules.vtkInteractionStyle import vtkInteractorStyleTrackballCamera
from scene import actor_for,triangle_mesh
from navigation import OrbitCanvas


class PartView(QWidget):
    def __init__(self,path,mesh,parent=None,embedded=False):
        super().__init__(parent,Qt.WindowType.Widget if embedded else Qt.WindowType.Window)
        self.setWindowTitle(window_title(path.name))
        self.resize(1000,700)
        layout=QVBoxLayout(self)
        layout.addWidget(QLabel("Consultation 3D · Séquence de pliage non reconnue"))
        home=QToolButton() if embedded else QPushButton("Recentrer")
        layout.addWidget(home)
        self.canvas=OrbitCanvas(self)
        layout.addWidget(self.canvas,1)
        self.canvas.plate=None
        r=self.canvas.renderer=vtkRenderer()
        win=self.canvas.GetRenderWindow()
        win.AddRenderer(r)
        self.canvas.install_cube()
        win.GetInteractor().SetInteractorStyle(vtkInteractorStyleTrackballCamera())
        self.canvas.Initialize()
        actor,self.triangles=actor_for(triangle_mesh(*mesh))
        self.actor=actor
        actor.GetProperty().SetColor(.78,.84,.94)
        r.SetBackground(.1,.15,.2)
        r.AddActor(actor)
        def reset():
            c=r.GetActiveCamera()
            c.SetFocalPoint(0,0,0)
            c.SetPosition(-2,3,2)
            c.SetViewUp(0,0,1)
            r.ResetCamera()
            win.Render()
        home.clicked.connect(reset)
        reset()

    def update_mesh(self,mesh):
        self.triangles.SetInputData(triangle_mesh(*mesh))
        if hasattr(self,"contacts"):self.contacts.refresh(mesh)
        self.canvas.renderer.ResetCameraClippingRange()
        self.canvas.GetRenderWindow().Render()

    def closeEvent(self,event):
        self.canvas.Finalize()
        super().closeEvent(event)
