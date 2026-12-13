"""Repères des angles finis, alignés sur la course réelle du curseur Qt."""
from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QSlider, QStyle, QStyleOptionSlider
from developpe import COLORS


class BendSlider(QSlider):
    jump = Signal(int)

    def __init__(self, lines):
        super().__init__(Qt.Orientation.Horizontal)
        self.set_lines(lines)
        self.setMinimumHeight(36)
        self.setToolTip("Point coloré · angle final après relâchement")

    def set_lines(self,lines):
        self.marks = [(200*i+84, QColor(COLORS[line[0]])) for i,line in enumerate(lines)]
        self.update()

    def center_for(self, value):
        option = QStyleOptionSlider()
        self.initStyleOption(option)
        option.sliderPosition = option.sliderValue = value
        handle = self.style().subControlRect(QStyle.ComplexControl.CC_Slider, option,
                                             QStyle.SubControl.SC_SliderHandle, self)
        return QPointF(handle.center().x(), 6)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for value,color in self.marks:
            painter.setBrush(color)
            painter.setPen(QPen(QColor("white" if value==self.value() else "#0a1927"), 1.5))
            painter.drawEllipse(self.center_for(value), 4.5, 4.5)
        painter.end()

    def mousePressEvent(self, event):
        if event.button()==Qt.MouseButton.LeftButton:
            for value,_ in self.marks:
                delta = event.position()-self.center_for(value)
                if abs(delta.x())<=8 and abs(delta.y())<=6:
                    self.jump.emit(value)
                    event.accept()
                    return
        super().mousePressEvent(event)
