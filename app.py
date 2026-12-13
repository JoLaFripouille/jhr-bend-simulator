"""Application Windows autonome de démonstration."""

from updates import window_title
import sys
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QElapsedTimer, QSignalBlocker, Qt, QTimer
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame,
    QHBoxLayout, QLabel, QMessageBox, QPushButton, QSlider, QTextBrowser, QVBoxLayout, QWidget,
)

from collision import inspect
from geometry import Frame, bend
from mesh_collision import inspect_mesh
from model import Segment, Setup, Sheet, Tooling
from scene import Scene
from step_import import read_step
from tool_catalog import ROLLERI, WILA, find_tools


STYLE = """
QWidget { background: #10161e; color: #e6edf5; font: 10pt "Segoe UI"; }
QLabel#title { font-size: 22pt; font-weight: 650; }
QLabel#muted { color: #a7b5c6; }
QFrame#panel { background: #17212c; border: 1px solid #293747; border-radius: 10px; }
QFrame#panel QLabel, QFrame#panel QCheckBox { background: transparent; }
QLabel#section { font-size: 12pt; font-weight: 650; }
QLabel#angle { color: #ffc968; font-size: 20pt; font-weight: 650; }
QLabel#punch { color: #ffc968; font-weight: 600; }
QLabel#die { color: #81d8c6; font-weight: 600; }
QPushButton, QDoubleSpinBox, QComboBox { background: #253343; border: 1px solid #384b61;
    border-radius: 6px; padding: 6px 10px; min-height: 21px; }
QPushButton:hover { background: #34495d; }
QPushButton:focus, QDoubleSpinBox:focus { border-color: #ffc968; }
QPushButton#play { background: #ffca71; border-color: #ffca71; color: #18212b; font-weight: 650; }
QPushButton#play:hover { background: #ffdc9b; }
QSlider::groove:horizontal { height: 5px; background: #384b61; border-radius: 2px; }
QSlider::sub-page:horizontal { background: #ffca71; border-radius: 2px; }
QSlider::handle:horizontal { background: #ffca71; width: 14px; margin: -5px 0; border-radius: 7px; }
"""

STATUS_COLORS = {
    "clear": "#8fdbc2",
    "collision": "#ff8c8c",
    "margin": "#ffc968",
    "unverified": "#b6c4d2",
}


def label(value, name=""):
    widget = QLabel(value)
    widget.setObjectName(name)
    return widget


def button(value, action, name=""):
    widget = QPushButton(value)
    widget.setObjectName(name)
    widget.clicked.connect(action)
    return widget


