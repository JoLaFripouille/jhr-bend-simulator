"""Animation géométrique de la tôle créée, indépendamment de la presse."""
from copy import copy, deepcopy
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt, QTimer, QElapsedTimer
from PySide6.QtGui import QShortcut, QKeySequence
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSlider, QComboBox
from vtkmodules.util.numpy_support import numpy_to_vtk
from vtkmodules.vtkCommonCore import reference
from vtkmodules.vtkCommonDataModel import vtkStaticCellLocator

from scene import triangle_mesh
from sheet_cut import cut_mesh, cut_anchors
from vue_piece import PartView


def _anchors(points, triangles, cut):
    """Lier les sommets usinés à leur triangle de peau une fois, à l'état final."""
    locator = vtkStaticCellLocator()
    locator.SetDataSet(triangle_mesh(points, triangles))
    locator.BuildLocator()
    nearest = [0., 0., 0.]
    cell, sub, distance = reference(0), reference(0), reference(0.)
    ids = []
    for q in cut:
        locator.FindClosestPoint(q, nearest, cell, sub, distance)
        if distance.get() > 1e-8:
            raise ValueError("Découpe non rattachée à une face de la tôle.")
        ids.append(cell.get())
    indices = triangles[ids]
    a, b, c = points[indices].transpose(1, 0, 2)
    normal = np.cross(b-a, c-a)
    norm = (normal*normal).sum(axis=1)
    if np.any(norm < 1e-20):
        raise ValueError("Face de tôle dégénérée.")
    u = (np.cross(cut-a, c-a)*normal).sum(axis=1)/norm
    v = (np.cross(b-a, cut-a)*normal).sum(axis=1)/norm
    return indices, np.column_stack((1-u-v, u, v))


class Sequence:
    def __init__(self, design, cuts, corners, *, order=None):
        if not design or not design.n:
            raise ValueError("Ajouter au moins un pli avant de simuler.")
        self.design = d = deepcopy(design)
        # Sur chaque rive, plier les lèvres extérieures avant le pli du fond.
        self.order = self._validated_order(order)
        self.flat_branches={}
        self.binding=None
        self.wings=None
        self.paired=False
        self.graph=None
        if d.step_mesh and d.step_mesh.get("graph"):
            from step_graph import Graph
            if cuts or corners.get("relief","none")!="none":
                raise ValueError("Les découpes et angles sont liés au STEP.")
            self.graph=Graph(d)
            d.flat=self.graph.size.copy()
            self.faces=np.asarray(self.graph.faces,int)
            self.anchors=None
            return
        self.base, triangles, self.groups = d.mesh(gap=corners.get("gap", 1.))
        if d.step_mesh and d.step_mesh.get("wing_tabs"):
            from step_wing import Wings
            self.wings=Wings(d)
            self.faces=np.asarray(d.step_mesh["faces"],int)
            self.anchors=None
            return
        if getattr(d,"step_mesh",None):
            from step_drawing import bind
            if cuts or corners.get("relief","none")!="none" or abs(corners.get("gap",1)-.3)>1e-6:
                raise ValueError("Les découpes et angles sont liés au STEP.")
            self.binding=bind(d,d.step_mesh)
            _,self.faces,maps=self.binding
            ids=np.zeros((len(self.binding[0]),4),dtype=int)
            weights=np.zeros_like(ids,dtype=float)
            for mask,dim,indices,w in maps:
                ids[mask]=indices
                weights[mask]=w
            self.anchors=ids,weights
            return
        final, self.faces = cut_mesh(d, cuts, **corners)
        self.anchors = None
        if not np.array_equal(final, self.base):
            self.anchors = cut_anchors(self.base, triangles, final, self.groups)

    def _validated_order(self, order):
        if order is None:
            return self.design.bend_order()
        order = [tuple(key) for key in order]
        expected = {(side, i) for side, edge in enumerate(self.design.edges) for i in range(len(edge))}
        if getattr(self,"paired",False):
            expected.remove((1,0))
            if not order or order[0]!=(0,0):raise ValueError("Pattes à former ensemble avant les ailes.")
        if len(order) != len(expected) or set(order) != expected:
            raise ValueError("L’ordre doit contenir chaque pli une seule fois.")
        return order

    def reordered(self, order):
        """Même géométrie et mêmes ancrages, ordre de lecture indépendant."""
        seq = copy(self)
        seq.order = self._validated_order(order)
        seq.flat_branches = self.flat_branches.copy()
        return seq

    def frame(self, position, *, active=None, angle=None):
        """Position en nombre de plis réalisés, éventuellement fractionnaire."""
        amounts = [np.zeros(len(edge)) for edge in self.design.edges]
        for n, (side, i) in enumerate(self.order):
            amounts[side][i] = min(1., max(0., position-n))
        if active is not None:
            side,i = active
            amounts[side][i] = angle / abs(self.design.edges[side][i][1])
        if self.paired:amounts[1][0]=amounts[0][0]
        if self.graph:return self.graph.frame(amounts[0])
        if self.wings:return self.wings.frame(amounts)
        coords = self.base.copy()
        for side, profile in enumerate(self.design.profiles):
            if profile is None or np.all(amounts[side] == 1):
                continue
            dim, end = divmod(side, 2)
            angles = [bend.turn*r for bend, r in zip(profile.bends, amounts[side])]
            # Les rives encore à plat restent identiques pendant les autres plis.
            if any(angles):
                branch = profile.section(angles)[0][2:]
            else:
                if side not in self.flat_branches:
                    self.flat_branches[side]=profile.section(angles)[0][2:]
                branch=self.flat_branches[side]
            # Même ordre de sommets que BlankDesign.mesh, en conservant
            # les coordonnées transversales des onglets et des rives ajustées.
            ids = np.asarray(self.groups[side]).reshape(-1, 2, 2)
            coords[ids, dim] = (2*end-1)*(self.design.half[dim, end]
                                          + branch[:, None, :, 0]-profile.straights[0])
            coords[ids, 2] = branch[:, None, :, 1]
        if self.binding is not None:
            from step_drawing import mapped
            return mapped(self.binding,coords)
        if self.anchors is not None:
            ids, weights = self.anchors
            coords = np.einsum("ij,ijk->ik", weights, coords[ids])
        return coords


