"""Consultation des solides STEP sans cinématique identifiée."""
from updates import window_title
from PySide6.QtWidgets import QWidget,QVBoxLayout,QLabel,QPushButton
from vtkmodules.vtkRenderingCore import vtkRenderer
from vtkmodules.vtkInteractionStyle import vtkInteractorStyleTrackballCamera
from scene import actor_for,triangle_mesh
from navigation import OrbitCanvas


class PartView(QWidget):
    def __init__(self,path,mesh):
        super().__init__()
        self.setWindowTitle(window_title(path.name))
        self.resize(1000,700)
        layout=QVBoxLayout(self)
        layout.addWidget(QLabel("Consultation 3D · Séquence de pliage non reconnue"))
        home=QPushButton("Recentrer")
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
        actor,_=actor_for(triangle_mesh(*mesh))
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

    def closeEvent(self,event):
        self.canvas.Finalize()
        super().closeEvent(event)
