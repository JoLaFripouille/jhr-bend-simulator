from m01 import M01
from scene import triangle_mesh
from vtkmodules.util.numpy_support import numpy_to_vtk
from lvd import (DATA, QApplication, QWidget, QTimer, QVBoxLayout, QHBoxLayout, QPushButton,
                 QSlider, Qt, QLabel, OrbitCanvas, vtkRenderer, vtkInteractorStyleTrackballCamera,
                 Preview, Path, rectangle, holder_section, mounting, cube_icon, projection)
from updates import window_title
import numpy as np
from PySide6.QtWidgets import QDoubleSpinBox, QSplitter, QButtonGroup, QScrollArea, QComboBox, QCheckBox
from handling import Transfer, center, ease

import json
from developpe import Analysis, flat_data, dot, outside_height
from temps_piece import PieceTime
from atelier import Workshop, load, check, STATIONS, FILE, select_machine
from PySide6.QtWidgets import QFileDialog, QMessageBox
from sections_m01 import Sections
from PySide6.QtCore import QElapsedTimer, QSignalBlocker
from scene import actor_for, prism
from marking import marking, flank

MATRICES={16:("TP00099",25,13),20:("TP00107",30,16),24:("TP00111",32,19)}
ORDER = (3,4,0,2,1)
# Scénarios de comparaison à 90°, sans calibration machine.
SPRING_DEFAULT=(2,"Matière hors table · 2° par défaut")
SPRING_HIGH={
    "Acier S235JRG2":(2,"S235 · Koventor"),
    "Acier S355J2G3":(3,"S355 · Koventor"),
    "Inox 304":(5,"304 · Koventor"),
    "Inox 316":(5,"304/316 · CNDY Press"),
    "Aluminium 5754 H22 (< 4 mm)":(4,"5754 · état non précisé · Koventor"),
    "Aluminium 5083 H111":(6,"5083 H111 · référence 2 mm · Ganesh"),
}


def polish(actor,strength):
    """Reflets de panneaux diffus en coordonnées caméra, sans texture externe."""
    prop=actor.GetProperty()
    prop.SetSpecular(strength*.62)
    prop.SetSpecularPower(46)
    shader=actor.GetShaderProperty()
    shader.AddFragmentShaderReplacement("//VTK::Light::Impl",True, """
        //VTK::Light::Impl
        vec3 eyeRay = normalize(vertexVCVSOutput.xyz);
        vec3 reflected = reflect(eyeRay,normalize(normalVCVSOutput));
        float band = reflected.y + 0.32*reflected.x;
        float panel = 1.0-smoothstep(0.055,0.27,abs(band-0.42));
        float strip = 1.0-smoothstep(0.015,0.10,abs(band+0.38));
        float rim = pow(1.0-clamp(abs(dot(eyeRay,normalVCVSOutput)),0.0,1.0),3.0);
        vec3 glint = vec3(0.88,0.94,1.0)*(panel+0.8*rim)+vec3(1.0,0.94,0.84)*strip;
        gl_FragData[0].rgb = mix(gl_FragData[0].rgb,vec3(1.0),min(glint*STRENGTH,vec3(0.62)));
    """.replace("STRENGTH",str(strength)),False)