class Playback(PartView):
    def __init__(self, owner, name, sequence):
        self.sequence = sequence
        super().__init__(Path(name or "Nouvelle tôle"), (sequence.frame(0), sequence.faces),owner)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.layout().itemAt(0).widget().setText(
            "Simulation géométrique hors presse · Ordre indicatif · Outillage et collisions non vérifiés")
        controls = QHBoxLayout()
        self.play = QPushButton("Lecture")
        self.play.clicked.connect(self.toggle)
        self.speed = QComboBox()
        for rate in (.25, .5, 1., 1.5, 2.):
            self.speed.addItem(f"× {rate:g}".replace(".", ","), rate)
        self.speed.setCurrentIndex(2)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, len(sequence.order)*1000)
        self.slider.setTickInterval(1000)
        self.slider.setTickPosition(QSlider.TickPosition.TicksBelow)
        self.slider.setPageStep(1000)
        self.slider.sliderPressed.connect(self.pause)
        self.slider.valueChanged.connect(self.render_frame)
        self.status = QLabel()
        for item in (self.play, self.speed, self.slider, self.status):
            controls.addWidget(item)
        self.layout().addLayout(controls)
        self.clock = QElapsedTimer()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.advance)
        self.shortcut = QShortcut(QKeySequence(Qt.Key.Key_Space), self)
        self.shortcut.setAutoRepeat(False)
        self.shortcut.activated.connect(self.toggle)
        self.render_frame(0)

    def render_frame(self, value):
        mesh = self.triangles.GetInput()
        mesh.GetPoints().SetData(numpy_to_vtk(self.sequence.frame(value/1000), deep=True))
        mesh.Modified()
        self.canvas.renderer.ResetCameraClippingRange()
        self.canvas.GetRenderWindow().Render()
        i = max(0, (value-1)//1000)
        side, j = self.sequence.order[i]
        turn = self.sequence.design.edges[side][j][1]
        angle = 180-abs(turn)*(value/1000-i)
        label = self.sequence.graph.lines[j][0] if self.sequence.graph else ("X−", "X+", "Y−", "Y+")[side]
        self.status.setText(f"Pli {i+1}/{len(self.sequence.order)} · {label} · Int. {angle:.1f}°".replace(".", ","))
        if value == self.slider.maximum():
            self.pause()

    def pause(self):
        self.timer.stop()
        self.play.setText("Lecture")

    def toggle(self):
        if self.timer.isActive():
            self.pause()
            return
        if self.slider.value() == self.slider.maximum():
            self.slider.setValue(0)
        self.play.setText("Pause")
        self.clock.start()
        self.timer.start(16)

    def advance(self):
        self.slider.setValue(self.slider.value() + round(self.clock.restart()*self.speed.currentData()))

    def closeEvent(self, event):
        self.pause()
        super().closeEvent(event)


def open_simulation(owner, name, design, cuts, corners):
    sequence = Sequence(design, cuts, corners)
    previous = getattr(owner, "sheet_playback", None)
    if previous is not None:
        previous.close()
    view = owner.sheet_playback = Playback(owner, name, sequence)
    def forget():
        if owner.sheet_playback is view:
            owner.sheet_playback = None
    view.destroyed.connect(forget)
    view.show()
    return view
