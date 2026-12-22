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
            flat=hasattr(self,"animation")
            c.SetParallelProjection(flat)
            c.SetPosition(*((.6,.72,1.65) if flat else (-2,3,2)))
            c.SetViewUp(*((0,1,0) if flat else (0,0,1)))
            if flat:r.ResetCamera(self.bounds)
            else:r.ResetCamera()
            win.Render()
        home.clicked.connect(reset)
        self.recenter=reset
        reset()

    def show_development(self,body,overlap,area):
        label=self.layout().itemAt(0).widget()
        self.diagnosis=("Développé en conflit · Les deux ailes occupent la même zone à plat. "
                        f"Recouvrement estimé à {area:,.0f} mm². Revoir la découpe des ailes ou séparer les pièces.".replace(","," ")
                        if overlap else "Deux plis perpendiculaires · Simulation de cette disposition non prise en charge. "
                        "Aucun chevauchement détecté sur ce développé indicatif.")
        from PySide6.QtCore import QElapsedTimer,QTimer
        from vtkmodules.util.numpy_support import numpy_to_vtk
        import numpy as np
        mesh=triangle_mesh(body.points,body.faces)
        self.triangles.SetInputData(mesh)
        bounds=np.vstack([body.frame(f) for f in np.linspace(0,1,13)])
        self.bounds=np.column_stack((bounds.min(0),bounds.max(0))).ravel()
        red=None
        if overlap:
            red,_=actor_for(triangle_mesh(*overlap))
            red.GetProperty().SetColor(1.,.08,.04)
            red.GetProperty().LightingOff()
            red.VisibilityOff()
            self.canvas.renderer.AddActor(red)
        switch=QPushButton()
        self.layout().insertWidget(1,switch)
        self.flat_mode=False
        self.animation=QTimer(self)
        clock=QElapsedTimer()
        def animate():
            u=min(1.,clock.elapsed()/1600)
            f=u*u*(3-2*u)
            if not self.flat_mode:f=1-f
            mesh.GetPoints().SetData(numpy_to_vtk(body.frame(f),deep=True))
            mesh.Modified()
            if red:red.SetVisibility(f==1)
            if u>=1:
                self.animation.stop()
                switch.setEnabled(True)
                key=" · En rouge, la matière commune aux deux ailes" if overlap else ""
                label.setText((f"Développé indicatif · Épaisseur {body.t:g} mm · K estimé à 0,44"+key)
                              if self.flat_mode else "Pièce pliée · STEP d’origine")
            self.canvas.renderer.ResetCameraClippingRange()
            self.canvas.GetRenderWindow().Render()
        self.animation.timeout.connect(animate)
        def toggle():
            self.flat_mode=not self.flat_mode
            switch.setEnabled(False)
            switch.setText("Replier" if self.flat_mode else "Déplier")
            label.setText("Dépliage…" if self.flat_mode else "Repliage…")
            clock.start()
            self.animation.start(16)
        switch.clicked.connect(toggle)
        self.recenter()
        switch.setText("Déplier")
        QTimer.singleShot(350,self,lambda:toggle() if not clock.isValid() else None)

    def update_mesh(self,mesh):
        self.triangles.SetInputData(triangle_mesh(*mesh))
        if hasattr(self,"contacts"):self.contacts.refresh(mesh)
        self.canvas.renderer.ResetCameraClippingRange()
        self.canvas.GetRenderWindow().Render()

    def closeEvent(self,event):
        if hasattr(self,"animation"):self.animation.stop()
        self.canvas.Finalize()
        super().closeEvent(event)