class Trial(QWidget):
    def solid(self,section,span,color):
        actor=Preview.solid(self,section,span,color)
        polish(actor,.19 if color[0]>.8 or color[1]>.6 else .11)
        return actor

    def __init__(self,opening=16,workshop_path=FILE,*,demo=False):
        super().__init__()
        self.piece_name="Bac de démonstration" if demo else "Aucune pièce"
        self.opening=opening
        self.die_ref=MATRICES[opening][0]
        self.profiles={ref:row for row in DATA["profiles"] if row["height"]==159
                       for ref,name in row["refs"].items() if ref.startswith("TP") and name.endswith("10W")}
        self.punch_ref="TP00001"
        self.profile=self.profiles[self.punch_ref]
        self.setWindowTitle(window_title(f"{self.piece_name} · V{opening}"))
        self.resize(1200,760)
        self.setStyleSheet("QWidget{background:#142231;color:white;font:11pt 'Segoe UI'} QPushButton{padding:8px;background:#30475a;border-radius:4px} QPushButton:hover{background:#44647e} QPushButton:checked{background:#ffca76;color:#142231;font-weight:bold}")
        self.import_dir=Path.home()
        self.signature=b'demo-5'
        self.part=M01() if demo else None
        self.quote=None
        self.targets=[90.]*len(ORDER)
        self.bend_lengths=[self.part.bend_length(k) for k in ORDER] if demo else []
        self.workshop_path=workshop_path
        self.atelier=load(workshop_path)
        self.saved_machines=workshop_path.exists() and bool(json.loads(workshop_path.read_bytes()).get("machines"))
        self.windows=[]
        layout=QVBoxLayout(self)
        menu=QHBoxLayout()
        layout.addLayout(menu)
        for text,action in (("Importer STEP…",self.open_part),("Machines et stocks…",self.configure),("Développé…",self.analysis)):
            button=QPushButton(text)
            button.clicked.connect(action)
            menu.addWidget(button)
        self.analysis_button=button
        self.machine_pick=QComboBox()
        self.machine_pick.setStyleSheet("QComboBox{background:#30475a;padding:6px;border-radius:4px} QComboBox QAbstractItemView{selection-background-color:#44647e}")
        self.machine_pick.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.machine_pick.setMinimumContentsLength(9)
        self.machine_pick.setMaximumWidth(360)
        menu.addWidget(self.machine_pick,2)
        self.machine_pick.activated.connect(self.switch_machine)
        self.machine_label=QLabel()
        menu.addWidget(self.machine_label,1)
        self.show_machine()
        self.lighting=QCheckBox("Éclairage atelier")
        top=QHBoxLayout()
        layout.addLayout(top)
        home=self.home=QPushButton(cube_icon(),"Accueil")
        home.clicked.connect(self.reset_view)
        top.addWidget(home)
        detail=QPushButton("Pli actif")
        detail.clicked.connect(lambda:self.view(True))
        top.addWidget(detail)
        rear=QPushButton("Appui")
        rear.clicked.connect(lambda:self.view("rear"))
        top.addWidget(rear)
        back=QPushButton("Butées arrière")
        back.clicked.connect(lambda:self.view("back"))
        top.addWidget(back)
        parallel=self.parallel=QPushButton("Perspective")
        parallel.setCheckable(True)
        parallel.toggled.connect(self.project)
        top.addWidget(parallel)
        self.follow=QCheckBox("Suivi du pli")
        self.follow.setChecked(True)
        self.follow.toggled.connect(self.refocus)
        top.addWidget(self.follow)
        top.addStretch()
        from updates import UpdateButton
        self.updates=UpdateButton(self)
        top.addWidget(self.updates)
        self.dock_choice=QComboBox()
        self.dock_choice.addItems(["Vue auto","En bas","À droite"])
        self.dock_choice.setToolTip("Position de la liste des plis et de la coupe")
        self.dock_choice.setStyleSheet("QComboBox{background:#30475a;padding:5px}")
        menu.insertWidget(3,self.dock_choice)
        self.fps=QLabel("— FPS")
        self.fps.setFixedWidth(85)
        self.fps.setStyleSheet("color:#79e0be;font-weight:bold")
        top.addWidget(self.fps)
        self.frame_clock=QElapsedTimer()
        self.frame_clock.start()
        self.frames=0
        self.fps_timer=QTimer(self)
        self.fps_timer.timeout.connect(self.show_fps)
        self.fps_timer.start(500)
        lines=flat_data(self.part,ORDER,.44)[2] if demo else []
        tools=QHBoxLayout()
        layout.addLayout(tools)
        tools.addWidget(QLabel("Toute la ligne   ·   Matrices"))
        self.vbuttons={}
        self.vgroup=QButtonGroup(self)
        for v in MATRICES:
            button=QPushButton(f"V{v}")
            self.vgroup.addButton(button)
            button.setCheckable(True)
            button.setChecked(v==opening)
            button.setToolTip(f"{MATRICES[v][0]} · bord mini {MATRICES[v][2]} mm à 90°")
            button.clicked.connect(lambda _,v=v:self.change_tools(v,self.punch_ref))
            tools.addWidget(button)
            self.vbuttons[v]=button
        tools.addWidget(QLabel("  Poinçons"))
        self.punch=QComboBox()
        self.punch.setStyleSheet("QComboBox{background:#30475a;padding:6px}")
        for ref,row in self.profiles.items():
            self.punch.addItem(f"{row['refs'][ref]} R{row['radius']}  {row['angle']}°  {ref}",ref)
        self.punch.setCurrentIndex(self.punch.findData(self.punch_ref))
        self.punch.currentIndexChanged.connect(lambda _:self.change_tools(self.opening,self.punch.currentData()))
        tools.addWidget(self.punch)
        self.note=QLabel()
        tools.addWidget(self.note,1)
        tools.addStretch()
        line=QHBoxLayout()
        layout.addLayout(line)
        self.time_button=QPushButton("Matière et temps…")
        self.time_button.clicked.connect(self.edit_time)
        line.addWidget(self.time_button)
        self.time_summary=QLabel()
        line.addWidget(self.time_summary,1)
        line.addWidget(self.lighting)
        self.prepare_time()
        self.canvas=OrbitCanvas(self)
        self.body=QSplitter(Qt.Orientation.Horizontal)
        self.sidebar=QSplitter(Qt.Orientation.Vertical)
        self.docked_below=None
        self.ratios={False:(.69,.61),True:(.57,.32)}
        for split in (self.body,self.sidebar):
            split.setChildrenCollapsible(False)
            split.setHandleWidth(10)
            split.setStyleSheet("QSplitter::handle{background:#142231;border:0;border-radius:0}")
            split.splitterMoved.connect(self.remember_sizes)
        layout.addWidget(self.body,1)
        self.canvas.setMinimumSize(220,160)
        self.body.addWidget(self.canvas)
        self.body.addWidget(self.sidebar)
        scroll=QScrollArea()
        scroll.setMinimumSize(236,84)
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea{border:0}")
        panel=QWidget()
        scroll.setWidget(panel)
        self.sidebar.addWidget(scroll)
        side=QVBoxLayout(panel)
        side.setContentsMargins(8,6,0,6)
        self.scroll=scroll
        side.setSpacing(3)
        self.count=QLabel()
        side.addWidget(self.count)
        self.bends=[]
        for i in range(len(ORDER)):
            button=QPushButton()
            button.setFixedHeight(30)
            button.setStyleSheet("padding:4px")
            button.setCheckable(True)
            button.clicked.connect(lambda _,i=i:self.seek(i))
            side.addWidget(button)
            self.bends.append(button)
        self.tool_note()
        side.addStretch()
        self.renderer=self.canvas.renderer=vtkRenderer()
        self.renderer.SetBackground(.1,.15,.2)
        self.renderer.SetBackground2(.23,.30,.37)
        self.renderer.GradientBackgroundOn()
        win=self.canvas.GetRenderWindow()
        win.AddRenderer(self.renderer)
        win.AddObserver("EndEvent",self.frame_rendered)
        self.canvas.install_cube()
        win.GetInteractor().SetInteractorStyle(vtkInteractorStyleTrackballCamera())
        self.canvas.Initialize()
        self.upper=[]
        self.lower=[]
        section=self.profile['section']
        face,level,room=flank(section)
        tang=tuple((y,z+159) for y,z in mounting('10W')[0])
        die,half=self.die_shape()
        self.segments=[]
        for start,sizes in STATIONS:
            for n,size in enumerate(sizes):
                span=(start,start+size)
                self.segments.append((span,size,start+size/2))
                gold=(.97,.63,.22) if n%2 else (.91,.54,.16)
                self.upper.append(self.solid(section,span,gold))
                self.upper.append(self.solid(tang,span,gold))
                self.lower.append(self.solid(die,span,(.22,.67-.07*(n%2),.59)))
                mark=marking('D10W R1 78° TP00001',size,start+size/2,face,level,room)
                self.renderer.AddActor(mark)
                self.upper.append(mark)
                stamp=marking(f"V{opening} R{opening/10:.1f} 78° {self.die_ref}",size,start+size/2,half,-43,58)
                self.renderer.AddActor(stamp)
                self.lower.append(stamp)
                start+=size
        beam=(-1500,1500)
        self.upper.append(self.solid(holder_section('10W',159),beam,(.3,.45,.59)))
        self.upper.append(self.solid(rectangle(108,214,282),beam,(.47,.58,.68)))
        self.solid(rectangle(120,-200,-90),beam,(.43,.54,.66))
        self.mesh=triangle_mesh(self.part.points,self.part.tri) if demo else triangle_mesh([],[])
        self.sheet,_=actor_for(self.mesh)
        self.sheet.GetProperty().SetColor(.91,.94,1)
        self.sheet.GetProperty().SetAmbient(.28)
        self.sheet.GetProperty().SetDiffuse(.69)
        polish(self.sheet,.30)
        self.renderer.AddActor(self.sheet)
        from vtkmodules.vtkRenderingCore import vtkLight, vtkTextActor
        self.lights=[(lamp,lamp.GetIntensity()) for lamp in self.renderer.GetLights()]
        self.key=vtkLight()
        self.key.SetLightTypeToSceneLight()
        self.key.SetPosition(-1600,-1200,2400)
        self.key.SetColor(1,.94,.86)
        self.renderer.AddLight(self.key)
        self.lighting.setChecked(True)
        self.light_scene(True,False)
        self.lighting.toggled.connect(self.light_scene)
        self.canvas.plate=None
        self.fingers=[]
        for sign in (-1,1):
            self.fingers.append(self.finger(sign))
        self.rail=self.solid(((-658,-90),(-278,-90),(-278,-56),(-658,-56)),beam,(.2,.35,.54))
        self.high_stops=set()
        self.level=QCheckBox("Butée haute · appui bas")
        self.level.clicked.connect(self.set_level)
        self.gauge=QLabel()
        gauge_row=QHBoxLayout()
        gauge_row.addWidget(self.level)
        gauge_row.addWidget(self.gauge,1)
        layout.addLayout(gauge_row)
        bar=QHBoxLayout()
        layout.addLayout(bar)
        self.play=QPushButton("Lecture")
        bar.addWidget(self.play)
        self.speed=QComboBox()
        for factor in (.25,.5,1,1.5,2):
            self.speed.addItem(f"× {factor:g}".replace(".",","),factor)
        self.speed.setCurrentIndex(2)
        self.speed.setToolTip("Vitesse de lecture")
        self.speed.setStyleSheet("QComboBox{background:#30475a;padding:6px;min-width:76px}")
        bar.addWidget(self.speed)
        self.counter=QLabel()
        self.counter.setStyleSheet("font:bold 11pt 'Consolas'; color:#8ce5dc")
        self.counter.setToolTip("Animation · temps écoulé / durée totale à ×1 · hors chiffrage")
        bar.addWidget(self.counter)
        self.clock=QElapsedTimer()
        self.timeline=np.r_[0,np.cumsum([30 if n%200>=90 else 45 for n in range(900)])]
        self.moves=[Transfer(self.pose(i,90)[0],self.pose(i+1,0)[0],angle)
                    for i,angle in enumerate([180,90,180,-180])] if self.part else []
        from bend_slider import BendSlider
        self.slider=BendSlider(lines)
        self.slider.jump.connect(self.jump_to_angle)
        self.slider.setRange(0,900)
        bar.addWidget(self.slider)
        self.status=QLabel()
        self.status.setMinimumWidth(215)
        self.status.setWordWrap(True)
        bar.addWidget(self.status)
        self.timer=QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self.advance)
        self.play.clicked.connect(self.toggle)
        from PySide6.QtGui import QShortcut, QKeySequence
        self.play_shortcut = QShortcut(QKeySequence("Space"), self)
        self.play_shortcut.setAutoRepeat(False)
        self.play_shortcut.activated.connect(self.toggle)
        self.play.setToolTip("Espace · Lecture / Pause")
        self.slider.sliderPressed.connect(self.stop)
        self.slider.valueChanged.connect(self.render)
        footer=self.spring_note=QLabel()
        bottom=QHBoxLayout()
        layout.addLayout(bottom)
        bottom.addWidget(QLabel("Retour élastique"))
        self.auto_spring=QCheckBox("Auto · valeur haute")
        self.auto_spring.setChecked(True)
        bottom.addWidget(self.auto_spring)
        self.spring=QDoubleSpinBox()
        self.spring.setRange(0,8)
        self.spring.setDecimals(1)
        self.spring.setSingleStep(.5)
        self.spring.setSuffix("°")
        self.spring.setSpecialValueText("Désactivé")
        self.spring.setStyleSheet("background:#30475a;padding:4px")
        self.spring.setToolTip("Réouverture supposée et compensée à chaque pli. Valeur illustrative sans prédiction matière.")
        bottom.addWidget(self.spring)
        self.spring_table=QPushButton("Table")
        self.spring_table.clicked.connect(self.show_spring_table)
        bottom.addWidget(self.spring_table)
        bottom.addWidget(footer,1)
        self.apply_spring()
        self.auto_spring.toggled.connect(self.apply_spring)
        self.spring.valueChanged.connect(self.spring_changed)
        for label in (footer,self.gauge,self.machine_label,self.time_summary,self.note):
            label.setWordWrap(True)
        self.index=-1
        self.sections=Sections(self)
        self.bend_time=vtkTextActor()
        self.bend_time.PickableOff()
        anchor=self.bend_time.GetPositionCoordinate()
        anchor.SetCoordinateSystemToNormalizedViewport()
        anchor.SetValue(.018,.976)
        style=self.bend_time.GetTextProperty()
        style.SetVerticalJustificationToTop()
        style.SetFontSize(17)
        style.SetBold(True)
        style.SetColor(.9,.98,1)
        style.SetBackgroundColor(.04,.09,.13)
        style.SetBackgroundOpacity(.85)
        self.renderer.AddViewProp(self.bend_time)
        self.update_bend_time()
        self.sidebar.insertWidget(0,self.sections)
        self.body.handle(1).setToolTip("Glisser pour répartir la vue 3D et le panneau de coupe")
        self.sidebar.handle(1).setToolTip("Glisser pour répartir la coupe et la liste des plis")
        self.dock_choice.currentIndexChanged.connect(self.arrange_views)
        self.detail=False
        self.piece_controls=(self.analysis_button,self.time_button,detail,rear,self.follow,self.play,
                             self.level,self.speed,self.slider,self.counter,self.gauge,self.auto_spring,self.spring)
        self.display_piece(lines)
        self.render(self.slider.value())
        self.canvas.fit_bend=self.fit_view

    def display_piece(self,lines):
        ready=self.part is not None
        self.count.setText("5 plis   ·   4 reprises" if ready else "0 pli")
        self.sheet.SetVisibility(ready)
        self.bend_time.SetVisibility(ready)
        self.play_shortcut.setEnabled(ready)
        for widget in self.piece_controls:
            widget.setVisible(ready)
        for i,button in enumerate(self.bends):
            button.setVisible(ready)
            if ready:
                height=f"{outside_height(self.part,ORDER[i]):g}".replace(".",",")
                button.setIcon(dot(lines[i][0]))
                button.setText(f"Pli {i+1}   ·   {lines[i][0]}   ·   H ext. {height} mm")
        self.tool_note()

    def install_tray(self,path,part):
        from hashlib import sha256
        signature=sha256(path.read_bytes()).digest()
        lengths=[part.bend_length(k) for k in ORDER]
        lines=flat_data(part,ORDER,.44)[2]
        previous=self.part
        self.part=part
        try:
            moves=[Transfer(self.pose(i,90)[0],self.pose(i+1,0)[0],angle)
                   for i,angle in enumerate([180,90,180,-180])]
            for i in range(len(ORDER)):
                self.locate(i)
        except ValueError:
            self.part=previous
            raise
        self.moves=moves
        self.signature=signature
        self.bend_lengths=lengths
        self.high_stops.clear()
        self.mesh.DeepCopy(triangle_mesh(part.points,part.tri))
        self.piece_name=path.name
        self.setWindowTitle(window_title(f"{path.name} · V{self.opening}"))
        self.index=-1
        with QSignalBlocker(self.slider):
            self.slider.setValue(0)
            self.slider.set_lines(lines)
        self.display_piece(lines)
        if self.quote is not None:
            self.quote.deleteLater()
        self.prepare_time()
        self.render(0)
        self.reset_view()

    def remember_sizes(self,*_):
        if self.docked_below is not None:
            self.ratios[self.docked_below]=tuple(split.sizes()[0]/max(1,sum(split.sizes()))
                                             for split in (self.body,self.sidebar))

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,"sections"):
            self.arrange_views()

    def arrange_views(self,*_):
        auto=self.height()>self.width()
        below=(auto,True,False)[self.dock_choice.currentIndex()]
        if below==self.docked_below:
            return
        self.docked_below=below
        h,v=Qt.Orientation.Horizontal,Qt.Orientation.Vertical
        self.body.setOrientation(v if below else h)
        self.sidebar.setOrientation(h if below else v)
        self.sidebar.insertWidget(0,self.scroll if below else self.sections)
        for split,ratio in zip((self.body,self.sidebar),self.ratios[below]):
            split.setSizes([round(2000*ratio),round(2000*(1-ratio))])
        self.scroll.ensureWidgetVisible(self.bends[max(0,self.index)])

    def die_shape(self):
        v=self.opening/2
        half=MATRICES[self.opening][1]/2
        return ((-half,-90),(half,-90),(half,0),(v,0),(0,-v/np.tan(np.deg2rad(39))),(-v,0),(-half,0)),half

    def tool_note(self):
        if self.part is None:
            return
        minimum=MATRICES[self.opening][2]
        heights=[round(outside_height(self.part,k),3) for k in ORDER]
        margin=min(heights)-minimum
        text=f"Bord {min(heights):g} mm / mini {minimum} mm · "
        self.note.setText(text+(f"manque {abs(margin):g} mm" if margin<0 else f"marge {margin:g} mm"))
        self.note.setStyleSheet("color:#ffcb78" if margin<0 else "color:#79e0be")

        for i,button in enumerate(self.bends):
            short=heights[i]<minimum
            button.setText(button.text().split("  ⚠")[0]+("  ⚠" if short else ""))
            button.setToolTip(f"Retour trop court selon LVD · minimum {minimum} mm" if short else "")

    def change_tools(self,opening,ref):
        lower=opening!=self.opening
        upper=ref!=self.punch_ref
        if not (lower or upper):
            return
        self.stop()
        self.opening=opening
        self.die_ref=MATRICES[opening][0]
        self.punch_ref=ref
        row=self.profile=self.profiles[ref]
        die,half=self.die_shape()
        section=row["section"]
        face,level,room=flank(section)
        def update(body,profile,stamp,new):
            # Conserver les acteurs reliés à la coupe et au sélecteur 3D.
            normals=body.GetMapper().GetInputAlgorithm()
            normals.GetInputAlgorithm().SetInputData(prism((profile,),profile,span))
            stamp.SetMapper(new.GetMapper())
            stamp.SetTexture(new.GetTexture())
        for n,(span,size,x) in enumerate(self.segments):
            if lower:
                mark=marking(f"V{opening} R{opening/10:.1f} 78° {self.die_ref}",size,x,half,-43,58)
                update(self.lower[2*n],die,self.lower[2*n+1],mark)
            if upper:
                mark=marking(self.punch.currentText(),size,x,face,level,room)
                update(self.upper[3*n],section,self.upper[3*n+2],mark)
        if lower:
            self.moves=[Transfer(self.pose(i,90)[0],self.pose(i+1,0)[0],angle)
                        for i,angle in enumerate([180,90,180,-180])] if self.part else []
        self.setWindowTitle(window_title(f"{self.piece_name} · V{opening}"))
        self.tool_note()
        self.show_machine()
        if self.quote is not None:
            self.quote.deleteLater()
        self.prepare_time()
        self.render(self.slider.value())
        self.sections.slice.update()

    def light_scene(self,on,redraw=True):
        self.key.SetIntensity(.52 if on else 0)
        for lamp,intensity in self.lights:
            lamp.SetIntensity(intensity*(.85 if on else 1))
        self.renderer.SetSSAORadius(44 if on else 24)
        self.renderer.SetSSAOBias(.32 if on else .45)
        self.renderer.SetSSAOKernelSize(48 if on else 32)
        self.sheet.GetProperty().SetSpecular(.38 if on else .186)
        self.sheet.GetProperty().SetSpecularPower(25 if on else 46)
        if redraw:
            self.canvas.GetRenderWindow().Render()

    def show_machine(self):
        machine=self.atelier['machines'][self.atelier['active']]
        saved=self.saved_machines
        pick=self.machine_pick
        with QSignalBlocker(pick):
            pick.clear()
            if saved:
                for index,item in enumerate(self.atelier["machines"]):
                    pick.addItem(item["name"],index)
            else:
                pick.addItem(machine["name"]+" · par défaut")
                pick.addItem("Aucune machine paramétrée")
                pick.model().item(1).setEnabled(False)
            pick.insertSeparator(pick.count())
            pick.addItem("Configurer les machines…",-1)
            pick.setCurrentIndex(self.atelier["active"])
            pick.setToolTip(pick.currentText())
            pick.view().setMinimumWidth(max(260,pick.view().sizeHintForColumn(0)+36))
        self.machine_label.setText(f"{machine['length']} mm · {machine['stock']} · {check(self.atelier,self.die_ref,self.punch_ref)}")

    def switch_machine(self,row):
        selected=self.machine_pick.itemData(row)
        self.machine_pick.setCurrentIndex(self.atelier["active"])
        if selected==-1:
            self.configure()
        elif selected is not None and selected!=self.atelier["active"]:
            self.stop()
            try:
                self.atelier=select_machine(self.workshop_path,self.atelier,selected)
            except (OSError,ValueError) as error:
                QMessageBox.warning(self,"Choix de la machine",str(error))
                self.atelier=load(self.workshop_path)
            if self.quote is not None:
                self.quote.deleteLater()
            self.prepare_time()
            self.show_machine()

    def analysis(self):
        self.stop()
        stations=[sum(STATIONS[int(i<2)][1]) for i in range(len(ORDER))]
        dialog=Analysis(self,self.part,ORDER,self.moves,stations)
        dialog.exec()
        dialog.deleteLater()

    def update_bend_time(self):
        if self.part is None:
            return
        minutes,seconds=divmod(self.quote.spins["press"].value(),60)
        duration=(f"{int(minutes)} min " if minutes else "")+f"{seconds:.2f} s"
        self.bend_time.SetInput(" Temps estimé du pli · "+duration.replace(".",",")+" ")

    def prepare_time(self):
        if self.part is None:
            self.time_summary.setText("Importer un STEP pour commencer")
            return
        self.quote=PieceTime(self,self.signature.hex(),self.part.thickness,self.part.inner_radius,
                             max(self.bend_lengths),min(outside_height(self.part,k) for k in ORDER),len(ORDER),self.opening,self.atelier)
        self.time_summary.setText(self.quote.summary+"   ·   Indépendant de la vitesse de lecture")

        if hasattr(self,"auto_spring"):
            self.update_bend_time()
            self.apply_spring()

    def show_spring_table(self):
        self.stop()
        rows="".join(f"<tr><td>{name}</td><td><b>{angle}°</b></td><td>{source}</td></tr>"
                     for name,(angle,source) in [*SPRING_HIGH.items(),("Autre / non renseignée",SPRING_DEFAULT)])
        QMessageBox.information(self,"Retour élastique estimé",
            "<b>Simulation · valeurs hautes pour un pli à 90°</b>"
            "<table cellspacing='9'><tr><th>Matière</th><th>Retour</th><th>Référence</th></tr>"+rows+
            "</table>Hypothèses de comparaison, à confirmer sur éprouvette.")

    def apply_spring(self,*_):
        if self.part is None:
            return
        auto=self.auto_spring.isChecked()
        degrees,source=SPRING_HIGH.get(self.quote.material.currentText(),SPRING_DEFAULT)
        self.spring.setEnabled(not auto)
        if auto:
            with QSignalBlocker(self.spring):
                self.spring.setValue(degrees)
        self.spring_note.setText((source if auto else "Manuel")+" · Hypothèse à 90° · Appui et collisions non validés")
        if hasattr(self,"sections"):
            self.spring_changed()

    def edit_time(self):
        self.stop()
        self.quote.exec()
        if self.quote is not None:
            self.quote.deleteLater()
        self.prepare_time()

    def configure(self):
        self.stop()
        dialog=Workshop(self,DATA,self.workshop_path)
        if dialog.exec():
            self.atelier=dialog.data
            self.saved_machines=True
            if self.quote is not None:
                self.quote.deleteLater()
            self.prepare_time()
            self.show_machine()
        dialog.deleteLater()

    def open_part(self):
        self.stop()
        filename,_=QFileDialog.getOpenFileName(self,"Importer une pièce",str(self.import_dir),"STEP (*.step *.stp)")
        if filename:
            self.open_step(Path(filename))

    def open_step(self,path):
        try:
            self.load_part(path)
        except (OSError,ValueError,RuntimeError) as error:
            QMessageBox.warning(self,"Import STEP",str(error))

    def load_part(self,path):
        from step_import import step_faces,identify_bends,triangulate
        from app import Simulator
        self.stop()
        self.import_dir=path.parent
        geometry=step_faces(path)
        try:
            identify_bends(geometry[1])
        except ValueError:
            try:
                tray=M01.from_step(*geometry)
                self.install_tray(path,tray)
            except ValueError:
                pass
            else:
                return self
            from vue_piece import PartView
            mesh=triangulate(*geometry,np.eye(3))
            child=PartView(path,mesh)
        else:
            child=Simulator()
            child.load_step(path,geometry)
        child.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.windows.append(child)
        child.destroyed.connect(lambda *_: self.windows.remove(child) if child in self.windows else None)
        child.show()
        return child

    def finger(self,sign):
        # Contour vu de dessus, Easy-Form p. 6. Épaisseurs et chariot indicatifs.
        group=[]
        def plan(outline,z0,z1,color):
            section=[(sign*(49-x),-y) for x,y in outline]
            actor=self.solid(section,(z0,z1),color)
            actor.RotateWXYZ(-120,1,1,1)
            group.append(actor)
        def arc(x,y,r,start,end):
            return [(x+r*np.cos(a),y+r*np.sin(a)) for a in np.linspace(
                np.radians(start),np.radians(end),10)]
        import json
        shape=json.loads(Path(__file__).with_name("Doigt-LVD.json").read_text())
        plan(shape["nose"],-1,8,(.68,.74,.8))
        plan(shape["base"],-1,8,(.61,.68,.76))
        plan(shape["step"],8,17,(.77,.82,.86))
        plan(shape["side"],8,17,(.77,.82,.86))
        plan([(24,88),(74,88),(74,132),(89,132),(89,150),(9,150),(9,132),(24,132)],
             -1,17,(.56,.63,.72))
        for x,y in [(18,137),(80,137),(12,118),(86,118)]:
            z=17
            plan(arc(x,y,4,0,330),z,z+.6,(.14,.2,.26))
            plan(arc(x,y,2.4,0,300)[::2],z+.6,z+1,(.64,.72,.79))
        axis=0
        group.append(self.solid(((-675,-44),(-270,-44),(-270,4),(-150,4),(-150,20),(-175,26),(-675,26)),
                                (axis-47,axis+47),(.52,.59,.65)))
        group.append(self.solid(((-385,-56),(-310,-56),(-310,-44),(-385,-44)),
                                (axis-44,axis+44),(.26,.39,.53)))
        return group

    def pose(self,i,a):
        points,tip=self.part.press(ORDER[:i],ORDER[i],a,self.opening)
        points[:,:2]*=-1
        points[:,0]+=1427.5 if i<2 else -205
        return points,tip

    def refocus(self,on):
        if on:
            self.track_bend(reset=True)
            self.renderer.ResetCameraClippingRange()
            self.canvas.GetRenderWindow().Render()

    def fit_view(self):
        if self.follow.isChecked() and self.timer.isActive():
            self.track_bend()

    def bend_distance(self,cam,length,slope):
        # Projection de la demi-longueur sur les deux axes de la fenêtre.
        sight=np.array(cam.GetDirectionOfProjection())
        right=np.cross(sight,cam.GetViewUp())
        right/=np.linalg.norm(right)
        up=np.cross(right,sight)
        aspect=max(.1,self.renderer.GetTiledAspectRatio())
        half=length/2
        extent=half*max(abs(right[0])/aspect,abs(up[0]))
        # En perspective, réserver aussi le recul du bout le plus proche.
        depth=0 if cam.GetParallelProjection() else half*abs(sight[0])
        return max(880.,half+420.,depth+extent/(.78*slope))

    def track_bend(self,reset=False):
        if self.part is None:
            return
        cam=self.renderer.GetActiveCamera()
        i,t,tip=self.phase
        # Approche du poste suivant sur la fin du transfert, puis ouverture au retour.
        if t>=170 and i<4:
            i+=1
            t-=200
            tip=3
        approach=ease(t/18) if i==0 else ease((t+30)/48)
        release=0 if i==4 else ease((t-75)/36)
        weight=approach*(1-release)
        station=np.array([1427.5 if i<2 else -205.,0.,min(tip,3.)])
        overview=np.array([0.,820.,100.])
        target=overview+(station-overview)*weight
        # Interpolation logarithmique pour une vitesse apparente de zoom régulière.
        slope=np.tan(np.radians(cam.GetViewAngle()/2))
        length=self.bend_lengths[i]
        close=self.bend_distance(cam,length,slope)
        wide=max(7600.,close*1.12)
        distance=wide*(close/wide)**weight
        old=cam.GetParallelScale()/slope if cam.GetParallelProjection() else cam.GetDistance()
        gain=1 if reset else old/self.base_distance
        if length>1000 and weight>0:
            gain=max(gain,close/distance)
        self.base_distance=distance
        sight=np.array(cam.GetDirectionOfProjection())
        cam.SetPosition(*(target-sight*distance*gain))
        cam.SetFocalPoint(*target)
        cam.SetParallelScale(distance*gain*slope)

    def reset_view(self):
        self.parallel.setChecked(False)
        self.view(False)

    def project(self,on):
        self.parallel.setText("Parallèle" if on else "Perspective")
        projection(self.renderer.GetActiveCamera(),on)
        self.fit_view()
        self.renderer.ResetCameraClippingRange()
        self.canvas.GetRenderWindow().Render()

    def view(self,detail):
        if detail is True:
            if self.follow.isChecked():
                self.refocus(True)
            else:
                self.follow.setChecked(True)
            return
        if detail:
            self.follow.setChecked(False)
        self.detail=detail
        self.canvas.anchor=None
        cam=self.renderer.GetActiveCamera()
        if detail=="back":
            x,y,z=0,-125,0
            direction=(-850,-2800,1860)
        elif detail=="rear":
            x,y,z=self.fingers[0][0].GetPosition()
            direction=(-230,-135,235)
        else:
            x,y,z=self.focus
            direction=(-3050,5850,3200)
        cam.SetFocalPoint(x,y,z)
        cam.SetPosition(*(np.array([x,y,z])+direction))
        cam.SetParallelScale(np.linalg.norm(direction)*np.tan(np.radians(cam.GetViewAngle()/2)))
        cam.SetViewUp(0,0,1)
        cam.OrthogonalizeViewUp()
        if self.follow.isChecked():
            self.track_bend(reset=True)
        self.renderer.ResetCameraClippingRange()
        self.canvas.GetRenderWindow().Render()

    def locate(self,i):
        # Intersection des triangles avec les deux plans des doigts à la mise en butée.
        flat,_=self.part.press(ORDER[:i],ORDER[i],0,self.opening)
        flat[:,:2]*=-1
        tri=flat[self.part.tri]
        u=tri.reshape(-1,3)
        v=np.roll(tri,1,axis=1).reshape(-1,3)
        stops=[]
        # Grandes faces vers l’extérieur, ergots vers le centre (LVD p. 6).
        spread=57.5 if i<2 else 850
        for x in (-spread,spread):
            cross=(u[:,0]<x)&(v[:,0]>=x)
            a,b=u[cross],v[cross]
            q=a+(b-a)*((x-a[:,0])/(b[:,0]-a[:,0]))[:,None]
            y=q[:,1].min()
            edge=q[np.abs(q[:,1]-y)<1e-5,2]
            stops.append(((1427.5 if i<2 else -205)+x,y,(edge.min()+edge.max())/2))
        if i in self.high_stops:
            # Deuxième face en retrait de 50 mm, dessus du nez inférieur à Z=0.
            stops=[(x,y+50,-8.) for x,y,z in stops]
        return stops

    def set_level(self,on):
        self.stop()
        i=self.index
        if on:
            self.high_stops.add(i)
        else:
            self.high_stops.discard(i)
        self.index=-1
        self.render(self.slider.value())

    def position_gauges(self,i,t):
        if i!=self.index:
            self.stops=np.array(self.locate(i))
            self.level.setChecked(i in self.high_stops)
            self.level.setEnabled(i not in (2,3))
            self.level.setToolTip("Le nez inférieur de 50 mm empiéterait sur la matrice" if i in (2,3) else "Réglage par pli, géométrie indicative")
            self.next_stops=np.array(self.locate(min(i+1,4)))
        retreat=65*max(0,min(1,(t-20)/6))
        transfer=i<4 and t>90
        u=min(1,max(0,(t-116)/52))
        u=u*u*(3-2*u)
        targets=self.stops
        if transfer:
            targets=(1-u)*self.stops+u*self.next_stops
            retreat=65*max(0,min(1,(180-t)/12))
        for group,(x,y,z) in zip(self.fingers,targets):
            for actor in group:
                actor.SetPosition(x,y-retreat,z)
        self.rail.SetPosition(0,targets[0,1]-retreat,z)
        state="Transfert" if transfer else "En appui" if not retreat else "Retrait" if retreat<65 else "Dégagées"
        if i in self.high_stops:
            y-=50
            z=7 if i==4 else 1.5
        warning="   ·   Appui à vérifier" if -y<self.opening/2 else ""
        if transfer:
            self.gauge.setText(f"Transfert vers pli {i+2}   ·   Z1 {targets[0,0]:.0f} mm   ·   Z2 {targets[1,0]:.0f} mm   ·   Origine au milieu de la ligne")
            return
        self.gauge.setText(f"{state}   ·   Axe au bord {abs(y):.2f} mm   ·   "
                           f"Contact Z {z:.1f} mm   ·   Entraxe {self.stops[1][0]-self.stops[0][0]:.0f} mm{warning}")

    def frame_rendered(self,*_):
        self.frames+=1

    def show_fps(self):
        ms=max(1,self.frame_clock.restart())
        self.fps.setText(f"{1000*self.frames/ms:.0f} FPS" if self.frames else "— FPS")
        self.frames=0

    @staticmethod
    def timestamp(ms):
        minutes,cs=divmod(round(float(ms)/10),6000)
        return f"{minutes:02}:{cs//100:02},{cs%100:02}"

    def spring_changed(self,*_):
        self.stop()
        self.render(self.slider.value())

    def render(self,pos):
        if self.part is None:
            self.focus=(0,0,0)
            self.status.setText("Aucune pièce")
            for actor in self.upper:
                actor.SetPosition(0,0,151)
            for x,group in zip((-850,850),self.fingers):
                for actor in group:
                    actor.SetPosition(x,-300,0)
            self.rail.SetPosition(0,-300,0)
            self.sections.select()
            self.renderer.ResetCameraClippingRange()
            self.canvas.GetRenderWindow().Render()
            return
        n=int(pos)
        self.playhead=float(self.timeline[n])
        if n<900:
            self.playhead+=(pos-n)*(self.timeline[n+1]-self.timeline[n])
        self.counter.setText(f"{self.timestamp(self.playhead)} / {self.timestamp(self.timeline[-1])}")
        i=min(4,int(pos//200))
        t=pos-i*200
        k=ORDER[i]
        # Hypothèse de surpliage compensé. Retour au STEP avant chaque transfert.
        self.target_inside=self.targets[i]
        target=180-self.target_inside
        delta=self.spring.value()
        release=min(1.,max(0.,(t-75)/9))
        a=(target+delta)*min(1.,max(0.,(t-20)/50))-delta*release**2*(3-2*release)
        if t>=84:
            a=target
        self.inside_angle=180-a
        transfer=i<4 and t>90
        if transfer:
            points=self.moves[i].at((t-90)/110)
            tip=151
        else:
            points,tip=self.pose(i,a)
        self.focus=center(points)
        self.phase=(i,t,tip)
        if self.follow.isChecked():
            self.track_bend(reset=self.index<0)
        self.position_gauges(i,t)
        gap=max(0,(20-t)/20,min(1,(t-75)/15))
        tip+=(151-tip)*gap
        self.mesh.GetPoints().SetData(numpy_to_vtk(points,deep=True))
        self.mesh.Modified()
        if i==self.index:
            self.sections.refresh()
        for actor in self.upper:
            actor.SetPosition(0,0,tip)
        self.status.setText(f"Pli {i+1}/5   ·   {a:.1f}°   ·   Poste {145 if i<2 else 2590} mm")
        if delta:
            phase="Réouverture" if 75<t<84 else "Relâché" if t>=84 else "Sous charge" if t>=70 else "Approche" if t<=20 else "Pliage"
            self.status.setText(f"Pli {i+1} · {phase} · Int. {self.inside_angle:.1f}°".replace(".",","))
        if transfer:
            self.status.setText(f"Manutention   ·   Pli {i+1} → Pli {i+2}")
        if i!=self.index:
            self.index=i
            self.sections.select()
            for n,button in enumerate(self.bends):
                button.setChecked(n==i)
            self.scroll.ensureWidgetVisible(self.bends[i])
            self.canvas.anchor=None
        self.renderer.ResetCameraClippingRange()
        self.canvas.GetRenderWindow().Render()

    def stop(self):
        self.timer.stop()
        self.play.setText("Lecture")

    def jump_to_angle(self,pos):
        self.stop()
        with QSignalBlocker(self.slider):
            self.slider.setValue(pos)
        self.render(pos)

    def seek(self,i):
        self.stop()
        self.slider.setValue(i*200)
        self.bends[i].setChecked(True)

    def toggle(self):
        if self.part is None:
            return
        if self.timer.isActive():
            return self.stop()
        if self.slider.value()==900:
            self.slider.setValue(0)
        self.elapsed=self.playhead
        self.clock.start()
        self.timer.start()
        self.play.setText("Pause")

    def advance(self):
        self.elapsed+=self.clock.restart()*self.speed.currentData()
        n=int(np.searchsorted(self.timeline,self.elapsed,side="right"))-1
        pos=n if n>=900 else n+(self.elapsed-self.timeline[n])/(self.timeline[n+1]-self.timeline[n])
        with QSignalBlocker(self.slider):
            self.slider.setValue(n)
        self.render(pos)
        if n==900:
            self.stop()

    def closeEvent(self,event):
        self.stop()
        self.fps_timer.stop()
        self.canvas.Finalize()
        super().closeEvent(event)


if __name__=='__main__':
    from PySide6.QtGui import QIcon
    import sys
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("JHR.BendSimulator")
    app=QApplication([])
    app.setApplicationName("JHR Bend Simulator")
    icon = Path(__file__).with_name("jhr-bend.ico")
    app.setWindowIcon(QIcon(str(icon if icon.exists() else icon.with_suffix(".svg"))))
    import argparse
    parser=argparse.ArgumentParser(description="JHR Bend Simulator")
    parser.add_argument("step",nargs="?",type=Path)
    parser.add_argument("--v24",action="store_true")
    parser.add_argument("--self-test",action="store_true",help=argparse.SUPPRESS)
    args=parser.parse_args()
    w=Trial(24 if args.v24 else 16,demo=args.self_test and not args.step)
    w.show()
    app.processEvents()
    if w.opening==24:
        w.showMaximized()
        if w.part is not None:
            w.slider.setValue(470)
    w.reset_view()
    if args.self_test:
        if args.step:
            if w.sheet.GetVisibility() or w.bends[0].isVisible() or not w.sections.slice.isVisible():
                raise SystemExit(4)
            if w.load_part(args.step) is not w or not w.sheet.GetVisibility() or len(w.slider.marks)!=5:
                raise SystemExit(5)
        w.vbuttons[24].click()
        for n in (70,270,470,670,870):
            w.slider.setValue(n)
            app.processEvents()
            if w.index!=n//200 or (not args.step and n==470 and not w.sections.slice.alert):
                raise SystemExit(2)
        if app.windowIcon().pixmap(32,32).isNull():
            raise SystemExit(3)
        w.close()
        raise SystemExit(0)
    if args.step:
        w.open_step(args.step)
    app.exec()


