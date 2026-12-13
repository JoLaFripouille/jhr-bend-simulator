"""Aperçu des profils de travail LVD et cycle géométrique à tablier supérieur mobile."""

from updates import window_title
import json
from pathlib import Path

from PySide6.QtCore import QElapsedTimer, QSignalBlocker, QTimer, Qt
from PySide6.QtWidgets import (
    QApplication, QComboBox, QHBoxLayout, QLabel, QPushButton, QSlider, QVBoxLayout, QWidget,
)
from PySide6.QtWidgets import QCheckBox
from vtkmodules.vtkInteractionStyle import vtkInteractorStyleTrackballCamera
from vtkmodules.vtkRenderingCore import vtkRenderer

from geometry import bend
from model import Sheet, Tooling
from scene import actor_for, prism
from navigation import OrbitCanvas, cube_icon, projection
from press_cycle import Cycle
from marking import flank, marking


DATA = json.loads(Path(__file__).with_name("LVD.json").read_text(encoding="utf-8"))
LINES = {"TP": [510] * 5 + [250, 120, 40, 40], "TC": [120] * 25}


def rectangle(width, bottom, top):
    half = width / 2
    return ((-half, bottom), (half, bottom), (half, top), (-half, top))


def mounting(series):
    """Appui épaulé, cotes A/B/C et largeurs p. 52. Jeux et chanfreins illustratifs."""
    if series.endswith("W"):
        edge = ((10, 0), (10, 17), (6.5, 20.5), (6.5, 22), (10, 25.5),
                (10, 35), (9, 36))
        return edge + tuple((-y, z) for y, z in reversed(edge)), 37
    half, left, right, neck, height, depth = {
        "10": (5, -8, 5, 16, 20, 21),
        "15": (7.5, -10.5, 7.5, 21, 30, 31),
        "30": (15, -22.5, 22.5, 31, 40, 41),
    }[series[-2:]]
    shoulder = ((half, neck), (right, neck)) if right > half else ()
    return ((-half, 0), (half, 0), *shoulder,
            (right, height), (left, height), (left, neck), (-half, neck)), depth


def holder_section(series, height):
    tang, depth = mounting(series)
    left = min(y for y, z in tang) - 0.35
    right = max(y for y, z in tang) + 0.35
    roof = height + depth
    if series.endswith("W"):
        slot = [(left, height), (left, roof), (right, roof), (right, height)]
    else:
        neck = tang[1][0] + 0.35
        step = height + tang[-1][1] - 0.35
        slot = [(-neck, height), (-neck, step), (left, step), (left, roof), (right, roof)]
        if right > neck:
            slot.extend([(right, step), (neck, step)])
        slot.append((neck, height))
    return ((-32, height), *slot, (32, height), (48, height+39),
            (48, roof+18), (-48, roof+18), (-48, height+39))