class Simulator(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(window_title("Démo à un pli"))
        self.resize(1090, 720)
        self.setMinimumSize(820, 650)
        self.setStyleSheet(STYLE)
        self.sheet = Sheet()
        self.tooling = Tooling()
        self.setup = Setup()
        self.imported = None
        self.order = (0, 1)
        self.folder = Path.home() / "Documents"
        self.step_folder = Path.home()
        self.timer = QTimer(self)
        self.timer.setInterval(33)
        self.timer.timeout.connect(self.advance)
        self.elapsed = QElapsedTimer()

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 18)
        root.setSpacing(12)
        root.addWidget(label("Simulateur de pliage", "title"))
        toolbar = QHBoxLayout()
        toolbar.addWidget(button("Ouvrir STEP…", self.open_step))
        self.flat_button=button("Développé…",self.analysis)
        self.flat_button.hide()
        toolbar.addWidget(self.flat_button)
        self.time_button=button("Matière et temps…",self.estimate_time)
        self.time_button.hide()
        toolbar.addWidget(self.time_button)
        toolbar.addWidget(button("Démo", self.reset_demo))
        toolbar.addWidget(button("Outillage LVD", self.open_lvd))
        self.part_label = label("Tôle 2 mm   ·   Poinçon R1   ·   Matrice V12", "muted")
        self.part_label.setWordWrap(True)
        toolbar.addWidget(self.part_label, 1)
        root.addLayout(toolbar)

        body = QHBoxLayout()
        body.setSpacing(12)
        root.addLayout(body, 1)
        self.scene = Scene(self, self.sheet, self.tooling, self.setup, bend(self.sheet, self.tooling, 0))
        self.scene.setMinimumWidth(440)
        body.addWidget(self.scene, 1)
        body.addWidget(self.controls())
        self.sequence = self.sequence_controls()
        root.addWidget(self.sequence)
        root.addWidget(self.timeline())
        self.scene.Initialize()
        self.refresh()
        self.scene.view()

    def controls(self):
        panel = QFrame()
        panel.setObjectName("panel")
        panel.setFixedWidth(284)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        layout.addWidget(label("Montage", "section"))
        self.line_info=label("","muted")
        self.line_info.setWordWrap(True)
        self.line_info.hide()
        layout.addWidget(self.line_info)
        layout.addWidget(label("Position du centre sur l’axe X", "muted"))
        form = QFormLayout()
        self.positions = {}
        for key, title in (
            ("punch_a", "Poinçon A"), ("punch_b", "Poinçon B"),
            ("die_a", "Matrice A"), ("die_b", "Matrice B"),
        ):
            spin = QDoubleSpinBox()
            spin.setRange(-300, 300)
            spin.setDecimals(3)
            spin.setSuffix(" mm")
            spin.setValue(getattr(self.setup, key).center)
            spin.setKeyboardTracking(False)
            spin.valueChanged.connect(lambda value, key=key: self.move_segment(key, value))
            self.positions[key] = spin
            form.addRow(label(title, key.split("_")[0]), spin)
        layout.addLayout(form)
        files = QHBoxLayout()
        files.addWidget(button("Ouvrir", self.open_setup))
        files.addWidget(button("Enregistrer", self.save_setup))
        layout.addLayout(files)
        layout.addWidget(button("Rechercher des outillages…", self.open_tool_catalog))
        layout.addSpacing(8)

        layout.addWidget(label("Vue", "section"))
        views = QHBoxLayout()
        views.addWidget(button("Isométrique", lambda: self.scene.view()))
        views.addWidget(button("Coupe", lambda: self.scene.view(section=True)))
        layout.addLayout(views)
        self.transparent = QCheckBox("Poinçons transparents")
        self.transparent.toggled.connect(self.refresh)
        layout.addWidget(self.transparent)
        layout.addStretch()

        layout.addWidget(label("Collisions · Prototype", "section"))
        self.status = label("")
        self.status.setWordWrap(True)
        self.status.setMinimumHeight(44)
        layout.addWidget(self.status)
        return panel

    def timeline(self):
        panel = QFrame()
        panel.setObjectName("panel")
        layout = QHBoxLayout(panel)
        layout.setContentsMargins(12, 8, 12, 8)
        self.play_button = button("Lecture", self.toggle, "play")
        self.play_button.setMinimumWidth(84)
        from PySide6.QtGui import QShortcut, QKeySequence
        self.play_shortcut = QShortcut(QKeySequence("Space"), self)
        self.play_shortcut.setAutoRepeat(False)
        self.play_shortcut.activated.connect(self.toggle)
        self.play_button.setToolTip("Espace · Lecture / Pause")
        layout.addWidget(self.play_button)
        layout.addWidget(button("−5°", lambda: self.step(-5)))
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 90)
        self.slider.setPageStep(5)
        self.slider.setAccessibleName("Angle de pliage")
        self.slider.valueChanged.connect(self.refresh)
        self.slider.sliderPressed.connect(self.pause)
        layout.addWidget(self.slider, 1)
        layout.addWidget(button("+5°", lambda: self.step(5)))
        self.angle = label("0°", "angle")
        self.angle.setMinimumWidth(51)
        self.angle.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.angle)
        return panel

    def sequence_controls(self):
        controls = QWidget()
        layout = QHBoxLayout(controls)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(label("Séquence", "section"))
        self.operation = QComboBox()
        self.operation.setAccessibleName("Opération de pliage")
        self.operation.currentIndexChanged.connect(self.change_operation)
        layout.addWidget(self.operation, 1)
        layout.addWidget(button("Inverser l’ordre", self.reverse_order))
        controls.hide()
        return controls

    def refresh(self):
        angle = self.slider.value()
        self.angle.setText(f"{angle}°")
        mesh = None
        if self.imported is None:
            frame = bend(self.sheet, self.tooling, angle)
            finding = inspect(self.sheet, self.tooling, self.setup, frame)
        else:
            operation = self.operation.currentIndex()
            active = self.order[operation]
            finished = self.order[0] if operation == 1 else None
            vertices, punch_z = self.imported.press_frame(active, finished, angle, self.tooling.opening)
            mesh = (vertices, self.imported.triangles)
            finding = inspect_mesh(*mesh, punch_z, self.tooling, self.setup)
            frame = Frame((), (), punch_z)
        self.status.setText(finding.message)
        self.status.setStyleSheet(f"color: {STATUS_COLORS[finding.kind]}; font-weight: 600;")
        self.scene.update_frame(frame, self.setup, finding, self.transparent.isChecked(), mesh)

    def fill_operations(self):
        with QSignalBlocker(self.operation):
            self.operation.clear()
            self.operation.addItems([
                f"Étape {i + 1} · Pli {index + 1} (R{self.imported.bends[index].inner_radius:g})"
                for i, index in enumerate(self.order)
            ])

    def change_operation(self):
        self.pause()
        with QSignalBlocker(self.slider):
            self.slider.setValue(0)
        self.refresh()
        self.scene.fit()

    def reverse_order(self):
        self.order = self.order[::-1]
        self.fill_operations()
        self.change_operation()

    def estimate_time(self):
        from temps_piece import PieceTime
        from atelier import load
        self.pause()
        part=self.imported
        z=part.vertices[:,2]
        edge=min(z[(part.vertices[:,1]-b.y)*b.side>1e-5].max()-z.min() for b in part.bends)
        dialog=PieceTime(self,self.part_signature,part.bends[0].thickness,part.bends[0].inner_radius,
                         part.width,edge,len(part.bends),self.tooling.opening,load())
        if dialog.exec():
            self.reform_u(dialog.material.currentText())
            self.refresh()
        dialog.deleteLater()

    def reform_u(self,material):
        from bend_rule import calibrated
        self.imported,self.radius_note=calibrated(self.source_u,material,self.tooling.opening,self.tooling.nose_radius)
        self.part_label.setText(f"{self.imported.name} · {self.imported.bends[0].thickness:g} mm · V12 · {self.radius_note}")
        self.part_label.setWordWrap(True)

    def analysis(self):
        from developpe import Analysis
        self.pause()
        dialog=Analysis(self,self.imported,self.order)
        dialog.exec()
        dialog.deleteLater()

    def load_step(self, filename: Path, geometry=None):
        imported = read_step(filename, geometry)
        self.pause()
        from hashlib import sha256
        self.part_signature=sha256(filename.read_bytes()).hexdigest()
        self.time_button.show()
        self.flat_button.show()
        self.imported = imported
        self.setWindowTitle(window_title(filename.name))
        self.step_folder = filename.parent
        self.order = (0, 1)
        self.part_label.setText(
            f"{imported.name}   ·   {imported.bends[0].thickness:g} mm   ·   V12"
        )
        from PySide6.QtCore import QSettings
        self.source_u=imported
        self.reform_u(QSettings("JHR","PliageDemo").value(self.part_signature+"/material","À renseigner"))
        self.fill_operations()
        self.sequence.show()
        from planning import open_line
        from atelier import load
        group,description=open_line(imported.width,load())
        self.line_info.show()
        if group:
            parts=" + ".join(map(str,group))
            self.line_info.setText(f"{description} · {len(group)} segment(s) par ligne\n{parts} · 1 poste, 0 changement")
        else:
            self.line_info.setText(description+" · aperçu géométrique seul")
        # A et B représentent deux zones contiguës du même poste.
        total=sum(group) if group else max(1.,round(imported.width,1))
        first=sum(group[:len(group)//2]) if len(group)>1 else total/2
        second=total-first
        left,right=Segment(-second/2,first),Segment(first/2,second)
        limit=max(300,round(total))
        for spin in self.positions.values():
            with QSignalBlocker(spin):
                spin.setRange(-limit, limit)
        with QSignalBlocker(self.slider):
            self.slider.setValue(0)
        self.scene.line_segments(group,self.tooling)
        self.apply_setup(Setup(left, right, left, right))
        self.scene.view()

    def try_load_step(self, filename):
        try:
            self.load_step(Path(filename))
        except (OSError, ValueError, RuntimeError) as error:
            QMessageBox.warning(self, "Import STEP impossible", str(error))

    def open_step(self):
        self.pause()
        filename, _ = QFileDialog.getOpenFileName(self, "Ouvrir une tôle pliée", str(self.step_folder),
                                                  "Modèle STEP (*.step *.stp)")
        if filename:
            self.try_load_step(filename)

    def open_lvd(self):
        from lvd import Preview

        self.pause()
        if not hasattr(self, "lvd_preview") or not self.lvd_preview.isVisible():
            self.lvd_preview = Preview()
            self.lvd_preview.show()
            self.lvd_preview.reset_view()
        self.lvd_preview.raise_()
        self.lvd_preview.activateWindow()

    def open_tool_catalog(self):
        self.pause()
        required = self.imported.width if self.imported else self.sheet.width
        dialog = QDialog(self)
        dialog.setWindowTitle("Recherche d’outillages")
        dialog.resize(640, 430)
        layout = QVBoxLayout(dialog)
        layout.addWidget(label(f"Longueur à couvrir · {required:g} mm", "section"))
        filters = QFormLayout()
        mount = QComboBox()
        mount.addItems(("Tous les catalogues", WILA, ROLLERI))
        filters.addRow("Système de fixation", mount)
        opening = QComboBox()
        for title, value in (("V12 et V16", None), ("V12", 12), ("V16", 16)):
            opening.addItem(title, value)
        filters.addRow("Ouverture de matrice", opening)
        available = QDoubleSpinBox()
        available.setRange(0, 100000)
        available.setDecimals(1)
        available.setSuffix(" mm")
        available.setSpecialValueText("Non renseignée")
        filters.addRow("Longueur utile de la presse", available)
        layout.addLayout(filters)
        results = QTextBrowser()
        results.setOpenExternalLinks(True)
        layout.addWidget(results, 1)
        limit = label("Présélection sur catalogue. Vérifier la fixation, le rayon obtenu et les jeux sur la presse.",
                      "muted")
        limit.setWordWrap(True)
        layout.addWidget(limit)
        layout.addWidget(button("Fermer", dialog.accept))

        def display():
            rows = []
            for pair, segments in find_tools(required, mount.currentText() if mount.currentIndex() else None,
                                             opening.currentData(), available.value() or None):
                lengths = " + ".join(f"{size:g}" for size in segments)
                rows.append(
                    f'<p><b>{pair.mount} · V{pair.opening}</b><br>'
                    f'Poinçon <a href="{pair.punch_url}">{pair.punch}</a> ({pair.punch_angle}°, R1) · '
                    f'Matrice <a href="{pair.die_url}">{pair.die}</a> ({pair.die_angle}°)<br>'
                    f'Chaque ligne d’outillage · {lengths} = {sum(segments)} mm</p>'
                )
            results.setHtml(
                '<style>a { color: #ffc968; }</style>'
                + ("".join(rows) or "Aucune combinaison de ce catalogue pour ces critères.")
            )

        mount.currentIndexChanged.connect(display)
        opening.currentIndexChanged.connect(display)
        available.valueChanged.connect(display)
        display()
        dialog.exec()

    def reset_demo(self):
        if self.imported is None:
            return
        self.pause()
        self.imported = None
        self.setWindowTitle(window_title("Démo à un pli"))
        self.sequence.hide()
        self.scene.line_segments((),self.tooling)
        self.line_info.hide()
        self.flat_button.hide()
        self.time_button.hide()
        self.part_label.setText("Tôle 2 mm   ·   Poinçon R1   ·   Matrice V12")
        for spin in self.positions.values():
            with QSignalBlocker(spin):
                spin.setRange(-300, 300)
        with QSignalBlocker(self.slider):
            self.slider.setValue(0)
        self.apply_setup(Setup())
        self.scene.view()

    def move_segment(self, key, center):
        self.scene.line_segments((),self.tooling)
        self.line_info.hide()
        old = getattr(self.setup, key)
        self.setup = replace(self.setup, **{key: replace(old, center=center)})
        self.refresh()

    def step(self, delta):
        self.pause()
        self.slider.setValue(self.slider.value() + delta)

    def toggle(self):
        if self.timer.isActive():
            self.pause()
            return
        if self.slider.value() == 90:
            self.slider.setValue(0)
        self.start_angle = self.slider.value()
        self.elapsed.start()
        self.timer.start()
        self.play_button.setText("Pause")

    def advance(self):
        self.slider.setValue(self.start_angle + int(self.elapsed.elapsed() * 0.03))
        if self.slider.value() == 90:
            self.pause()

    def pause(self):
        self.timer.stop()
        self.play_button.setText("Lecture")

    def apply_setup(self, setup):
        for key, spin in self.positions.items():
            center = getattr(setup, key).center
            if not spin.minimum() <= center <= spin.maximum() or center != round(center, spin.decimals()):
                raise ValueError(
                    f"Positions attendues de {spin.minimum():g} à {spin.maximum():g} mm, "
                    "au dixième de millimètre."
                )
        self.setup = setup
        for key, spin in self.positions.items():
            with QSignalBlocker(spin):
                spin.setValue(getattr(setup, key).center)
        self.refresh()

    def open_setup(self):
        self.pause()
        filename, _ = QFileDialog.getOpenFileName(self, "Ouvrir un montage", str(self.folder), "Montage JSON (*.json)")
        if filename:
            try:
                self.apply_setup(Setup.load(Path(filename)))
                self.scene.line_segments((),self.tooling)
                self.line_info.hide()
                self.folder = Path(filename).parent
            except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
                QMessageBox.warning(self, "Montage illisible", str(error))

    def save_setup(self):
        self.pause()
        filename, _ = QFileDialog.getSaveFileName(
            self, "Enregistrer le montage", str(self.folder / "montage-v12.json"), "Montage JSON (*.json)"
        )
        if filename:
            try:
                self.setup.save(Path(filename))
                self.folder = Path(filename).parent
            except OSError as error:
                QMessageBox.warning(self, "Montage non enregistré", str(error))

    def closeEvent(self, event):
        self.pause()
        self.scene.Finalize()
        super().closeEvent(event)


def main():
    app = QApplication(sys.argv[:1])
    window = Simulator()
    window.show()
    if len(sys.argv) > 1:
        window.try_load_step(sys.argv[1])
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
