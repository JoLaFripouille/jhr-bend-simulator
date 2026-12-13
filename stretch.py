"""Édition des faces planes de l'aperçu plié."""
import numpy as np
from formed_profile import BlankDesign


def planes(d):
    for side,edge in enumerate(d.edges):
        axis,end=divmod(side,2)
        sign=2*end-1
        sec=d.branch(side)
        def world(p):
            x,z=p
            u=sign*(x+d.half[axis,end])
            return np.array([0,u,z] if axis else [u,0,z])
        along=np.eye(3)[1-axis]
        for i,(_,turn) in enumerate(edge):
            a,b=sec[33*i+32:33*i+34]
            tangent=world(b.mean(0))-world(a.mean(0))
            tangent/=np.linalg.norm(tangent)
            normal=world(a[0])-world(a[1])
            normal/=np.linalg.norm(normal)
            normal*=-np.sign(turn)
            for k in (0,1):
                yield (side,i,"wall"),world(a[k]),world(b[k]),normal,along
            if i==len(edge)-1:
                yield (side,i,"tip"),world(b[0]),world(b[1]),tangent,along


def identify(d, points, faces, cell):
    triangles=points[faces]
    for key,a,b,normal,along in planes(d):
        relative=triangles[cell]-a
        if np.max(np.abs(relative@normal))>.0001:continue
        span=b-a
        u=relative@span/(span@span)
        if u.min()<-.0001 or u.max()>1.0001:continue
        mask=(np.abs((triangles-a)@normal).max(axis=1)<.0001)
        coords=(triangles-a)@span/(span@span)
        mask&=(coords.min(axis=1)>=-.0001)&(coords.max(axis=1)<=1.0001)
        return key,mask,normal
    # Chants latéraux d'un retour, y compris les coupes d'onglet.
    for side,edge in enumerate(d.edges):
        axis=side//2
        sec=d.branch(side)
        for i in reversed(range(len(edge))):
            a,b=sec[33*i+32:33*i+34]
            xy=triangles[:,:,[axis,2]].copy()
            xy[:,:,0]=xy[:,:,0]*(2*(side%2)-1)-d.half[axis,side%2]
            origin=a.mean(0)
            vec=b.mean(0)-origin
            u=(xy-origin)@vec/(vec@vec)
            n=(xy-origin)@(a[0]-a[1])/d.t**2
            mask=(u.min(1)>-.0001)&(u.max(1)<1.0001)&(np.abs(n).max(1)<.5001)&(np.ptp(n,axis=1)>.0001)&(np.ptp(u,axis=1)>.0001)
            if not mask[cell]:continue
            end=int(triangles[cell,:,1-axis].mean()>0)
            mask&=(triangles[:,:,1-axis].mean(1)>0)==end
            return (side,i,"end"+str(end)),mask,(2*end-1)*np.eye(3)[1-axis]
    return None


def shifted(d,key,value):
    side,i,kind=key
    axis,end=divmod(side,2)
    edges=[list(e) for e in d.edges]
    base=d.base.copy()
    trims=dict(d.trims)
    if kind.startswith("end"):
        k=f"{side}/{i}/{kind[-1]}"
        trims[k]=trims.get(k,0)+value
    elif kind=="tip" or i:
        index=i if kind=="tip" else i-1
        size,turn=edges[side][index]
        edges[side][index]=(size+(value if kind=="tip" else value/abs(np.sin(np.radians(edges[side][i][1])))),turn)
    else:
        delta=value/abs(np.sin(np.radians(edges[side][0][1])))
        base[axis]+=delta
        k=f"root/{side}"
        trims[k]=trims.get(k,0)+delta
    if not .1<=base[axis]<=100000 or any(not .1<=l<=100000 for l,_ in edges[side]):
        raise ValueError("Décalage hors limites")
    return BlankDesign(base,edges,d.t,d.material,d.v,trims=trims)


def shifted_many(d,keys,value):
    """Chaque plan sélectionné reçoit la même distance selon sa normale."""
    original={}
    for key,a,_,n,_ in planes(d):
        original.setdefault(key,(a+d.shift_center(),n))
    for key in sorted(keys,key=lambda k:(k[0],k[1],k[2]!="wall")):
        amount=value
        if key in original:
            origin,normal=original[key]
            now=next(a for k,a,*_ in planes(d) if k==key)+d.shift_center()
            amount-=np.dot(now-origin,normal)
        if abs(amount)>1e-8:d=shifted(d,key,amount)
    return d


