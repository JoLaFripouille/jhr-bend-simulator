"""Dépliage de l'aperçu, indépendant de la géométrie éditée."""
import numpy as np
from PySide6.QtCore import QElapsedTimer,QTimer
from PySide6.QtWidgets import QToolButton
from vtkmodules.vtkCommonCore import vtkPoints
from vtkmodules.vtkCommonDataModel import vtkCellArray,vtkPolyData
from vtkmodules.vtkRenderingCore import vtkActor,vtkPolyDataMapper
from vtkmodules.util.numpy_support import numpy_to_vtk
from sheet_export import _mesh,_bend_lines
from sheet_playback import Sequence


def axes(d,body):
    polygons=body.slice(0).simplify(1e-6).to_polygons()
    lines=list(_bend_lines(d,polygons))
    for sign,color in [(1,(.02,.37,.52)),(-1,(.82,.22,.02))]:
        points=vtkPoints()
        cells=vtkCellArray()
        for turn,start,end in lines:
            if turn*sign<=0:continue
            u=np.array(start)
            v=np.array(end)-u
            count=max(1,min(60,round(np.linalg.norm(v)/max(1,max(d.flat)/12))))
            for face in (-1,1):
                z=face*(d.t/2+.002)
                for i in range(count):
                    for left,right in ((0,.65),(.78,.87)):
                        cells.InsertNextCell(2)
                        for s in (left,right):
                            cells.InsertCellPoint(points.InsertNextPoint(*(u+v*((i+s)/count)),z))
        data=vtkPolyData()
        data.SetPoints(points)
        data.SetLines(cells)
        mapper=vtkPolyDataMapper()
        mapper.SetInputData(data)
        mapper.SetResolveCoincidentTopologyToPolygonOffset()
        mapper.SetRelativeCoincidentTopologyLineOffsetParameters(-1,-1)
        actor=vtkActor()
        actor.SetMapper(mapper)
        actor.SetPosition(*d.shift_center())
        actor.PickableOff()
        actor.GetProperty().SetColor(*color)
        actor.GetProperty().SetLineWidth(2)
        actor.GetProperty().LightingOff()
        yield actor


class Unfold:
    def __init__(self,owner,view,row):
        self.owner,self.view=owner,view
        self.flat=False
        self.lines=[]
        self.timer=QTimer(view)
        self.clock=QElapsedTimer()
        self.timer.setInterval(16)
        self.timer.timeout.connect(self.tick)
        self.button=QToolButton()
        self.button.setText("Déplier")
        self.button.setToolTip("Déplié · axes bleus vers le haut, orange vers le bas")
        self.button.clicked.connect(self.start)
        row.insertWidget(0,self.button)
        self.button.setEnabled(bool(owner.design.n))
        self.renderer=view.canvas.renderer

    def clear(self):
        for actor in self.lines:self.renderer.RemoveActor(actor)
        self.lines=[]

    def refresh(self,d,cuts,options):
        self.timer.stop()
        self.seq=None
        self.clear()
        if not d.n:self.flat=False
        if self.flat:
            self.prepare(d,cuts,options)
        self.finish()

    def prepare(self,d,cuts,options):
        p,t,body=_mesh(d,cuts,options,0)
        self.blank=(p,t)
        self.lines=list(axes(d,body))

    def start(self):
        o=self.owner
        d=o.design
        if self.timer.isActive() or d is None or not d.n:return
        if o.sketch is not None or o.plan.start is not None:
            o.info.setText("Terminer le tracé avant le dépliage.")
            return
        if o.live_timer.isActive():
            o.live_timer.stop()
            o.render_views()
        st=self.view.stretch
        if st.d is not d:return
        st.toggle.setChecked(False)
        try:
            if not self.flat:self.prepare(d,o.cuts,o.corners)
            else:
                for actor in self.lines:self.renderer.RemoveActor(actor)
            self.seq=Sequence(d,o.cuts,o.corners)
        except Exception as exc:
            o.info.setText(str(exc))
            self.finish()
            return
        st.toggle.setEnabled(False)
        self.button.setEnabled(False)
        self.button.setText("Repliage…" if self.flat else "Dépliage…")
        self.duration=min(4000,600*len(self.seq.order))
        self.clock.start()
        self.timer.start()
        self.view.update_mesh(st.mesh)
        self.tick()

    def tick(self):
        t=min(1.,self.clock.elapsed()/self.duration)
        if t>=1:
            self.timer.stop()
            self.flat=not self.flat
            self.finish()
            self.seq=None
            return
        value=(t if self.flat else 1-t)*len(self.seq.order)
        mesh=self.view.triangles.GetInput()
        mesh.GetPoints().SetData(numpy_to_vtk(self.seq.frame(value),deep=True))
        mesh.Modified()
        self.renderer.ResetCameraClippingRange()
        self.view.canvas.GetRenderWindow().Render()

    def finish(self):
        st=self.view.stretch
        self.button.setText("Replier" if self.flat else "Déplier")
        self.button.setEnabled(bool(st.d.n))
        st.toggle.setEnabled(not self.flat)
        if self.flat:
            for actor in self.lines:self.renderer.AddActor(actor)
        else:self.clear()
        self.view.update_mesh(self.blank if self.flat else st.mesh)
