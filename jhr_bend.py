from m01 import M01
from contextlib import contextmanager
from scene import triangle_mesh
import sheet_finish
from edge_relief import EdgeRelief
from vtkmodules.util.numpy_support import numpy_to_vtk
from lvd import (DATA, QApplication, QWidget, QTimer, QVBoxLayout, QHBoxLayout, QPushButton,
                 QSlider, Qt, QLabel, OrbitCanvas, vtkRenderer, vtkInteractorStyleTrackballCamera,
                 Preview, Path, rectangle, holder_section, mounting, cube_icon, projection)
from updates import window_title
import numpy as np
from PySide6.QtWidgets import QDoubleSpinBox, QSplitter, QScrollArea, QComboBox, QCheckBox
from handling import Transfer, center, ease

import json
from developpe import Analysis, flat_data, dot, outside_height
from temps_piece import PieceTime,MATERIALS

# Nuances distinctes du catalogue Advance Steel. Aucune équivalence de
# caractéristiques n'est déduite des désignations historiques JRG2 et J2G3.
MATERIALS.setdefault("Acier S235JR",None)
MATERIALS.setdefault("Acier S355J2",None)

def advance_material(key):
    if not key:return None
    names={label.casefold():label for label in MATERIALS if label not in ("À renseigner","Autre matière")}
    names.update({k.removeprefix("acier "):v for k,v in names.items() if k.startswith("acier ")})
    names.update(stainless_304="Inox 304",stainless_316="Inox 316")
    return names.get(key.strip().casefold())

from atelier import Workshop, load, check, STATIONS, FILE, select_machine
from PySide6.QtWidgets import QFileDialog, QMessageBox
from sections_m01 import Sections
from PySide6.QtCore import QElapsedTimer, QSignalBlocker
from scene import actor_for, prism
from marking import marking, flank

from tool_angles import DIES_BY_ANGLE

from tool_angles import MATRICES,die_section
ORDER = (3,4,0,2,1)
from tool_angles import SPRING_DEFAULT, SPRING_HIGH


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


class BendButton(QPushButton):
    def __init__(self):
        super().__init__()
        self.badge=QPushButton(self)
        self.badge.setFixedHeight(24)
        self.drag_start=None

    def mousePressEvent(self,event):
        if event.button()==Qt.LeftButton and hasattr(self.window().part,"seq"):
            self.drag_start=event.position().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self,event):
        if self.drag_start is not None and event.buttons() & Qt.LeftButton:
            if (event.position().toPoint()-self.drag_start).manhattanLength()>=QApplication.startDragDistance():
                from PySide6.QtGui import QDrag
                from PySide6.QtCore import QMimeData
                drag=QDrag(self)
                drag.setMimeData(QMimeData())
                drag.mimeData().setData("application/x-jhr-bend",b"move")
                drag.setPixmap(self.grab())
                drag.setHotSpot(self.drag_start)
                self.drag_start=None
                self.setDown(False)
                self.window().stop()
                drag.exec(Qt.MoveAction)
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self,event):
        self.drag_start=None
        super().mouseReleaseEvent(event)

    def dragEnterEvent(self,event):
        if event.source() in self.window().bends and event.source() is not self:
            event.acceptProposedAction()
            self.previous_style=self.styleSheet()
            self.setStyleSheet("padding:4px; border:2px solid #71e1ed")

    def dragLeaveEvent(self,event):
        self.setStyleSheet(self.previous_style)

    def dropEvent(self,event):
        w=self.window()
        self.setStyleSheet(self.previous_style)
        if event.source() in w.bends:
            event.acceptProposedAction()
            w.move_bend(w.bends.index(event.source()),w.bends.index(self))

    def align_badge(self):
        self.badge.move(self.width()-self.badge.width()-3,3)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.align_badge()