def alignment_distance(seeds,selected,target):
    """Distance signée depuis la peau réellement pointée, épaisseur comprise."""
    a,b,c=target
    n=np.cross(b-a,c-a)
    if np.linalg.norm(n)<1e-10:raise ValueError("Référence dégénérée")
    n/=np.linalg.norm(n)
    distances=[]
    for key,triangle in seeds.items():
        direction=selected[key][0]
        if np.ptp((triangle-a)@n)>1e-5 or abs(direction@n)<1e-7:
            raise ValueError("Choisir une face de référence parallèle")
        distances.append(float((a-triangle[0])@n/(direction@n)))
    if np.ptp(distances)>1e-5:
        raise ValueError("Sélectionner des faces compatibles avec un même déplacement")
    return distances[0]


def face_mask(triangles,a,b,normal):
    span=b-a
    coords=(triangles-a)@span/(span@span)
    return ((np.abs((triangles-a)@normal).max(axis=1)<.0001)
            &(coords.min(axis=1)>=-.0001)&(coords.max(axis=1)<=1.0001))


def coplanar_faces(d, mesh, seeds):
    """Sélectionner sur les plans réels des triangles pointés, en coordonnées pièce."""
    points,faces=mesh
    triangles=points[faces]
    found=set()
    for triangle in seeds:
        a,b,c=triangle
        n=np.cross(b-a,c-a)
        length=np.linalg.norm(n)
        if length<1.e-12:continue
        n/=length
        remaining=np.max(np.abs((triangles-a)@n),axis=1)<.0001
        for cell in np.flatnonzero(remaining):
            if not remaining[cell]:continue
            hit=identify(d,points,faces,cell)
            if hit is None:continue
            key,mask,normal=hit
            match=mask & remaining
            remaining[mask]=False
            if key not in found:
                found.add(key)
                yield key,normal,match,triangles[cell]


from PySide6.QtCore import QObject,Qt,QEvent


