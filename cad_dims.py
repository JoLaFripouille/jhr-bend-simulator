"""Cotes 2D en coordonnées écran. Les flèches gardent leur taille au zoom."""
from math import atan2, cos, degrees, hypot, pi, sin

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPen, QPolygonF


def _arrow(p, tip, axis, size=7.):
    """La pointe est sur la ligne de rappel, l'axe est orienté vers le talon."""
    end = tip + axis * size
    wing = QPointF(-axis.y(), axis.x()) * (size * .35)
    p.save()
    p.setBrush(p.pen().color())
    p.setPen(Qt.PenStyle.NoPen)
    p.drawPolygon(QPolygonF([tip, end + wing, end - wing]))
    p.restore()


def _label(p, center, text, flip=False, active=False):
    metrics = p.fontMetrics()
    w, h = metrics.horizontalAdvance(text) + 6, metrics.height()
    box = QRectF(-w / 2, -h / 2, w, h)
    p.save()
    p.translate(center)
    if flip:
        p.rotate(180)
    p.fillRect(box, QColor("white" if active else "#0c1721"))
    if active:p.setPen(QColor("black"))
    p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)
    area=p.worldTransform().mapRect(box.adjusted(-4,-4,4,4))
    p.restore()
    return area


def dimension(p, a, b, text, offset=32, color="#79cce5", *, along=None, active=False):
    """Cote alignée, décalée de offset pixels selon la normale (-dy, dx)."""
    # La tangence fixe les attaches. La face droite fixe la direction de mesure.
    d = b - a if along is None else along
    norm = hypot(d.x(),d.y())
    if norm < .01:return
    axis = d / norm
    length = QPointF.dotProduct(b-a,axis)
    rise = QPointF.dotProduct(b-a,QPointF(-axis.y(),axis.x()))
    if length < .01:
        return
    text = str(text)
    width = p.fontMetrics().horizontalAdvance(text) + 8
    angle = degrees(atan2(d.y(), d.x()))
    sign = 1 if offset >= 0 else -1
    p.save()
    p.setPen(QPen(QColor(color), 1))
    p.translate(a)
    p.rotate(angle)
    offset += sign * max(0.,sign*rise)
    for x,y in ((0.,0.),(length,rise)):
        p.drawLine(QPointF(x, y+3*sign), QPointF(x, offset + 4 * sign))
    p.translate(0., offset)
    start, end = QPointF(), QPointF(length, 0)
    fits = length >= width + 18
    axis = QPointF(1 if fits else -1, 0)
    _arrow(p, start, axis)
    _arrow(p, end, -axis)
    if fits:
        p.drawLine(start, end)
        center = end / 2
    else:
        # Choisir le côté qui laisse le plus de texte dans la fenêtre.
        options = [QPointF(-12 - width / 2, 0), QPointF(length + 12 + width / 2, 0)]
        viewport = QRectF(p.viewport())
        def margin(q):
            pt = p.worldTransform().map(q)
            return min(pt.x() - viewport.left(), viewport.right() - pt.x(),
                       pt.y() - viewport.top(), viewport.bottom() - pt.y())
        center = max(options, key=margin)
        p.drawLine(QPointF(min(-10, center.x()), 0), QPointF(max(length + 10, center.x()), 0))
    area=_label(p, center, text, angle > 89.999 or angle < -90.001,active)
    p.restore()
    return area


def angle_dim(p, a, b, c, color="#79cce5", *, active=False):
    """Angle intérieur ABC, coté sur le petit arc, en degrés."""
    u, v = a - b, c - b
    available = min(hypot(q.x(), q.y()) for q in (u, v))
    if available < .01:
        return
    start = atan2(u.y(), u.x())
    span = (atan2(v.y(), v.x()) - start + pi) % (2 * pi) - pi
    if abs(span) < .0001:
        return
    radius = min(38., max(18., available * .42))
    length = radius * abs(span)
    text = f"{abs(degrees(span)):.1f}".removesuffix(".0").replace(".", ",") + "°"
    p.save()
    p.translate(b)
    p.setPen(QPen(QColor(color), 1))
    p.drawArc(QRectF(-radius, -radius, 2 * radius, 2 * radius),
              round(-degrees(start) * 16), round(-degrees(span) * 16))
    direction = 1 if span > 0 else -1
    for angle, side, ray in ((start, direction, u), (start + span, -direction, v)):
        radial = QPointF(cos(angle), sin(angle))
        if hypot(ray.x(), ray.y()) < radius:
            p.drawLine(ray, radial * (radius + 3))
        tangent = QPointF(-radial.y(), radial.x()) * side
        _arrow(p, radial * radius, tangent if length >= 12 else -tangent, 5.)
    middle = start + span / 2
    radial = QPointF(cos(middle), sin(middle))
    distance = radius
    if length < p.fontMetrics().horizontalAdvance(text) + 20:
        distance += 17
        p.drawLine(radial * radius, radial * distance)
    area=_label(p, radial * distance, text,active=active)
    p.restore()
    return area

def entry_fields(p,x,y,labels,active):
    p.save()
    for i,text in enumerate(labels):
        if i:
            p.setPen(QColor("#9ebacc"))
            p.drawText(x,y,"Tab")
            x+=34
        w=p.fontMetrics().horizontalAdvance(text)+16
        area=QRectF(x,y-p.fontMetrics().ascent()-2,w,p.fontMetrics().height()+4)
        p.fillRect(area,QColor("white" if i==active else "#263f54"))
        p.setPen(QColor("black" if i==active else "#d2e7fa"))
        p.drawText(area,Qt.AlignmentFlag.AlignCenter,text)
        x+=w+9
    p.restore()
