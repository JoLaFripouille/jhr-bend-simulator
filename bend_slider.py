"""Repères à l'angle demandé pendant la descente du poinçon."""
from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QSlider, QStyle, QStyleOptionSlider
from developpe import COLORS


class BendSlider(QSlider):
    jump = Signal(float)
    contact = Signal(int)

    def __init__(self, lines):
        super().__init__(Qt.Orientation.Horizontal)
        self.set_lines(lines)
        self.setMinimumHeight(36)
        self.setToolTip("Bleu · pliage   |   Orange · manipulation   |   Point · angle cible, poinçon au contact | Puce en bas · voir la collision ou le surpliage")

    def align_targets(self,targets,spring):
        state=(tuple(targets),spring)
        if self._mark_state==state:return
        if len(targets)!=len(self.marks):return
        self._mark_state=state
        for i,angle in enumerate(targets):
            turn=180-angle
            phase=20+50*turn/(turn+spring) if turn+spring>0 else 70
            self.marks[i]=(200*i+phase,self.marks[i][1])
        self.update()

    def set_lines(self,lines):
        self.alerts={}
        self._mark_state=None
        self.marks = [(200*i+70, QColor(COLORS.get(line[0],"#ffc46b"))) for i,line in enumerate(lines)]
        self.update()

    def center_for(self, value):
        option = QStyleOptionSlider()
        self.initStyleOption(option)
        option.sliderPosition = option.sliderValue = round(value)
        handle = self.style().subControlRect(QStyle.ComplexControl.CC_Slider, option,
                                             QStyle.SubControl.SC_SliderHandle, self)
        return QPointF(handle.center().x(), 6)

    def paintEvent(self, event):
        if not self.marks:
            return super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        y0=self.height()/2
        for i in range(len(self.marks)):
            start=200*i
            end=start+90 if i+1<len(self.marks) else self.maximum()
            for a,b,color in ((start,end,"#61bbef"),(end,min(start+200,self.maximum()),"#ffad52")):
                if b>a:
                    x,y=self.center_for(a).x(),self.center_for(b).x()
                    painter.setPen(QPen(QColor(color),5,Qt.PenStyle.SolidLine,Qt.PenCapStyle.FlatCap))
                    painter.drawLine(QPointF(x,y0),QPointF(y,y0))
        painter.setPen(QPen(QColor("white"),2))
        x=self.center_for(self.value()).x()
        painter.setBrush(QColor("#162a3d"))
        painter.drawEllipse(QPointF(x,y0),6,6)
        for value,color in self.marks:
            painter.setBrush(color)
            painter.setPen(QPen(QColor("white" if round(value)==self.value() else "#0a1927"), 1.5))
            painter.drawEllipse(self.center_for(value), 4.5, 4.5)
        for pos,color in self.alerts.values():
            painter.setBrush(QColor(color))
            painter.setPen(QPen(QColor("white"),1))
            painter.drawEllipse(QPointF(self.center_for(pos).x(),self.height()-7),5,5)
        painter.end()

    def mousePressEvent(self, event):
        if event.button()==Qt.MouseButton.LeftButton:
            if abs(event.position().y()-self.height()+7)<=7 and self.alerts:
                i=min(self.alerts,key=lambda k:abs(event.position().x()-self.center_for(self.alerts[k][0]).x()))
                if abs(event.position().x()-self.center_for(self.alerts[i][0]).x())<=8:
                    self.contact.emit(i)
                    event.accept()
                    return
            for value,_ in self.marks:
                delta = event.position()-self.center_for(value)
                if abs(delta.x())<=8 and abs(delta.y())<=6:
                    self.jump.emit(value)
                    event.accept()
                    return
        super().mousePressEvent(event)
