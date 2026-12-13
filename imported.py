"""Cinématique d'un profil en U à deux plis parallèles, en millimètres."""

from dataclasses import dataclass
from math import cos, pi, radians, sin

import numpy as np

from geometry import outer_bend_bottom


@dataclass(frozen=True)
class ParallelBend:
    y: float
    z: float
    side: int
    inner_radius: float
    thickness: float

    @property
    def mid_radius(self):
        return self.inner_radius + self.thickness / 2


@dataclass(frozen=True)
class ImportedSheet:
    name: str
    vertices: np.ndarray
    triangles: np.ndarray
    bends: tuple[ParallelBend, ParallelBend]
    flat_k: float=.5

    @property
    def width(self):
        return float(np.ptp(self.vertices[:, 0]))

    def shape_at(self, angles, flat_k=.5):
        """Transforme les points du STEP plié sans reconstruire les contours."""
        y, z = self.vertices[:, 1:].T
        points = self.vertices.copy()
        for bend, angle in zip(self.bends, angles, strict=True):
            if angle == 90:
                continue
            u = bend.side * (y - bend.y)
            affected = u > 1e-7
            u = u[affected]
            v = z[affected] - bend.z
            curved = v < 0
            phi = np.where(curved, np.arctan2(u, -v), pi / 2)
            extension = np.where(curved, 0, v)
            offset = np.where(curved, np.hypot(u, v), u) - bend.mid_radius
            # Les petites lèvres des découpes peuvent dépasser l'enveloppe annulaire.
            # Ramène leur écart à zéro au développé et conserve la forme STEP à 90°.
            envelope = np.clip(offset, -bend.thickness / 2, bend.thickness / 2)
            offset = envelope + (offset - envelope) * (angle / 90)
            a = radians(angle)
            theta = phi * a / (pi / 2)
            neutral_length = (bend.inner_radius+(flat_k+(.5-flat_k)*angle/90)*bend.thickness) * phi
            # sinc évite une division par zéro dans l'état développé.
            travel = neutral_length * np.sinc(theta / pi)
            rise = neutral_length * theta / 2 * np.sinc(theta / (2 * pi)) ** 2
            points[affected, 1] = bend.y + bend.side * (
                travel + offset * np.sin(theta) + extension * cos(a)
            )
            points[affected, 2] = (
                bend.z - bend.mid_radius + rise - offset * np.cos(theta) + extension * sin(a)
            )
        return points

    def press_frame(self, active, finished, angle, opening):
        """Positionne la bissectrice du pli actif sous le nez du poinçon."""
        angles = [0, 0]
        if finished is not None:
            angles[finished] = 90
        angles[active] = angle
        bend = self.bends[active]
        points = self.shape_at(angles,self.flat_k)
        half_angle = radians(angle / 2)
        neutral=bend.inner_radius+self.flat_k*bend.thickness
        radius = neutral*(90/angle-1)+bend.mid_radius if angle else 0
        mid_y = radius * sin(half_angle) if angle else neutral * pi / 4
        mid_z = bend.z - bend.mid_radius + radius * 2 * sin(half_angle / 2) ** 2
        u = bend.side * (points[:, 1] - bend.y) - mid_y
        v = points[:, 2] - mid_z
        bottom = outer_bend_bottom(radius + bend.thickness / 2, half_angle, opening / 2)
        points[:, 0] *= bend.side
        points[:, 1] = u * cos(half_angle) + v * sin(half_angle)
        points[:, 2] = -u * sin(half_angle) + v * cos(half_angle) + bottom + bend.thickness / 2
        return points, bottom + bend.thickness
