"""Plan du bac STEP à partir des deux états de la presse, sans reconstruire ses découpes."""
from pathlib import Path
import json
import numpy as np
from manifold3d import Mesh64,Manifold,Error
from formed_profile import BlankDesign,FormedProfile
from developpe import flat_data,outside_height


def closed(points,tri):
    vertices=np.ascontiguousarray(points,dtype=float)
    for faces in (tri,tri[:,::-1]):
        solid=Manifold(Mesh64(vertices,np.ascontiguousarray(faces,dtype=np.uint64)))
        if solid.status()==Error.NoError and solid.volume()>0:
            return faces,solid
    raise ValueError("Le maillage STEP ne forme pas un solide fermé.")


class TrayPlan(BlankDesign):
    def __init__(self,w):
        part=w.part
        self.t,self.r=part.thickness,part.inner_radius
        self.material=w.quote.material.currentText()
        self.v=w.opening
        self.note=w.radius_note
        self.mounted=w.punch_ref,w.die_angle,w.die_ref
        self.n=len(part.frames)
        self.half=np.array([[-part.frames[i][4],part.frames[i+1][4]] for i in (3,1)])
        self.base=self.half.sum(axis=1)+2*(self.r+self.t)
        self.keys=[(2,1),(2,0),(3,0),(0,0),(1,0)]
        self.order=[self.keys[i] for i in w.order]
        self.edges=[[],[],[],[]]
        for k in (3,4,1,0,2):
            self.edges[self.keys[k][0]].append((outside_height(part,k),90))
        self.profiles=[FormedProfile("",1.,self.t,self.material,self.r,
                       [self.base[i//2],*(v for v,_ in edge)],[90]*len(edge),part.flat_k)
                       for i,edge in enumerate(self.edges)]
        points,tri,lines=flat_data(part,w.order,part.flat_k)
        self.step_lines=[(key,a,b) for key,(_,a,b) in zip(self.order,lines)]
        # Le fond est à z=0 dans le repère des coupes de l'éditeur.
        # Le recalcul du rayon déplace les centres de pli, pas le fond.
        z=points[:,2]
        shift=np.array([0.,0.,-(z.min()+z.max())/2])
        self.pts=part.points+shift
        self.faces,self.body=closed(self.pts,tri)
        _,self.blank=closed(points+shift,tri)

        polygons=self.blank.slice(0).simplify(.0001).to_polygons()
        holes=sorted(polygons,key=lambda p:np.prod(np.ptp(p,axis=0)))[:-1]
        self.sections=[]
        for axis in (1,0):
            intervals=[(p[:,axis].min()-2,p[:,axis].max()+2) for p in holes]
            candidates=[0.,*(v for pair in intervals for v in pair)]
            free=[v for v in candidates if abs(v)<self.half[axis].min() and not any(a<v<b for a,b in intervals)]
            self.sections.append(min(free,key=abs,default=0.))

    def bend_order(self):
        return self.order


def edit_plan(w):
    from PySide6.QtWidgets import QFileDialog,QMessageBox
    from PySide6.QtCore import QSettings,QUrl
    from PySide6.QtGui import QDesktopServices
    from sheet_layout import preview
    from sheet_pdf import export_pdf
    w.stop()
    try:
        settings=QSettings("JHR","BendSimulator")
        key="stepPlans/"+w.signature.hex()
        saved=json.loads(settings.value(key,"{}"))
        rep=w.step_path.stem
        design=TrayPlan(w)
        args=(design,[],{},rep,design.sections)
        offsets=preview(w,*args,saved=saved.get("layout"))
        if offsets is None:return
        initial=saved.get("path",str(w.step_path.with_suffix(".pdf")))
        path,_=QFileDialog.getSaveFileName(w,"Plan de pliage · "+rep,initial,"PDF (*.pdf)")
        if not path:return
        if Path(path).suffix.lower()!=".pdf":raise ValueError("Choisis un fichier PDF.")
        export_pdf(path,*args,offsets=offsets)
        settings.setValue(key,json.dumps(dict(layout=offsets,path=path)))
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(path)):
            QMessageBox.information(w,"Plan enregistré",path)
    except Exception as exc:
        QMessageBox.warning(w,"Plan de pliage",str(exc))