class Trial(QWidget):
    full_cycle=True
    def solid(self,section,span,color):
        actor=Preview.solid(self,section,span,color)
        polish(actor,.19 if color[0]>.8 or color[1]>.6 else .11)
        return actor

    def __init__(self,opening=16,workshop_path=FILE,*,demo=False):
        super().__init__()
        self.editor=None
        self.die_angle=78
        self.order=ORDER
        self.turns=(180,90,180,-180)
        self.stations=STATIONS
        self.piece_name="Bac de démonstration" if demo else "Aucune pièce"
        self.opening=opening
        self.die_ref=DIES_BY_ANGLE[78][opening]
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
        self.source_part=self.part
        self.radius_note=""
        self.quote=None
        self.targets=[90.]*len(self.order)
        self.bend_lengths=[self.part.bend_length(k) for k in self.order] if demo else []
        self.workshop_path=workshop_path
        self.atelier=load(workshop_path)
        self.saved_machines=workshop_path.exists() and bool(json.loads(workshop_path.read_bytes()).get("machines"))
        self.windows=[]
        layout=QVBoxLayout(self)
        menu=QHBoxLayout()
        layout.addLayout(menu)
        from PySide6.QtWidgets import QMenu
        self.new_button=QPushButton("Nouveau")
        choices=QMenu(self.new_button)
        choices.addAction("Importer STEP…",self.open_part)
        choices.addAction("Créer tôle…",self.new_sheet)
        choices.addAction("Projet de tôles…",self.open_project)
        self.new_button.setMenu(choices)
        menu.addWidget(self.new_button)
        self.resume_button=QPushButton("Modifier tôle")
        self.resume_button.clicked.connect(self.resume_sheet)
        self.resume_button.hide()
        menu.addWidget(self.resume_button)
        for text,action in (("Machines et stocks…",self.configure),("Développé…",self.analysis)):
            button=QPushButton(text)
            button.clicked.connect(action)
            menu.addWidget(button)
        self.analysis_button=button
        from PySide6.QtWidgets import QMenu
        self.settings_button=QPushButton("⚙ Paramètres")
        self.settings_menu=QMenu(self)
        self.settings_menu.aboutToShow.connect(self.settings_actions)
        self.settings_button.setMenu(self.settings_menu)
        menu.addWidget(self.settings_button)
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
        self.horns=QCheckBox("Bigornes")
        self.horns.setToolTip("Comparer deux dégagements de bout simplifiés de 35 mm · stock et compatibilité à vérifier")
        self.horns.toggled.connect(self.toggle_horns)
        top.addWidget(self.horns)
        self.tip_toggle=QCheckBox("Évasement estimé")
        self.tip_toggle.setToolTip("Bout libre sans appui · hypothèse de 10 % de la rotation sur la demi-zone libre. Recontrôle les contacts.")
        self.tip_toggle.toggled.connect(self.toggle_tip)
        self.repair_button=QPushButton("Régler les problèmes")
        self.repair_button.setToolTip("Proposer des dégagements de coins sur une copie STEP et relancer son contrôle automatique.")
        self.repair_button.clicked.connect(self.repair_copy)
        self.tip_view=QPushButton("Voir le bout")
        self.tip_view.clicked.connect(self.focus_tip)
        for control in (self.tip_toggle,self.tip_view,self.repair_button):
            top.addWidget(control)
            control.hide()
        self.repair_views=[]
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
        top.addWidget(self.lighting)
        self.frame_clock=QElapsedTimer()
        self.frame_clock.start()
        self.frames=0
        self.fps_timer=QTimer(self)
        self.fps_timer.timeout.connect(self.show_fps)
        self.fps_timer.start(500)
        lines=flat_data(self.part,self.order,self.part.flat_k)[2] if demo else []
        def category(text):
            title=QLabel(text)
            title.setStyleSheet("color:#8ce5dc;font-weight:bold;padding:3px")
            return title
        line=QHBoxLayout()
        layout.addLayout(line)
        line.addWidget(category("Pièce"))
        self.time_button=QPushButton("Matière et temps…")
        self.time_button.setToolTip("Modifier la matière et le temps par pièce")
        self.time_button.clicked.connect(self.edit_time)
        line.addWidget(self.time_button)
        self.active_title=category("Pli actif")
        line.addWidget(self.active_title)
        self.flat_readout=QLabel()
        self.flat_readout.setWordWrap(True)
        self.flat_readout.setToolTip("Axe aux deux bords hors tout du développé, indépendamment des butées. Angle intérieur cible.")
        line.addWidget(self.flat_readout,1)
        self.details_button=QPushButton("Détails ▾")
        self.details_button.setCheckable(True)
        line.addWidget(self.details_button)
        tools=QHBoxLayout()
        layout.addLayout(tools)
        tools.addWidget(category("Outillage"))
        tools.addWidget(QLabel("Matrice"))
        self.die_pick=QComboBox()
        self.die_pick.setStyleSheet("QComboBox{background:#30475a;padding:6px}")
        self.die_pick.setMaxVisibleItems(12)
        self.dies=sorted((v,angle,code) for angle,table in DIES_BY_ANGLE.items()
                         for v,code in table.items())
        for v,angle,code in self.dies:
            self.die_pick.addItem(f"V{v}  ·  {angle}°  ·  {code}",code)
        self.sync_die()
        self.die_pick.currentIndexChanged.connect(self.choose_die)
        tools.addWidget(self.die_pick)
        tools.addWidget(QLabel("Poinçon"))
        self.punch=QComboBox()
        self.punch.setStyleSheet("QComboBox{background:#30475a;padding:6px}")
        for ref,row in self.profiles.items():
            self.punch.addItem(f"{row['refs'][ref]} R{row['radius']}  {row['angle']}°  {ref}",ref)
        self.punch.setCurrentIndex(self.punch.findData(self.punch_ref))
        self.punch.currentIndexChanged.connect(lambda _:self.change_tools(self.opening,self.punch.currentData()))
        tools.addWidget(self.punch)
        self.punch_flips=set()
        self.flip_button=QPushButton("Inverser")
        self.flip_button.setCheckable(True)
        self.flip_button.setStyleSheet("QPushButton{padding:7px 9px;font-weight:600} QPushButton:checked{background:#98500d;color:white}")
        self.flip_button.ensurePolished()
        self.flip_button.setMinimumWidth(self.flip_button.sizeHint().width())
        self.flip_button.setToolTip("Inverser le poinçon uniquement pour le pli courant.")
        self.flip_button.setEnabled(False)
        self.flip_button.clicked.connect(self.flip_selected)
        tools.addWidget(self.flip_button)
        self.radius_label=QLabel()
        tools.addWidget(self.radius_label)
        self.note=QLabel()
        tools.addWidget(self.note,1)
        self.details_panel=QWidget()
        layout.addWidget(self.details_panel)
        details=QVBoxLayout(self.details_panel)
        details.setContentsMargins(4,0,4,0)
        self.details_panel.hide()
        self.details_button.toggled.connect(self.details_panel.setVisible)
        self.details_button.toggled.connect(lambda on:self.details_button.setText("Détails ▴" if on else "Détails ▾"))
        self.time_summary=QLabel()
        details.addWidget(self.time_summary)
        self.flat_detail=QLabel()
        self.flat_detail.setWordWrap(True)
        details.addWidget(self.flat_detail)
        self.gauge_detail=QLabel()
        details.addWidget(self.gauge_detail)
        edge_row=QHBoxLayout()
        details.addLayout(edge_row)
        self.relief_enabled=QCheckBox("Relief estimé des chants")
        self.relief_enabled.setChecked(True)
        self.relief_enabled.setToolTip("Approximation visuelle sans mesure atelier. Les contrôles automatiques restent sur la géométrie nominale.")
        edge_row.addWidget(self.relief_enabled)
        self.edge_test=QPushButton("Tester le relief ici")
        self.edge_test.clicked.connect(self.test_edge_clearance)
        edge_row.addWidget(self.edge_test)
        self.edge_result=QLabel()
        self.edge_result.setWordWrap(True)
        edge_row.addWidget(self.edge_result,1)
        self.prepare_time()
        from manual_lines import LineBar
        self.line_bar=LineBar(self)
        layout.addWidget(self.line_bar)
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
        self.optimize_button=QPushButton("Montage auto")
        self.optimize_button.clicked.connect(self.optimize)
        side.addWidget(self.optimize_button)
        self.plan_note=QLabel()
        self.plan_note.setWordWrap(True)
        self.plan_note.setStyleSheet("color:#ffcb78;font-size:10pt")
        side.addWidget(self.plan_note)
        self.count=QLabel()
        side.addWidget(self.count)
        self.bend_panel=side
        self.bends=[]
        side.addStretch()
        self.set_bend_count()
        self.tool_note()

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
        self.mount()
        beam=(-1500,1500)
        self.upper.append(self.solid(holder_section('10W',159),beam,(.3,.45,.59)))
        self.upper.append(self.solid(rectangle(108,214,282),beam,(.47,.58,.68)))
        self.lower_beam=self.solid(rectangle(120,-200,-90),beam,(.43,.54,.66))
        self.mesh=triangle_mesh(self.part.points,self.part.tri) if demo else triangle_mesh([],[])
        self.sheet,_=actor_for(self.mesh)
        self.sheet.GetProperty().SetColor(.91,.94,1)
        self.sheet.GetProperty().SetAmbient(.28)
        self.sheet.GetProperty().SetDiffuse(.69)
        self.finish=sheet_finish.install(self.sheet)
        self.finish_key=None
        self.renderer.AddActor(self.sheet)
        self.red_tools={}
        self.tool_check=None
        self.contact,self.contact_filter=actor_for(triangle_mesh([],[]))
        self.contact.PickableOff()
        self.contact.GetProperty().SetColor(1,.035,.02)
        self.contact.GetProperty().LightingOff()
        self.contact.VisibilityOff()
        self.renderer.AddActor(self.contact)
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
        for factor in (.25,.5,1,1.5,2,3,4):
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
        self.moves=[Transfer(self.pose(i,90)[0],self.pose(i+1,0)[0],angle)
                    for i,angle in enumerate(self.turns)] if self.part else []
        from bend_slider import BendSlider
        self.slider=BendSlider(lines)
        self.slider.setFixedHeight(36)
        self.slider.jump.connect(self.jump_to_angle)
        self.slider.contact.connect(self.show_collision)
        self.slider.tip.connect(self.focus_defect)
        self.slider.setRange(0,len(self.timeline)-1)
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
        details.addLayout(bottom)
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
        bottom.addWidget(self.fps)
        self.check_warning=QLabel()
        self.check_warning.setStyleSheet("color:#ffcb78;font-weight:bold")
        self.check_warning.hide()
        gauge_row.addWidget(self.check_warning)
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
        self.piece_controls=(self.optimize_button,self.plan_note,self.analysis_button,self.time_button,self.active_title,self.details_button,rear,self.follow,self.play,
                             self.level,self.speed,self.slider,self.counter,self.gauge,self.auto_spring,self.spring)
        self.display_piece(lines)
        self.render(self.slider.value())
        self.relief_enabled.toggled.connect(lambda _:self.render(self.render_position))
        self.canvas.fit_bend=self.fit_view

    def mount(self):
        self.upper=[]
        self.lower=[]
        tang=tuple((y,z+159) for y,z in mounting('10W')[0])
        self.segments=[]
        from tool_angles import die_section
        tools=getattr(getattr(self.part,"layout",None),"tools",None)
        for k,(start,sizes) in enumerate(self.stations):
            ref,angle,die_ref,v=tools[k] if tools else (self.punch_ref,self.die_angle,self.die_ref,self.opening)
            section=self.profiles[ref]['section']
            face,level,room=flank(section)
            die,half=die_section(v,angle)
            for n,size in enumerate(sizes):
                span=(start,start+size)
                self.segments.append((span,size,start+size/2))
                gold=(.97,.63,.22) if n%2 else (.91,.54,.16)
                punch_body=self.solid(section,span,gold)
                punch_body.GetProperty().SetAmbient(.38)
                punch_body.GetProperty().SetDiffuse(.75)
                self.upper.append(punch_body)
                self.upper.append(self.solid(tang,span,gold))
                self.lower.append(self.solid(die,span,(.22,.67-.07*(n%2),.59)))
                mark=marking(self.punch.itemText(self.punch.findData(ref)),size,start+size/2,face,level,room)
                self.renderer.AddActor(mark)
                self.upper.append(mark)
                stamp=marking(f"V{v} R{v/10:.1f} {angle}° {die_ref}",size,start+size/2,half,-43,58)
                self.renderer.AddActor(stamp)
                self.lower.append(stamp)
                start+=size

    def move_bend(self,source,target):
        if source==target or not hasattr(self.part,"seq"):return
        from copy import deepcopy
        from croquage_review import Candidate,adopt
        from sheet_collision import ToolCheck
        from PySide6.QtWidgets import QMessageBox
        self.stop()
        indices=list(range(len(self.order)))
        indices.insert(target,indices.pop(source))
        def moved(values):return [values[i] for i in indices]
        try:
            candidate=Candidate(self,moved(self.order),self.part.reversed_passes)
            plan=deepcopy(getattr(self.part,"layout",None))
            if plan is not None:
                plan.indices=moved(plan.indices)
                plan.centers=moved(plan.centers)
                candidate.part.layout=plan
            with self.simulation_progress(self,"Contrôle du nouvel ordre"):
                check=ToolCheck(candidate)
                check.scan(candidate,progress=getattr(self,"load_progress",None))
        except (ValueError,RuntimeError) as error:
            QMessageBox.warning(self,"Ordre des plis",str(error))
            return
        if self.line_bar.original is not None:
            initial=self.line_bar.original
            initial.indices=moved(initial.indices)
            initial.centers=moved(initial.centers)
        adopt(self,candidate,check)
        self.line_bar.part=self.part
        if plan is not None:self.show_layout(plan)
        for button,line in zip(self.bends,self.part.lines):button.setIcon(dot(line[0]))
        self.render_position=target*200
        with QSignalBlocker(self.slider):self.slider.setValue(self.render_position)
        self.spring_changed(precomputed=check,manual=True)
        self.seek(target)

    def set_bend_count(self):
        for button in self.bends:
            self.bend_panel.removeWidget(button)
            button.hide()
            button.deleteLater()
        self.bends=[]
        self.contact_buttons=[]

        self.bend_names={}
        self.bend_ids={}
        if hasattr(self.part,"seq"):
            for number,key in enumerate(sorted(self.order),1):
                label=""
                while number:
                    number,digit=divmod(number-1,26)
                    label=chr(65+digit)+label
                self.bend_ids[key]=label
        for i in range(len(self.order)):
            button=BendButton()
            button.setAcceptDrops(hasattr(self.part,"seq"))
            if self.bend_ids:
                button.setContextMenuPolicy(Qt.CustomContextMenu)
                button.customContextMenuRequested.connect(lambda _,i=i:self.rename_bend(i))
                button.setStatusTip("Glisser pour déplacer · Clic droit pour renommer")
            button.previous_style=""
            button.setFixedHeight(30)
            button.setStyleSheet("padding:4px")
            button.setCheckable(True)
            button.clicked.connect(lambda _,i=i:self.seek(i))
            self.bend_panel.insertWidget(self.bend_panel.count()-1,button)
            self.bends.append(button)
            inspect=button.badge
            inspect.clicked.connect(lambda _,i=i:self.show_collision(i))
            self.contact_buttons.append(inspect)
            inspect.hide()

        last=200*len(self.order)-100
        self.timeline=np.r_[0,np.cumsum([30 if n%200>=90 else 45 for n in range(last)])]
        if hasattr(self,"slider"):
            with QSignalBlocker(self.slider):
                self.slider.setRange(0,last)
                self.slider.setValue(0)

    def station_center(self,i):
        layout=getattr(self.part,"layout",None)
        if layout is not None:return layout.centers[i]
        start,sizes=self.stations[int(i<2 and len(self.stations)>1)]
        if getattr(getattr(self.part,"seq",None),"paired",False) and i>0:
            # Laisser la patte déjà formée dépasser du côté libre de la matrice.
            side,_=self.order[i]
            left=(side==2) != (self.order[i] in self.part.reversed_passes)
            half=self.bend_lengths[i]/2
            return start+half if left else start+sum(sizes)-half
        return start+sum(sizes)/2

    def station_index(self,i):
        layout=getattr(self.part,"layout",None)
        if layout is not None:return layout.indices[i]
        return int(i<2 and len(self.stations)>1)

    def show_layout(self,layout):
        lengths=" / ".join(f"{sum(sizes):g}" for _,sizes in layout.stations)
        stock="Montage théorique · stock à vérifier" if layout.theoretical else check(
            self.atelier,self.die_ref,self.punch_ref,layout.stations)
        if layout.tools:stock=self.line_bar.stock_note(layout)
        self.plan_note.setText(f"{len(layout.stations)} poste(s) · {lengths} mm\n{stock} · Faisabilité indicative")
        self.plan_note.setToolTip("\n".join(
            f"Poste {n+1} · X {start:g} mm · "+" + ".join(f"{v:g}" for v in sizes)+" mm"
            for n,(start,sizes) in enumerate(layout.stations)))

    def reform(self):
        if self.source_part is None or self.quote is None:
            return
        if hasattr(self.part,"seq"):return
        from bend_rule import calibrated
        self.part,self.radius_note=calibrated(self.source_part,self.quote.material.currentText(),
                                              self.opening,self.profile["radius"])
        self.index=-1

    def optimize(self):
        if hasattr(self.part,"seq"):return
        if self.part is None:
            return
        from planning import choose
        self.stop()
        try:
            plan=choose(self.source_part,self.atelier,self.profiles,self.quote.material.currentText(),self.spring.value())
        except ValueError as error:
            self.plan_note.setToolTip("")
            self.plan_note.setText(f"{error}. Aperçu indicatif conservé.")
            self.reform()
            self.moves=[Transfer(self.pose(i,90)[0],self.pose(i+1,0)[0],angle) for i,angle in enumerate(self.turns)]
            self.time_summary.setText(self.quote.summary+" · "+self.radius_note)
            self.render(self.slider.value())
            return
        self.order,self.turns=plan.order,plan.turns
        self.stations=plan.stations
        self.opening=plan.opening
        self.die_ref=MATRICES[self.opening][0]
        self.punch_ref=plan.punch
        self.profile=self.profiles[plan.punch]
        self.die_angle=78
        self.sync_die()
        with QSignalBlocker(self.punch):
            self.punch.setCurrentIndex(self.punch.findData(plan.punch))
        beams=self.upper[-2:]
        for actor in self.upper[:-2]+self.lower:
            self.renderer.RemoveActor(actor)
        self.mount()
        self.upper.extend(beams)
        self.sections.remount()
        self.setWindowTitle(window_title(f"{self.piece_name} · V{self.opening}"))
        self.index=-1
        self.high_stops.clear()
        self.reform()
        self.moves=[Transfer(self.pose(i,90)[0],self.pose(i+1,0)[0],angle) for i,angle in enumerate(self.turns)]
        self.bend_lengths=[self.part.bend_length(k) for k in self.order]
        lines=flat_data(self.part,self.order,self.part.flat_k)[2]
        with QSignalBlocker(self.slider):
            self.slider.setValue(0)
            self.slider.set_lines(lines)
        self.display_piece(lines)
        self.show_machine()
        self.quote.deleteLater()
        self.prepare_time()
        self.render(0)
        a,b=[sum(group) for _,group in reversed(self.stations)]
        self.plan_note.setText(f"A {a} mm · B {b} mm · {sum(bool(t) for t in self.turns)} rotations · 1 transfert · 0 changement d’outil · {plan.note} · À vérifier")
        self.plan_note.setToolTip("\n".join(f"{letter} · {start:g} mm · "+" + ".join(map(str,sizes)) for letter,(start,sizes) in zip("AB",reversed(self.stations)))+"\nContrôle partiel des arêtes à 0°, 30°, 60°, 90° et au surpliage. Manutention non contrôlée.")

    def bend_label(self,i):
        key=self.order[i]
        if not hasattr(self.part,"seq") or key not in self.bend_ids:return f"Pli {i+1}"
        name=self.bend_names.get(key,self.bend_ids[key])
        return f"{i+1} · Pli {name}"

    def rename_bend(self,i):
        from PySide6.QtWidgets import QInputDialog,QLineEdit
        self.stop()
        key=self.order[i]
        dialog=QInputDialog(self)
        dialog.setWindowTitle("Renommer le pli")
        dialog.setLabelText("Nom pour cette simulation · vide pour rétablir le repère")
        dialog.setTextValue(self.bend_names.get(key,self.bend_ids[key]))
        dialog.findChild(QLineEdit).setMaxLength(22)
        if not dialog.exec():return
        name=dialog.textValue().strip().replace("&","")
        old=self.bend_label(i)
        if name:self.bend_names[key]=name
        else:self.bend_names.pop(key,None)
        new=self.bend_label(i)
        self.bends[i].setText(self.bends[i].text().replace(old,new,1))
        if i==self.index:
            self.active_title.setText("Pli actif · "+new)
            self.line_bar.sync(i)

    def bend_caption(self,i,axis,compact=False):
        label=self.bend_label(i)
        if getattr(getattr(self.part,"seq",None),"graph",None):
            line=f" · Ligne {self.station_index(i)+1}" if getattr(self.part,"layout",None) and len(self.part.layout.stations)>1 else ""
            length=f"{self.bend_lengths[i]:.2f}".replace(".",",")
            return f"{label}{line} · {axis} · L {length} mm"
        height=f"{outside_height(self.part,self.order[i]):g}".replace(".",",")
        if compact:return f"{label} · {axis} · {height} mm"
        return f"{label}   ·   {axis}   ·   Cote ext. {height} mm"

    def display_piece(self,lines):
        points=getattr(self.part,"points",None)
        self.follow_radius=.5*np.linalg.norm(np.ptp(points,axis=0)) if points is not None else 0.
        ready=self.part is not None
        self.count.setText(f"{len(self.order)} pli(s)   ·   {len(self.order)-1} reprise(s)" if ready else "0 pli")
        self.sheet.SetVisibility(ready)
        self.bend_time.SetVisibility(ready)
        self.play_shortcut.setEnabled(ready)
        for widget in self.piece_controls:
            widget.setVisible(ready)
        self.horns.setVisible(hasattr(self.part,"seq"))
        self.sync_tips()
        self.horns.setEnabled(hasattr(self.part,"seq") and sum(self.stations[0][1])>=150)
        self.optimize_button.setVisible(ready and not hasattr(self.part,"seq"))
        for i,button in enumerate(self.bends):
            button.setVisible(ready)
            if ready:
                button.setIcon(dot(lines[i][0]))
                button.setText(self.bend_caption(i,lines[i][0]))
        self.tool_note()

    def install_tray(self,path,part,*,material=None):
        from hashlib import sha256
        signature=sha256(path.read_bytes()).digest()
        if hasattr(self.part,"seq"):
            self.order=ORDER
            self.targets=[90.]*len(ORDER)
            self.turns=(180,90,180,-180)
            self.stations=STATIONS
            self.set_bend_count()
            self.opening=16
            self.die_angle=78
            self.die_ref=MATRICES[16][0]
            self.sync_die()
            self.remount_tools()
        lengths=[part.bend_length(k) for k in self.order]
        lines=flat_data(part,self.order,.44)[2]
        previous=self.part
        self.part=part
        try:
            moves=[Transfer(self.pose(i,90)[0],self.pose(i+1,0)[0],angle)
                   for i,angle in enumerate(self.turns)]
            for i in range(len(self.order)):
                self.locate(i)
        except ValueError:
            self.part=previous
            raise
        self.moves=moves
        self.punch_flips.clear()
        self.source_part=part
        self.signature=signature
        self.tray_material=material
        self.bend_lengths=lengths
        self.high_stops.clear()
        self.mesh.DeepCopy(triangle_mesh(part.points,part.tri))
        self.step_path=Path(path).resolve()
        self.resume_button.setText("Modifier · Plan PDF")
        self.resume_button.show()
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
        self.optimize()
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
        return die_section(self.opening,self.die_angle)

    def tool_note(self):
        if self.part is None:
            return
        if self.opening not in MATRICES or self.die_angle!=78 or getattr(getattr(self.part,"seq",None),"graph",None):
            self.note.setStyleSheet("color:#ffcb78")
            self.note.setText("Appui à vérifier")
            for button in self.bends:
                button.setText(button.text().split("  ⚠")[0])
                if button.toolTip().startswith("Retour trop court"):button.setToolTip("")
            return
        minimum=MATRICES[self.opening][2]
        heights=[round(outside_height(self.part,k),3) for k in self.order]
        margin=min(heights)-minimum
        text=f"Bord {min(heights):g} mm / mini {minimum} mm · "
        self.note.setText(text+(f"manque {abs(margin):g} mm" if margin<0 else f"marge {margin:g} mm"))
        self.note.setStyleSheet("color:#ffcb78" if margin<0 else "color:#79e0be")

        for i,button in enumerate(self.bends):
            short=heights[i]<minimum
            button.setText(button.text().split("  ⚠")[0]+("  ⚠" if short else ""))
            button.setToolTip(f"Retour trop court selon LVD · minimum {minimum} mm" if short else "")

    def sync_die(self):
        with QSignalBlocker(self.die_pick):
            if self.die_pick.count()>len(self.dies):
                self.die_pick.removeItem(len(self.dies))
            index=self.die_pick.findData(self.die_ref)
            if index<0:
                index=len(self.dies)
                self.die_pick.addItem(f"V{self.opening:g} · hors catalogue",self.die_ref)
            self.die_pick.setCurrentIndex(index)

    def choose_die(self,index):
        if 0<=index<len(self.dies):
            v,angle,_=self.dies[index]
            self.change_tools(v,self.punch_ref,angle)

    def flip_selected(self,checked):
        if not self.part or self.index<0:return
        self.stop()
        key=self.order[self.index]
        (self.punch_flips.add if checked else self.punch_flips.discard)(key)
        if hasattr(self.part,"seq"):
            self.spring_changed(manual=True)
        else:
            self.render(self.slider.value())

    def show_punch_direction(self,i):
        flipped=self.order[i] in self.punch_flips
        self.flip_button.setEnabled(True)
        self.flip_button.setChecked(flipped)
        self.flip_button.setToolTip(f"Inverser le poinçon uniquement pour le pli courant (pli {i+1}).\nSens actuel : "+("inversé" if flipped else "normal"))
        for actor in self.upper[:-2]:
            actor.SetScale(1,-1 if flipped else 1,1)

    def change_tools(self,opening,ref,angle=None):
        if self.index>=0 and getattr(self.part,"layout",None) is not None:
            angle=angle or self.die_angle
            return self.line_bar.set_tool((ref,angle,DIES_BY_ANGLE[angle][opening],opening))
        angle=self.die_angle if angle is None and opening==self.opening else angle or 78
        lower=(opening,angle)!=(self.opening,self.die_angle)
        upper=ref!=self.punch_ref
        if not (lower or upper):
            return
        self.stop()
        self.plan_note.setText("Montage manuel · à vérifier")
        self.plan_note.setToolTip("")
        self.opening=opening
        if lower:
            self.die_angle=angle
            self.die_ref=DIES_BY_ANGLE[angle][opening]
            self.sync_die()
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
                mark=marking(f"V{opening} R{opening/10:.1f} {self.die_angle}° {self.die_ref}",size,x,half,-43,58)
                update(self.lower[2*n],die,self.lower[2*n+1],mark)
            if upper:
                mark=marking(self.punch.currentText(),size,x,face,level,room)
                update(self.upper[3*n],section,self.upper[3*n+2],mark)
        if upper and self.horns.isChecked() and hasattr(self.part,"seq"):self.remount_tools()
        self.reform()
        if hasattr(self.part,"seq"):
            self.index=-1
            self.moves=self.sheet_transfers()
            self.plan_note.setText("Montage manuel · Géométrie du dessin conservée · À vérifier")
        elif lower or upper:
            self.moves=[Transfer(self.pose(i,90)[0],self.pose(i+1,0)[0],angle)
                        for i,angle in enumerate(self.turns)] if self.part else []
        self.setWindowTitle(window_title(f"{self.piece_name} · V{opening}"))
        self.tool_note()
        self.show_machine()
        if self.quote is not None:
            self.quote.deleteLater()
        self.prepare_time()
        self.render(self.slider.value())
        self.sections.slice.update()

    def light_scene(self,on,redraw=True):
        self.key.SetIntensity(.32 if on else 0)
        for lamp,intensity in self.lights:
            lamp.SetIntensity(intensity*(.85 if on else 1))
        # L’occlusion écran assombrit les faces réfléchies du poinçon et masque le jeu.
        self.renderer.SetUseSSAO(False)
        self.renderer.SetUseFXAA(True)
        self.sheet.GetProperty().SetSpecular(.12 if on else .08)
        self.sheet.GetProperty().SetSpecularPower(38)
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
        self.machine_label.setText(f"{machine['length']} mm · {machine['stock']} · {check(self.atelier,self.die_ref,self.punch_ref,self.stations)}")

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
            self.optimize()

    def analysis(self):
        self.stop()
        stations=[sum(self.stations[self.station_index(i)][1]) for i in range(len(self.order))]
        dialog=Analysis(self,self.part,self.order,self.moves,stations)
        dialog.exec()
        dialog.deleteLater()

    def update_bend_time(self):
        if self.part is None:
            return
        minutes,seconds=divmod(self.quote.spins["press"].value(),60)
        duration=(f"{int(minutes)} min " if minutes else "")+f"{seconds:.2f} s"
        self.bend_time.SetInput(" Temps estimé du pli · "+duration.replace(".",",")+" ")

    def show_radii(self,i=None):
        from bend_rule import estimated_radius,sdl316
        t=self.part.thickness
        material=self.quote.material.currentText()
        turn=180-self.targets[max(0,self.index) if i is None else i] if self.targets else 90
        estimate=estimated_radius(material,self.opening,self.profile["radius"],t,turn)
        applied=self.part.inner_radius
        if hasattr(self.part,"seq"):
            raw=self.part.design.step_mesh or {}
            source=raw.get("radius")
            if raw.get("graph"):
                key=self.order[max(0,self.index) if i is None else i]
                source=raw["graph"][key[1]]["r"]
                applied=self.part.seq.graph.radii[key[1]]
        else:
            source=self.source_part.inner_radius if self.signature!=b'demo-5' else None
        def pair(r):
            inner,outer=(f"{value:g}".replace(".",",") for value in (r,r+t))
            return f"R int. {inner} mm · R ext. {outer} mm"
        origin="Appliqué"
        label=f"<b style='color:#71e1ed'>{origin} · {pair(applied)}</b>"
        if estimate is None:label+="<br>Hypothèse · rayon non étalonné"
        elif abs(estimate-applied)>1.e-6:label+=f"<br>Estimation non appliquée · {pair(estimate)}"
        elif sdl316(material,self.opening,self.profile["radius"],t,turn):label+=" · estimation SDL 304/316"
        else:label+=" · estimation inox AMADA" if material=="Inox 316" else " · estimation outil"
        if source is not None:label+=f"<br>STEP · {pair(source)}"
        if self.profile["radius"]>applied+1.e-6:label+=" · Nez > Ri"
        self.radius_label.setText(label)

    def prepare_time(self,*,edit_only=False):
        if self.part is None:
            self.radius_label.clear()
            self.flat_readout.setText("Importer un STEP pour commencer")
            self.flat_detail.clear()
            self.time_summary.setText("Importer un STEP pour commencer")
            return
        key=self.signature.hex()
        # Deux pièces de géométrie identique peuvent porter des nuances différentes.
        # Un choix manuel reste rattaché à la nuance reçue lors de son import.
        if hasattr(self.part,"seq"):
            d=self.part.design
            source=d.material if d.step_mesh else None
        else:
            source=getattr(self,"tray_material",None)
        if source and source!="À renseigner":
            key+="-"+source.encode().hex()
        edge=None if getattr(getattr(self.part,"seq",None),"graph",None) else min(outside_height(self.part,k) for k in self.order)
        self.quote=PieceTime(self,key,self.part.thickness,self.part.inner_radius,
                             max(self.bend_lengths),edge,len(self.order),self.opening,self.atelier)
        if hasattr(self.part,"seq"):
            d=self.part.design
            # La saisie atelier est prioritaire pour ce STEP et cette nuance.
            if not self.quote.settings.contains("material") or (not d.step_mesh and d.material!="À renseigner"):
                self.quote.material.setCurrentText(d.material)
        elif getattr(self,"tray_material",None) and not self.quote.settings.contains("material"):
            self.quote.material.setCurrentText(self.tray_material)
        self.show_radii()
        self.time_button.setText(f"{self.quote.material.currentText()} · {self.part.thickness:g} mm  …")
        self.time_summary.setText(self.quote.summary+" · "+self.radius_note.replace(" · rayon indicatif 16 % du V",""))

        if hasattr(self,"auto_spring"):
            self.update_bend_time()
            self.apply_spring(edit_only=edit_only)

    def show_spring_table(self):
        self.stop()
        rows="".join(f"<tr><td>{name}</td><td><b>{angle}°</b></td><td>{source}</td></tr>"
                     for name,(angle,source) in [*SPRING_HIGH.items(),("Autre / non renseignée",SPRING_DEFAULT)])
        QMessageBox.information(self,"Retour élastique estimé",
            "<b>Simulation · valeurs hautes pour un pli à 90°</b>"
            "<table cellspacing='9'><tr><th>Matière</th><th>Retour</th><th>Référence</th></tr>"+rows+
            "</table>Hypothèses de comparaison, à confirmer sur éprouvette.")

    def apply_spring(self,*_,edit_only=False):
        if self.part is None:
            return
        auto=self.auto_spring.isChecked()
        degrees,source=SPRING_HIGH.get(self.quote.material.currentText(),SPRING_DEFAULT)
        self.spring.setEnabled(not auto)
        before=self.spring.value()
        if auto:
            with QSignalBlocker(self.spring):
                self.spring.setValue(degrees)
        self.spring_note.setText((source if auto else "Manuel")+" · Hypothèse à 90° · Appui et collisions non validés")
        if edit_only:
            if before!=self.spring.value():
                # La géométrie nominale STEP ne change pas. Vérifier la
                # nouvelle course de surpliage sur le montage existant.
                self.spring_changed(manual=True)
        elif hasattr(self,"sections"):
            self.spring_changed()

    def edit_time(self):
        self.stop()
        material=self.quote.material.currentText()
        accepted=self.quote.exec()
        graph=getattr(getattr(self.part,"seq",None),"graph",None)
        if graph and accepted and material!=self.quote.material.currentText():
            # Appliquer immédiatement l'aspect même si le retour élastique
            # demande ensuite de contrôler une nouvelle course.
            self.tint_sheet(self.quote.material.currentText())
            self.canvas.GetRenderWindow().Render()
        if self.quote is not None:
            self.quote.deleteLater()
        self.prepare_time(edit_only=bool(graph))
        if material!=self.quote.material.currentText():
            self.optimize()

    def settings_actions(self):
        from profile_editor import library
        self.settings_menu.clear()
        self.settings_menu.addAction("Ajouter un outil…",lambda:self.edit_profile())
        self.settings_menu.addAction("Machines et stocks…",self.configure)
        for ref,item in library().items():
            self.settings_menu.addAction(f"{item['kind']} · {ref} · {item['length']} mm",
                                         lambda checked=False,key=ref:self.edit_profile(key))

    def edit_profile(self,ref=None):
        from profile_editor import Editor
        self.stop()
        dialog=Editor(self,ref=ref)
        dialog.exec()
        dialog.deleteLater()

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
            self.optimize()
        dialog.deleteLater()

    def open_project(self, *, folder=None):
        from sheet_project import Project
        self.stop()
        if not hasattr(self,"project_dialog"):self.project_dialog=Project(self)
        if folder is not None:
            self.project_dialog.folder=folder.resolve()
            self.project_dialog.reload()
        self.project_dialog.exec()

    def new_sheet(self,*,path=None):
        from new_sheet import NewSheet
        self.stop()
        dialog=NewSheet(self)
        if path:dialog.load_design(path)
        self.run_editor(dialog)

    def resume_sheet(self):
        if hasattr(self.part,"frames") and hasattr(self,"step_path"):
            from step_plan import edit_plan
            return edit_plan(self)
        self.stop()
        view=self.editor.views.get((id(self.editor),False))
        if view and hasattr(view,"contacts"):
            patches=[]
            if (self.tool_check and hasattr(self.part,"seq")
                    and self.simulated_mesh and all(np.array_equal(a,b) for a,b in zip(self.simulated_mesh,view.stretch.mesh))):
                for _,_,ids in self.tool_check.folds.events.values():
                    patches.extend(self.simulated_mesh[0][self.part.tri[ids]])
                for i,(pos,_) in self.tool_check.hits.items():
                    if self.tool_check.notes.get(i,"").startswith("Surpliage"):continue
                    k,t=divmod(pos,200)
                    k=int(k)
                    a,gap=self.bend_phase(k,t)
                    points,tip=self.sheet_position(k,t,a,gap)
                    patches.extend(self.tool_check.folded_contacts(points,tip,self.part.seq.frame(len(self.order)),k))
            view.contacts.set_press(view.stretch.mesh,patches)
            if patches:self.editor.info.setText("Rouge · zones de contact de la dernière simulation")
        self.run_editor(self.editor)

    def run_editor(self,dialog):
        dialog.exec()
        if dialog is not self.editor:dialog.deleteLater()

    def sheet_transfers(self):
        from sheet_press import Reposition
        return [Reposition(self.pose(i,180-self.targets[i])[0],self.pose(i+1,0)[0],
                           feed=i in self.part.feeds)
                for i in range(len(self.order)-1)]

    def sync_tips(self):
        graph=getattr(getattr(self.part,"seq",None),"graph",None)
        self.tip_toggle.setVisible(bool(graph and graph.tapers))
        self.tip_view.setVisible(bool(graph and graph.tapers))
        with QSignalBlocker(self.tip_toggle):
            self.tip_toggle.setChecked(bool(graph and graph.taper_enabled))
        self.repair_button.setVisible(bool(graph and self.part.design.step_mesh.get("_repair_source")))

    def focus_tip(self):
        graph=self.part.seq.graph
        tips={j:(sign,limit,gap) for j,sign,limit,gap,_ in graph.tapers}
        i=next((k for k in [self.index,*range(len(self.order))] if k>=0 and self.order[k][1] in tips),None)
        if i is None:return
        self.focus_defect(i,next(k for k,t in enumerate(graph.tapers) if t[0]==self.order[i][1]))

    def focus_defect(self,i,k):
        graph=self.part.seq.graph
        j,sign,limit,gap,_=graph.tapers[k]
        if self.order[i][1]!=j:return
        self.follow.setChecked(False)
        self.parallel.setChecked(True)
        self.jump_to_angle(i*200+85)
        ids,x,*_=graph.arcs[j]
        points=self.nominal[ids]
        edge=points[sign*x>limit+gap*.99].mean(0)
        side=np.sign(edge[0]-points[:,0].mean())
        target=edge-np.array([side*gap/2,0,0])
        cam=self.renderer.GetActiveCamera()
        cam.SetFocalPoint(*target)
        cam.SetPosition(*(target+np.array([3200*side,-2400,1900])))
        cam.SetViewUp(0,0,1)
        cam.SetParallelScale(max(gap*1.6,self.opening))
        self.renderer.ResetCameraClippingRange()
        self.canvas.GetRenderWindow().Render()
        self.status.setText(f"{self.bend_label(i)} · Appui incomplet estimé · "+f"{gap:.2f} mm".replace(".",","))

    def toggle_tip(self,on):
        graph=self.part.seq.graph
        if graph.taper_enabled==on:return
        self.stop()
        pos=self.slider.value()
        graph.taper_enabled=on
        self.moves=self.sheet_transfers()
        self.index=-1
        self.spring_changed(manual=True)
        self.jump_to_angle(pos)

    def repair_copy(self):
        from step_repair import repair
        from step_drawing import batch_design
        self.stop()
        d=self.part.design
        name,stamp=d.step_mesh["_repair_source"]
        source=Path(name)
        destination,_=QFileDialog.getSaveFileName(self,"Copie STEP · dégager les coins orthogonaux",
            str(source.with_name(source.stem+" - dégagements.step")),"STEP (*.step *.stp)")
        if not destination:return
        out=Path(destination)
        if out.suffix.lower() not in (".stp",".step"):out=Path(destination+".step")
        view=None
        created=False
        try:
            if source.stat().st_mtime_ns!=stamp:raise ValueError("Le STEP a changé. Recharge la pièce.")
            if self.line_bar.dirty:raise ValueError("Contrôle le montage avant la correction.")
            with self.simulation_progress(self,"Dégagement des coins et nouvelle simulation"):
                count=repair(source,self.part.seq.graph,out)
                created=True
                data=batch_design(out)
                if not data or len((data.get("step_mesh") or {}).get("graph",[]))!=len(self.part.seq.graph.joints):
                    raise ValueError("Les plis de la copie ne sont pas tous reconnus.")
                data["material"]=d.material
                data["step_mesh"]["_repair_source"]=(str(out),out.stat().st_mtime_ns)
                view=Trial()
                view.install_graph(data,requested_v=self.opening)
                check=view.tool_check
                if not check or not check.folds:raise ValueError("Contrôle des collisions indisponible.")
                message=(f"{count} dégagement(s) · montage automatique V{self.opening:g}\n"
                         f"Alertes entre ailes : {len(check.folds.events)} · plis avec contact outil : {len(check.hits)}\n"
                         "Seuls les dégagements sont enregistrés. L’évasement reste simulé.")
            self.repair_views.append(view)
            view.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            view.destroyed.connect(lambda *_: self.repair_views.remove(view) if view in self.repair_views else None)
            view.showMaximized()
            QMessageBox.information(view,"Copie à contrôler",message)
        except (ValueError,RuntimeError,OSError) as exc:
            if view:view.close()
            QMessageBox.warning(self,"Correction",("Copie créée, contrôle incomplet. " if created else "")+str(exc))

    def toggle_horns(self):
        self.stop()
        self.remount_tools()
        self.index=-1
        self.spring_changed()

    def remount_tools(self):
        beams=self.upper[-2:]
        for actor in self.upper[:-2]+self.lower:self.renderer.RemoveActor(actor)
        self.mount()
        self.upper.extend(beams)
        if self.horns.isChecked() and hasattr(self.part,"seq"):
            from sheet_collision import horn_pair,prism as volume
            ends=self.segments[0][0][0],self.segments[-1][0][1]
            for n,(span,_,_) in enumerate(self.segments):
                solid=horn_pair(volume(self.profile["section"],span),ends,159)
                mesh=solid.to_mesh64()
                self.upper[3*n].GetMapper().GetInputAlgorithm().GetInputAlgorithm().SetInputData(
                    triangle_mesh(mesh.vert_properties[:,:3],mesh.tri_verts))
        self.sections.remount()

    def install_graph(self,data,*,requested_v=None):
        """Les pans STEP ne sont pas des côtés du fond rectangulaire de l'éditeur."""
        from formed_profile import BlankDesign
        from sheet_press import SheetPress
        limit=min(180-abs(a) for edge in data["edges"] for _,a in edge)
        openings={v for angle,table in DIES_BY_ANGLE.items() if angle<=max(30,limit) for v in table}
        v=min(openings,key=lambda v:(abs(v-8*data["t"]),-v))
        if requested_v is not None:
            if requested_v not in openings:raise ValueError("V demandé incompatible ou absent du catalogue")
            v=requested_v
        d=BlankDesign(data["base"],data["edges"],data["t"],data["material"],v,step_mesh=data["step_mesh"],trial_k=data.get("trial_k"))
        part=SheetPress(d,[],data.get("corners",{}))
        capacity,rows=3050,[]
        if self.saved_machines:
            machine=self.atelier["machines"][self.atelier["active"]]
            capacity,rows=float(machine["length"]),self.atelier["stocks"][machine["stock"]]
        self._install_press(part,capacity,rows,data.get("rep") or "STEP")

    @contextmanager
    def simulation_progress(self,owner,message):
        from PySide6.QtWidgets import QDialog,QProgressBar
        from PySide6.QtCore import QEventLoop
        if getattr(self,"load_progress",None) or not owner.isVisible():
            yield
            return
        dialog=QDialog(owner,Qt.WindowType.Dialog|Qt.WindowType.CustomizeWindowHint|Qt.WindowType.WindowTitleHint)
        dialog.setWindowTitle("Simulation en cours")
        dialog.setWindowModality(Qt.WindowModality.WindowModal)
        dialog.setMinimumWidth(420)
        layout=QVBoxLayout(dialog)
        layout.setContentsMargins(22,18,22,20)
        layout.setSpacing(12)
        title=QLabel("Recherche de solution")
        title.setStyleSheet("font-size:16px;font-weight:bold")
        detail=QLabel(message)
        bar=QProgressBar()
        bar.setRange(0,100)
        for widget in (title,detail,bar):layout.addWidget(widget)
        def progress(text,value):
            detail.setText(text)
            bar.setValue(max(bar.value(),value))
            QApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
        self.load_progress=progress
        try:
            dialog.show()
            progress(message,1)
            yield
            progress("Calcul terminé",100)
        finally:
            self.load_progress=None
            dialog.hide()
            dialog.deleteLater()

    def install_sheet(self,editor,*,combine=True):
        from sheet_press import SheetPress
        part=SheetPress(editor.design,editor.cuts,editor.corners)
        machine=editor.machine.currentIndex()
        self._install_press(part,float(editor.machine.currentData()),editor.inventory[machine],
                            editor.rep.text().strip() or "Tôle",editor=editor,combine=combine)

    def _install_press(self,part,capacity,rows,name,*,editor=None,combine=True):
        from tool_angles import common_tools,SPRING_HIGH,SPRING_DEFAULT
        from hashlib import sha256
        d=part.design
        delta=SPRING_HIGH.get(d.material,SPRING_DEFAULT)[0]
        lengths=[float(np.linalg.norm(b-a)) for _,a,b in part.lines]
        if part.seq.graph:
            d.max_bend_length=max(lengths)
            part.station_stock=(rows,capacity)
        pair=common_tools(d,rows,delta,references=True)
        if part.seq.graph and not pair:
            raise ValueError(f"Aucun couple poinçon et matrice référencé pour V{d.v:g} et R{d.r:g}.")
        punch,angle,die=pair or (self.punch_ref,78,"hors catalogue")
        if combine and pair and part.pair_tabs(capacity,rows,punch,die):
            lengths=[float(np.linalg.norm(b-a)) for _,a,b in part.lines]
        note=common_tools(d,rows,delta)[0]
        from planning import sheet_line
        span=int(np.ceil(max(lengths)))
        group=sheet_line(span,capacity,rows,punch,die) if pair else ()
        segmented=bool(group)
        if group:span=sum(group)
        self.stop()
        self.punch_flips.clear()
        self.part=self.source_part=part
        self.order,self.targets=part.order,part.targets
        self.bend_lengths=lengths
        self.stations=[(-span/2,group or [span])]
        with QSignalBlocker(self.horns):self.horns.setChecked(False)
        self.opening=d.v
        self.die_angle,self.die_ref=angle,die
        self.punch_ref=punch
        self.profile=self.profiles[punch]
        with QSignalBlocker(self.punch):
            self.punch.setCurrentIndex(self.punch.findData(punch))
        self.sync_die()
        if editor is not None and editor.machine.currentIndex():
            self.atelier["active"]=editor.machine.currentIndex()-1
        self.moves=self.sheet_transfers()
        self.turns=[np.degrees(m.angle) for m in self.moves]
        self.high_stops.clear()
        self.index=-1
        self.set_bend_count()
        self.mesh.DeepCopy(triangle_mesh(part.points,part.tri))
        self.remount_tools()
        self.slider.set_lines(part.lines)
        self.display_piece(part.lines)
        self.show_machine()
        self.piece_name=name
        self.signature=sha256(part.points.tobytes()+repr(d.edges).encode()).digest()
        self.setWindowTitle(window_title(f"{self.piece_name} · V{d.v:g}"))
        self.radius_note=d.note
        if self.quote is not None:self.quote.deleteLater()
        self.search_stock=(rows,capacity) if pair else None
        try:
            self.prepare_time()
        finally:
            self.search_stock=None
        if part.seq.paired:
            if not self.tool_check or self.tool_check.hits or self.tool_check.folds.events:
                return self.install_sheet(editor,combine=False)
            self.count.setText("4 plis · 3 passes · 2 pattes simultanées")
        if self.tool_check and hasattr(self.tool_check,"mount"):
            punch,angle,die,sizes=self.tool_check.mount
            span=sum(sizes)
            d.mounted=(punch,angle,die)
            from copy import copy
            selected=copy(d)
            selected.preferred_punch=punch
            note=common_tools(selected,rows,delta)[0]
            note+=f" · {self.tool_check.attempts} essai(s) · Recherche non exhaustive"
            if self.tool_check.failed:note+=" · Essais incomplets"
        # Conserver le premier cycle diagnostiqué si la matrice bloque déjà
        # le pli. Les bigornes ne modifient que l'extrémité du poinçon.
        die_blocked=part.seq.graph and self.tool_check and any(
            "matrice" in tools and 20<=pos%200<=75 for pos,tools in self.tool_check.hits.values())
        if self.tool_check and self.horns.isEnabled() and not die_blocked:
            cleared=self.tool_check.cleared_by_horns(self)
            if cleared:
                previous=self.tool_check
                with QSignalBlocker(self.horns):self.horns.setChecked(True)
                self.remount_tools()
                self.index=-1
                self.spring_changed(previous=previous)
        layout=getattr(self.part,"layout",None)
        if pair and self.tool_check and not self.horns.isChecked() and not die_blocked and layout is None:
            from planning import shorter_lines
            from sheet_collision import ToolCheck
            previous=self.tool_check
            conflicts={i for i,(_,tools) in previous.hits.items() if "poinçon" in tools}
            if conflicts:
                for group in shorter_lines(max(lengths),rows,punch,die):
                    size=sum(group)
                    if size<1 or size>capacity:continue
                    candidate=ToolCheck(self,(-size/2,size/2))
                    try:
                        if not any("poinçon" not in candidate.check(*self.pose(i,self.bend_phase(i,previous.hits[i][0]%200)[0]),i)
                                   for i in conflicts if previous.hits[i][0]%200 in (20,45,70)):continue
                        candidate.scan(self)
                    except (ValueError,RuntimeError):continue
                    if not set(candidate.hits)<set(previous.hits):continue
                    if any(candidate.hits[i][1]!=previous.hits[i][1] for i in candidate.hits):continue
                    span=size
                    segmented=True
                    self.stations=[(-size/2,group)]
                    self.remount_tools()
                    self.index=-1
                    self.spring_changed(precomputed=candidate)
                    self.show_machine()
                    note=f"Retrait maxi {(max(lengths)-size)/2:.2f} mm par bout à confirmer · "+note
                    break
        sizes=self.stations[0][1]
        if not segmented:
            mode="Ligne continue théorique · montage non établi"
        elif not rows:
            mode="Segments catalogue · stock inconnu"
        else:
            mode="Segments disponibles"
        detail=" + ".join(map(str,sizes))+" mm"
        if layout is not None:
            self.show_layout(layout)
        else:
            self.plan_note.setText(f"{mode} · {span:g} mm · Faisabilité indicative\n"+(detail+"\n" if len(sizes)>1 else "")+note)
            self.plan_note.setToolTip(detail)
        self.render(0)
        self.reset_view()
        if self.editor is not None and self.editor is not editor:
            self.editor.dispose_views()
            self.editor.deleteLater()
        self.editor=editor
        if editor is None:
            self.sim_design=d
            self.simulated_mesh=()
            self.resume_button.hide()
            return
        self.sim_design=editor.design
        from croquage_review import remember
        remember(editor,self.part)
        self.resume_button.setText("Modifier tôle")
        view=editor.views.get((id(editor),False))
        self.simulated_mesh=tuple(a.copy() for a in view.stretch.mesh) if view else ()
        self.resume_button.setVisible(not bool(d.step_mesh and d.step_mesh.get("wing_tabs")))

    def open_part(self):
        self.stop()
        filename,_=QFileDialog.getOpenFileName(self,"Importer une pièce",str(self.import_dir),"STEP (*.step *.stp)")
        if filename:
            self.open_step(Path(filename))

    def open_step(self,path,*,material=None):
        try:
            with self.simulation_progress(self,"Lecture du fichier STEP"):
                self.load_part(path,material=material)
        except (OSError,ValueError,RuntimeError) as error:
            QMessageBox.warning(self,"Import STEP",str(error))

    def load_part(self,path,*,material=None):
        from step_import import step_faces,identify_bends,triangulate,radius_pairs,has_oblique
        from app import Simulator
        self.stop()
        self.import_dir=path.parent
        geometry=step_faces(path)
        if getattr(self,"load_progress",None):
            self.load_progress("Reconnaissance des faces et des plis",3)
        pairs=radius_pairs(geometry[1],all_angles=True)
        angled=has_oblique(pairs)
        try:
            if angled:raise ValueError("Profil à angles variables")
            identify_bends(geometry[1])
        except ValueError:
            if not angled:
                try:
                    tray=M01.from_step(*geometry)
                    self.install_tray(path,tray,material=material)
                except ValueError:
                    pass
                else:
                    return self
            from step_drawing import batch_design
            from new_sheet import NewSheet
            try:
                from step_wing import identify
                data=(not angled and identify(geometry)) or batch_design(path,geometry=geometry)
                if data is None:raise ValueError("Aucun pli cylindrique reconnu.")
                if material is not None:data["material"]=material
                if (data.get("step_mesh") or {}).get("graph"):
                    data["step_mesh"]["_repair_source"]=(str(path.resolve()),path.stat().st_mtime_ns)
                    self.install_graph(data)
                    return self
                data["v"]=8*data["t"]
                editor=NewSheet(self)
                editor.load_design(path,strict=True,import_data=data)
                if not editor.design:raise ValueError(editor.result.text())
                from tool_angles import common_tools,SPRING_DEFAULT
                if not common_tools(editor.design,editor.inventory[editor.machine.currentIndex()],SPRING_DEFAULT[0],references=True):
                    raise ValueError("Aucun couple poinçon et matrice compatible identifié.")
                self.install_sheet(editor)
                return self
            except (ValueError,RuntimeError) as exc:
                reason=str(exc)
            from vue_piece import PartView
            mesh=triangulate(*geometry,np.eye(3))
            child=PartView(path,mesh)
            from step_overlap import preview
            try:diagnostic=preview(geometry)
            except (ValueError,RuntimeError,ArithmeticError):diagnostic=None
            if diagnostic:
                child.show_development(*diagnostic)
            else:
                count=len(pairs)
                if "pliage en lot" in reason:
                    reason=f"{count} pli(s) détecté(s). L’import ne sait pas relier ces faces."
                child.layout().itemAt(0).widget().setText("Aperçu 3D · Développé non calculé · Faisabilité indéterminée")
            notice=QLabel("Simulation indisponible · "+reason if not diagnostic else child.diagnosis)
            notice.setWordWrap(True)
            notice.setStyleSheet("background:#613c12;color:white;padding:10px;font-weight:bold")
            child.layout().insertWidget(0,notice)
        else:
            from step_u import u_design
            from new_sheet import NewSheet
            try:
                data=u_design(path,geometry)
                if material is not None:data["material"]=material
                if data["step_mesh"].get("graph"):
                    data["step_mesh"]["_repair_source"]=(str(path.resolve()),path.stat().st_mtime_ns)
                    self.install_graph(data)
                    return self
                editor=NewSheet(self)
                editor.load_design(path,strict=True,import_data=data)
            except (ValueError,RuntimeError):
                editor=None
            if editor is not None and editor.design:
                self.install_sheet(editor)
                return self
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
        tools=getattr(getattr(self.part,"layout",None),"tools",None)
        opening=tools[self.station_index(i)][3] if tools else self.opening
        points,tip=self.part.press(self.order[:i],self.order[i],a,opening)
        points[:,:2]*=-1
        points[:,0]+=self.station_center(i)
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
        if t>=170 and i<len(self.order)-1:
            i+=1
            t-=200
            tip=3
        approach=ease(t/18) if i==0 else ease((t+30)/48)
        release=0 if i==len(self.order)-1 else ease((t-75)/36)
        weight=approach*(1-release)
        station=np.array([self.station_center(i),0.,min(tip,3.)])
        overview=np.asarray(self.focus)
        target=overview+(station-overview)*weight
        # Interpolation logarithmique pour une vitesse apparente de zoom régulière.
        slope=np.tan(np.radians(cam.GetViewAngle()/2))
        length=self.bend_lengths[i]
        close=self.bend_distance(cam,length,slope)
        # Garder un cadre commun à tous les plis, centré sur la tôle en transfert.
        # Le rayon du développé couvre aussi le changement d'orientation.
        radius=self.follow_radius
        aspect=max(.1,self.renderer.GetTiledAspectRatio())
        tangent=slope*min(1.,aspect)
        wide=radius/(.84*tangent)
        if not cam.GetParallelProjection():
            wide=np.hypot(wide,radius)
        wide=max(wide,1.12*self.bend_distance(cam,max(self.bend_lengths),slope))
        close=max(close,wide/1.35)
        distance=wide*(close/wide)**weight
        old=cam.GetParallelScale()/slope if cam.GetParallelProjection() else cam.GetDistance()
        # Le cadrage automatique évolue, le zoom manuel reste relatif à ce cadre.
        gain=1 if reset else old/self.base_distance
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
        if getattr(getattr(self.part,"seq",None),"graph",None):
            from step_gauges import supports
            flat,_=self.pose(i,0)
            center=self.station_center(i)
            from tool_angles import die_section
            tools=getattr(getattr(self.part,"layout",None),"tools",None)
            half=die_section(tools[self.station_index(i)][3],tools[self.station_index(i)][1])[1] if tools else self.die_shape()[1]
            stops=supports(flat,self.part.tri,center,self.bend_lengths[i],half)
            unavailable=self.__dict__.setdefault("_gauge_unavailable",set())
            if stops is not None:
                unavailable.discard(i)
                return stops
            unavailable.add(i)
            x=np.clip(center,-1400,1400)
            y=min(-100.,flat[:,1].min()-65.)
            return [(x-50,y,-1.5),(x+50,y,-1.5)]
        # Intersection des triangles avec les deux plans des doigts à la mise en butée.
        flat,_=self.part.press(self.order[:i],self.order[i],0,self.opening)
        flat[:,:2]*=-1
        tri=flat[self.part.tri]
        u=tri.reshape(-1,3)
        v=np.roll(tri,1,axis=1).reshape(-1,3)
        stops=[]
        # Grandes faces vers l’extérieur, ergots vers le centre (LVD p. 6).
        spread=.32*self.bend_lengths[i] if hasattr(self.part,'seq') else (57.5 if i<2 else 850)
        for x in (-spread,spread):
            cross=(u[:,0]<x)&(v[:,0]>=x)
            a,b=u[cross],v[cross]
            q=a+(b-a)*((x-a[:,0])/(b[:,0]-a[:,0]))[:,None]
            if not len(q):raise ValueError(f'Pli {i+1} · Position de butée introuvable')
            y=q[:,1].min()
            edge=q[np.abs(q[:,1]-y)<1e-5,2]
            stops.append(((self.station_center(i))+x,y,(edge.min()+edge.max())/2))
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

    def show_flat_bend(self,i):
        part=self.part
        if self.quote is not None:self.show_radii(i)
        key=self.order[i]
        if hasattr(part,"seq"):
            side,n=key
            bend=part.design.profiles[side].bends[n]
            arc=bend.allowance
            loss=2*bend.setback-arc
            source="DevFlatten" if part.design.note.startswith("Dev Flatten") else "estimation"
            points,lines=part.points,part.lines
        else:
            points,_,lines=flat_data(part,self.order,part.flat_k)
            arc=np.pi/2*(part.inner_radius+part.flat_k*part.thickness)
            loss=2*(part.inner_radius+part.thickness)-arc
            source="estimation"
        axis,start,end=lines[i]
        if getattr(getattr(part,"seq",None),"graph",None):
            normal=np.array([start[1]-end[1],end[0]-start[0]])
            signed=(points[:,:2]-start)@(normal/np.linalg.norm(normal))
            distances=f"Encombrement ⟂ axe {(-signed.min()):.2f} / {signed.max():.2f} mm"
        else:
            dim=1 if axis=="X" else 0
            low,high=("gauche","droite") if dim==0 else ("bas","haut")
            left=start[dim]-points[:,dim].min()
            right=points[:,dim].max()-start[dim]
            distances=f"Axe → {low} {left:.2f} mm / {high} {right:.2f} mm"
        self.active_title.setText("Pli actif · "+self.bend_label(i) if hasattr(self.part,"seq") else f"Pli actif · {i+1}")
        self.flat_readout.setText((
            f"{self.targets[i]:g}°   ·   {distances}"
            f"   ·   Développé du pli {arc:.3f} mm").replace(".",","))
        self.flat_detail.setText((
            f"Pli {i+1} · Arc sur fibre neutre {arc:.3f} mm · Déduction {loss:.3f} mm · {source}").replace(".",","))

    def position_gauges(self,i,t):
        graph=getattr(getattr(self.part,"seq",None),"graph",None)
        if i!=self.index:
            self.show_flat_bend(i)
            self.stops=np.array(self.locate(i))
            self.level.setChecked(i in self.high_stops)
            self.level.setEnabled(not graph and self.order[i] not in (0,2))
            self.level.setToolTip("Le nez inférieur de 50 mm empiéterait sur la matrice" if self.order[i] in (0,2) else "Réglage par pli, géométrie indicative")
            if graph:self.level.setToolTip("Recherche sur les nez inférieurs uniquement")
            self.next_stops=np.array(self.locate(min(i+1,len(self.order)-1)))
        retreat=65*max(0,min(1,(t-20)/6))
        transfer=i<len(self.order)-1 and t>90
        u=min(1,max(0,(t-116)/52))
        u=u*u*(3-2*u)
        targets=self.stops
        if transfer:
            targets=(1-u)*self.stops+u*self.next_stops
            retreat=65*max(0,min(1,(180-t)/12))
        for group,(x,y,z) in zip(self.fingers,targets):
            for actor in group:
                actor.SetPosition(x,y-retreat,z)
        rail_y=targets[:,1].max()-min(np.ptp(targets[:,1])/2,32.) if graph else targets[0,1]
        self.rail.SetPosition(0,rail_y-retreat,z)
        state="Transfert" if transfer else "En appui" if not retreat else "Retrait" if retreat<65 else "Dégagées"
        if i in self.high_stops:
            y-=50
            z=7 if self.order[i]==1 else self.part.thickness/2
        warning="   ·   Appui à vérifier" if -y<self.opening/2 else ""
        if transfer:
            self.gauge.setText(f"Transfert vers pli {i+2}")
            self.gauge_detail.setText(f"Butées · Z1 {targets[0,0]:.0f} mm · Z2 {targets[1,0]:.0f} mm · Origine au milieu de la ligne")
            return
        if graph:
            if i in self._gauge_unavailable:
                self.gauge.setText("Butées retirées · Double appui introuvable")
                self.gauge_detail.setText("Vérifier la prise de cote sur ce pli.")
                return
            if t<20 and self.tool_check and self.tool_check.paths.get((i,False)):state="Approche"
            self.gauge.setText(f"Butées · {state} · Y des nez {-targets[0,1]:.2f} / {-targets[1,1]:.2f} mm".replace(".",","))
            self.gauge_detail.setText(f"Réglage X des doigts {targets[0,0]:.1f} / {targets[1,0]:.1f} mm · Appui indicatif".replace(".",","))
            return
        self.gauge.setText(f"Butées · {state}   ·   Axe au bord {abs(y):.2f} mm{warning}".replace(".",","))
        self.gauge_detail.setText(f"Butées · Contact Z {z:.1f} mm · Entraxe {self.stops[1][0]-self.stops[0][0]:.0f} mm".replace(".",","))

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

    def spring_changed(self,*_,previous=None,precomputed=None,manual=False):
        if hasattr(self,"line_bar") and self.line_bar.part is self.part and self.line_bar.original is not None:
            manual=True
        if hasattr(self.part,"seq") and precomputed is None:
            with self.simulation_progress(self,"Préparation de l’outillage"):
                return self._check_spring(previous,precomputed,manual)
        return self._check_spring(previous,precomputed,manual)

    def _check_spring(self,previous,precomputed,manual):
        self.stop()
        self.check_warning.hide()
        self.tool_check=None
        self.slider.alerts.clear()
        self.slider.update()
        for button in self.contact_buttons:button.hide()
        self.contact.VisibilityOff()
        if hasattr(self.part,"seq"):
            from sheet_collision import ToolCheck
            try:
                from croquage_review import turns,remember
                progress=getattr(self,"load_progress",None)
                if precomputed is not None:
                    self.tool_check=precomputed
                elif manual:
                    self.tool_check=ToolCheck(self)
                    self.tool_check.scan(self,progress=progress)
                elif previous is not None:
                    self.tool_check=ToolCheck(self)
                    self.tool_check.scan(self,previous,progress)
                else:
                    from croquage_review import automatic
                    self.tool_check=automatic(self,progress,getattr(self,"search_stock",None))
                    ref,angle,die,sizes=self.tool_check.mount
                    layout=getattr(self.part,"layout",None)
                    stations=layout.stations if layout is not None else [(-sum(sizes)/2,sizes)]
                    if layout is not None and len(stations)>1:
                        with QSignalBlocker(self.horns):self.horns.setChecked(False)
                        self.horns.setEnabled(False)
                    if (ref,angle,die,stations)!=(self.punch_ref,self.die_angle,self.die_ref,self.stations):
                        self.punch_ref,self.die_angle,self.die_ref=ref,angle,die
                        self.profile=self.profiles[ref]
                        self.show_radii()
                        self.stations=stations
                        with QSignalBlocker(self.punch):
                            self.punch.setCurrentIndex(self.punch.findData(ref))
                        self.sync_die()
                        self.remount_tools()
                        self.show_machine()
                    if layout is not None:self.show_layout(layout)
                    self.part.design.mounted=(ref,angle,die)
                if progress:progress("Préparation de la lecture",98)
                if self.editor is not None and self.editor.design is getattr(self,"sim_design",None) and not progress:
                    remember(self.editor,self.part)
            except (ValueError,RuntimeError):
                self.tool_check=None
                self.spring_note.setText("Contrôle des collisions indisponible")
            self.check_warning.setText("Contrôle des collisions indisponible")
            self.check_warning.setVisible(self.tool_check is None)
            # Adapter uniquement la lecture aux grandes courses de manutention.
            steps=np.where(np.arange(len(self.timeline)-1)%200>=90,30.,45.)
            if self.tool_check:
                for i in self.tool_check.pivots:
                    start=i*200
                    distance=abs(self.tool_check.paths[i,True][1])
                    steps[start+78:start+84]=100
                    steps[start+84:start+88]=max(45,distance/2)
                    steps[start+90:start+104]=max(30,distance/7)
                    steps[start+104:start+111]=85
            self.timeline=np.r_[0,np.cumsum(steps)]
            changes=turns(self.part)
            if changes:
                tries=getattr(self.tool_check,"attempts",1)
                label=f"{len(self.order)} plis · {len(changes)} retournement{'s' if len(changes)>1 else ''} · {tries} essai{'s' if tries>1 else ''}"
                if not self.tool_check:label="U · Contrôle indisponible"
                elif self.tool_check.hits or self.tool_check.folds.events:label+=" · Collision à vérifier"
                if getattr(self.tool_check,"failed",0):label+=" · Essais incomplets"
                self.count.setText(label)
            for i,button in enumerate(self.bends):
                button.setStyleSheet("padding:4px")
                button.setText(self.bend_caption(i,self.part.lines[i][0]))
                if self.part.seq.paired:
                    height=f"{outside_height(self.part,self.order[i]):g}".replace(".",",")
                    button.setText(self.bend_label(i)+(" · Deux pattes ensemble" if i==0 else f" · Aile {height} mm"))
                button.setToolTip("")
                if i in changes:
                    button.setText(self.bend_label(i)+" · Retourner ensuite ↻")
                    button.setToolTip("Retourner la pièce après cette passe")
                if self.tool_check and i in self.tool_check.pivots:
                    shift=self.tool_check.paths[i,True][1]
                    button.setToolTip(f"Bascule et déplacement de {abs(shift):.1f} mm · Butées et bâti à vérifier · Temps de bascule inclus dans l’animation")
                    button.setText(button.text()+"   ↻")
                if self.order[i] in self.punch_flips:
                    button.setText(button.text()+" · Poinçon inversé")
                if self.tool_check and (i in self.tool_check.hits or i in self.tool_check.folds.events):self.mark_contact(i)

        self.line_bar.dirty=bool(getattr(self.part,"layout",None) and self.tool_check is None)
        self.render(self.render_position if manual else self.slider.value())
        self.line_bar.sync(self.index)

    def mark_contact(self,i):
        button=self.bends[i]
        note=self.tool_check.notes.get(i,"")
        estimated=note.startswith("Surpliage")
        if i in self.tool_check.hits:
            pos,hits=self.tool_check.hits[i]
            self.slider.alerts[i]=(int(pos),"#ffae42" if estimated else "#ff3549")
        if i in self.tool_check.folds.events:
            t,over,_=self.tool_check.folds.events[i]
            self.slider.alerts[-1-i]=(int(t),"#ffae42" if over else "#ff3549")
            if i not in self.tool_check.hits or (estimated and not over):
                hits=("entre ailes",)
                estimated=over
                note="Jeu insuffisant au surpliage estimé" if over else "Jeu insuffisant entre les ailes"
        bg,fg=("#ffae42","#201504") if estimated else ("#a51d31","white")
        self.slider.update()
        inspect=self.contact_buttons[i]
        inspect.setStyleSheet(f"background:{bg};color:{fg};padding:1px;border:none;border-radius:10px;font-size:12px;font-weight:bold")
        inspect.setText("Surpliage →" if estimated else "Collision →")
        inspect.setFixedWidth(inspect.sizeHint().width()+14)
        button.align_badge()
        button.setStyleSheet(f"border-left:4px solid {bg};padding:2px {inspect.width()+6}px 2px 4px")
        button.setText(self.bend_caption(i,self.part.lines[i][0],compact=True))
        inspect.setToolTip("Voir le contact · "+" et ".join(hits)+" · "+note)
        inspect.show()

    def check_contact(self,points,tip,i,pos):
        self.tool_contact(points,tip,i,pos)
        if not self.tool_check or not 20<pos-i*200<=84:return
        folds=self.tool_check.folds
        hits=folds.detect(i,points)
        if not hits:return
        over=self.inside_angle<self.target_inside-1.e-6
        if folds.record(i,pos,hits,over):self.mark_contact(i)
        tool=self.contact.GetVisibility()
        if tool and (not over or self.contact_color[1]<.4):
            self.status.setText(self.status.text()+" · Contact entre ailes")
            if over or self.contact_color[1]<.4:return
        self.contact_color=(1.,.51,.02) if over else (1.,.035,.02)
        self.contact.GetProperty().SetColor(*self.contact_color)
        ids=np.unique([(a,b) for a,b,_,_ in hits])
        colors=np.empty((len(self.part.tri),3),dtype=np.uint8)
        colors[:]=np.array(self.sheet.GetProperty().GetColor())*255
        colors[ids]=np.array(self.contact_color)*255
        self.mesh.GetCellData().SetScalars(numpy_to_vtk(colors,deep=True))
        _,_,p,q=max(hits,key=lambda h:sum((x-y)**2 for x,y in zip(h[2],h[3])))
        self.contact_center=(np.asarray(p)+q)/2
        from vtkmodules.vtkFiltersSources import vtkSphereSource
        marker=vtkSphereSource()
        marker.SetCenter(*self.contact_center)
        marker.SetRadius(max(1.,self.part.thickness))
        marker.Update()
        self.contact_filter.SetInputData(marker.GetOutput())
        self.contact.VisibilityOn()
        self.status.setStyleSheet("background:#ffae42;color:#201504;font-weight:bold" if over else "background:#a51d31;color:white;font-weight:bold")
        stage="Surpliage estimé" if over else "Collision"
        self.status.setText(f"Pli {i+1} · {stage} · Contact entre ailes · {self.inside_angle:.1f}°")

    def tool_contact(self,points,tip,i,pos):
        self.status.setStyleSheet("")
        for actor,color in self.red_tools.items():
            actor.GetProperty().SetColor(*color)
            actor.GetProperty().SetOpacity(1.)
        self.red_tools.clear()
        if self.mesh.GetCellData().GetScalars() is not None:
            self.mesh.GetCellData().SetScalars(None)
        self.contact.VisibilityOff()
        if not self.tool_check:return
        try:
            overlaps=self.tool_check.check(points,tip,i)
        except (ValueError,RuntimeError):
            self.status.setText("Contrôle de collision indisponible")
            return
        if not overlaps:return
        transfer=pos-i*200>90 and i+1<len(self.order)
        affected=i+1 if transfer and pos-i*200>=145 else i
        bounds=np.array([v.bounding_box() for v in overlaps.values()])
        local=(not transfer and np.all(bounds[:,1]>=-self.opening/2) and
               np.all(bounds[:,4]<=self.opening/2) and np.all(bounds[:,5]<=2*self.part.thickness))
        estimated=(local and self.inside_angle<self.target_inside-1e-5 and
                   self.tool_check.notes.get(i,"").startswith("Surpliage"))
        self.contact_color=(1.,.51,.02) if estimated else (1.,.035,.02)
        self.contact.GetProperty().SetColor(*self.contact_color)
        if affected not in self.tool_check.hits or (not estimated and self.tool_check.notes.get(affected,"").startswith("Surpliage")):
            self.tool_check.notes.pop(affected,None)
            self.tool_check.hits[affected]=(pos,tuple(overlaps))
            if transfer:self.tool_check.notes[affected]=f"Transfert {i+1} → {i+2}"
            elif pos-i*200<20:self.tool_check.notes[affected]="Approche du poinçon"
            elif pos-i*200>75:self.tool_check.notes[affected]="Remontée du poinçon"
            self.mark_contact(affected)
        self.status.setStyleSheet("background:#ffae42;color:#201504;font-weight:bold" if estimated else "background:#a51d31;color:white;font-weight:bold")
        stage=f"Transfert {i+1} → {i+2}" if transfer else f"Pli {i+1} · {self.inside_angle:.1f}°"
        if not transfer:
            t=pos-i*200
            stage+=" · Approche" if t<20 else " · Remontée" if 75<t<90 else ""
        self.status.setText(f"Collision · {stage} · "+" et ".join(overlaps))
        components={name:solid.decompose() for name,solid in overlaps.items()}
        fixed={"porte-poinçon":self.upper[-2],"tablier supérieur":self.upper[-1],
               "tablier inférieur":self.lower_beam}
        touched={fixed[name] for name in components if name in fixed}
        for name,pieces in components.items():
            if name not in ("poinçon","queue du poinçon","matrice"):continue
            for piece in pieces:
                box=piece.bounding_box()
                for n,((left,right),_,_) in enumerate(self.segments):
                    if left<box[3] and right>box[0]:
                        touched.add(self.lower[2*n] if name=="matrice" else self.upper[3*n+int(name=="queue du poinçon")])
        for actor in touched:
            self.red_tools[actor]=actor.GetProperty().GetColor()
            actor.GetProperty().SetColor(*self.contact_color)
            actor.GetProperty().SetOpacity(.48)
        note=self.tool_check.notes.get(i,"") if pos-200*i<=90 else ""
        if note and not note.startswith(("Approche","Remontée")):self.status.setText(self.status.text()+" · "+note)
        # Viser une intersection réelle même si les deux extrémités sont touchées.
        largest=max((piece for pieces in components.values() for piece in pieces),
                    key=lambda piece:piece.volume())
        self.contact_center=np.mean(np.array(largest.bounding_box()).reshape(2,3),axis=0)
        meshes=[x.to_mesh64() for x in overlaps.values()]
        ids=np.concatenate([np.asarray(mesh.face_id,dtype=np.int64) for mesh in meshes])-(1<<28)
        ids=ids[(ids>=0)&(ids<len(self.part.tri))]
        if len(ids):
            colors=np.empty((len(self.part.tri),3),dtype=np.uint8)
            colors[:]=np.array(self.sheet.GetProperty().GetColor())*255
            colors[ids]=np.array(self.contact_color)*255
            self.mesh.GetCellData().SetScalars(numpy_to_vtk(colors,deep=True))
        if local:
            self.status.setText(self.status.text()+" · Zone du pli, déformation locale non modélisée")
        points=[]
        faces=[]
        count=0
        for mesh in meshes:
            points.append(mesh.vert_properties[:,:3])
            faces.append(mesh.tri_verts+count)
            count+=len(points[-1])
        self.contact_filter.SetInputData(triangle_mesh(np.vstack(points),np.vstack(faces)))
        self.contact.VisibilityOn()



    def bend_phase(self,i,t):
        target=180-self.targets[i]
        delta=self.spring.value()
        release=min(1.,max(0.,(t-75)/9))
        a=(target+delta)*min(1.,max(0.,(t-20)/50))-delta*release**2*(3-2*release)
        if t>=84:
            a=target
        return a,max(0,(20-t)/20,min(1,(t-75)/15))

    def sheet_position(self,i,t,a,gap):
        if i<len(self.order)-1 and t>90:
            points=self.moves[i].at((t-90)/110)
            tip=151
        else:
            points,tip=self.pose(i,a)
        if self.tool_check:
            if i<len(self.order)-1 and t>90:
                points=self.tool_check.transfer(points,i,(t-90)/110,self.moves[i])
            else:
                points,tip=self.tool_check.motion(points,tip,i,t,gap)
                gap=0
        return points,tip+(151-tip)*gap

    def test_edge_clearance(self):
        """Essais locaux et discrets, sans alimenter les alertes nominales."""
        self.stop()
        i,t,tip=self.phase
        if not self.tool_check or t>90:
            self.edge_result.setText("Sélectionner une position de pliage contrôlable.")
            return
        def contacts(p):
            names=list(self.tool_check.check(p,tip,i))
            if self.tool_check.folds.detect(i,p):
                names.append("entre ailes")
            return names
        try:
            if contacts(self.nominal):
                self.edge_result.setText("Contact déjà présent sur la pièce nominale.")
                return
            for scale in (.5,1.,1.5,2.):
                sample=self.relief.deform(self.nominal,i,180-self.inside_angle,scale)
                delta=np.linalg.norm(sample-self.nominal,axis=1).max()
                if delta<1e-6:
                    self.edge_result.setText("Aucun relief modélisé à cette position.")
                    return
                hits=contacts(sample)
                if hits:
                    self.edge_result.setText(f"Risque estimé · {', '.join(hits)} · relief ×{scale:g} à cette position")
                    return
            self.edge_result.setText("Chants modélisés uniquement · aucun contact ici sur 4 essais (×0,5 à ×2).")
        except (ValueError,RuntimeError):
            self.edge_result.setText("Contrôle du relief indisponible.")

    def tint_sheet(self,material):
        sheet_finish.tint(self.sheet,material)
        self.finish_material=material
        scalars=self.mesh.GetCellData().GetScalars()
        if scalars is not None:
            from vtkmodules.util.numpy_support import vtk_to_numpy
            colors=vtk_to_numpy(scalars)
            # Les seuls triangles rouges ou orange marquent un contact.
            colors[colors[:,0]<=colors[:,2]]=np.array(self.sheet.GetProperty().GetColor())*255
            scalars.Modified()

    def finish_sheet(self,points,i,a):
        material=self.quote.material.currentText()
        key=(self.part,tuple(self.order))
        if self.finish_key!=key:
            flat,_,lines=flat_data(self.part,self.order,self.part.flat_k)
            sheet_finish.bind(self.mesh,self.sheet,flat,material)
            self.finish_material=material
            self.relief=EdgeRelief(self.part,self.order,flat,lines)
            self.finish_key=key
            self.relief_enabled.setEnabled(bool(self.relief.ids.size))
            self.edge_test.setEnabled(bool(self.relief.ids.size))
            self.edge_test.setToolTip("Pause et essais indicatifs sur les chants suffisamment maillés. Les autres restent nominaux.")
        elif material!=self.finish_material:
            self.tint_sheet(material)
        self.edge_result.clear()
        self.nominal=points
        return self.relief.deform(points,i,a) if self.relief_enabled.isChecked() else points

    def render(self,pos):
        self.render_position=pos
        if self.part is None:
            self.focus=(0,0,0)
            self.check_warning.hide()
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
        self.slider.align_targets(self.targets,self.spring.value())
        self.slider.set_tips(self.order,getattr(getattr(self.part,"seq",None),"graph",None))
        n=int(pos)
        self.playhead=float(self.timeline[n])
        if n<self.slider.maximum():
            self.playhead+=(pos-n)*(self.timeline[n+1]-self.timeline[n])
        self.counter.setText(f"{self.timestamp(self.playhead)} / {self.timestamp(self.timeline[-1])}")
        i=min(len(self.order)-1,int(pos//200))
        if i!=self.index:self.line_bar.active_tool(i)
        t=pos-i*200
        k=self.order[i]
        # Hypothèse de surpliage compensé. Retour au STEP avant chaque transfert.
        self.target_inside=self.targets[i]
        a,gap=self.bend_phase(i,t)
        delta=self.spring.value()
        self.inside_angle=180-a
        transfer=i<len(self.order)-1 and t>90
        points,tip=self.sheet_position(i,t,a,gap)
        self.focus=center(points)
        self.show_punch_direction(i)
        self.phase=(i,t,tip)
        if self.follow.isChecked():
            self.track_bend(reset=self.index<0)
        self.position_gauges(i,t)
        display=self.finish_sheet(points,i,a)
        self.mesh.GetPoints().SetData(numpy_to_vtk(display,deep=True))
        self.mesh.Modified()

        for actor in self.upper:
            actor.SetPosition(0,0,tip)
        station=self.station_index(i)
        label=f"Poste {station+1} · " if getattr(self.part,"layout",None) is not None else "Poste "
        self.status.setText(f"Pli {i+1}/{len(self.order)}   ·   {a:.1f}°   ·   {label}{sum(self.stations[station][1]):g} mm")
        if delta:
            phase="Réouverture" if 75<t<84 else "Relâché" if t>=84 else "Sous charge" if t>=70 else "Approche" if t<=20 else "Pliage"
            self.status.setText(f"Pli {i+1} · {phase} · Int. {self.inside_angle:.1f}°".replace(".",","))
        if transfer:
            self.status.setText(f"Manutention   ·   Pli {i+1} → Pli {i+2}")
        if self.tool_check and i in self.tool_check.pivots and 75<t<115:
            self.status.setText(f"Pli {i+1} · Bascule · Butées et bâti à vérifier")
        self.check_contact(points,tip,i,pos)
        painted=self.mesh.GetCellData().GetScalars() is not None
        self.finish.SetUniformi("collisionPaint",int(painted))
        if painted and display is not points:
            self.mesh.GetPoints().SetData(numpy_to_vtk(points,deep=True))
        if i==self.index:self.sections.refresh()
        if i!=self.index:
            self.index=i
            self.line_bar.sync(i)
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
            self.slider.setValue(round(pos))
        self.render(pos)

    def show_collision(self,i):
        self.stop()
        if not self.tool_check:return
        key=i if i>=0 else -1-i
        event=self.tool_check.folds.events.get(key)
        if event or key in self.tool_check.hits:
            use_fold=event and (i<0 or key not in self.tool_check.hits or
                                (not event[1] and self.tool_check.notes.get(key,"").startswith("Surpliage")))
            pos=event[0] if use_fold else self.tool_check.hits[key][0]
            with QSignalBlocker(self.slider):self.slider.setValue(int(pos))
            self.render(pos)
            if self.contact.GetVisibility():
                point=self.contact_center
                if self.sections.saved:
                    self.sections.follow.setChecked(True)
                    self.sections.x.setValue(float(point[0]))
                    self.sections.slice.update()
                camera=self.renderer.GetActiveCamera()
                sight=np.asarray(camera.GetDirectionOfProjection())
                camera.SetFocalPoint(*point)
                camera.SetPosition(*(point-400*sight))
                camera.SetParallelScale(105)
                self.renderer.ResetCameraClippingRange()
                self.canvas.GetRenderWindow().Render()
            return

    def seek(self,i):
        self.jump_to_angle(i*200)
        self.bends[i].setChecked(True)

    def toggle(self):
        if self.part is None:
            return
        if self.timer.isActive():
            return self.stop()
        if self.line_bar.dirty and not self.line_bar.review():return
        if self.slider.value()==self.slider.maximum():
            self.slider.setValue(0)
        self.elapsed=self.playhead
        self.clock.start()
        self.timer.start()
        self.play.setText("Pause")

    def advance(self):
        self.elapsed+=self.clock.restart()*self.speed.currentData()
        n=int(np.searchsorted(self.timeline,self.elapsed,side="right"))-1
        pos=n if n>=self.slider.maximum() else n+(self.elapsed-self.timeline[n])/(self.timeline[n+1]-self.timeline[n])
        with QSignalBlocker(self.slider):
            self.slider.setValue(n)
        self.render(pos)
        if n==self.slider.maximum():
            self.stop()

    def closeEvent(self,event):
        self.stop()
        self.tool_check=None
        if self.editor is not None:self.editor.dispose_views()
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
    parser.add_argument("--advance-material",help=argparse.SUPPRESS)
    parser.add_argument("--new-sheet",action="store_true")
    parser.add_argument("--sheet",type=Path)
    parser.add_argument("--v24",action="store_true")
    parser.add_argument("--self-test",action="store_true",help=argparse.SUPPRESS)
    parser.add_argument("--batch-piece",nargs=2,type=Path,help=argparse.SUPPRESS)
    parser.add_argument("--project",action="store_true")
    parser.add_argument("--project-dir",type=Path)
    args=parser.parse_args()
    w=Trial(24 if args.v24 else 16,demo=args.self_test and not args.step)
    if args.batch_piece:
        from sheet_project import worker
        worker(w,*args.batch_piece)
        w.close()
        raise SystemExit(0)
    w.show()
    if args.project_dir:
        if not args.project_dir.is_dir():parser.error("Dossier projet absent")
        QTimer.singleShot(100,lambda:w.open_project(folder=args.project_dir))
    elif args.project:QTimer.singleShot(100,w.open_project)
    app.processEvents()
    if w.opening==24:
        w.showMaximized()
        if w.part is not None:
            w.slider.setValue(470)
    w.reset_view()
    if args.self_test:
        from profile_editor import Editor, read_profile
        if args.step and args.step.suffix.lower()==".dxf":
            editor=Editor(w)
            editor.load(read_profile(args.step))
            if not len(editor.canvas.nodes):
                raise SystemExit(6)
            w.close()
            raise SystemExit(0)
        if args.step:
            if w.sheet.GetVisibility() or w.bends[0].isVisible() or not w.sections.slice.isVisible():
                raise SystemExit(4)
            if w.load_part(args.step) is not w or not w.sheet.GetVisibility() or len(w.slider.marks)!=5:
                raise SystemExit(5)
        w.die_pick.setCurrentIndex(w.die_pick.findData(MATRICES[24][0]))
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
        w.open_step(args.step,material=advance_material(args.advance_material))
    if args.new_sheet or args.sheet:
        QTimer.singleShot(100,lambda:w.new_sheet(path=args.sheet))
    app.exec()