class Stretch(QObject):
    def __init__(self,owner,view,mesh,spin):
        from PySide6.QtWidgets import QToolButton,QLabel,QHBoxLayout
        from scene import actor_for,triangle_mesh
        from vtkmodules.vtkRenderingCore import vtkCellPicker
        super().__init__(view)
        self.owner,self.view=owner,view
        self.canvas=view.canvas
        self.picker=vtkCellPicker()
        self.picker.PickFromListOn()
        self.picker.AddPickList(view.actor)
        self.picker.SetTolerance(.0001)
        self.toggle=QToolButton()
        self.toggle.setText("Étirer")
        self.toggle.setCheckable(True)
        self.label=QLabel("Choisir une face ou un chant")
        self.amount=spin(0,-100000,100000)
        self.align=QToolButton()
        self.align.setText("Aligner sur")
        self.align.setToolTip("Choisir une face parallèle comme référence")
        self.align.setCheckable(True)
        self.align.setEnabled(False)
        self.align.toggled.connect(self.reference_mode)
        self.flip=QToolButton()
        self.flip.setText("⇄ Inverser")
        self.ok=QToolButton()
        self.ok.setText("Appliquer")
        row=QHBoxLayout()
        for w in [self.toggle,self.label,self.amount,self.flip,self.ok]:
            row.addWidget(w)
        view.layout().insertLayout(2,row)
        self.overlay,self.filter=actor_for(triangle_mesh(*mesh))
        self.overlay.PickableOff()
        self.overlay.GetProperty().SetAmbient(.72)
        self.overlay.GetProperty().SetColor(1,.6,.05)
        mapper=self.overlay.GetMapper()
        mapper.SetResolveCoincidentTopologyToPolygonOffset()
        mapper.SetRelativeCoincidentTopologyPolygonOffsetParameters(-2,-2)
        self.canvas.renderer.AddActor(self.overlay)
        self.hover_actor,self.hover_filter=actor_for(triangle_mesh(*mesh))
        self.hover_actor.PickableOff()
        self.hover_actor.VisibilityOff()
        self.hover_actor.GetProperty().SetColor(.15,.83,.94)
        self.hover_actor.GetProperty().LightingOff()
        self.hover_actor.GetProperty().SetOpacity(.20)
        from vtkmodules.vtkFiltersCore import vtkFeatureEdges
        from vtkmodules.vtkRenderingCore import vtkActor,vtkPolyDataMapper
        self.hover_edges=vtkFeatureEdges()
        self.hover_edges.SetInputConnection(self.hover_filter.GetOutputPort())
        self.hover_edges.BoundaryEdgesOn()
        self.hover_edges.NonManifoldEdgesOff()
        self.hover_edges.ManifoldEdgesOff()
        self.hover_edges.FeatureEdgesOff()
        self.hover_edges.ColoringOff()
        outline=vtkPolyDataMapper()
        outline.SetInputConnection(self.hover_edges.GetOutputPort())
        outline.SetRelativeCoincidentTopologyLineOffsetParameters(-3,-3)
        self.hover_outline=vtkActor()
        self.hover_outline.SetMapper(outline)
        self.hover_outline.PickableOff()
        self.hover_outline.VisibilityOff()
        self.hover_outline.GetProperty().LightingOff()
        self.hover_outline.GetProperty().SetColor(1.,1.,1.)
        self.hover_outline.GetProperty().SetOpacity(.82)
        self.hover_outline.GetProperty().SetLineWidth(1.3)
        self.canvas.renderer.AddActor(self.hover_outline)
        self.hover_actor.GetMapper().SetRelativeCoincidentTopologyPolygonOffsetParameters(-1,-1)
        self.canvas.renderer.AddActor(self.hover_actor)
        self.cut_masks={}
        self.hover_cell=None
        self.canvas.setMouseTracking(True)
        self.arrow=None
        self.orbit=self.canvas.pick
        self.canvas.pick=self.pick
        self.canvas.stretch_tool=self
        self.selected={}
        self.seeds={}
        self.pending=False
        self.feedback=self.label
        self.drag=None
        self.toggle.toggled.connect(self.clear)
        self.flip.clicked.connect(lambda:self.amount.setValue(-self.amount.value() or -1))
        self.amount.valueChanged.connect(self.preview_move)
        self.amount.setParent(self.canvas)
        self.amount.hide()
        self.amount.setKeyboardTracking(True)
        self.amount.setStyleSheet("QDoubleSpinBox,QLineEdit{background:white;color:black;selection-background-color:white;selection-color:black;padding:3px; border:1px solid #50d7ca}")
        self.amount.lineEdit().returnPressed.connect(self.apply)
        self.ok.clicked.connect(self.apply)
        self.reset(owner.design,mesh)
        self.canvas.installEventFilter(self)

    def start_cut_pick(self,targets):
        from PySide6.QtWidgets import QWidget,QHBoxLayout,QComboBox,QPushButton,QLabel
        from new_sheet import cut_label
        self.clear_hover()
        p,f=self.mesh
        triangles=p[f]
        self.cut_masks={}
        for key in targets:
            side,index=key
            if side<0:
                mask=(abs(abs(triangles[:,0,2])-self.d.t/2)<.0001)&(np.ptp(triangles[:,:,2],axis=1)<.0001)
                for k in (0,1):
                    mask&=(triangles[:,:,k].min(1)>=-self.d.half[k,0]-.0001)&(triangles[:,:,k].max(1)<=self.d.half[k,1]+.0001)
            else:
                mask=np.zeros(len(f),bool)
                for k,a,b,n,_ in planes(self.d):
                    if k==(side,index,"wall"):mask|=face_mask(triangles,a,b,n)
            self.cut_masks[key]=mask
        self.cut_bar=QWidget()
        row=QHBoxLayout(self.cut_bar)
        row.setContentsMargins(2,2,2,2)
        row.addWidget(QLabel("Face à découper"))
        self.cut_menu=QComboBox()
        self.cut_menu.addItem("Cliquer en 3D…")
        for key in targets:self.cut_menu.addItem(cut_label(key))
        if len(targets)>1:self.cut_menu.addItem("Toutes les épaisseurs")
        self.cut_menu.activated.connect(lambda i:self.select_cut((targets+[None])[i-1]) if i else None)
        row.addWidget(self.cut_menu,1)
        cancel=QPushButton("Annuler")
        cancel.clicked.connect(self.owner.cancel_target)
        row.addWidget(cancel)
        self.view.layout().insertWidget(3,self.cut_bar)
        self.toggle.setEnabled(False)
        self.view.unfold.button.setEnabled(False)

    def stop_cut_pick(self):
        self.clear_hover(True)
        self.cut_masks={}
        self.cut_bar.hide()
        self.cut_bar.deleteLater()
        self.toggle.setEnabled(True)
        self.view.unfold.button.setEnabled(bool(self.d.n))

    def select_cut(self,key):
        if self.owner.cut_request:
            self.owner.commit_target(self.owner.cut_request[0],key)

    def reference_mode(self,on):
        if on and self.key is not None:
            self.amount.setValue(0)
            self.clear_hover()
            self.guide.VisibilityOff()
            self.arrow.VisibilityOff()
            self.amount.hide()
            self.feedback.setText("Cliquer sur la face de référence parallèle")
            self.canvas.setFocus()
            self.canvas.GetRenderWindow().Render()
        elif self.key is not None and self.toggle.isChecked():
            self.amount.show()
            self.draw_arrow()
        self.ok.setEnabled(not on and self.key is not None)
        self.flip.setEnabled(not on and self.key is not None)
        if hasattr(self,"all_button"):self.all_button.setEnabled(not on and self.key is not None)

    def align_to(self,cell):
        points,faces=self.mesh
        target=points[faces[cell]]
        try:
            if any(mask[cell] for _,_,mask in self.selected.values()):
                raise ValueError("Choisir une autre face comme référence")
            distance=alignment_distance(self.seeds,self.selected,target)
            value=round(distance,self.amount.decimals())
            if not self.amount.minimum()<=value<=self.amount.maximum():
                raise ValueError("Décalage hors plage")
            if value:
                d,_,delta,(moved,tri)=self.trial(value)
                # Refuser une référence entraînée par le pli déplacé.
                normal=np.cross(target[1]-target[0],target[2]-target[0])
                normal/=np.linalg.norm(normal)
                plane=(moved[tri]+delta-target[0])@normal
                if np.array_equal(faces,tri):
                    if np.max(abs(plane[cell]))>1e-5:
                        raise ValueError("Cette référence se déplace avec le pli")
                    for _,_,mask in self.selected.values():
                        if not np.any(np.max(abs(plane[mask]),axis=1)<.0051):
                            raise ValueError("Alignement impossible sur ce chant")
                elif not np.any(np.max(abs(plane),axis=1)<1e-5):
                    raise ValueError("Le plan de référence se déplace avec le pli")
        except (ValueError,ArithmeticError) as exc:
            self.feedback.setText(str(exc))
            return
        self.align.setChecked(False)
        self.amount.setValue(value)
        self.amount.setFocus()
        self.amount.selectAll()
        self.feedback.setText(f"Alignement · {value:+.2f} mm · Entrée pour valider" if value else "Faces déjà alignées")

    def clear_hover(self,render=False):
        self.hover_cell=None
        if self.hover_actor.GetVisibility():
            self.hover_actor.VisibilityOff()
            self.hover_outline.VisibilityOff()
            if render:self.canvas.GetRenderWindow().Render()

    def hover(self,event):
        from scene import triangle_mesh
        if (event.buttons() or self.drag is not None or self.d is not self.owner.design
                or self.owner.sketch is not None or self.canvas.cube_hit(event.position()) is not None
                or self.over_arrow(event) or not self.picker.Pick(*self.mouse_xy(event),0,self.canvas.renderer)):
            self.clear_hover(True)
            return
        cell=self.picker.GetCellId()
        if cell==self.hover_cell:return
        design,mesh=self.live if self.pending else (self.d,self.mesh)
        if self.cut_masks:
            result=next(((key,mask,None) for key,mask in self.cut_masks.items() if mask[cell]),None)
        else:result=identify(design,*mesh,cell)
        if self.align.isChecked() and result is None:
            pts,tri=mesh
            a,b,c=pts[tri[cell]]
            n=np.cross(b-a,c-a)
            if np.linalg.norm(n)>1e-10:
                n/=np.linalg.norm(n)
                result=(None,np.max(abs((pts[tri]-a)@n),axis=1)<1e-5,n)
        if result is None or result[0] in self.selected:
            self.clear_hover(True)
        else:
            points,faces=mesh
            self.hover_filter.SetInputData(triangle_mesh(points,faces[result[1]]))
            self.hover_actor.SetPosition(*design.shift_center())
            self.hover_outline.SetPosition(*design.shift_center())
            self.hover_outline.VisibilityOn()
            self.hover_actor.VisibilityOn()
            self.canvas.GetRenderWindow().Render()
        self.hover_cell=cell

    def eventFilter(self,obj,event):
        if self.cut_masks and event.type() in (QEvent.Type.ShortcutOverride,QEvent.Type.KeyPress) and event.key()==Qt.Key.Key_Escape:
            if event.type()==QEvent.Type.KeyPress:self.owner.cancel_target()
            event.accept()
            return True
        if obj is self.canvas:
            unfold=getattr(self.view,"unfold",None)
            if event.type()==QEvent.Type.MouseMove:
                if unfold and (unfold.flat or unfold.timer.isActive()):self.clear_hover(True)
                else:self.hover(event)
            elif event.type() in (QEvent.Type.Leave,QEvent.Type.MouseButtonPress,QEvent.Type.Wheel):
                self.clear_hover(True)
        if event.type() in (QEvent.Type.ShortcutOverride,QEvent.Type.KeyPress) and event.key()==Qt.Key.Key_Escape and self.toggle.isChecked():
            if event.type()==QEvent.Type.KeyPress:self.toggle.setChecked(False)
            event.accept()
            return True
        return super().eventFilter(obj,event)

    def clear(self):
        self.clear_hover()
        self.align.setChecked(False)
        self.align.setEnabled(False)
        self.selected.clear()
        self.seeds.clear()
        if hasattr(self,'all_button'):self.all_button.setEnabled(False)
        if self.feedback is not self.label:self.feedback.setText("Sélectionner une face · Ctrl+clic pour en ajouter" if self.toggle.isChecked() else "")
        self.drag=None
        if self.pending:
            self.pending=False
            self.view.actor.SetPosition(*self.d.shift_center())
            self.view.update_mesh(self.mesh)
        self.overlay.SetPosition(*self.d.shift_center())
        self.key=None
        self.label.setText("Choisir une face ou un chant" if self.toggle.isChecked() else "Navigation 3D")
        self.amount.hide()
        if self.arrow is not None:self.guide.VisibilityOff()
        self.overlay.VisibilityOff()
        if self.arrow is not None:self.arrow.VisibilityOff()
        for w in (self.amount,self.flip,self.ok):w.setEnabled(False)
        self.canvas.GetRenderWindow().Render()

    def reset(self,d,mesh):
        self.d,self.mesh=d,mesh
        self.clear()
        for actor in (self.view.actor,self.overlay):actor.SetPosition(*d.shift_center())

    def pick(self,x,y,add=False):
        if self.cut_masks:
            if self.picker.Pick(x,y,0,self.canvas.renderer):
                cell=self.picker.GetCellId()
                for key,mask in self.cut_masks.items():
                    if mask[cell]:return self.select_cut(key)
            self.feedback.setText("Choisir une face traversée par la découpe ou utiliser la liste 3D")
            return
        if not self.toggle.isChecked():return self.orbit(x,y)
        if self.d is not self.owner.design or self.owner.sketch is not None:
            self.feedback.setText("Terminer le tracé en 2D")
            return
        if not self.picker.Pick(x,y,0,self.canvas.renderer):
            if not add:self.clear()
            return
        self.choose(self.picker.GetCellId(),np.array(self.picker.GetPickPosition()),add)

    def choose(self,cell,hit=None,add=False):
        if self.align.isChecked():return self.align_to(cell)
        design,mesh=self.live if self.pending else (self.d,self.mesh)
        points,faces=mesh
        result=identify(design,points,faces,cell)
        if result is None:
            self.feedback.setText("Sélectionner une aile plane ou son chant")
            return
        key,mask,normal=result
        if not add:self.clear()
        if key in self.selected:
            del self.selected[key]
            del self.seeds[key]
        else:
            origin=hit if hit is not None else points[faces[cell]].mean(0)+design.shift_center()
            if design is not self.d:
                def center(d):
                    return next(((a+b)/2+d.shift_center() for k,a,b,*_ in planes(d) if k==key),d.shift_center())
                origin=origin+center(self.d)-center(design)
            triangle=points[faces[cell]].copy()
            if design is not self.d:
                triangle+=center(self.d)-center(design)
                triangle+=design.shift_center()-self.d.shift_center()
            self.seeds[key]=triangle
            self.selected[key]=(normal,origin,mask)
        self.activate_selection()

    def select_all(self):
        if self.d is not self.owner.design or self.owner.sketch is not None:return
        if not self.selected:return
        active=self.key
        for key,n,mask,tri in coplanar_faces(self.d,self.mesh,list(self.seeds.values())):
            if key in self.selected:continue
            self.seeds[key]=tri.copy()
            self.selected[key]=(n,tri.mean(0)+self.d.shift_center(),mask)
        self.selected[active]=self.selected.pop(active)
        self.activate_selection()

    def highlight(self,design,mesh):
        from scene import triangle_mesh
        points,faces=mesh
        triangles=points[faces]
        mask=np.zeros(len(faces),bool)
        for original,current in zip(planes(self.d),planes(design)):
            k,a,b,n,_=current
            if k in self.selected and abs((self.seeds[k][0]-original[1])@n)<.0001:
                mask|=face_mask(triangles,a,b,n)
        for k,(_,_,saved) in self.selected.items():
            if k[2].startswith("end") and len(saved)==len(mask):mask|=saved
        self.filter.SetInputData(triangle_mesh(points,faces[mask]))
        self.overlay.SetPosition(*design.shift_center())
        self.overlay.VisibilityOn()

    def activate_selection(self):
        if not self.selected:
            self.clear()
            return
        if hasattr(self,'all_button'):self.all_button.setEnabled(True)
        self.align.setEnabled(True)
        self.key=next(reversed(self.selected))
        self.normal,self.origin,_=self.selected[self.key]
        self.feedback.setText(f"{len(self.selected)} face(s) · Ctrl+clic pour modifier · Entrée valide · Échap annule")
        for w in (self.amount,self.flip,self.ok):w.setEnabled(True)
        self.amount.show()
        self.amount.raise_()
        if not self.pending:
            self.amount.blockSignals(True)
            self.amount.setValue(0)
            self.amount.blockSignals(False)
        self.preview_move()
        self.amount.setFocus()
        self.amount.selectAll()

    def draw_arrow(self):
        if self.key is None:return
        from vtkmodules.vtkFiltersSources import vtkArrowSource
        from vtkmodules.vtkRenderingCore import vtkActor,vtkPolyDataMapper
        if self.arrow is None:
            self.arrow=vtkActor()
            mapper=vtkPolyDataMapper()
            source=vtkArrowSource()
            mapper.SetInputConnection(source.GetOutputPort())
            self.arrow.SetMapper(mapper)
            self.arrow.PickableOff()
            self.arrow.GetProperty().SetColor(.1,1,.8)
            self.canvas.renderer.AddActor(self.arrow)
            from vtkmodules.vtkFiltersSources import vtkLineSource
            self.line=vtkLineSource()
            self.guide=vtkActor()
            guide_map=vtkPolyDataMapper()
            guide_map.SetInputConnection(self.line.GetOutputPort())
            self.guide.SetMapper(guide_map)
            self.guide.PickableOff()
            self.guide.GetProperty().SetColor(.1,1,.8)
            self.guide.GetProperty().LightingOff()
            self.canvas.renderer.AddActor(self.guide)
        a=self.arrow
        n=self.normal*(-1 if self.amount.value()<0 else 1)
        length=max(8,min(80,max(self.d.base)*.12))
        toward=np.array(self.canvas.renderer.GetActiveCamera().GetPosition())-self.origin
        self.arrow_vector=length*n
        anchor=self.origin+self.normal*self.amount.value()
        a.SetPosition(*(anchor if toward@n>=0 else anchor-length*n))
        a.SetScale(length)
        a.GetProperty().SetAmbient(.85)
        a.SetOrientation(0,0,0)
        axis=np.cross([1,0,0],n)
        if np.linalg.norm(axis)<1e-8:axis=[0,0,1]
        a.RotateWXYZ(np.degrees(np.arccos(np.clip(n[0],-1,1))),*axis)
        a.VisibilityOn()
        self.line.SetPoint1(*(anchor-2*length*n))
        self.line.SetPoint2(*(anchor+2*length*n))
        self.guide.VisibilityOn()
        x,y=self.project(anchor)/self.canvas.devicePixelRatioF()
        self.amount.move(max(0,min(int(x+20),self.canvas.width()-self.amount.width())),
                         max(0,min(int(self.canvas.height()-y-42),self.canvas.height()-self.amount.height())))
        self.canvas.renderer.ResetCameraClippingRange()
        self.canvas.GetRenderWindow().Render()

    def project(self,p):
        r=self.canvas.renderer
        r.SetWorldPoint(*p,1)
        r.WorldToDisplay()
        return np.array(r.GetDisplayPoint()[:2])

    def mouse_xy(self,event):
        p=event.position()
        return np.array([p.x(),self.canvas.height()-1-p.y()])*self.canvas.devicePixelRatioF()

    def over_arrow(self,event):
        if self.align.isChecked() or self.key is None or self.d is not self.owner.design:return False
        xy=self.mouse_xy(event)
        a=self.project(self.arrow.GetPosition())
        b=self.project(np.array(self.arrow.GetPosition())+self.arrow_vector)
        v=b-a
        u=np.clip((xy-a)@v/max(1e-8,v@v),0,1)
        return np.linalg.norm(xy-a-u*v)<=10*self.canvas.devicePixelRatioF()

    def begin_drag(self,event):
        if not self.over_arrow(event):return False
        xy=self.mouse_xy(event)
        step=self.project(self.origin+self.normal)-self.project(self.origin)
        if step@step<.0001:
            self.feedback.setText("Tourner la vue pour voir la flèche de côté.")
            return True
        # La profondeur varie pendant le déplacement en perspective.
        origin=self.origin+self.normal*self.amount.value()
        def clip(w):
            r=self.canvas.renderer
            cam=r.GetActiveCamera()
            matrix=cam.GetCompositeProjectionTransformMatrix(r.GetTiledAspectRatio(),0,1)
            return matrix.MultiplyPoint((*w,1))[3]
        depth=clip(origin)
        slope=(clip(origin+self.normal)-depth)/depth if depth else 0
        step=self.project(origin+self.normal)-self.project(origin)
        self.drag=(xy,step,self.amount.value(),slope)
        return True

    def move_drag(self,event,release=False):
        if self.drag is None:return False
        xy,step,initial,slope=self.drag
        pixels=(self.mouse_xy(event)-xy)@step/max(1e-8,step@step)
        value=initial+pixels/max(.01,1+slope*(1-pixels))
        self.amount.setValue(round(float(value),2))
        if release:
            self.drag=None
            self.amount.setFocus()
            self.amount.selectAll()
        return True

    def trial(self,value):
        from sheet_cut import cut_mesh
        d=shifted_many(self.d,self.selected,value)
        delta=d.shift_center()-self.d.shift_center()
        cuts=[list(c) for c in self.owner.cuts]
        for c in cuts:
            for j in range(1,5 if c[0]=="rect" else 3):c[j]-=delta[(j-1)%2]
        return d,cuts,delta,cut_mesh(d,cuts,**self.owner.corners)

    def preview_move(self):
        self.clear_hover()
        if self.key is None:return
        value=self.amount.value()
        try:
            d,_,_,mesh=self.trial(value) if value else (self.d,None,None,self.mesh)
        except (ValueError,ArithmeticError) as exc:
            self.feedback.setText(str(exc))
            return
        self.view.actor.SetPosition(*d.shift_center())
        self.live=d,mesh
        self.highlight(d,mesh)
        self.view.update_mesh(mesh)
        self.pending=bool(value)
        self.draw_arrow()

    def apply(self):
        from PySide6.QtCore import QSignalBlocker
        from sheet_cut import cut_mesh
        o=self.owner
        value=self.amount.value()
        if not value:
            self.toggle.setChecked(False)
            return
        if self.key is None or self.d is not o.design:return
        side=self.key[0]
        axis=side//2
        try:
            d,cuts,delta,_=self.trial(value)
            cut_mesh(d,cuts,progress=0,**o.corners)
        except (ValueError,ArithmeticError) as exc:
            getattr(self,"feedback",self.label).setText(str(exc))
            return
        self.pending=False
        o.finish()
        o.trims,o.edges,o.cuts=d.trims,d.edges,cuts
        with QSignalBlocker(o.base[0]),QSignalBlocker(o.base[1]),QSignalBlocker(o.side):
            for axis in (0,1):
                o.base[axis].setValue(d.base[axis])
                o.last_base[axis]=o.base[axis].value()
                o.sections[1-axis]-=delta[axis]
            o.side.setCurrentIndex(side)
        o.rows()
        self.toggle.setChecked(False)
        o.section.setFocus()
