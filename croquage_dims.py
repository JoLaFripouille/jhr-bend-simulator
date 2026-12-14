"""Cotes des droits et de l'encombrement lié dans la coupe de l'éditeur."""
from math import cos, radians, sin

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainterPath, QPainterPathStroker, QPen

from cad_dims import dimension
from croquage import groups


def _number(value):
    return f"{value:.3f}".rstrip("0").rstrip(".").replace(".", ",")


def draw_arcs(view, p, d, dim, paths, screen, short, direction):
    for g in groups(d):
        if g.side//2 != dim:
            continue
        end = g.side % 2
        side_sign = 2*end-1
        normal = direction*side_sign*(1 if g.turn > 0 else -1)
        arc = paths[end][33*g.start:33*g.end+33]
        skin = arc[:, int(g.turn > 0)]

        def target(area):
            if area is not None:
                view.targets.append((area, g.side, g.start, "arc"))

        def unit(deg):
            return np.array([side_sign*cos(radians(deg)), sin(radians(deg))])

        heading = sum(a for _, a in d.edges[g.side][:g.start])
        reach = g.outer_radius*sin(radians(min(90., abs(g.turn))))
        # Depuis le coin extérieur voisin jusqu'à la tangence, puis jusqu'au
        # point extrême du croquage. Un arrachement ne réduit pas la cote.
        for at, axis, length, offset, gap in (
                (skin[0], unit(heading), g.before, normal, 2*short if not g.start else 0),
                (skin[-1], -unit(heading+g.turn), g.after, -normal, 0)):
            origin = screen(at-axis*(length-gap))
            tangent = screen(at)
            target(dimension(p, origin, tangent, _number(length), -offset*24 if abs(g.turn)>120 else offset*55))
            target(dimension(p, origin, screen(at+axis*reach), _number(length+reach)+" ƒx",
                             offset*(64 if abs(g.turn)>120 else 79), "#91e3b8"))

        stroke = QPainterPathStroker()
        stroke.setWidth(max(14., view.scale*d.t+6))
        line = QPainterPath(screen(arc[0].mean(axis=0)))
        # Chaque petite passe est approchée par son milieu pour le clic seul.
        for point in arc[16::33]:
            line.lineTo(screen(point.mean(axis=0)))
        line.lineTo(screen(arc[-1].mean(axis=0)))
        hit = stroke.createStroke(line)
        target(hit)

        p.save()
        text = f"Ø ext. {_number(2*g.outer_radius)}  ·  {_number(abs(g.turn))}°"
        w = p.fontMetrics().horizontalAdvance(text)+16
        h = p.fontMetrics().height()+8
        tip = screen(skin[len(skin)//2])
        radial = tip-(screen(skin[0])+screen(skin[-1]))/2
        radial /= max(1., radial.manhattanLength())
        frame = QRectF(p.viewport()).adjusted(w/2+4, h/2+4, -w/2-4, -h/2-4)

        def place(pt):
            x = max(frame.left(), min(pt.x(), frame.right()))
            y = max(frame.top(), min(pt.y(), frame.bottom()))
            return QRectF(x-w/2, y-h/2, w, h)

        candidates = [place(tip+radial*34)]
        for dx in (0, -w/2-22, w/2+22):
            for dy in (0, -h/2-22, h/2+22):
                if dx or dy:
                    candidates.append(place(tip+QPointF(dx, dy)))
        def score(rect):
            overlap = any(r and r.intersects(rect) for r, *_ in view.targets)
            return hit.intersects(rect), overlap, (rect.center()-tip-radial*34).manhattanLength()
        box = min(candidates, key=score)
        p.setPen(QPen(QColor("#79cce5"), 1))
        p.drawLine(tip, box.center())
        p.setBrush(QColor("#0c1721"))
        p.drawRoundedRect(box, 5, 5)
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)
        p.restore()
        target(box)