class Preview(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(window_title("Poinçons LVD"))
        self.resize(1140, 750)
        self.setStyleSheet("""
            QWidget { background: #142231; color: #ecf1f5; font: 10pt 'Segoe UI'; }
            QPushButton, QComboBox { padding: 7px; background: #293d51; border-radius: 4px; }
            QPushButton:hover { background: #375570; }
            QPushButton#play { background: #ffc571; color: #132333; font-weight: 600; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        controls = QHBoxLayout()
        layout.addLayout(controls)
        self.home = QPushButton(cube_icon(), "Home")
        self.home.clicked.connect(self.reset_view)
        controls.addWidget(self.home)
        controls.addWidget(QLabel("Serrage"))
        self.series = QComboBox()
        self.series.addItems(["07W", "10W", "15W", "LVD 10", "LVD 15", "LVD 30"])
        self.series.setCurrentText("10W")
        controls.addWidget(self.series)
        self.tools = QComboBox()
        controls.addWidget(self.tools, 1)
        self.length = QComboBox()
        controls.addWidget(self.length)
        for title, view in (("Ensemble", "line"), ("Détail 3D", "detail"), ("Profil", "end"),
                            ("Serrage", "holder"), ("Matrice", "base")):
            button = QPushButton(title)
            button.clicked.connect(lambda checked=False, view=view: self.view(view))
            controls.addWidget(button)
        self.info = QLabel()
        layout.addWidget(self.info)
        navigation = QHBoxLayout()
        layout.addLayout(navigation)
        self.drive = QComboBox()
        self.drive.addItems(["Easy-Form 110/30 · haut mobile", "Essai · bas mobile"])
        navigation.addWidget(self.drive)
        self.horns = QCheckBox("Bigornes")
        self.horns.setChecked(True)
        navigation.addWidget(self.horns)
        self.projection = QComboBox()
        self.projection.addItems(["Perspective", "Parallèle"])
        navigation.addWidget(self.projection)
        self.speed = QComboBox()
        for value in (0.25, 0.1, 0.5, 1):
            self.speed.addItem(f"Lecture × {value:g}", value)
        navigation.addWidget(self.speed)
        navigation.addWidget(QLabel("Clic sur une pièce · pivot    Glisser · rotation    Molette · zoom"))
        navigation.addStretch()
        self.canvas = OrbitCanvas(self)
        layout.addWidget(self.canvas, 1)
        self.renderer = vtkRenderer()
        self.canvas.renderer = self.renderer
        self.renderer.SetBackground(0.10, 0.15, 0.20)
        self.renderer.SetBackground2(0.23, 0.30, 0.37)
        self.renderer.GradientBackgroundOn()
        window = self.canvas.GetRenderWindow()
        window.AddRenderer(self.renderer)
        self.canvas.install_cube()
        window.GetInteractor().SetInteractorStyle(vtkInteractorStyleTrackballCamera())
        self.canvas.Initialize()
        bar = QHBoxLayout()
        layout.addLayout(bar)
        self.play = QPushButton("Lecture")
        self.play.setObjectName("play")
        self.play.clicked.connect(self.toggle)
        bar.addWidget(self.play)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 10000)
        bar.addWidget(self.slider, 1)
        self.status = QLabel()
        self.status.setMinimumWidth(435)
        bar.addWidget(self.status)
        layout.addWidget(QLabel("Ouverture 200 à 400 mm · Course maxi 200 mm · Cycle indicatif · "
                               "V12, tenon, supports et bigornes simplifiés · Collisions non vérifiées"))
        self.timer = QTimer(self)
        self.timer.setInterval(33)
        self.timer.timeout.connect(self.tick)
        self.clock = QElapsedTimer()
        self.slider.sliderPressed.connect(self.stop)
        self.slider.valueChanged.connect(self.render)
        self.mode = "line"
        self.projection.currentIndexChanged.connect(self.change_projection)
        self.drive.currentIndexChanged.connect(self.render)
        self.horns.toggled.connect(self.rebuild)
        self.speed.currentIndexChanged.connect(self.restart_clock)
        self.series.currentIndexChanged.connect(self.change_series)
        self.tools.currentIndexChanged.connect(self.choose)
        self.length.currentIndexChanged.connect(self.rebuild)
        self.change_series()

    def change_series(self):
        previous = self.tools.currentData()
        series = self.series.currentText()
        suffix = series.removeprefix("LVD ")
        with QSignalBlocker(self.tools):
            self.tools.clear()
            best_score = -1
            for profile in DATA["profiles"]:
                for ref, name in profile["refs"].items():
                    if name[1:] != suffix:
                        continue
                    title = f"{name}   R{profile['radius']}   ·   {profile['angle']}°   ·   {ref}"
                    self.tools.addItem(title, (ref, profile))
                    if previous:
                        old_ref, old_profile = previous
                        score = (4 * (name[0] == old_profile["refs"][old_ref][0])
                                 + 2 * (profile["radius"] == old_profile["radius"])
                                 + (ref[:2] == old_ref[:2]))
                        if score > best_score:
                            self.tools.setCurrentIndex(self.tools.count() - 1)
                            best_score = score
        self.choose()

    def choose(self):
        ref, self.profile = self.tools.currentData()
        family = ref[:2]
        previous = self.length.currentText()
        self.length.blockSignals(True)
        self.length.clear()
        self.length.addItem("Ligne de 3 000 mm", LINES[family])
        sizes = DATA["lengths"][family]
        for length in sizes["solid"]:
            self.length.addItem(f"Monobloc · {length} mm", [length])
        for total, parts in sizes["sets"].items():
            self.length.addItem(f"Jeu fractionné · {total} mm", parts)
        for length in sorted({p for parts in sizes["sets"].values() for p in parts}):
            self.length.addItem(f"Segment · {length} mm", [length])
        self.length.setCurrentIndex(max(0, self.length.findText(previous)))
        self.length.blockSignals(False)
        self.rebuild()

    def solid(self, section, span, color):
        actor, _ = actor_for(prism((section,), section, span))
        actor.GetProperty().SetColor(*color)
        actor.GetProperty().SetAmbient(0.27)
        self.renderer.AddActor(actor)
        return actor

    def rebuild(self):
        self.stop()
        self.renderer.RemoveAllViewProps()
        self.canvas.anchor = None
        self.lower = []
        self.upper = []
        self.punches = []
        lengths = self.length.currentData()
        standard = self.tools.currentData()[0].startswith("TP")
        line = self.length.currentIndex() == 0
        self.horns.setEnabled(standard and (line or lengths[0] == 75))
        use_horns = self.horns.isEnabled() and self.horns.isChecked()
        if use_horns and line:
            lengths = [75, 25, 25, 250] + [510]*5 + [75]
        self.width = sum(lengths)
        self.sheet = Sheet(width=self.width, thickness=2, flange=52, inner_radius=2.5)
        self.die = Tooling()
        height = self.profile["height"]
        self.cycle = Cycle(height, self.sheet, self.die)
        section = tuple(tuple(point) for point in self.profile["section"])
        series = self.series.currentText()
        tang, depth = mounting(series)
        tang = tuple((y, z + height) for y, z in tang)
        # V12 H90 p. 38/40. Tenon estimé sur le dessin, support p. 28.
        edge = ((0,-7.41),(5.64,-0.445),(5.84,-0.25),(6.13,-0.097),(6.57,0),
                (9,0),(9,-75),(13,-75),(13,-89),(12,-90),(6.35,-90),
                (6.35,-108),(5.35,-109))
        die = edge + tuple((-y,z) for y,z in reversed(edge[1:]))
        die_ref = "TP00091" if standard else "TC00091"
        start = -self.width / 2
        ref = self.tools.currentData()[0]
        name = self.profile["refs"][ref]
        title = f"{name} R{self.profile['radius']} {self.profile['angle']}° {ref}"
        face, level, room = flank(section)
        for i, size in enumerate(lengths):
            span = (start, start + size)
            gold = (0.97, 0.63, 0.22) if i % 2 == 0 else (0.91, 0.54, 0.16)
            teal = (0.25, 0.69, 0.61) if i % 2 == 0 else (0.19, 0.60, 0.54)
            horn = use_horns and i in (0, len(lengths)-1)
            if horn:
                from horns import horn_mesh
                actor, _ = actor_for(horn_mesh(section, span, height, series, i == 0))
                actor.GetProperty().SetColor(*gold)
                actor.GetProperty().SetAmbient(0.27)
                self.renderer.AddActor(actor)
                self.punches.append(actor)
            else:
                self.punches.append(self.solid(section, span, gold))
            self.upper.append(self.solid(tang, span, gold))
            self.lower.append(self.solid(die, span, teal))
            center = start + size/2
            mark_center = center + (17.5 if i == 0 else -17.5) if horn else center
            for group, mark in (
                (self.upper, marking(title, size, mark_center, face, level, 8 if horn else room)),
                (self.lower, marking(f"V12 R1.2 78° {die_ref}", size, center, 9, -38, 54)),
            ):
                group.append(mark)
                self.renderer.AddActor(mark)
            start += size
        beam = (-self.width / 2, self.width / 2)
        roof = height + depth
        holder = holder_section(series, height)
        self.upper.extend(self.punches)
        self.upper.append(self.solid(holder, beam, (0.30, 0.45, 0.59)))
        self.upper.append(self.solid(rectangle(108, roof+18, roof+86), beam, (0.47, 0.58, 0.68)))
        seat = ((-60,-152),(-60,-114),(-45,-90),(-35,-90),(-35,-113),
                (35,-113),(35,-90),(45,-90),(60,-114),(60,-152))
        insert = ((-34.8,-113),(34.8,-113),(34.8,-90),(6.7,-90),
                  (6.7,-111),(-6.7,-111),(-6.7,-90),(-34.8,-90))
        self.lower.append(self.solid(seat, beam, (0.30, 0.45, 0.59)))
        self.lower.append(self.solid(insert, beam, (0.58, 0.70, 0.81)))
        self.lower.append(self.solid(rectangle(90, -205, -152), beam, (0.43, 0.54, 0.66)))
        plate = rectangle(110, 0, 2)
        self.plate, self.source = actor_for(prism((plate,), plate, beam))
        self.plate.GetProperty().SetColor(0.90, 0.94, 1.0)
        self.plate.GetProperty().SetAmbient(0.35)
        self.renderer.AddActor(self.plate)
        self.canvas.plate = self.plate
        composition = " + ".join(map(str, lengths)) if len(lengths) < 15 else "25 × 120"
        self.info.setText(f"Appui épaulé   ·   Queue {depth-1} mm   ·   Rainure {depth} mm   ·   "
                          f"Hauteur utile {height} mm   ·   {composition} mm   ·   "
                          f"Catalogue LVD p. {self.profile['page']}")
        self.render()
        self.view(self.mode)

    def reset_view(self):
        with QSignalBlocker(self.projection):
            self.projection.setCurrentIndex(0)
        self.view("line")

    def change_projection(self):
        projection(self.renderer.GetActiveCamera(), self.projection.currentIndex() == 1)
        self.renderer.ResetCameraClippingRange()
        self.canvas.GetRenderWindow().Render()

    def view(self, mode):
        self.mode = mode
        self.canvas.anchor = None
        camera = self.renderer.GetActiveCamera()
        camera.ParallelProjectionOn()
        x = -self.width / 2 if mode in ("detail", "holder", "base") else 0
        z = self.profile["height"] + 15 + self.upper[0].GetPosition()[2] if mode == "holder" else 120
        camera.SetFocalPoint(x, 0, z)
        if mode == "base":
            z = -96 + self.lower[0].GetPosition()[2]
            camera.SetFocalPoint(x, 0, z)
        direction = {"base": (-4000, 140, 80), "line": (-1250, 3900, 820), "end": (-4000, 0, 0),
                     "holder": (-4000, 180, 95),
                     "detail": (-2450, 3400, 720)}[mode]
        camera.SetPosition(x + direction[0], direction[1], z + direction[2])
        camera.SetViewUp(0, 0, 1)
        camera.OrthogonalizeViewUp()
        aspect = max(self.canvas.width(), 1) / max(self.canvas.height(), 1)
        scale = max(330, 0.56 * self.width / aspect + 50, 0.04 * self.width + 300)
        camera.SetParallelScale({"base": 77, "line": scale, "holder": 64, "detail": 345, "end": 345}[mode])
        camera.SetViewAngle(28)
        self.change_projection()

    def render(self):
        state = self.cycle.at(self.slider.value() / self.slider.maximum() * self.cycle.duration)
        frame = bend(self.sheet, self.die, state.angle)
        upper = state.tip if self.drive.currentIndex() == 0 else 0
        lower = upper - state.tip
        for actor in self.upper:
            actor.SetPosition(0, 0, upper)
        for actor in self.lower:
            actor.SetPosition(0, 0, lower)
        self.plate.SetPosition(0, 0, lower)
        if self.mode in ("holder","base") and self.canvas.anchor is None and hasattr(self, "previous_upper"):
            camera = self.renderer.GetActiveCamera()
            delta = upper - self.previous_upper if self.mode == "holder" else lower - self.previous_lower
            for get, set_point in ((camera.GetPosition, camera.SetPosition),
                                   (camera.GetFocalPoint, camera.SetFocalPoint)):
                x, y, z = get()
                set_point(x, y, z+delta)
        self.previous_upper = upper
        self.previous_lower = lower
        self.canvas.follow(frame, state.angle, self.sheet)
        self.source.SetInputData(prism(frame.strips, (*frame.outer, *reversed(frame.inner)),
                                       (-self.width / 2, self.width / 2)))
        self.status.setText(f"{state.phase} · {state.angle:.1f}° · Ouverture {state.opening:.1f} mm"
                            f" · Course {400-state.opening:.1f} mm")
        self.renderer.ResetCameraClippingRange()
        self.canvas.GetRenderWindow().Render()

    def stop(self):
        self.timer.stop()
        self.play.setText("Lecture")

    def toggle(self):
        if self.timer.isActive():
            self.stop()
            return
        if self.slider.value() == self.slider.maximum():
            self.slider.setValue(0)
        self.restart_clock()
        self.timer.start()
        self.play.setText("Pause")

    def restart_clock(self):
        self.origin = self.slider.value()
        self.clock.start()

    def tick(self):
        progress = self.clock.elapsed() * self.speed.currentData() / (1000 * self.cycle.duration)
        self.slider.setValue(self.origin + round(progress * self.slider.maximum()))
        if self.slider.value() >= self.slider.maximum():
            self.stop()

    def closeEvent(self, event):
        self.stop()
        self.canvas.Finalize()
        super().closeEvent(event)


if __name__ == "__main__":
    app = QApplication([])
    preview = Preview()
    preview.show()
    app.processEvents()
    preview.view("line")
    preview.toggle()
    app.exec()
