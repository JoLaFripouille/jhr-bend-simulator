"""Easy-Form 110/30. Vitesses catalogue, transition et maintien illustratifs."""

from dataclasses import dataclass
from math import pi, radians

import numpy as np

from geometry import outer_bend_bottom


@dataclass(frozen=True)
class State:
    phase: str
    angle: float
    opening: float
    tip: float


class Cycle:
    maximum = 400
    minimum = 200
    die_height = 90

    def __init__(self, height, sheet, die):
        self.stack = height + self.die_height
        self.contact = self.stack + sheet.thickness
        self.angles = np.linspace(0, 90, 901)
        arc = (sheet.inner_radius + sheet.thickness / 2) * pi / 2
        self.depths = [0.0]
        for angle in self.angles[1:]:
            radius = arc / radians(angle) + sheet.thickness / 2
            self.depths.append(-outer_bend_bottom(radius, radians(angle / 2), die.opening / 2))
        self.low = max(self.minimum, self.contact - self.depths[-1])
        self.transition = self.contact + 10
        self.slow = (self.maximum - self.transition) / 180
        self.touch = self.slow + 10 / 22
        self.bottom = self.slow + (self.transition - self.low) / 22
        self.release = self.bottom + 0.25
        self.duration = self.release + (self.maximum - self.low) / 200

    def at(self, seconds):
        t = min(self.duration, max(0, seconds))
        if t < self.slow:
            opening = self.maximum - t * 180
            phase = "Approche rapide"
        elif t < self.bottom:
            opening = self.transition - (t - self.slow) * 22
            phase = "Approche lente" if t < self.touch else "Pliage"
        elif t < self.release:
            opening = self.low
            phase = "Maintien"
        else:
            opening = self.maximum if t >= self.duration else self.low + (t - self.release) * 200
            phase = "Retour"
        depth = self.contact - (self.low if t >= self.bottom else opening)
        angle = float(np.interp(depth, self.depths, self.angles))
        if self.low == self.minimum and t >= self.bottom:
            phase = "Course insuffisante"
        return State(phase, angle, opening, opening - self.stack)
